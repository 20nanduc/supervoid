"""Framework-neutral passive observation. Metadata only; no target mutation."""
from threading import RLock
from uuid import UUID
from .contracts import RuntimeEvent, ExecutionStatus, StructuredExecution, Profile

EVENT_KINDS = frozenset({
    "lifecycle.start", "lifecycle.end", "node.started", "node.completed",
    "node.error", "tool.started", "tool.completed", "tool.error",
    "chain.error", "execution.finalized", "observation.truncated",
})
MAX_EVENTS = 4096

def safe_label(value):
    """Bounded identifiers only. Owners must use non-sensitive component names."""
    return (isinstance(value, str) and 0 < len(value) <= 80
            and all(c.isascii() and (c.isalnum() or c in "_.-") for c in value))

class EventRecorder:
    """Per-execution recorder; callback order is not a causal graph."""
    def __init__(self, execution):
        self.execution = execution
        self._lock = RLock()
        self._events = []
        self._tasks = {}
        self._components = {}
        self._finished = False
        self._truncated = False
        self._lifecycle = []

    def _task(self, native_id):
        # Opaque local IDs, never persist framework-supplied task identifiers.
        if isinstance(native_id, UUID):
            native_id = str(native_id)
        if not isinstance(native_id, str) or not 0 < len(native_id) <= 128:
            return None
        if native_id not in self._tasks:
            if len(self._tasks) >= MAX_EVENTS * 2:
                return None
            self._tasks[native_id] = f"task-{len(self._tasks)+1}"
        return self._tasks[native_id]

    def _append(self, kind, component=None, task=None, parent=None):
        n = len(self._events)
        self._events.append(RuntimeEvent(self.execution, f"{self.execution.execution_id}:{n}",
            n, kind, "native-observer", Profile.GREY_BOX, component, task, parent))

    def record(self, kind, component=None, native_id=None, parent_id=None):
        with self._lock:
            if self._finished or kind not in EVENT_KINDS or kind in (
                    "execution.finalized", "observation.truncated"):
                return
            if kind in ("lifecycle.start", "lifecycle.end"):
                # Keep bounded state; duplicate or reversed lifecycle is incomplete.
                if len(self._lifecycle) < 3:
                    self._lifecycle.append(kind)
            if len(self._events) >= MAX_EVENTS - 2:
                self._truncated = True
                return
            task = self._task(native_id)
            parent = self._task(parent_id)
            if task is None or task == parent:
                parent = None
            component = component if safe_label(component) else None
            if component and task and kind in ("node.started", "tool.started"):
                self._components[(kind.split(".")[0], task)] = component
            elif task and kind.startswith(("node.", "tool.")):
                component = self._components.get((kind.split(".")[0], task))
            if kind.startswith("node.") and component is None:
                return
            self._append(kind, component, task, parent)

    def chain_end(self, native_id, parent_id=None, *, error=False):
        with self._lock:
            if self._finished or len(self._events) >= MAX_EVENTS - 2:
                if not self._finished:
                    self._truncated = True
                return
            task = self._task(native_id)
            if ("node", task) in self._components:
                self.record("node.error" if error else "node.completed",
                            native_id=native_id, parent_id=parent_id)
            elif error:
                self.record("chain.error", native_id=native_id, parent_id=parent_id)

    def finish(self, status):
        with self._lock:
            if self._finished:
                raise RuntimeError("Execution already finalized")
            if status == ExecutionStatus.COMPLETE and self._lifecycle != ["lifecycle.start", "lifecycle.end"]:
                status = ExecutionStatus.INCOMPLETE
            if self._truncated:
                self._append("observation.truncated")
            self._append("execution.finalized")
            self._finished = True
            return StructuredExecution(self.execution, status, tuple(self._events))

def legacy_result(execution, native):
    """Restricted conversion of v1 adapter events; no invented task correlation."""
    from .contracts import NativeExecution
    if not isinstance(native, NativeExecution):
        raise ValueError("Invalid legacy native execution")
    recorder = EventRecorder(execution)
    for label in native.events:
        if label.startswith("node:") and safe_label(label[5:]):
            recorder.record("node.started", component=label[5:])
        elif label in EVENT_KINDS:
            recorder.record(label)
    return recorder.finish(ExecutionStatus(native.status))

def validate_result(result, execution):
    """Validate the metadata boundary of a trusted structured adapter."""
    if not isinstance(result, StructuredExecution) or result.execution != execution:
        raise ValueError("Structured execution correlation mismatch")
    events = result.events
    if len(events) > MAX_EVENTS or not events or events[-1].kind != "execution.finalized":
        raise ValueError("Invalid execution finalization")
    if sum(e.kind == "execution.finalized" for e in events) != 1:
        raise ValueError("Multiple finalizations")
    for event in events:
        if (event.kind not in EVENT_KINDS or not safe_label(event.source)
                or any(v is not None and not safe_label(v)
                       for v in (event.component_id, event.task_id, event.parent_task_id))
                or event.event_id != f"{execution.execution_id}:{event.sequence}"):
            raise ValueError("Unsupported runtime metadata")
    lifecycle = [e.kind for e in events if e.kind in ("lifecycle.start", "lifecycle.end")]
    truncated = any(e.kind == "observation.truncated" for e in events)
    if result.status == ExecutionStatus.COMPLETE and not truncated and lifecycle != ["lifecycle.start", "lifecycle.end"]:
        raise ValueError("Complete execution without ordered lifecycle")
    return result
