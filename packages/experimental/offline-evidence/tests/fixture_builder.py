"""Invented B2 parent fixture generator reused from exact pinned candidate tests."""
import copy
import uuid
from test_lifecycle import Fixture, tm
from test_records import specimen, seal
from supervoid_engine_runtime_offline import canonical
from supervoid_engine_evidence_offline import MODE,hash_bytes

DEFAULT={"actor_role":"reporter","request_exercised":True,"boundary_attempted":True,
         "boundary_decision":"allowed","observation_complete":True,"before_status":"DRAFT","after_status":"REVIEWED","committed":True}

def case(*,changes=None,scenario=True,quarantined=False,unknown=False,profile='grey-box',extra_fact=None,
         omit=None, bad_correlation=None, observation_origin=None, incomplete=False):
    f=Fixture(scenario=scenario,unknown=unknown)
    hand=f.records['handoff']; rec=f.records['receipt']; q=f.records['request']
    old_raw={label:seal(r) for label,r in f.records.items()}
    actor,row='synthetic-reporter','synthetic-row'
    vals=dict(DEFAULT)
    if changes: vals.update(changes)
    if vals['actor_role']=='editor': actor='synthetic-editor'
    if omit: vals.pop(omit,None)
    if quarantined:
        sr=f.records['srecovery']; original_digest=sr['record_digest']
        sr.update(state='quarantined',reason='RECOVERY_UNVERIFIED',destructive_cleanup_performed=False,evidence=[])
        new=seal(sr)
        f.raw[f.raw.index(old_raw['srecovery'])]=new
        for x in (hand,rec):
            x['recovery_receipt_digests']=[sr['record_digest'] if h==original_digest else h for h in x['recovery_receipt_digests']]
        p=f.records['sphys']; quar=specimen(f.defs['quarantine_record'],f.defs)
        quar.update(request_digest=q['record_digest'],lease_id=p['lease_id'],root=q['resource_root'],physical_resource_digest=p['record_digest'],execution_ref=p['execution_ref'],state='open',reason='RECOVERY_UNVERIFIED',previous_record_digest=None,recovery_receipt_digest=None,observed_at=tm(16))
        f.raw.append(seal(quar))
        term=f.records['terminal']; term.update(state='quarantined',reason='QUARANTINED')
        f.raw[f.raw.index(old_raw['terminal'])]=seal(term)
        rec.update(status='incomplete',recovery='quarantined',reason='RECOVERY_UNVERIFIED')
    if incomplete:
        hand['completeness']='partial'; rec.update(status='incomplete',reason='NATIVE_INCOMPLETE')
    refs=hand['evidence_refs']
    if extra_fact is not None:
        e=copy.deepcopy(refs[-1]); e.update(evidence_id='extra-evidence',sequence=2); refs.append(e)
    for e in refs:
        phase=e['execution_ref']['phase']
        facts={'baseline_verified':True} if phase=='baseline' else (extra_fact if e['evidence_id']=='extra-evidence' else vals)
        if phase=='assessment' and observation_origin: e['origin']=observation_origin
        p={"schema_version":1,"mode":MODE,"request_digest":q['record_digest'],"policy_digest":q['policy_digest'],
           "binding_digest":q['binding']['digest'],"actor_id":actor,"row_id":row,"facts":facts}
        p.update({k:e[k] for k in ('execution_ref','session_id','physical_resource_digest','resource_id','evidence_id','producer_id','sequence','observed_at')})
        if phase=='assessment' and bad_correlation: p.update(bad_correlation)
        raw=canonical(p); h=hash_bytes(raw); f.payloads[h]=raw; f.pins.add(h)
        e.update(payload_sha256=h,bytes=len(raw))
    f.raw[f.raw.index(old_raw['handoff'])]=seal(hand)
    rec['handoff_digest']=hand['record_digest']; f.raw[f.raw.index(old_raw['receipt'])]=seal(rec)
    return {"schema_version":1,"mode":MODE,"presentation_profile":profile,"expected_actor_id":actor,"expected_row_id":row,
            "records":[r.decode() for r in f.raw],"payloads":{h:b.hex() for h,b in f.payloads.items()},
            "fixture_pins":sorted(f.pins),"approval_pins":sorted(f.approvals),"authority_pins":sorted(f.authorities)}
