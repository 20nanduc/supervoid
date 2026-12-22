"""Local project registration and immutable-by-API fixture archive storage.

Trusted local user/process only. No login, OS isolation, remote auth or transport.
"""
from contextlib import closing,contextmanager
from hashlib import sha256
from pathlib import Path
import sqlite3
import stat
from uuid import uuid4
from dataclasses import asdict
from supervoid_engine import Identity
from supervoid_engine_runtime_offline import canonical,parse,require,shape,uid,sha
from supervoid_engine_review_offline.cli import parse_scope
from supervoid_engine_review_offline.review import review_fixture,identity_check,label
from .catalog import catalogue

DB="atlas-local.sqlite"
VERSION=1
SCHEMA="""
CREATE TABLE project (
 id TEXT PRIMARY KEY, config BLOB NOT NULL, config_sha TEXT NOT NULL
);
CREATE TABLE run (
 id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES project(id),
 scope BLOB NOT NULL, scope_sha TEXT NOT NULL,
 fixture BLOB NOT NULL, fixture_sha TEXT NOT NULL,
 report BLOB NOT NULL, report_sha TEXT NOT NULL,
 lifecycle BLOB NOT NULL, lifecycle_sha TEXT NOT NULL
);
PRAGMA user_version=1;
"""
def hash_bytes(b):return sha256(b).hexdigest()
def checked_dir(p):
    p=Path(p).absolute()
    for path in (p,*p.parents):
        s=path.lstat()
        require(stat.S_ISDIR(s.st_mode) and not getattr(s,"st_file_attributes",0)&0x400,"DIRECTORY_BOUNDARY")
    return p
def check_db(p):
    s=p.lstat()
    require(stat.S_ISREG(s.st_mode) and s.st_nlink==1 and not getattr(s,"st_file_attributes",0)&0x400,"DATABASE_BOUNDARY")
    # No caller-supplied WAL/journal/symlink accepted. Local SQLite uses rollback journal.
    for suffix in ("-wal","-shm"):
        candidate=Path(str(p)+suffix)
        require(not candidate.exists() and not candidate.is_symlink(),"UNSUPPORTED_DATABASE_JOURNAL")
    j=Path(str(p)+"-journal")
    if j.exists() or j.is_symlink():
        s=j.lstat()
        require(stat.S_ISREG(s.st_mode) and s.st_nlink==1 and not getattr(s,"st_file_attributes",0)&0x400,"JOURNAL_BOUNDARY")

def validate_config(raw):
    cfg=parse(raw)
    shape(cfg,"schema_version name identity binding_source policy_digest resource_id examiner_id actor_id row_id objective_id profile")
    require(type(cfg["schema_version"]) is int and cfg["schema_version"]==1,"CONFIG_VERSION")
    label(cfg["name"])
    shape(cfg["identity"],"application_id release environment workflow_fingerprint configuration_fingerprint")
    identity_check(Identity(**cfg["identity"]))
    require(cfg["identity"]["environment"]=="synthetic-nonproduction","FIXTURE_ENVIRONMENT_ONLY")
    for k in ("resource_id","examiner_id","actor_id","row_id"):label(cfg[k])
    sha(cfg["policy_digest"])
    parts=cfg["binding_source"].split(":") if type(cfg["binding_source"]) is str else []
    require(len(parts)==4 and parts[0]=="binding","BINDING")
    label(parts[1]);sha(parts[3])
    require(parts[2].isascii() and parts[2].isdigit() and 1<=len(parts[2])<=16 and parts[2][0]!="0","BINDING")
    c=catalogue()["objectives"][0]
    require(cfg["objective_id"]==c["objective_id"] and cfg["profile"] in c["profiles"],"UNSUPPORTED_SELECTION")
    return canonical(cfg)

