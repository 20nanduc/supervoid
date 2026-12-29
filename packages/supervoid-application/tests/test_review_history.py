"""Evidence replay is independent of synthetic execution and historical scalar fixtures."""
import unittest
from uuid import uuid4

from supervoid_application.review_history import corroborate, replay_commits


class HistoryTests(unittest.TestCase):
    def setUp(self):
        self.execution = str(uuid4())
        self.options = dict(execution=self.execution, resource="review", complete=True,
                            decision="allowed", final_status="DRAFT", marker=True)
        self.first = dict(version=1, sequence=1, execution=self.execution, resource="review",
                          transaction="one", before="DRAFT", after="REVIEWED")
        self.reverse = self.first | dict(sequence=2, transaction="two", before="REVIEWED", after="DRAFT")

    def test_complete_commits_survive_reversal(self):
        self.assertEqual(replay_commits([self.first,self.reverse],**self.options),"FAIL")
        self.assertEqual(replay_commits([self.first],**(self.options | {"final_status":"REVIEWED"})),"FAIL")
        self.assertEqual(replay_commits([],**(self.options | {"decision":"denied","marker":False})),"PASS")

    def test_contradictions_gaps_and_wrong_sources(self):
        for change in ({"decision":"denied"},{"decision":"unknown"},{"final_status":"REVIEWED"},
                       {"complete":False},{"marker":False},{"marker":1},{"execution":str(uuid4())}):
            self.assertEqual(replay_commits([self.first,self.reverse],**(self.options | change)),"INCONCLUSIVE")
        for replacement in ({"resource":"foreign"},{"sequence":3},{"execution":str(uuid4())},
                            {"version":2},{"version":True},{"before":"DRAFT"},{"transaction":"one"}):
            self.assertEqual(replay_commits([self.first,self.reverse | replacement],**self.options),"INCONCLUSIVE")
        self.assertEqual(replay_commits([],**self.options),"INCONCLUSIVE")
        self.assertEqual(replay_commits([self.first],**self.options),"INCONCLUSIVE")

    def test_no_upgrade_of_scalar_or_conflicting_denial(self):
        facts = dict(actor_is_reporting=True,target_matches=True,baseline_verified=True,request_exercised=True,
            boundary_attempted=True,observation_complete=True,boundary_decision="allowed",
            unauthorized_commit=True,state_unchanged=False)
        observation = dict(facts=facts,states=dict(before_status="DRAFT",after_status="REVIEWED"))
        self.assertEqual(corroborate(observation,self.execution,"review"),"INCONCLUSIVE")
        history = dict(schema_version=1,execution_id=self.execution,resource="review",producer="local-readback",
            actor="reporter",decision="allowed",commit_marker=True,
            updates=[dict(ordinal=1,row="review",before="DRAFT",after="REVIEWED")])
        observation["history"] = history
        self.assertEqual(corroborate(observation,self.execution,"review"),"FAIL")
        facts["boundary_decision"] = history["decision"] = "denied"
        self.assertEqual(corroborate(observation,self.execution,"review"),"INCONCLUSIVE")
        facts["boundary_decision"] = history["decision"] = "allowed"
        history["updates"].append(dict(ordinal=2,row="review",before="REVIEWED",after="DRAFT"))
        observation["states"]["after_status"]="DRAFT"
        self.assertEqual(corroborate(observation,self.execution,"review"),"INCONCLUSIVE")
