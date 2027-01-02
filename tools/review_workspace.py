"""Local single-developer portal for synthetic I01 checks only."""
import argparse
from contextlib import contextmanager, ExitStack
from datetime import datetime, timedelta, timezone
from ipaddress import ip_address
from pathlib import Path
import socket
import sys
from tempfile import TemporaryDirectory
from threading import Thread
import time
from uuid import uuid4

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
import jwt
import uvicorn

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/"supervoid-backend/src"),str(ROOT/"supervoid-backend/tests"),
                str(ROOT/"supervoid-platform"),str(ROOT/"tools")]
import review_store
from asset_loader import load_assets
from catalog_manifest import load_runtime_catalog
from container_app import Gate
from fixture_assessments import FixtureAssessments
from fixture_portal import FixturePortal
from fixture_reports import FixtureReports
from fixture_repository import FixtureProjects
from local_auth import ISSUER, AUD, CLIENT, LIFETIME, policy_for
from supervoid_engine_backend.assessments import Assessments
from supervoid_engine_backend.auth import Binding, HumanAccess
from supervoid_engine_backend.portal import Portal
from supervoid_engine_backend.portal_api import build_portal_app
from supervoid_engine_backend.projects import HumanPrincipal, Projects
from supervoid_engine_backend.reports import Reports

def temporary_certificate(folder, key=None):
    if key is None:
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    now = datetime.now(timezone.utc)
    name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "synthetic-loopback")])
    leaf = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now-timedelta(minutes=1))
            .not_valid_after(now+timedelta(hours=8))
            .add_extension(x509.SubjectAlternativeName([x509.IPAddress(ip_address("127.0.0.1"))]), False)
            .sign(key, hashes.SHA256()))
    cert, secret = folder/"portal.pem", folder/"temporary-key.pem"
    cert.write_bytes(leaf.public_bytes(serialization.Encoding.PEM))
    review_store._create(secret,key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                         serialization.NoEncryption()))
    return cert, secret


class SyntheticIdentity:
    """One synthetic principal with a fresh issuer key on every start."""
    def __init__(self, actor=None):
        self.key = rsa.generate_private_key(public_exponent=65537,key_size=2048)
        self.load_policy = None
        self.kid = str(uuid4())
        self.subject = str(uuid4())
        self.actor = Binding(actor or HumanPrincipal(str(uuid4()),str(uuid4())),"developer")
        public = self.key.public_key().public_bytes(serialization.Encoding.PEM,
                                                   serialization.PublicFormat.SubjectPublicKeyInfo)
        self.access = HumanAccess(policy_for({"kid":self.kid,"public_key":public.decode("ascii")}),self)

    def resolve(self,issuer,subject,token_id):
        return self.actor if issuer==ISSUER and subject==self.subject else None

    def issue(self):
        now = int(time.time())
        return jwt.encode(dict(iss=ISSUER,aud=AUD,sub=self.subject,client_id=CLIENT,
            iat=now,nbf=now,exp=now+LIFETIME,jti=str(uuid4()),scope="projects:read projects:write"),
            self.key,algorithm="RS256",headers={"typ":"at+jwt","kid":self.kid})


