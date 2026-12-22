"""Static parent-record inspection only. Never issues or authenticates a record."""
import re
from pathlib import Path
from . import canonical, parse, digest, stamp, require, Refused

SCHEMA = Path(__file__).with_name('parent_schema.json')
# Pinned parent schema, separate from the offline ledger's own record format.
SCHEMA_PIN = 'cd3c84ac2ffefda492b265cf3508354c4b6e9a69271bb9a275f20c1b253b76a8'

def _schema():
    import hashlib
    raw=SCHEMA.read_bytes()
    require(hashlib.sha256(raw).hexdigest()==SCHEMA_PIN,'SCHEMA_PIN')
    return parse(raw)

def _matches(value, schema, defs):
    try:
        _check(value,schema,defs)
        return True
    except Refused:
        return False

def _check(v,s,d):
    supported={'$ref','type','const','enum','properties','required','additionalProperties',
               'items','uniqueItems','minItems','maxItems','minLength','maxLength','minimum',
               'maximum','pattern','format','allOf','anyOf','oneOf','if','then','else'}
    require(set(s)<=supported,'SCHEMA_KEYWORD')
    if '$ref' in s:
        require(s['$ref'].startswith('#/$defs/'),'SCHEMA_REF')
        _check(v,d[s['$ref'].split('/')[-1]],d)
    if 'type' in s:
        require(type(v) is {'object':dict,'array':list,'string':str,'integer':int,'boolean':bool,'null':type(None)}[s['type']],'SCHEMA_TYPE')
    if 'const' in s: require(canonical(v)==canonical(s['const']),'SCHEMA_CONST')
    if 'enum' in s: require(any(canonical(v)==canonical(x) for x in s['enum']),'SCHEMA_ENUM')
    if type(v) is dict:
        props=s.get('properties',{})
        require(set(s.get('required',[]))<=set(v),'SCHEMA_REQUIRED')
        if s.get('additionalProperties') is False: require(set(v)<=set(props),'SCHEMA_EXTRA')
        for k in v.keys() & props.keys(): _check(v[k],props[k],d)
    if type(v) is list:
        require(s.get('minItems',0)<=len(v)<=s.get('maxItems',len(v)),'SCHEMA_ARRAY')
        if s.get('uniqueItems'): require(len({canonical(x) for x in v})==len(v),'SCHEMA_UNIQUE')
        if 'items' in s:
            for x in v: _check(x,s['items'],d)
    if type(v) is str:
        require(s.get('minLength',0)<=len(v)<=s.get('maxLength',len(v)),'SCHEMA_LENGTH')
        if 'pattern' in s: require((re.fullmatch(s['pattern'],v) if s['pattern'].startswith('^') and s['pattern'].endswith('$') else re.search(s['pattern'],v)) is not None,'SCHEMA_PATTERN')
        if 'format' in s:
            require(s['format']=='date-time','SCHEMA_FORMAT'); stamp(v)
    if type(v) is int: require(s.get('minimum',v)<=v<=s.get('maximum',v),'SCHEMA_RANGE')
    for sub in s.get('allOf',[]): _check(v,sub,d)
    if 'anyOf' in s: require(any(_matches(v,x,d) for x in s['anyOf']),'SCHEMA_ANY')
    if 'oneOf' in s: require(sum(_matches(v,x,d) for x in s['oneOf'])==1,'SCHEMA_ONE')
    if 'if' in s:
        branch='then' if _matches(v,s['if'],d) else 'else'
        if branch in s: _check(v,s[branch],d)

def inspect_record(raw):
    """Raises Refused for invalid shape/digest. No trust or execution authorization."""
    o=parse(raw); s=_schema()
    _check(o,{'oneOf':s['oneOf']},s['$defs'])
    require(digest({k:v for k,v in o.items() if k!='record_digest'})==o['record_digest'],'RECORD_DIGEST')
    return o

