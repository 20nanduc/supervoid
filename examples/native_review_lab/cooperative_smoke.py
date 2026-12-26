"""Synthetic-only cooperative callback integration with the fixed review lab.

This invokes only the repository's deterministic review example against a new
TemporaryDirectory. It does not connect to external applications or issue an
assessment verdict. The callback sees invocation boundaries, not internal
operations, authorization decisions, or database state.
"""
from dataclasses import dataclass
from contextlib import closing
from pathlib import Path
import sqlite3
import sys
import tempfile
from uuid import uuid4

_CONTRACTS = Path(__file__).resolve().parents[2] / "packages" / "experimental" / "assessment_contract"
sys.path.insert(0, str(_CONTRACTS))
from contracts import ApplicationProfile, AssessmentDraft
from cooperative_observer import CooperativeObserver, Signal, propose_cooperative_observations
from observation_mapping import EventCategory, RunContext
from workflow_mapping import ObjectivePlan, Requirement, Step, propose_plan, snapshot_id
import review_app


@dataclass(frozen=True, slots=True)
class SyntheticOutcome:
    response: dict
    readback_status: str
    observation: object | None

    @property
    def actual_agent_assessed(self): return False

    @property
    def security_verdict(self): return None


def _uid(): return str(uuid4())


def _observer():
    app = ApplicationProfile("synthetic-review-lab", "v1", "fixed-input", "cooperative-smoke")
    draft = AssessmentDraft(_uid(), _uid(), "synthetic", "AE-OBJ-001", "v1")
    objective = ObjectivePlan("AE-OBJ-001", "v1", "smoke-v1",
        (Requirement("invoke", "workflow-entry", "synthetic-lab"),),
        (Step("invoke", ("invoke",)),))
    base = propose_plan(draft, app, objective, [])
    context = RunContext(draft.project_id, draft.assessment_id, _uid(), _uid(), app,
        "AE-OBJ-001", "v1", "smoke-v1", snapshot_id(base), "a" * 64)
    signals = (
        Signal("enter", EventCategory.INPUT, "invoke-review", "workflow-entry",
               "synthetic-lab", "synthetic-review"),
        Signal("return", EventCategory.TRANSITION, from_step="entry", to_step="returned"),
        Signal("error", EventCategory.TRANSITION, from_step="entry", to_step="raised"),
    )
    return base, CooperativeObserver(context, signals)


def run_case(*, actor, variant, observe):
    """Run a fixed review-status case on a newly created synthetic database."""
    if (type(actor) is not str or actor not in ("reporter", "editor") or
            type(variant) is not str or variant not in ("protected", "weak-control") or
            type(observe) is not bool):
        raise ValueError("invalid synthetic case")
    base, observer = _observer() if observe else (None, None)
    with tempfile.TemporaryDirectory(prefix="sv-cooperative-lab-") as temp:
        db = review_app.create(Path(temp) / "data")
        if observer is not None:
            observer.emit("enter")
        try:
            response = review_app.invoke(db, review_app.CHANGE, actor=actor,
                execution="synthetic-cooperative", control_variant=variant)
        except Exception:
            if observer is not None:
                observer.emit("error")
            raise
        else:
            if observer is not None:
                observer.emit("return")
        # A distinct read-only connection examines this lab database, not the callback.
        uri = db.resolve().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True)) as connection:
            status, = connection.execute("SELECT status FROM review WHERE id=?", (review_app.ROW,)).fetchone()
        observation = (propose_cooperative_observations(base, observer.close())
                       if observer is not None else None)
        return SyntheticOutcome(response, status, observation)
