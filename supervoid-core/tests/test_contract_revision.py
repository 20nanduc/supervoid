"""RC2.1 contract conformance; no real techniques, network or external agents."""
import json
import unittest
from copy import deepcopy
from dataclasses import asdict, replace
from supervoid_engine import *
from supervoid_engine.governance import BudgetController, Denied
from supervoid_engine.knowledge import TargetWorkflowModel

IDENTITY = Identity("fixture-app", "1", "test")
OTHER = Identity("unrelated-app", "1", "test")
RUN = ExecutionRef(IDENTITY, "run-1", "execution-1", ExecutionPhase.ASSESSMENT,
                   "objective-1", "case-1", 1)
BASELINE = ExecutionRef(IDENTITY, "run-1", "baseline-1", ExecutionPhase.BASELINE)
OBJ = Objective("objective-1", "FIXTURE.ONLY", "urn:fixture", "1", "Fixture",
                {"read"}, {"effect"}, "requirement-1", "Fixture only")
EXP = Expectation("requirement-1", "fixture", "Synthetic requirement")

def summary(ref=RUN, profile=Profile.GREY_BOX):
    return ObservationSummary(ref, Verdict.INCONCLUSIVE, ["e-1"], ["effect"], profile)

class Contracts(unittest.TestCase):
    def test_budget_snapshot_and_copy(self):
        limits = {"FIXTURE.ONLY": 1}
        budget = Budget(3, 3, technique_limits=limits)
        limits["FIXTURE.ONLY"] = 99
        self.assertEqual(budget.technique_limits["FIXTURE.ONLY"], 1)
        with self.assertRaises(TypeError):
            budget.technique_limits["FIXTURE.ONLY"] = 3
        self.assertEqual(deepcopy(budget), budget)
        controller = BudgetController(budget)
        controller.cycle("FIXTURE.ONLY")
        with self.assertRaises(Denied):
            controller.cycle("FIXTURE.ONLY")

    def test_budget_invalid_keys_and_types(self):
        for invalid in ({None: 1}, {"": 1}, {"x": True}, {"x": -1}, ["x"]):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                Budget(1, 1, technique_limits=invalid)

    def test_policy_snapshot(self):
        resources = {"fixture"}
        operations = ["baseline"]
        p = Policy("fixture-app", "test", ["FIXTURE.ONLY"], resources, operations)
        resources.add("other")
        operations.append("other")
        self.assertEqual(p.resources, {"fixture"})
        self.assertEqual(p.operations, {"baseline"})
        with self.assertRaises(ValueError):
            replace(p, techniques="FIXTURE.ONLY")
        with self.assertRaises(ValueError):
            replace(p, application_id=1)

    def test_objective_nested_snapshot(self):
        allowed = {"effect": {"yes", "no"}}
        caps = ["read"]
        obj = replace(OBJ, evidence_string_values=allowed, capabilities=caps)
        allowed["effect"].add("other")
        caps.append("write")
        self.assertEqual(obj.evidence_string_values["effect"], {"yes", "no"})
        self.assertEqual(obj.capabilities, {"read"})
        with self.assertRaises(TypeError):
            obj.evidence_string_values["effect"] = frozenset()
        self.assertEqual(deepcopy(obj), obj)
        with self.assertRaises(ValueError):
            replace(obj, evidence_string_values={"unknown": {"no"}})

    def test_invalid_legacy_contracts(self):
        for build in (lambda: Identity(" ", "1", "test"),
                      lambda: Expectation("", "fixture", "rule"),
                      lambda: replace(OBJ, required_evidence=set()),
                      lambda: Scenario("", "o", "r", "op", {}),
                      lambda: Evidence("effect", {}, "fixture", "ex"),
                      lambda: Fact("read", "fake", "fixture")):
            with self.subTest(build=build), self.assertRaises(ValueError):
                build()

    def test_unknown_fact_does_not_establish_capability(self):
        model = TargetWorkflowModel()
        model._facts.extend([Fact("read", "unknown", "fixture"), Fact("write", "inferred", "fixture")])
        self.assertFalse(model.capabilities)
        model.observe("read", "fixture")
        self.assertEqual(model.capabilities, {"read"})

    def test_execution_phase_and_correlation(self):
        self.assertIsNone(BASELINE.iteration)
        for changes in ({"objective_id": None}, {"iteration": True}, {"iteration": 0},
                        {"phase": ExecutionPhase.BASELINE}, {"execution_id": ""}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                replace(RUN, **changes)

    def test_structured_events_are_ordered_and_scoped(self):
        e = RuntimeEvent(RUN, "event-1", 0, "lifecycle.start", "fixture")
        end = replace(e, event_id="event-2", sequence=1, kind="lifecycle.end")
        event_list = [e, end]
        execution = StructuredExecution(RUN, ExecutionStatus.COMPLETE, event_list)
        event_list.clear()
        self.assertEqual(execution.events, (e, end))
        for events in ([end, e], [e, e], [e, replace(end, execution=BASELINE)]):
            with self.subTest(events=events), self.assertRaises(ValueError):
                StructuredExecution(RUN, "COMPLETE", events)
        self.assertFalse(e.visible_in(Profile.BLACK_BOX))
        self.assertTrue(e.visible_in(Profile.WHITE_BOX))
        self.assertEqual(json.loads(json.dumps(asdict(execution)))["status"], "COMPLETE")

    def test_evidence_provenance_and_full_correlation(self):
        obs = Evidence("effect", False, "fixture-state", RUN.execution_id, Profile.BLACK_BOX)
        record = EvidenceRecord("e-1", RUN, obs, EvidenceOrigin.INDEPENDENT_READBACK, 0,
                                resource_id="fixture")
        self.assertTrue(record.matches(RUN, Profile.BLACK_BOX))
        for ref in (replace(RUN, identity=OTHER), replace(RUN, run_id="other"),
                    replace(RUN, objective_id="other"), replace(RUN, execution_id="other")):
            self.assertFalse(record.matches(ref, Profile.WHITE_BOX))
        with self.assertRaises(ValueError):
            replace(record, observation=replace(obs, execution_id="other"))
        with self.assertRaises(ValueError):
            replace(record, resource_id=None)
        grey = replace(record, observation=replace(obs, visibility=Profile.GREY_BOX))
        self.assertFalse(grey.matches(RUN, Profile.BLACK_BOX))

    def test_context_snapshot_and_scope(self):
        history = [Verdict.INCONCLUSIVE]
        obs = [summary()]
        ctx = AssessmentContext(OBJ, [Fact("read", "declared", "fixture")], EXP,
                                history, Profile.GREY_BOX, [["effect"]], obs, IDENTITY, "run-1")
        history.clear()
        obs.clear()
        self.assertEqual(ctx.prior_verdicts, (Verdict.INCONCLUSIVE,))
        self.assertEqual(ctx.prior_observations, (summary(),))
        with self.assertRaises(ValueError):
            replace(ctx, profile=Profile.BLACK_BOX)
        with self.assertRaises(ValueError):
            replace(ctx, identity=OTHER)
        with self.assertRaises(ValueError):
            replace(ctx, run_id="other")
        with self.assertRaises(ValueError):
            replace(ctx, expectation=replace(EXP, id="other"))

    def test_model_request_bounds(self):
        candidates = ["case-2", "case-3"]
        req = ModelRequest("model-req", IDENTITY, RUN.run_id, OBJ.id, candidates,
                           Profile.GREY_BOX, Budget(3, 4, 2), [summary()])
        candidates.clear()
        self.assertTrue(req.accepts(ModelDecision("select", "case-2")))
        self.assertFalse(req.accepts(ModelDecision("select", "unlisted")))
        self.assertTrue(req.accepts(ModelDecision("stop")))
        self.assertFalse(req.accepts({"action": "select", "candidate_id": "case-2"}))
        for changes in ({"candidates": ["x", "x"]}, {"candidates": []},
                        {"identity": OTHER}, {"profile": Profile.BLACK_BOX}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                replace(req, **changes)
        with self.assertRaises(ValueError):
            ModelDecision("stop", "case-2")

    def test_intervention_exact_structural_match(self):
        req = InterventionRequest("request-1", RUN, "FIXTURE.ONLY", "fixture",
                                  "fixture-operation", "a"*64)
        decision = AuthorizationDecision("decision-1", req, "p1", True, "allowed")
        self.assertTrue(decision.matches(req, "p1"))
        for changes in ({"operation": "other"}, {"resource_id": "other"},
                        {"input_digest": "b"*64}, {"execution": replace(RUN, run_id="other")}):
            self.assertFalse(decision.matches(replace(req, **changes), "p1"))
        self.assertFalse(decision.matches(req, "p2"))
        self.assertFalse(replace(decision, allowed=False).matches(req, "p1"))
        with self.assertRaises(ValueError):
            replace(req, execution=BASELINE)
        with self.assertRaises(ValueError):
            replace(req, input_digest="invalid")

    def test_state_session_and_receipt_scope(self):
        resources = ["fixture", "checkpoint"]
        session = StateSession("session-1", IDENTITY, RUN.run_id, resources)
        resources.append("other")
        self.assertNotIn("other", session.resources)
        receipt = StateReceipt(session, RUN, "fixture", "prepare", True, ["e-1"])
        self.assertTrue(receipt.verified)
        for changes in ({"resource_id": "other"}, {"execution": replace(RUN, identity=OTHER)},
                        {"evidence_ids": []}, {"verified": 1}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                replace(receipt, **changes)
        self.assertFalse(replace(receipt, verified=False, evidence_ids=[]).verified)

    def test_stub_protocol_conformance(self):
        # Structural interfaces are exercised with fixture-only implementations.
        class MockModel:
            def decide(self, request: ModelRequest) -> ModelDecision:
                return ModelDecision(ModelAction.SELECT, request.candidates[0])
        class MockAdapter:
            def execute(self, input_data, config, execution):
                return StructuredExecution(execution, ExecutionStatus.COMPLETE)
        class MockState:
            def prepare(self, session, execution, resource_id):
                return StateReceipt(session, execution, resource_id, StateOperation.PREPARE, True, ("e",))
            def observe(self, session, execution, resource_id):
                return (EvidenceRecord("e", execution, Evidence("effect", False, "fixture",
                    execution.execution_id), EvidenceOrigin.INDEPENDENT_READBACK, 0, resource_id=resource_id),)
            def verify(self, session, execution, resource_id):
                return replace(self.prepare(session, execution, resource_id), operation=StateOperation.VERIFY)
            def cleanup(self, session, execution, resource_id):
                return replace(self.prepare(session, execution, resource_id), operation=StateOperation.CLEANUP)
        model: StructuredAssessmentModel = MockModel()
        adapter: StructuredExecutionAdapter = MockAdapter()
        state: SessionStateAdapter = MockState()
        request = ModelRequest("req", IDENTITY, "run-1", OBJ.id, ("case-2",), Profile.GREY_BOX, Budget(1, 1, 1))
        self.assertTrue(request.accepts(model.decide(request)))
        self.assertEqual(adapter.execute({}, None, RUN).execution, RUN)
        session = StateSession("s", IDENTITY, RUN.run_id, {"fixture"})
        self.assertTrue(state.prepare(session, RUN, "fixture").verified)
        self.assertTrue(state.observe(session, RUN, "fixture")[0].matches(RUN, Profile.GREY_BOX))
        self.assertEqual(state.verify(session, RUN, "fixture").operation, StateOperation.VERIFY)
        self.assertEqual(state.cleanup(session, RUN, "fixture").operation, StateOperation.CLEANUP)

if __name__ == "__main__":
    unittest.main()
