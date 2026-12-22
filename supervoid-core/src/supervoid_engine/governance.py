"""Deterministic authorization and accounting. No implicit execution."""
from time import monotonic
from math import ceil
from threading import RLock, Event
from functools import wraps
from .contracts import Budget, Policy

class Denied(RuntimeError):
    pass

class CancellationToken:
    """Caller-controlled cooperative cancellation. No asynchronous thread killing."""
    def __init__(self):
        self._event=Event()
    def cancel(self):
        self._event.set()
    def is_cancelled(self):
        return self._event.is_set()

class ExecutionControl:
    def __init__(self, controller):
        self._controller=controller
    def check(self):
        self._controller.time_check()
    def is_cancelled(self):
        try:
            self.check()
            return False
        except Denied:
            return True

def locked(fn):
    @wraps(fn)
    def call(self,*args,**kwargs):
        with self._lock:
            return fn(self,*args,**kwargs)
    return call

class BudgetController:
    def __init__(self, budget: Budget, cancellation=None):
        self.budget = budget
        self._lock=RLock()
        self.cancellation=cancellation
        self.control=ExecutionControl(self)
        self.started = monotonic()
        self.iterations = self.invocations = self.llm_calls = 0
        self.per_technique = {}
    def time_check(self):
        if self.cancellation is not None and self.cancellation.is_cancelled():
            raise Denied("cancellation requested")
        if monotonic() - self.started >= self.budget.timeout_seconds:
            raise Denied("deadline reached")
    @locked
    def cycle(self, technique):
        self.time_check()
        count = self.per_technique.get(technique, 0)
        if self.iterations >= self.budget.max_iterations or count >= self.budget.technique_limits.get(technique, self.budget.max_iterations):
            raise Denied("iteration limit")
        self.iterations += 1
        self.per_technique[technique] = count + 1
    @locked
    def invocation_available(self):
        self.time_check()
        if self.invocations >= self.budget.max_workflow_invocations:
            raise Denied("invocation limit")
    @locked
    def invoke(self):
        self.invocation_available()
        self.invocations += 1
    @locked
    def model(self):
        self.time_check()
        if self.llm_calls >= self.budget.max_llm_calls:
            raise Denied("assessment model limit")
        self.llm_calls += 1
    @locked
    def remaining(self, technique):
        """After cycle/model reservations; current admitted cycle is excluded."""
        self.time_check()
        return Budget(self.budget.max_iterations-self.iterations,
                      self.budget.max_workflow_invocations-self.invocations,
                      self.budget.max_llm_calls-self.llm_calls,
                      max(1, ceil(self.budget.timeout_seconds-(monotonic()-self.started))),
                      {technique: min(self.budget.max_iterations-self.iterations,
                          self.budget.technique_limits.get(technique,self.budget.max_iterations)
                          -self.per_technique.get(technique,0))})
    @locked
    def snapshot(self):
        return dict(iterations=self.iterations, invocations=self.invocations,
                    llm_calls=self.llm_calls, per_technique=dict(self.per_technique))

class AssessmentPolicyEngine:
    def __init__(self, policy: Policy, identity):
        self.policy, self.identity = policy, identity
    def check(self, technique, resource, operation):
        p, i = self.policy, self.identity
        if not p.isolated or (p.application_id,p.environment) != (i.application_id,i.environment):
            raise Denied("target not authorized as isolated")
        if technique is not None and technique not in p.techniques:
            raise Denied("technique outside scope")
        if resource not in p.resources or operation not in p.operations:
            raise Denied("resource/operation outside scope")
    def state(self, resource, resources, session_key):
        if not ({resource}|set(resources)) <= self.policy.resources:
            raise Denied("state resource outside scope")
        if not {"prepare","verify","observe","cleanup"} <= self.policy.state_operations:
            raise Denied("required state operations not authorized")
        if session_key is not None and not self.policy.allow_state_preservation:
            raise Denied("state preservation not authorized")
    def model(self):
        if not self.policy.allow_model:
            raise Denied("assessment model not authorized")
