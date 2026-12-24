import sqlite3
from contextlib import closing
from unittest.mock import patch
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from draft_store import Conflict, DraftStore, Forbidden, NotFound, Unavailable, create_fixture_schema


def uid():
    return str(uuid4())


class DraftStoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = Path(self.tmp.name) / 'disposable.sqlite'
        self.org, self.project, self.user = uid(), uid(), uid()
        with closing(sqlite3.connect(self.db)) as db, db:
            create_fixture_schema(db)
            db.execute('INSERT INTO fixture_membership VALUES (?, ?, ?, ?)', (self.org, self.project, self.user, 'owner'))
            db.execute('INSERT INTO fixture_objective VALUES (?, ?, ?)', ('OBJ-1', 'v1', 1))
            db.execute('INSERT INTO fixture_objective VALUES (?, ?, ?)', ('OBJ-1', 'v2', 0))
        self.store = DraftStore(self.db)
        self.args = dict(organization_id=self.org, project_id=self.project, user_id=self.user,
                         request_id=uid(), name='Example', objective_id='OBJ-1', objective_revision='v1')

    def count(self):
        with closing(sqlite3.connect(self.db)) as db, db:
            return db.execute('SELECT count(*) FROM fixture_assessment').fetchone()[0]

    def test_idempotent_and_survives_reopen(self):
        first, made = self.store.create(**self.args)
        again, made_again = DraftStore(self.db).create(**self.args)
        self.assertTrue(made)
        self.assertFalse(made_again)
        self.assertEqual(first, again)
        found = DraftStore(self.db).get(organization_id=self.org, project_id=self.project,
                                        user_id=self.user, assessment_id=first.assessment_id)
        self.assertEqual(found, first)
        self.assertEqual(self.count(), 1)

    def test_request_collision_does_not_mutate(self):
        original, _ = self.store.create(**self.args)
        with self.assertRaises(Conflict):
            self.store.create(**dict(self.args, name='Other'))
        self.assertEqual(self.count(), 1)
        self.assertEqual(self.store.get(organization_id=self.org, project_id=self.project,
                                         user_id=self.user, assessment_id=original.assessment_id), original)

    def test_duplicate_names_have_distinct_ids(self):
        first, _ = self.store.create(**self.args)
        second, _ = self.store.create(**dict(self.args, request_id=uid()))
        self.assertNotEqual(first.assessment_id, second.assessment_id)
        self.assertEqual(self.count(), 2)

    def test_scope_and_unavailable_objectives_are_rejected(self):
        first, _ = self.store.create(**self.args)
        for field in ('organization_id', 'project_id', 'user_id'):
            with self.subTest(field=field), self.assertRaises(NotFound):
                self.store.create(**dict(self.args, **{field: uid(), 'request_id': uid()}))
            getargs = dict(organization_id=self.org, project_id=self.project, user_id=self.user,
                           assessment_id=first.assessment_id)
            getargs[field] = uid()
            with self.assertRaises(NotFound):
                self.store.get(**getargs)
        for version in ('v2', 'v3'):
            with self.assertRaises(Unavailable):
                self.store.create(**dict(self.args, request_id=uid(), objective_revision=version))
        self.assertEqual(self.count(), 1)

    def test_parallel_retries_create_one_assessment(self):
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(lambda _: DraftStore(self.db).create(**self.args), range(4)))
        self.assertEqual(len({r[0].assessment_id for r in results}), 1)
        self.assertEqual(sum(r[1] for r in results), 1)
        self.assertEqual(self.count(), 1)

    def test_store_and_count_close_every_connection(self):
        connections = []
        connect = sqlite3.connect
        def record(*args, **kwargs):
            connection = connect(*args, **kwargs)
            connections.append(connection)
            return connection
        with patch('sqlite3.connect', side_effect=record):
            draft, _ = self.store.create(**self.args)
            self.store.get(organization_id=self.org, project_id=self.project,
                           user_id=self.user, assessment_id=draft.assessment_id)
            self.count()
        self.assertEqual(len(connections), 3)
        for connection in connections:
            with self.assertRaises(sqlite3.ProgrammingError):
                connection.execute('SELECT 1')

    def test_viewer_can_read_but_cannot_create_even_with_own_request(self):
        draft, _ = self.store.create(**self.args)
        viewer = uid()
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute('INSERT INTO fixture_membership VALUES (?, ?, ?, ?)',
                       (self.org, self.project, viewer, 'viewer'))
        self.assertEqual(self.store.get(organization_id=self.org, project_id=self.project,
                                        user_id=viewer, assessment_id=draft.assessment_id), draft)
        with self.assertRaises(Forbidden):
            self.store.create(**dict(self.args, user_id=viewer, request_id=uid()))
        self.assertEqual(self.count(), 1)

    def test_owner_demotion_blocks_idempotent_retry(self):
        self.store.create(**self.args)
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("UPDATE fixture_membership SET role='viewer' WHERE user_id=?", (self.user,))
        with self.assertRaises(Forbidden):
            self.store.create(**self.args)
        self.assertEqual(self.count(), 1)

    def test_authorized_member_cannot_read_different_project_assessment(self):
        draft, _ = self.store.create(**self.args)
        other_project = uid()
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute('INSERT INTO fixture_membership VALUES (?, ?, ?, ?)',
                       (self.org, other_project, self.user, 'owner'))
        with self.assertRaises(NotFound):
            self.store.get(organization_id=self.org, project_id=other_project,
                           user_id=self.user, assessment_id=draft.assessment_id)

    def test_missing_database_is_not_created(self):
        missing = Path(self.tmp.name) / 'missing.sqlite'
        with self.assertRaises(FileNotFoundError):
            DraftStore(missing)
        self.assertFalse(missing.exists())

    def test_revoked_member_cannot_retry(self):
        self.store.create(**self.args)
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute('DELETE FROM fixture_membership')
        with self.assertRaises(NotFound):
            self.store.create(**self.args)
        self.assertEqual(self.count(), 1)

if __name__ == '__main__':
    unittest.main()
