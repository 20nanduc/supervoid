"""Opt-in cooperative metadata callbacks; experimental and untrusted.

The application calls emit itself using a registered signal key. The observer
never calls the application, inspects runtime values, or installs a hook.
Ordinary callback failures are counted, not propagated to the caller. Timing,
scheduling, resource exhaustion, process isolation and BaseException behavior
are not controlled; this is not a qualified passive observer.
"""
from dataclasses import dataclass, replace
from hashlib import sha256
import json
from threading import Lock
from uuid import uuid4

from collected_mapping import propose_collected_observations
from contracts import _label
from metadata_collector import CollectorSnapshot, MAX_LOSS_COUNT, MetadataCollector
from observation_mapping import (EventCategory, MAX_EVENTS, MAX_SEQUENCE, MetadataEvent,
                                 ReportedTracePlan, RunContext)
from workflow_mapping import ProposalPlan, snapshot_id

MAX_SIGNALS = 64
_SOURCE = "cooperative-adapter"
_TEST_ID = "00000000-0000-4000-8000-000000000001"


@dataclass(frozen=True, slots=True)
class Signal:
    name: str
    category: EventCategory
    capability: str | None = None
    kind: str | None = None
    resource_group: str | None = None
    resource_ref: str | None = None
    from_step: str | None = None
    to_step: str | None = None

    def __post_init__(self):
        _label(self.name)
        if type(self.category) is not EventCategory:
            raise ValueError("invalid signal category")

    def event(self, context, event_id, sequence):
        return MetadataEvent(context, event_id, sequence, self.category, _SOURCE,
                             self.capability, self.kind, self.resource_group,
                             self.resource_ref, self.from_step, self.to_step)


@dataclass(frozen=True, slots=True)
class CooperativeSnapshot:
    collector: CollectorSnapshot
    unknown_calls: int
    internal_failures: int

    def __post_init__(self):
        values = (self.unknown_calls, self.internal_failures)
        if (type(self.collector) is not CollectorSnapshot or
                any(type(n) is not int or not 0 <= n <= MAX_LOSS_COUNT for n in values)):
            raise ValueError("invalid cooperative snapshot")

    @property
    def independently_verified(self): return False

    @property
    def observation_complete(self): return False

    @property
    def execution_authorized(self): return False


class CooperativeObserver:
    """Receive keys from cooperative callers; labels are configured beforehand."""
    def __init__(self, context, signals, *, capacity=MAX_EVENTS):
        if (type(context) is not RunContext or type(signals) is not tuple or
                not 1 <= len(signals) <= MAX_SIGNALS or any(type(s) is not Signal for s in signals)):
            raise ValueError("invalid cooperative observer configuration")
        names = [signal.name for signal in signals]
        if len(set(names)) != len(names):
            raise ValueError("duplicate signal key")
        for signal in signals:
            signal.event(context, _TEST_ID, 1)
        self._context = context
        self._signals = {signal.name: signal for signal in signals}
        self._collector = MetadataCollector(context, capacity=capacity)
        self._sequence = 0
        self._unknown_calls = 0
        self._internal_failures = 0
        self._lock = Lock()

    def emit(self, key=None, *args, **kwargs):
        """Accept a registered key only; ignore values and return no result.

        Malformed calls and ordinary internal errors are counted without storing
        the supplied arguments. This does not cover interpreter-level failures.
        """
        with self._lock:
            if type(key) is not str or args or kwargs or key not in self._signals:
                self._unknown_calls = min(self._unknown_calls + 1, MAX_LOSS_COUNT)
                return None
            try:
                if self._sequence >= MAX_SEQUENCE:
                    raise ValueError("sequence limit reached")
                self._sequence += 1
                event = self._signals[key].event(self._context, str(uuid4()), self._sequence)
                self._collector.record(event)
            except Exception:
                self._internal_failures = min(self._internal_failures + 1, MAX_LOSS_COUNT)
        return None

    def snapshot(self):
        with self._lock:
            return CooperativeSnapshot(self._collector.snapshot(), self._unknown_calls,
                                       self._internal_failures)

    def close(self):
        with self._lock:
            return CooperativeSnapshot(self._collector.close(), self._unknown_calls,
                                       self._internal_failures)


def _map(base, snapshot):
    collected = propose_collected_observations(base, snapshot.collector)
    reported = collected.reported
    identity = {"version": 1, "collected_plan": snapshot_id(reported.proposal_plan),
                "unknown_calls": snapshot.unknown_calls, "internal_failures": snapshot.internal_failures}
    digest = sha256(json.dumps(identity, sort_keys=True, separators=(",", ":")).encode("ascii")).hexdigest()
    return ReportedTracePlan(reported.trace, replace(reported.proposal_plan, context_digest=digest),
                             reported.matching_event_ids)


@dataclass(frozen=True, slots=True)
class CooperativeProposal:
    base: ProposalPlan
    snapshot: CooperativeSnapshot

    def __post_init__(self):
        if type(self.base) is not ProposalPlan or type(self.snapshot) is not CooperativeSnapshot:
            raise ValueError("invalid cooperative proposal context")
        _map(self.base, self.snapshot)

    @property
    def reported(self): return _map(self.base, self.snapshot)

    @property
    def loss_status(self):
        s = self.snapshot
        c = s.collector
        return ("reported-loss" if (s.unknown_calls or s.internal_failures or c.rejected or
                                    c.capacity_drops or c.late_events) else "no-loss-reported")

    @property
    def independently_verified(self): return False

    @property
    def observation_complete(self): return False

    @property
    def readiness(self): return "unassessed"

    @property
    def execution_authorized(self): return False


def propose_cooperative_observations(base, snapshot):
    return CooperativeProposal(base, snapshot)
