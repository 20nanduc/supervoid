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

    def get_binding(self):
        return self.post(self.bind).json()["receipt"]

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
        binding = self.get_binding()
        return lifecycle.observe(self.connection,self.plan,self.receipt,self.policy,self.owner,self.lease,binding,
                                 role,value,observation)

    def complete(self,*,change=None,alter=None):
        binding = self.get_binding()
        self.assertEqual(binding,self.get_binding())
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


class ReportRecoveryChecks(BoundReview):
    def setUp(self):
        from argparse import Namespace
        from supervoid import application_cli
        super().setUp()
        self.prepare()
        self.packet = self.complete()
        self.doc = api.report(self.packet,self.policy)
        self.lookup = dict(action="recover-report",run_id=self.plan["run_id"],
                           policy_sha256=api._digest(self.policy),report_sha256=api._digest(self.doc))
        self.scope = {k:self.policy[k] for k in api.SCOPE}
        self.out = self.file.with_name("recovered.json")
        self.args = Namespace(action="recover-report",run_id=self.lookup["run_id"],
            expected_report=self.lookup["report_sha256"],policy=self.file,policy_sha256=self.lookup["policy_sha256"],
            project_id=self.policy["project_id"],assessment_id=self.policy["assessment_id"],report=self.out)
        self.execute = application_cli.execute

    def recover(self,reply=None,scope=None):
        def submit(value):
            self.assertEqual(value,self.lookup)
            if reply is not None:
                return reply
            response = self.post(value,scope="projects:read")
            self.assertEqual(response.headers["cache-control"],"no-store")
            return response.json()["receipt"]
        return self.execute(self.args,session=(None,None,scope or self.scope,submit))

    def test_exact_report_after_sync_and_pinned_offline_replay(self):
        self.post(self.lookup,404)
        receipt = self.post(self.packet).json()["receipt"]
        before = self.client.get(self.path,headers=self.portal.h()).json()
        self.assertEqual(set(before["items"][0]),{"summary","prior_installation","report_sha256"})
        result = self.recover()
        self.assertEqual(result["report_sha256"],receipt["report_sha256"])
        self.assertEqual(result["state"],"recovered")
        self.assertNotIn("packet",result)
        self.assertIsNone(result["summary"]["security_verdict"])
        self.assertFalse(result["summary"]["execution_authorized"])
        self.assertEqual(self.out.read_bytes(),canonical(self.doc))
        self.assertEqual(self.recover(),result)
        self.assertEqual(self.client.get(self.path,headers=self.portal.h()).json(),before)
        self.args.action = "show"
        with patch("time.time",return_value=self.policy["expires"]+1):
            offline = self.execute(self.args)
            self.assertFalse(offline["portal_state_checked"] or offline["policy_active_at_read"])
            self.assertEqual(offline["report_sha256"],receipt["report_sha256"])
        for run,digest in [(None,self.args.expected_report),(self.args.run_id,None),
                           (str(uuid4()),self.args.expected_report),(self.args.run_id,"f"*64)]:
            self.args.run_id,self.args.expected_report = run,digest
            with self.assertRaises(ValueError):
                self.execute(self.args)

    def test_foreign_or_stale_selections_and_membership(self):
        self.post(self.packet)
        for change in (dict(run_id=str(uuid4())),dict(report_sha256="0"*64),dict(policy_sha256="1"*64)):
            self.post(self.lookup|change,404)
        for field in ("project_id","assessment_id"):
            self.post(self.lookup,404,path=self.path.replace(self.scope[field],str(uuid4())))
        self.post(self.lookup,404,user="same")
        self.post(self.lookup,401,scope="projects:write")
        self.post(dict(self.lookup,report_sha256=""),400)
        self.post(dict(self.lookup,request=self.plan),400)
        for extra in ({"origin":"https://testserver"},{"cookie":"session=example"}):
            response = self.client.post(self.path,content=canonical(self.lookup),headers=self.portal.h()|
                {"x-supervoid-challenge":"a"*64,"content-type":"application/json"}|extra)
            self.assertEqual(response.status_code,400)
        with patch.object(api,"time") as clock:
            clock.time.return_value = self.policy["expires"]
            self.post(self.lookup,400)
        with self.portal.db.connection() as db:
            db.execute("DELETE FROM project_member WHERE project_id=?",(self.portal.pid,))
        self.post(self.lookup,404)

    def test_forged_response_or_changed_registration_cannot_create_file(self):
        self.post(self.packet)
        forged = deepcopy(self.packet)
        forged["owner"]["signature"] = "0"*128
        valid = dict(packet=self.packet,report_sha256=self.lookup["report_sha256"])
        for reply in (dict(valid,packet=forged),dict(valid,report_sha256="0"*64),dict(valid,verdict="PASS"),{}):
            with self.assertRaises(ValueError):
                self.recover(reply)
        with self.assertRaises(ValueError):
            self.recover(valid,dict(self.scope,principal_sha256="f"*64))
        self.args.run_id = self.lookup["run_id"] = str(uuid4())
        with self.assertRaises(ValueError):
            self.recover(valid)
        self.lookup["run_id"] = self.plan["run_id"]
        with self.portal.db.connection() as db:
            db.execute("UPDATE application_registration SET nonce=?",("0"*64,))
        self.post(self.lookup,400)
        self.assertFalse(self.out.exists())

    def test_refuse_to_overwrite_or_follow_links(self):
        self.post(self.packet)
        self.out.write_bytes(b"{}")
        with self.assertRaises((ValueError,KeyError)):
            self.recover()
        self.assertEqual(self.out.read_bytes(),b"{}")
        self.out.unlink()
        self.out.symlink_to(self.file)
        with self.assertRaises(ValueError):
            self.recover()
        self.assertEqual(self.file.read_bytes(),canonical(self.policy))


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
        packet = self.complete(change=dispute)
        result = api.report(packet,self.policy)
        ack = self.post(packet).json()["receipt"]
        recovered = self.post(dict(action="recover-report",run_id=self.plan["run_id"],
            policy_sha256=api._digest(self.policy),report_sha256=ack["report_sha256"])).json()["receipt"]
        self.assertEqual(api.report(recovered["packet"],self.policy),result)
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


