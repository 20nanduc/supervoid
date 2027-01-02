"""Exercise an installed candidate with synthetic data, ephemeral keys and loopback.

Run via the candidate interpreter with -I -B. Node is a maintainer test driver
for the actual TypeScript command generator and history decoder. The installed
CLI processes have no Node, checkout, development environment or global PATH.
"""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import queue
import re
import shlex
import subprocess
import sys
import tempfile
import threading
import uuid


ROOT = Path(__file__).resolve().parents[1]
CLI = Path(sys.executable).with_name("supervoid.exe" if os.name=="nt" else "supervoid")


def private_env(folder):
    env = {k:v for k,v in os.environ.items() if k.upper() in
           ("SYSTEMROOT","WINDIR","COMSPEC","PATHEXT","TEMP","TMP","TMPDIR","LANG","LC_ALL")}
    env.update(PATH=str(CLI.parent),HOME=str(folder),USERPROFILE=str(folder))
    return env


@contextmanager
def launcher(folder, action, *extras, controls=None):
    # Preserve the interactive-only launcher. Do not log the private transcript.
    import httpx
    import pty
    import termios
    master, terminal = pty.openpty()
    attrs = termios.tcgetattr(terminal)
    attrs[3] &= ~termios.ECHO
    termios.tcsetattr(terminal,termios.TCSANOW,attrs)
    try:
        child = subprocess.Popen([CLI,"workspace",action,folder,*extras],cwd=folder.parent,
            env=private_env(folder.parent),stdin=terminal,stdout=terminal,stderr=subprocess.DEVNULL)
    except BaseException:
        os.close(master)
        raise
    finally:
        os.close(terminal)
    lines = queue.Queue()
    def pipe():
        try:
            with os.fdopen(os.dup(master),encoding="utf-8") as stream:
                for line in stream:
                    lines.put(line)
        except OSError:
            pass  # Linux closes the slave side at launcher exit.
        finally:
            lines.put("")
    reader = threading.Thread(target=pipe,daemon=True)
    reader.start()
    def receive(pattern):
        match = re.search(pattern,lines.get(timeout=25))
        if not match:
            raise AssertionError("Unexpected or missing launcher prompt")
        return match.groups()
    try:
        receive("Private synthetic workspace")
        os.write(master,b"login\n")
        origin, = receive(r"Browser (http://127\.0\.0\.1:[0-9]+)/")
        port, certificate = receive(r'CLI --portal-port ([0-9]+) --portal-cert "([^"]+)"')
        receive("1. Enter open")
        receive("2. Sign in locally")
        receive("3. Keep this window open")
        receive("Keep tokens private")
        token, = receive(r"([a-zA-Z0-9_-]+\.[a-zA-Z0-9_-]+\.[a-zA-Z0-9_-]+)\s*$")
        with httpx.Client(base_url=origin,headers={"Origin":origin},trust_env=False) as client:
            home = client.get("/")
            assert home.status_code==200 and 'data-supervoid-cli="workspace-v1"' in home.text
            for url in re.findall(r'(?:src|href)="(/assets/[^"]+)"',home.text):
                assert client.get(url).status_code==200
            assert client.get("/api/v1/projects").status_code==401
            assert client.post("/api/v1/session/login",headers={"Authorization":"Bearer "+token}).status_code==200
            if controls is not None:
                def provision(location,pin,expected):
                    os.write(master,("policy\n"+str(location)+"\n"+pin+"\n").encode())
                    receive(re.escape(expected))
                controls["provision"] = provision
            yield client,port,certificate,token
            assert client.post("/api/v1/session/logout").status_code==200
            assert client.get("/api/v1/projects").status_code==401
        os.write(master,b"stop\n")
        assert child.wait(timeout=20)==0
        assert not Path(certificate).exists()
    finally:
        if child.poll() is None:
            child.kill()
            child.wait(timeout=10)
        reader.join(5)
        os.close(master)


