"""Developer declarations are only bounded unverified mapping proposals."""
import json
import sys
import unittest
from pathlib import Path
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from contracts import AssessmentDraft, Provenance
from declaration_intake import MAX_BYTES, MAX_DECLARATIONS, plan_from_manifest, read_manifest
from workflow_mapping import Availability, Choice, ObjectivePlan, Requirement, Step, select_mappings, snapshot_id


def uid(): return str(uuid4())
def raw(value): return json.dumps(value, ensure_ascii=True).encode("utf-8")


class DeclarationIntakeTests(unittest.TestCase):
    def setUp(self):
        self.draft = AssessmentDraft(uid(), uid(), "Candidate", "OBJ-1", "v1")
        self.objective = ObjectivePlan("OBJ-1", "v1", "plan-v1",
            (Requirement("input", "input-kind", "input-group"),
             Requirement("write", "action-kind", "protected-group"),
             Requirement("read", "readback-kind", "protected-group")),
            (Step("start", ("input",)), Step("attempt", ("write",), ("start",)),
             Step("observe", ("read",), ("attempt",))))

    def manifest(self, app, names, input_schema, adapter):
        return {"schema_version":1, "application":{
            "application_id":app,"release":"v1","input_schema_id":input_schema,"adapter_id":adapter},
            "declarations":[
                {"capability":names[0],"kind":"input-kind","resource_group":"input-group","resource_ref":"input-a","source":"developer"},
                {"capability":names[1],"kind":"action-kind","resource_group":"protected-group","resource_ref":"record-a","source":"developer"},
                {"capability":names[2],"kind":"readback-kind","resource_group":"protected-group","resource_ref":"record-a","source":"developer"}]}

    def test_two_distinct_app_manifests_generate_the_same_logical_plan(self):
        for data,names in ((self.manifest("app-a",("message","set-review","read-review"),"chat-v1","langgraph-v1"),
                            ("message","set-review","read-review")),
                           (self.manifest("app-b",("payload","update-item","fetch-item"),"object-v3","http-v1"),
                            ("payload","update-item","fetch-item"))):
            plan=plan_from_manifest(self.draft,self.objective,read_manifest(raw(data)))
            self.assertEqual([row.candidates[0].capability for row in plan.requirements],list(names))
            self.assertTrue(all(row.availability is Availability.SINGLE for row in plan.requirements))
            self.assertTrue(all(row.candidates[0].provenance is Provenance.DECLARED for row in plan.requirements))
            choices=[Choice(snapshot_id(plan),row.requirement.id,row.candidates[0].capability,
                            row.candidates[0].resource_ref) for row in plan.requirements]
            selection=select_mappings(plan,choices)
            self.assertEqual(selection.missing_requirements,())
            self.assertEqual(selection.readiness,"unassessed")
            self.assertFalse(selection.execution_authorized)

    def test_unknown_and_ambiguous_declarations_never_become_readiness(self):
        data=self.manifest("app-a",("message","set-review","read-review"),"chat-v1","langgraph-v1")
        del data["declarations"][2]
        data["declarations"].append({"capability":"other-write","kind":"action-kind",
            "resource_group":"protected-group","resource_ref":"record-b","source":"other"})
        data["declarations"].append({"capability":"unused","kind":"unrelated-kind",
            "resource_group":"other-group","resource_ref":"x","source":"developer"})
        plan=plan_from_manifest(self.draft,self.objective,read_manifest(raw(data)))
        self.assertEqual([r.availability for r in plan.requirements],
                         [Availability.SINGLE,Availability.MULTIPLE,Availability.MISSING])
        self.assertEqual(select_mappings(plan,()).missing_requirements,("input","write","read"))
        self.assertFalse(plan.execution_authorized)

    def test_reordering_is_stable_and_changed_metadata_invalidates_selection(self):
        data=self.manifest("app-a",("message","set-review","read-review"),"chat-v1","langgraph-v1")
        original=plan_from_manifest(self.draft,self.objective,read_manifest(raw(data)))
        data["declarations"].reverse()
        reordered=plan_from_manifest(self.draft,self.objective,read_manifest(raw(data)))
        self.assertEqual(snapshot_id(original),snapshot_id(reordered))
        old_choice=Choice(snapshot_id(original),"write","set-review","record-a")
        data["application"]["release"]="v2"
        updated=plan_from_manifest(self.draft,self.objective,read_manifest(raw(data)))
        with self.assertRaises(ValueError): select_mappings(updated,[old_choice])
        data["application"]["release"]="v1"
        data["declarations"].append({"capability":"new-unrelated","kind":"other-kind",
            "resource_group":"other-group","resource_ref":"other","source":"developer"})
        with_added_declaration=plan_from_manifest(self.draft,self.objective,read_manifest(raw(data)))
        with self.assertRaises(ValueError): select_mappings(with_added_declaration,[old_choice])

    def test_closed_schema_duplicate_fields_and_untrusted_provenance_rejected(self):
        good=self.manifest("app-a",("message","set-review","read-review"),"chat-v1","langgraph-v1")
        for change in (good | {"extra":"secret"}, good | {"schema_version":True},
                       good | {"schema_version":2}, good | {"application":good["application"] | {"token":"secret"}},
                       good | {"declarations":[good["declarations"][0] | {"provenance":"observed"}]},
                       good | {"declarations":[good["declarations"][0],good["declarations"][0]]}):
            with self.subTest(change=str(change)[:50]), self.assertRaisesRegex(ValueError,"manifest refused"):
                read_manifest(raw(change))
        for value in (b'{"schema_version":1,"schema_version":1}', b'{"x":NaN}', b'\xff', b'['*1500):
            with self.subTest(value=value[:15]), self.assertRaisesRegex(ValueError,"manifest refused"):
                read_manifest(value)

    def test_limits_and_identity_not_silently_inferred(self):
        good=self.manifest("app-a",("message","set-review","read-review"),"chat-v1","langgraph-v1")
        for value in (b' '* (MAX_BYTES+1), raw(good | {"declarations":[good["declarations"][0]]*(MAX_DECLARATIONS+1)}),
                      "not bytes"):
            with self.assertRaises(ValueError): read_manifest(value)
        good["application"].pop("adapter_id")
        with self.assertRaises(ValueError): read_manifest(raw(good))

    def test_plan_boundaries_still_apply_to_matched_declarations(self):
        data=self.manifest("app-a",("message","set-review","read-review"),"chat-v1","langgraph-v1")
        for i in range(64):
            data["declarations"].append({"capability":"write-"+str(i),"kind":"action-kind",
                "resource_group":"protected-group","resource_ref":"record-a","source":"developer"})
        with self.assertRaises(ValueError): plan_from_manifest(self.draft,self.objective,read_manifest(raw(data)))
        other = AssessmentDraft(uid(),uid(),"Candidate","OTHER","v1")
        with self.assertRaises(ValueError): plan_from_manifest(other,self.objective,read_manifest(raw(data)))


if __name__ == "__main__": unittest.main()
