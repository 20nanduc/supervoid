"""Final admission for a trusted host adapter. Never loads or invokes an application."""
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from math import isfinite
import re
from threading import Lock
from time import monotonic, time


def require(value):
    if not value:
        raise PermissionError("native admission refused")


def _pin(value):
    require(type(value) is str and re.fullmatch("[0-9a-f]{64}",value) and value!="0"*64)
    return value


@dataclass(frozen=True)
class Step:
    stage: str
    actor: str
    operation: str
    resource: str
    input_sha256: str
    runner_plan_sha256: str

    def __post_init__(self):
        require(all(type(s) is str and s.strip() for s in
                    (self.stage,self.actor,self.operation,self.resource)))
        _pin(self.input_sha256)
        _pin(self.runner_plan_sha256)


@dataclass(frozen=True)
class Request:
    plan_sha256: str
    step: Step
    execution_id: str
    store_sha256: str

    def __post_init__(self):
        _pin(self.plan_sha256)
        _pin(self.store_sha256)
        require(type(self.step) is Step and type(self.execution_id) is str and self.execution_id.strip())


class RunnerAuthority:
    """One approved sequence. The host owns live policy, isolation and durable consumption.

    current() remeasures the approved plan. claim(request) atomically consumes
    that exact slot and returns a live check. The check must return the exact
    request from the host's active decision. No cached receipt or boolean suffices.
    """
    def __init__(self, approved, steps, *, current, claim, issued, expires, deadline):
        self._pin = _pin(approved)
        self._steps = tuple(steps)
        require(self._steps and all(type(s) is Step for s in self._steps)
                and len({s.stage for s in self._steps})==len(self._steps))
        require(len({s.runner_plan_sha256 for s in self._steps})==1)
        require(callable(current) and callable(claim))
        require(type(issued) is int and type(expires) is int and 0<issued<expires)
        require(type(deadline) in (int,float) and isfinite(deadline))
        self._current,self._claim = current,claim
        self._last,self._expires,self._deadline = issued,expires,deadline
        self._lock = Lock()
        self._position = 0
        self._seen = set()

    @classmethod
    def signed(cls, approved, steps, *, issuer_key, scope_sha256, current, claim,
               issued, expires, deadline):
        """Require a fresh independent host decision at every boundary.

        The operator pins the issuer and the policy, principal, lease and resource
        scope independently. The host owns durable compare-and-consume and
        revocation. This verifier holds no signing keys or execution capability.
        """
        from cryptography.exceptions import InvalidSignature
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
        from supervoid_application.evidence import canonical

        public = Ed25519PublicKey.from_public_bytes(bytes.fromhex(_pin(issuer_key)))
        _pin(scope_sha256)
        require(callable(claim))

        def consume(request):
            # Snapshot before crossing the provider boundary. Neither the
            # receipt nor the caller chooses the signed domain or scope.
            expected = canonical(dict(domain="supervoid/native-admission/v1",permit=True,
                scope_sha256=scope_sha256,request=asdict(request),issued=issued,expires=expires))
            live = claim(request)
            require(callable(live))

            def check():
                envelope = live()
                require(type(envelope) is dict and set(envelope)=={"statement","signature"})
                signature = envelope["signature"]
                require(type(signature) is str and re.fullmatch("[0-9a-f]{128}",signature))
                require(canonical(envelope["statement"])==expected)
                try:
                    public.verify(bytes.fromhex(signature),expected)
                except InvalidSignature:
                    raise PermissionError("invalid native authorization") from None
                return request
            return check

        return cls(approved,steps,current=current,claim=consume,issued=issued,expires=expires,
                   deadline=deadline)

    def _check(self, control):
        if control is not None:
            control.check()
        require(_pin(self._current())==self._pin)
        now = time()
        self._clock(now)

    def _clock(self,now):
        if monotonic()>=self._deadline:
            raise TimeoutError("native admission deadline")
        require(self._last<=now<self._expires)
        self._last = now

    def preflight(self,runner_plan):
        require(_pin(runner_plan)==self._steps[0].runner_plan_sha256)
        self._check(None)

    @contextmanager
    def enter(self, step, execution, store, *, control=None):
        # Retire the slot before calling any host code. Exceptions, ambiguous
        # claims and failed callbacks leave the sequence closed.
        with self._lock:
            pos = self._position
            require(pos is not None and pos<len(self._steps))
            require(type(step) is Step and step==self._steps[pos])
            require(type(execution) is str and execution not in self._seen)
            self._position = None
            self._seen.add(execution)
        request = Request(self._pin,step,execution,_pin(store()))
        self._check(control)
        check = self._claim(request)
        require(callable(check))

        def poll():
            active = check()
            require(type(active) is Request and active==request)
            self._check(control)
            require(_pin(store())==request.store_sha256)
            if control is not None:
                control.check()
            self._clock(time())

        poll()
        # A blocked host check cannot extend the worker past the grant window.
        yield min(self._deadline,monotonic()+max(0,self._expires-time())),poll
        poll()
        with self._lock:
            self._position = pos+1

    @property
    def plan_sha256(self):
        return self._pin

    @property
    def complete(self):
        return self._position==len(self._steps)
