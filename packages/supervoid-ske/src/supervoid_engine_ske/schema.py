"""Closed wire contracts, normalized without mutating caller data."""
import re
from datetime import datetime
from .codec import canonical, decode, fail, setlike, digest

KINDS = "source technique capability expectation objective applicability erp arp aem sau qualification relation fact binding".split()
STATES = ("proposed", "active", "retired", "revoked")
ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}\Z")
SHA_RE = re.compile(r"[0-9a-f]{64}\Z")
UTC_RE = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z\Z", re.ASCII)
CORE_HASH = "1e7c2da0410a0482f70119ce2c7fd01e9e1cd6866c60a8584abe2c0ceebd8e2a"

def enum(*values): return ("enum", values)
def array(spec, *, ordered=False, nonempty=False): return ("array", spec, ordered, nonempty)
def ref(kind=None): return ("ref", kind)
def pin(kind=None): return ("pin", kind)
def obj(**fields): return fields

SCOPE = obj(app_id="id", app_digest="sha", config_digest="sha", environment_digest="sha", actor_role="id", resource_id="id", action="id")
REF = obj(kind=enum(*KINDS), id="id", rev="pos")
PIN = obj(ref=REF, digest="sha")
PROFILE = enum("grey-box")
INTERVAL = dict(valid_from="utc", valid_to="utc")
FIELDS = {
    "source": {"publisher":"str","edition":"str","repository":"str","commit":"str","path":"str","sha256":"sha","license_ref?":ref("source")},
    "technique": obj(source=ref("source"), external_id="id", title="str", classification=enum("technique","risk")),
    "capability": obj(description="str", criteria="str"),
    "expectation": obj(subject_role="id", action="id", resource_type="id", property="str"),
    "objective": obj(title="str", expectation=ref("expectation"), primary_technique=ref("technique"), applicability=ref("applicability"), erp=ref("erp"), arp=ref("arp"), profiles=array(PROFILE,nonempty=True), mitigation="str"),
    "applicability": obj(objective=ref("objective"), required_capabilities=array(ref("capability"),nonempty=True), expectation=ref("expectation")),
    "erp": obj(required_kinds=array({"name":"id","type":enum("bool","int","str"),"allowed_strings?":array("str",nonempty=True)},nonempty=True), ruleset_id="id"),
    "arp": obj(resource_type="id", restrictions=array("str"), lifecycle=array("str",ordered=True,nonempty=True)),
    "aem": obj(objective=ref("objective"), erp=ref("erp"), arp=ref("arp"), status=enum("design_only")),
    "sau": obj(extension_id="id", unit_version="str", distribution_name="id", distribution_version="str", wheel_digest="sha", publisher_id="id", entry_group="id", entry_name="id", entry_value="str", api_revision="pos", objectives=array(ref("objective"),nonempty=True), projected_objective_digest="sha", profile=PROFILE, adapter_id="id", adapter_version="str", environment_digest="sha", erp=ref("erp"), arp=ref("arp")),
    "qualification": obj(objective=pin("objective"), sau=pin("sau"),engine_digest="sha",api_revision="pos",knowledge_digest="sha",rule=pin("applicability"),erp=pin("erp"),arp=pin("arp"),profile=PROFILE,adapter_id="id",adapter_version="str",environment_digest="sha",scope=SCOPE,model_config_digest="sha",experiment_id="id",evidence_digest="sha",maturity=enum("L3","L4","L5"),outcome=enum("pass","fail"),limits=array("str"),**INTERVAL),
    "relation": {"type":enum("documents","motivates","tests","requires","implements"),"source":REF,"target":REF,"rationale":"str","mapping_role?":enum("primary","mechanism","risk")},
    "fact": obj(capability=ref("capability"),scope=SCOPE,state=enum("present","absent","unknown"),provenance_type=enum("declared","observed","inferred"),producer_id="id",observation_id="id",complete="bool",observed_at="utc",**INTERVAL),
    "binding": obj(expectation=ref("expectation"),scope=SCOPE,statement="str",approver_id="id",approval_id="id",disposition=enum("approved","rejected","excluded"),**INTERVAL)
}
PINS = dict(rule_digest="sha", fact_snapshot_digest="sha",binding_snapshot_digest="sha",descriptor_snapshot_digest="sha",qualification_snapshot_digest="sha",engine_digest="sha",api_revision="pos",profile=PROFILE,adapter_id="id",adapter_version="str",model_config_digest="sha")
SELECTOR = {"value":"id","source?":ref("source")}
REQUEST = dict(schema="one",knowledge_digest="sha",inventory_digest="sha",scope=SCOPE,selected=array(SELECTOR),as_of="utc",mode=enum("P02_FIXTURE"),**PINS, **{"requested_unit?":ref("sau")})
TRUST = obj(schema="one",mode=enum("P02_FIXTURE"),knowledge_digest="sha",source_hashes=array(obj(source=ref("source"),sha256="sha")),provenance_ids=array("id"),approvals=array(obj(role=enum("fact_producer","expectation_owner","publisher","qualification_authority"),principal_id="id",record=PIN)),inventory_digest="sha",scope=SCOPE,current_pins=PINS,denied=array(REF))
ENTRY = {k:FIELDS["sau"][k] for k in ("distribution_name","distribution_version","wheel_digest","publisher_id","entry_group","entry_name","entry_value","environment_digest")}
INVENTORY = obj(schema="one",entries=array(ENTRY))
MANIFEST = obj(schema="one",release_id="id",revision="pos",files=array(obj(path="str",sha256="sha"),nonempty=True),records=array(PIN,nonempty=True))

