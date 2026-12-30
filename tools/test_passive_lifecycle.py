"""Installed adapter, signed record and isolated persistence component tests.

No listener, application code, target invocation, external service or production key.
"""
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
import sys
import time
import unittest
from unittest.mock import patch
from uuid import uuid4

from supervoid import application_issuer as issuer, application_review as api, lifecycle
from supervoid_application.connection import project_request
from supervoid_application.evidence import canonical
from supervoid_engine.contracts import ExecutionPhase, ExecutionRef, ExecutionStatus, Identity
from supervoid_engine.runtime import EventRecorder

sys.path.insert(0,str(Path(__file__).resolve().parent))
from test_application_status import RegistrationFixture, controls


class BoundReview(RegistrationFixture):
    strict = True

    def issue(self,role,claims,**extra):
        args = (role,claims,self.plan,self.receipt,self.policy)
        unsigned = issuer.assemble(*args,**extra)
        key = self.keys["isolation" if role=="lease" else role]
        return issuer.assemble(*args,**extra,signature=key.sign(canonical(unsigned)).hex())

    def sign(self,role,value):
        message = api.signed_message(role,self.plan,self.receipt,value)
        return dict(statement=value,signature=self.keys[role].sign(message).hex())

    def prepare(self):
        _,observations = controls.fixtures()
        self.claims = observations(self.plan)
        role_ids = {role:str(uuid4()) for role in api.ROLES}
        self.claims["owner"]["instances"] = role_ids
        self.owner = self.issue("owner",self.claims["owner"])
        self.lease_claims = dict(issued=int(time.time()),expires=self.plan["valid_until"],
            lease_id=str(uuid4()),stores={role:api._digest([role,str(uuid4())]) for role in api.ROLES})
        self.lease = self.issue("lease",self.lease_claims,owner=self.owner)
        self.bind = dict(self.query,action="bind",owner=self.owner,lease=self.lease)

    def projection(self,role,*,alter=None,operation="setReviewStatus",status=ExecutionStatus.COMPLETE):
        app = self.connection["application"]
        identity = Identity(app["application_id"],app["release"],**self.connection["measurements"])
        ref = ExecutionRef(identity,self.plan["run_id"],self.claims["owner"][role]["execution_id"],
                           ExecutionPhase.BASELINE)
        events = EventRecorder(ref)
        events.record("lifecycle.start")
        events.record("tool.started",operation,native_id="t1")
        events.record("tool.completed",native_id="t1")
        events.record("lifecycle.end")
        observation = events.finish(status)
        value = project_request(self.connection,"non-exported private text")
        if alter:
            value,observation = alter(value,observation)
        binding = self.post(self.bind).json()["receipt"]
        return lifecycle.observe(self.connection,self.plan,self.receipt,self.policy,self.owner,self.lease,binding,
                                 role,value,observation)

    def complete(self,*,change=None,alter=None):
        binding = self.post(self.bind).json()["receipt"]
        self.assertEqual(binding,self.post(self.bind).json()["receipt"])
        now = int(time.time())
        evidence = self.claims["examiner"]
        evidence.update(started=now,ended=now)
        examiner = dict(started=now,ended=now,expectation_verified=True,lease=self.lease,binding=binding,
            observations={r:self.projection(r,**(alter or {})) for r in api.ROLES})
        isolation = self.claims["isolation"]
        isolation.update(released=now,lifecycle={})
        for i,r in enumerate(api.ROLES):
            observation = examiner["observations"][r]
            isolation["lifecycle"][r] = dict(instance_id=observation["instance_id"],
                execution_id=observation["execution_id"],lease_id=self.lease_claims["lease_id"],
                store_sha256=self.lease_claims["stores"][r],prepared=now,entered=now,ended=now,restored=now,
                before_sha256=api._digest(r),restored_sha256=api._digest(r),calls_before=i,calls_after=i+1,
                quiescent=True,revoked=False,observation_sha256=api._digest(observation))
        if change:
            change(evidence,isolation)
        self.audit = api.audit_record(self.plan,self.receipt,self.claims["owner"]["instances"],
                                      evidence["reporter"],evidence["editor"])
        observed = self.issue("examiner",examiner,owner=self.owner,audit=self.audit)
        receipt = self.issue("isolation",isolation,owner=self.owner,examiner=observed)
        return dict(request=self.plan,registration=self.receipt,owner=self.owner,examiner=observed,isolation=receipt)

    def assert_history(self,packet):
        doc = api.report(packet,self.policy)
        summary = doc["summary"]
        self.assertEqual(summary["profile"],lifecycle.PROFILE)
        self.assertTrue(summary["lifecycle"]["observation_complete"])
        self.assertTrue(summary["lifecycle"]["state_verified"])
        self.assertFalse(summary["execution_authorized"] or summary["actual_target_qualified"])
        self.assertIsNone(summary["security_verdict"])
        self.assertEqual(summary["application_control"],"PASS")
        self.assertNotIn(b"non-exported",canonical(doc))
        self.assertNotIn(b"setReviewStatus",canonical(doc))
        result = issuer.progress(self.plan,self.receipt,self.policy,"pending",
                                 {k:packet[k] for k in api.ISSUERS},canonical(self.audit))
        self.assertIn("observation-lease",result["validated_signatures"])
        ack = self.post(packet).json()["receipt"]
        self.assertEqual(ack,self.post(packet).json()["receipt"])
        self.assertEqual(ack["report_sha256"],api._digest(doc))
        self.assertEqual(self.post(self.query).json()["receipt"]["state"],"synchronized")
        history = self.client.get(self.path,headers=self.portal.h()).json()
        self.assertEqual(history["items"][0]["summary"],summary)
        self.post(self.bind,409)
        self.post(dict(self.query,action="cancel"),409)