def guided_terminal(folder, draft, card, port, cert, token):
    """Run the exact copy action in a private PTY. Never log the transcript."""
    import pty
    import select
    import time
    js = """import {guidedReviewCommand} from './supervoid-frontend/src/supervoid/portal-client.ts'
import {readFileSync} from 'node:fs'
const [draft,card]=JSON.parse(readFileSync(0,'utf8'))
console.log(guidedReviewCommand(draft.project_id,draft,card,'native',false))"""
    command=shlex.split(subprocess.check_output(["node","--input-type=module","-e",js],
                        cwd=ROOT,input=json.dumps([draft,card]),text=True))
    assert command[0]=="supervoid" and "--guided" in command and "--share-compatibility" not in command
    cmd=[CLI,*command[1:]]
    refused=subprocess.run([*cmd,"--token-stdin"],cwd=folder,env=private_env(folder),
                           capture_output=True,input=b"",timeout=30)
    assert refused.returncode==2 and b"private terminal" in refused.stderr
    master,slave=pty.openpty()
    try:
        child=subprocess.Popen(cmd,cwd=folder,env=private_env(folder),stdin=slave,stdout=slave,
                               stderr=slave,start_new_session=True)
    finally:
        os.close(slave)
    transcript=bytearray()
    def read_until(marker):
        deadline=time.monotonic()+25
        while marker not in transcript:
            wait=deadline-time.monotonic()
            if wait<=0 or not select.select([master],[],[],wait)[0]:
                raise AssertionError("Missing guided prompt or result")
            block=os.read(master,4096)
            assert block
            transcript.extend(block)
    try:
        for marker,answer in [(b"CLI port (",port),(b"Public certificate path:",cert),
                              (b"Stable application ID:","example"),(b"Application release or version:","1.00"),
                              (b"Main Python file [workflow.py]:",""),(b"Additional Python file,",""),
                              (b"Non-secret configuration file [settings.json]:",""),
                              (b"Short-lived portal token:",token)]:
            read_until(marker)
            os.write(master,(answer+"\n").encode())
        read_until(b"machine-readable result.")
        assert child.wait(timeout=20)==0 and token.encode() not in transcript
        assert all(part in transcript for part in (draft["assessment_id"].encode(),b"Next step",
            b"Proposed operations (unverified)",b"review-change",b"No application execution"))
        assert not (folder/"connection.json").exists() and not (folder/"registration.json").exists()
    finally:
        os.close(master)
        if child.poll() is None:
            child.kill()
            child.wait(timeout=10)
    print("Installed private guided terminal, exact portal command and no implicit approval passed.")



