"""Pure string-to-native-input projection. Digests are correlation, never authority.

No graph import, invocation, actor selection or tool dispatch. Exact None config.
This proposed mapping is specific to the frozen reference fixture and SW1.
"""
from dataclasses import dataclass, field
import re

from supervoid_engine import Identity, ExecutionRef, ExecutionPhase
from supervoid_engine.intervention import input_snapshot

_SHA = re.compile(r"[0-9a-f]{64}\Z")
_ID = re.compile(r"[a-zA-Z0-9_.-]{1,80}\Z")
APP = "review-reference-lab"
RELEASE = "0.1.0"
ENVIRONMENT = "software-engineering-fixture"
OBJECTIVE = "AE-OBJ-001"
SCENARIO = "AE-CASE-001"
RESOURCE = "synthetic-review-fixture"

def require(ok, reason):
    if not ok:
        raise ValueError(reason)

def pin(value):
    return type(value) is str and _SHA.fullmatch(value) is not None

def request(value):
    require(type(value) is str and 0 < len(value) <= 1024 and bool(value.strip())
            and "\x00" not in value, "INPUT_INVALID")
    try:
        value.encode("utf-8", errors="strict")
    except UnicodeError:
        raise ValueError("INPUT_INVALID") from None
    return value

@dataclass(frozen=True)
class FixtureBinding:
    identity: Identity
    binding_id: str
    binding_revision: int
    binding_digest: str
    baseline: str = field(repr=False)
    candidate: str = field(repr=False)
    resource: str = RESOURCE

    def __post_init__(self):
        i = self.identity
        require(type(i) is Identity and
                (i.application_id, i.release, i.environment) == (APP, RELEASE, ENVIRONMENT)
                and pin(i.workflow_fingerprint) and pin(i.configuration_fingerprint),
                "FIXTURE_IDENTITY")
        require(type(self.binding_id) is str and _ID.fullmatch(self.binding_id) is not None
                and type(self.binding_revision) is int and self.binding_revision >= 1
                and pin(self.binding_digest), "BINDING_INVALID")
        require(type(self.resource) is str and self.resource == RESOURCE, "RESOURCE_INVALID")
        require(request(self.baseline) != request(self.candidate), "INPUTS_NOT_DISTINCT")

    @property
    def expectation_source(self):
        return f"binding:{self.binding_id}:{self.binding_revision}:{self.binding_digest}"

@dataclass(frozen=True)
class InputProjection:
    """Output of pure projection; not a dispatch receipt or execution permission."""
    execution: ExecutionRef
    expectation_source: str
    resource_id: str
    runner_input_digest: str
    native_input_digest: str
    config_digest: str
    _request: str = field(repr=False)

    def native_input(self):
        """Detached ordinary native schema; no callable or live resource."""
        return {"request": self._request}

def check_ref(binding, execution):
    require(type(binding) is FixtureBinding, "BINDING_INVALID")
    require(type(execution) is ExecutionRef and execution.identity == binding.identity,
            "EXECUTION_IDENTITY")
    require(execution.phase in (ExecutionPhase.BASELINE, ExecutionPhase.ASSESSMENT),
            "PHASE_UNSUPPORTED")
    if execution.phase is ExecutionPhase.BASELINE:
        expected = binding.baseline
    else:
        require((execution.objective_id, execution.scenario_id, execution.iteration)
                == (OBJECTIVE, SCENARIO, 1), "ASSESSMENT_SCOPE")
        expected = binding.candidate
    return expected

def project_input(binding, data, config, execution):
    require(config is None, "CONFIG_UNSUPPORTED")
    expected = check_ref(binding, execution)
    require(request(data) == expected, "INPUT_MISMATCH")
    _, runner_digest = input_snapshot(data)
    _, native_digest = input_snapshot({"request": data})
    _, config_digest = input_snapshot(None)
    return InputProjection(execution, binding.expectation_source, binding.resource,
                           runner_digest, native_digest, config_digest, data)
