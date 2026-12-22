"""Reference-only replay: re-propose under fresh authority; never persist payloads."""
from dataclasses import dataclass

@dataclass(frozen=True)
class ReplayReference:
    run_id: str
    execution_id: str
    def __post_init__(self):
        if not all(type(v) is str and v.strip() and len(v)<=128 for v in (self.run_id,self.execution_id)):
            raise ValueError("Replay reference requires run and execution IDs")

def resolve(journal, reference, identity, profile, scope):
    if type(reference) is not ReplayReference:
        raise ValueError("Typed replay reference required")
    if not identity.workflow_fingerprint or not identity.configuration_fingerprint:
        raise ValueError("Replay requires declared fingerprints")
    integrity,events=journal.snapshot(reference.run_id)
    if integrity!="verified":
        raise ValueError("Replay requires integrity-verified history")
    report=next((e["data"] for e in reversed(events) if e["kind"]=="run.finalized"),None)
    from dataclasses import asdict
    if (not report or report.get("identity")!=asdict(identity)
        or not scope or report.get("fingerprint_scope")!=scope or report.get("profile")!=profile.value or report.get("status")!="COMPLETE"
        or report.get("cleanup")!="verified"):
        raise ValueError("Replay identity, profile or run status mismatch")
    matches=[e["data"] for e in events
             if e["kind"]=="cycle.evaluated" and e["data"].get("execution_id")==reference.execution_id]
    if len(matches)!=1 or not matches[0].get("replay_scope") or matches[0]["replay_scope"].get("session_key") is not None:
        raise ValueError("Replay requires a standalone evaluated scenario")
    return matches[0]
