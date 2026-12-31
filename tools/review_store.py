"""Private, restartable single-developer synthetic workspaces.

The OS account controls this data. Never attach a production database here.
The database contains no signing or TLS secrets. Backups omit the transport key
and restores create a distinct installation, never another live instance.
"""
from contextlib import closing, contextmanager
from hashlib import sha256
import os
from pathlib import Path
import sqlite3
import stat
from uuid import uuid4

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from fixture_assessments import SCHEMA as ASSESSMENTS
from fixture_reports import SCHEMA as REPORTS
from fixture_repository import SCHEMA as PROJECTS, FixtureProjects
from local_auth import uid

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = PROJECTS + REPORTS + ASSESSMENTS + """
CREATE TABLE synthetic_installation (
    singleton INTEGER PRIMARY KEY CHECK(singleton=1),
    organization_id TEXT NOT NULL, user_id TEXT NOT NULL,
    transport TEXT NOT NULL, location TEXT NOT NULL);
PRAGMA user_version=1;
"""
EVIDENCE = """
CREATE TABLE evidence_request (
    run_id TEXT PRIMARY KEY,
    assessment_id TEXT NOT NULL REFERENCES fixture_assessment(assessment_id),
    owner TEXT NOT NULL,
    policy TEXT NOT NULL,
    request_hash TEXT NOT NULL UNIQUE,
    registered_at INTEGER NOT NULL);
CREATE TABLE signed_review (
    run_id TEXT PRIMARY KEY REFERENCES evidence_request(run_id),
    assessment_id TEXT NOT NULL REFERENCES fixture_assessment(assessment_id),
    owner TEXT NOT NULL,
    policy TEXT NOT NULL,
    request_hash TEXT NOT NULL UNIQUE,
    reporter_execution TEXT NOT NULL UNIQUE,
    editor_execution TEXT NOT NULL UNIQUE,
    report_hash TEXT NOT NULL UNIQUE,
    packet BLOB NOT NULL CHECK(length(packet) BETWEEN 1 AND 16384));
PRAGMA user_version=2;
"""
APPLICATION = """
CREATE TABLE application_registration (
    run_id TEXT PRIMARY KEY REFERENCES evidence_request(run_id),
    nonce TEXT NOT NULL UNIQUE CHECK(length(nonce)=64));
PRAGMA user_version=3;
"""
LIFECYCLE = """
CREATE TABLE observation_lease (
    run_id TEXT PRIMARY KEY REFERENCES application_registration(run_id),
    lease_id TEXT UNIQUE NOT NULL,
    lease_hash TEXT UNIQUE NOT NULL,
    bound_at INTEGER NOT NULL);
CREATE TABLE observation_instance (
    instance TEXT PRIMARY KEY,
    store_hash TEXT UNIQUE NOT NULL,
    execution TEXT UNIQUE NOT NULL,
    run_id TEXT NOT NULL REFERENCES observation_lease(run_id),
    role TEXT NOT NULL CHECK(role IN ('reporter','editor')),
    UNIQUE(run_id,role));
PRAGMA user_version=4;
"""
CAPTURE = """
CREATE TABLE observation_capture (
    run_id TEXT NOT NULL,
    role TEXT NOT NULL,
    opened INTEGER NOT NULL,
    closed INTEGER,
    digest TEXT CHECK(length(digest)=64),
    CHECK((closed IS NULL AND digest IS NULL) OR
          (closed IS NOT NULL AND digest IS NOT NULL AND closed>=opened)),
    PRIMARY KEY(run_id,role),
    FOREIGN KEY(run_id,role) REFERENCES observation_instance(run_id,role));
PRAGMA user_version=5;
"""
CONTROL = """
CREATE TABLE control_claim (
    run_id TEXT NOT NULL,
    role TEXT NOT NULL,
    nonce TEXT UNIQUE NOT NULL,
    attempt TEXT UNIQUE NOT NULL REFERENCES observation_instance(execution),
    grant_hash TEXT UNIQUE NOT NULL CHECK(length(grant_hash)=64),
    claimed INTEGER NOT NULL,
    expires INTEGER NOT NULL CHECK(expires>claimed),
    PRIMARY KEY(run_id,role),
    FOREIGN KEY(run_id,role) REFERENCES observation_instance(run_id,role));
PRAGMA user_version=6;
"""
DB = "review.sqlite"
KEY = "transport.pem"
LOCK = "instance.lock"
SEAL = "snapshot.sha256"


