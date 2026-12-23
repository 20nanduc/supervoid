"""Independent catalogue, objective resolution and provenance-aware reconnaissance."""
from importlib.metadata import entry_points
from .contracts import API_VERSION, Fact, Objective

class KnowledgeEngine:
    def __init__(self, objectives=()):
        self._objectives = {}
        for objective in objectives:
            self.register(objective)

    def register(self, objective):
        if not isinstance(objective, Objective) or not all(
            (objective.id, objective.technique, objective.source_url,
             objective.source_version, objective.title, objective.required_evidence,
             objective.expectation_id, objective.mitigation)):
            raise ValueError("Incomplete objective knowledge")
        if objective.id in self._objectives:
            raise ValueError("Duplicate objective")
        self._objectives[objective.id] = objective

    def get(self, objective_id):
        return self._objectives[objective_id]

    def resolve(self, selector):
        return tuple(o for o in self._objectives.values()
                     if selector in (o.id, o.technique, *o.risk_mappings))

class Registry:
    def __init__(self, units=(), *, knowledge=None, discover=False):
        self.knowledge = KnowledgeEngine(knowledge._objectives.values() if knowledge else ())
        self._units = {}
        self._owners = {}
        if discover:
            units = (*units, *(ep.load()() for ep in entry_points(group="supervoid_engine.units")))
        for unit in units:
            self.register(unit)

    @classmethod
    def from_installed(cls, *names):
        """Load only explicitly trusted installed entry-point names."""
        if not names or any(type(n) is not str or not n.strip() for n in names) or len(set(names))!=len(names):
            raise ValueError("Select unique installed entry-point names")
        entries=tuple(entry_points(group="supervoid_engine.units"))
        selected=[]
        for name in names:
            matches=[ep for ep in entries if ep.name==name]
            if len(matches)!=1:
                raise ValueError("Missing or ambiguous installed assessment entry point")
            selected.append(matches[0])
        return cls(ep.load()() for ep in selected)

    def register(self, unit):
        if unit.api_version != API_VERSION or not unit.unit_id or not unit.version:
            raise ValueError("Incompatible assessment unit")
        if unit.unit_id in self._units:
            raise ValueError("Duplicate assessment unit")
        trial = KnowledgeEngine(self.knowledge._objectives.values())
        # Prefer external canonical catalogue + objective IDs. A packaged module
        # may carry a catalogue fragment; conflicting definitions are rejected.
        for objective in getattr(unit,"objectives",()):
            if objective.id in trial._objectives:
                if trial.get(objective.id) != objective:
                    raise ValueError("Conflicting objective definitions")
            else:
                trial.register(objective)
        ids = tuple(getattr(unit,"objective_ids",tuple(o.id for o in getattr(unit,"objectives",()))))
        if not ids or len(set(ids))!=len(ids) or any(i in self._owners for i in ids):
            raise ValueError("Duplicate or empty objective ownership")
        if any(i not in trial._objectives for i in ids):
            raise ValueError("Unknown objective mapping")
        self.knowledge = trial
        self._units[unit.unit_id] = unit
        for objective_id in ids:
            self._owners[objective_id] = unit

    def owner(self, objective):
        return self._owners.get(objective.id)

class TargetWorkflowModel:
    def __init__(self, capabilities=()):
        self._facts = [Fact(x, "declared", "developer") for x in sorted(set(capabilities))]
        self._traces = []
        self._baseline = []
    @property
    def facts(self):
        return tuple(self._facts)
    @property
    def capabilities(self):
        return frozenset(f.capability for f in self._facts if f.provenance in ("declared", "observed"))
    def observe(self, capability, source):
        fact = Fact(capability, "observed", source)
        if fact not in self._facts:
            self._facts.append(fact)


    def infer(self, capability, source):
        fact = Fact(capability, "inferred", source)
        if fact not in self._facts:
            self._facts.append(fact)

    def unknown(self, capability, source):
        if capability not in self.capabilities:
            fact = Fact(capability, "unknown", source)
            if fact not in self._facts:
                self._facts.append(fact)

    def ingest(self, result):
        # An incomplete or truncated trace is still a partial observation, not
        # proof of a complete workflow path, tool effect or application policy.
        trace = {"execution_id": result.execution.execution_id,
                 "phase": result.execution.phase.value,
                 "status": result.status.value,
                 "truncated": any(e.kind == "observation.truncated" for e in result.events),
                 "nodes": []}
        for event in result.events:
            if event.kind == "node.started" and event.component_id:
                trace["nodes"].append({"component_id": event.component_id,
                                       "event_id": event.event_id, "task_id": event.task_id,
                                       "parent_task_id": event.parent_task_id})
            if event.kind not in ("execution.finalized", "observation.truncated"):
                source = "runtime:" + event.event_id
                self.observe(event.kind, source)
                if event.kind == "node.started" and event.component_id:
                    self.observe("node:" + event.component_id, source)
        self._traces.append(trace)

    def baseline_observation(self, observation):
        self._baseline.append(dict(observation))
        # The fact means only that the classified kind was observed.
        self.observe("baseline.evidence:" + observation["kind"],
                     "state-adapter:" + observation["observation_id"])

    def reconnaissance(self):
        from copy import deepcopy
        return {
            "traces": deepcopy(self._traces),
            "baseline_observations": deepcopy(self._baseline),
            "topology_complete": False,
            "limitations": [
                "Node callback order is an observed trace, not a causal edge or complete topology",
                "Unobserved capabilities and paths remain unknown; no expectation inferred",
                "Baseline readback retains classified kind and correlation only, never values",
            ],
        }
