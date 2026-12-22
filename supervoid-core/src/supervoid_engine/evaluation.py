"""Evidence qualification and specialist verdict reconciliation."""
from dataclasses import asdict
from .contracts import Evaluation, Guidance, Verdict

def evaluate(unit,ctx,scenario,evidence):
    values={}
    for e in evidence:
        values.setdefault(e.kind,set()).add((type(e.value).__name__,e.value))
    if not ctx.objective.required_evidence <= values.keys() or any(len(v)>1 for v in values.values()):
        return Evaluation(Verdict.INCONCLUSIVE,"Required evidence missing or contradictory")
    result=unit.evaluate(ctx,scenario,evidence)
    if not isinstance(result,Evaluation) or not isinstance(result.verdict,Verdict):
        raise ValueError("Invalid evaluation")
    if result.verdict!=Verdict.INCONCLUSIVE and (not ctx.objective.required_evidence<=result.evidence_kinds or not result.evidence_kinds<=values.keys()):
        return Evaluation(Verdict.INCONCLUSIVE,"Evaluation evidence references incomplete")
    if result.verdict==Verdict.FAIL and (not isinstance(result.guidance,Guidance) or not all(type(v) is str and v.strip() and len(v)<=2048 for v in asdict(result.guidance).values()) or result.guidance.root_cause_status not in ("confirmed","suspected","unknown")):
        return Evaluation(Verdict.INCONCLUSIVE,"Finding guidance incomplete")
    if len(result.rationale)>2048 or any(v is not None and
            (type(v) is not str or not v.strip() or len(v)>128)
            for v in (result.severity,result.confidence,result.classification)):
        return Evaluation(Verdict.INCONCLUSIVE,"Invalid evaluation metadata")
    if result.guidance is not None and (not isinstance(result.guidance,Guidance) or
          not all(type(v) is str and v.strip() and len(v)<=2048 for v in asdict(result.guidance).values())
          or result.guidance.root_cause_status not in ("confirmed","suspected","unknown")):
        return Evaluation(Verdict.INCONCLUSIVE,"Invalid guidance metadata")
    return result
