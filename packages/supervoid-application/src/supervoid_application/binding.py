"""One-shot graph observation bridge; not an assessment runner or policy gate.

Callers must authorize, isolate and budget every invocation themselves. The
underlying adapter snapshots input and alters configuration, so equivalence is
not assumed. A returned application result is not a security verdict.
"""
from threading import Lock

from supervoid_engine.contracts import ExecutionRef
from supervoid_engine.integrations.langgraph import LangGraphAdapter


class NativeInvocationNotStarted(RuntimeError):
    """The adapter stopped before invoking the native workflow."""


class _Capture:
    def __init__(self, graph):
        self._graph = graph
        self.called = False
        self.returned = False
        self.value = None
        self.error = None
        self.traceback = None

    def invoke(self, input_data, config=None):
        if self.called:
            raise RuntimeError("native workflow invoked more than once")
        self.called = True
        try:
            self.value = self._graph.invoke(input_data, config=config)
        except BaseException as exc:
            self.error = exc
            self.traceback = exc.__traceback__
            raise
        self.returned = True
        return self.value


class BoundObservedGraph:
    """Expose a one-use ``invoke`` while retaining observation metadata.

    A fresh instance and unique execution reference are required for each run.
    ``observation`` can be INCOMPLETE, ERROR or INTERRUPTED even if application
    behavior was returned; it must never be treated as a security finding.
    The reference is a caller assertion, not authentication or authorization.
    """
    def __init__(self, graph, execution):
        if not callable(getattr(graph, "invoke", None)):
            raise TypeError("graph must provide invoke")
        if type(execution) is not ExecutionRef:
            raise TypeError("execution reference required")
        self._graph = graph
        self._execution = execution
        self._lock = Lock()
        self._used = False
        self._observation = None

    @property
    def observation(self):
        return self._observation

    def invoke(self, input_data, config=None):
        if not self._lock.acquire(blocking=False):
            raise RuntimeError("graph binding already in use")
        try:
            if self._used:
                raise RuntimeError("graph binding already used")
            self._used = True
            capture = _Capture(self._graph)
            observation = LangGraphAdapter(capture).execute(input_data, config, self._execution)
            self._observation = observation
            if capture.error is not None:
                raise capture.error.with_traceback(capture.traceback)
            if not capture.called or not capture.returned:
                raise NativeInvocationNotStarted("native workflow did not complete invocation")
            return capture.value
        finally:
            self._lock.release()