def check(valid):
    if not valid:
        raise ValueError("inconsistent synthetic workspace")


def public_id(key):
    raw = key.public_bytes(serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo)
    return sha256(raw).hexdigest()


def _location(folder):
    return sha256(os.fsencode(os.path.normcase(str(folder)))).hexdigest()


def _folder(path, *, create):
    folder = Path(path).absolute()
    for part in (folder,*folder.parents):
        check(not part.is_symlink() and not part.is_junction())
    folder = folder.resolve()
    check(not folder.is_relative_to(ROOT) and not ROOT.is_relative_to(folder))
    if create:
        # Keep subordinate workspaces and backup paths out of an existing installation.
        check(not (folder.parent/KEY).exists() and not (folder.parent/SEAL).exists())
        folder.mkdir(mode=0o700)
    check(folder.is_dir())
    _private(folder)
    return folder


def _private(path):
    info = path.lstat()
    check(not path.is_symlink() and not path.is_junction())
    if not stat.S_ISDIR(info.st_mode):
        check(stat.S_ISREG(info.st_mode) and info.st_nlink==1)
    if os.name=="posix":
        check(info.st_uid==os.geteuid() and not info.st_mode & 0o077)


def _create(path, content=b""):
    with os.fdopen(os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|getattr(os,"O_BINARY",0),0o600),"wb") as out:
        out.write(content)
        out.flush()
        os.fsync(out.fileno())


@contextmanager
def _exclusive(folder):
    path = folder/LOCK
    _private(path)
    with path.open("r+b") as handle:
        if os.name=="nt":
            import msvcrt
            msvcrt.locking(handle.fileno(),msvcrt.LK_NBLCK,1)
        else:
            import fcntl
            fcntl.flock(handle,fcntl.LOCK_EX|fcntl.LOCK_NB)
        # Closing the descriptor releases the OS lock even after process failure.
        yield


def _connect(path, *, readonly=False):
    _private(path)
    db = sqlite3.connect(path.as_uri()+("?mode=ro" if readonly else "?mode=rw"),uri=True,timeout=3)
    db.execute("PRAGMA trusted_schema=OFF")
    db.execute("PRAGMA foreign_keys=ON")
    return db


def _schema(db):
    return db.execute("SELECT type,name,tbl_name,sql FROM sqlite_master ORDER BY type,name").fetchall()


def _validate(db):
    version, = db.execute("PRAGMA user_version").fetchone()
    check(version in (1,2,3,4,5,6))
    with closing(sqlite3.connect(":memory:")) as expected:
        expected.executescript(SCHEMA + (EVIDENCE if version>=2 else "") + (APPLICATION if version>=3 else "")
                               + (LIFECYCLE if version>=4 else "") + (CAPTURE if version>=5 else "")
                               + (CONTROL if version>=6 else ""))
        check(_schema(db)==_schema(expected))
    check(db.execute("PRAGMA integrity_check").fetchall()==[("ok",)])
    check(not db.execute("PRAGMA foreign_key_check").fetchall())
    row, = db.execute("SELECT organization_id,user_id,transport,location FROM synthetic_installation").fetchall()
    organization, user = uid(row[0]), uid(row[1])
    check(organization!=user)
    check(not db.execute("SELECT 1 FROM project WHERE organization_id<>? OR creator_id<>?",
                         (organization,user)).fetchone())
    check(not db.execute("SELECT 1 FROM fixture_assessment WHERE creator_id<>?",(user,)).fetchone())
    check(db.execute("SELECT objective_id,revision FROM fixture_objective").fetchall()==[("AE-OBJ-001","v1")])
    return row


def _digest(path):
    with path.open("rb") as stream:
        from hashlib import file_digest
        return file_digest(stream,"sha256").hexdigest()