def setup_only(tmp, *, policy_check=False, report_check=False, profile_check=False):
    """Exercise onboarding, optionally through registration and cancellation. No execution."""
    portal = tmp/"empty application workspace"
    inputs = tmp/"review inputs"
    inputs.mkdir()
    (inputs/"settings.json").write_text("{}")
    # Syntax only. Importing even the top level would fail this check.
    (inputs/"workflow.py").write_text(
        "raise AssertionError\n"
        "def invoke(prompt: str): ...\n"
        "def setReviewStatus(): ...\n"
        "def read_review_status(): ...\n"
        "def getReviewAudit(): ...\n")
    controls = {}
    with launcher(portal,"init","--application-records",controls=controls) as (client,port,cert,token):
        def project():
            response = client.post("/api/v1/projects",json=dict(name="New workspace",request_id=str(uuid.uuid4())))
            assert response.status_code in (200,201)
            return response.json()["project_id"]
        pid,other = project(),project()
        assert pid!=other
        path = f"/api/v1/projects/{pid}/assessments"
        objective = client.get(path+"/setup").json()["objective"]
        assert (objective["objective_id"],objective["revision"])==("AE-OBJ-001","v1")
        body = dict(name="First review",request_id=str(uuid.uuid4()),objective_id="AE-OBJ-001",
                    objective_revision="v1")
        draft = client.post(path,json=body).json()
        assert client.post(path,json=body).json()==draft
        assert draft["execution_authorized"] is False and draft["project_id"]==pid
        exact = path+"/"+draft["assessment_id"]
        assert client.get(exact.replace(pid,other)).status_code==404
        assert client.get(exact).json()==draft
        command = [CLI,"assessment","application","review","--project-id",pid,"--assessment-id",
                   draft["assessment_id"],"--application-id","example","--release","1.00","--adapter-id",
                   "native","--review-resource","document","--portal-port",port,"--portal-cert",cert,
                   "--token-stdin"]
        def review(*args):
            result = subprocess.run([*command,*args],cwd=inputs,env=private_env(tmp),input=(token+"\n").encode(),
                                    capture_output=True,timeout=30)
            assert result.returncode==0 and token.encode() not in result.stdout+result.stderr
            payload = json.loads(result.stdout)
            from supervoid.review_terminal import render_review
            view = render_review(payload)
            assert token not in view and "Next step" in view and "no execution permission" in view
            if payload["state"]=="plan":
                assert payload["plan_sha256"] in view and "Review steps" in view
            if payload["state"]=="local-report":
                assert payload["report_sha256"] in view and "Saved locally" in view
            assert payload["execution_authorized"] is False and payload["security_verdict"] is None
            return payload
        if policy_check or report_check:
            # Ephemeral development keys for disposable records.
            import time
            from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
            private = {k:Ed25519PrivateKey.generate() for k in ("owner","examiner","isolation")}
            keys = {k:v.public_key().public_bytes_raw().hex() for k,v in private.items()}
            now = int(time.time())
        if profile_check:
            from supervoid.application_profile import DOMAIN, canonical
            doc = dict(schema_version=1,application_id="example",release="1.00",adapter_id="native",
                framework_version="1.0",entry=dict(kind="callable",symbol="invoke"),
                state=dict(kind="disposable-sqlite",resource_ref="document",store_sha256="8"*64),
                observation_level="grey-box",credential_refs=[],model=None,recorded_at=now-60,valid_until=now+3600,
                providers=dict(identity="directory",examiner="audit",controller="isolation"))
            (inputs/"profile.json").write_bytes(canonical(doc))
            environment = inputs/"versions.json"
            environment.write_bytes(b'{"python":"3.12"}')
            command.extend(["--profile","profile.json","--environment-record","versions.json",
                            "--owner-key",keys["owner"]])
            unsigned = review()["proposal"]
            assert unsigned["gaps"]==["missing-expectation"] and not unsigned["executable"]
            body = dict(request=unsigned["expectation_request"],absent=[])
            signed = private["owner"].sign(canonical(dict(domain=DOMAIN,statement=body)))
            (inputs/"rule.json").write_bytes(canonical(dict(statement=body,signature=signed.hex())))
            command.extend(["--expectation","rule.json"])
        # CLI compatibility is scoped, opt-in and advisory, never a permission.
        status_path = exact+"/compatibility"
        if not policy_check and not report_check:
            guided_terminal(inputs,draft,objective,port,cert,token)
        assert client.get(status_path).json()["summary"] is None
        assert client.get(status_path.replace(pid,other)).status_code==403
        assert client.post(status_path,json={}).status_code==403
        proposal = review("--share-compatibility")
        summary = client.get(status_path).json()["summary"]
        assert summary["snapshot"]==proposal["proposal"]["proposal_sha256"]
        assert summary["execution_authorized"] is False and summary["security_verdict"] is None
        assert summary["pattern"]=="candidate" and summary["applicability"]=="undetermined"
        assert "setReviewStatus" not in json.dumps(summary)
        assert client.get(exact).json()==draft
        assert proposal["state"]=="mapping" and not proposal["proposal"]["gaps"]
        assert proposal["proposal"]["capabilities_verified"] is False
        requirements = review("--accept-proposal",proposal["proposal"]["proposal_sha256"])
        assert requirements["state"]=="mapping-reviewed"
        assert requirements["requirements"]["assessment_id"]==draft["assessment_id"]
        assert requirements["next_action"]=="obtain-independent-policy"
        assert not (inputs/"application-plan.json").exists() and not (inputs/"registration.json").exists()
        from hashlib import sha256
        exported = inputs/"requirements.json"
        assert json.loads(exported.read_bytes())==requirements["requirements"]
        assert sha256(exported.read_bytes()).hexdigest()==requirements["requirements_sha256"]
        if policy_check or report_check:
            if profile_check:
                assert proposal["proposal"]["expectation_signature_checked"]
                original = environment.read_bytes()
                environment.write_bytes(original+b" ")
                changed = subprocess.run(command,cwd=inputs,env=private_env(tmp),input=(token+"\n").encode(),
                                         capture_output=True,timeout=30)
                assert changed.returncode==2 and token.encode() not in changed.stdout+changed.stderr
                assert not json.loads(changed.stderr)["execution_authorized"]
                assert not (inputs/"application-plan.json").exists()
                environment.write_bytes(original)
            settings = tmp/"public issuers.json"
            issuers = dict(keys=keys,not_before=now-60,expires=now+3600)
            if profile_check:
                message = tmp/"inventory-message.json"
                checked = subprocess.run([CLI,"assessment","application","inventory","--out",message],
                    cwd=tmp,env=private_env(tmp),capture_output=True,timeout=30,check=True)
                catalog = json.loads(checked.stdout)
                assert not catalog["execution_authorized"] and catalog["inventory"]["cases"]==["AE-CASE-001"]
                assert catalog["inventory_sha256"]==requirements["requirements"]["planning"]["inventory_sha256"]
                assert sha256(canonical(catalog["inventory"])).hexdigest()==catalog["inventory_sha256"]
                authority = Ed25519PrivateKey.generate()
                issuers["authority_key"] = authority.public_key().public_bytes_raw().hex()
                publisher = Ed25519PrivateKey.generate()
                issuers["publisher"] = dict(key=publisher.public_key().public_bytes_raw().hex(),
                    signature=publisher.sign(message.read_bytes()).hex())
            settings.write_text(json.dumps(issuers))
            policy = inputs/"application-policy.json"
            before = (inputs/"connection.json").read_bytes()
            prepared = subprocess.run([CLI,"assessment","application","prepare-policy",
                "--requirements",exported,"--expected-requirements",requirements["requirements_sha256"],
                "--issuer-settings",settings,"--out",policy],cwd=tmp,env=private_env(tmp),
                capture_output=True,timeout=30,check=True)
            digest = json.loads(prepared.stdout)["policy_sha256"]
            assert sha256(policy.read_bytes()).hexdigest()==digest
            controls["provision"](policy,"0"*64,"Policy refused.")
            controls["provision"](policy,digest,f"Review policy loaded for project {pid}, assessment "+draft["assessment_id"])
            plan = review("--policy-sha256",digest)
            assert plan["state"]=="plan" and not (inputs/"registration.json").exists()
            details = plan["details"]
            assert details["inventory_signature_checked"]==profile_check
            assert details["runtime_applicability"]=="undetermined" and not details["execution_authorized"]
            assert details["sequence"]["cases"]==["AE-CASE-001"] and details["sequence"]["replans"]==0
            assert details["decision"]["record_review_cases"]==["AE-CASE-001"]
            assert review("--policy-sha256",digest)==plan
            if profile_check:
                assert details["signed_application_rule"] and not (inputs/"registration.json").exists()
                bad = subprocess.run([*command,"--policy-sha256",digest,"--expected-plan","a"*64,
                    "--confirm-review-only"],cwd=inputs,env=private_env(tmp),input=(token+"\n").encode(),
                    capture_output=True,timeout=30)
                assert bad.returncode==2 and not (inputs/"registration.json").exists()
                assert token.encode() not in bad.stdout+bad.stderr
            confirm = ["--policy-sha256",digest,"--expected-plan",plan["plan_sha256"],"--confirm-review-only"]
            registered = review(*confirm)
            assert registered["state"]=="registered" and registered["missing"]==["owner.json","lease.json"]
            assert review(*confirm)==registered
            assert (inputs/"connection.json").read_bytes()==before
            if report_check:
                def reserve():
                    base = [*confirm[:-1],"--project-id",pid,"--assessment-id",draft["assessment_id"],
                        "--portal-port",port,"--portal-cert",cert,"--token-stdin","--policy",policy,
                        "--plan","application-plan.json","--registration","registration.json"]
                    flags = [*base,"--application-id","example","--configuration-file","settings.json",
                        "--environment","isolated","--python-source","workflow.py","--manifest","application.json",
                        "--mapping-review","choices.json","--connection","connection.json","--owner","owner.json",
                        "--lease","lease.json","--binding","binding.json","--role","reporter","--profile","profile.json",
                        "--environment-record","versions.json","--owner-key",keys["owner"],"--expectation","rule.json"]
                    def invoke(action,*args,refuse=False):
                        call = subprocess.run([CLI,"assessment","application",action,*args],
                            cwd=inputs,env=private_env(tmp),input=(token+"\n").encode(),capture_output=True,timeout=30)
                        assert token.encode() not in call.stderr+call.stdout
                        assert call.returncode==(2 if refuse else 0),action
                        if not refuse:
                            doc = json.loads(call.stdout)
                            assert doc["execution_authorized"] is False
                            return doc
                    output = inputs/"message.json"
                    unsigned = invoke("control-message",*flags,"--out",output)
                    raw = output.read_bytes()
                    assert unsigned["message_sha256"]==sha256(raw).hexdigest()
                    envelope = canonical(dict(statement=json.loads(raw),signature=authority.sign(raw).hex()))
                    granted = inputs/"public-grant.json"
                    granted.write_bytes(envelope)
                    invoke("reserve-control",*flags,"--grant",granted,refuse=True)
                    active = Path(str(policy)+".reporter.grant.json")
                    active.write_bytes(envelope)
                    grant = invoke("reserve-control",*flags,"--grant",granted)
                    assert grant["state"]=="consumed" and grant["security_verdict"] is None
                    invoke("reserve-control",*flags,"--grant",granted,refuse=True)
                    active.unlink()
                    status = invoke("status",*base)
                    assert status["claims"]=={"reporter":grant} and not status["reservation"]["captures"]
                    print("Installed independent reservation, absent approval, replay and recovery passed.")
                original = synchronized_fixture(inputs,private,review,confirm,reserve if profile_check else None)
            else:
                canceled = subprocess.run([CLI,"assessment","application","cancel","--project-id",pid,
                    "--assessment-id",draft["assessment_id"],"--portal-port",port,"--portal-cert",cert,
                    "--token-stdin","--policy",policy,"--policy-sha256",digest,"--expected-plan",plan["plan_sha256"],
                    "--plan","application-plan.json","--registration","registration.json","--confirm-cancel"],
                    cwd=inputs,env=private_env(tmp),input=(token+"\n").encode(),capture_output=True,timeout=30,check=True)
                assert json.loads(canceled.stdout)["state"]=="cancelled"
                assert review(*confirm)["state"]=="cancelled"
                assert not (inputs/"binding.json").exists() and not (inputs/"application-report.json").exists()
                print("In-session policy, plan, registration, retry and cancellation passed.")
        assert all(token.encode() not in f.read_bytes() for f in inputs.iterdir())
    if report_check:
        return verify_recovery(tmp,portal,draft,exact,policy,digest,original)
    with launcher(portal,"resume") as (client,port,cert,new):
        assert token!=new
        assert client.get(exact).json()==draft
        assert client.get(exact.replace(pid,other)).status_code==404
    print("Installed setup, scoped draft, static mapping and restart passed. No assessment started.")


