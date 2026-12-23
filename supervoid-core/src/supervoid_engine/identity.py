"""Owner-declared non-secret structural fingerprints; never hash raw runtime inputs."""
from dataclasses import dataclass, replace
from hashlib import sha256
import json
from .runtime import safe_label

@dataclass(frozen=True)
class FingerprintScope:
    workflow: tuple[str, ...]
    configuration: tuple[str, ...]
    def __post_init__(self):
        for name in ("workflow","configuration"):
            raw=getattr(self,name)
            if isinstance(raw,str):
                raise ValueError("Sequence of approved public labels required")
            values=tuple(raw)
            if not values or len(values)>256 or not all(safe_label(v) for v in values):
                raise ValueError("Bounded approved public labels required")
            object.__setattr__(self,name,values)
    def metadata(self):
        return {"scheme":"atlas-scope-v1","algorithm":"sha256","scope":"owner-declared-public-structure-and-config-labels",
                "complete":False,"workflow_label_count":len(self.workflow),"configuration_label_count":len(self.configuration)}
    def bind(self, identity):
        def digest(domain, labels):
            return sha256(json.dumps(["atlas-scope-v1",domain,labels],
                                     separators=(",",":")).encode()).hexdigest()
        w,c=digest("workflow",self.workflow),digest("configuration",self.configuration)
        if identity.workflow_fingerprint not in ("",w) or identity.configuration_fingerprint not in ("",c):
            raise ValueError("Conflicting identity fingerprints")
        return replace(identity,workflow_fingerprint=w,configuration_fingerprint=c)

def comparison(current, previous, current_scope=None, previous_scope=None):
    fields=("workflow_fingerprint","configuration_fingerprint")
    if not isinstance(current_scope,dict) or not isinstance(previous_scope,dict) or any(
        current_scope.get(k)!=previous_scope.get(k) for k in ("scheme","algorithm","scope")):
        return "incomparable"
    if any(not current.get(k) or not previous.get(k) for k in fields):
        return "incomparable"
    return "same-declared-scope" if all(current[k]==previous[k] for k in fields) else "changed"
