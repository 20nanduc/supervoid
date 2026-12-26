"""Inert planning contracts; no agent is invoked or capability verified."""
import sys
import unittest
from pathlib import Path
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from contracts import ApplicationProfile, AssessmentDraft, Provenance
from workflow_mapping import (Availability, Choice, MappingDraft, ObjectivePlan, Proposal,
                              Requirement, RequirementProposals, Step, propose_plan,
                              select_mappings, snapshot_id)


def uid(): return str(uuid4())


class WorkflowMappingTests(unittest.TestCase):
    def setUp(self):
        self.template = ObjectivePlan("OBJ-1", "rev-1", "plan-1",
            (Requirement("input", "input-kind", "input-surface"),
             Requirement("write", "action-kind", "protected-record"),
             Requirement("read", "readback-kind", "protected-record")),
            (Step("start", ("input",)), Step("attempt", ("write",), ("start",)),
             Step("observe", ("read",), ("attempt",))))
        self.draft = AssessmentDraft(uid(), uid(), "Candidate", "OBJ-1", "rev-1")
        self.one = ApplicationProfile("app-one", "r1", "message-v1", "langgraph-v1")
        self.two = ApplicationProfile("app-two", "r8", "object-v3", "http-adapter-v1")

    def facts(self, app, names, resource="record-a"):
        return [Proposal(app, "input", "input-kind", "input-surface", names[0], "input-a", "declaration", Provenance.DECLARED),
                Proposal(app, "write", "action-kind", "protected-record", names[1], resource, "inference", Provenance.INFERRED),
                Proposal(app, "read", "readback-kind", "protected-record", names[2], resource, "observation", Provenance.OBSERVED)]

    def choices(self, plan, facts):
        snap = snapshot_id(plan)
        return [Choice(snap, f.requirement_id, f.capability, f.resource_ref) for f in facts]

    def test_same_multistep_plan_maps_distinct_apps_without_changing_it(self):
        for app,names in ((self.one,("message", "set-review", "read-review")),
                          (self.two,("payload", "update-item", "fetch-item"))):
            facts = self.facts(app,names)
            plan = propose_plan(self.draft, app, self.template, facts)
            selection = select_mappings(plan, self.choices(plan,facts))
            self.assertEqual(selection.missing_requirements, ())
            self.assertEqual(tuple(s.id for s in plan.objective.steps), ("start","attempt","observe"))
            self.assertEqual(selection.readiness, "unassessed")
            self.assertFalse(selection.execution_authorized)
            self.assertFalse(hasattr(selection,"run"))
            self.assertEqual(plan.requirements[1].candidates[0].provenance, Provenance.INFERRED)

    def test_missing_and_multiple_candidates_stay_unverified(self):
        facts = self.facts(self.one,("message","set-review","read-review"))[:2]
        facts.append(Proposal(self.one,"write","action-kind","protected-record", "other-write",
                              "record-a","trace",Provenance.OBSERVED))
        plan = propose_plan(self.draft,self.one,self.template,facts)
        self.assertEqual(plan.requirements[1].availability,Availability.MULTIPLE)
        self.assertEqual(plan.requirements[2].availability,Availability.MISSING)
        selection = select_mappings(plan,self.choices(plan,facts[:2]))
        self.assertEqual(selection.missing_requirements,("read",))
        self.assertEqual(selection.readiness,"unassessed")

        same_option = self.facts(self.one,("message","set-review","read-review"))
        same_option.append(Proposal(self.one,"write","action-kind","protected-record", "set-review",
                                    "record-a","trace",Provenance.OBSERVED))
        same_plan = propose_plan(self.draft,self.one,self.template,same_option)
        self.assertEqual(same_plan.requirements[1].availability,Availability.SINGLE)
        self.assertEqual(len(same_plan.requirements[1].candidates),2)

    def test_foreign_scope_and_unrequested_or_wrong_kind_are_refused(self):
        for fact in (
            self.facts(self.two,("m","a","r"))[0],
            Proposal(self.one,"unknown","input-kind","input-surface","m","input-a","source",Provenance.DECLARED),
            Proposal(self.one,"write","input-kind","protected-record","m","record-a","source",Provenance.DECLARED),
            Proposal(self.one,"write","action-kind","wrong-group","m","record-a","source",Provenance.DECLARED)):
            with self.subTest(fact=fact), self.assertRaises(ValueError):
                propose_plan(self.draft,self.one,self.template,[fact])
        foreign = AssessmentDraft(uid(),uid(),"Candidate","OBJ-2","rev-1")
        with self.assertRaises(ValueError): propose_plan(foreign,self.one,self.template,[])

    def test_stale_unproposed_or_cross_resource_choices_refused(self):
        facts = self.facts(self.one,("message","set-review","read-review"))
        plan = propose_plan(self.draft,self.one,self.template,facts)
        choices = self.choices(plan,facts)
        updated = propose_plan(self.draft,self.one,self.template,facts + [
            Proposal(self.one,"write","action-kind","protected-record","other-write","record-a","new",Provenance.DECLARED)])
        with self.assertRaises(ValueError): select_mappings(updated,choices)
        other_draft = AssessmentDraft(uid(),uid(),"Candidate","OBJ-1","rev-1")
        changed_assessment = propose_plan(other_draft,self.one,self.template,facts)
        with self.assertRaises(ValueError): select_mappings(changed_assessment,choices)
        with self.assertRaises(ValueError):
            select_mappings(plan,[Choice(snapshot_id(plan),"write","not-proposed","record-a")])
        mismatched = self.facts(self.one,("message","set-review","read-review"))
        mismatched[2] = Proposal(self.one,"read","readback-kind","protected-record","read-review",
                                 "record-b","trace",Provenance.OBSERVED)
        other_plan = propose_plan(self.draft,self.one,self.template,mismatched)
        with self.assertRaises(ValueError): select_mappings(other_plan,self.choices(other_plan,mismatched))

    def test_many_choices_supported_when_objective_explicitly_allows_them(self):
        template = ObjectivePlan("OBJ-1","rev-1","many-v1",
            (Requirement("tools","action-kind","resource-a",2,2),), (Step("test",("tools",)),))
        facts = [Proposal(self.one,"tools","action-kind","resource-a",name,"resource-1","source",Provenance.DECLARED)
                 for name in ("tool-a","tool-b")]
        plan = propose_plan(self.draft,self.one,template,facts)
        self.assertEqual(select_mappings(plan,self.choices(plan,facts[:1])).missing_requirements,("tools",))
        self.assertEqual(select_mappings(plan,self.choices(plan,facts)).missing_requirements,())
        with self.assertRaises(ValueError): select_mappings(plan,self.choices(plan,facts+[facts[0]]))

    def test_invalid_graphs_and_unbounded_inputs_are_refused(self):
        req = (Requirement("req","kind","resource"),)
        for steps in ((Step("a",("req",),("missing",)),),
                      (Step("a",("req",),("b",)),Step("b",(),("a",))),
                      (Step("a",(),()),)):
            with self.subTest(steps=steps), self.assertRaises(ValueError):
                ObjectivePlan("OBJ-1","rev-1","p1",req,steps)
        with self.assertRaises(ValueError): propose_plan(self.draft,self.one,self.template,iter([]))
        with self.assertRaises(ValueError): propose_plan(self.draft,self.one,self.template,[None]*1025)
        with self.assertRaises(ValueError): Requirement("r","kind","resource",True,1)

    def test_constructed_rows_cannot_hide_missing_or_promote_candidates(self):
        requirement=self.template.requirements[0]
        with self.assertRaises(ValueError):
            RequirementProposals(requirement,Availability.SINGLE,())
        plan=propose_plan(self.draft,self.one,self.template,[])
        with self.assertRaises(ValueError):
            MappingDraft(plan,(),())
        for digest in ("not-a-digest", "A" * 64, True):
            with self.subTest(digest=digest), self.assertRaises(ValueError):
                propose_plan(self.draft,self.one,self.template,[],context_digest=digest)


if __name__ == "__main__": unittest.main()
