"""Coverage is not a security score; unknown and restricted remain visible."""
from .contracts import Coverage

def summarize(records,selectors,objectives):
    counts={c.value:sum(r["coverage"]==c.value for r in records) for c in Coverage}
    objective_records=[r for r in records if "objective" in r]
    assessed=sum(r["coverage"]=="assessed" for r in objective_records)
    return dict(selected_selectors=list(selectors), resolved_objectives=len(objectives),
                unresolved_selectors=sum("objective" not in r for r in records),
                assessed_objectives=assessed, denominator=len(objectives),
                denominator_basis="resolved selected objectives; unresolved selectors separately counted",
                coverage_fraction=assessed/len(objectives) if objectives else None,
                counts=counts)
