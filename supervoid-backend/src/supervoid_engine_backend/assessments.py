"""Named-assessment service contracts for explicitly composed repositories.

The repository MUST atomically verify project membership, write permission,
objective eligibility and idempotency. HumanPrincipal represents a previously
verified identity, not proof of authentication.
"""
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Protocol
from uuid import uuid4
import re

from .projects import HumanPrincipal, Invalid, Missing, text, uuid4_text

_LABEL = re.compile(r"[A-Za-z][A-Za-z0-9_.:-]{0,127}\Z", re.ASCII)


def label(value):
    if type(value) is not str or _LABEL.fullmatch(value) is None:
        raise Invalid("invalid objective reference")
    return value


@dataclass(frozen=True, slots=True)
class NewAssessment:
    request_id: str
    name: str
    objective_id: str
    objective_revision: str

    def __post_init__(self):
        uuid4_text(self.request_id)
        object.__setattr__(self, "name", text(self.name, maximum=120))
        label(self.objective_id)
        label(self.objective_revision)


@dataclass(frozen=True, slots=True)
class Assessment:
    assessment_id: str
    project_id: str
    name: str
    objective_id: str
    objective_revision: str
    created_at: str

    def __post_init__(self):
        uuid4_text(self.assessment_id)
        uuid4_text(self.project_id)
        if self.assessment_id == self.project_id:
            raise Invalid("invalid identifier")
        object.__setattr__(self, "name", text(self.name, maximum=120))
        label(self.objective_id)
        label(self.objective_revision)
        if type(self.created_at) is not str or len(self.created_at) > 48:
            raise Invalid("invalid timestamp")
        try:
            parsed = datetime.fromisoformat(self.created_at)
        except ValueError:
            raise Invalid("invalid timestamp") from None
        if parsed.tzinfo is None or parsed.utcoffset() is None:
            raise Invalid("invalid timestamp")

    def public(self):
        return {"assessment_id": self.assessment_id, "project_id": self.project_id,
                "name": self.name, "objective_id": self.objective_id,
                "objective_revision": self.objective_revision, "created_at": self.created_at,
                "state": "draft", "execution_authorized": False}


class AssessmentRepository(Protocol):
    """Explicit injection only; no default storage or auth implementation.

    create is atomic: authenticate upstream, then enforce current membership and
    write access, exact eligible objective revision, scoped idempotency and
    immutable binding in the same trusted transaction. A retry returns the
    original (record, False); differing content raises Conflict. Missing scope
    must not disclose existence. get enforces current read access and scope.
    """
    def create(self, principal: HumanPrincipal, command: NewAssessment,
               candidate: Assessment) -> tuple[Assessment, bool]: ...
    def get(self, principal: HumanPrincipal, project_id: str,
            assessment_id: str) -> Assessment | None: ...
    def list(self, principal: HumanPrincipal, project_id: str,
             after: str | None, limit: int) -> list[Assessment]: ...


class Assessments:
    """Unwired service. Construction does not enable any endpoint or execution."""
    def __init__(self, repository: AssessmentRepository):
        if not callable(getattr(repository, "create", None)) or not callable(getattr(repository, "get", None)):
            raise ValueError("complete repository required")
        self.repository = repository

    @staticmethod
    def _principal(principal):
        if type(principal) is not HumanPrincipal:
            raise Invalid("human principal required")

    def create(self, principal, project_id, command):
        self._principal(principal)
        uuid4_text(project_id)
        if type(command) is not NewAssessment:
            raise Invalid("assessment command required")
        candidate = Assessment(str(uuid4()), project_id, command.name, command.objective_id,
                               command.objective_revision,
                               datetime.now(timezone.utc).isoformat(timespec="milliseconds"))
        result = self.repository.create(principal, command, candidate)
        if type(result) is not tuple or len(result) != 2 or type(result[1]) is not bool:
            raise Invalid("invalid repository result")
        record, created = result
        if (type(record) is not Assessment or record.project_id != project_id
            or (record.name, record.objective_id, record.objective_revision) !=
               (command.name, command.objective_id, command.objective_revision)
            or (created and record.assessment_id != candidate.assessment_id)):
            raise Invalid("invalid repository result")
        return record, created

    def get(self, principal, project_id, assessment_id):
        self._principal(principal)
        uuid4_text(project_id)
        uuid4_text(assessment_id)
        result = self.repository.get(principal, project_id, assessment_id)
        if result is None:
            raise Missing("assessment not found")
        if (type(result) is not Assessment or result.project_id != project_id
            or result.assessment_id != assessment_id):
            raise Invalid("invalid repository result")
        return result

    def list(self, principal, project_id, after=None, limit=25):
        """Return bounded, currently authorized drafts in stable ID order."""
        self._principal(principal)
        uuid4_text(project_id)
        if after is not None:
            uuid4_text(after)
        if type(limit) is not int or not 1 <= limit <= 100:
            raise Invalid("invalid page size")
        fetch = getattr(self.repository, "list", None)
        if not callable(fetch):
            raise RuntimeError("assessment listing unavailable")
        rows = fetch(principal, project_id, after, limit + 1)
        if type(rows) is not list or len(rows) > limit + 1:
            raise Invalid("invalid repository page")
        previous = after
        for row in rows:
            if (type(row) is not Assessment or row.project_id != project_id or
                    (previous is not None and row.assessment_id <= previous)):
                raise Invalid("invalid repository page")
            previous = row.assessment_id
        items = rows[:limit]
        return {"items": [row.public() for row in items],
                "next_after": items[-1].assessment_id if len(rows) > limit else None}

@dataclass(frozen=True, slots=True)
class LabAttempt:
    """Synthetic accounting only. This object cannot authorize any application."""
    attempt_id: str
    plan_sha256: str
    draft_sha256: str
    created: int
    action: str
    reference_sha256: str | None = None
    admission_sha256: str | None = None

    def __post_init__(self):
        uuid4_text(self.attempt_id)
        if (type(self.created) is not int or not 0 < self.created < 2**53
                or self.action not in ("register","claim","baseline","reporter","editor",
                                       "complete","cancel","status")
                or (self.action == "complete") != (self.reference_sha256 is not None)):
            raise Invalid("invalid lab step")
        if self.admission_sha256 is not None:
            if (self.action not in ("baseline","reporter","editor","status")
                    or type(self.admission_sha256) is not str or self.admission_sha256=="0"*64
                    or not re.fullmatch("[0-9a-f]{64}",self.admission_sha256)):
                raise Invalid("invalid admission")
        for value in (self.plan_sha256, self.draft_sha256, self.plan_sha256 if self.reference_sha256 is None else self.reference_sha256):
            if type(value) is not str or not re.fullmatch("[0-9a-f]{64}",value):
                raise Invalid("invalid digest")

    @classmethod
    def parse(cls, body):
        fields = {"attempt_id","plan_sha256","draft_sha256","created","action"}
        if type(body) is not dict:
            raise Invalid()
        if body.get("action") == "complete":
            fields.add("reference_sha256")
        if body.get("admission_sha256") is not None:
            fields.add("admission_sha256")
        if set(body) != fields:
            raise Invalid()
        return cls(**body)

    def receipt(self, state):
        if state not in ("registered","claimed","baseline","reporter","editor","complete","cancelled","expired"):
            raise Invalid("invalid attempt state")
        extra = {} if self.admission_sha256 is None else {"admission_sha256":self.admission_sha256}
        return {**extra,"attempt_id":self.attempt_id, "plan_sha256":self.plan_sha256,
                "state":state, "valid_until":self.created+300, "execution_authorized":False}
