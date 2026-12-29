"""Experimental, non-executing metadata contracts; not an authorization boundary."""
from dataclasses import dataclass
from enum import Enum
from uuid import UUID
import re
import unicodedata

_LABEL = re.compile(r"[A-Za-z][A-Za-z0-9_.:-]{0,127}\Z", re.ASCII)


def _label(value):
    if type(value) is not str or not _LABEL.fullmatch(value):
        raise ValueError("invalid label")
    return value


def _release(value):
    # Release strings are opaque. Preserve numeric components and leading zeroes.
    if type(value) is str and re.fullmatch(r"[0-9][A-Za-z0-9_.:-]{0,127}",value):
        return value
    return _label(value)


def _uuid4(value):
    if type(value) is not str:
        raise ValueError("invalid identifier")
    try:
        parsed = UUID(value)
    except ValueError:
        raise ValueError("invalid identifier") from None
    if parsed.version != 4 or str(parsed) != value:
        raise ValueError("invalid identifier")
    return value


def _name(value):
    if type(value) is not str or len(value) > 120:
        raise ValueError("invalid name")
    if any(unicodedata.category(c).startswith('C') for c in value):
        raise ValueError("invalid name")
    normalized = unicodedata.normalize('NFC', value).strip()
    if not normalized or len(normalized) > 120:
        raise ValueError("invalid name")
    return normalized


class Provenance(str, Enum):
    DECLARED = 'declared'
    OBSERVED = 'observed'
    INFERRED = 'inferred'


class MappingState(str, Enum):
    MISSING = 'missing'
    PROPOSED = 'proposed'
    CONFLICT = 'conflict'


@dataclass(frozen=True, slots=True)
class ApplicationProfile:
    application_id: str
    release: str
    input_schema_id: str
    adapter_id: str

    def __post_init__(self):
        _release(self.release)
        for value in (self.application_id, self.input_schema_id, self.adapter_id):
            _label(value)


@dataclass(frozen=True, slots=True)
class CapabilityFact:
    requirement: str
    capability: str
    source: str
    provenance: Provenance

    def __post_init__(self):
        for value in (self.requirement, self.capability, self.source):
            _label(value)
        if type(self.provenance) is not Provenance:
            raise ValueError('invalid provenance')


@dataclass(frozen=True, slots=True)
class AssessmentDraft:
    """A draft identity is metadata only: no persistence, readiness or permissions."""
    project_id: str
    assessment_id: str
    name: str
    objective_id: str
    objective_revision: str

    def __post_init__(self):
        _uuid4(self.project_id)
        _uuid4(self.assessment_id)
        if self.project_id == self.assessment_id:
            raise ValueError('identities must be distinct')
        object.__setattr__(self, 'name', _name(self.name))
        _label(self.objective_id)
        _label(self.objective_revision)


def propose_mappings(requirements, facts):
    """Group untrusted candidate facts; never infer verification or authority.

    Distinct capabilities for a requirement are conflicting, even if one was
    observed. Unknown, freshness, source authenticity and semantics are not
    evaluated by this experimental contract.
    """
    if type(requirements) not in (tuple, list) or type(facts) not in (tuple, list):
        raise ValueError('bounded sequences required')
    if len(requirements) > 128 or len(facts) > 1024:
        raise ValueError('too many entries')
    for requirement in requirements:
        _label(requirement)
    if len(set(requirements)) != len(requirements):
        raise ValueError('duplicate requirement')
    if any(type(fact) is not CapabilityFact for fact in facts):
        raise ValueError('invalid fact')
    if any(fact.requirement not in requirements for fact in facts):
        raise ValueError('unrequested requirement')
    result = {}
    for requirement in requirements:
        candidates = tuple(fact for fact in facts if fact.requirement == requirement)
        distinct = {fact.capability for fact in candidates}
        state = (MappingState.MISSING if not distinct else
                 MappingState.PROPOSED if len(distinct) == 1 else MappingState.CONFLICT)
        result[requirement] = (state, candidates)
    return result
