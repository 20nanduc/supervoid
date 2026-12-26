"""Candidate API classification using scripted connections and synthetic identity."""
from pathlib import Path
import sys
import unittest
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "supervoid-backend" / "src"),
                str(ROOT / "supervoid-backend" / "tests")]

from fastapi.testclient import TestClient
from supervoid_engine_backend.assessments import Assessments
from supervoid_engine_backend.assessment_api_candidate import build_assessment_candidate_app
from supervoid_engine_backend.assessment_session_postgres_candidate import SessionBoundAssessmentCandidate
import test_assessment_api_candidate as fixture
import test_assessment_session_postgres_candidate as session_fixture


class ConnectionApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fixture.AssessmentApiTests.setUpClass()

    def setUp(self):
        self.case = fixture.AssessmentApiTests("test_verified_identity_create_retry_and_read")
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)

    def client_with_bad_connection(self):
        conn = session_fixture.Connection([])
        conn.autocommit = True
        repository = SessionBoundAssessmentCandidate(lambda principal: conn,
            acknowledge_disposable_identity_risk=True)
        client = TestClient(build_assessment_candidate_app(
            human=self.case.access, service=Assessments(repository)))
        self.addCleanup(client.close)
        return client, conn

    def assert_unavailable(self, response, conn):
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json(), {"detail": "assessment unavailable"})
        self.assertEqual(response.headers.get("cache-control"), "no-store")
        self.assertEqual(conn.queries, [])
        self.assertEqual((conn.commits, conn.rollbacks, conn.closes), (0, 0, 1))

    def test_create_unsuitable_connection_is_service_failure(self):
        client, conn = self.client_with_bad_connection()
        response = client.post(self.case.path, json=self.case.body, headers=self.case.headers())
        self.assert_unavailable(response, conn)

    def test_read_unsuitable_connection_is_service_failure(self):
        client, conn = self.client_with_bad_connection()
        response = client.get(self.case.path + "/" + str(uuid4()), headers=self.case.headers())
        self.assert_unavailable(response, conn)

    def test_invalid_client_payload_remains_422_before_database(self):
        client, conn = self.client_with_bad_connection()
        response = client.post(self.case.path, json=self.case.body | {"actor_id": "marker"},
                               headers=self.case.headers())
        self.assertEqual(response.status_code, 422)
        self.assertNotIn("marker", response.text)
        self.assertEqual(conn.queries, [])
        self.assertEqual(conn.closes, 0)


if __name__ == "__main__": unittest.main()