class Workspace:
    """Explicit project IDs scope lookup, not authorization credentials."""
    def __init__(self,path):
        self.root=checked_dir(path)
        self.db=self.root/DB
        check_db(self.db)
        with self._connect() as conn:
            require(conn.execute("PRAGMA user_version").fetchone()[0]==VERSION,"WORKSPACE_VERSION")
            self._schema(conn)
    @staticmethod
    def _schema(c):
        require(c.execute("PRAGMA user_version").fetchone()[0]==VERSION,"WORKSPACE_VERSION")
        # No executable schema additions. Exact table declarations and SQLite's
        # two implicit primary-key indexes; local tamper detection, not authenticity.
        actual=c.execute("SELECT type,name,sql FROM sqlite_master ORDER BY type,name").fetchall()
        expected=[("index","sqlite_autoindex_project_1",None),("index","sqlite_autoindex_run_1",None)]
        expected += [("table",n,stmt.strip()) for n,stmt in zip(("project","run"),SCHEMA.strip().split(";")[:2])]
        require(actual==expected,"WORKSPACE_SCHEMA")
    @classmethod
    def create(cls,path):
        p=Path(path).absolute()
        checked_dir(p.parent)
        p.mkdir(exist_ok=False)
        # Refuse overwriting any directory/database; only creates these two files.
        db=p/DB
        with db.open("xb"):pass
        with closing(sqlite3.connect(db,timeout=3)) as c:
            c.executescript(SCHEMA);c.commit()
        return cls(p)
    @contextmanager
    def _connect(self,write=False):
        checked_dir(self.root);check_db(self.db)
        with closing(sqlite3.connect(self.db.as_uri()+"?mode=rw",uri=True,timeout=3)) as c:
            c.execute("PRAGMA foreign_keys=ON")
            c.execute("PRAGMA trusted_schema=OFF")
            c.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            try:
                self._schema(c)
                yield c
                c.commit()
            except BaseException:
                c.rollback();raise
    def register(self,config):
        raw=validate_config(config)
        project_id=str(uuid4())
        with self._connect(True) as c:
            c.execute("INSERT INTO project VALUES (?,?,?)",(project_id,raw,hash_bytes(raw)))
        return {"project_id":project_id,"config_sha256":hash_bytes(raw),"config":parse(raw),
                "execution_authorized":False,"mode":"LOCAL_FIXTURE_ONLY"}
    def _project(self,c,pid):
        uid(pid)
        entry=c.execute("SELECT config,config_sha FROM project WHERE id=?",(pid,)).fetchone()
        require(entry is not None,"PROJECT_NOT_FOUND")
        raw,h=entry
        require(hash_bytes(raw)==h and validate_config(raw)==raw,"PROJECT_INTEGRITY")
        return parse(raw),h
    def projects(self):
        with self._connect() as c:
            return [{"project_id":p,"config":self._project(c,p)[0],"config_sha256":h}
                    for p,h in c.execute("SELECT id,config_sha FROM project ORDER BY id").fetchall()]
    @staticmethod
    def _scope_matches(cfg,s):
        require(asdict(s.identity)==cfg["identity"] and all(getattr(s,k)==cfg[k] for k in (
            "binding_source","policy_digest","resource_id","examiner_id","actor_id","row_id")),"PROJECT_SCOPE_MISMATCH")
    def import_fixture(self,project_id,*,fixture,scope,scope_sha256,report):
        require(type(report) is bytes,"EXISTING_REPORT_REQUIRED")
        s=parse_scope(scope,scope_sha256)
        with self._connect(True) as c:
            cfg,_=self._project(c,project_id)
            self._scope_matches(cfg,s)
            result=review_fixture(fixture,expected_scope=s,existing_report=report)
            values=(s.run_id,project_id,scope,scope_sha256,fixture,hash_bytes(fixture),
                    result.canonical_report,hash_bytes(result.canonical_report),
                    result.lifecycle_projection,hash_bytes(result.lifecycle_projection))
            existing=c.execute("SELECT * FROM run WHERE id=?",(s.run_id,)).fetchone()
            if existing is not None:
                require(existing==values,"RUN_CONFLICT")
                status="already_present"
            else:
                c.execute("INSERT INTO run VALUES (?,?,?,?,?,?,?,?,?,?)",values)
                status="stored"
        return {"project_id":project_id,"run_id":s.run_id,"status":status,"report_sha256":values[7],
                "security_verdict":None,"sync":"local-only","publication":"not-published"}
    def _verified(self,c,pid,rid):
        cfg,ch=self._project(c,pid);uid(rid)
        v=c.execute("SELECT * FROM run WHERE project_id=? AND id=?",(pid,rid)).fetchone()
        require(v is not None,"RUN_NOT_FOUND")
        _,_,scope,sh,fixture,fh,report,rh,lifecycle,lh=v
        require(all(hash_bytes(b)==h for b,h in ((scope,sh),(fixture,fh),(report,rh),(lifecycle,lh))),"RUN_INTEGRITY")
        s=parse_scope(scope,sh);self._scope_matches(cfg,s)
        require(s.run_id==rid and s.fixture_sha256==fh,"RUN_SCOPE")
        result=review_fixture(fixture,expected_scope=s,existing_report=report)
        require(result.lifecycle_projection==lifecycle,"LIFECYCLE_INTEGRITY")
        return report,lifecycle,rh,ch,sh
    def report(self,pid,rid):
        with self._connect() as c:
            return self._verified(c,pid,rid)[0]
    def explain(self,pid,rid):
        from .explanation import fixture_explanation
        with self._connect() as c:
            report,_,_,_,_=self._verified(c,pid,rid)
            fixture,pin=c.execute("SELECT fixture,fixture_sha FROM run WHERE project_id=? AND id=?",(pid,rid)).fetchone()
            return fixture_explanation(report,fixture,expected_sha256=pin)
    def list_runs(self,pid):
        with self._connect() as c:
            self._project(c,pid)
            result=[]
            for rid, in c.execute("SELECT id FROM run WHERE project_id=? ORDER BY id",(pid,)).fetchall():
                report,_,rh,_,_=self._verified(c,pid,rid)
                r=parse(report)
                result.append({"run_id":rid,"report_sha256":rh,"execution":r["execution"],
                    "fixture_verdict":r["fixture_verdict"],"security_verdict":None,
                    "recovery":r["recovery"],"coverage":r["coverage"],"connectivity":"not-checked",
                    "sync":"local-only","publication":"not-published"})
            return result
    def export_envelope(self,pid,rid):
        with self._connect() as c:
            report,lifecycle,rh,ch,sh=self._verified(c,pid,rid)
            # Future ingestion contract proposal: not a send, queue, acknowledgement or publication.
            return canonical({"schema_version":1,"mode":"LOCAL_FIXTURE_EXPORT_ONLY",
                "project_id":pid,"run_id":rid,"config_sha256":ch,"scope_sha256":sh,
                "report_sha256":rh,"lifecycle_sha256":hash_bytes(lifecycle),
                "report":parse(report),"lifecycle":parse(lifecycle),
                "connectivity":"not-checked","sync":"local-only","publication":"not-published",
                "security_verdict":None,"execution_authorized":False})
