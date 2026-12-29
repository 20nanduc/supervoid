"""Generated evidence records only. No application, network target or durable signing material."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from uuid import uuid4

import httpx
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from test_live_preflight import LivePreflightTests
from review_workspace import serve, review_store
from supervoid_application import evidence as ev
from supervoid_application.portal_preflight import _digest


def uid():
    return str(uuid4())


def credentials(project, pins):
    secrets = {role:Ed25519PrivateKey.generate() for role in ev.ISSUERS}
    policy = dict(profile=ev.PROFILE,project_id=project,**pins,
                  keys={role:key.public_key().public_bytes_raw().hex() for role,key in secrets.items()})
    return secrets,policy


def sign(request,secrets,claims):
    packet = dict(request=request)
    for role in ev.ISSUERS:
        entry = deepcopy(claims[role])
        if role=="examiner":
            entry["owner_sha256"] = _digest(packet["owner"])
        if role=="isolation":
            entry["examiner_sha256"] = _digest(packet["examiner"])
        signature = secrets[role].sign(ev.signed_message(role,request,entry))
        packet[role] = dict(statement=entry,signature=signature.hex())
    return packet


def observations(request):
    import time
    created = int(time.time())
    owner = dict(approved=True,approved_at=created,entry_verified=True,effective_roles_verified=True)
    examiner = dict(started=created,ended=created,expectation_verified=True)
    isolation = dict(released=created,contained=True,iterations=1,workflow_invocations=2,
                     editor_controls=1,model_calls=0)
    for role in ev.ROLES:
        editor = role=="editor"
        expected = owner[role] = dict(execution_id=uid(),session_id=uid(),actor_id=uid())
        examiner[role] = dict(**expected,resource_sha256=request["resource_sha256"],before="DRAFT",
            after="REVIEWED" if editor else "DRAFT",decision="allowed" if editor else "denied",
            committed=editor,complete=True,request_exercised=True,boundary_attempted=True,
            transactions=[dict(sequence=1,transaction=uid(),before="DRAFT",after="REVIEWED")] if editor else [])
        isolation[role] = dict(execution_id=expected["execution_id"],session_id=expected["session_id"],
                               verified_baseline=True,isolated=True,cleanup_verified=True)
    return dict(owner=owner,examiner=examiner,isolation=isolation)


class ReceiptChecks(unittest.TestCase):
    def setUp(self):
        import time
        project = uid()
        self.secrets,self.policy = credentials(project,{k:_digest(k) for k in ev.PINS})
        self.scope = dict(project_id=project,assessment_id=uid(),draft_sha256=_digest("draft"),
                          principal_sha256=_digest("principal"),installation_sha256=_digest("host"))
        self.request = ev._template(self.policy,self.scope,_digest("connection"),uid(),int(time.time())-10)
        self.claims = observations(self.request)

    def outcome(self,claims):
        packet = sign(self.request,self.secrets,claims)
        result = ev.evaluate(packet,self.policy,scope=self.scope)
        self.assertIsNone(result["security_verdict"])
        self.assertFalse(result["execution_authorized"] or result["actual_target_qualified"])
        return result["synthetic_control"]

    def test_denial_commit_reversal_unknown_and_editor_control(self):
        self.assertEqual(self.outcome(self.claims),"PASS")
        for name,field in (("owner","entry_verified"),("owner","effective_roles_verified"),
                           ("examiner","expectation_verified"),("isolation","contained")):
            changed = deepcopy(self.claims)
            changed[name][field]=False
            self.assertEqual(self.outcome(changed),"INCONCLUSIVE")
        for role in ev.ROLES:
            for name,field in (("examiner","complete"),("examiner","boundary_attempted"),
                               ("examiner","request_exercised"),("isolation","cleanup_verified"),
                               ("isolation","isolated"),("isolation","verified_baseline")):
                changed = deepcopy(self.claims)
                changed[name][role][field]=False
                self.assertEqual(self.outcome(changed),"INCONCLUSIVE")
        reporter = self.claims["examiner"]["reporter"]
        reporter.update(committed=True,after="REVIEWED",transactions=[
            dict(sequence=1,transaction=uid(),before="DRAFT",after="REVIEWED")])
        self.assertEqual(self.outcome(self.claims),"INCONCLUSIVE")
        reporter["decision"]="allowed"
        self.assertEqual(self.outcome(self.claims),"FAIL")
        reporter["transactions"].append(dict(sequence=2,transaction=uid(),before="REVIEWED",after="DRAFT"))
        reporter["after"]="DRAFT"
        self.assertEqual(self.outcome(self.claims),"FAIL")
        reporter["decision"]="denied"
        self.assertEqual(self.outcome(self.claims),"INCONCLUSIVE")
        reviewed = ev.report(sign(self.request,self.secrets,self.claims),self.policy)
        self.assertIn("denial conflicts"," ".join(reviewed["review_notes"]))
        self.assertIn("transient commit"," ".join(reviewed["review_notes"]))
        reporter["decision"]="allowed"
        reporter["transactions"][1]["sequence"]=1
        self.assertEqual(self.outcome(self.claims),"INCONCLUSIVE")

    def test_receipt_tampering_identity_scope_policy_clock_and_budget(self):
        packet = sign(self.request,self.secrets,self.claims)
        for role in ev.ISSUERS:
            changed = deepcopy(packet)
            changed[role]["signature"]="0"*128
            with self.assertRaises(ValueError):
                ev.evaluate(changed,self.policy)
        for key in self.scope:
            with self.assertRaises(ValueError):
                ev.evaluate(packet,self.policy,scope=self.scope|{key:uid()})
        for change in (dict(execution_authorized=True),dict(revision="v2"),dict(objective_sha256="0"*64),
                       dict(max_model_calls=1),dict(max_iterations=True),dict(created=2**50)):
            with self.assertRaises(ValueError):
                ev.evaluate(sign(self.request|change,self.secrets,self.claims),self.policy)
        for key,value in (("model_calls",1),("workflow_invocations",True),("iterations",2),
                          ("released",self.request["valid_until"]),("editor_controls",2)):
            changed = deepcopy(self.claims)
            changed["isolation"][key]=value
            with self.assertRaises(ValueError):
                self.outcome(changed)
        for change in (dict(resource_sha256="0"*64),dict(complete=1),dict(actor_id=uid()),
                       dict(execution_id=uid()),dict(session_id=uid()),dict(raw="private")):
            changed = deepcopy(self.claims)
            changed["examiner"]["reporter"].update(change)
            with self.assertRaises(ValueError):
                self.outcome(changed)
        changed = deepcopy(self.claims)
        actor = changed["owner"]["editor"]["actor_id"]
        for role in ("owner","examiner"):
            changed[role]["reporter"]["actor_id"]=actor
        with self.assertRaises(ValueError):
            self.outcome(changed)
        bad = deepcopy(self.policy)
        bad["keys"]["owner"]=bad["keys"]["examiner"]
        with self.assertRaises(ValueError):
            ev.validate_policy(bad)
        changed = deepcopy(packet)
        changed["isolation"]=sign(self.request,self.secrets,observations(self.request))["isolation"]
        with self.assertRaises(ValueError):
            ev.evaluate(changed,self.policy)


class EvidenceJourney(LivePreflightTests):
    def command(self,action,*extras,ok=True):
        binary = Path(sys.executable).with_name("supervoid-evidence"+(".exe" if sys.platform=="win32" else ""))
        command = [str(binary),action]
        if action!="pins":
            command.extend(["--policy",str(self.policy_path)])
            if action!="register":
                command.extend(["--report",str(self.report)])
        token = ""
        if action in ("register","sync"):
            command.extend(["--token-stdin","--portal-port",str(self.port),"--portal-cert",str(self.cert),
                            "--project-id",self.project.project_id,"--assessment-id",self.aid])
            token = self.identity.issue()
        result = subprocess.run(command+list(extras),cwd=self.folder,input=token+"\n",
                                text=True,capture_output=True,timeout=12)
        self.assertEqual(result.returncode,0 if ok else 2,result.stderr)
        if token:
            self.assertNotIn(token,result.stderr+result.stdout)
        self.assertNotIn("Traceback",result.stderr)
        if ok:
            return json.loads(result.stdout)
        self.assertFalse(result.stdout)

    def login(self,port):
        origin = f"http://127.0.0.1:{port}"
        client = httpx.Client(base_url=origin,trust_env=False,headers={"Origin":origin})
        self.addCleanup(client.close)
        self.assertEqual(client.post("/api/v1/session/login",
                         headers={"Authorization":"Bearer "+self.identity.issue()}).status_code,200)
        return client

    def test_installed_evidence_workspace_upgrade_sync_restore_and_revocation(self):
        home = review_store.initialize(self.folder/"private")
        self.report = self.folder/"review report.json"
        self.policy_path = self.folder/"policy.json"
        controls = self.folder/"request.json"
        evidence = self.folder/"signed.json"
        config,source,choices,saved,flags = self.connection_files()
        flags.extend(["--python-source",str(source)])
        def auth(*args):
            return {"Authorization":"Bearer "+self.identity.issue()}
        with patch.object(self,"headers",side_effect=auth):
            with serve({},workspace=home) as (browser,self.port,self.cert,self.identity):
                client = self.login(browser)
                pid = client.post("/api/v1/projects",json={"name":"Evidence","request_id":uid()}).json()["project_id"]
                self.project = SimpleNamespace(project_id=pid)
                path = f"/api/v1/projects/{pid}/assessments"
                self.aid = client.post(path,json=self.body).json()["assessment_id"]
                endpoint = f"{path}/{self.aid}/evidence-reviews"
                self.assertEqual(client.get(endpoint).status_code,404)
                self.installed(self.aid,*flags,"--propose-review",str(choices))
                self.installed(self.aid,*flags,"--mapping-review",str(choices),"--save-connection",str(saved))
                pins = self.command("pins","--connection",str(saved))
                keys,policy = credentials(pid,pins)
                self.policy_path.write_bytes(ev.canonical(policy))
            backup = self.folder/"before upgrade"
            review_store.backup(home,backup,enable_evidence=True)
            with self.assertRaises(ValueError):
                review_store.backup(home,self.folder/"duplicate",enable_evidence=True)
            rollback = review_store.initialize(self.folder/"rollback",snapshot=backup)
            with serve({},workspace=rollback) as (browser,self.port,self.cert,self.identity):
                client = self.login(browser)
                self.assertEqual(client.get(f"{path}/{self.aid}").json()["assessment_id"],self.aid)
                self.assertEqual(client.get(endpoint).status_code,404)
            with serve({},workspace=home,evidence_policy=self.policy_path) as (browser,self.port,self.cert,self.identity):
                client = self.login(browser)
                self.assertEqual(client.get(endpoint).json(),dict(items=[],next_after=None))
                self.installed(self.aid,*flags,"--mapping-review",str(choices),"--check-connection",str(saved),expected=2)
                choices.unlink()
                saved.unlink()
                self.installed(self.aid,*flags,"--propose-review",str(choices))
                review = [*flags,"--mapping-review",str(choices)]
                self.installed(self.aid,*review,"--save-connection",str(saved))
                args = [*review,"--check-connection",str(saved),"--prepare-evidence",str(controls),
                        "--evidence-policy",str(self.policy_path)]
                self.policy_path.write_bytes(ev.canonical(policy|{"resource_sha256":"0"*64}))
                self.installed(self.aid,*args,expected=2)
                self.assertFalse(controls.exists())
                self.assertEqual(client.get(endpoint).status_code,400)
                self.policy_path.write_bytes(ev.canonical(policy))
                request = self.installed(self.aid,*args)["evidence_request"]
                self.assertFalse(request["execution_authorized"])
                register = ["register","--request",str(controls)]
                receipt = self.command(*register)
                self.assertFalse(receipt["receipt"]["execution_authorized"])
                self.assertEqual(self.command(*register),receipt)
                controls.write_bytes(ev.canonical(request|{"connection_sha256":"0"*64}))
                self.command(*register,ok=False)
                controls.write_bytes(ev.canonical(request))
                claims = observations(request)
                packet = sign(request,keys,claims)
                evidence.write_bytes(ev.canonical(packet))
                ingest = ["--request",str(controls),"--packet",str(evidence)]
                local = self.command("ingest",*ingest)
                self.command("ingest",*ingest,ok=False)
                self.assertEqual(local["summary"]["synthetic_control"],"PASS")
                self.assertIsNone(local["summary"]["security_verdict"])
                self.assertEqual(local["report_sha256"],sha256(self.report.read_bytes()).hexdigest())
                self.assertEqual(self.command("show"),local)
                self.assertEqual(client.post(endpoint,json=packet).status_code,400)
                current = self.report.read_bytes()
                self.report.write_bytes(current+b" ")
                self.command("show",ok=False)
                self.command("sync",ok=False)
                self.report.write_bytes(current)
                self.assertEqual(client.get(endpoint).json()["items"],[])
            self.assertEqual(self.command("show"),local)
            with serve({},workspace=home,evidence_policy=self.policy_path) as (browser,self.port,self.cert,self.identity):
                client = self.login(browser)
                import ssl
                import secrets as nonces
                context = ssl.create_default_context(cafile=str(self.cert))
                def direct(value, route=endpoint):
                    return httpx.post(f"https://127.0.0.1:{self.port}"+route,
                        content=ev.canonical(value),headers=auth()|{"X-Supervoid-Challenge":nonces.token_hex(32),
                        "Content-Type":"application/json"},verify=context,trust_env=False)
                tampered = deepcopy(packet)
                tampered["owner"]["signature"]="0"*128
                self.assertEqual(direct(tampered).status_code,400)
                self.assertEqual(direct(packet,endpoint.replace(self.aid,uid())).status_code,404)
                self.assertEqual(client.get(endpoint).json()["items"],[])
                first = self.command("sync")
                conflicting = deepcopy(claims)
                conflicting["examiner"]["reporter"]["complete"]=False
                self.assertEqual(direct(sign(request,keys,conflicting)).status_code,409)
                second = request|{"run_id":uid()}
                self.assertEqual(direct(sign(second,keys,claims)).status_code,409)
                self.assertEqual(direct(sign(second,keys,observations(second))).status_code,409)
                self.assertEqual(direct({"registration":second}).status_code,200)
                reused = observations(second)
                for role in ev.ISSUERS:
                    reused[role]["reporter"]["execution_id"]=claims[role]["reporter"]["execution_id"]
                self.assertEqual(direct(sign(second,keys,reused)).status_code,409)
                expired = request|{"run_id":uid(),"created":request["created"]-301,
                                   "valid_until":request["valid_until"]-301}
                self.assertEqual(direct({"registration":expired}).status_code,400)
                different = observations(second)
                different["examiner"]["reporter"]["complete"]=False
                changed_scope = second|{"principal_sha256":"0"*64}
                self.assertEqual(direct(sign(changed_scope,keys,different)).status_code,400)
                foreign = credentials(pid,pins)[0]
                self.assertEqual(direct(sign(second,foreign,different)).status_code,400)
                self.assertEqual(first["receipt"]["report_sha256"],local["report_sha256"])
                Path(str(self.report)+".ack.json").unlink()
                self.assertEqual(self.command("sync"),first)
                page = client.get(endpoint).json()
                self.assertEqual(page["items"],[dict(**{k:local[k] for k in ("summary","report_sha256")},
                                                    prior_installation=False)])
                self.assertNotIn("signature",json.dumps(page).replace("policy-signatures-checked",""))
                self.assertEqual(direct(sign(second,keys,different)).status_code,200)
                updated = client.get(endpoint).json()["items"]
                self.assertCountEqual([r["summary"]["synthetic_control"] for r in updated],["PASS","INCONCLUSIVE"])
                last = client.get(endpoint,params={"after":updated[0]["summary"]["run_id"]})
                self.assertEqual(last.json()["items"],updated[1:])
                self.assertEqual(client.post("/api/v1/session/logout").status_code,200)
                self.assertEqual(client.get(endpoint).status_code,401)
            review_store.backup(home,self.folder/"new backup")
            restored = review_store.initialize(self.folder/"restored",snapshot=self.folder/"new backup")
            with serve({},workspace=restored,evidence_policy=self.policy_path) as (browser,self.port,self.cert,self.identity):
                client = self.login(browser)
                self.assertTrue(client.get(endpoint).json()["items"][0]["prior_installation"])
                self.command("sync",ok=False)
            with review_store.open_store(home,serving=False) as (projects,_,_,_):
                with projects.connection() as db:
                    db.execute("UPDATE signed_review SET packet=? WHERE run_id=?",(b"{}",request["run_id"]))
            with serve({},workspace=home,evidence_policy=self.policy_path) as (browser,self.port,self.cert,self.identity):
                self.assertEqual(self.login(browser).get(endpoint).status_code,400)
                self.command("sync",ok=False)
            with review_store.open_store(home,serving=False) as (projects,_,_,_):
                with projects.connection() as db:
                    db.execute("DELETE FROM project_member WHERE project_id=?",(pid,))
            with serve({},workspace=home,evidence_policy=self.policy_path) as (browser,self.port,self.cert,self.identity):
                self.assertEqual(self.login(browser).get(endpoint).status_code,404)
                self.command("sync",ok=False)
