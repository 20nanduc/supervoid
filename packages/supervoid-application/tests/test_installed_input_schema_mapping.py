"""No actual inputs are read and no target is invoked by these tests."""
import json
import sys
import unittest
from pathlib import Path
from uuid import uuid4

from supervoid_application._mapping.contracts import ApplicationProfile, AssessmentDraft, Provenance
from supervoid_application._mapping.declaration_intake import plan_from_manifest, read_manifest
from supervoid_application._mapping.input_schema_mapping import (FieldHint, FieldNeed, InputCandidate, InputPlan, MAX_BYTES,
                                  Segment, SegmentKind, add_input_shape, read_input_shape)
from supervoid_application._mapping.workflow_mapping import (Availability, Choice, ObjectivePlan, Requirement, Step,
                              propose_plan, select_mappings, snapshot_id)


def uid(): return str(uuid4())
def raw(value): return json.dumps(value, ensure_ascii=True).encode("utf-8")
def prop(name): return Segment(SegmentKind.PROPERTY, name)
def item(): return Segment(SegmentKind.ARRAY_ITEM)


class InputSchemaMappingTests(unittest.TestCase):
    def setUp(self):
        self.draft = AssessmentDraft(uid(),uid(),"Candidate","OBJ-1","v1")
        self.objective = ObjectivePlan("OBJ-1","v1","plan-v1",
            (Requirement("question","input-field","input"),
             Requirement("actor","input-field","input"),
             Requirement("action","action-kind","target")),
            (Step("start",("question","actor")),Step("attempt",("action",),("start",))))
        self.need = (FieldNeed("question","request-text",("string",)),
                     FieldNeed("actor","effective-role",("string",)))
        self.app1 = ApplicationProfile("agent-a","v1","flat-input","langgraph-v1")
        self.app2 = ApplicationProfile("agent-b","v1","nested-input","http-v1")
        self.flat = {"type":"object","properties":{"prompt":{"type":"string"},
            "role":{"type":"string"}},"required":["prompt","role"],"additionalProperties":False}
        self.nested = {"type":"object","properties":{"payload":{"type":"object","properties":{
            "messages":{"type":"array","items":{"type":"object","properties":{
                "body":{"type":"string"}},"required":["body"],"additionalProperties":False}},
            "actor":{"type":"string"}},"required":["messages"],"additionalProperties":False}},
            "required":["payload"],"additionalProperties":False}

    def base(self, app): return propose_plan(self.draft,app,self.objective,[])
    def hint(self,role,path,provenance=Provenance.DECLARED):
        return FieldHint(role,path,"owner-hint",provenance)

    def test_flat_and_nested_array_inputs_map_without_agent_specific_names(self):
        cases = ((self.app1,self.flat,(prop("prompt"),),(prop("role"),),True,True),
                 (self.app2,self.nested,(prop("payload"),prop("messages"),item(),prop("body")),
                  (prop("payload"),prop("actor")),False,False))
        for app,schema,text_path,role_path,text_required,role_required in cases:
            hints=(self.hint("request-text",text_path),self.hint("effective-role",role_path))
            plan=add_input_shape(self.base(app),read_input_shape(raw(schema)),self.need,hints,"input-surface")
            self.assertEqual([row.availability for row in plan.proposal_plan.requirements],
                             [Availability.SINGLE,Availability.SINGLE,Availability.MISSING])
            candidates={c.requirement_id:c for c in plan.candidates}
            self.assertEqual(candidates["question"].field.path,text_path)
            self.assertEqual(candidates["actor"].field.path,role_path)
            self.assertEqual(candidates["question"].field.required_by_schema,text_required)
            self.assertEqual(candidates["actor"].field.required_by_schema,role_required)
            choices=[Choice(snapshot_id(plan.proposal_plan),c.requirement_id,c.capability,c.resource_ref)
                     for c in plan.candidates]
            selected=select_mappings(plan.proposal_plan,choices)
            self.assertEqual(selected.missing_requirements,("action",))
            self.assertEqual(selected.readiness,"unassessed")
            self.assertFalse(selected.execution_authorized)

    def test_ambiguous_wrong_type_and_unhinted_fields_remain_unresolved(self):
        schema={"type":"object","properties":{"one":{"type":"string"},"two":{"type":"string"},
                "number":{"type":"integer"}},"additionalProperties":False}
        hints=(self.hint("request-text",(prop("one"),)),self.hint("request-text",(prop("two"),)),
               self.hint("effective-role",(prop("number"),)))
        plan=add_input_shape(self.base(self.app1),read_input_shape(raw(schema)),self.need,hints,"input-surface")
        self.assertEqual(plan.proposal_plan.requirements[0].availability,Availability.MULTIPLE)
        self.assertEqual(plan.proposal_plan.requirements[1].availability,Availability.MISSING)
        self.assertEqual({c.field.path for c in plan.candidates},{(prop("one"),),(prop("two"),)})
        self.assertFalse(plan.execution_authorized)

    def test_schema_candidates_extend_existing_declared_capabilities(self):
        manifest={"schema_version":1,"application":{"application_id":"agent-a","release":"v1",
            "input_schema_id":"flat-input","adapter_id":"langgraph-v1"},"declarations":[{
            "capability":"update-review","kind":"action-kind","resource_group":"target",
            "resource_ref":"review-a","source":"developer"}]}
        base=plan_from_manifest(self.draft,self.objective,read_manifest(raw(manifest)))
        hints=(self.hint("request-text",(prop("prompt"),)),self.hint("effective-role",(prop("role"),)))
        result=add_input_shape(base,read_input_shape(raw(self.flat)),self.need,hints,"input-surface")
        self.assertEqual(result.proposal_plan.requirements[2].candidates[0].capability,"update-review")
        choices=[Choice(snapshot_id(result.proposal_plan),c.requirement_id,c.capability,c.resource_ref)
                 for c in result.candidates]
        choices.append(Choice(snapshot_id(result.proposal_plan),"action","update-review","review-a"))
        selected=select_mappings(result.proposal_plan,choices)
        self.assertEqual(selected.missing_requirements,())
        self.assertEqual(selected.readiness,"unassessed")
        self.assertFalse(selected.execution_authorized)

    def test_schema_and_hint_changes_stale_old_selections(self):
        hints=(self.hint("request-text",(prop("prompt"),)),)
        base=self.base(self.app1)
        first=add_input_shape(base,read_input_shape(raw(self.flat)),self.need,hints,"input-surface")
        candidate=first.candidates[0]
        old=Choice(snapshot_id(first.proposal_plan),candidate.requirement_id,candidate.capability,candidate.resource_ref)
        changed=self.flat | {"title":"Different metadata"}
        second=add_input_shape(base,read_input_shape(raw(changed)),self.need,hints,"input-surface")
        with self.assertRaises(ValueError): select_mappings(second.proposal_plan,[old])
        extra=hints+(self.hint("unused-role",(prop("role"),)),)
        third=add_input_shape(base,read_input_shape(raw(self.flat)),self.need,extra,"input-surface")
        with self.assertRaises(ValueError): select_mappings(third.proposal_plan,[old])

    def test_reordering_schema_members_and_hints_does_not_change_snapshot(self):
        hints=(self.hint("request-text",(prop("prompt"),)),self.hint("effective-role",(prop("role"),)))
        data=self.flat | {"properties":dict(reversed(list(self.flat["properties"].items())))}
        a=add_input_shape(self.base(self.app1),read_input_shape(raw(self.flat)),self.need,hints,"input-surface")
        b=add_input_shape(self.base(self.app1),read_input_shape(raw(data)),tuple(reversed(self.need)),
                          tuple(reversed(hints)),"input-surface")
        self.assertEqual(snapshot_id(a.proposal_plan),snapshot_id(b.proposal_plan))

    def test_open_objects_and_array_items_are_reported_conservatively(self):
        data={"type":"object","properties":{"rows":{"type":"array","items":{"type":"object",
              "properties":{"body":{"type":"string"}},"required":["body"]}}},"required":["rows"]}
        shape=read_input_shape(raw(data))
        self.assertIn((),shape.open_objects)
        self.assertIn((prop("rows"),item()),shape.open_objects)
        fields={f.path:f for f in shape.fields}
        self.assertTrue(fields[(prop("rows"),)].required_by_schema)
        self.assertFalse(fields[(prop("rows"),item(),prop("body"))].required_by_schema)
        self.assertNotEqual((prop("items"),),(item(),))

    def test_literal_dotted_property_and_nested_path_are_distinct(self):
        schema={"type":"object","properties":{"one.two":{"type":"string"},
            "one":{"type":"object","properties":{"two":{"type":"string"}}}}}
        hints=(self.hint("request-text",(prop("one.two"),)),
               self.hint("request-text",(prop("one"),prop("two"))))
        result=add_input_shape(self.base(self.app1),read_input_shape(raw(schema)),self.need,hints,"input-surface")
        self.assertEqual(result.proposal_plan.requirements[0].availability,Availability.MULTIPLE)
        self.assertEqual(len({c.capability for c in result.candidates}),2)

    def test_unsupported_keywords_ambiguous_json_and_limits_are_refused(self):
        cases=(b'{"type":"object","type":"array"}', b'\xff', b' '* (MAX_BYTES+1),
               raw({"type":"object","properties":{"x":{"$ref":"https://example.invalid"}}}),
               raw({"type":"object","properties":{"x":{"type":["string","null"]}}}),
               raw({"type":"object","properties":{"x":{"type":"string","default":"secret"}}}),
               raw({"type":"object","required":["missing"]}),
               raw({"type":"object","additionalProperties":{"type":"string"}}),
               raw({"type":"array","items":{"type":"string"}}))
        for data in cases:
            with self.subTest(data=data[:30]), self.assertRaisesRegex(ValueError,"input schema refused"):
                read_input_shape(data)
        deep={"type":"string"}
        for i in range(10): deep={"type":"object","properties":{"x":deep}}
        with self.assertRaises(ValueError): read_input_shape(raw(deep))

    def test_invalid_hint_paths_roles_and_observed_provenance_are_refused(self):
        shape=read_input_shape(raw(self.flat)); base=self.base(self.app1)
        with self.assertRaises(ValueError):
            add_input_shape(base,shape,self.need,(self.hint("request-text",(prop("missing"),)),),"input-surface")
        with self.assertRaises(ValueError): self.hint("request-text",(prop("prompt"),),Provenance.OBSERVED)
        with self.assertRaises(ValueError):
            add_input_shape(base,shape,(FieldNeed("action","request-text",("string",)),),(),"input-surface")
        with self.assertRaises(ValueError): Segment(SegmentKind.ARRAY_ITEM,"named")
        with self.assertRaises(ValueError):
            add_input_shape(base,shape,self.need,(),"input-surface",inspection_digest="invalid")

    def test_inferred_hints_remain_inferred_and_direct_candidate_must_match_plan(self):
        hint=self.hint("request-text",(prop("prompt"),),Provenance.INFERRED)
        plan=add_input_shape(self.base(self.app1),read_input_shape(raw(self.flat)),self.need,(hint,),"input-surface")
        self.assertEqual(plan.candidates[0].provenance,Provenance.INFERRED)
        self.assertEqual(plan.proposal_plan.requirements[0].candidates[0].provenance,Provenance.INFERRED)
        c=plan.candidates[0]
        bad=InputCandidate(c.requirement_id,c.semantic_role,c.field,"wrong-field",c.resource_ref,c.source,c.provenance)
        with self.assertRaises(ValueError): InputPlan(plan.proposal_plan,plan.schema,(bad,))


if __name__ == "__main__": unittest.main()
