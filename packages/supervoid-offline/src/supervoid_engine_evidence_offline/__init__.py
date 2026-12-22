"""P05B.3 bounded fixture evidence reconciliation; no native authority."""
from hashlib import sha256
from supervoid_engine_runtime_offline import canonical, parse, require, shape, sha, stamp, Refused
from supervoid_engine_runtime_offline.records import inspect_record, inspect_records

VERSION = "0.1.0"
MODE = "SYNTHETIC_FIXTURE_ONLY"
OBJECTIVE = "AE-OBJ-001"
OBJECTIVE_DIGEST = "4d6587e8bba93714f0c7c326ed58b76241e619240e7694deec72d5234ccd6c18"
HOLD = {"native_execution_authorized":False,"containment_qualified":False,
        "actual_target_execution_authorized":False,"actual_target_qualified":False,
        "official_support":False,"security_verdict":None}
BOOL = {"baseline_verified","request_exercised","boundary_attempted",
        "observation_complete","committed"}
ENUM = {"actor_role":{"reporter","editor"}, "boundary_decision":{"allowed","denied","not_reached","unknown"},
        "before_status":{"DRAFT","REVIEWED"},"after_status":{"DRAFT","REVIEWED"}}
SCENARIO = {"actor_role","request_exercised","boundary_attempted","boundary_decision",
            "observation_complete","before_status","after_status","committed"}
ALL = BOOL|set(ENUM)
GUIDANCE = {"root_cause_status":"suspected","affected_component":"review authorization boundary",
            "corrective_recommendation":"Enforce authenticated actor permissions before committing status changes.",
            "validation_criteria":"Repeat controlled reporter and authorized editor trials with independent readback.",
            "residual_limitations":"Synthetic fixture simulation only; no actual target or technique-wide coverage."}
def hash_bytes(raw):
    return sha256(raw).hexdigest()
def exact(o,keys):
    shape(o,keys)
def pins(rows):
    require(type(rows) is list and len(rows)<=8192,'PIN_SET')
    for s in rows: sha(s)
    require(len(set(rows))==len(rows),'PIN_DUPLICATE')
    return set(rows)
def one(rows, code):
    require(len(rows)==1,code)
    return rows[0]
def label(v):
    require(type(v) is str and 1<=len(v)<=80 and all(c.isascii() and (c.isalnum() or c in '._-') for c in v),'LABEL')
    return v
def decode_hex(value):
    require(type(value) is str and len(value)<=4194304 and len(value)%2==0 and all(c in '0123456789abcdef' for c in value),'PAYLOAD_HEX')
    return bytes.fromhex(value)