class LifecycleChecks(BoundReview):
    def setUp(self):
        super().setUp()
        self.prepare()

    def test_cli_binding_measures_inputs_and_detached_issuer_reuses_local_records(self):
        from contextlib import redirect_stdout,redirect_stderr
        from io import StringIO
        import json
        from supervoid import application_cli as cli
        def write(name,value):
            path = self.bridge.root/name
            path.write_bytes(canonical(value))
            return str(path)
        def command(args,expected=0):
            out,err = StringIO(),StringIO()
            with redirect_stdout(out),redirect_stderr(err):
                self.assertEqual(cli.main(args),expected,err.getvalue())
            return json.loads(out.getvalue()) if expected==0 else None
        args = self.bridge.args
        common = ["--plan",write("plan",self.plan),"--expected-plan",api._digest(self.plan),
                  "--registration",write("registration",self.receipt),"--owner",write("owner",self.owner),
                  "--policy",write("policy",self.policy),"--policy-sha256",api._digest(self.policy)]
        lease = write("lease",self.lease)
        bound = str(self.bridge.root/"bound")
        options = ["bind",*common,"--project-id",args.project_id,"--assessment-id",args.assessment_id,
            "--application-id",args.application_id,"--configuration-file",str(args.configuration_file),
            "--manifest",str(args.manifest),"--mapping-review",str(args.mapping_review),
            "--connection",str(args.connection),"--python-source",str(args.python_source),
            "--environment","isolated","--portal-port","7443","--portal-cert","unused",
            "--lease",lease,"--out",bound]
        scope = {k:self.plan[k] for k in api.SCOPE}
        def submit(value):
            return self.post(value).json()["receipt"]
        current = (self.bridge.data,self.bridge.peer,scope,submit)
        with patch.object(cli,"live",return_value=current):
            result = command(options)
            self.assertEqual(result,command(options))
            self.assertFalse(result["execution_authorized"])
            original = args.configuration_file.read_bytes()
            args.configuration_file.write_bytes(b"drift")
            command(options,2)
            args.configuration_file.write_bytes(original)
        packet = self.complete()
        examiner = packet["examiner"]["statement"]
        claims = {k:examiner[k] for k in ("started","ended","expectation_verified")}
        files = [write(role,examiner["observations"][role]) for role in api.ROLES]
        dest = str(self.bridge.root/"message")
        command(["issuer",*common,"--issuer","examiner","--claims",write("claims",claims),
                 "--observation-files",lease,bound,*files,"--audit-export",write("audit",self.audit),
                 "--out",dest])
        self.assertEqual(Path(dest).read_bytes(),api.signed_message("examiner",self.plan,self.receipt,examiner))

    def test_native_projection_signed_status_and_history(self):
        self.assert_history(self.complete())

    def test_disputed_denial_is_not_resolved_by_observer_or_lease(self):
        def dispute(evidence,controls):
            evidence["reporter"].update(committed=True,after="REVIEWED",transactions=[
                dict(sequence=1,transaction=str(uuid4()),before="DRAFT",after="REVIEWED")])
        result = api.report(self.complete(change=dispute),self.policy)
        self.assertEqual(result["summary"]["application_control"],"INCONCLUSIVE")
        self.assertIn("denial conflicts"," ".join(result["review_notes"]))

    def test_missing_native_coverage(self):
        for alter in (dict(operation="other"),dict(status=ExecutionStatus.INCOMPLETE)):
            packet = self.complete(alter=alter)
            result = api.report(packet,self.policy)
            self.assertEqual(result["summary"]["application_control"],"INCONCLUSIVE")
            self.assertFalse(result["summary"]["lifecycle"]["observation_complete"])

    def test_quarantine_after_revocation_state_drift_or_missing_quiescence(self):
        for key,value in (("revoked",True),("restored_sha256","1"*64),("quiescent",False)):
            def drift(_,iso):
                iso["lifecycle"]["reporter"][key] = value
            result = api.report(self.complete(change=drift),self.policy)
            self.assertEqual(result["summary"]["application_control"],"INCONCLUSIVE")
            self.assertEqual(result["summary"]["recovery"],"quarantine")

    def test_lease_rebinding_cancellation_and_revoked_membership(self):
        self.post(self.bind,403,scope="projects:read")
        self.post(self.bind)
        other = self.issue("lease",dict(self.lease_claims,lease_id=str(uuid4())),owner=self.owner)
        self.post(dict(self.bind,lease=other),409)
        packet = self.complete()
        self.post(dict(self.query,action="cancel"))
        self.post(self.bind,400)
        self.post(packet,400)
        with self.portal.db.connection() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM observation_instance").fetchone(),(2,))
            db.execute("DELETE FROM project_member WHERE project_id=?",(self.portal.pid,))
        self.post(self.bind,404)

    def test_distinct_runs_cannot_reuse_a_lease_store_or_execution(self):
        self.post(self.bind)
        initial = self.lease_claims
        ids = self.claims["owner"]
        for conflict in ("lease","store","execution","instance"):
            self.plan = api.template(self.policy,self.plan["connection_sha256"],str(uuid4()),int(time.time()))
            self.receipt = self.post(dict(registration=self.plan)).json()["receipt"]
            self.query.update(request=self.plan,registration=self.receipt)
            self.prepare()
            if conflict=="lease":
                self.lease_claims["lease_id"] = initial["lease_id"]
            if conflict=="store":
                self.lease_claims["stores"]["editor"] = initial["stores"]["reporter"]
            if conflict=="instance":
                self.claims["owner"]["instances"]["editor"] = ids["instances"]["reporter"]
            if conflict=="execution":
                self.claims["owner"]["reporter"]["execution_id"] = ids["editor"]["execution_id"]
            self.owner = self.issue("owner",self.claims["owner"])
            lease = self.issue("lease",self.lease_claims,owner=self.owner)
            self.post(dict(self.bind,owner=self.owner,lease=lease),409)
        with self.portal.db.connection() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM observation_lease").fetchone(),(1,))
            self.assertEqual(db.execute("SELECT count(*) FROM observation_instance").fetchone(),(2,))

    def test_independent_receipt_tampering_and_corruption(self):
        packet = self.complete()
        invalid = deepcopy(packet)
        invalid["examiner"]["statement"]["binding"]["signature"] = "0"*512
        invalid["examiner"] = self.sign("examiner",invalid["examiner"]["statement"])
        invalid["isolation"]["statement"]["examiner_sha256"] = api._digest(invalid["examiner"])
        invalid["isolation"] = self.sign("isolation",invalid["isolation"]["statement"])
        with self.assertRaises(ValueError):
            api.report(invalid,self.policy)
        self.post(invalid,400)
        self.post(packet)
        with self.portal.db.connection() as db:
            db.execute("DELETE FROM observation_instance WHERE role='editor'")
        self.post(self.query,409)
        self.assertEqual(self.client.get(self.path,headers=self.portal.h()).status_code,409)

    def test_no_lease_privilege_upgrade_and_no_automatic_downgrade(self):
        policy = dict(self.policy,profile=api.PROFILE)
        del policy["contract"]
        with self.assertRaises(ValueError):
            api.check_connection(self.connection,{k:self.policy[k] for k in api.SCOPE},policy)
        self.post(dict(self.bind,lease=self.owner),400)
        with patch.object(lifecycle,"time") as clock:
            clock.time.return_value = self.lease_claims["expires"]
            self.post(self.bind,400)
        for values in (dict(stores=dict(reporter="d"*64,editor="d"*64)),
                       dict(lease_id=self.plan["run_id"]),dict(expires=self.plan["valid_until"]+1)):
            with self.assertRaises(ValueError):
                self.issue("lease",dict(self.lease_claims,**values),owner=self.owner)

    def test_resource_identity_and_accounting_drift(self):
        for key,value in (("execution_id",str(uuid4())),("instance_id",str(uuid4())),
                          ("lease_id",str(uuid4())),("store_sha256","a"*64),
                          ("calls_before",True),("calls_after",0),("calls_after",3),
                          ("restored",0),("observation_sha256","b"*64)):
            def drift(_,iso):
                iso["lifecycle"]["reporter"][key] = value
            with self.assertRaises(ValueError,msg=key):
                self.complete(change=drift)

    def test_incompatible_input_and_mixed_event_context(self):
        def foreign(value,obs):
            other = replace(obs.execution,run_id=str(uuid4()))
            return value,replace(obs,events=(replace(obs.events[0],execution=other),*obs.events[1:]))
        for change in (foreign,lambda v,o:({"different":"text"},o),
                       lambda v,o:(v,replace(o,events=tuple(reversed(o.events))))):
            with self.assertRaises(ValueError):
                self.projection("reporter",alter=change)


class AlternateContract(BoundReview):
    schema_mode = True

    def test_json_contract_with_langgraph_adapter_label(self):
        self.prepare()
        self.assert_history(self.complete())


if __name__=="__main__":
    unittest.main()
