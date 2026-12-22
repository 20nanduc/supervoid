"""Inert, pinned release loading. No fetch, execution or dynamic imports."""
from pathlib import Path, PurePosixPath, PureWindowsPath
from .codec import canonical, decode, digest, raw_digest, fail, setlike, MAX_BYTES, MAX_ITEMS
from .schema import MANIFEST, checked, snapshot, key, record_pin

KNOWLEDGE_KINDS={"source","technique","capability","expectation","objective","applicability","erp","arp","aem","relation"}

def safe_path(name):
    p=PurePosixPath(name)
    if ("\\" in name or ":" in name or p.is_absolute() or PureWindowsPath(name).is_absolute()
        or any(x in ("","..",".") for x in name.split("/")) or name!=p.as_posix()):
        fail("$.files.path")
    return name

def read_release(directory):
    """Explicit local read; reject symlinks and unexpected non-files."""
    root=Path(directory)
    if root.is_symlink() or not root.is_dir(): fail("$.release")
    files={}
    for p in root.rglob("*"):
        if p.is_symlink(): fail("$.release")
        if p.is_file():
            if p.stat().st_size>MAX_BYTES or len(files)>=MAX_ITEMS: fail("$.release")
            files[safe_path(p.relative_to(root).as_posix())]=p.read_bytes()
        elif not p.is_dir(): fail("$.release")
    if "manifest.json" not in files: fail("$.release")
    return files.pop("manifest.json"),files

def bundled_release():
    return read_release(Path(__file__).parent/"data")

def load_release(manifest_bytes, files, expected_digest):
    manifest=checked(MANIFEST,decode(manifest_bytes))
    if digest(manifest)!=expected_digest: fail("$.knowledge_digest")
    if type(files) is not dict: fail("$.files")
    paths=[safe_path(x["path"]) for x in manifest["files"]]
    if len(set(paths))!=len(paths) or len({x.casefold() for x in paths})!=len(paths) or set(paths)!=set(files): fail("$.files")
    records=[]
    for entry in manifest["files"]:
        name=entry["path"]; raw=files[name]
        if type(raw) is not bytes or len(raw)>MAX_BYTES or raw_digest(raw)!=entry["sha256"]: fail("$.files")
        if name.endswith(".json"):
            records+=snapshot(decode(raw),KNOWLEDGE_KINDS)["records"]
        elif not name.endswith(".md"): fail("$.files")
    rs=snapshot({"schema":1,"records":records},KNOWLEDGE_KINDS)["records"]
    if setlike([record_pin(r) for r in rs])!=manifest["records"]: fail("$.records")
    if any(r["kind"]=="relation" and r["data"]["type"]=="implements" for r in rs): fail("$.records")
    return manifest,rs

def refs_in(value):
    if type(value) is dict:
        if set(value)=={"kind","id","rev"}:
            yield value
        else:
            for x in value.values(): yield from refs_in(x)
    elif type(value) is list:
        for x in value: yield from refs_in(x)

def validate_graph(records, trust):
    index={key(r):r for r in records}
    if len(index)!=len(records): fail("$.records")
    active=[key(r)[:2] for r in records if r["state"]=="active"]
    if len(set(active))!=len(active): fail("$.records")
    for r in records:
        for ref in refs_in(r["data"]):
            # Qualification pin incompatibility is diagnosed by the candidate resolver.
            if key(ref) not in index and r["kind"]!="qualification": fail("$.reference")
        for p in r["provenance"]:
            if type(p) is dict:
                if key(p) not in index: fail("$.provenance")
            elif p not in trust["provenance_ids"]: fail("$.provenance")
    sources={key(x["source"]):x["sha256"] for x in trust["source_hashes"]}
    actual={key(r):r["data"]["sha256"] for r in records if r["kind"]=="source"}
    if len(sources)!=len(trust["source_hashes"]) or sources!=actual: fail("$.source_hashes")
    denied={key(r) for r in trust["denied"]}
    active_knowledge=[r for r in records if r["kind"] in KNOWLEDGE_KINDS and r["state"]=="active" and key(r) not in denied]
    # Definitions and graph edges required for the bounded one-objective release.
    defs={key(r):r for r in active_knowledge}
    for r in active_knowledge:
        if r["kind"]!="relation":
            for ref in refs_in(r["data"]):
                if key(ref) not in defs: fail("$.reference")
    objectives=[r for r in active_knowledge if r["kind"]=="objective"]
    if len(objectives)!=1: fail("$.objectives")
    o=objectives[0]; d=o["data"]; rule=defs[key(d["applicability"])]
    if rule["data"]["objective"]!=ref_of(o) or rule["data"]["expectation"]!=d["expectation"]: fail("$.applicability")
    rels=[r["data"] for r in active_knowledge if r["kind"]=="relation" and r["data"]["type"]!="implements"]
    for rel in rels:
        if key(rel["source"]) not in defs or key(rel["target"]) not in defs: fail("$.relation")
    signatures=[(x["type"],key(x["source"]),key(x["target"])) for x in rels]
    if len(set(signatures))!=len(signatures): fail("$.relation")
    motivates=[x for x in rels if x["type"]=="motivates" and x["target"]==ref_of(o)]
    primary=[x["source"] for x in motivates if x["mapping_role"]=="primary"]
    if primary!=[d["primary_technique"]] or defs[key(primary[0])]["data"]["classification"]!="technique": fail("$.primary")
    for x in motivates:
        t=defs[key(x["source"])]["data"]
        if (x["mapping_role"]=="risk")!=(t["classification"]=="risk"): fail("$.mapping_role")
        if ("documents",key(t["source"]),key(x["source"])) not in signatures: fail("$.documents")
    if {key(x["target"]) for x in rels if x["type"]=="tests" and x["source"]==ref_of(o)}!={key(d["expectation"])}: fail("$.tests")
    for x in rels:
        if x["type"]=="documents" and defs[key(x["target"])]["data"]["source"]!=x["source"]: fail("$.documents")
    aliases=[(defs[key(x["source"])]["data"]["external_id"],key(defs[key(x["source"])]["data"]["source"])) for x in motivates]
    if len(set(aliases))!=len(aliases): fail("$.aliases")
    requires={key(x["target"]) for x in rels if x["type"]=="requires" and x["source"]==ref_of(o)}
    if requires!={key(x) for x in rule["data"]["required_capabilities"]}: fail("$.requires")
    if defs[key(d["arp"])]["data"]["resource_type"]!=defs[key(d["expectation"])]["data"]["resource_type"]: fail("$.arp")
    for a in active_knowledge:
        if a["kind"]=="aem" and a["data"]!={"objective":ref_of(o),"erp":d["erp"],"arp":d["arp"],"status":"design_only"}: fail("$.aem")
    return index,o,rule,motivates

def ref_of(r):
    return {k:r[k] for k in ("kind","id","rev")}