def synchronized_fixture(inputs,keys,review,confirm,reserve=None):
    # Generate only disposable records. The installed processes see no test helpers.
    sys.path.insert(0,str(ROOT/"tools"))
    from test_passive_lifecycle import BoundReview, canonical
    def read(name):
        return json.loads((inputs/(name+".json")).read_bytes())
    def write(name,data):
        (inputs/(name+".json")).write_bytes(canonical(data))
    class Records(BoundReview):
        def get_binding(self):
            return read("binding")
    fixture = Records()
    fixture.keys,fixture.policy = keys,read("application-policy")
    fixture.plan,fixture.receipt = read("application-plan"),read("registration")
    fixture.connection,fixture.query = read("connection"),{}
    fixture.prepare()
    write("owner",fixture.owner)
    write("lease",fixture.lease)
    assert review(*confirm)["state"]=="observation-bound"
    if reserve:
        reserve()
    packet = fixture.complete()
    write("audit",fixture.audit)
    for role in ("examiner","isolation"):
        write(role,packet[role])
    local = review(*confirm)
    assert local["state"]=="local-report" and local["summary"]["actual_target_qualified"] is False
    ack = review(*confirm,"--sync-report",local["report_sha256"])
    assert ack["state"]=="synchronized" and ack["receipt"]["report_sha256"]==local["report_sha256"]
    report = inputs/"application-report.json"
    original = report.read_bytes()
    report.unlink()
    return original


