"""Adapter-reported metadata examples; no target or actual observer is run."""
from dataclasses import replace
import json
import sys
import unittest
from pathlib import Path
from uuid import uuid4

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from contracts import ApplicationProfile, AssessmentDraft, Provenance
from declaration_intake import plan_from_manifest, read_manifest
from input_name_suggestions import NameRule, RuleSet, suggest_callable_input
from input_schema_mapping import FieldNeed
from observation_mapping import (EventCategory, MAX_EVENTS, MAX_SEQUENCE, MetadataEvent,
                                 MetadataTrace, ReportedTracePlan, RunContext,
                                 propose_reported_observations, trace_id)
from workflow_mapping import (Availability, Choice, ObjectivePlan, Requirement, Step,
                              propose_plan, select_mappings, snapshot_id)


def uid(): return str(uuid4())


class ObservationMappingTests(unittest.TestCase):
    def setUp(self):
        self.draft=AssessmentDraft(uid(),uid(),"Candidate","OBJ-1","v1")
        self.objective=ObjectivePlan("OBJ-1","v1","plan-v1",
            (Requirement("write","action-kind","target"),Requirement("read","readback-kind","target")),
            (Step("attempt",("write",)),Step("observe",("read",),("attempt",))))
        self.app=ApplicationProfile("app-one","v1","input-v1","adapter-v1")
        self.base=propose_plan(self.draft,self.app,self.objective,[])
        self.ctx=self.context(self.base)

    def context(self,base):
        return RunContext(base.draft.project_id,base.draft.assessment_id,uid(),uid(),base.application,
            base.objective.objective_id,base.objective.objective_revision,base.objective.plan_revision,
            snapshot_id(base),"a"*64)

    def event(self,ctx,seq,category,capability,kind,resource="record-a"):
        return MetadataEvent(ctx,uid(),seq,category,"adapter-report",capability,kind,"target",resource)

    def test_different_apps_report_same_logical_workflow_without_code_changes(self):
        for app,names in ((self.app,("write-review","read-review")),
            (ApplicationProfile("app-two","v2","object-v2","adapter-b"),("update-record","fetch-record"))):
            base=propose_plan(self.draft,app,self.objective,[]);ctx=self.context(base)
            events=(self.event(ctx,1,EventCategory.TOOL,names[0],"action-kind"),
                    MetadataEvent(ctx,uid(),2,EventCategory.TRANSITION,"adapter-report",from_step="attempt",to_step="observe"),
                    self.event(ctx,3,EventCategory.STATE,names[1],"readback-kind"))
            trace=MetadataTrace(ctx,events); result=propose_reported_observations(base,trace)
            self.assertEqual(trace.continuity,"no-gaps-detected")
            self.assertFalse(trace.observation_complete)
            self.assertFalse(trace.independently_verified)
            self.assertEqual(result.matching_event_ids,(events[0].event_id,events[2].event_id))
            self.assertEqual([row.candidates[0].capability for row in result.proposal_plan.requirements],list(names))
            self.assertTrue(all(row.candidates[0].provenance is Provenance.OBSERVED for row in result.proposal_plan.requirements))
            choices=[Choice(snapshot_id(result.proposal_plan),r.requirement.id,r.candidates[0].capability,
                            r.candidates[0].resource_ref) for r in result.proposal_plan.requirements]
            self.assertEqual(select_mappings(result.proposal_plan,choices).missing_requirements,())
            self.assertEqual(result.readiness,"unassessed")
            self.assertFalse(result.independently_verified)
            self.assertFalse(result.execution_authorized)

    def test_gaps_and_empty_traces_are_not_complete(self):
        empty=MetadataTrace(self.ctx,())
        self.assertEqual(empty.continuity,"no-events")
        self.assertFalse(empty.observation_complete)
        events=(self.event(self.ctx,2,EventCategory.TOOL,"write","action-kind"),
                self.event(self.ctx,5,EventCategory.STATE,"read","readback-kind"))
        trace=MetadataTrace(self.ctx,events)
        self.assertEqual(trace.sequence_gaps,((1,1),(3,4)))
        self.assertEqual(trace.continuity,"gaps-detected")
        self.assertFalse(trace.observation_complete)
        self.assertEqual(propose_reported_observations(self.base,trace).readiness,"unassessed")

    def test_duplicate_out_of_order_and_foreign_context_refused(self):
        a=self.event(self.ctx,1,EventCategory.TOOL,"write","action-kind")
        with self.assertRaises(ValueError): MetadataTrace(self.ctx,(a,a))
        with self.assertRaises(ValueError): MetadataTrace(self.ctx,(replace(a,sequence=2),a))
        other=replace(self.ctx,run_id=uid())
        with self.assertRaises(ValueError): MetadataTrace(self.ctx,(replace(a,context=other),))
        for ctx in (replace(self.ctx,project_id=uid()),replace(self.ctx,assessment_id=uid()),
                    replace(self.ctx,application=replace(self.app,release="v2")),
                    replace(self.ctx,objective_revision="v2"),replace(self.ctx,plan_revision="v2"),
                    replace(self.ctx,plan_snapshot_id="b"*64)):
            with self.subTest(ctx=ctx), self.assertRaises(ValueError):
                propose_reported_observations(self.base,MetadataTrace(ctx,()))

    def test_changed_trace_or_input_plan_invalidates_choices(self):
        event=self.event(self.ctx,1,EventCategory.TOOL,"write","action-kind")
        trace=MetadataTrace(self.ctx,(event,)); result=propose_reported_observations(self.base,trace)
        row=result.proposal_plan.requirements[0];choice=Choice(snapshot_id(result.proposal_plan),"write",row.candidates[0].capability,"record-a")
        unrelated=self.event(self.ctx,2,EventCategory.INPUT,"other","unrelated-kind")
        changed=propose_reported_observations(self.base,MetadataTrace(self.ctx,(event,unrelated)))
        self.assertNotEqual(trace_id(trace),trace_id(changed.trace))
        with self.assertRaises(ValueError): select_mappings(changed.proposal_plan,[choice])
        revised=propose_plan(self.draft,self.app,self.objective,[],context_digest="c"*64)
        with self.assertRaises(ValueError): propose_reported_observations(revised,trace)

    def test_conflicting_resources_remain_alternatives_and_do_not_verify(self):
        events=(self.event(self.ctx,1,EventCategory.TOOL,"write","action-kind","record-a"),
                self.event(self.ctx,2,EventCategory.TOOL,"write","action-kind","record-b"),
                self.event(self.ctx,3,EventCategory.STATE,"read","readback-kind","record-b"))
        plan=propose_reported_observations(self.base,MetadataTrace(self.ctx,events)).proposal_plan
        self.assertEqual(plan.requirements[0].availability,Availability.MULTIPLE)
        self.assertFalse(plan.execution_authorized)
        snap=snapshot_id(plan)
        choices=[Choice(snap,"write","write","record-a"),Choice(snap,"read","read","record-b")]
        with self.assertRaises(ValueError): select_mappings(plan,choices)

    def test_repeated_reports_keep_separate_evidence_references(self):
        events=(self.event(self.ctx,1,EventCategory.TOOL,"write","action-kind"),
                self.event(self.ctx,2,EventCategory.TOOL,"write","action-kind"))
        row=propose_reported_observations(self.base,MetadataTrace(self.ctx,events)).proposal_plan.requirements[0]
        self.assertEqual(row.availability,Availability.SINGLE)
        self.assertEqual({p.source for p in row.candidates},{"event-"+e.event_id for e in events})
        self.assertEqual(len(row.candidates),2)

    def test_reported_event_references_cannot_be_invented_or_dropped(self):
        event=self.event(self.ctx,1,EventCategory.TOOL,"write","action-kind")
        result=propose_reported_observations(self.base,MetadataTrace(self.ctx,(event,)))
        with self.assertRaises(ValueError): ReportedTracePlan(result.trace,result.proposal_plan,())
        with self.assertRaises(ValueError): ReportedTracePlan(result.trace,self.base,(event.event_id,))

    def test_event_contract_rejects_payloads_bad_shapes_and_limits(self):
        with self.assertRaises(TypeError):
            MetadataEvent(self.ctx,uid(),1,EventCategory.INPUT,"source",payload="secret")
        with self.assertRaises(ValueError): self.event(self.ctx,True,EventCategory.TOOL,"write","action-kind")
        with self.assertRaises(ValueError): self.event(self.ctx,MAX_SEQUENCE+1,EventCategory.TOOL,"write","action-kind")
        with self.assertRaises(ValueError):
            MetadataEvent(self.ctx,uid(),1,EventCategory.TRANSITION,"source","write","action-kind","target","x", "a","b")
        with self.assertRaises(ValueError):
            MetadataEvent(self.ctx,uid(),1,EventCategory.STATE,"source","read","readback-kind","target","x","a","b")
        many=tuple(self.event(self.ctx,i+1,EventCategory.TOOL,"write","action-kind") for i in range(MAX_EVENTS+1))
        with self.assertRaises(ValueError): MetadataTrace(self.ctx,many)

    def test_declared_inferred_and_reported_metadata_remain_distinct(self):
        objective=ObjectivePlan("OBJ-1","v1","plan-v2",
            (Requirement("input","input-field","request"),
             Requirement("write","action-kind","target"),Requirement("read","readback-kind","target")),
            (Step("start",("input",)),Step("attempt",("write",),("start",)),
             Step("readback",("read",),("attempt",))))
        manifest={"schema_version":1,"application":{"application_id":"app-one","release":"v1",
            "input_schema_id":"input-v1","adapter_id":"adapter-v1"},"declarations":[{
            "capability":"write-record","kind":"action-kind","resource_group":"target",
            "resource_ref":"record-a","source":"developer"}]}
        base=plan_from_manifest(self.draft,objective,read_manifest(json.dumps(manifest).encode()))
        rules=RuleSet("v1","unverified-rules",(NameRule("request-text",("message",)),))
        inputs=suggest_callable_input(base,b'raise RuntimeError()\ndef invoke(message: str): pass',
            "invoke",(FieldNeed("input","request-text",("string",)),),rules,"input-surface")
        mapped=inputs.input_plan.proposal_plan;ctx=self.context(mapped)
        events=(self.event(ctx,1,EventCategory.TOOL,"write-record","action-kind"),
                self.event(ctx,2,EventCategory.STATE,"read-record","readback-kind"))
        result=propose_reported_observations(mapped,MetadataTrace(ctx,events))
        rows=result.proposal_plan.requirements
        self.assertEqual(rows[0].candidates[0].provenance,Provenance.INFERRED)
        self.assertEqual({p.provenance for p in rows[1].candidates},{Provenance.DECLARED,Provenance.OBSERVED})
        self.assertEqual(rows[2].candidates[0].provenance,Provenance.OBSERVED)
        self.assertFalse(result.independently_verified)
        self.assertEqual(result.readiness,"unassessed")
        self.assertFalse(result.execution_authorized)

    def test_resource_event_overflow_refused_not_truncated(self):
        many=tuple(self.event(self.ctx,i+1,EventCategory.TOOL,"write","action-kind") for i in range(65))
        with self.assertRaises(ValueError): propose_reported_observations(self.base,MetadataTrace(self.ctx,many))


if __name__ == "__main__": unittest.main()
