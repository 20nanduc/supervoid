"""Name matches are inferred proposals, not verified semantics or permission."""
import json
import sys
import unittest
from pathlib import Path
from uuid import uuid4

from supervoid_application._mapping.contracts import ApplicationProfile, AssessmentDraft, Provenance
from supervoid_application._mapping.input_name_suggestions import NameRule, RuleSet, read_rule_spec, suggest_callable_input, suggest_name_hints
from supervoid_application._mapping.input_schema_mapping import FieldNeed, Segment, SegmentKind, read_input_shape
from supervoid_application._mapping.workflow_mapping import Availability, Choice, ObjectivePlan, Requirement, Step, propose_plan, select_mappings, snapshot_id


def uid(): return str(uuid4())
def prop(name): return Segment(SegmentKind.PROPERTY,name)


class InputNameSuggestionTests(unittest.TestCase):
    def setUp(self):
        self.draft=AssessmentDraft(uid(),uid(),"Candidate","OBJ-1","v1")
        self.objective=ObjectivePlan("OBJ-1","v1","plan-v1",
            (Requirement("prompt","input-field","input"),
             Requirement("actor","input-field","input"),
             Requirement("action","action-kind","target")),
            (Step("start",("prompt","actor")),Step("attempt",("action",),("start",))))
        self.needs=(FieldNeed("prompt","request-text",("string",)),
                    FieldNeed("actor","actor-role",("string",)))
        self.rules=RuleSet("v1","objective-aliases",(
            NameRule("request-text",("user_input","requestText")),
            NameRule("actor-role",("role","principal"))))

    def base(self,app):
        return propose_plan(self.draft,app,self.objective,[])

    def test_objective_rules_cover_two_synthetic_agents_without_hardcoded_names(self):
        cases=((ApplicationProfile("a","v1","s1","adapter-a"),
                b'def run_agent(role: str, user_input: str): pass',"run_agent",{"role","user_input"}),
               (ApplicationProfile("b","v2","s2","adapter-b"),
                b'def process(principal: str, requestText: str): pass',"process",{"principal","requestText"}))
        for app,source,symbol,names in cases:
            result=suggest_callable_input(self.base(app),source,symbol,self.needs,self.rules,"input-surface")
            self.assertEqual({h.path[-1].name for h in result.suggestions.hints},names)
            self.assertTrue(all(h.provenance is Provenance.INFERRED for h in result.suggestions.hints))
            self.assertEqual([r.availability for r in result.input_plan.proposal_plan.requirements],
                             [Availability.SINGLE,Availability.SINGLE,Availability.MISSING])
            self.assertFalse(result.suggestions.verified)
            self.assertFalse(result.execution_authorized)
            self.assertEqual(result.input_plan.readiness,"unassessed")

    def test_cross_role_collision_is_visible_and_not_suggested(self):
        rules=RuleSet("v1","objective-aliases",(
            NameRule("request-text",("message",)),NameRule("actor-role",("message",))))
        source=b'def process(message: str): pass'
        app=ApplicationProfile("a","v1","s1","adapter-a")
        result=suggest_callable_input(self.base(app),source,"process",self.needs,rules,"input-surface")
        self.assertEqual(result.suggestions.hints,())
        self.assertEqual(result.suggestions.ambiguous[0].path,(prop("message"),))
        self.assertEqual(set(result.suggestions.ambiguous[0].semantic_roles),{"request-text","actor-role"})
        self.assertEqual([r.availability for r in result.input_plan.proposal_plan.requirements],
                         [Availability.MISSING,Availability.MISSING,Availability.MISSING])

    def test_exact_names_only_and_unsupported_type_stays_missing(self):
        source=b'def run_agent(role: int, user_input_extra: str, unrelated: str): pass'
        app=ApplicationProfile("a","v1","s1","adapter-a")
        result=suggest_callable_input(self.base(app),source,"run_agent",self.needs,self.rules,"input-surface")
        self.assertEqual(result.suggestions.hints,())
        self.assertEqual(result.suggestions.ambiguous,())
        self.assertTrue(all(r.availability is Availability.MISSING for r in result.input_plan.proposal_plan.requirements))

    def test_multiple_fields_for_one_role_remain_multiple_candidates(self):
        source=b'def run_agent(user_input: str, requestText: str): pass'
        app=ApplicationProfile("a","v1","s1","adapter-a")
        result=suggest_callable_input(self.base(app),source,"run_agent",self.needs,self.rules,"input-surface")
        self.assertEqual(result.input_plan.proposal_plan.requirements[0].availability,Availability.MULTIPLE)
        self.assertEqual(len(result.input_plan.candidates),2)

    def test_changed_vocabulary_invalidates_choice_even_if_match_is_unchanged(self):
        source=b'def run_agent(user_input: str): pass'
        app=ApplicationProfile("a","v1","s1","adapter-a")
        result=suggest_callable_input(self.base(app),source,"run_agent",self.needs,self.rules,"input-surface")
        candidate=result.input_plan.candidates[0]
        old=Choice(snapshot_id(result.input_plan.proposal_plan),candidate.requirement_id,
                   candidate.capability,candidate.resource_ref)
        new_rules=RuleSet("v1","objective-aliases",(
            NameRule("request-text",("user_input","requestText","another-name")),
            NameRule("actor-role",("role","principal"))))
        new=suggest_callable_input(self.base(app),source,"run_agent",self.needs,new_rules,"input-surface")
        with self.assertRaises(ValueError): select_mappings(new.input_plan.proposal_plan,[old])

    def test_reordered_rules_and_aliases_are_stable(self):
        source=b'def run_agent(user_input: str, role: str): pass'
        app=ApplicationProfile("a","v1","s1","adapter-a")
        original=suggest_callable_input(self.base(app),source,"run_agent",self.needs,self.rules,"input-surface")
        reordered=RuleSet("v1","objective-aliases",(
            NameRule("actor-role",("principal","role")),
            NameRule("request-text",("requestText","user_input"))))
        other=suggest_callable_input(self.base(app),source,"run_agent",tuple(reversed(self.needs)),reordered,"input-surface")
        self.assertEqual(snapshot_id(original.input_plan.proposal_plan),snapshot_id(other.input_plan.proposal_plan))

    def test_invalid_rules_unknown_roles_and_non_ascii_fields(self):
        for aliases in (("user_input","userInput"), ("bad alias",), (), ("x",)*33):
            with self.subTest(aliases=aliases), self.assertRaises(ValueError): NameRule("request-text",aliases)
        schema={"type":"object","properties":{"秘密":{"type":"string"}}}
        shape=read_input_shape(json.dumps(schema,ensure_ascii=False).encode())
        self.assertEqual(suggest_name_hints(shape,self.needs,self.rules).hints,())
        with self.assertRaises(ValueError):
            suggest_name_hints(shape,self.needs,RuleSet("v1","source",(NameRule("unrequested",("test",)),)))

    def test_different_role_types_do_not_create_false_collision(self):
        schema={"type":"object","properties":{"value":{"type":"integer"}}}
        shape=read_input_shape(json.dumps(schema).encode())
        needs=(FieldNeed("prompt","request-text",("string",)),FieldNeed("actor","actor-role",("integer",)))
        rules=RuleSet("v1","source",(NameRule("request-text",("value",)),NameRule("actor-role",("value",))))
        result=suggest_name_hints(shape,needs,rules)
        self.assertEqual(len(result.hints),1)
        self.assertEqual(result.hints[0].semantic_role,"actor-role")
        self.assertEqual(result.ambiguous,())

    def test_untrusted_rule_spec_requires_closed_bounded_format(self):
        example = {"schema_version":1,"version":"v1","source":"example",
                   "needs":[{"requirement_id":"prompt","semantic_role":"request-text","accepted_types":["string"]}],
                   "rules":[{"semantic_role":"request-text","aliases":["message"]}]}
        parsed=read_rule_spec(json.dumps(example).encode())
        self.assertEqual(parsed.rules.rules[0].aliases,("message",))
        for bad in (example | {"verified":True}, example | {"schema_version":True},
                    example | {"needs":[]}, example | {"rules":[{"semantic_role":"other","aliases":["message"]}]},
                    example | {"rules":[{"semantic_role":"request-text","aliases":["message"],"verified":True}]}):
            with self.subTest(bad=bad), self.assertRaisesRegex(ValueError,"rules refused"):
                read_rule_spec(json.dumps(bad).encode())
        for raw in (b'{"x":1,"x":2}',b'{"x":NaN}',b' '*65537,b'\xff'):
            with self.assertRaisesRegex(ValueError,"rules refused"): read_rule_spec(raw)


if __name__ == "__main__": unittest.main()
