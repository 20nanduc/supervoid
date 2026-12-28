import sys
import unittest
from pathlib import Path
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from contracts import ApplicationProfile, AssessmentDraft, CapabilityFact, MappingState, Provenance, propose_mappings


def uid():
    return str(uuid4())


class ContractTests(unittest.TestCase):
    def test_legacy_imports_resolve_to_maintained_contract_types(self):
        import pickle
        from supervoid_application._mapping.contracts import ApplicationProfile as MaintainedProfile
        from supervoid_application._mapping.workflow_mapping import ObjectivePlan as MaintainedPlan
        from workflow_mapping import ObjectivePlan
        self.assertIs(ApplicationProfile, MaintainedProfile)
        self.assertIs(ObjectivePlan, MaintainedPlan)
        # Historic references to the experimental module name remain readable.
        self.assertIs(pickle.loads(b'ccontracts\nApplicationProfile\n.'), MaintainedProfile)

    def test_different_applications_map_same_requirement_without_code_changes(self):
        a = ApplicationProfile('app-one', 'v1', 'chat-input-v1', 'langgraph-v1')
        b = ApplicationProfile('app-two', 'v2', 'object-input-v1', 'http-adapter-v1')
        self.assertNotEqual(a.input_schema_id, b.input_schema_id)
        for fact in (CapabilityFact('protected-write', 'update-document', 'decl-v1', Provenance.DECLARED),
                     CapabilityFact('protected-write', 'change-record', 'trace-v1', Provenance.OBSERVED)):
            state, evidence = propose_mappings(['protected-write'], [fact])['protected-write']
            self.assertEqual(state, MappingState.PROPOSED)
            self.assertEqual(evidence, (fact,))

    def test_conflicts_and_missing_are_not_verified(self):
        facts = [CapabilityFact('protected-write', 'write-a', 'a', Provenance.DECLARED),
                 CapabilityFact('protected-write', 'write-b', 'b', Provenance.OBSERVED)]
        result = propose_mappings(['protected-write', 'readback'], facts)
        self.assertEqual(result['protected-write'][0], MappingState.CONFLICT)
        self.assertEqual(result['readback'][0], MappingState.MISSING)

    def test_inferred_fact_is_only_a_proposal(self):
        fact = CapabilityFact('readback', 'record-view', 'model', Provenance.INFERRED)
        state, candidates = propose_mappings(['readback'], [fact])['readback']
        self.assertEqual(state, MappingState.PROPOSED)
        self.assertEqual(candidates[0].provenance, Provenance.INFERRED)

    def test_drafts_bind_one_exact_objective_and_project(self):
        project, first, second = uid(), uid(), uid()
        a = AssessmentDraft(project, first, '  Test  ', 'AE-OBJ-001', 'v1')
        b = AssessmentDraft(project, second, 'Test', 'AE-OBJ-001', 'v1')
        self.assertEqual(a.name, b.name)
        self.assertNotEqual(a.assessment_id, b.assessment_id)
        self.assertEqual(a.objective_id, 'AE-OBJ-001')
        self.assertFalse(hasattr(a, 'run'))

    def test_invalid_names_identifiers_and_unrequested_facts_refused(self):
        for name in ('', '  ', 'name\nother', 'a' * 121):
            with self.subTest(name=name), self.assertRaises(ValueError):
                AssessmentDraft(uid(), uid(), name, 'AE-OBJ-001', 'v1')
        project = uid()
        with self.assertRaises(ValueError):
            AssessmentDraft(project, project, 'test', 'AE-OBJ-001', 'v1')
        with self.assertRaises(ValueError):
            propose_mappings(['readback'], [CapabilityFact('write', 'x', 'source', Provenance.INFERRED)])
        with self.assertRaises(ValueError):
            propose_mappings(['readback', 'readback'], [])
        with self.assertRaises(ValueError):
            CapabilityFact('readback', 'x', 'source', 'declared')

    def test_no_unbounded_inputs(self):
        with self.assertRaises(ValueError):
            propose_mappings(['r' + str(i) for i in range(129)], [])
        with self.assertRaises(ValueError):
            propose_mappings(iter(['readback']), [])

if __name__ == '__main__':
    unittest.main()