def initialize(path, *, snapshot=None, application_records=False):
    """Never overwrite, adopt, or automatically reset existing data."""
    check(type(application_records) is bool and (not application_records or snapshot is None))
    if snapshot is not None:
        check(not Path(path).resolve().is_relative_to(Path(snapshot).resolve()))
        source = _folder(snapshot,create=False)
        check({p.name for p in source.iterdir()}=={DB,SEAL})
        for p in source.iterdir():
            _private(p)
        check((source/SEAL).stat().st_size==64 and (source/SEAL).read_bytes()==_digest(source/DB).encode())
    folder = _folder(path,create=True)
    _create(folder/LOCK,b"1")
    with _exclusive(folder):
        key = rsa.generate_private_key(public_exponent=65537,key_size=2048)
        _create(folder/KEY,key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,
                                            serialization.NoEncryption()))
        _create(folder/DB)
        with closing(_connect(folder/DB)) as db:
            if snapshot is None:
                additions = EVIDENCE+APPLICATION+LIFECYCLE+CAPTURE+CONTROL if application_records else ""
                db.executescript(SCHEMA+additions)
                db.execute("INSERT INTO fixture_objective VALUES ('AE-OBJ-001','v1',1)")
                organization,user = str(uuid4()),str(uuid4())
            else:
                with closing(_connect(source/DB,readonly=True)) as old:
                    old.backup(db)
                organization,user,_,_ = _validate(db)
                db.execute("DELETE FROM synthetic_installation")
                db.execute("UPDATE fixture_lab_attempt SET state='cancelled' WHERE state<>'complete'")
            db.execute("INSERT INTO synthetic_installation VALUES (1,?,?,?,?)",
                       (organization,user,public_id(key.public_key()),_location(folder)))
            db.commit()
            _validate(db)
    return folder


class _ExistingProjects(FixtureProjects):
    @contextmanager
    def connection(self):
        with closing(_connect(self.path)) as db,db:
            yield db


@contextmanager
def open_store(path, *, serving=True):
    folder = _folder(path,create=False)
    with _exclusive(folder):
        names = {p.name for p in folder.iterdir()}
        check({DB,KEY,LOCK}<=names<={DB,KEY,LOCK,DB+"-journal"})
        for entry in folder.iterdir():
            _private(entry)
        check((folder/KEY).stat().st_size<=8192)
        key = serialization.load_pem_private_key((folder/KEY).read_bytes(),password=None)
        check(isinstance(key,rsa.RSAPrivateKey) and key.key_size==2048)
        with closing(_connect(folder/DB)) as db:
            organization,user,pin,location = _validate(db)
            check(pin==public_id(key.public_key()) and location==_location(folder))
            if serving:
                # A restart invalidates every plan capable of another dispatch.
                # The editor stage permits only receipt completion, subject to expiry.
                db.execute("""UPDATE fixture_lab_attempt SET state='cancelled'
                            WHERE state IN ('registered','claimed','baseline','reporter')""")
                db.commit()
        yield _ExistingProjects(folder/DB),organization,user,key


def backup(path, destination, *, enable_evidence=False, enable_application=False):
    check(not (enable_evidence and enable_application))
    with open_store(path,serving=False) as (projects,_,_,_):
        if enable_evidence or enable_application:
            with projects.connection() as src:
                version, = src.execute("PRAGMA user_version").fetchone()
                check(version==1 or (version in (2,3,4,5) and enable_application))
        check(not Path(destination).resolve().is_relative_to(projects.path.parent))
        target = _folder(destination,create=True)
        _create(target/DB)
        with projects.connection() as src,closing(_connect(target/DB)) as dest:
            src.backup(dest)
            _validate(dest)
        _create(target/SEAL,_digest(target/DB).encode())
        if enable_evidence or enable_application:
            # Keep the installation lock through snapshot and transactional upgrade.
            with projects.connection() as db:
                changes = ((EVIDENCE if version==1 else "")
                           + (APPLICATION if enable_application and version<3 else "")
                           + (LIFECYCLE if enable_application and version<4 else "")
                           + (CAPTURE if enable_application and version<5 else "")
                           + (CONTROL if enable_application else ""))
                db.executescript("BEGIN IMMEDIATE;"+changes)
                _validate(db)
                db.commit()