def verify_recovery(tmp,portal,draft,exact,policy,digest,original):
    from hashlib import sha256
    fresh = tmp/"recovery"
    fresh.mkdir()
    (fresh/policy.name).write_bytes(policy.read_bytes())
    profile = ["--application-policy",policy,"--policy-sha256",digest]
    decoder = """import {createPortalClient} from './supervoid-frontend/src/supervoid/portal-client.ts'
import {readFileSync} from 'node:fs'
const [draft,page]=JSON.parse(readFileSync(0,'utf8'))
const client=createPortalClient(async()=>Response.json(page),()=>null,true)
const [item]=(await client.evidenceHistory(draft,null,undefined,true)).items
console.log(JSON.stringify([item.recoverCommand,item.showCommand]))"""
    def run(command,*,online=False,refused=False):
        args = shlex.split(command)
        assert args[0]=="supervoid"
        replace = {"PORT":port,"CERT":cert,"POLICY_SHA256":digest}
        options = [replace.get(x,x) for x in args[1:]]
        result = subprocess.run([CLI,*options,*(["--token-stdin"] if online else [])],
            input=(token+"\n").encode() if online else b"",capture_output=True,cwd=fresh,env=private_env(tmp),timeout=30)
        assert token.encode() not in result.stdout+result.stderr
        assert result.returncode==(2 if refused else 0),args[3]
        if not refused:
            data = json.loads(result.stdout)
            assert "packet" not in data and data["summary"]["security_verdict"] is None
            assert data["portal_state_checked"] is online and data["report_sha256"]==sha256(original).hexdigest()
            return data
    with launcher(portal,"resume",*profile) as (client,port,cert,token):
        history = client.get(exact+"/application-reviews").json()
        assert len(history["items"])==1 and "packet" not in history["items"][0]
        recover,show = json.loads(subprocess.check_output(["node","--input-type=module","-e",decoder],cwd=ROOT,
            input=json.dumps([draft,history]),text=True))
        run(recover.replace(sha256(original).hexdigest(),"0"*64),online=True,refused=True)
        assert list(fresh.iterdir())==[fresh/policy.name]
        assert run(recover,online=True)["state"]=="recovered"
        run(recover,online=True)
        assert client.get(exact+"/application-reviews").json()==history
    target, = fresh.glob("recovered-*.json")
    assert target.read_bytes()==original
    run(show)
    run(show.replace(sha256(original).hexdigest(),"f"*64),refused=True)
    print("Installed signed review, sync, restart, exact report recovery and offline verification passed.")


