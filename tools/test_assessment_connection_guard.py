"""Fail-closed transaction preconditions for the disposable assessment candidate.

Scripted connections only; no PostgreSQL, credential or production qualification.
"""
from datetime import datetime, timezone
from enum import IntEnum
from pathlib import Path
import sys
import unittest
from uuid import UUID, uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "supervoid-backend" / "src"))
sys.path.insert(0, str(ROOT / "supervoid-backend" / "tests"))
from supervoid_engine_backend.assessment_session_postgres_candidate import (
    AssessmentConnectionUnavailable, SessionBoundAssessmentCandidate)
from supervoid_engine_backend.assessments import Assessment, NewAssessment
from supervoid_engine_backend.projects import HumanPrincipal
import test_assessment_session_postgres_candidate as fixture


def uid(): return str(uuid4())


class Status(IntEnum):
    IDLE = 0
    ACTIVE = 1
    INTRANS = 2
    INERROR = 3
    UNKNOWN = 4


class ConnectionGuardTests(unittest.TestCase):
    def setUp(self):
        self.actor = HumanPrincipal(uid(), uid())
        self.project = uid()
        self.command = NewAssessment(uid(), "Example", "OBJ-1", "v1")
        self.record = Assessment(uid(), self.project, "Example", "OBJ-1", "v1",
                                 datetime.now(timezone.utc).isoformat(timespec="milliseconds"))
        self.identity = (UUID(self.actor.organization_id), UUID(self.actor.user_id))

    def repository(self, conn):
        return SessionBoundAssessmentCandidate(lambda actor: conn, acknowledge_disposable_identity_risk=True)

    def assert_refused_before_cursor(self, conn, operation):
        repository = self.repository(conn)
        with self.assertRaises(AssessmentConnectionUnavailable):
            if operation == "create":
                repository.create(self.actor, self.command, self.record)
            else:
                repository.get(self.actor, self.project, self.record.assessment_id)
        self.assertEqual(conn.queries, [])
        self.assertEqual((conn.commits, conn.rollbacks, conn.closes), (0, 0, 1))

    def test_autocommit_and_nonboolean_mode_refused_before_read_or_write(self):
        for operation in ("create", "get"):
            for mode in (True, None, 0, "off"):
                conn = fixture.Connection([self.identity, "created"])
                conn.autocommit = mode
                with self.subTest(operation=operation, mode=mode):
                    self.assert_refused_before_cursor(conn, operation)

    def test_active_failed_unknown_or_malformed_transaction_refused(self):
        for operation in ("create", "get"):
            for status in (Status.ACTIVE, Status.INTRANS, Status.INERROR, Status.UNKNOWN, -1, False, None, "0"):
                conn = fixture.Connection([self.identity, "created"])
                conn.info.transaction_status = status
                with self.subTest(operation=operation, status=status):
                    self.assert_refused_before_cursor(conn, operation)

    def test_closed_broken_and_missing_state_refused(self):
        for operation in ("create", "get"):
            for field in ("closed", "broken", "info"):
                conn = fixture.Connection([self.identity, "created"])
                if field == "info": del conn.info
                else: setattr(conn, field, True)
                with self.subTest(operation=operation, field=field):
                    self.assert_refused_before_cursor(conn, operation)

    def test_idle_enum_and_int_allow_normal_transaction(self):
        for status in (Status.IDLE, 0):
            conn = fixture.Connection([self.identity, "created"])
            conn.info.transaction_status = status
            result, created = self.repository(conn).create(self.actor, self.command, self.record)
            self.assertTrue(created)
            self.assertEqual(result, self.record)
            self.assertEqual((conn.commits, conn.rollbacks, conn.closes), (1, 0, 1))


if __name__ == "__main__": unittest.main()
