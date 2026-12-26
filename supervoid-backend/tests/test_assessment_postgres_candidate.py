"""Adapter unit tests with scripted DB-API responses; not PostgreSQL qualification."""
import unittest
from datetime import datetime, timezone
from uuid import uuid4
from supervoid_engine_backend.assessments import Assessment, NewAssessment, Assessments
from supervoid_engine_backend.assessment_postgres_candidate import PostgresAssessmentCandidate, ObjectiveUnavailable
from supervoid_engine_backend.projects import HumanPrincipal, Conflict, Missing


def uid(): return str(uuid4())


class Cursor:
    def __init__(self, conn): self.conn = conn
    def __enter__(self): return self
    def __exit__(self, *args): return False
    def execute(self, query, params):
        self.conn.queries.append((query, params))
    def fetchone(self):
        value = self.conn.rows.pop(0)
        if value == "inserted":
            params = self.conn.queries[-1][1]
            return (params[0], params[2], params[5], params[6], params[7], params[8])
        return value


class Connection:
    def __init__(self, rows):
        self.rows, self.queries = list(rows), []
        self.commits = self.rollbacks = self.closes = 0
    def cursor(self): return Cursor(self)
    def commit(self): self.commits += 1
    def rollback(self): self.rollbacks += 1
    def close(self): self.closes += 1


class PostgresCandidateUnitTests(unittest.TestCase):
    def setUp(self):
        self.principal = HumanPrincipal(uid(), uid())
        self.project = uid()
        self.command = NewAssessment(uid(), "Test", "OBJ-1", "v1")
        self.timestamp = datetime.now(timezone.utc)
        self.existing = Assessment(uid(), self.project, "Test", "OBJ-1", "v1",
                                   self.timestamp.isoformat(timespec="milliseconds"))

    def row(self, assessment=None):
        a = assessment or self.existing
        return (a.assessment_id,a.project_id,a.name,a.objective_id,a.objective_revision,self.timestamp)

    def test_unbound_repository_requires_explicit_test_acknowledgement(self):
        calls = []
        def connect():
            calls.append(True)
            raise AssertionError("must not connect")
        with self.assertRaises(ValueError):
            PostgresAssessmentCandidate(connect)
        for flag in (False, None, 1, "true"):
            with self.subTest(flag=flag), self.assertRaises(ValueError):
                PostgresAssessmentCandidate(connect, acknowledge_disposable_identity_risk=flag)
        PostgresAssessmentCandidate(connect, acknowledge_disposable_identity_risk=True)
        self.assertEqual(calls, [])

    def test_create_returns_server_candidate(self):
        conn = Connection([("owner",),(True,),"inserted"])
        service = Assessments(PostgresAssessmentCandidate(lambda: conn, acknowledge_disposable_identity_risk=True))
        result, created = service.create(self.principal,self.project,self.command)
        self.assertTrue(created)
        self.assertEqual(result.project_id, self.project)
        self.assertEqual(result.objective_id, self.command.objective_id)
        self.assertEqual((conn.commits,conn.rollbacks,conn.closes),(1,0,1))

    def test_matching_retry_returns_original_and_closes(self):
        conn = Connection([("owner",),(True,),None,self.row()])
        service = Assessments(PostgresAssessmentCandidate(lambda: conn, acknowledge_disposable_identity_risk=True))
        actual, created = service.create(self.principal,self.project,self.command)
        self.assertFalse(created)
        self.assertEqual(actual,self.existing)
        self.assertEqual((conn.commits,conn.rollbacks,conn.closes),(1,0,1))
        self.assertEqual(len(conn.queries),5)

    def test_viewer_refused_before_catalog_or_insert(self):
        conn = Connection([("viewer",)])
        with self.assertRaises(Missing):
            Assessments(PostgresAssessmentCandidate(lambda:conn, acknowledge_disposable_identity_risk=True)).create(
                self.principal,self.project,self.command)
        self.assertEqual(len(conn.queries),2)
        self.assertEqual((conn.commits,conn.rollbacks,conn.closes),(0,1,1))

    def test_disabled_objective_refused_before_insert(self):
        conn = Connection([("owner",),(False,)])
        with self.assertRaises(ObjectiveUnavailable):
            Assessments(PostgresAssessmentCandidate(lambda:conn, acknowledge_disposable_identity_risk=True)).create(
                self.principal,self.project,self.command)
        self.assertEqual(len(conn.queries),3)
        self.assertEqual((conn.commits,conn.rollbacks,conn.closes),(0,1,1))

    def test_collision_rolls_back_and_closes(self):
        changed = Assessment(self.existing.assessment_id,self.project,"Different",
                             "OBJ-1","v1",self.existing.created_at)
        conn = Connection([("owner",),(True,),None,self.row(changed)])
        with self.assertRaises(Conflict):
            Assessments(PostgresAssessmentCandidate(lambda:conn, acknowledge_disposable_identity_risk=True)).create(
                self.principal,self.project,self.command)
        self.assertEqual((conn.commits,conn.rollbacks,conn.closes),(0,1,1))

    def test_get_returns_none_for_unavailable_scoped_row(self):
        conn = Connection([None])
        repo = PostgresAssessmentCandidate(lambda:conn, acknowledge_disposable_identity_risk=True)
        self.assertIsNone(repo.get(self.principal,self.project,uid()))
        self.assertIn("JOIN project_member",conn.queries[0][0])
        self.assertEqual((conn.commits,conn.rollbacks,conn.closes),(1,0,1))


if __name__ == "__main__":
    unittest.main()
