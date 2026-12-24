"""Offline Python source syntax preview; this does not import or run the agent."""
import argparse
from dataclasses import asdict
import json
from pathlib import Path
import stat
import sys

if not sys.flags.isolated or not sys.dont_write_bytecode:
    print("REFUSED: source inspection unavailable",file=sys.stderr)
    raise SystemExit(2)

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "packages" / "experimental" / "assessment_contract"))
from python_static_intake import MAX_SOURCE, inspect_callable, inspect_typed_state
from input_name_suggestions import MAX_RULE_BYTES, read_rule_spec, suggest_name_hints
from input_schema_mapping import read_input_shape


def read_bounded(path, suffix, maximum):
    path = Path(path).absolute()
    if path.suffix.lower() != suffix:
        raise ValueError("unexpected file type")
    for item in (path, *path.parents):
        if item.is_symlink() or getattr(item, "is_junction", lambda: False)():
            raise ValueError("linked source refused")
    if not stat.S_ISREG(path.stat().st_mode):
        raise ValueError("regular source required")
    with path.open("rb") as handle:
        source = handle.read(maximum + 1)
    if not 1 <= len(source) <= maximum:
        raise ValueError("source size")
    return source


def public_view(result):
    return {"symbol":result.symbol,"category":result.category,
            "fields":[asdict(field) for field in result.fields],
            "unknowns":list(result.unknowns),"runtime_verified":False}


def main():
    if not sys.flags.isolated or not sys.dont_write_bytecode:
        raise ValueError("use isolated Python without bytecode")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source",type=Path,required=True)
    parser.add_argument("--entrypoint",required=True)
    parser.add_argument("--state-class")
    parser.add_argument("--rules",type=Path,help="optional unverified suggestion vocabulary JSON")
    options = parser.parse_args()
    source = read_bounded(options.source,".py",MAX_SOURCE)
    function = inspect_callable(source,options.entrypoint)
    state = None if options.state_class is None else public_view(inspect_typed_state(source,options.state_class))
    result = {"mode":"static-syntax-only", "source_digest":function.source_digest,
              "callable":public_view(function), "state":state,
              "raw_source_included":False, "default_values_included":False,
              "runtime_verified":False, "execution_authorized":False}
    if options.rules is not None:
        spec = read_rule_spec(read_bounded(options.rules,".json",MAX_RULE_BYTES))
        suggestions = suggest_name_hints(read_input_shape(function.schema_json),spec.needs,spec.rules)
        result["name_suggestions"] = {"rules_version":spec.rules.version, "rules_source":spec.rules.source,
            "rules_digest":suggestions.rules_digest,
            "hints":[asdict(hint) for hint in suggestions.hints],
            "ambiguous":[asdict(item) for item in suggestions.ambiguous],
            "rules_authenticated":False, "verified":False, "execution_authorized":False}
    print(json.dumps(result,ensure_ascii=True,indent=2,allow_nan=False))


if __name__ == "__main__":
    try:
        main()
    except (OSError,ValueError,TypeError,RecursionError):
        print("REFUSED: source inspection unavailable",file=sys.stderr)
        raise SystemExit(2) from None
