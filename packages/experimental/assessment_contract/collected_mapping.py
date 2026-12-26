"""Map reported events while retaining an untrusted collector snapshot.

This experiment does not authenticate the snapshot, establish observation
completeness, connect an agent, or authorize execution.
"""
from dataclasses import dataclass, replace
from hashlib import sha256
import json

from metadata_collector import CollectorSnapshot
from observation_mapping import ReportedTracePlan, propose_reported_observations, trace_id
from workflow_mapping import ProposalPlan, snapshot_id


def _mapped(base, snapshot):
    reported = propose_reported_observations(base, snapshot.trace)
    identity = {
        "version": 1,
        "reported_plan": snapshot_id(reported.proposal_plan),
        "trace": trace_id(snapshot.trace),
        "rejected": snapshot.rejected,
        "capacity_drops": snapshot.capacity_drops,
        "late_events": snapshot.late_events,
        "closed": snapshot.closed,
    }
    encoded = json.dumps(identity, sort_keys=True, separators=(",", ":")).encode("ascii")
    digest = sha256(encoded).hexdigest()
    plan = replace(reported.proposal_plan, context_digest=digest)
    return ReportedTracePlan(snapshot.trace, plan, reported.matching_event_ids)


@dataclass(frozen=True, slots=True)
class CollectedProposal:
    """Immutable, explicitly provisional mapping of one captured snapshot.

    Counters and trace are caller-supplied claims. Older snapshots cannot learn
    about later events; callers must retrieve and remap a current snapshot.
    """
    base: ProposalPlan
    snapshot: CollectorSnapshot

    def __post_init__(self):
        if type(self.base) is not ProposalPlan or type(self.snapshot) is not CollectorSnapshot:
            raise ValueError("invalid collected proposal context")
        _mapped(self.base, self.snapshot)

    @property
    def reported(self):
        return _mapped(self.base, self.snapshot)

    @property
    def loss_status(self):
        return ("reported-loss" if (self.snapshot.rejected or self.snapshot.capacity_drops or
                                    self.snapshot.late_events) else "no-loss-reported")

    @property
    def observation_complete(self): return False

    @property
    def independently_verified(self): return False

    @property
    def readiness(self): return "unassessed"

    @property
    def execution_authorized(self): return False


def propose_collected_observations(base, snapshot):
    return CollectedProposal(base, snapshot)
