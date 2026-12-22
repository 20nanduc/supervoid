"""Loss-aware external projection; constructors do not grant execution authority."""
from .codec import digest, fail
from .schema import key, record_pin, CORE_HASH

def objective_data(index, objective, rule, motivates):
    d=objective["data"]
    t=index[key(d["primary_technique"])]["data"]
    source=index[key(t["source"])]["data"]
    erp=index[key(d["erp"])]["data"]["required_kinds"]
    return {
        "id":objective["id"],"technique":t["external_id"],
        "source_url":source["repository"].split("/tree/")[0].rstrip("/")+"/blob/"+source["commit"]+"/"+source["path"],
        "source_version":source["edition"],"title":d["title"],
        "capabilities":sorted(x["id"] for x in rule["data"]["required_capabilities"]),
        "required_evidence":sorted(x["name"] for x in erp),"expectation_id":d["expectation"]["id"],
        "mitigation":d["mitigation"],"profiles":d["profiles"],
        "risk_mappings":sorted({index[key(x["source"])]["data"]["external_id"] for x in motivates if x["mapping_role"]=="risk"}),
        "evidence_types":{x["name"]:x["type"] for x in erp},
        "evidence_string_values":{x["name"]:x["allowed_strings"] for x in erp if "allowed_strings" in x}
    }

def build_projection(objective, bound, facts, envelope):
    if envelope["objectives"][0]["applicability"]!="applicable" or not envelope["objectives"][0]["selected"] or len(bound)!=1:
        fail("$.projection")
    b=bound[0]; p=record_pin(b)
    return {"objective":objective,"expectation":{"id":objective["expectation_id"],
                "source":f"binding:{b['id']}:{b['rev']}:{p['digest']}","statement":b["data"]["statement"]},
            "capabilities":objective["capabilities"],"external_resolution_digest":digest(envelope),
            "binding_pin":p,"fact_pins":sorted([record_pin(r) for r in facts],key=lambda x:(x["ref"]["kind"],x["ref"]["id"],x["ref"]["rev"])),
            "limitations":["Synthetic fixture projection; core capability strings are declared, external provenance retained.","No execution authority or verdict."]}

def core_objects(projection, wheel_path):
    """Explicit call only. Verify wheel and installed package bytes before import."""
    from pathlib import Path
    from zipfile import ZipFile
    from importlib.metadata import distribution
    from importlib.util import find_spec
    import sys
    import json
    from .codec import raw_digest
    if any(n=="supervoid_engine" or n.startswith("supervoid_engine.") for n in sys.modules): fail("$.core_already_loaded")
    w=Path(wheel_path)
    if raw_digest(w.read_bytes())!=CORE_HASH: fail("$.core_wheel")
    dist=distribution("supervoid-engine")
    if dist.version!="1.0.0": fail("$.core_version")
    direct=json.loads(dist.read_text("direct_url.json") or "{}")
    if direct.get("archive_info",{}).get("hashes",{}).get("sha256")!=CORE_HASH: fail("$.core_provenance")
    with ZipFile(w) as z:
        names=[n for n in z.namelist() if n.startswith("supervoid_engine/") and n.endswith(".py")]
        root=Path(dist.locate_file("supervoid_engine")).resolve()
        if len(names)!=20 or {p.relative_to(root.parent).as_posix() for p in root.rglob("*.py")}!=set(names): fail("$.core_files")
        for n in names:
            if Path(dist.locate_file(n)).read_bytes()!=z.read(n): fail("$.core_files")
        for suffix in ("METADATA","WHEEL","entry_points.txt","top_level.txt"):
            name=f"supervoid_engine-1.0.0.dist-info/{suffix}"
            if Path(dist.locate_file(name)).read_bytes()!=z.read(name): fail("$.core_metadata")
        spec=find_spec("supervoid_engine")
        if spec is None or Path(spec.origin).resolve()!=root/"__init__.py": fail("$.core_import")
    from supervoid_engine import Objective, Expectation, Profile, API_VERSION, CONTRACT_REVISION
    if (API_VERSION,CONTRACT_REVISION)!=(1,6): fail("$.core_contract")
    o=dict(projection["objective"])
    for k in ("capabilities","required_evidence"): o[k]=frozenset(o[k])
    o["profiles"]=frozenset(Profile(x) for x in o["profiles"])
    o["risk_mappings"]=tuple(o["risk_mappings"])
    o["evidence_string_values"]={k:frozenset(v) for k,v in o["evidence_string_values"].items()}
    return Objective(**o),Expectation(**projection["expectation"])
