"""Passive, single-use observation of an application-owned test.

The native caller retains its runner, configuration, effects and result. The
portal counts observation windows, never authorizations or native invocations.
"""
from contextlib import contextmanager
from pathlib import Path
from threading import RLock
from types import SimpleNamespace
from uuid import UUID

from supervoid_application.evidence import canonical, check, pin
from supervoid_application.portal_preflight import _digest
from supervoid_engine.contracts import ExecutionStatus
from supervoid_engine.runtime import EventRecorder

from . import application_cli, application_review, lifecycle


def _session(context, port, certificate, token_stdin):
    request = context["request"]
    options = SimpleNamespace(project_id=request["project_id"],assessment_id=request["assessment_id"],
                              portal_port=port,portal_cert=certificate,token_stdin=token_stdin)
    _,_,scope,submit = application_cli.live(options,expected_installation=request["installation_sha256"])
    application_review.validate_request(request,context["policy"],scope=scope)
    return submit


def _transition(submit, context, action, digest=None):
    request = context["request"]
    role = context["role"]
    packet = dict(action=action,request=request,registration=context["receipt"],role=role,
                  owner=context["owner"],lease=context["lease"],binding=context["binding"],digest=digest)
    expected = dict(action=action,role=role,run_id=request["run_id"],
                    binding_sha256=_digest(context["binding"]),digest=digest,
                    execution_authorized=False,security_verdict=None)
    check(canonical(submit(packet))==canonical(expected))


def _graph_callback(recorder, connection, input_digest):
    # Optional dependency. The framework-independent path never imports LangGraph.
    from langchain_core.callbacks import BaseCallbackHandler
    from supervoid_engine.integrations.langgraph import RuntimeObserver
    check(issubclass(RuntimeObserver,BaseCallbackHandler))

    class Callback(RuntimeObserver):
        """Accept one real root and only descendants of its live callback tree."""
        run_inline = True

        def __init__(self):
            super().__init__(recorder)
            self.lock = RLock()
            self.seen = set()
            self.active = {}
            self.started = self.ended = self.invalid = self.interrupted = False

        def _begin(self, kind, key, parent):
            if (self.ended or type(key) is not UUID or key in self.seen or len(self.seen)>=512
                    or (parent is None and (self.started or kind!="chain"))
                    or (parent is not None and (type(parent) is not UUID or parent not in self.active))):
                self.invalid = True
                return False
            self.seen.add(key)
            self.active[key] = (kind,parent)
            return True

        def _end(self, kind, key, parent):
            if (type(key) is not UUID or self.active.get(key)!=(kind,parent)
                    or any(p==key for _,p in self.active.values())):
                self.invalid = True
                return False
            del self.active[key]
            return True

        def on_chain_start(self, serialized, inputs, *, run_id, parent_run_id=None, **kw):
            with self.lock:
                if not self._begin("chain",run_id,parent_run_id):
                    return
                if parent_run_id is None:
                    self.started = True
                    # Never serialize an arbitrary framework object or retain a prompt.
                    try:
                        lifecycle._validate_input(connection,inputs)
                        check(lifecycle._snapshot(connection,inputs)[1]==input_digest)
                    except Exception:
                        self.invalid = True
                    self.record("lifecycle.start")
                else:
                    super().on_chain_start(serialized,inputs,run_id=run_id,parent_run_id=parent_run_id,**kw)

        def on_chain_end(self, outputs, *, run_id, parent_run_id=None, **kw):
            with self.lock:
                if not self._end("chain",run_id,parent_run_id):
                    return
                if type(outputs) is dict and "__interrupt__" in outputs:
                    self.interrupted = True
                if parent_run_id is None:
                    self.ended = True
                    self.record("lifecycle.end")
                else:
                    super().on_chain_end(outputs,run_id=run_id,parent_run_id=parent_run_id,**kw)

        def on_chain_error(self, error, *, run_id, parent_run_id=None, **kw):
            with self.lock:
                self.invalid = True
                if self._end("chain",run_id,parent_run_id):
                    super().on_chain_error(error,run_id=run_id,parent_run_id=parent_run_id,**kw)

        def on_llm_start(self, serialized, prompts, **kw):
            # The reviewed profile budgets zero model calls. A callback is
            # sufficient to disqualify coverage, never to attest the total.
            with self.lock:
                self.invalid = True

        def on_chat_model_start(self, serialized, messages, **kw):
            with self.lock:
                self.invalid = True

        def on_tool_start(self, serialized, input_str, *, run_id, parent_run_id=None, **kw):
            with self.lock:
                if self._begin("tool",run_id,parent_run_id):
                    super().on_tool_start(serialized,input_str,run_id=run_id,parent_run_id=parent_run_id,**kw)

        def on_tool_end(self, output, *, run_id, parent_run_id=None, **kw):
            with self.lock:
                if self._end("tool",run_id,parent_run_id):
                    super().on_tool_end(output,run_id=run_id,parent_run_id=parent_run_id,**kw)

        def on_tool_error(self, error, *, run_id, parent_run_id=None, **kw):
            with self.lock:
                self.invalid = True
                if self._end("tool",run_id,parent_run_id):
                    super().on_tool_error(error,run_id=run_id,parent_run_id=parent_run_id,**kw)

        def finish(self, status):
            with self.lock:
                if status is ExecutionStatus.COMPLETE:
                    if self.interrupted:
                        status = ExecutionStatus.INTERRUPTED
                    elif self.invalid or self.active or not self.ended:
                        status = ExecutionStatus.INCOMPLETE
                return self.recorder.finish(status)

    return Callback()


