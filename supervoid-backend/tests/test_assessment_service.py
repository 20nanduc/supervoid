"""Service boundary tests. Fake storage is not production authorization."""
import unittest
from datetime import datetime, timezone
from uuid import uuid4
from supervoid_engine_backend.assessments import Assessment, Assessments, NewAssessment
from supervoid_engine_backend.projects import HumanPrincipal, Invalid, Missing


def uid(): return str(uuid4())


class FakeRepository:
    def __init__(self):
        self.created = []
        self.answer = None
        self.calls = 0

    def create(self, principal, command, candidate):
        self.calls += 1
        self.created.append((principal, command, candidate))
        return self.answer if self.answer is not None else (candidate, True)

    def get(self, principal, project_id, assessment_id):
        self.calls += 1
        return self.answer


class AssessmentServiceTests(unittest.TestCase):
    def setUp(self):
        self.principal = HumanPrincipal(uid(), uid())
        self.project = uid()
        self.command = NewAssessment(uid(), '  Example  ', 'AE-OBJ-001', 'v1')
        self.repo = FakeRepository()
        self.service = Assessments(self.repo)

    def test_new_draft_has_unique_identity_and_no_execution_authority(self):
        record, created = self.service.create(self.principal, self.project, self.command)
        self.assertTrue(created)
        self.assertNotEqual(record.assessment_id, self.project)
        self.assertEqual(record.project_id, self.project)
        self.assertEqual(record.name, 'Example')
        self.assertEqual(record.objective_id, 'AE-OBJ-001')
        self.assertEqual(record.objective_revision, 'v1')
        self.assertEqual(record.public()['state'], 'draft')
        self.assertIs(record.public()['execution_authorized'], False)

    def test_invalid_principal_and_input_do_not_call_repository(self):
        with self.assertRaises(Invalid):
            self.service.create(None, self.project, self.command)
        with self.assertRaises(Invalid):
            self.service.create(self.principal, 'invalid', self.command)
        with self.assertRaises(Invalid):
            self.service.create(self.principal, self.project, {})
        self.assertEqual(self.repo.calls, 0)

    def test_repository_cannot_return_foreign_project_or_objective(self):
        foreign = Assessment(uid(), uid(), 'Example', 'AE-OBJ-001', 'v1',
                             datetime.now(timezone.utc).isoformat())
        self.repo.answer = (foreign, False)
        with self.assertRaises(Invalid):
            self.service.create(self.principal, self.project, self.command)
        same_project = Assessment(uid(), self.project, 'Example', 'AE-OBJ-001', 'v2',
                                  datetime.now(timezone.utc).isoformat())
        self.repo.answer = (same_project, False)
        with self.assertRaises(Invalid):
            self.service.create(self.principal, self.project, self.command)

    def test_only_repository_may_resolve_idempotent_retry(self):
        original = Assessment(uid(), self.project, 'Example', 'AE-OBJ-001', 'v1',
                              datetime.now(timezone.utc).isoformat())
        self.repo.answer = (original, False)
        result, created = self.service.create(self.principal, self.project, self.command)
        self.assertFalse(created)
        self.assertEqual(result, original)
        self.assertEqual(self.repo.created[0][1].request_id, self.command.request_id)

    def test_missing_or_mismatched_read_does_not_return_record(self):
        requested = uid()
        with self.assertRaises(Missing):
            self.service.get(self.principal, self.project, requested)
        self.repo.answer = Assessment(uid(), self.project, 'Example', 'AE-OBJ-001', 'v1',
                                      datetime.now(timezone.utc).isoformat())
        with self.assertRaises(Invalid):
            self.service.get(self.principal, self.project, requested)

    def test_request_validation(self):
        for bad in ('', 'x\ny', 'a' * 121):
            with self.subTest(name=bad), self.assertRaises(Invalid):
                NewAssessment(uid(), bad, 'OBJ-1', 'v1')
        with self.assertRaises(Invalid):
            NewAssessment(uid(), 'x', ['OBJ-1'], 'v1')
        with self.assertRaises(Invalid):
            NewAssessment(uid(), 'x', 'OBJ-1', '../v1')
        with self.assertRaises(ValueError):
            Assessments(object())


if __name__ == '__main__':
    unittest.main()
