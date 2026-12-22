"""Reusable explicit owner setup; no automatic authorization or discovery."""
from dataclasses import dataclass
from .contracts import Identity, Policy, Profile, Expectation
from .governance import AssessmentPolicyEngine, Denied
from .knowledge import Registry
from .runner import AgenticRunner

@dataclass(frozen=True)
class AssessmentSetup:
    identity: Identity
    policy: Policy
    baseline_resource: str
    state_adapter: object
    registry: Registry
    expectations: tuple
    state_adapter_mode: str = "legacy"

    def __post_init__(self):
        if type(self.identity) is not Identity or type(self.policy) is not Policy:
            raise ValueError("Explicit identity and policy required")
        if not isinstance(self.registry,Registry) or self.state_adapter is None:
            raise ValueError("Explicit trusted registry and state adapter required")
        if self.state_adapter_mode not in ("legacy","session"):
            raise ValueError("Unknown state adapter mode")
        methods=("prepare","observe","cleanup") if self.state_adapter_mode=="legacy" else ("prepare","verify","observe","cleanup")
        if not all(callable(getattr(self.state_adapter,m,None)) for m in methods):
            raise ValueError("State adapter does not implement selected mode")
        if type(self.baseline_resource) is not str or not self.baseline_resource.strip():
            raise ValueError("Explicit baseline resource required")
        try:
            ape=AssessmentPolicyEngine(self.policy,self.identity)
            ape.check(None,self.baseline_resource,"baseline")
            ape.state(self.baseline_resource,(),None)
        except Denied as exc:
            raise ValueError("Baseline setup is not authorized") from exc
        expectations=tuple(self.expectations)
        if any(type(e) is not Expectation for e in expectations):
            raise ValueError("Typed authoritative expectations required")
        if len({e.id for e in expectations})!=len(expectations):
            raise ValueError("Unique expectation IDs required")
        object.__setattr__(self,"expectations",expectations)

    def runner(self, workflow, *, techniques, budget, llm=None,
               capabilities=(), profile=Profile.GREY_BOX,
               journal_path=".supervoid-engine/events.sqlite", adapter=None,
               fingerprint_scope=None):
        """Reuse owner setup; select scope and independent limits for each runner."""
        return AgenticRunner(workflow,identity=self.identity,policy=self.policy,
            baseline_resource=self.baseline_resource,state_adapter=self.state_adapter,
            registry=self.registry,expectations=self.expectations,
            state_adapter_mode=self.state_adapter_mode,techniques=techniques,
            budget=budget,llm=llm,capabilities=capabilities,profile=profile,
            journal_path=journal_path,adapter=adapter,fingerprint_scope=fingerprint_scope)
