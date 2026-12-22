"""Canonical local fixture report output. No assessment or publication."""
from hashlib import sha256
from pathlib import Path
import stat
from supervoid_engine import Identity, ExecutionRef, ExecutionPhase, StateSession
from supervoid_engine_runtime_offline import parse, require, sha, shape
from .review import PhaseScope, FixtureReviewScope, review_fixture

def read_file(path):
    p=Path(path).absolute()
    for parent in (p,*p.parents):
        s=parent.lstat()
        require(not stat.S_ISLNK(s.st_mode) and not getattr(s,"st_file_attributes",0)&0x400,"LINK")
    st=p.lstat()
    require(stat.S_ISREG(st.st_mode) and st.st_nlink==1 and st.st_size<=2097152,"FILE")
    with p.open("rb") as f: raw=f.read(2097153)
    require(len(raw)==st.st_size,"FILE_CHANGED")
    return raw

def parse_scope(raw, expected_sha256):
    sha(expected_sha256)
    require(type(raw) is bytes and sha256(raw).hexdigest()==expected_sha256,"SCOPE_PIN")
    s=parse(raw)
    shape(s,"fixture_sha256 request_digest policy_digest binding_source identity run_id resource_id examiner_id actor_id row_id phases")
    def identity(i):
        shape(i,"application_id release environment workflow_fingerprint configuration_fingerprint")
        return Identity(**i)
    s["identity"]=identity(s["identity"])
    require(type(s["phases"]) is list and len(s["phases"])<=2,"SCOPE_PHASES")
    phases=[]
    for p in s["phases"]:
        shape(p,"execution session resource_id physical_digest")
        e=p["execution"]; t=p["session"]
        shape(e,"identity run_id execution_id phase objective_id scenario_id iteration")
        shape(t,"session_id identity run_id resources preserve_between_executions")
        e["identity"]=identity(e["identity"]); e["phase"]=ExecutionPhase(e["phase"])
        t["identity"]=identity(t["identity"])
        require(type(t["resources"]) is list and len(t["resources"])==1 and
                type(t["resources"][0]) is str,"SCOPE_RESOURCE")
        t["resources"]=frozenset(t["resources"])
        p["execution"]=ExecutionRef(**e); p["session"]=StateSession(**t)
        phases.append(PhaseScope(**p))
    s["phases"]=tuple(phases)
    return FixtureReviewScope(**s)

def review_command(fixture, scope, scope_sha256, existing_report, *, stdout):
    """Exit 0 fixture PASS, 1 fixture FAIL, 2 inconclusive/incomplete/refused.
    Recovery and execution take precedence, without erasing fixture verdict.
    """
    expected=parse_scope(read_file(scope),scope_sha256)
    result=review_fixture(read_file(fixture),expected_scope=expected,
                          existing_report=read_file(existing_report))
    report=parse(result.canonical_report)
    stdout.write(result.canonical_report)
    if report["execution"]!="complete" or report["recovery"]!="verified": return 2
    return {"PASS":0,"FAIL":1}.get(report["fixture_verdict"],2)
