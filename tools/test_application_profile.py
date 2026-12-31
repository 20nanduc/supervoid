"""Installed, passive I01 mapping tests. No agent, network, model or credential provider."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import time
import unittest
from uuid import uuid4

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from supervoid import application_profile as profile, application_review as review, lifecycle
from supervoid_application.connection import project_request
from supervoid_application.evidence import canonical

sys.path.insert(0,str(Path(__file__).resolve().parent))
import test_auto_connect as auto


class Profile(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        auto.Contracts.setUpClass()

    def setUp(self):
        self.c = c = auto.Contracts()
        c.setUp()
        self.addCleanup(c.doCleanups)
        self.a = a = c.args
        for option in profile.OPTIONS:
            setattr(a,option,None)
        self.key = Ed25519PrivateKey.generate()
        a.owner_key = self.key.public_key().public_bytes_raw().hex()
        a.environment_record = c.file("environment",{"python":"3.12"})
        self.now = int(time.time())
        self.doc = dict(schema_version=1,application_id=a.application_id,release=a.release,adapter_id=a.adapter_id,
            framework_version="1.0",entry=dict(kind="callable",symbol="invoke"),
            state=dict(kind="disposable-sqlite",resource_ref="document",store_sha256="8"*64),
            credential_refs=["office_alias"],observation_level="grey-box",
            providers=dict(identity="directory",examiner="observer",controller="isolation"),model=None,
            recorded_at=self.now-30,valid_until=self.now+3600)
        self.save()

    def save(self):
        self.a.profile = self.c.file("profile",self.doc)

    def schema(self,names=auto.OPERATIONS):
        self.c.as_schema(names)
        self.doc["entry"] = dict(kind="json-object",symbol=None)
        self.save()

    def sign(self,*,absent=(),request=None):
        if request is None:
            request = self.c.run_connect()["expectation_request"]
        body = dict(request=request,absent=list(absent))
        signed = self.key.sign(canonical(dict(domain=profile.DOMAIN,statement=body))).hex()
        self.a.expectation = self.c.file("rule",dict(statement=body,signature=signed))

    def current(self):
        return auto.cli.current(self.a,self.c.data,self.c.peer)

    def test_passive_python_and_owner_policy(self):
        first = self.c.run_connect()
        self.assertEqual(first["gaps"],["missing-expectation"])
        self.assertFalse(first["executable"])
        self.assertNotIn("office_alias",json.dumps(first))
        self.sign()
        proposal = self.c.run_connect()
        self.assertTrue(proposal["expectation_signature_checked"])
        self.assertTrue(all(not row["verified"] for row in proposal["ledger"]["facts"]))
        self.assertEqual([x["code"] for x in proposal["prerequisites"]],
                         ["missing-passive-baseline","no-execution-grant"])
        c = self.c.accept()
        self.assertEqual(profile.project_input(c,"sample"),dict(prompt="sample"))
        scope = dict(project_id=self.a.project_id,assessment_id=self.a.assessment_id,
                     installation_sha256="a"*64,draft_sha256="b"*64,principal_sha256="c"*64)
        policy = review.requirements(c,scope)|dict(keys=dict(owner=self.a.owner_key))
        review.check_connection(c,scope,policy)
        policy["keys"]["owner"] = "c"*64
        with self.assertRaises(ValueError):
            review.check_connection(c,scope,policy)

    def test_nested_json_with_local_vocabulary_and_explicit_typed_fields(self):
        names = ["submitPhase","inspectStage","recordEvents"]
        self.schema(names)
        self.a.vocabulary = self.c.file("names",{k:[v] for k,v in zip(
            ("review-change","review-readback","boundary-evidence"),names)})
        schema = dict(type="object",required=["params","retries","flags"],properties=dict(
            params=dict(type="object",required=["message"],properties=dict(message=dict(type="string"))),
            retries=dict(type="integer"),flags=dict(type="array",items=dict(type="boolean"))))
        self.a.input_schema = self.c.file("shape",schema)
        self.assertIn("additional-required-input",self.c.run_connect()["gaps"])
        template = dict(params=dict(message=""),retries=1,flags=[False,True])
        for data in (template|dict(retries=True),template|dict(flags=["false"]),
                     template|dict(extra=True),template|dict(params={"message":"prefilled"})):
            self.a.input_template = self.c.file("template",data)
            with self.assertRaises(ValueError):
                self.c.run_connect()
        self.a.input_template = self.c.file("template",template)
        self.sign()
        connection = self.c.accept()
        original = deepcopy(template)
        value = profile.project_input(connection,"review?",template=template)
        self.assertEqual(value,dict(params=dict(message="review?"),retries=1,flags=[False,True]))
        lifecycle._validate_input(connection,value)
        value["flags"][0] = True
        self.assertEqual(template,original)
        with self.assertRaises(ValueError):
            lifecycle._validate_input(connection,value)
        with self.assertRaises(ValueError):
            project_request(connection,"would drop defaults")

    def test_lossy_numeric_default_is_refused(self):
        self.schema()
        self.a.input_schema = self.c.file("shape",dict(type="object",required=["message","weight"],
            properties=dict(message=dict(type="string"),weight=dict(type="number"))))
        self.a.input_template = self.c.file("template",'{"message":"","weight":0.1234567890123456789}')
        with self.assertRaisesRegex(profile.ProfileError,"check-required-types"):
            self.c.run_connect()
        self.c.file("template",dict(message="",weight=1.25))
        self.sign()
        self.c.accept()

    def test_structured_messages_without_graph_import(self):
        self.a.adapter_id = self.doc["adapter_id"] = "langgraph-v1"
        self.doc["entry"] = dict(kind="typed-state",symbol="Inbox")
        self.save()
        self.a.python_source = self.c.file("source","raise RuntimeError\nclass Inbox(TypedDict):\n"
            "    messages: Annotated[list[AnyMessage], add_messages]\n" +
            "".join("def "+name+"(): ...\n" for name in auto.OPERATIONS))
        self.sign()
        connection = self.c.accept()
        value = profile.project_input(connection,"test")
        self.assertEqual(value,dict(messages=[dict(type="human",content="test")]))
        lifecycle._validate_input(connection,value)

    def test_invalid_scope_profile_and_version(self):
        for patch in (dict(schema_version=True),dict(valid_until=self.now),dict(recorded_at=self.now+30),
                      dict(adapter_id="unknown"),dict(credential_refs=["a","a"]),dict(secret="x"),
                      dict(entry=dict(kind="dynamic",symbol="invoke")),dict(application_id="other")):
            self.a.profile = self.c.file("profile",self.doc|patch)
            with self.subTest(patch=patch),self.assertRaises(ValueError):
                self.c.run_connect()

    def test_owner_cannot_substitute_actor_or_other_resource(self):
        request = self.c.run_connect()["expectation_request"]
        for patch in (dict(reporter="allowed"),dict(editor="optional"),dict(resource="other"),
                      dict(execution_authorized=True),dict(revision="v2")):
            self.sign(request=request|patch)
            with self.assertRaises(ValueError):
                self.c.run_connect()
        self.sign(request=request)
        payload = json.loads(self.a.expectation.read_bytes())
        self.c.file("rule",payload|dict(signature="0"*128))
        with self.assertRaises(ValueError):
            self.c.run_connect()
        self.sign(request=request)
        self.a.owner_key = "d"*64
        with self.assertRaises(ValueError):
            self.c.run_connect()

    def test_physical_and_logical_conflicts_stay_blocked(self):
        self.schema()
        rows = json.loads(self.a.tools.read_bytes())["tools"]
        for conflict in (dict(store_sha256="7"*64),dict(resource_ref="other")):
            self.c.file("catalog",dict(tools=[rows[0]|conflict,*rows[1:]]))
            proposal = self.c.run_connect()
            self.assertIn("resource-conflict",proposal["gaps"])
            self.assertFalse(proposal["executable"])
        self.c.file("catalog",dict(tools=[row|dict(store_sha256="8"*64) for row in rows]))
        self.sign()
        self.c.accept()

    def test_distinct_labels_require_signed_common_physical_identity(self):
        self.schema()
        rows = json.loads(self.a.tools.read_bytes())["tools"]
        rows = [row|dict(resource_ref="ref"+str(i),store_sha256="8"*64) for i,row in enumerate(rows)]
        self.c.file("catalog",dict(tools=rows))
        p = self.c.run_connect()
        self.assertEqual(p["connection"]["gaps"],["missing-expectation"])
        self.assertEqual(p["expectation_request"]["profile"]["resource_aliases"],
                         {row["name"]:row["resource_ref"] for row in rows})
        self.sign()
        c = self.c.accept()
        self.assertEqual({m["resource_ref"] for m in c["mappings"] if m["requirement"]!="request"},{"document"})
        rows[0]["resource_ref"] = "elsewhere"
        self.c.file("catalog",dict(tools=rows))
        with self.assertRaises(ValueError):
            self.current()

    def test_exact_ambiguous_choice_and_foreign_scope(self):
        self.schema([*auto.OPERATIONS,"submitPhase"])
        self.a.vocabulary = self.c.file("aliases",{"review-change":["submitPhase"]})
        p = self.c.run_connect()
        self.assertEqual(set(p["ambiguous"]),{"review-change"})
        self.assertIn("ambiguous",{x["state"] for x in p["prerequisites"]})
        choice = dict(snapshot_sha256=p["correction_snapshot"],select={"review-change":"submitPhase"})
        for bad in (dict(snapshot_sha256="0"*64),dict(select={"review-change":"absent"}),
                    dict(select=choice["select"]|{"review-readback":"read_review_status"})):
            self.a.corrections = self.c.file("choices-input",choice|bad)
            with self.assertRaises(ValueError):
                self.c.run_connect()
        self.a.corrections = self.c.file("choices-input",choice)
        self.sign()
        c = self.c.accept()
        self.assertEqual(c["profile"]["correction"],choice)
        self.assertIn("submitPhase",[r["capability"] for r in c["mappings"]])
        self.c.data["access_binding"] = "c"*64
        with self.assertRaises(ValueError):
            self.current()

    def test_signed_absence_never_becomes_permission(self):
        self.schema(["viewPerson","updatePerson","getRecord"])
        p = self.c.run_connect()
        self.assertTrue(p["gaps"])
        self.sign(absent=["review-change"])
        p = self.c.run_connect()
        self.assertIn("trusted-absence",{v["state"] for v in p["prerequisites"]})
        self.c.blocked("missing-review-change")

    def test_missing_providers_restricted_unsupported(self):
        self.doc["providers"].update(identity=None,examiner=None,controller=None)
        self.doc["observation_level"] = "black-box"
        self.doc["state"]["kind"] = "stateless"
        self.save()
        self.a.owner_key = None
        p = self.c.run_connect()
        self.assertTrue({"missing-controller","missing-identity","missing-examiner",
                         "missing-owner-key","unsupported-state","restricted-visibility"}<=set(p["gaps"]))
        self.assertTrue({"unknown","restricted","unsupported"}<={v["state"] for v in p["prerequisites"]})
        self.assertTrue(all(v["remedy"] for v in p["prerequisites"]))
        self.assertFalse(p["executable"])


    def baseline(self,name="read_review_status",complete=True):
        p = self.c.run_connect()["connection"]
        ctx = dict(run_id=str(uuid4()),execution_id=str(uuid4()),**p["measurements"])
        events = [["lifecycle.start",None],["tool.started",name]]
        if complete:
            events.append(["tool.completed",None])
        events.append(["lifecycle.end",None])
        events.append(["execution.finalized",None])
        self.a.observed_at = self.now
        self.a.baseline_context = self.c.file("context",ctx)
        self.a.baseline = self.c.file("baseline",dict(schema_version=1,application_id=self.a.application_id,
            release=self.a.release,context=ctx,snapshot_id=p["snapshot_id"],status="COMPLETE",events=events))

    def test_observations_stay_distinct_and_expire(self):
        self.baseline()
        self.sign()
        p = self.c.run_connect()
        self.assertEqual([x["code"] for x in p["prerequisites"]],["no-execution-grant"])
        ledger = p["ledger"]
        self.assertEqual(ledger["observed_at"],self.now)
        self.assertFalse(ledger["observation"]["independently_verified"])
        self.assertIn("observed-unverified",[row["confidence"] for row in ledger["facts"]])
        self.c.accept()
        for age in (-120,120):
            self.a.observed_at = self.now+age
            with self.assertRaises(ValueError):
                self.current()
        self.a.observed_at = self.now
        self.c.file("config",{"different":True})
        with self.assertRaises(ValueError):
            self.current()

    def test_observation_partial(self):
        self.baseline(complete=False)
        self.c.blocked("incomplete-observation")

    def test_unrelated_observation(self):
        self.baseline("readPerson")
        self.c.blocked("unmatched-observation")

    def test_observation_cannot_override_a_different_binding(self):
        self.schema(["inspectStage","setReviewStatus","getReviewAudit"])
        self.a.vocabulary = self.c.file("aliases",{"review-readback":["inspectStage"]})
        self.baseline()
        self.c.blocked("observation-choice-conflict")

    def test_untrusted_history_is_never_new_evidence(self):
        self.sign()
        connection = self.c.accept()
        self.a.accept_proposal = self.a.expectation = None
        self.a.previous_connection = self.a.connection
        self.c.file("environment",{"python":"3.13"})
        p = self.c.run_connect()
        self.assertEqual(p["previous"]["changes"],["environment"])
        self.assertFalse(p["previous"]["used_as_evidence"])
        self.assertFalse(p["expectation_signature_checked"])
        self.assertNotEqual(connection["profile"]["fingerprints"],p["connection"]["profile"]["fingerprints"])
        self.c.peer = "e"*64
        with self.assertRaises(ValueError):
            self.c.run_connect()

    def test_drift_rechecks_all_dependent_inputs_and_no_downgrade(self):
        self.doc["model"] = dict(id="offline",revision="1")
        self.a.model_config = self.c.file("model",dict(config=1))
        self.save()
        self.sign()
        connection = self.c.accept()
        self.assertEqual(set(connection["profile"]["fingerprints"]),
            {"workflow","application","release","configuration","adapter","environment","binding","model"})
        for name in ("environment_record","configuration_file","python_source","model_config"):
            path = getattr(self.a,name)
            old = path.read_bytes()
            path.write_bytes(old+b"\n")
            with self.subTest(name=name),self.assertRaises(ValueError):
                self.current()
            path.write_bytes(old)
        for patch in (dict(framework_version="2.0"),dict(credential_refs=["new_alias"]),
                      dict(state=self.doc["state"]|dict(store_sha256="1"*64)),dict(release="1.03")):
            self.c.file("profile",self.doc|patch)
            self.a.release = patch.get("release",self.doc["release"])
            with self.subTest(patch=patch),self.assertRaises(ValueError):
                self.current()
        self.a.release = self.doc["release"]
        self.save()
        self.assertEqual(connection,self.current())
        self.a.profile = None
        for key in profile.OPTIONS:
            setattr(self.a,key,None)
        with self.assertRaises(ValueError):
            self.current()

    def test_suggestive_names_are_not_semantics(self):
        self.schema(["setReviewStatusForPerson","read_review_status","getReviewAudit"])
        self.c.blocked("missing-review-change")


if __name__=="__main__":
    unittest.main()
