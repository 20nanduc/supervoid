"""Project service: framework-independent, bounded, tenant-scoped contracts."""
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Protocol
from uuid import UUID, uuid4
import unicodedata

class Invalid(ValueError): pass
class Missing(LookupError): pass
class Conflict(ValueError): pass

def uuid4_text(value):
    if type(value) is not str:
        raise Invalid("invalid identifier")
    try:
        u = UUID(value)
    except (ValueError, AttributeError):
        raise Invalid("invalid identifier") from None
    if u.version != 4 or str(u) != value:
        raise Invalid("invalid identifier")
    return value

def text(value, *, maximum, empty=False):
    if type(value) is not str or len(value) > maximum:
        raise Invalid("invalid text")
    # Reject controls and format overrides; allow line breaks and tabs in descriptions only.
    if any(unicodedata.category(c).startswith("C") and not (empty and c in "\n\t") for c in value):
        raise Invalid("invalid text")
    normalized = unicodedata.normalize("NFC", value).strip()
    if len(normalized) > maximum or (not empty and not normalized):
        raise Invalid("invalid text")
    return normalized

@dataclass(frozen=True, slots=True)
class HumanPrincipal:
    """Internal verified identity shape, NOT credentials or proof of authentication."""
    organization_id: str
    user_id: str

    def __post_init__(self):
        uuid4_text(self.organization_id)
        uuid4_text(self.user_id)

@dataclass(frozen=True, slots=True)
class NewProject:
    request_id: str
    name: str
    description: str = ""

    def __post_init__(self):
        uuid4_text(self.request_id)
        object.__setattr__(self, "name", text(self.name, maximum=120))
        object.__setattr__(self, "description", text(self.description, maximum=2000, empty=True))

@dataclass(frozen=True, slots=True)
class Project:
    project_id: str
    name: str
    description: str
    created_at: str
    role: str

    def public(self):
        return {"project_id": self.project_id, "name": self.name, "description": self.description,
                "created_at": self.created_at, "role": self.role, "setup_state": "not-enrolled"}

class Repository(Protocol):
    def create(self, principal: HumanPrincipal, command: NewProject, project: Project) -> tuple[Project, bool]: ...
    def get(self, principal: HumanPrincipal, project_id: str) -> Project | None: ...
    def list(self, principal: HumanPrincipal, after: str | None, limit: int) -> list[Project]: ...

class Projects:
    def __init__(self, repository: Repository):
        self.repository = repository

    @staticmethod
    def _actor(principal):
        if type(principal) is not HumanPrincipal:
            raise Invalid("human principal required")

    def create(self, principal, command):
        self._actor(principal)
        if type(command) is not NewProject:
            raise Invalid("project command required")
        candidate = Project(str(uuid4()), command.name, command.description,
                            datetime.now(timezone.utc).isoformat(timespec="milliseconds"), "owner")
        # Repository contract: atomic idempotent project + membership (+ audit).
        return self.repository.create(principal, command, candidate)

    def get(self, principal, project_id):
        self._actor(principal)
        result = self.repository.get(principal, uuid4_text(project_id))
        if result is None:
            raise Missing("project not found")
        return result

    def list(self, principal, after=None, limit=25):
        self._actor(principal)
        if after is not None:
            uuid4_text(after)
        if type(limit) is not int or not 1 <= limit <= 100:
            raise Invalid("invalid page size")
        items = self.repository.list(principal, after, limit + 1)
        return {"items": [x.public() for x in items[:limit]],
                "next_after": items[limit-1].project_id if len(items) > limit else None}