def exercise(tmp):
    sys.path.insert(0,str(ROOT/"tools"))
    import test_application_integration  # load fixtures only in the test driver
    from test_signed_review import credentials, observations, sign
    from supervoid_application.evidence import profile_pins, canonical

    def guided(step,refuse=False):
        args = shlex.split(commands[step])
        fill = {"PORT":port,"CERT":certificate,"APP_ID":"sample",**digests}
        args = [fill.get(arg,arg) for arg in args]
        assert args[:2]==["supervoid","assessment"]
        args[0] = str(CLI)
        online = step not in ("show","ingestEvidence","showEvidence","app-show","app-collect")
        if online:
            args.append("--token-stdin")
        result = subprocess.run(args,cwd=app,env=private_env(tmp),input=token+"\n" if online else "",
                                capture_output=True,text=True,timeout=40)
        assert token not in result.stdout+result.stderr,step
        if refuse:
            assert result.returncode==2 and not result.stdout,step
            return
        assert not result.returncode,step
        return json.loads(result.stdout)

    portal = tmp/"synthetic workspace"
    app = tmp/"local input"
    app.mkdir()
    run = app/"review-01"
    with launcher(portal,"init") as (client,port,certificate,token):
        project={"request_id":str(uuid.uuid4()),"name":"Terminal integration"}
        pid=client.post("/api/v1/projects",json=project).json()["project_id"]
        path=f"/api/v1/projects/{pid}/assessments"
        card=client.get(path+"/setup").json()["objective"]
        body=dict(name="Synthetic review",request_id=str(uuid.uuid4()),objective_id=card["objective_id"],objective_revision=card["revision"])
        draft=client.post(path,json=body).json()
        aid=draft["assessment_id"]
        js="""import {reviewCommands} from './supervoid-frontend/src/supervoid/portal-client.ts'
import {readFileSync} from 'node:fs'
const [draft,card]=JSON.parse(readFileSync(0,'utf8'))
console.log(JSON.stringify(reviewCommands(draft.project_id,draft,card,true)))"""
        commands=json.loads(subprocess.check_output(["node","--input-type=module","-e",js],cwd=ROOT,input=json.dumps([draft,card]),text=True))
        assert not run.exists()
        (app/"workflow.py").write_text("raise RuntimeError('never import')\ndef run(prompt: str): ...\n")
        (app/"settings.json").write_text("{}")
        declarations=[dict(kind=k,capability=c,resource_group="input" if k=="request" else "review",resource_ref=r,source="developer")
                  for k,c,r in (("request","prompt","invoke"),("review-change","setReviewStatus","review"),
                  ("review-readback","read","review"),("boundary-evidence","journal","review"))]
        (app/"application.json").write_text(json.dumps(dict(schema_version=1,declarations=declarations,
            application=dict(application_id="sample",release="1.00",input_schema_id="input",adapter_id="native"))))
        digests={}
        assert guided("preview")["connection"]["gaps"]==[]
        assert guided("propose")["connection"]["mapping_state"]=="proposed"
        assert guided("save")["connection"]["execution_authorized"] is False
        assert guided("check")["connection_check"]=="matches-current-preflight"
        digests["CONNECTION_SHA256"]=guided("connect")["connection_sha256"]
        digests["PLAN_SHA256"]=guided("plan")["plan_sha256"]
        item=guided("run")
        assert item["reported_control"]=="PASS" and item["security_verdict"] is None
        assert not (run/"acknowledged.json").exists()
    with launcher(portal,"resume") as (client,port,certificate,token):
        assert guided("sync")["reference"]==item
        assert guided("sync")["reference"]==item
        history=client.get(path+"/"+aid+"/lab-references").json()
        assert history["items"]==[item] and history["items"][0]["summary"]["evidence_count"]==9
        assert item["summary"]["decision"]=="denied" and not item["summary"]["committed"]
    assert guided("show")["run_id"]==item["run_id"]
    assert len(commands)==14
    proc=subprocess.run([CLI,"workspace","enable-evidence",str(portal),
                         "--destination",str(Path(tmp)/"fallback")],capture_output=True,cwd=app,env=private_env(tmp))
    assert proc.returncode==0
    keys,policy=credentials(pid,profile_pins(json.loads((app/"connection.json").read_bytes())))
    policyfile = app/"policy.json"
    policyfile.write_bytes(canonical(policy))
    (app/"choices.json").rename(app/"previous-choices.json")
    (app/"connection.json").rename(app/"previous-connection.json")
    with launcher(portal,"resume","--evidence-policy",str(policyfile)) as (client,port,certificate,token):
        assert client.get(path+"/"+aid+"/lab-references").json()==history
        guided("propose")
        guided("save")
        request=guided("prepareEvidence")["evidence_request"]
        registered=guided("registerEvidence")
        assert registered["registered"] and not registered["receipt"]["execution_authorized"]
        packet=sign(request,keys,observations(request))
        (app/"signed.json").write_bytes(canonical(packet))
        local=guided("ingestEvidence")
        assert local==guided("showEvidence")
    assert guided("showEvidence")==local
    with launcher(portal,"resume","--evidence-policy",str(policyfile)) as (client,port,certificate,token):
        receipt=guided("syncEvidence")
        assert receipt["acknowledged"] and receipt==guided("syncEvidence")
        page=client.get(path+"/"+aid+"/evidence-reviews").json()
        assert page["items"]==[dict(summary=local["summary"],report_sha256=local["report_sha256"],prior_installation=False)]
        js="""import {createPortalClient} from './supervoid-frontend/src/supervoid/portal-client.ts'
import {readFileSync} from 'node:fs'
const [draft,page]=JSON.parse(readFileSync(0,'utf8'))
const client=createPortalClient(async()=>Response.json(page),()=>null,true)
const result=await client.evidenceHistory(draft)
if(result.items.length!==1||result.items[0].control!=="PASS"||result.items[0].report_sha256!==page.items[0].report_sha256)process.exit(1)"""
        subprocess.run(["node","--input-type=module","-e",js],cwd=ROOT,input=json.dumps([draft,page]),text=True,check=True)
    print("14 installed commands passed against synthetic API history, both reports, upgrade and retry.")

    from test_application_records import policy_for, records
    from supervoid import application_review as api
    def refresh():
        for name in ("choices","connection"):
            (app/(name+".json")).rename(app/(name+"-"+str(uuid.uuid4())+".json"))
        guided("propose")
        guided("save")

    def upgrade(action,source,destination):
        proc = subprocess.run([CLI,"workspace",action,source,"--destination",destination],
                              capture_output=True,cwd=app,env=private_env(tmp),timeout=30)
        assert proc.returncode==0,action

    guide="""import {applicationCommands} from './supervoid-frontend/src/supervoid/portal-client.ts'
import {readFileSync} from 'node:fs'
const [draft,card]=JSON.parse(readFileSync(0,'utf8'))
console.log(JSON.stringify(applicationCommands(draft.project_id,draft,card)))"""
    own = json.loads(subprocess.check_output(["node","--input-type=module","-e",guide],cwd=ROOT,
                     input=json.dumps([draft,card]),text=True))
    assert len(own)==6
    commands.update({"app-"+key:value for key,value in own.items()})
    with launcher(portal,"resume") as (client,port,certificate,token):
        refresh()
        requirements = guided("app-requirements")
    keys,policy = policy_for(requirements)
    policy_path = app/"application-policy.json"
    policy_path.write_bytes(canonical(policy))
    digests["POLICY_SHA256"]=api._digest(policy)
    upgrade("enable-application",portal,tmp/"before application")
    def issuer_cli(*options):
        result = subprocess.run([CLI,"assessment","application",*options],cwd=app,env=private_env(tmp),
                                capture_output=True,text=True,timeout=20)
        assert result.returncode==0,options[0]
        return json.loads(result.stdout)
    assert issuer_cli("policy-digest","--policy",policy_path)["policy_sha256"]==api._digest(policy)
    profile = ["--application-policy",str(policy_path),"--policy-sha256",api._digest(policy)]
    history = path+"/"+aid+"/application-reviews"
    with launcher(portal,"resume",*profile,"--evidence-policy",str(policyfile)) as (client,port,certificate,token):
        assert client.get(path+"/"+aid+"/evidence-reviews").json()==page
        assert client.get(history).json()["items"]==[]
        guided("app-plan",refuse=True)  # stale connection from the previous listener
        refresh()
        pending = guided("app-plan")
        plan = pending["plan"]
        digests["PLAN_SHA256"]="a"*64
        guided("app-start",refuse=True)
        digests["PLAN_SHA256"]=pending["plan_sha256"]
        (app/"settings.json").write_text('{"changed":true}')
        guided("app-start",refuse=True)
        (app/"settings.json").write_text("{}")
        result = guided("app-start")
        assert result==guided("app-start") and result["execution_authorized"] is False
        assert result["state"]=="awaiting-independent-receipts"
        packet,audit = records(keys,plan,result["registration"])
        (app/"audit.json").write_bytes(canonical(audit))
        # Independent signer simulation. The product only prepares signing
        # messages and verifies detached signatures. No key leaves this driver.
        for role in api.ISSUERS:
            claims = dict(packet[role]["statement"])
            options = ["issuer","--issuer",role,"--policy",policy_path,"--policy-sha256",api._digest(policy),
                       "--plan","application-plan.json","--expected-plan",pending["plan_sha256"],
                       "--registration","registration.json","--claims",role+"-claims.json"]
            if role!="owner":
                options.extend(["--owner","owner.json"])
            if role=="examiner":
                for k in ("owner_sha256","source_sha256","reporter","editor"):
                    del claims[k]
                options.extend(["--audit-export","audit.json"])
            if role=="isolation":
                del claims["examiner_sha256"]
                options.extend(["--examiner","examiner.json"])
            (app/(role+"-claims.json")).write_bytes(canonical(claims))
            msg = app/(role+"-message.json")
            assert issuer_cli(*options,"--out",msg)["artifact"]=="signing-message"
            detached = app/(role+".sig")
            detached.write_text(keys[role].sign(msg.read_bytes()).hex())
            artifact = app/(role+".json")
            assert issuer_cli(*options,"--signature",detached,"--out",artifact)["artifact"]=="verified-envelope"
            assert artifact.read_bytes()==canonical(packet[role])
        (app/"audit.json").write_bytes(b"{}")
        guided("app-collect",refuse=True)
        assert not (app/"application-report.json").exists()
        (app/"audit.json").write_bytes(canonical(audit))
        local = guided("app-collect")
        assert local["summary"]["application_control"]=="PASS"
        assert local["summary"]["security_verdict"] is None
        policy_path.write_bytes(canonical(policy|{"expires":policy["expires"]+1}))
        assert client.get(history).status_code!=200
        guided("app-sync",refuse=True)
        policy_path.write_bytes(canonical(policy))
    assert guided("app-show")==local
    with launcher(portal,"resume",*profile) as (client,port,certificate,token):
        # A modified nonce must be rejected even during offline replay.
        report = app/"application-report.json"
        original = report.read_bytes()
        alternate = json.loads(original)
        alternate["packet"]["registration"]["nonce"]="b"*64
        report.write_bytes(canonical(alternate))
        guided("app-show",refuse=True)
        guided("app-sync",refuse=True)
        report.write_bytes(original)
        assert client.get(history).json()["items"]==[]
        receipt = guided("app-sync")
        assert receipt["acknowledged"] and receipt==guided("app-sync")
        saved = client.get(history).json()
        assert saved["items"]==[dict(summary=local["summary"],report_sha256=local["report_sha256"],prior_installation=False)]
        decoder="""import {createPortalClient} from './supervoid-frontend/src/supervoid/portal-client.ts'
import {readFileSync} from 'node:fs'
const [draft,page]=JSON.parse(readFileSync(0,'utf8'))
const client=createPortalClient(async path=>Response.json(page),()=>null,true)
const result=await client.evidenceHistory(draft,null,undefined,true)
if(result.items.length!==1||result.items[0].control!=="PASS")process.exit(1)
let rejected=false
try{await client.evidenceHistory(draft)}catch{rejected=true}
if(!rejected)process.exit(1)"""
        subprocess.run(["node","--input-type=module","-e",decoder],cwd=ROOT,
                       input=json.dumps([draft,saved]),text=True,check=True)
    restored = tmp/"restored"
    upgrade("backup",portal,tmp/"after application")
    upgrade("restore",tmp/"after application",restored)
    with launcher(restored,"resume",*profile) as (client,port,certificate,token):
        copy = client.get(history).json()
        assert copy["items"]==[saved["items"][0]|{"prior_installation":True}]
        guided("app-sync",refuse=True)
    print("Six application commands passed with disposable receipts, refusal, mixed history and restored archive.")


if __name__=="__main__":
    if os.name!="posix":
        raise SystemExit("This test driver requires a POSIX pseudo-terminal.")
    if not (__debug__ and sys.flags.isolated and sys.dont_write_bytecode and sys.prefix!=sys.base_prefix):
        raise SystemExit("Use the fresh candidate environment with -I -B and assertions enabled.")
    if sys.argv[1:] not in ([],["--setup-only"],["--policy-only"],["--report-only"],["--profile-only"]):
        raise SystemExit("Use --setup-only, --policy-only, --report-only or --profile-only for checks without assessment execution.")
    with tempfile.TemporaryDirectory(prefix="supervoid installed ") as folder:
        if sys.argv[1:]:
            setup_only(Path(folder),policy_check=sys.argv[1]=="--policy-only",
                       report_check=sys.argv[1] in ("--report-only","--profile-only"),
                       profile_check=sys.argv[1]=="--profile-only")
        else:
            exercise(Path(folder))