def inspect_records(raw_records, *, fixture_payloads=None, fixture_pins=None, approval_pins=None, authority_pins=None):
    """Bounded structural/correlation audit, not native qualification or authenticity."""
    require(type(raw_records) in (list,tuple) and 0<len(raw_records)<=128,'RECORD_SET')
    records=[inspect_record(x) for x in raw_records]
    index={r['record_digest']:r for r in records}
    require(len(index)==len(records)==len({r['record_id'] for r in records}),'RECORD_DUPLICATE')
    def resolve(h,kind):
        require(h in index and index[h]['record_type']==kind,'RECORD_LINK')
        return index[h]
    def same(a,b,keys):
        require(all(a[k]==b[k] for k in keys),'RECORD_CORRELATION')
    phases=set()
    for r in records:
        k=r['record_type']
        if 'binding' in r:
            b=r['binding']; require(b['source']==f"binding:{b['id']}:{b['revision']}:{b['digest']}" and b['compatibility_alias']=='binding:'+b['digest'],'BINDING')
        for field,kind in [('request_digest','execution_request'),('approval_digest','execution_approval'),('manifest_digest','runtime_manifest'),('authority_snapshot_digest','authority_snapshot'),('physical_resource_digest','physical_resource_manifest'),('dispatch_digest','dispatch_receipt'),('handoff_digest','evidence_handoff'),('recovery_receipt_digest','recovery_receipt')]:
            if r.get(field) is not None: resolve(r[field],kind)
        for field,kind in [('dispatch_digests','dispatch_receipt'),('worker_receipt_digests','worker_receipt'),('recovery_receipt_digests','recovery_receipt')]:
            for h in r.get(field,[]): resolve(h,kind)
        if k=='execution_request':
            m=resolve(r['manifest_digest'],'runtime_manifest'); same(r,m,['resource_root','binding'])
        if k=='execution_approval':
            q=resolve(r['request_digest'],'execution_request'); a=resolve(r['authority_snapshot_digest'],'authority_snapshot')
            same(r,q,['authority_id']); same(r,a,['authority_id','scope'])
            require(r['approver_id']==a['owner_id'] and r['revocation_generation']==a['generation'] and q['request_nonce'] not in a['revoked_request_nonces'] and r['record_id'] not in a['revoked_approval_ids'],'AUTHORITY_LINK')
            start,end=stamp(r['valid_from']),stamp(r['valid_until'])
            require(stamp(q['created_at'])<=stamp(r['approved_at'])<=start<end and end-start<=900 and stamp(a['valid_from'])<=start<end<=stamp(a['valid_until']),'APPROVAL_TIME')
        if k in ('resource_lease','dispatch_receipt','evidence_handoff','runtime_receipt') and r.get('approval_digest'):
            p=resolve(r['approval_digest'],'execution_approval'); same(r,p,['request_digest'])
        if k=='resource_lease':
            q=resolve(r['request_digest'],'execution_request')
            require(r['root']==q['resource_root'] and r['logical_resource_id']==q['logical_resource_id'],'LEASE_ROOT')
            prev=r['previous_record_digest']
            if prev is None: require(r['state']=='reserved' and r['run_id'] is None,'LEASE_INITIAL')
            else:
                old=resolve(prev,k); same(r,old,['lease_id','root','request_digest','approval_digest','logical_resource_id','created_at'])
                require((old['state'],r['state']) in {('reserved','bound'),('reserved','quarantined'),('bound','released'),('bound','quarantined')} and stamp(old['updated_at'])<=stamp(r['updated_at']),'LEASE_TRANSITION')
                require(old['run_id'] is None or old['run_id']==r['run_id'],'LEASE_RUN')
        if k in ('dispatch_receipt','worker_receipt','recovery_receipt'):
            m=resolve(r['physical_resource_digest'],'physical_resource_manifest'); same(r,m,['execution_ref','session_id'])
            if 'lease_id' in r: same(r,m,['lease_id'])
        if k=='dispatch_receipt':
            ref=r['execution_ref']; key=(r['request_digest'],ref['phase'])
            require(key not in phases,'PHASE_DUPLICATE'); phases.add(key)
            q=resolve(r['request_digest'],'execution_request'); p=resolve(r['approval_digest'],'execution_approval')
            require(r['config_digest']==q['config_digest'] and r['input_digest']==q['baseline_core_input_digest' if ref['phase']=='baseline' else 'scenario_core_input_digest'],'INPUT_LINK')
            require(r['authority_snapshot_digest']==p['authority_snapshot_digest'] and r['revocation_generation']==p['revocation_generation'],'AUTHORITY_LINK')
            require((r['state']=='refused')==(r['reason']!='OK'),'DISPATCH_REASON')
        if k in ('worker_receipt','recovery_receipt') and r.get('dispatch_digest'):
            d=resolve(r['dispatch_digest'],'dispatch_receipt'); same(r,d,['execution_ref','session_id','physical_resource_digest'])
        if k=='worker_receipt':
            if d['state']=='refused': require(r['start_state']=='not_started','REFUSED_START')
            if r['start_state']=='not_started': require(r['completion_state']=='not_completed' and r['native_status']=='not_started' and r['output_digest'] is None,'NOT_STARTED')
            if r['completion_state']=='completed': require(r['start_state']=='started' and r['native_status']=='COMPLETE','COMPLETION')
            else: require(r['output_digest'] is None,'OUTPUT')
            if r['quiescence']=='verified': require(bool(r['termination_evidence']),'QUIESCENCE')
        if k=='recovery_receipt':
            if r['quiescence']!='verified': require(not r['destructive_cleanup_performed'] and r['state']!='verified','RECOVERY')
            if r['state']=='verified': require(bool(r['evidence']) and r['reason']=='OK','RECOVERY')
        if k=='runtime_receipt':
            c=r['counters']
            for x,y in [('native_completions','native_starts'),('native_starts','authorized_attempts'),('authorized_attempts','runner_invocations')]:
                if c[x] is not None and c[y] is not None: require(c[x]<=c[y],'COUNTERS')
            if all(c[x] is not None for x in ('native_starts','baseline_starts','scenario_starts')): require(c['native_starts']==c['baseline_starts']+c['scenario_starts'],'COUNTERS')
            if r['status']=='complete': require(None not in c.values() and r['recovery']=='verified' and r['handoff_digest'] is not None,'COMPLETE')
        if k in ('runtime_receipt','evidence_handoff'):
            q=resolve(r['request_digest'],'execution_request'); same(r,q,['manifest_digest'])
            for h in r['dispatch_digests']:
                d=resolve(h,'dispatch_receipt'); same(r,d,['request_digest','approval_digest'])
                require(r['run_id']==d['execution_ref']['run_id'],'RUN_LINK')
    from .semantic import validate
    validate(records, fixture_payloads=fixture_payloads, fixture_pins=fixture_pins, approval_pins=approval_pins, authority_pins=authority_pins)
    return {'mode':'OFFLINE_RECORD_INSPECTION','record_count':len(records),'native_execution_authorized':False,'containment_qualified':False,'security_verdict':None}
