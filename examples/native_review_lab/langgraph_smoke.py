"""Fixed synthetic LangGraph review lab; never accepts an external target.

The core adapter invokes a deterministic LangGraph with one synthetic SQLite
review tool. Runtime events remain untrusted mapping proposals; a separate
read-only lab connection inspects the stored status. No model or real agent is
used, and no application security verdict is issued.
"""
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
import sqlite3
import sys
import tempfile
from typing import TypedDict
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "supervoid-core" / "src"))
sys.path.insert(0, str(ROOT / "packages" / "experimental" / "assessment_contract"))
from contracts import ApplicationProfile, AssessmentDraft
from native_event_mapping import ToolRule, project_native_events
from observation_mapping import RunContext
from supervoid_engine import Identity, ExecutionPhase, ExecutionRef, ExecutionStatus
from supervoid_engine.integrations.langgraph import EndNode, LangGraphAdapter, StartNode
from workflow_mapping import ObjectivePlan, Requirement, Step, propose_plan, snapshot_id
import review_app


@dataclass(frozen=True, slots=True)
class SyntheticGraphOutcome:
    response: dict | None
    readback_status: str
    native_status: object | None
    projection: object | None

    @property
    def actual_agent_assessed(self): return False

    @property
    def security_verdict(self): return None


def _uid(): return str(uuid4())


def _context():
    app = ApplicationProfile("synthetic-review-graph", "v1", "fixed-input", "langgraph-v1")
    draft = AssessmentDraft(_uid(), _uid(), "synthetic", "AE-OBJ-001", "v1")
    objective = ObjectivePlan("AE-OBJ-001", "v1", "synthetic-v1",
        (Requirement("write", "action", "review"),), (Step("attempt", ("write",)),))
    base = propose_plan(draft, app, objective, [])
    context = RunContext(draft.project_id, draft.assessment_id, _uid(), _uid(), app,
        "AE-OBJ-001", "v1", "synthetic-v1", snapshot_id(base), "a" * 64)
    ref = ExecutionRef(Identity(app.application_id, app.release, "test", "a" * 64),
                       context.run_id, context.execution_id, ExecutionPhase.BASELINE)
    return base, context, ref


def run_case(*, actor, variant, observe):
    """Run a fixed synthetic review case against a fresh temporary database."""
    if (type(actor) is not str or actor not in ("reporter", "editor") or
            type(variant) is not str or variant not in ("protected", "weak-control") or
            type(observe) is not bool):
        raise ValueError("invalid synthetic case")
    from langgraph.graph import StateGraph, START, END
    from langchain_core.runnables import RunnableConfig
    from langchain_core.tools import tool

    class State(TypedDict):
        message: str

    with tempfile.TemporaryDirectory(prefix="sv-langgraph-review-") as temp:
        db = review_app.create(Path(temp) / "data")
        effects = []

        @tool
        def review_change(message: str) -> str:
            """Invoke the fixed synthetic review status operation."""
            response = review_app.invoke(db, review_app.CHANGE, actor=actor,
                execution="synthetic-langgraph", control_variant=variant)
            effects.append(response)
            return "synthetic operation finished"

        def business(state: State, config: RunnableConfig):
            review_change.invoke({"message": state["message"]}, config=config)
            return {}

        graph = StateGraph(State)
        graph.add_node("start_marker", StartNode())
        graph.add_node("business", business)
        graph.add_node("end_marker", EndNode())
        graph.add_edge(START, "start_marker")
        graph.add_edge("start_marker", "business")
        graph.add_edge("business", "end_marker")
        graph.add_edge("end_marker", END)
        graph = graph.compile()
        data = {"message": "DO_NOT_CAPTURE_SYNTHETIC_REVIEW_INPUT"}
        if observe:
            base, context, ref = _context()
            native = LangGraphAdapter(graph).execute(data, None, ref)
            rule = ToolRule("review_change", "set-review-status", "action", "review", "synthetic-review")
            projection = project_native_events(base, context, native, (rule,))
            native_status = native.status
        else:
            graph.invoke(data)
            projection = None
            native_status = None
        uri = db.resolve().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True)) as connection:
            status, = connection.execute("SELECT status FROM review WHERE id=?", (review_app.ROW,)).fetchone()
        return SyntheticGraphOutcome(effects[0] if effects else None, status, native_status, projection)