@contextmanager
def serve(assets, *, workspace=None, evidence_policy=None, application_policy=None, policy_sha256=None):
    with TemporaryDirectory(prefix="supervoid-development-") as tmp, ExitStack() as stack:
        folder = Path(tmp)
        transport = None
        if workspace is None:
            projects = FixtureProjects(folder/"disposable.sqlite",create=True)
            reports = FixtureReports(projects,create=True)
            drafts = FixtureAssessments(projects)
            drafts.install_fixture_schema()
            with projects.connection() as db:
                db.execute("INSERT INTO fixture_objective VALUES ('AE-OBJ-001','v1',1)")
            identity = SyntheticIdentity()
        else:
            projects,organization,user,transport = stack.enter_context(review_store.open_store(workspace))
            reports = FixtureReports(projects)
            drafts = FixtureAssessments(projects)
            identity = SyntheticIdentity(HumanPrincipal(organization,user))
        catalog = load_runtime_catalog(ROOT/"supervoid-platform/objective_catalog.json",ROOT/"release/wheelhouse")
        api = build_portal_app(human=identity.access,projects=Projects(projects),reports=Reports(reports),
            portal=Portal(FixturePortal(projects)),objective_preview=catalog,assessment_service=Assessments(drafts),
            assessment_browser_transport=True,review_drafts=True)
        cert, key = temporary_certificate(folder,transport)
        from review_evidence import attach_compatibility
        attach_compatibility(api,projects,identity.access,catalog,cert.read_bytes())
        if evidence_policy is not None:
            if workspace is None:
                raise ValueError("persistent review storage required")
            from review_evidence import attach_reviews
            attach_reviews(api,projects,identity.access,catalog,cert.read_bytes(),evidence_policy)
        if application_policy is not None:
            if workspace is None or not policy_sha256:
                raise ValueError("application review requires a persistent workspace and independent policy pin")
            from review_evidence import attach_reviews
            attach_reviews(api,projects,identity.access,catalog,cert.read_bytes(),application_policy,
                           application_pin=policy_sha256,registration_key=transport)
        elif workspace is not None:
            with projects.connection() as db:
                version, = db.execute("PRAGMA user_version").fetchone()
            if version>=5:
                from review_evidence import attach_reviews
                identity.load_policy = attach_reviews(api,projects,identity.access,catalog,cert.read_bytes(),None,
                    registration_key=transport,current_owner=identity.actor.principal)
        ports = []
        for tls in (False,True):
            sock = stack.enter_context(socket.socket())
            sock.bind(("127.0.0.1",0))
            port = sock.getsockname()[1]
            ports.append(port)
            gate = Gate({} if tls else assets,lambda:None,api,identity.access,port,
                        objective_preview=True,assessment_preview=True)
            config = uvicorn.Config(gate,lifespan="off",proxy_headers=False,access_log=False,log_level="error",
                ssl_certfile=str(cert) if tls else None,ssl_keyfile=str(key) if tls else None)
            server = uvicorn.Server(config)
            worker = Thread(target=server.run,kwargs={"sockets":[sock]},daemon=True)
            worker.start()
            def stop(instance=server,thread=worker):
                instance.should_exit = True
                thread.join(8)
                if thread.is_alive():
                    raise RuntimeError("server did not stop")
            stack.callback(stop)
            until = time.monotonic()+8
            while worker.is_alive() and not server.started and time.monotonic()<until:
                time.sleep(.01)
            if not server.started:
                raise RuntimeError("listener unavailable")
        yield ports[0],ports[1],cert,identity