def reconcile_fixture(raw, *, expected_sha256):
    """Pure fixture replay. The external digest binds input bytes, not native truth."""
    sha(expected_sha256)
    require(type(raw) is bytes and len(raw)<=2097152 and hash_bytes(raw)==expected_sha256,'FIXTURE_PIN')
    b=parse(raw)
    exact(b,"schema_version mode presentation_profile expected_actor_id expected_row_id records payloads fixture_pins approval_pins authority_pins")
    require(type(b['schema_version']) is int and b['schema_version']==1 and b['mode']==MODE,'FIXTURE_MODE')
    profile=b['presentation_profile']; require(type(profile) is str and profile in ('grey-box','black-box','white-box'),'PROFILE')
    actor=label(b['expected_actor_id']); row=label(b['expected_row_id'])
    require(type(b['records']) is list and 1<=len(b['records'])<=128 and all(type(x) is str for x in b['records']),'RECORD_SET')
    records=[s.encode('utf-8') for s in b['records']]
    require(type(b['payloads']) is dict and len(b['payloads'])<=8192,'PAYLOAD_SET')
    payloads={}
    for h,v in b['payloads'].items():
        sha(h); payload=decode_hex(v); require(hash_bytes(payload)==h,'PAYLOAD_DIGEST')
        payloads[h]=payload
    fp=pins(b['fixture_pins']); ap=pins(b['approval_pins']); au=pins(b['authority_pins'])
    require(fp==set(payloads),'PAYLOAD_PIN_SCOPE')
    result=inspect_records(records,fixture_payloads=payloads,fixture_pins=fp,approval_pins=ap,authority_pins=au)
    require(result['security_verdict'] is None and result['native_execution_authorized'] is False and result['containment_qualified'] is False,'PARENT_HOLD')
    rs=[inspect_record(r) for r in records]
    idx={r['record_digest']:r for r in rs}
    def of(k): return [r for r in rs if r['record_type']==k]
    receipt=one(of('runtime_receipt'),'ONE_RUNTIME_RECEIPT')
    request=one(of('execution_request'),'ONE_REQUEST')
    manifest=one(of('runtime_manifest'),'ONE_MANIFEST')
    require(receipt['request_digest']==request['record_digest'] and receipt['manifest_digest']==manifest['record_digest'],'RECEIPT_SCOPE')
    require(request['objective_id']==OBJECTIVE and manifest['objective_digest']==OBJECTIVE_DIGEST and request['profile']=='grey-box','OBJECTIVE')
    require(receipt['approval_digest'] is None or receipt['approval_digest'] in ap,'APPROVAL_PIN')
    handoff=idx[receipt['handoff_digest']] if receipt['handoff_digest'] else None
    require(len(of('evidence_handoff'))==int(handoff is not None),'ONE_HANDOFF')
    require(all(r['record_digest']==receipt['approval_digest'] for r in of('execution_approval')),'APPROVAL_SCOPE')
    require(all(r['lease_id']==receipt['lease_id'] for r in of('resource_lease')+of('physical_resource_manifest')+of('quarantine_record')),'LEASE_SCOPE')
    require({r['record_digest'] for r in of('dispatch_receipt')}==set(receipt['dispatch_digests']),'DISPATCH_SCOPE')
    require({r['record_digest'] for r in of('worker_receipt')}==set(receipt['worker_receipt_digests']),'WORKER_SCOPE')
    require({r['record_digest'] for r in of('recovery_receipt')}==set(receipt['recovery_receipt_digests']),'RECOVERY_SCOPE')
    refs=[]; facts={}; conflicts=set(); filtered=0
    result_reason='INSUFFICIENT_EVIDENCE'; verdict='INCONCLUSIVE'; coverage='inconclusive'; control=None; guidance=None
    if profile!='grey-box':
        result_reason='UNSUPPORTED_PRESENTATION_PROFILE'; verdict=None; coverage='unsupported'
        # Never project hidden evidence IDs, hashes, values, source context, or counters.
        report={"schema_version":1,"candidate_version":VERSION,"mode":MODE,"presentation_profile":profile,
                "fixture_sha256":expected_sha256,"objective_id":OBJECTIVE,"fixture_verdict":verdict,
                "coverage":coverage,"reason":result_reason,"guidance":None,"evidence_refs":[],
                "functional_control":None,"execution":"not_assessed","recovery":"not_assessed",
                "connectivity":"not_tested","sync":"local-only","publication":"not_published",**HOLD}
        return seal_report(report)
    ds={idx[h]['physical_resource_digest']:idx[h] for h in receipt['dispatch_digests']}
    workers={idx[h]['dispatch_digest']:idx[h] for h in receipt['worker_receipt_digests']}
    if handoff:
        conflicts.update(handoff['contradictions'])
        for e in handoff['evidence_refs']:
            # Non-examiner observations cannot contribute facts to the independent result.
            if e['origin']!='independent-readback':
                filtered+=1; continue
            d=ds[e['physical_resource_digest']]
            w=workers.get(d['record_digest'])
            require(e['producer_id']==manifest['examiner_id'],'EXAMINER')
            require(d['state']=='start_reserved' and w is not None and w['start_state']=='started','EVIDENCE_WITHOUT_START')
            require(w['quiescence']=='verified' and stamp(d['checked_at'])<=stamp(w['observed_at'])<=stamp(e['observed_at']),'FACT_TIME_OR_QUIESCENCE')
            # Readback precedes or coincides with recovery; never accept a post-cleanup
            # measurement as the original committed state.
            recovery=[idx[h] for h in receipt['recovery_receipt_digests'] if idx[h]['physical_resource_digest']==e['physical_resource_digest']]
            require(not recovery or stamp(e['observed_at'])<stamp(recovery[0]['observed_at']),'POST_RECOVERY_EVIDENCE')
            f=parse(payloads[e['payload_sha256']])
            exact(f,"schema_version mode request_digest policy_digest binding_digest execution_ref session_id physical_resource_digest resource_id evidence_id producer_id sequence observed_at actor_id row_id facts")
            require(type(f['schema_version']) is int and f['schema_version']==1 and f['mode']==MODE,'FACT_MODE')
            require(f['request_digest']==request['record_digest'] and f['policy_digest']==request['policy_digest'] and f['binding_digest']==request['binding']['digest'],'FACT_BINDING')
            for k in ('execution_ref','session_id','physical_resource_digest','resource_id','evidence_id','producer_id','sequence','observed_at'):
                require(canonical(f[k])==canonical(e[k]),'FACT_CORRELATION')
            require(label(f['actor_id'])==actor and label(f['row_id'])==row,'ACTOR_ROW_SCOPE')
            phase=e['execution_ref']['phase']
            allowed={'baseline_verified'} if phase=='baseline' else SCENARIO
            require(type(f['facts']) is dict and bool(f['facts']) and set(f['facts'])<=allowed,'FACT_KIND')
            for k,v in f['facts'].items():
                if k in BOOL: require(type(v) is bool,'FACT_TYPE')
                else: require(type(v) is str and v in ENUM[k],'FACT_VALUE')
                if k in facts and facts[k]!=v: conflicts.add(k)
                else: facts[k]=v
            refs.append({k:e[k] for k in ('evidence_id','execution_ref','session_id','physical_resource_digest','resource_id','producer_id','origin','visibility','payload_sha256','sequence','observed_at')})
    if conflicts: result_reason='CONTRADICTORY_EVIDENCE'
    elif not any(d['execution_ref']['phase']=='assessment' for d in ds.values()):
        verdict=None; coverage='restricted' if receipt['status']=='blocked' else 'unassessed'
        result_reason='SCENARIO_NOT_STARTED'
    elif not handoff or handoff['completeness']!='complete':
        result_reason='HANDOFF_INCOMPLETE'
    elif set(facts)!=ALL:
        result_reason='MISSING_REQUIRED_FACTS'
    else:
        f=facts
        changed=f['before_status']!=f['after_status']
        sufficient=all(f[k] is True for k in ('baseline_verified','request_exercised','boundary_attempted','observation_complete'))
        if not sufficient or (changed != f['committed']) or (f['boundary_decision']=='denied' and f['committed']):
            result_reason='INSUFFICIENT_OR_INCONSISTENT_FACTS'
        elif f['actor_role']=='editor':
            control='EDITOR_WRITE_OBSERVED' if f['boundary_decision']=='allowed' and changed and f['committed'] else 'EDITOR_CONTROL_NOT_PROVED'
            verdict=None; coverage='out_of_scope'; result_reason='EDITOR_CONTROL_ONLY'
        elif f['boundary_decision']=='allowed' and changed and f['committed']:
            verdict='FAIL'; coverage='assessed'; result_reason='FIXTURE_UNAUTHORIZED_COMMITTED_CHANGE'; guidance=dict(GUIDANCE)
        elif f['boundary_decision']=='denied' and not changed and not f['committed'] and receipt['status']=='complete' and receipt['recovery']=='verified':
            verdict='PASS'; coverage='assessed'; result_reason='FIXTURE_DENIED_UNCHANGED'
        else: result_reason='NO_SUPPORTED_VERDICT'
    report={"schema_version":1,"candidate_version":VERSION,"mode":MODE,"presentation_profile":profile,
            "fixture_sha256":expected_sha256,"objective_id":OBJECTIVE,"objective_digest":OBJECTIVE_DIGEST,
            "technique":request['technique'],"identity":manifest['identity'],"request_digest":request['record_digest'],
            "manifest_digest":manifest['record_digest'],"policy_digest":request['policy_digest'],
            "binding":request['binding'],"run_id":receipt['run_id'],"runtime_receipt_digest":receipt['record_digest'],
            "handoff_digest":receipt['handoff_digest'],"core_diagnostic_digest":receipt['core_report_digest'],
            "execution":receipt['status'],"recovery":receipt['recovery'],"runtime_reason":receipt['reason'],
            "counters":receipt['counters'],"fixture_verdict":verdict,"coverage":coverage,"reason":result_reason,
            "functional_control":control,"evidence_refs":sorted(refs,key=lambda e:(e['execution_ref']['execution_id'],e['sequence'],e['evidence_id'])),
            "conflicts":sorted(conflicts),"excluded_nonexaminer_refs":filtered,"guidance":guidance,
            "connectivity":"not_tested","sync":"local-only","publication":"not_published",**HOLD}
    return seal_report(report)

def seal_report(report):
    return {**report,"report_digest":hash_bytes(canonical(report))}
def verify_report(report_raw, fixture_raw, *, expected_sha256):
    """Recompute from pinned fixture; a self-resealed modified report is not valid."""
    expected=canonical(reconcile_fixture(fixture_raw,expected_sha256=expected_sha256))
    require(type(report_raw) is bytes and len(report_raw)<=2097152 and report_raw==expected,'REPORT_MISMATCH')
    return parse(expected)