def _destination(directory, role):
    root = Path(directory).absolute()
    check(root.is_dir() and all(not p.is_symlink() and not p.is_junction() for p in (root,*root.parents)))
    return root/(role+"-observation.json")


@contextmanager
def capture(directory, role, native_input, *, policy_sha256, expected_plan,
            portal_port, portal_cert, token_stdin=False, config=None):
    """Observe one already permitted test. No import, dispatch or retry of the target.

    Yields an augmented copy of a LangGraph config or the native EventRecorder.
    Keep the whole invocation, including stream exhaustion, inside this scope.
    """
    pins = (directory,role,policy_sha256,expected_plan)
    context = lifecycle._context(*pins)
    portal = (portal_port,portal_cert,token_stdin)
    with _capture(pins,context,native_input,config,portal=portal) as instrument:
        yield instrument


@contextmanager
def _capture(pins,context,native_input,config,submit=None,*,portal=None):
    directory,role,_,_ = pins
    path = _destination(directory,role)
    check(not path.exists() and not path.is_symlink())
    connection = context["connection"]
    lifecycle._validate_input(connection,native_input)
    # Freeze the small validated data projection before the caller may mutate it.
    request_input,input_digest = lifecycle._snapshot(connection,native_input)
    recorder = EventRecorder(lifecycle._reference(context))
    if context["request"]["contract"]["adapter"]=="langgraph-v1":
        check(config is None or type(config) is dict)
        original = config or {}
        callbacks = original.get("callbacks")
        check(callbacks is None or type(callbacks) is list)
        observer = _graph_callback(recorder,connection,input_digest)
        instrument = dict(original,callbacks=[*(callbacks or []),observer])
    else:
        check(config is None)
        observer = instrument = recorder
    # Reject invalid local artifacts, inputs and callbacks before asking for credentials.
    if submit is None:
        submit = _session(context,*portal)
    _transition(submit,context,"open-capture")

    def finish(status):
        observation = observer.finish(status)
        check(lifecycle._context(*pins)==context)
        record = lifecycle.observe(**context,native_input=request_input,observation=observation)
        application_cli.persist(path,record)
        _transition(submit,context,"close-capture",_digest(record))

    try:
        yield instrument
    except BaseException as error:
        from asyncio import CancelledError
        try:
            interrupted = isinstance(error,(KeyboardInterrupt,CancelledError,GeneratorExit))
            finish(ExecutionStatus.INTERRUPTED if interrupted else ExecutionStatus.ERROR)
        except Exception:
            error.add_note("Supervoid could not confirm observation closure. Preserve the original records.")
        raise
    else:
        finish(ExecutionStatus.COMPLETE)


def retry_close(directory, role, *, policy_sha256, expected_plan, portal_port, portal_cert,
                observation_sha256, token_stdin=False):
    """Recover only an uncertain close, with the original local projection and its digest."""
    context = lifecycle._context(directory,role,policy_sha256,expected_plan)
    path = _destination(directory,role)
    record = application_cli.load(path)
    check(_digest(record)==pin(observation_sha256) and application_cli.read_local(path)==canonical(record))
    lifecycle.check_observation(context["request"],context["owner"]["statement"],context["lease"],
                                context["binding"],role,record)
    submit = _session(context,portal_port,portal_cert,token_stdin)
    _transition(submit,context,"close-capture",observation_sha256)