class ResumeChecks(BoundReview):
    """Exercise a single CLI boundary per test against prebuilt local checkpoints."""
    def setUp(self):
        super().setUp()
        self.prepare()
        self.folder = self.bridge.root/"draft"
        self.folder.mkdir()
        args = self.bridge.args
        self.base = ["review","--project-id",args.project_id,"--assessment-id",args.assessment_id,
            "--application-id",args.application_id,"--release",args.release,"--adapter-id",args.adapter_id,
            "--review-resource",args.review_resource,"--python-source",str(args.python_source),
            "--configuration-file",str(args.configuration_file),"--directory",str(self.folder),
            "--portal-port","7443","--portal-cert","unused"]
        self.pinned = ["--policy-sha256",api._digest(self.policy)]
        self.consent = [*self.pinned,"--expected-plan",api._digest(self.plan),"--confirm-review-only"]
        self.submissions = []

    def write(self,stem,value):
        (self.folder/(stem+".json")).write_bytes(canonical(value))

    def seed(self,*,plan=True,registration=True):
        for target,source in (("application","manifest"),("choices","mapping_review"),("connection","connection")):
            (self.folder/(target+".json")).write_bytes(getattr(self.bridge.args,source).read_bytes())
        self.write("application-policy",self.policy)
        if plan:
            self.write("application-plan",self.plan)
        if registration:
            self.write("registration",self.receipt)

    def command(self,*options,rc=0,lose_ack=False):
        from contextlib import redirect_stdout,redirect_stderr
        from io import StringIO
        import json
        from supervoid import application_cli as cli
        def submit(value):
            self.submissions.append(value.get("action","submit"))
            response = self.post(value).json()["receipt"]
            if lose_ack and "examiner" in value:
                raise TimeoutError
            return response
        scope = {key:self.policy[key] for key in api.SCOPE}
        session = self.bridge.data,self.bridge.peer,scope,submit
        out,err = StringIO(),StringIO()
        with redirect_stdout(out),redirect_stderr(err),patch.object(cli,"live",return_value=session) as live:
            self.assertEqual(cli.main([*self.base,*options]),rc,err.getvalue())
            live.assert_called_once()
        result = json.loads((err if rc else out).getvalue())
        self.assertFalse(result["execution_authorized"])
        self.assertIsNone(result["security_verdict"])
        return result

    def test_local_adapter_derives_scope_and_rejects_evidence_replacement(self):
        self.seed()
        self.write("owner",self.owner)
        self.write("lease",self.lease)
        self.write("binding",self.post(self.bind).json()["receipt"])
        pins = dict(policy_sha256=api._digest(self.policy),expected_plan=api._digest(self.plan))
        ref = lifecycle.observation_ref(self.folder,"reporter",**pins)
        self.assertEqual(ref.execution_id,self.claims["owner"]["reporter"]["execution_id"])
        events = EventRecorder(ref)
        events.record("lifecycle.start")
        events.record("tool.started","setReviewStatus",native_id="t1")
        events.record("tool.completed",native_id="t1")
        events.record("lifecycle.end")
        data = events.finish(ExecutionStatus.COMPLETE)
        for _ in range(2):
            digest = lifecycle.save_observation(self.folder,"reporter","private input",data,**pins)
            raw = (self.folder/"reporter-observation.json").read_bytes()
            self.assertNotIn(b"private input",raw)
            self.assertEqual(digest,api.sha256(raw).hexdigest())
        with self.assertRaises(ValueError):
            lifecycle.save_observation(self.folder,"editor","private input",data,**pins)
        with self.assertRaises(ValueError):
            lifecycle.save_observation(self.folder,"reporter","private input",
                                       replace(data,status=ExecutionStatus.ERROR),**pins)
        with self.assertRaises(ValueError):
            lifecycle.observation_ref(self.folder,"reporter",**dict(pins,expected_plan="b"*64))
        self.write("binding",dict(bound_at=0,signature="0"*512))
        with self.assertRaises(ValueError):
            lifecycle.observation_ref(self.folder,"reporter",**pins)

    def test_native_parity_preserves_type_effect_order_and_does_not_mutate(self):
        a = dict(execution_id=str(uuid4()),store_id=str(uuid4()),input="private input",output={"ok":True},
                 effects=["one","two"],configuration={"flag":1},baseline={"status":"DRAFT"})
        b = dict(deepcopy(a),execution_id=str(uuid4()),store_id=str(uuid4()))
        original = deepcopy(b)
        result = lifecycle.compare_native(self.connection,a,b)
        self.assertTrue(result["matched"])
        self.assertFalse(result["execution_authorized"])
        self.assertIsNone(result["security_verdict"])
        self.assertNotIn("private input",str(result))
        self.assertEqual(b,original)
        for key,value in (("output",{"ok":1}),("configuration",{"flag":True}),("effects",["two","one"]),
                          ("input","other"),("baseline",{})):
            result = lifecycle.compare_native(self.connection,a,dict(b,**{key:value}))
            self.assertEqual(result["differences"],[key])
        for change in (dict(store_id=a["store_id"]),dict(effects=None),dict(output=object())):
            with self.assertRaises(ValueError):
                lifecycle.compare_native(self.connection,a,dict(b,**change))

    def test_mapping_confirmation_and_independent_requirements(self):
        preview = self.command()
        self.assertEqual(preview["next_action"],"review-proposal")
        self.assertFalse(list(self.folder.iterdir()))
        self.command("--accept-proposal","b"*64,rc=2)
        self.assertFalse(list(self.folder.iterdir()))
        result = self.command("--accept-proposal",preview["proposal"]["proposal_sha256"])
        self.assertEqual(result["state"],"mapping-reviewed")
        required = result["requirements"]
        self.assertEqual(required["profile"],lifecycle.PROFILE)
        self.assertTrue(all(self.policy[k]==v for k,v in required.items()))
        self.assertFalse(self.submissions)

    def test_requirements_export_is_repeatable_and_never_overwrites(self):
        self.seed(plan=False,registration=False)
        result = self.command()
        required = result["requirements"]
        path = self.folder/"requirements.json"
        self.assertEqual(path.read_bytes(),canonical(required))
        self.assertEqual(result["requirements_sha256"],api._digest(required))
        self.assertEqual(self.command(),result)
        self.assertFalse(set(required)&{"keys","not_before","expires"})
        path.write_bytes(b"other")
        self.assertEqual(self.command(rc=2)["stage"],"requirements")
        self.assertEqual(path.read_bytes(),b"other")
        self.assertFalse(self.submissions)

    def test_operator_prepares_only_the_approved_scope_and_public_settings(self):
        from supervoid import application_cli as cli
        from argparse import Namespace
        self.seed(plan=False,registration=False)
        result = self.command()
        settings = {k:self.policy[k] for k in ("keys","not_before","expires")}
        self.write("public",settings)
        options = Namespace(action="prepare-policy",requirements=self.folder/"requirements.json",
                            expected_requirements=result["requirements_sha256"],
                            issuer_settings=self.folder/"public.json",out=self.folder/"prepared.json")
        with patch.object(cli,"live",side_effect=AssertionError):
            for invalid in (dict(settings,mode="other"),dict(settings,private_key="private"),
                            dict(settings,keys=dict(settings["keys"],owner=settings["keys"]["examiner"])),
                            dict(settings,not_before=1,expires=2)):
                self.write("public",invalid)
                with self.assertRaises(ValueError):
                    cli.execute(options)
                self.assertFalse(options.out.exists())
            self.write("public",settings)
            with patch.object(options,"expected_requirements","b"*64), self.assertRaises(ValueError):
                cli.execute(options)
            self.assertFalse(options.out.exists())
            saved = cli.execute(options)
            self.assertFalse(saved["execution_authorized"])
            self.assertEqual(saved["policy_sha256"],api._digest(self.policy))
            self.assertEqual(options.out.read_bytes(),canonical(self.policy))
            self.assertEqual(cli.execute(options),saved)
            self.write("public",dict(settings,expires=settings["expires"]+1))
            with self.assertRaises(ValueError):
                cli.execute(options)
            self.assertEqual(options.out.read_bytes(),canonical(self.policy))

    def test_plan_never_registers_implicitly_or_accepts_changed_scope(self):
        self.seed(plan=False,registration=False)
        self.command("--policy-sha256","1"*64,rc=2)
        self.command(*self.consent,rc=2)
        first = self.command(*self.pinned)
        self.assertEqual(first["state"],"plan")
        self.assertEqual(first,self.command(*self.pinned))
        self.command(*self.consent,rc=2)
        self.command(*self.pinned,"--release","other",rc=2)
        self.bridge.args.configuration_file.write_text("different")
        self.command(*self.pinned,rc=2)
        self.assertFalse(self.submissions)

    def test_lost_registration_reply_is_recovered_without_duplicate(self):
        self.seed(registration=False)
        result = self.command(*self.consent)
        self.assertEqual(result["state"],"registered")
        self.assertEqual(result["missing"],["owner.json","lease.json"])
        self.assertEqual(self.submissions,["submit","inspect"])
        self.assertEqual((self.folder/"registration.json").read_bytes(),canonical(self.receipt))
        self.command(*self.consent)
        self.assertEqual(self.submissions[-2:],["inspect","inspect"])

    def test_bind_once_and_stop_at_missing_evidence(self):
        self.seed()
        self.write("owner",self.owner)
        self.write("lease",self.lease)
        first = self.command(*self.consent)
        self.assertEqual(first["state"],"observation-bound")
        self.assertEqual(first["missing"],["audit.json","examiner.json","isolation.json"])
        self.assertEqual(first,self.command(*self.consent))
        self.assertEqual(self.submissions,["inspect","bind","inspect","inspect"])
        self.assertFalse((self.folder/"application-report.json").exists())
        self.post(dict(self.query,action="cancel"))
        self.assertEqual(self.command(*self.consent)["state"],"cancelled")

    def records(self):
        self.seed()
        packet = self.complete()
        for k in api.ISSUERS:
            self.write(k,packet[k])
        self.write("audit",self.audit)
        self.write("lease",self.lease)
        self.write("binding",packet["examiner"]["statement"]["binding"])
        return packet

    def test_collection_waits_for_explicit_report_digest_and_reconciles_retries(self):
        self.records()
        local = self.command(*self.consent)
        self.assertEqual(local["state"],"local-report")
        self.assertEqual(local,self.command(*self.consent))
        self.command(*self.consent,"--sync-report","1"*64,rc=2)
        for field in ("--application-id","--release","--review-resource"):
            self.command(*self.consent,"--sync-report",local["report_sha256"],field,"foreign",rc=2)
        self.assertNotIn("submit",self.submissions)
        self.bridge.args.python_source.unlink()
        sent = self.command(*self.consent,"--sync-report",local["report_sha256"])
        self.assertEqual(sent["state"],"synchronized")
        self.assertEqual(sent,self.command(*self.consent,"--sync-report",local["report_sha256"]))
        self.assertEqual(self.submissions.count("submit"),2)
        self.assertNotIn("bind",self.submissions)


    def test_committed_sync_with_lost_ack_is_recovered_without_another_registration(self):
        self.records()
        local = self.command(*self.consent)
        sync = [*self.consent,"--sync-report",local["report_sha256"]]
        self.assertEqual(self.command(*sync,rc=2,lose_ack=True)["stage"],"sync")
        ack = self.folder/"application-report.json.ack.json"
        self.assertFalse(ack.exists())
        self.assertEqual(self.command(*self.consent)["state"],"synchronized")
        result = self.command(*sync)
        self.assertEqual(result["receipt"]["report_sha256"],local["report_sha256"])
        self.assertEqual(ack.read_bytes(),canonical(result["receipt"]))
        with self.portal.db.connection() as db:
            for table in ("signed_review","evidence_request","observation_lease"):
                self.assertEqual(db.execute("SELECT count(*) FROM "+table).fetchone(),(1,))

    def test_cancelled_outbox_does_not_recommend_sync_or_present_a_control(self):
        self.records()
        local = self.command(*self.consent)
        file = self.folder/"application-report.json"
        raw = file.read_bytes()
        self.post(dict(self.query,action="cancel"))
        for options in ([],["--sync-report",local["report_sha256"]]):
            cancelled = self.command(*self.consent,*options)
            self.assertEqual(cancelled["state"],"cancelled")
            self.assertNotIn("summary",cancelled)
        self.assertEqual(file.read_bytes(),raw)
        self.assertNotIn("submit",self.submissions)

    def test_unconfirmed_or_missing_role_blocks_creation_until_both_close(self):
        with patch("time.time",return_value=int(time.time())):
            examined = self.records()["examiner"]["statement"]
            path = self.folder/"application-report.json"
            for role in api.ROLES:
                start = dict(self.bind,action="open-capture",binding=examined["binding"],role=role,digest=None)
                self.post(start)
                wait = self.command(*self.consent)
                self.assertEqual((wait["state"],wait["role"]),("closure-unconfirmed",role))
                self.assertNotIn("summary",wait)
                self.assertFalse(path.exists())
                self.post(dict(start,action="close-capture",digest=api._digest(examined["observations"][role])))
                if role=="reporter":
                    partial = self.command(*self.consent)
                    self.assertEqual((partial["state"],partial["role"]),("missing-observation","editor"))
                    self.assertFalse(path.exists())
            local = self.command(*self.consent)
            self.assertEqual(local["state"],"local-report")
            self.assertTrue(path.exists())
            with self.portal.db.connection() as db:
                db.execute("UPDATE observation_capture SET digest=? WHERE role='editor'",("a"*64,))
            self.assertEqual(self.command(*self.consent,rc=2)["stage"],"capture")
            self.assertNotIn("submit",self.submissions)

    def test_recovery_uses_only_existing_signed_evidence_on_the_original_installation(self):
        self.records()
        self.bridge.args.python_source.unlink()
        self.bridge.args.configuration_file.unlink()
        self.bridge.peer = "new-transport-leaf"
        self.command(*self.consent,rc=2)
        self.command(*self.consent,"--recover-records","--review-resource","wrong",rc=2)
        self.command(*self.pinned,"--recover-records",rc=2)
        result = self.command(*self.consent,"--recover-records")
        self.assertEqual(result["state"],"local-report")
        self.assertEqual(self.submissions,["inspect"])
        self.assertEqual(result,self.command(*self.consent))

    def test_changed_portal_store_refuses_local_collection(self):
        self.records()
        with self.portal.db.connection() as db:
            db.execute("UPDATE observation_instance SET store_hash=? WHERE role='reporter'",("a"*64,))
        self.assertEqual(self.command(*self.consent,rc=2)["stage"],"binding")
        self.assertEqual(self.command(*self.consent,"--recover-records",rc=2)["stage"],"capture")
        self.assertFalse((self.folder/"application-report.json").exists())

    def test_recovery_rejects_incomplete_records_and_mismatched_local_lease(self):
        self.records()
        path = self.folder/"isolation.json"
        raw = path.read_bytes()
        path.unlink()
        self.command(*self.consent,"--recover-records",rc=2)
        path.write_bytes(raw)
        self.write("lease",dict(self.lease,signature="a"*128))
        self.command(*self.consent,"--recover-records",rc=2)
        self.assertFalse(self.submissions)
        self.assertFalse((self.folder/"application-report.json").exists())

    def test_recovery_cannot_cross_installations_or_principals(self):
        from supervoid import application_cli as cli
        self.records()
        scope = {k:self.policy[k] for k in api.SCOPE}
        for key in ("installation_sha256","principal_sha256","draft_sha256"):
            with self.subTest(changed=key), patch.object(cli,"live",return_value=(
                    self.bridge.data,self.bridge.peer,dict(scope,**{key:"f"*64}),self.fail)):
                with patch("sys.stderr"):
                    self.assertEqual(cli.main([*self.base,*self.consent,"--recover-records"]),2)
        self.assertFalse((self.folder/"application-report.json").exists())


class AlternateContract(BoundReview):
    schema_mode = True

    def test_json_contract_with_langgraph_adapter_label(self):
        self.prepare()
        with self.assertRaises(ValueError):
            self.projection("reporter",alter=lambda value,obs:("raw",obs))
        self.assert_history(self.complete())


if __name__=="__main__":
    unittest.main()
