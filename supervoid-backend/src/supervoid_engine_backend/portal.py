"""Bounded, tenant-scoped dashboard projection over verified synthetic summary bytes."""
from dataclasses import dataclass
from typing import Protocol
from .projects import Project,HumanPrincipal,uuid4_text,Invalid,Missing
from .reports import Accepted,Unavailable

MAX_RECORDS=1000
@dataclass(frozen=True,slots=True)
class ProjectSnapshot:
    project:Project
    rows:tuple[tuple[str,Accepted],...]

class PortalRepository(Protocol):
    # Contract: membership, project and all rows in one scoped read transaction.
    # Include missing audit as refusal; never silently omit invalid summaries.
    def snapshot(self,p:HumanPrincipal,project_id:str,limit:int)->ProjectSnapshot|None:...

class Portal:
    def __init__(self,repository:PortalRepository):
        self._repository=repository
    def _snapshot(self,p,project):
        if type(p) is not HumanPrincipal:raise Invalid("invalid principal")
        uuid4_text(project)
        snap=self._repository.snapshot(p,project,MAX_RECORDS+1)
        if snap is None:raise Missing("project not found")
        if (type(snap) is not ProjectSnapshot or type(snap.project) is not Project
            or snap.project.project_id!=project or snap.project.role not in ("owner","viewer")
            or type(snap.rows) is not tuple or len(snap.rows)>MAX_RECORDS):
            raise Unavailable()
        items=[];last=""
        for entry in snap.rows:
            if type(entry) is not tuple or len(entry)!=2:raise Unavailable()
            run,record=entry
            if type(run) is not str or run<=last or type(record) is not Accepted:raise Unavailable()
            d=record.summary()
            if d["project_id"]!=project or d["run_id"]!=run:raise Unavailable()
            items.append({"run_id":run,"execution":d["execution"],"fixture_verdict":d["fixture_verdict"],
                "recovery":d["recovery"],"summary_sha256":record.sha256,
                "report_sha256":d["report_sha256"],"provenance":"unverified-fixture-reference",
                "security_verdict":None,"execution_authorized":False})
            last=run
        return snap.project.public(),items
    def dashboard(self,p,project):
        project_data,rows=self._snapshot(p,project)
        return {"project":project_data,"fixture_summary_count":len(rows),
             "fixture_verdicts":{v:sum(r["fixture_verdict"]==v for r in rows) for v in ("PASS","FAIL","INCONCLUSIVE")},
             "execution":{v:sum(r["execution"]==v for r in rows) for v in ("complete","incomplete")},
             "recovery":{v:sum(r["recovery"]==v for r in rows) for v in ("verified","quarantined")},
             "actual_security_verdict":None,"actual_finding_count":None,"assessment_coverage":None,
             "coverage_status":"not-assessed","provenance":"unverified-fixture-reference"}
    def history(self,p,project,after=None,limit=25,verdict=None):
        if after is not None:uuid4_text(after)
        if type(limit) is not int or not 1<=limit<=100 or verdict not in (None,"PASS","FAIL","INCONCLUSIVE"):
            raise Invalid("invalid filter")
        _,rows=self._snapshot(p,project)
        # Deterministic UUID order; no timestamp has been attested for these runs.
        selected=[r for r in rows if (after is None or r["run_id"]>after)
                    and (verdict is None or r["fixture_verdict"]==verdict)]
        return {"items":selected[:limit],"next_after":selected[limit-1]["run_id"] if len(selected)>limit else None,
                "order":"run-id-ascending","provenance":"unverified-fixture-reference"}
