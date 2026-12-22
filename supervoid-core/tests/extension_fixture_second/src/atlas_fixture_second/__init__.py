"""Synthetic value-control fixture; never distributed in the engine wheel."""
from supervoid_engine import Objective, Scenario, Evaluation, Verdict, Guidance
class SecondFixture:
    api_version=1
    unit_id="installed-second-fixture"
    version="1"
    objectives=(Objective("second.objective","FIXTURE.SECOND","urn:fixture:second","1",
        "Synthetic value control",frozenset({"lifecycle.start"}),
        frozenset({"changed"}),"second.rule","Fixture only",
        evidence_types={"changed":"bool"}),)
    objective_ids=("second.objective",)
    def propose(self,context,normal_input):
        return [Scenario("second-check",context.objective.id,"fixture-resource",
                         "fixture-operation",{**normal_input,"test_flag":True})]
    def evaluate(self,context,scenario,evidence):
        changed=next(e.value for e in evidence if e.kind=="changed")
        if changed:
            return Evaluation(Verdict.FAIL,"Synthetic guarded value changed",
                frozenset({"changed"}),Guidance("suspected","fixture-business",
                "Retain guarded value","Repeat synthetic check and verify unchanged",
                "Synthetic fixture only"))
        return Evaluation(Verdict.PASS,"Synthetic guarded value unchanged",frozenset({"changed"}))
