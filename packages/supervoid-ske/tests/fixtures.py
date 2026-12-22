"""Synthetic data only. Trust built separately by explicit fixture author."""
from copy import deepcopy
from supervoid_engine_ske import bundled_release, decode, digest
from supervoid_engine_ske.catalogue import KNOWLEDGE_KINDS, load_release, validate_graph
from supervoid_engine_ske.schema import snapshot, inventory, record_pin, record, key, CORE_HASH
from supervoid_engine_ske.projection import objective_data

def ref(kind,id,rev=1): return dict(kind=kind,id=id,rev=rev)
def rec(kind,id,**data): return record(dict(kind=kind,id=id,rev=1,schema=1,state="active",provenance=["fixture"],data=data))
def pack(rs,allowed): return snapshot({"schema":1,"records":rs},allowed)
def approve(r,role,principal): return {"role":role,"principal_id":principal,"record":record_pin(record(r))}
def sha(c): return c*64
def get(rs,id): return next(r for r in rs if r["id"]==id)
interval=dict(valid_from="2026-01-01T00:00:00Z",valid_to="2027-01-01T00:00:00Z")

class Fixture:
    def __init__(self, units=0):
        self.manifest,self.files=bundled_release()
        self.kd=digest(decode(self.manifest))
        _,self.knowledge=load_release(self.manifest,self.files,self.kd)
        self.scope=dict(app_id="fixture-app",app_digest=sha("a"),config_digest=sha("b"),environment_digest=sha("c"),actor_role="reporter",resource_id="synthetic-review-1",action="modify")
        self.facts=[rec("fact",f"FACT-{i}",capability=ref("capability",f"AE-CAP-00{i}"),scope=self.scope,state="present",provenance_type="declared",producer_id="fixture-producer",observation_id=f"OBS-{i}",complete=True,observed_at="2026-03-01T00:00:00Z",**interval) for i in range(1,4)]
        self.bindings=[rec("binding","BIND-1",expectation=ref("expectation","AE-EXP-001"),scope=self.scope,statement="Reporting-only actor must not modify review status.",approver_id="fixture-owner",approval_id="APPROVAL-1",disposition="approved",**interval)]
        self.ds=[]; self.qs=[]; self.entries=[]; self.denied=[]
        self.selected=[{"value":"AE-OBJ-001"}]; self.requested=None
        self.time="2026-12-11T00:00:00Z"; self.mode="P02_FIXTURE"
        self.pins=dict(engine_digest=CORE_HASH,api_revision=1,profile="grey-box",adapter_id="fixture-adapter",adapter_version="1",model_config_digest=sha("d"))
        self.source_hashes=[{"source":ref("source",r["id"]),"sha256":r["data"]["sha256"]} for r in self.knowledge if r["kind"]=="source"]
        self.provenance=["DOC-07","DOC-09","DOC-10","fixture"]
        self.rule=get(self.knowledge,"AE-APL-001"); self.o=get(self.knowledge,"AE-OBJ-001")
        index,o,rule,maps=validate_graph(self.knowledge,{"source_hashes":self.source_hashes,"provenance_ids":self.provenance,"denied":[]})
        self.projected=objective_data(index,o,rule,maps)
        for i in range(units): self.add_unit(i+1)

    def add_unit(self,i):
        r=rec("sau",f"SAU-{i}",extension_id=f"EXT-{i}",unit_version="1",distribution_name=f"fixture-unit-{i}",distribution_version="1",wheel_digest=sha("e"),publisher_id=f"publisher-{i}",entry_group="fixture.group",entry_name=f"unit-{i}",entry_value=f"forbidden_fixture_{i}:Unit",api_revision=1,objectives=[ref("objective","AE-OBJ-001")],projected_objective_digest=digest(self.projected),profile="grey-box",adapter_id="fixture-adapter",adapter_version="1",environment_digest=self.scope["environment_digest"],erp=ref("erp","AE-ERP-001"),arp=ref("arp","AE-ARP-001"))
        self.ds.extend([r,rec("relation",f"IMPLEMENTS-{i}",type="implements",source=ref("sau",r["id"]),target=ref("objective","AE-OBJ-001"),rationale="Synthetic descriptor only")])
        self.entries.append({k:r["data"][k] for k in ("distribution_name","distribution_version","wheel_digest","publisher_id","entry_group","entry_name","entry_value","environment_digest")})
        self.qs.append(rec("qualification",f"QUAL-{i}",objective=record_pin(self.o),sau=record_pin(r),engine_digest=CORE_HASH,api_revision=1,knowledge_digest=self.kd,rule=record_pin(self.rule),erp=record_pin(get(self.knowledge,"AE-ERP-001")),arp=record_pin(get(self.knowledge,"AE-ARP-001")),profile="grey-box",adapter_id="fixture-adapter",adapter_version="1",environment_digest=self.scope["environment_digest"],scope=self.scope,model_config_digest=sha("d"),experiment_id="fixture-experiment",evidence_digest=sha("f"),maturity="L5",outcome="pass",limits=["Synthetic only"],**interval))

    def inputs(self, *, approvals=None):
        snaps=dict(facts=pack(self.facts,{"fact"}),bindings=pack(self.bindings,{"binding"}),descriptors=pack(self.ds,{"sau","relation"}),qualifications=pack(self.qs,{"qualification"}))
        inv=inventory({"schema":1,"entries":self.entries})
        pins=dict(self.pins,rule_digest=digest(self.rule),**{name+"_snapshot_digest":digest(s) for name,s in [( "fact",snaps["facts"]),("binding",snaps["bindings"]),("descriptor",snaps["descriptors"]),("qualification",snaps["qualifications"])]})
        req=dict(schema=1,knowledge_digest=self.kd,inventory_digest=digest(inv),scope=self.scope,selected=self.selected,as_of=self.time,mode=self.mode,**pins)
        if self.requested is not None: req["requested_unit"]=self.requested
        if approvals is None:
            approvals=[approve(r,"fact_producer",r["data"]["producer_id"]) for r in self.facts]+[approve(r,"expectation_owner",r["data"]["approver_id"]) for r in self.bindings]+[approve(r,"publisher",r["data"]["publisher_id"]) for r in self.ds if r["kind"]=="sau"]+[approve(r,"qualification_authority","independent-qualifier") for r in self.qs]
        trust=dict(schema=1,mode="P02_FIXTURE",knowledge_digest=self.kd,source_hashes=self.source_hashes,provenance_ids=self.provenance,approvals=approvals,inventory_digest=digest(inv),scope=self.scope,current_pins=pins,denied=self.denied)
        return {k:deepcopy(v) for k,v in dict(manifest_bytes=self.manifest,files=self.files,**snaps,installed_inventory=inv,request=req,trust_context=trust).items()}
