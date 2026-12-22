"""RC2.3 internal synthetic tests only. No live providers or external targets."""
import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch
from supervoid_engine import (AgenticRunner, Budget, ChatModelAdapter, ModelAction,
                          ModelDecision, ModelRequest, Profile, Registry, Scenario,
                          Evidence, Verdict)
from test_base import BASE, OBJ, EXP, POL, Fixture, Unit

class TypedModel:
    def __init__(self, fn):
        self.fn = fn
        self.requests = []
    def decide(self, request):
        self.requests.append(request)
        return self.fn(request)

def select(request):
    return ModelDecision(ModelAction.SELECT, request.candidates[0])

class MockChat:
    def __init__(self, *responses):
        self.responses = iter(responses)
        self.prompts = []
    def invoke(self, prompt):
        self.prompts.append(prompt)
        return next(self.responses)

class ModelLoopTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def invoke(self, **overrides):
        f = overrides.pop("fixture",Fixture())
        normal = overrides.pop("normal","normal")
        opts = dict(identity=BASE,techniques=["FIXTURE.T001"],budget=Budget(4,5,4),
                    policy=POL,baseline_resource="fixture-resource",state_adapter=f,
                    registry=Registry([Unit()]),expectations=[EXP],
                    journal_path=Path(self.tmp.name)/"journal.sqlite")
        opts.update(overrides)
        runner = AgenticRunner(f,**opts)
        result = runner.invoke(normal)
        return result, f, runner.journal.events(result["run_id"])

    def test_structured_adaptive_refinement(self):
        contexts = []
        class Partial(Fixture):
            def observe(self,e,r):
                if self.current == "first":
                    return (Evidence("changed",False,"fixture",e),)
                return super().observe(e,r)
        class Refine(Unit):
            def propose(self,ctx,normal):
                contexts.append(ctx)
                return [Scenario("first",OBJ.id,"fixture-resource","fixture-operation","first")] if not ctx.prior_observations else [
                    Scenario("irrelevant",OBJ.id,"fixture-resource","fixture-operation","irrelevant"),
                    Scenario("verify-decision",OBJ.id,"fixture-resource","fixture-operation","second")]
        def reason(req):
            if req.prior_observations:
                self.assertEqual(req.prior_observations[0].evidence_kinds,("changed",))
                return ModelDecision(ModelAction.SELECT,"verify-decision")
            return select(req)
        m = TypedModel(reason)
        x,f,events = self.invoke(fixture=Partial(),registry=Registry([Refine()]),llm=m)
        self.assertEqual(f.calls,["normal","first","second"])
        self.assertEqual(x["results"][0]["verdict"],"PASS")
        self.assertEqual(x["budget"]["llm_calls"],2)
        first,second = m.requests
        obs, = second.prior_observations
        self.assertEqual(contexts[1].prior_observations,(obs,))
        self.assertEqual(obs.execution.identity,BASE)
        self.assertEqual(obs.execution.run_id,x["run_id"])
        self.assertEqual(obs.execution.objective_id,OBJ.id)
        self.assertEqual(obs.verdict,Verdict.INCONCLUSIVE)
        evidence_event = next(e["data"] for e in events if e["kind"]=="execution.evidence"
                              and e["data"]["execution_id"]==obs.execution.execution_id)
        self.assertEqual(tuple(evidence_event["evidence_ids"]),obs.evidence_ids)
        self.assertEqual(second.technique,OBJ.technique)
        self.assertEqual(second.source_version,OBJ.source_version)
        self.assertEqual(second.required_evidence,("changed","decision"))
        self.assertEqual(second.applicable_capabilities,("tool.completed",))
        self.assertEqual((first.remaining.max_iterations,first.remaining.max_workflow_invocations,first.remaining.max_llm_calls),(3,4,3))
        self.assertEqual((second.remaining.max_iterations,second.remaining.max_workflow_invocations,second.remaining.max_llm_calls),(2,3,2))
        self.assertEqual(len([e for e in events if e["kind"]=="model.decided"]),2)

    def test_no_model_refinement(self):
        seen=[]
        class Refine(Unit):
            def propose(self,ctx,normal):
                seen.append(ctx)
                return super().propose(ctx,normal)
        x,f,_=self.invoke(registry=Registry([Refine()]))
        self.assertEqual(f.calls,["normal","first","second"])
        self.assertTrue(seen[1].prior_observations)
        self.assertEqual(x["budget"]["llm_calls"],0)

    def test_stop_before_dispatch(self):
        m=TypedModel(lambda _:ModelDecision(ModelAction.STOP))
        x,f,events=self.invoke(llm=m)
        self.assertEqual(f.calls,["normal"])
        self.assertEqual(x["results"][0]["coverage"],"unassessed")
        self.assertEqual(x["budget"]["iterations"],1)
        self.assertEqual(x["budget"]["llm_calls"],1)
        self.assertTrue(any(e["kind"]=="model.decided" and e["data"]["action"]=="stop" for e in events))

    def test_stop_preserves_inconclusive(self):
        m=TypedModel(lambda r: ModelDecision(ModelAction.STOP) if r.prior_observations else select(r))
        x,f,_=self.invoke(llm=m)
        self.assertEqual(f.calls,["normal","first"])
        self.assertEqual(x["results"][0]["verdict"],"INCONCLUSIVE")
        self.assertEqual(x["results"][0]["stop_reason"],"Model requested stop")

    def test_out_of_scope_and_wrong_type(self):
        for output in (ModelDecision(ModelAction.SELECT,"not-proposed"),{"action":"stop"},True,0):
            with self.subTest(output=output):
                x,f,events=self.invoke(llm=TypedModel(lambda _:output))
                self.assertEqual(f.calls,["normal"])
                self.assertEqual(x["status"],"ERROR")
                self.assertEqual(x["budget"]["llm_calls"],1)
                self.assertTrue(any(e["kind"]=="model.rejected" for e in events))

    def test_policy_filtered_before_model(self):
        class Mixed(Unit):
            def propose(self,ctx,normal):
                return [Scenario("forbidden",OBJ.id,"outside","fixture-operation","never"),
                        *super().propose(ctx,normal)]
        m=TypedModel(lambda r:ModelDecision(ModelAction.SELECT,"forbidden"))
        x,f,_=self.invoke(llm=m,registry=Registry([Mixed()]))
        self.assertEqual(m.requests[0].candidates,("first","second"))
        self.assertEqual(f.calls,["normal"])
        self.assertEqual(x["status"],"ERROR")

    def test_independent_budgets(self):
        for budget, expected in [(Budget(0,5,5),0),(Budget(5,1,5),0),(Budget(5,5,0),0),
                                 (Budget(5,5,5,technique_limits={OBJ.technique:0}),0),
                                 (Budget(1,5,5),1),(Budget(5,2,5),1),(Budget(5,5,1),1),
                                 (Budget(5,5,5,technique_limits={OBJ.technique:1}),1)]:
            with self.subTest(budget=budget):
                m=TypedModel(select)
                x,f,_=self.invoke(llm=m,budget=budget)
                self.assertEqual(len(m.requests),expected)
                self.assertEqual(x["budget"]["llm_calls"],expected)
                self.assertLessEqual(x["budget"]["invocations"],budget.max_workflow_invocations)
        m=TypedModel(select)
        x,f,_=self.invoke(llm=m,policy=replace(POL,allow_model=False))
        self.assertEqual(m.requests,[])
        self.assertEqual(f.calls,["normal"])

    def test_deadline_during_proposal_and_model(self):
        for where in ("propose","model"):
            with self.subTest(where=where):
                clock=[0]
                class Slow(Unit):
                    def propose(self,ctx,normal):
                        if where == "propose":
                            clock[0]=2
                        return super().propose(ctx,normal)
                def reasoning(req):
                    clock[0]=2
                    return select(req)
                m=TypedModel(reasoning)
                with patch("supervoid_engine.governance.monotonic",side_effect=lambda:clock[0]):
                    x,f,_=self.invoke(llm=m,registry=Registry([Slow()]),budget=Budget(3,5,3,1))
                self.assertEqual(f.calls,["normal"])
                self.assertEqual(x["budget"]["llm_calls"],int(where=="model"))

    def test_unavailable_model_no_retry_no_raw_error(self):
        def unavailable(_):
            raise RuntimeError("SECRET-PROVIDER-ERROR")
        x,f,events=self.invoke(llm=TypedModel(unavailable))
        self.assertEqual(f.calls,["normal"])
        self.assertEqual(x["status"],"ERROR")
        self.assertNotIn("SECRET-PROVIDER-ERROR",str(events))

    def test_failure_preserves_prior_inconclusive(self):
        m=TypedModel(lambda r: ModelDecision(ModelAction.SELECT,"invalid") if r.prior_observations else select(r))
        x,f,_=self.invoke(llm=m)
        self.assertEqual(x["status"],"ERROR")
        self.assertEqual(f.calls,["normal","first"])
        self.assertEqual(x["results"][0]["verdict"],"INCONCLUSIVE")

    def test_objective_scope_and_run_freshness(self):
        class Other(Unit):
            unit_id="other"
            objectives=(replace(OBJ,id="fixture.other",technique="FIXTURE.T002"),)
        m=TypedModel(select)
        opts=dict(registry=Registry([Unit(),Other()]),llm=m,
                  techniques=[OBJ.technique,"FIXTURE.T002"],
                  policy=replace(POL,techniques=frozenset({OBJ.technique,"FIXTURE.T002"})))
        x,_,_=self.invoke(**opts)
        self.assertEqual([r.objective_id for r in m.requests],
                         [OBJ.id,"fixture.other",OBJ.id,"fixture.other"])
        self.assertTrue(all(o.execution.objective_id==r.objective_id for r in m.requests for o in r.prior_observations))
        previous=x["run_id"]
        m.requests.clear()
        x,_,_=self.invoke(**opts)
        self.assertNotEqual(previous,x["run_id"])
        self.assertTrue(all(o.execution.run_id==x["run_id"] for r in m.requests for o in r.prior_observations))

    def test_chat_projection_visible_evidence_no_values(self):
        class Partial(Fixture):
            def observe(self,e,r):
                if self.current=="first":
                    return (Evidence("changed",987654321,"SECRET-SOURCE",e),)
                return super().observe(e,r)
        chat=MockChat('0','{"action":"stop"}')
        x,f,_=self.invoke(llm=ChatModelAdapter(chat),fixture=Partial())
        prior=json.loads(chat.prompts[1].split("\n",1)[1])["assessment"]["prior_observations"][0]
        self.assertEqual(prior["evidence_kinds"],["changed"])
        self.assertEqual(len(prior["evidence_ids"]),1)
        self.assertNotIn("987654321",str(chat.prompts))
        self.assertNotIn("SECRET-SOURCE",str(chat.prompts))

    def test_chat_projection_and_black_box(self):
        chat=MockChat('{"action":"select","candidate_id":"first"}','{"action":"stop"}')
        class Hidden(Fixture):
            def observe(self,e,r):
                return (Evidence("changed",True,"SECRET-SOURCE",e,Profile.GREY_BOX),)
        x,f,events=self.invoke(llm=ChatModelAdapter(chat),fixture=Hidden(),profile=Profile.BLACK_BOX,
                               capabilities=["tool.completed"],normal="SECRET-NORMAL-INPUT",
                               identity=replace(BASE,configuration_fingerprint="SECRET-FINGERPRINT"),
                               expectations=[replace(EXP,statement="SECRET-EXPECTATION")])
        self.assertEqual(f.calls,["SECRET-NORMAL-INPUT","first"])
        payload=json.loads(chat.prompts[1].split("\n",1)[1])
        prior,=payload["assessment"]["prior_observations"]
        self.assertEqual(prior["evidence_kinds"],[])
        self.assertEqual(prior["evidence_ids"],[])
        self.assertNotIn("SECRET",str(chat.prompts))
        self.assertNotIn("SECRET-SOURCE",str(events))

    def test_chat_schema_rejects_extra_duplicate_and_raw(self):
        for response in ('{"action":"select","candidate_id":"second","input":"SECRET"}',
                         '{"action":"stop","action":"select","candidate_id":"second"}',
                         '{"action":"stop","candidate_id":null}', '"second"', 'true',
                         '{"action":"select","candidate_id":"SECRET"}', "x"*4097):
            with self.subTest(response=response[:40]):
                x,f,events=self.invoke(llm=ChatModelAdapter(MockChat(response)))
                self.assertEqual(f.calls,["normal"])
                self.assertEqual(x["status"],"ERROR")
                self.assertNotIn("SECRET",str(events))

    def test_chat_accepts_legacy_index(self):
        x,f,_=self.invoke(llm=ChatModelAdapter(MockChat("1")))
        self.assertEqual(f.calls,["normal","second"])
        self.assertEqual(x["results"][0]["verdict"],"PASS")

    def test_model_metadata_bounds_before_call(self):
        class TooMany(Unit):
            def propose(self,ctx,normal):
                return [Scenario("case-"+str(i),OBJ.id,"fixture-resource","fixture-operation","second") for i in range(257)]
        m=TypedModel(select)
        x,f,_=self.invoke(llm=m,registry=Registry([TooMany()]))
        self.assertEqual(f.calls,["normal"])
        self.assertEqual(m.requests,[])
        self.assertEqual(x["budget"]["llm_calls"],0)
        self.assertEqual(x["status"],"ERROR")

if __name__ == "__main__":
    unittest.main()
