"""Scripted transaction checks; these do not qualify PostgreSQL or credentials."""
from datetime import datetime, timezone
from types import SimpleNamespace
import unittest
from uuid import UUID, uuid4

from supervoid_engine_backend.assessment_postgres_candidate import ObjectiveUnavailable
from supervoid_engine_backend.assessment_session_postgres_candidate import SessionBoundAssessmentCandidate
from supervoid_engine_backend.assessments import Assessment, Assessments, NewAssessment
from supervoid_engine_backend.projects import Conflict, HumanPrincipal, Invalid, Missing


def uid(): return str(uuid4())


class Cursor:
    def __init__(self, conn): self.conn = conn
    def __enter__(self): return self
    def __exit__(self, *args): return False
    def execute(self, query, params): self.conn.queries.append((query, params))
    def fetchone(self):
        row = self.conn.rows.pop(0)
        if row == "created":
            args = self.conn.queries[-1][1]
            return ("created", args[2], args[0], args[3], args[4], args[5], args[6])
        return row


class Connection:
    def __init__(self, rows):
        self.rows, self.queries = list(rows), []
        self.commits = self.rollbacks = self.closes = 0
        self.autocommit = False
        self.closed = False
        self.broken = False
        self.info = SimpleNamespace(transaction_status=0)
    def cursor(self): return Cursor(self)
    def commit(self): self.commits += 1
    def rollback(self): self.rollbacks += 1
    def close(self): self.closes += 1


class SessionRepositoryTests(unittest.TestCase):
    def setUp(self):
        self.actor = HumanPrincipal(uid(), uid())
        self.project = uid()
        self.command = NewAssessment(uid(), "Example", "OBJ-1", "v1")
        self.timestamp = datetime.now(timezone.utc)
        self.record = Assessment(uid(), self.project, "Example", "OBJ-1", "v1",
                                 self.timestamp.isoformat(timespec="milliseconds"))
        self.identity = (UUID(self.actor.organization_id), UUID(self.actor.user_id))

    def make_service(self, conn):
        return Assessments(SessionBoundAssessmentCandidate(lambda actor: conn,
                           acknowledge_disposable_identity_risk=True))

    def row(self, record=None):
        r = record or self.record
        return (r.assessment_id, r.project_id, r.name, r.objective_id, r.objective_revision,
                datetime.fromisoformat(r.created_at))

    def test_default_construction_refuses(self):
        for flag in (False, None, 1, "yes"):
            with self.subTest(flag=flag), self.assertRaises(ValueError):
                SessionBoundAssessmentCandidate(lambda actor: None,
                    acknowledge_disposable_identity_risk=flag)

    def test_create_checks_identity_then_calls_session_function(self):
        conn = Connection([self.identity, "created"])
        result, created = self.make_service(conn).create(self.actor, self.project, self.command)
        self.assertTrue(created)
        self.assertEqual(result.project_id, self.project)
        self.assertEqual((conn.commits, conn.rollbacks, conn.closes), (1, 0, 1))
        self.assertIn("session_identity", conn.queries[1][0])
        self.assertIn("create_for_session", conn.queries[2][0])
        self.assertNotIn(UUID(self.actor.user_id), conn.queries[2][1])
        self.assertNotIn(UUID(self.actor.organization_id), conn.queries[2][1])

    def test_wrong_or_unmapped_database_identity_fails_before_write(self):
        for identity in (None, (UUID(uid()), UUID(self.actor.user_id)),
                         (UUID(self.actor.organization_id), UUID(uid()))):
            conn = Connection([identity])
            with self.subTest(identity=identity), self.assertRaises(Missing):
                self.make_service(conn).create(self.actor, self.project, self.command)
            self.assertEqual(len(conn.queries), 2)
            self.assertEqual((conn.commits, conn.rollbacks, conn.closes), (0, 1, 1))

    def test_malformed_identity_fails_before_write(self):
        conn = Connection([("bad", "identity")])
        with self.assertRaises(Invalid):
            self.make_service(conn).create(self.actor, self.project, self.command)
        self.assertEqual(len(conn.queries), 2)
        self.assertEqual((conn.commits, conn.rollbacks, conn.closes), (0, 1, 1))

    def test_replay_and_negative_database_outcomes(self):
        conn = Connection([self.identity, ("replayed", *self.row())])
        record, created = self.make_service(conn).create(self.actor, self.project, self.command)
        self.assertFalse(created)
        self.assertEqual(record, self.record)
        for outcome, error in (("not_found", Missing), ("unavailable", ObjectiveUnavailable),
                               ("conflict", Conflict), ("unexpected", Invalid)):
            conn = Connection([self.identity, (outcome, None, None, None, None, None, None)])
            with self.subTest(outcome=outcome), self.assertRaises(error):
                self.make_service(conn).create(self.actor, self.project, self.command)
            self.assertEqual((conn.commits, conn.rollbacks, conn.closes), (0, 1, 1))

    def test_invalid_returned_record_rolls_back_before_commit(self):
        other = Assessment(uid(), uid(), "Example", "OBJ-1", "v1", self.record.created_at)
        conn = Connection([self.identity, ("replayed", *self.row(other))])
        with self.assertRaises(Invalid):
            self.make_service(conn).create(self.actor, self.project, self.command)
        self.assertEqual((conn.commits, conn.rollbacks, conn.closes), (0, 1, 1))

    def test_get_checks_identity_and_exact_scope(self):
        conn = Connection([self.identity, self.row()])
        result = self.make_service(conn).get(self.actor, self.project, self.record.assessment_id)
        self.assertEqual(result, self.record)
        self.assertIn("get_for_session", conn.queries[2][0])
        self.assertEqual((conn.commits, conn.rollbacks, conn.closes), (1, 0, 1))
        conn = Connection([self.identity, None])
        with self.assertRaises(Missing):
            self.make_service(conn).get(self.actor, self.project, self.record.assessment_id)
        self.assertEqual((conn.commits, conn.rollbacks, conn.closes), (1, 0, 1))

    def test_get_rejects_foreign_row_and_closes(self):
        foreign = Assessment(uid(), uid(), "Example", "OBJ-1", "v1", self.record.created_at)
        conn = Connection([self.identity, self.row(foreign)])
        with self.assertRaises(Invalid):
            self.make_service(conn).get(self.actor, self.project, self.record.assessment_id)
        self.assertEqual((conn.commits, conn.rollbacks, conn.closes), (0, 1, 1))


if __name__ == "__main__": unittest.main()
