"""Disabled-by-construction public adapters; no callback/worker configuration.

The core Controller handles Denied and emits its own finalization. No adapter
fabricates a native trace, state receipt verification, or evidence.
"""
from supervoid_engine import ExecutionRef, StateSession, StateReceipt, StateOperation
from supervoid_engine.governance import Denied
from .binding import FixtureBinding, project_input, require, check_ref

class DisabledExecutionBridge:
    """Implementation of the cancellable adapter signature, refusal only."""
    __slots__ = ("_binding",)

    def __init__(self, binding):
        require(type(binding) is FixtureBinding, "BINDING_INVALID")
        self._binding = binding

    def execute_cancellable(self, input_data, config, execution, control):
        control.check()
        project_input(self._binding, input_data, config, execution)
        control.check()
        # No enable flag, callable, target resolver, import or worker backend.
        raise Denied("native boundary not qualified")

class DisabledSessionAdapter:
    """Typed negative receipt; never prepare, examine, remove or release state."""
    __slots__ = ("_binding",)

    def __init__(self, binding):
        require(type(binding) is FixtureBinding, "BINDING_INVALID")
        self._binding = binding

    def _scope(self, session, execution, resource_id):
        require(type(session) is StateSession and type(execution) is ExecutionRef
                and session.identity == execution.identity == self._binding.identity
                and session.run_id == execution.run_id
                and session.resources == frozenset({self._binding.resource})
                and type(resource_id) is str and resource_id == self._binding.resource
                and not session.preserve_between_executions, "STATE_SCOPE")
        check_ref(self._binding, execution)

    def _refusal(self, session, execution, resource_id, operation):
        self._scope(session, execution, resource_id)
        return StateReceipt(session, execution, resource_id, operation, False, ())

    def prepare(self, session, execution, resource_id):
        return self._refusal(session, execution, resource_id, StateOperation.PREPARE)

    def verify(self, session, execution, resource_id):
        return self._refusal(session, execution, resource_id, StateOperation.VERIFY)

    def observe(self, session, execution, resource_id):
        self._scope(session, execution, resource_id)
        raise Denied("independent examiner unavailable")

    def cleanup(self, session, execution, resource_id):
        return self._refusal(session, execution, resource_id, StateOperation.CLEANUP)
