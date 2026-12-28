"""AST syntax-only tests: no synthetic source is imported or invoked."""
import json
import sys
import unittest
from pathlib import Path
from uuid import uuid4

from supervoid_application._mapping.contracts import ApplicationProfile, AssessmentDraft, Provenance
from supervoid_application._mapping.declaration_intake import plan_from_manifest, read_manifest
from supervoid_application._mapping.input_schema_mapping import FieldHint, FieldNeed, Segment, SegmentKind
from supervoid_application._mapping.python_static_intake import MAX_SOURCE, inspect_callable, inspect_typed_state, propose_callable_input
from supervoid_application._mapping.workflow_mapping import Availability, Choice, ObjectivePlan, Requirement, Step, propose_plan, select_mappings, snapshot_id


def uid(): return str(uuid4())
def prop(name): return Segment(SegmentKind.PROPERTY,name)


class PythonStaticIntakeTests(unittest.TestCase):
    def setUp(self):
        self.draft=AssessmentDraft(uid(),uid(),"Candidate","OBJ-1","v1")
        self.objective=ObjectivePlan("OBJ-1","v1","plan-v1",
            (Requirement("input","input-field","input"),
             Requirement("actor","input-field","input"),
             Requirement("action","action-kind","target")),
            (Step("start",("input","actor")),Step("attempt",("action",),("start",))))
        self.app=ApplicationProfile("agent-one","v1","sig-v1","adapter-v1")
        self.base=propose_plan(self.draft,self.app,self.objective,[])
        self.needs=(FieldNeed("input","prompt",("string",)),FieldNeed("actor","role",("string",)))

    def test_realistic_signature_extracts_partial_shape_without_executing_source(self):
        source=b'''\nraise RuntimeError("must never run")\n@must_never_run("PRIVATE_DECORATOR")\ndef run_agent(role: str, user_input: str, *, db_path: str | Path | None = None,\n              app: Any | None = explode("PRIVATE_DEFAULT"), llm: Any | None = None):\n    "PRIVATE_DOCSTRING"\n    raise RuntimeError("must never run")\n'''
        inspected=inspect_callable(source,"run_agent")
        self.assertEqual([(f.name,f.mode,f.required,f.has_default,f.projected_type) for f in inspected.fields],
            [("role","positional-or-keyword",True,False,"string"),
             ("user_input","positional-or-keyword",True,False,"string"),
             ("db_path","keyword-only",False,True,None),
             ("app","keyword-only",False,True,None),
             ("llm","keyword-only",False,True,None)])
        schema=json.loads(inspected.schema_json)
        self.assertEqual(set(schema["properties"]),{"role","user_input"})
        self.assertTrue(schema["additionalProperties"])
        self.assertIn("unsupported-annotation",inspected.unknowns)
        self.assertIn("decorators-present",inspected.unknowns)
        self.assertIn("runtime-not-inspected",inspected.unknowns)
        self.assertNotIn("PRIVATE",repr(inspected))
        self.assertFalse(inspected.runtime_verified)
        self.assertFalse(inspected.execution_authorized)

    def test_generic_agent_names_use_same_objective_and_explicit_hints(self):
        cases=((b'def run_agent(role: str, user_input: str): pass',"run_agent","user_input","role"),
               (b'async def process(payload: str, principal: str): pass',"process","payload","principal"))
        for source,symbol,text,actor in cases:
            hints=(FieldHint("prompt",(prop(text),),"developer",Provenance.DECLARED),
                   FieldHint("role",(prop(actor),),"inference",Provenance.INFERRED))
            result=propose_callable_input(self.base,source,symbol,self.needs,hints,"input-surface")
            plan=result.input_plan.proposal_plan
            self.assertEqual([r.availability for r in plan.requirements],
                             [Availability.SINGLE,Availability.SINGLE,Availability.MISSING])
            self.assertEqual(result.input_plan.candidates[0].provenance,Provenance.INFERRED)
            self.assertEqual(plan.readiness,"unassessed")
            self.assertFalse(plan.execution_authorized)
            self.assertEqual(set(json.loads(result.inspection.schema_json)["properties"]),{text,actor})
            if symbol=="process": self.assertIn("async-callable",result.inspection.unknowns)

    def test_source_or_entrypoint_change_invalidates_provisional_selection(self):
        source=b'def run_agent(payload: str): pass\ndef other(payload: str): pass\n'
        hints=(FieldHint("prompt",(prop("payload"),),"developer",Provenance.DECLARED),)
        result=propose_callable_input(self.base,source,"run_agent",self.needs,hints,"input-surface")
        plan=result.input_plan.proposal_plan
        candidate=result.input_plan.candidates[0]
        choice=Choice(snapshot_id(plan),candidate.requirement_id,candidate.capability,candidate.resource_ref)
        for changed,symbol in ((source+b'# comment changed\n',"run_agent"),(source,"other")):
            newer=propose_callable_input(self.base,changed,symbol,self.needs,hints,"input-surface")
            with self.assertRaises(ValueError): select_mappings(newer.input_plan.proposal_plan,[choice])

    def test_source_projection_preserves_existing_declared_action(self):
        manifest={"schema_version":1,"application":{"application_id":"agent-one","release":"v1",
            "input_schema_id":"sig-v1","adapter_id":"adapter-v1"},"declarations":[{
            "capability":"update-record","kind":"action-kind","resource_group":"target",
            "resource_ref":"record-a","source":"developer"}]}
        base=plan_from_manifest(self.draft,self.objective,read_manifest(json.dumps(manifest).encode()))
        hints=(FieldHint("prompt",(prop("message"),),"developer",Provenance.DECLARED),
               FieldHint("role",(prop("user"),),"developer",Provenance.DECLARED))
        result=propose_callable_input(base,b'def process(message: str, user: str): pass',
                                      "process",self.needs,hints,"input-surface")
        self.assertEqual(result.input_plan.proposal_plan.requirements[2].candidates[0].capability,"update-record")
        self.assertFalse(result.input_plan.execution_authorized)

    def test_positional_variadic_and_unknown_types_are_explicit(self):
        source=b'def execute(first: str, /, normal: int, *args: str, option: bool = False, **kwargs: str): pass'
        x=inspect_callable(source,"execute")
        self.assertIn("positional-only-binding",x.unknowns)
        self.assertIn("variadic-parameters",x.unknowns)
        self.assertIn("requiredness-unknown",x.unknowns)
        self.assertEqual([f.mode for f in x.fields],
                         ["positional-only","positional-or-keyword","varargs","keyword-only","varkw"])
        self.assertEqual(set(json.loads(x.schema_json)["properties"]),{"first","normal","option"})

    def test_typed_state_is_syntax_only_and_keeps_unsupported_fields_unknown(self):
        source=b'''\nfrom typing import TypedDict, Annotated\nclass AgentState(TypedDict):\n    messages: Annotated[list, reducer]\n    role: str\n    scores: list[int]\n'''
        result=inspect_typed_state(source,"AgentState")
        self.assertEqual([(f.name,f.projected_type,f.required) for f in result.fields],
                         [("messages",None,None),("role","string",True),("scores","array",True)])
        self.assertIn("unsupported-annotation",result.unknowns)
        self.assertIn("runtime-not-inspected",result.unknowns)
        self.assertNotIn("messages",json.loads(result.schema_json)["properties"])
        self.assertFalse(result.runtime_verified)

    def test_unsupported_typed_dict_wrappers_do_not_claim_requiredness(self):
        for total in (True,False):
            source=(f'class State(TypedDict, total={total}):\n'
                    '    optional: NotRequired[str]\n    forced: Required[str]\n').encode()
            result=inspect_typed_state(source,"State")
            self.assertEqual([f.required for f in result.fields],[None,None])
            self.assertIn("requiredness-unknown",result.unknowns)

    def test_typed_state_total_false_and_dynamic_body(self):
        source=b'''\nclass State(TypedDict, total=False):\n    token: str = dangerous("PRIVATE_VALUE")\n    input: str\n    def danger(self): raise RuntimeError()\n'''
        state=inspect_typed_state(source,"State")
        self.assertEqual([f.required for f in state.fields],[False,False])
        self.assertIn("dynamic-state-body",state.unknowns)
        self.assertNotIn("PRIVATE_VALUE",repr(state))
        self.assertTrue(json.loads(state.schema_json)["additionalProperties"])

    def test_ambiguity_missing_unsupported_state_and_bounds_refused(self):
        for source,symbol in ((b'def f(a:str): pass\ndef f(b:str): pass',"f"),
                              (b'def other(a:str): pass',"missing"),
                              (b'\xff',"bad"),(b'x'*(MAX_SOURCE+1),"big")):
            with self.subTest(symbol=symbol), self.assertRaises(ValueError): inspect_callable(source,symbol)
        for source in (b'class State(object): pass',
                       b'class State(TypedDict, Parent): pass',
                       b'class State(TypedDict):\n a: str\n a: int\n'):
            with self.subTest(source=source[:24]), self.assertRaises(ValueError): inspect_typed_state(source,"State")
        with self.assertRaises(ValueError): inspect_callable(b'def f(): pass',"not.valid")
        many=("def f(" + ",".join("p"+str(i)+":str" for i in range(65)) + "): pass").encode()
        with self.assertRaises(ValueError): inspect_callable(many,"f")

    def test_uninterpretable_annotations_never_become_candidate_fields(self):
        source=b'def execute(payload: Custom | None, actor: str): pass'
        inspection=inspect_callable(source,"execute")
        self.assertNotIn("payload",json.loads(inspection.schema_json)["properties"])
        hints=(FieldHint("prompt",(prop("payload"),),"developer",Provenance.DECLARED),)
        with self.assertRaises(ValueError):
            propose_callable_input(self.base,source,"execute",self.needs,hints,"input-surface")


if __name__ == "__main__": unittest.main()
