"""Synthetic extension, never shipped in the base wheel."""
from supervoid_engine import Objective, Scenario, Evaluation, Verdict
class FixtureExtension:
    api_version=1
    unit_id="installed-fixture"
    version="1"
    objectives=(Objective("installed.objective","FIXTURE.INSTALLED","urn:fixture:installed",
                          "1","Synthetic installed unit",frozenset(),frozenset({"checked"}),
                          "installed.rule","Fixture only"),)
    objective_ids=("installed.objective",)
    def propose(self, context, normal_input):
        return [Scenario("installed-check",context.objective.id,"fixture-resource",
                         "fixture-operation",normal_input)]
    def evaluate(self, context, scenario, evidence):
        return Evaluation(Verdict.PASS,"Synthetic observation",frozenset({"checked"}))