def normalize(spec, v, path="$"):
    if isinstance(spec, dict):
        if type(v) is not dict: fail(path)
        allowed={k.rstrip("?") for k in spec}
        required={k for k in spec if not k.endswith("?")}
        if not required <= v.keys() <= allowed: fail(path)
        return {k:normalize(spec.get(k,spec.get(k+"?")),x,path+"."+k) for k,x in v.items()}
    if type(spec) is tuple:
        op=spec[0]
        if op=="enum":
            if type(v) is not str or v not in spec[1]: fail(path)
        elif op=="array":
            if type(v) is not list or (spec[3] and not v): fail(path)
            values=[normalize(spec[1],x,path+"[]") for x in v]
            return values if spec[2] else setlike(values)
        elif op in ("ref","pin"):
            v=normalize(REF if op=="ref" else PIN,v,path)
            if spec[1] and (v if op=="ref" else v["ref"])["kind"]!=spec[1]: fail(path)
        return v
    if spec=="bool":
        if type(v) is not bool: fail(path)
    elif spec in ("pos","one"):
        if type(v) is not int or v<1 or (spec=="one" and v!=1): fail(path)
    else:
        if type(v) is not str or not v: fail(path)
        if spec=="id" and not ID_RE.fullmatch(v): fail(path)
        if spec=="sha" and not SHA_RE.fullmatch(v): fail(path)
        if spec=="utc":
            if not UTC_RE.fullmatch(v): fail(path)
            try: datetime.strptime(v,"%Y-%m-%dT%H:%M:%SZ")
            except ValueError: fail(path)
    return v

def checked(spec, value):
    return normalize(spec,decode(canonical(value)))

def record(value):
    value=decode(canonical(value))
    if type(value) is not dict or value.get("kind") not in KINDS: fail("$.kind")
    kind=value["kind"]
    if set(value)!={"kind","id","rev","schema","state","provenance","data"}: fail()
    r=normalize(obj(kind=enum(*KINDS), id="id",rev="pos",schema="one",state=enum(*STATES),data=FIELDS[kind],provenance=array("str")), {**value,"provenance":[]})
    prov=value["provenance"]
    if type(prov) is not list or not prov: fail("$.provenance")
    r["provenance"]=setlike([normalize(REF,p) if type(p) is dict else normalize("id",p) for p in prov])
    d=r["data"]
    if "valid_from" in d and d["valid_from"]>=d["valid_to"]: fail("$.data.valid_to")
    if kind=="erp":
        if len({x["name"] for x in d["required_kinds"]})!=len(d["required_kinds"]): fail("$.data.required_kinds")
        if any(("allowed_strings" in x)!=(x["type"]=="str") for x in d["required_kinds"]): fail("$.data.required_kinds")
    if kind=="relation":
        pairs={"documents":("source","technique"),"motivates":("technique","objective"),"tests":("objective","expectation"),"requires":("objective","capability"),"implements":("sau","objective")}
        if (d["source"]["kind"],d["target"]["kind"])!=pairs[d["type"]] or ("mapping_role" in d)!=(d["type"]=="motivates"): fail("$.data")
    return r

def reference(r): return {k:r[k] for k in ("kind","id","rev")}
def key(r): return (r["kind"],r["id"],r["rev"])
def record_pin(r): return {"ref":reference(r),"digest":digest(r)}
def snapshot(value, allowed):
    value=decode(canonical(value))
    if type(value) is not dict or set(value)!={"schema","records"} or type(value["schema"]) is not int or value["schema"]!=1 or type(value["records"]) is not list: fail()
    rs=[record(r) for r in value["records"]]
    if any(r["kind"] not in allowed for r in rs): fail("$.records")
    keys=[key(r) for r in rs]
    active=[k[:2] for k,r in zip(keys,rs) if r["state"]=="active"]
    if len(set(keys))!=len(keys) or len(set(active))!=len(active): fail("$.records")
    return {"schema":1,"records":setlike(rs)}

def distribution_name(name):
    return re.sub(r"[-_.]+","-",name).lower()

def inventory(value):
    v=checked(INVENTORY,value)
    for e in v["entries"]: e["distribution_name"]=distribution_name(e["distribution_name"])
    names=[e["distribution_name"] for e in v["entries"]]
    identities=[(e["entry_group"],e["entry_name"]) for e in v["entries"]]
    if len(set(names))!=len(names) or len(set(identities))!=len(identities): fail("$.entries")
    v["entries"]=setlike(v["entries"])
    return v
