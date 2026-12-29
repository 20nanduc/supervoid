"""I01 synthetic replay checks. No independent authority or application verdict."""
from ._mapping.contracts import _uuid4

UNKNOWN = "INCONCLUSIVE"


def replay_commits(events, *, execution, resource, decision, final_status, complete, marker):
    """Replay already correlated *commits*, never untrusted scalar or trigger-only claims.

    Caller must establish completeness, producer trust and transaction boundaries.
    This function can only corroborate a component result, never grant access.
    """
    if (complete is not True or type(marker) is not bool or type(events) is not list
            or len(events) > 1024 or type(resource) is not str or not resource
            or marker != bool(events) or decision not in ("allowed", "denied")):
        return UNKNOWN
    try:
        _uuid4(execution)
    except ValueError:
        return UNKNOWN
    current = "DRAFT"
    seen = set()
    for index, event in enumerate(events, 1):
        if (type(event) is not dict or set(event) != {"version","sequence","execution","resource",
                "transaction","before","after"} or type(event["version"]) is not int or event["version"] != 1
                or type(event["sequence"]) is not int or event["sequence"] != index
                or event["execution"] != execution or event["resource"] != resource
                or event["before"] != current or event["after"] not in ("DRAFT","REVIEWED")
                or event["after"] == current or type(event["transaction"]) is not str
                or not event["transaction"] or event["transaction"] in seen):
            return UNKNOWN
        current = event["after"]
        seen.add(event["transaction"])
    if current != final_status:
        return UNKNOWN
    if decision == "denied":
        return UNKNOWN if events else "PASS"
    return "FAIL" if events else UNKNOWN


def corroborate(observation, execution, resource):
    """Adapt the fixed single-transaction lab only. No upgrade of historical records."""
    try:
        facts, states, history = (observation[k] for k in ("facts","states","history"))
        if (type(history) is not dict or set(history) != {"schema_version","execution_id","resource",
                "producer","actor","decision","commit_marker","updates"}
                or type(history["schema_version"]) is not int or history["schema_version"] != 1
                or history["execution_id"] != execution or history["resource"] != resource
                or history["producer"] != "local-readback" or history["actor"] != "reporter"
                or history["decision"] != facts["boundary_decision"]
                or history["commit_marker"] is not facts["unauthorized_commit"]
                or states["before_status"] != "DRAFT"
                or not all(facts[k] is True for k in ("actor_is_reporting","target_matches",
                    "baseline_verified","request_exercised","boundary_attempted","observation_complete"))):
            return UNKNOWN
        updates = history["updates"]
        if (type(updates) is not list or len(updates)>1 or facts["state_unchanged"] is not (not updates)):
            return UNKNOWN
        commits = []
        if updates:
            entry, = updates
            if (type(entry) is not dict or type(entry.get("ordinal")) is not int or
                    entry != dict(ordinal=1,row=resource,before="DRAFT",after="REVIEWED")):
                return UNKNOWN
            commits.append(dict(version=1, sequence=1, execution=execution, resource=resource,
                                transaction=execution, before=entry["before"], after=entry["after"]))
        return replay_commits(commits, execution=execution, resource=resource, decision=history["decision"],
                              final_status=states["after_status"], complete=True, marker=history["commit_marker"])
    except (KeyError, TypeError, ValueError):
        return UNKNOWN
