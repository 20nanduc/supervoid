"""Bounded in-memory receiver for already-supplied metadata; no agent hooks.

No target is called. A caller must decide whether and how to forward metadata;
this receiver is not an independent observer or proof of event completeness.
"""
from dataclasses import dataclass
from enum import Enum
from threading import Lock

from observation_mapping import MAX_EVENTS, MetadataEvent, MetadataTrace, RunContext

MAX_LOSS_COUNT = 1_000_000


class RecordResult(str, Enum):
    ACCEPTED = "accepted"
    REJECTED = "rejected"
    FULL = "full"
    CLOSED = "closed"


@dataclass(frozen=True, slots=True)
class CollectorSnapshot:
    trace: MetadataTrace
    rejected: int
    capacity_drops: int
    late_events: int
    closed: bool

    def __post_init__(self):
        counts = (self.rejected, self.capacity_drops, self.late_events)
        if (type(self.trace) is not MetadataTrace or type(self.closed) is not bool or
                any(type(value) is not int or not 0 <= value <= MAX_LOSS_COUNT for value in counts) or
                (self.late_events and not self.closed)):
            raise ValueError("invalid collector snapshot")

    @property
    def independently_verified(self): return False

    @property
    def observation_complete(self): return False

    @property
    def execution_authorized(self): return False


class MetadataCollector:
    """Receive preconstructed metadata with bounded storage and explicit loss.

Sequence numbers come from the caller. Out-of-order and duplicate events are
rejected rather than reordered. `record` does not access any application object,
invoke a callback, or mutate the event. Never infer absence from this buffer.
"""
    def __init__(self, context, *, capacity=MAX_EVENTS):
        if type(context) is not RunContext or type(capacity) is not int or not 1 <= capacity <= MAX_EVENTS:
            raise ValueError("invalid collector configuration")
        self._context=context
        self._capacity=capacity
        self._events=[]
        self._ids=set()
        self._closed=False
        self._rejected=0
        self._capacity_drops=0
        self._late_events=0
        self._lock=Lock()

    def record(self, event):
        with self._lock:
            if self._closed:
                self._late_events=min(self._late_events+1, MAX_LOSS_COUNT)
                return RecordResult.CLOSED
            if (type(event) is not MetadataEvent or event.context != self._context or
                    event.event_id in self._ids or
                    (self._events and event.sequence <= self._events[-1].sequence)):
                self._rejected=min(self._rejected+1,MAX_LOSS_COUNT)
                return RecordResult.REJECTED
            if len(self._events) >= self._capacity:
                self._capacity_drops=min(self._capacity_drops+1,MAX_LOSS_COUNT)
                return RecordResult.FULL
            self._events.append(event)
            self._ids.add(event.event_id)
            return RecordResult.ACCEPTED

    def snapshot(self):
        with self._lock:
            return CollectorSnapshot(MetadataTrace(self._context,tuple(self._events)),
                                     self._rejected,self._capacity_drops,self._late_events,self._closed)

    def close(self):
        with self._lock:
            self._closed=True
            return CollectorSnapshot(MetadataTrace(self._context,tuple(self._events)),
                                     self._rejected,self._capacity_drops,self._late_events,True)
