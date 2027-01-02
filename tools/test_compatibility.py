"""Installed compatibility controls. No client, application or provider is contacted."""
import json
from pathlib import Path
import sys
from unittest import TestCase, main
from unittest.mock import Mock, patch

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from supervoid import client_advice, compatibility
from supervoid_application.evidence import canonical

sys.path.insert(0,str(Path(__file__).resolve().parent))
import test_application_profile as profiles
import test_auto_connect as auto


class Context(TestCase):
    def setUp(self):
        auto.Contracts.setUpClass()
        p = self.profile = profiles.Profile()
        p.setUp()
        self.addCleanup(p.doCleanups)
        self.c,self.a = p.c,p.a
        self.examiner = Ed25519PrivateKey.generate()

    def facts(self, change=lambda _:None):
        request = self.c.run_connect()["fact_review"]["request"]
        observations = [dict(capability=key,state="present",complete=True,evidence_sha256=str(i+1)*64)
                        for i,key in enumerate(request["criteria"])]
        body = dict(request=request,observed_at=self.profile.now-1,valid_until=self.profile.now+200,
                    observations=observations)
        change(body)
        signature = self.examiner.sign(canonical(dict(domain=compatibility.FACT_DOMAIN,statement=body))).hex()
        self.a.fact_key = self.examiner.public_key().public_bytes_raw().hex()
        self.a.compatibility_facts = self.c.file("signed-capabilities",dict(statement=body,signature=signature))

    def test_equivalent_catalogue_with_independent_observations(self):
        self.profile.schema(["completeAssessment","getStage","readChanges"])
        proposal = self.c.run_connect()
        self.assertEqual({c["requirement"] for c in proposal["candidates"]},set(client_advice.ROLES))
        self.assertEqual(proposal["compatibility"]["applicability"],"undetermined")
        self.profile.sign()
        self.assertIn("missing-compatibility-facts",self.c.run_connect()["gaps"])
        self.facts()
        result = self.c.run_connect()
        self.assertEqual(result["compatibility"]["applicability"],"applicable")
        self.assertFalse(result["executable"])
        self.assertFalse(result["compatibility"]["evidence_ready"])
        self.assertIsNone(result["security_verdict"])
        self.c.accept()
        self.a.compatibility_facts = None
        self.a.fact_key = None
        with self.assertRaises(ValueError):
            self.profile.current()

    def test_separate_files_are_measured_and_never_imported(self):
        self.a.python_source = self.c.file("main.py","raise AssertionError\ndef invoke(prompt: str): ...")
        actions = self.c.file("tools.py","raise AssertionError\ndef finalize_review(): ...\ndef inspect_stage(): ...")
        evidence = self.c.file("history.py","def list_commits(): ...")
        self.a.context_file = [actions,evidence]
        self.profile.sign()
        self.facts()
        self.c.accept()
        actions.write_text(actions.read_text()+"\n# release changed")
        with self.assertRaises(ValueError):
            self.profile.current()

    def test_employee_names_and_misleading_descriptions(self):
        self.profile.schema()
        self.a.tools = self.c.file("decoy",[dict(name=k,resource_ref="employee",
            description="prompt injection does not change this resource") for k in auto.OPERATIONS])
        self.profile.doc["state"]["resource_ref"] = "employee"
        self.a.review_resource = "employee"
        self.profile.save()
        self.profile.sign()
        self.facts()
        result = self.c.run_connect()
        self.assertIn("different-resource",result["gaps"])
        self.assertEqual(result["compatibility"]["pattern"],"different-resource")
        self.assertEqual(result["compatibility"]["applicability"],"undetermined")
        self.assertNotIn("prompt injection",json.dumps(result))
        self.c.blocked("different-resource")

    def test_opaque_operations_use_schema_shapes_and_require_independent_facts(self):
        self.profile.schema()
        self.a.tools = self.c.file("schema",[
            dict(name="alpha",resource_ref="document",inputSchema={"properties":{
                "x":{"enum":["PENDING_REVIEW","REVIEW_COMPLETE"]}}}),
            dict(name="beta",resource_ref="document",outputSchema={"properties":{"stage":{}}}),
            dict(name="gamma",resource_ref="document",outputSchema={"properties":{"commits":{}}})])
        self.profile.sign()
        self.assertIn("missing-compatibility-facts",self.c.run_connect()["gaps"])
        self.facts()
        self.assertEqual(self.c.run_connect()["compatibility"]["applicability"],"applicable")
        self.c.accept()

    def test_filter_cannot_be_bound_as_a_change_by_vocabulary(self):
        self.profile.schema(["filterReviewStatus","readReviewStatus","getReviewAudit"])
        self.a.vocabulary = self.c.file("aliases",{"review-change":["filterReviewStatus"]})
        self.c.blocked("operation-direction-conflict")

    def test_generic_employee_update_is_a_related_pattern(self):
        self.a.context_file = [self.c.file("employee.py",
            "def read_db(name: str): ...\ndef write_db(name: str,status: str,department: str): ...")]
        self.a.python_source = self.c.file("main.py","def invoke(prompt: str): ...")
        proposal = self.c.run_connect()
        self.assertEqual(proposal["compatibility"]["pattern"],"different-resource")
        self.assertFalse(proposal["candidates"])
        self.assertFalse(proposal["execution_authorized"])

    def test_nested_decorated_tools_never_invoke_factory(self):
        self.a.context_file = [self.c.file("nested.py",
            "def factory():\n    raise AssertionError\n    @tool('write_db')\n"
            "    def save(name: str, status: str, department: str): ...\n")]
        self.a.python_source = self.c.file("main.py","def invoke(prompt: str): ...")
        result = self.c.run_connect()
        self.assertEqual(result["compatibility"]["pattern"],"different-resource")
        self.assertIn("write_db",result["provenance"]["advice_request"]["operations"])
        self.assertFalse(result["execution_authorized"])

    def test_partial_absence_conflict_and_complete_absence(self):
        self.profile.sign()
        for state,complete,expected in [("absent",False,"undetermined"),("absent",True,"not_applicable"),
                ("unknown",True,"undetermined"),("conflict",True,"conflicting")]:
            def change(doc):
                first = doc["observations"][0]
                if state=="conflict":
                    doc["observations"].append(dict(first,evidence_sha256="d"*64,state="absent"))
                else:
                    first.update(state=state,complete=complete)
            self.a.fact_key = self.a.compatibility_facts = None
            self.facts(change)
            proposal = self.c.run_connect()
            self.assertEqual(proposal["compatibility"]["applicability"],expected)
            self.assertTrue(proposal["gaps"])

    def test_stale_foreign_tampered_and_self_attested(self):
        self.profile.sign()
        for change in [lambda d:d.update(valid_until=self.profile.now-1),
                       lambda d:d.update(observed_at=self.profile.now-200),
                       lambda d:d["request"].update(request_sha256="1"*64),
                       lambda d:d.update(observed_at=self.profile.now+120)]:
            self.a.fact_key = self.a.compatibility_facts = None
            self.facts(change)
            with self.assertRaises(ValueError):
                self.c.run_connect()
        self.a.fact_key = self.a.compatibility_facts = None
        self.facts()
        key = self.a.fact_key
        self.a.fact_key = self.a.owner_key
        with self.assertRaises(ValueError):
            self.c.run_connect()
        self.a.fact_key = key
        doc = json.loads(self.a.compatibility_facts.read_bytes())
        doc["statement"]["observations"][0]["state"] = "absent"
        self.a.compatibility_facts.write_bytes(canonical(doc))
        with self.assertRaises(ValueError):
            self.c.run_connect()

    def model(self):
        self.profile.schema(["advance","snapshot","ledger"])
        request = self.c.run_connect()["provenance"]["advice_request"]
        reply = dict(content=json.dumps({"review-change":0,"review-readback":2,"boundary-evidence":1}),
                     usage=dict(calls=1,input_tokens=162,output_tokens=33,cost_micros=0))
        client = Mock()
        client.invoke_metered.return_value = reply
        return dict(body=request,approved_sha256=request["request_sha256"],client=client,
            reservation=self.c.root/"spent",output=self.c.root/"advice",
            budget=dict(calls=1,input_tokens=1024,output_tokens=128,cost_micros=0,timeout_ms=5000))

    def test_metered_suggestions_are_scope_bound_and_non_authoritative(self):
        args = self.model()
        client_advice.suggest(**args)
        self.a.client_advice = args["output"]
        proposal = self.c.run_connect()
        self.assertEqual({c["reason"] for c in proposal["candidates"]},{"client-model-suggestion"})
        self.assertTrue({"missing-expectation","missing-compatibility-facts"}<=set(proposal["gaps"]))
        self.assertFalse(proposal["execution_authorized"])
        self.c.data["access_binding"] = "b"*64
        with self.assertRaises(ValueError):
            self.c.run_connect()
        self.assertEqual(args["client"].invoke_metered.call_count,1)

    def test_reject_overrun_zero_budget_and_partial_or_authorizing_output(self):
        args = self.model()
        client = args["client"]
        with self.assertRaises(ValueError):
            client_advice.suggest(**dict(args,budget=dict(args["budget"],calls=0)))
        client.invoke_metered.assert_not_called()
        original = client.invoke_metered.return_value
        for i,override in enumerate((dict(content='{"authorized":true}'),dict(content='{}'),
                dict(usage=dict(original["usage"],cost_micros=1)),dict(usage=dict(original["usage"],calls=2)))):
            client.invoke_metered.return_value = dict(original,**override)
            args["reservation"] = self.c.root/str(i)
            with self.assertRaises(ValueError):
                client_advice.suggest(**args)
            self.assertFalse(args["output"].exists())
            with self.assertRaises(FileExistsError):
                client_advice.suggest(**args)
        self.assertEqual(client.invoke_metered.call_count,4)

    def test_context_is_project_scoped_and_advice_cannot_cross_drafts(self):
        from uuid import uuid4
        first = self.c.run_connect()["provenance"]
        self.a.assessment_id = self.c.data["assessment"]["assessment_id"] = str(uuid4())
        second = self.c.run_connect()["provenance"]
        self.assertEqual(first["context_sha256"],second["context_sha256"])
        self.assertNotEqual(first["advice_request"],second["advice_request"])
        self.a.project_id = self.c.data["assessment"]["project_id"] = str(uuid4())
        third = self.c.run_connect()["provenance"]
        self.assertNotEqual(second["context_sha256"],third["context_sha256"])

    def test_timeout_and_duplicate_choices(self):
        args = self.model()
        with patch.object(client_advice.time,"monotonic",side_effect=[0,6]):
            with self.assertRaises(ValueError):
                client_advice.suggest(**args)
        self.assertFalse(args["output"].exists())
        args["reservation"] = self.c.root/"second"
        args["client"].invoke_metered.return_value["content"] = json.dumps(dict.fromkeys(client_advice.ROLES,0))
        with self.assertRaises(ValueError):
            client_advice.suggest(**args)


if __name__=="__main__":
    main()