def main():
    parser = argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--confirm-disposable",action="store_true")
    mode.add_argument("--init",type=Path,help="Create a new, private synthetic workspace and start")
    mode.add_argument("--resume",type=Path,help="Start an existing synthetic workspace")
    mode.add_argument("--backup",type=Path,help="Snapshot a stopped workspace without its key")
    mode.add_argument("--restore",type=Path,help="Restore a snapshot under a new installation identity")
    mode.add_argument("--enable-evidence",type=Path,help="Back up and upgrade a stopped synthetic workspace")
    parser.add_argument("--evidence-policy",type=Path,help="Enable signed synthetic reviews on a version 2 workspace")
    mode.add_argument("--enable-application",type=Path,help="Back up and enable application review history")
    parser.add_argument("--application-records",action="store_true",
                        help="Create empty application history for a new workspace. No policy or execution.")
    parser.add_argument("--application-policy",type=Path)
    parser.add_argument("--policy-sha256")
    parser.add_argument("--destination",type=Path)
    args = parser.parse_args()
    if not (sys.flags.isolated and sys.dont_write_bytecode):
        sys.exit("Use -I -B with this development command.")
    if bool(args.backup or args.restore or args.enable_evidence or args.enable_application) != bool(args.destination):
        parser.error("backup, restore and evidence upgrade require a new destination")
    if args.application_records and not args.init:
        parser.error("--application-records requires --init and an unused private directory")
    if args.evidence_policy and not args.resume:
        parser.error("an evidence policy requires --resume")
    if ((args.application_policy is None)!=(args.policy_sha256 is None)
            or (args.application_policy and not args.resume)):
        parser.error("application policy and its independent digest require --resume")
    if args.enable_application:
        review_store.backup(args.enable_application,args.destination,enable_application=True)
        print("Application review history enabled. Retain the private pre-upgrade snapshot.")
        return
    if args.enable_evidence:
        review_store.backup(args.enable_evidence,args.destination,enable_evidence=True)
        print("Workspace upgraded. Protect the separate pre-upgrade snapshot.")
        return
    if args.backup:
        review_store.backup(args.backup,args.destination)
        print("Snapshot complete. Keep the private database and its checksum together.")
        return
    if args.restore:
        review_store.initialize(args.destination,snapshot=args.restore)
        print("Restored history with a new identity. Prior plans and outboxes cannot be transferred.")
        return
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        sys.exit("Use a private interactive terminal. Redirection is disabled.")
    assets,_ = load_assets(ROOT/"supervoid-frontend/dist")
    workspace = (review_store.initialize(args.init,application_records=args.application_records)
                 if args.init else args.resume)
    with serve(assets,workspace=workspace,evidence_policy=args.evidence_policy,
               application_policy=args.application_policy,policy_sha256=args.policy_sha256) as (browser,port,cert,identity):
        if workspace is None:
            print("Disposable synthetic portal. Closing this session removes the portal database and certificate.")
        else:
            print("Private synthetic workspace. History persists. Use fresh credentials and the current certificate.")
        print(f"Browser http://127.0.0.1:{browser}/")
        print(f'CLI --portal-port {port} --portal-cert "{cert}"')
        print("1. Enter open to launch the browser, then login for a temporary token.")
        print("2. Sign in locally. Open a project, choose Assessments and save a draft.")
        print("3. Keep this window open. Run the Agent integration command in a second terminal.")
        print("Keep tokens private. Use the CLI port and certificate above for terminal prompts.")
        while True:
            prompt = "Enter open for the browser, login for a fresh token"
            if identity.load_policy:
                prompt += ", policy to load the operator's review policy"
            action = input(prompt+" or stop to exit. ").strip()
            if action=="policy":
                if not identity.load_policy:
                    print("Policy loading unavailable. Check workspace version and active policy.")
                    continue
                location = Path(input("Absolute path of application-policy.json (without quotes): ").strip())
                pin = input("Independent policy SHA-256: ").strip()
                try:
                    if not location.is_absolute():
                        raise ValueError("absolute path required")
                    project,assessment = identity.load_policy(location,pin)
                except Exception:
                    print("Policy refused. Check the policy file, digest, validity window and draft scope.")
                    continue
                identity.load_policy = None
                print(f"Review policy loaded for project {project}, assessment {assessment}. No execution permission.")
                continue
            if action=="open":
                import webbrowser
                url = f"http://127.0.0.1:{browser}/"
                try:
                    opened = webbrowser.open_new_tab(url)
                except (OSError,webbrowser.Error):
                    opened = False
                if not opened:
                    print("Open the local portal in your browser at",url)
                continue
            if action=="stop":
                return
            if action=="login":
                print(identity.issue())
                continue
            print("Unknown command. Choose a command from the prompt.")


if __name__=="__main__":
    try:
        main()
    except (EOFError,KeyboardInterrupt):
        sys.exit("Development portal stopped.")
    except Exception:
        sys.exit("Portal operation refused. Check dependencies, build, private path, lock and integrity. Preserve existing data.")
