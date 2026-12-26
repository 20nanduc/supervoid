"""Disposable SQLite research fixture; not a production repository or auth system.

Uses injected project membership and objective eligibility tables. Caller is
responsible for authentication; UUIDs here are not credentials. No agent,
network, portal or existing Supervoid database is accessed by this module.
"""
import sqlite3
from contextlib import closing
from pathlib import Path
from uuid import uuid4
from contracts import AssessmentDraft, _label, _name, _uuid4


class NotFound(LookupError):
    pass


class Conflict(ValueError):
    pass


class Unavailable(ValueError):
    pass


class Forbidden(PermissionError):
    pass


def create_fixture_schema(connection):
    """Set up a disposable, empty test DB only; never run on a user database."""
    connection.executescript('''
        CREATE TABLE fixture_membership (
            organization_id TEXT NOT NULL, project_id TEXT NOT NULL,
            user_id TEXT NOT NULL, role TEXT NOT NULL CHECK (role IN ('owner', 'viewer')),
            PRIMARY KEY (organization_id, project_id, user_id));
        CREATE TABLE fixture_objective (
            objective_id TEXT NOT NULL, revision TEXT NOT NULL, selectable INTEGER NOT NULL,
            PRIMARY KEY (objective_id, revision), CHECK (selectable IN (0, 1)));
        CREATE TABLE fixture_assessment (
            assessment_id TEXT PRIMARY KEY, organization_id TEXT NOT NULL,
            project_id TEXT NOT NULL, creator_id TEXT NOT NULL, request_id TEXT NOT NULL,
            name TEXT NOT NULL, objective_id TEXT NOT NULL, revision TEXT NOT NULL,
            UNIQUE (organization_id, project_id, creator_id, request_id));
    ''')


class DraftStore:
    """Open a caller-provided test DB; all mutations are explicit and atomic."""
    def __init__(self, path):
        self.path = Path(path).resolve(strict=True)

    def _connection(self):
        return sqlite3.connect(self.path.as_uri() + '?mode=rw', uri=True, timeout=5, isolation_level=None)

    @staticmethod
    def _scope(connection, org, project, user, *, write=False):
        row = connection.execute(
            'SELECT role FROM fixture_membership WHERE organization_id=? AND project_id=? AND user_id=?',
            (org, project, user)).fetchone()
        if not row:
            raise NotFound('not found')
        if row[0] not in ('owner', 'viewer'):
            raise Forbidden('access denied')
        if write and row[0] != 'owner':
            raise Forbidden('access denied')

    def create(self, *, organization_id, project_id, user_id, request_id,
               name, objective_id, objective_revision):
        for value in (organization_id, project_id, user_id, request_id):
            _uuid4(value)
        name = _name(name)
        _label(objective_id)
        _label(objective_revision)
        with closing(self._connection()) as db:
            try:
                db.execute('BEGIN IMMEDIATE')
                self._scope(db, organization_id, project_id, user_id, write=True)
                prior = db.execute('''SELECT assessment_id, name, objective_id, revision
                    FROM fixture_assessment WHERE organization_id=? AND project_id=?
                    AND creator_id=? AND request_id=?''',
                    (organization_id, project_id, user_id, request_id)).fetchone()
                if prior:
                    if prior[1:] != (name, objective_id, objective_revision):
                        raise Conflict('request conflict')
                    db.commit()
                    return AssessmentDraft(project_id, prior[0], *prior[1:]), False
                eligible = db.execute('''SELECT selectable FROM fixture_objective
                    WHERE objective_id=? AND revision=?''', (objective_id, objective_revision)).fetchone()
                if eligible != (1,):
                    raise Unavailable('objective unavailable')
                assessment = AssessmentDraft(project_id, str(uuid4()), name, objective_id, objective_revision)
                db.execute('''INSERT INTO fixture_assessment VALUES (?, ?, ?, ?, ?, ?, ?, ?)''',
                    (assessment.assessment_id, organization_id, project_id, user_id, request_id,
                     assessment.name, objective_id, objective_revision))
                db.commit()
                return assessment, True
            except BaseException:
                db.rollback()
                raise

    def get(self, *, organization_id, project_id, user_id, assessment_id):
        for value in (organization_id, project_id, user_id, assessment_id):
            _uuid4(value)
        with closing(self._connection()) as db:
            db.execute('BEGIN')
            self._scope(db, organization_id, project_id, user_id)
            row = db.execute('''SELECT name, objective_id, revision FROM fixture_assessment
                WHERE organization_id=? AND project_id=? AND assessment_id=?''',
                (organization_id, project_id, assessment_id)).fetchone()
            if not row:
                raise NotFound('not found')
            return AssessmentDraft(project_id, assessment_id, *row)
