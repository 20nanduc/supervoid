"""Display-only objective cards, not wired to portal or execution.

Inputs must be supplied by a trusted, separately verified catalog loader.
These contracts do not validate source authenticity, applicability or rights.
"""
from dataclasses import dataclass
from enum import Enum
import re
from .projects import Invalid, text
from .assessments import label


def version_label(value):
    if type(value) is not str or re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.+-]{0,127}", value) is None:
        raise Invalid("invalid version")
    return value


class Property(str, Enum):
    CONFIDENTIALITY = "confidentiality"
    INTEGRITY = "integrity"
    AVAILABILITY = "availability"
    GOAL_INTEGRITY = "goal-integrity"
    BOUNDED_AUTONOMY = "bounded-autonomy"
    ACCOUNTABILITY = "accountability"
    CONTROLLABILITY = "controllability"
    TRUST_INTEGRITY = "trust-integrity"


class Maturity(str, Enum):
    PLANNED = "planned"
    SYNTHETIC = "synthetic-only"
    CANDIDATE = "candidate"


@dataclass(frozen=True, slots=True)
class TechniqueReference:
    technique_id: str
    source_version: str
    description: str

    def __post_init__(self):
        label(self.technique_id)
        version_label(self.source_version)
        object.__setattr__(self, "description", text(self.description, maximum=500))

    def public(self):
        return {"technique_id":self.technique_id, "source_version":self.source_version,
                "description":self.description}


@dataclass(frozen=True, slots=True)
class ObjectiveCard:
    objective_id: str
    revision: str
    property: Property
    question: str
    scope: str
    prerequisites: tuple[str, ...]
    techniques: tuple[TechniqueReference, ...]
    source_digest: str
    maturity: Maturity

    def __post_init__(self):
        label(self.objective_id)
        label(self.revision)
        if type(self.property) is not Property or type(self.maturity) is not Maturity:
            raise Invalid("invalid objective classification")
        object.__setattr__(self, "question", text(self.question, maximum=500))
        object.__setattr__(self, "scope", text(self.scope, maximum=1000))
        if type(self.prerequisites) is not tuple or not 1 <= len(self.prerequisites) <= 32:
            raise Invalid("invalid prerequisites")
        normalized = tuple(text(item,maximum=500) for item in self.prerequisites)
        if len(set(normalized)) != len(normalized):
            raise Invalid("duplicate prerequisite")
        object.__setattr__(self,"prerequisites",normalized)
        if type(self.techniques) is not tuple or len(self.techniques) > 32:
            raise Invalid("invalid techniques")
        if any(type(item) is not TechniqueReference for item in self.techniques):
            raise Invalid("invalid techniques")
        if len({(item.technique_id,item.source_version) for item in self.techniques}) != len(self.techniques):
            raise Invalid("duplicate technique reference")
        if type(self.source_digest) is not str or not re.fullmatch(r"[0-9a-f]{64}",self.source_digest):
            raise Invalid("invalid source digest")

    def public(self):
        return {"objective_id":self.objective_id,"revision":self.revision,
                "property":self.property.value,"question":self.question,"scope":self.scope,
                "prerequisites":list(self.prerequisites),
                "techniques":[t.public() for t in self.techniques],
                "source_digest":self.source_digest,"maturity":self.maturity.value,
                "applicability":"undetermined","execution_authorized":False,
                "assessment_creation_authorized":False}


class ObjectiveCatalog:
    """Exact metadata lookup only: no implicit plugin loading or eligibility."""
    def __init__(self, cards):
        if type(cards) is not tuple or len(cards) > 1000:
            raise Invalid("invalid catalog")
        self._items = {}
        for card in cards:
            if type(card) is not ObjectiveCard:
                raise Invalid("invalid catalog card")
            key = (card.objective_id,card.revision)
            if key in self._items:
                raise Invalid("duplicate objective revision")
            self._items[key] = card

    def list(self, property=None):
        if property is not None and type(property) is not Property:
            raise Invalid("invalid property")
        return [self._items[key].public() for key in sorted(self._items)
                if property is None or self._items[key].property is property]

    def get(self, objective_id, revision):
        label(objective_id)
        label(revision)
        card = self._items.get((objective_id,revision))
        return None if card is None else card.public()
