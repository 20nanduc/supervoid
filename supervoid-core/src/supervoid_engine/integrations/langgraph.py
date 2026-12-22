"""Passive, synchronous native integration. No target payloads retained."""
from threading import RLock
from collections.abc import Mapping
from ..contracts import NativeExecution, ExecutionRef, ExecutionStatus, ExecutionPhase, Identity
from ..runtime import EventRecorder, safe_label

try:
    from langchain_core.runnables import RunnableConfig
    from langchain_core.callbacks import BaseCallbackHandler
except ImportError:
    RunnableConfig = dict
    class BaseCallbackHandler:
        pass

_active = {}
_lock = RLock()

class RuntimeObserver(BaseCallbackHandler):
    def __init__(self, recorder):
        self.recorder = recorder

    def record(self, kind):
        self.recorder.record(kind)

    def on_tool_start(self, serialized, input_str, **kwargs):
        name = serialized.get("name") if isinstance(serialized, Mapping) else None
        self.recorder.record("tool.started", name, kwargs.get("run_id"), kwargs.get("parent_run_id"))

    def on_tool_end(self, output, **kwargs):
        self.recorder.record("tool.completed", native_id=kwargs.get("run_id"),
                             parent_id=kwargs.get("parent_run_id"))

    def on_tool_error(self, error, **kwargs):
        self.recorder.record("tool.error", native_id=kwargs.get("run_id"),
                             parent_id=kwargs.get("parent_run_id"))

    def on_chain_start(self, serialized, inputs, **kwargs):
        metadata = kwargs.get("metadata")
        node = metadata.get("langgraph_node") if isinstance(metadata, Mapping) else None
        if safe_label(node):
            self.recorder.record("node.started", node, kwargs.get("run_id"), kwargs.get("parent_run_id"))

    def on_chain_end(self, outputs, **kwargs):
        self.recorder.chain_end(kwargs.get("run_id"), kwargs.get("parent_run_id"))

    def on_chain_error(self, error, **kwargs):
        self.recorder.chain_end(kwargs.get("run_id"), kwargs.get("parent_run_id"), error=True)

def _record(config, event):
    metadata = (config or {}).get("metadata", {})
    key = metadata.get("supervoid_engine_execution") if isinstance(metadata, Mapping) else None
    if not isinstance(key, str):
        return
    with _lock:
        observer = _active.get(key)
        if observer is not None:
            observer.record(event)

class StartNode:
    def __call__(self, state, config: RunnableConfig):
        _record(config, "lifecycle.start")
        return {}

class EndNode:
    def __call__(self, state, config: RunnableConfig):
        _record(config, "lifecycle.end")
        return {}

def _copy_config_value(value):
    # Native config fidelity is qualified for ordinary data containers.
    # Do not clone or share opaque handles that may change execution semantics.
    if value is None or type(value) in (str, int, float, bool):
        return value
    if type(value) is dict and all(type(k) is str for k in value):
        return {k: _copy_config_value(v) for k, v in value.items()}
    if type(value) is list:
        return [_copy_config_value(v) for v in value]
    if type(value) is tuple:
        return tuple(_copy_config_value(v) for v in value)
    raise ValueError("Unsupported opaque native config value")

class LangGraphAdapter:
    """Delegates to graph.invoke. Supports v1 string and structured ref APIs."""
    def __init__(self, graph):
        self.graph = graph

    @staticmethod
    def snapshot_input(input_data):
        from ..intervention import input_snapshot
        from .messages import message_codec
        return input_snapshot(input_data,native_codec=message_codec)

    def execute(self, input_data, config, execution_id):
        if isinstance(execution_id, ExecutionRef):
            return self.execute_structured(input_data, config, execution_id)
        # Compatibility path for direct legacy adapter users.
        ref = ExecutionRef(Identity("legacy-adapter", "unknown", "local"),
                           execution_id, execution_id, ExecutionPhase.BASELINE)
        result = self.execute_structured(input_data, config, ref)
        events = tuple("node:" + e.component_id if e.kind == "node.started" and e.component_id
                       else e.kind for e in result.events)
        return NativeExecution(result.status.value, events)

    def execute_structured(self, input_data, config, execution):
        recorder = EventRecorder(execution)
        observer = RuntimeObserver(recorder)
        status = ExecutionStatus.ERROR
        registered = False
        try:
            if config is not None and not isinstance(config, Mapping):
                raise ValueError("Config must be a mapping")
            # Copy supported value containers; callback objects intentionally
            # retained (caller-owned observers). Opaque configurable handles
            # that cannot be copied are unsupported rather than silently shared.
            native = {}
            for key, value in (config or {}).items():
                if key == "run_id":
                    continue
                if key == "callbacks":
                    if value is not None and not isinstance(value, list):
                        raise ValueError("Only callback lists are supported")
                    native[key] = list(value or [])
                else:
                    native[key] = _copy_config_value(value)
            native["metadata"] = dict(native.get("metadata") or {},
                                      supervoid_engine_execution=execution.execution_id)
            native["configurable"] = dict(native.get("configurable") or {},
                                          thread_id=execution.execution_id)
            native["configurable"].pop("checkpoint_id", None)
            native["configurable"].pop("checkpoint_ns", None)
            native["configurable"].pop("checkpoint_map", None)
            if any(k.startswith("__pregel_") for k in native["configurable"]):
                raise ValueError("Native internal control configuration unsupported")
            # The application's run_id must not become the assessment run ID.
            native.pop("run_id", None)
            native["callbacks"] = [*(native.get("callbacks") or []), observer]
            with _lock:
                if execution.execution_id in _active:
                    raise ValueError("Execution already active")
                _active[execution.execution_id] = observer
                registered = True
            result = self.graph.invoke(self.snapshot_input(input_data)[0], config=native)
            if (isinstance(result, dict) and result.get("__interrupt__")) or getattr(result, "interrupts", None):
                status = ExecutionStatus.INTERRUPTED
            else:
                status = ExecutionStatus.COMPLETE
        except KeyboardInterrupt:
            status = ExecutionStatus.INTERRUPTED
        except Exception:
            status = ExecutionStatus.ERROR
        finally:
            with _lock:
                if registered:
                    _active.pop(execution.execution_id, None)
                result = recorder.finish(status)
        return result
