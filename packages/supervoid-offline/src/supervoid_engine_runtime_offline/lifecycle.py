"""Bounded static lifecycle validation. Caller-held fixture pins are not credentials.
No file access, target calls, OS checks, record issuance, or native authorization.
"""
from collections import defaultdict
from hashlib import sha256
from . import require, stamp, sha, canonical


def validate_lifecycle(records, payloads, pins, approvals, authorities):
    idx={r['record_digest']:r for r in records}
    kinds=defaultdict(list)
    for r in records: kinds[r['record_type']].append(r)

    def group(rows,key):
        result=defaultdict(list)
        for r in rows: result[key(r)].append(r)
        return result
    def one(rows,code):
        require(len(rows)==1,code); return rows[0]
    def same(a,b,keys,code):
        require(all(a[k]==b[k] for k in keys),code)
    def time(r,key): return stamp(r[key])
    def ref(r): return r['execution_ref']
    def root_key(r):
        return tuple(r[k] for k in ('platform','lab_id','volume_id','root_file_id'))

    # Immutable snapshot of explicitly supplied fixture trust inputs. No inferred
    # trust from record contents. Limit total memory and do not fetch anything.
    def pinset(value):
        if value is None: return frozenset()
        require(type(value) in (set,frozenset,list,tuple) and len(value)<=8192,'FIXTURE_PINS')
        for h in value: sha(h)
        return frozenset(value)
    pins=pinset(pins); approvals=pinset(approvals); authorities=pinset(authorities)
    if payloads is None: payloads={}
    require(type(payloads) is dict and len(payloads)<=8192,'FIXTURE_PAYLOADS')
    payloads=dict(payloads)
    total=0
    for h,b in payloads.items():
        sha(h); require(type(b) is bytes,'FIXTURE_PAYLOAD_TYPE')
        total+=len(b); require(len(b)<=2*1024*1024 and total<=32*1024*1024,'FIXTURE_PAYLOAD_LIMIT')
        require(sha256(b).hexdigest()==h,'FIXTURE_PAYLOAD_DIGEST')
    def payload(h,size=None):
        require(h in pins and h in payloads,'FIXTURE_EVIDENCE_PIN')
        require(size is None or len(payloads[h])==size,'FIXTURE_EVIDENCE_SIZE')

    leases=group(kinds['resource_lease'],lambda r:r['lease_id'])
    workers=group(kinds['worker_receipt'],lambda r:r['dispatch_digest'])
    recoveries=group(kinds['recovery_receipt'],lambda r:r['physical_resource_digest'])
    dispatch=group(kinds['dispatch_receipt'],lambda r:r['lease_id'])
    physical=group(kinds['physical_resource_manifest'],lambda r:r['lease_id'])
    quarantine=group(kinds['quarantine_record'],lambda r:r['lease_id'])
    by_request=group(kinds['runtime_receipt'],lambda r:r['request_digest'])
    for rs in by_request.values(): one(rs,'RUNTIME_DUPLICATE')
    for rs in workers.values(): one(rs,'WORKER_DUPLICATE')
    for rs in recoveries.values(): one(rs,'RECOVERY_DUPLICATE')
    for rs in group(kinds['evidence_handoff'],lambda r:r['request_digest']).values(): one(rs,'HANDOFF_DUPLICATE')

    for rows in group(kinds['resource_lease'],lambda r:r['request_digest']).values():
        require(len({r['lease_id'] for r in rows})==1,'REQUEST_LEASE_DUPLICATE')
    for rows in group(kinds['resource_lease'],lambda r:r['run_id']).values():
        if rows[0]['run_id'] is not None:
            require(len({r['request_digest'] for r in rows})==1,'RUN_REQUEST_DUPLICATE')
    # A single linear lease chain; resolve by predecessor rather than array order.
    chains={}
    for lid,rows in leases.items():
        first=one([r for r in rows if r['previous_record_digest'] is None],'LEASE_ROOT_COUNT')
        nxt={r['previous_record_digest']:r for r in rows if r['previous_record_digest'] is not None}
        chain=[first]
        while chain[-1]['record_digest'] in nxt:
            require(len(chain)<len(rows),'LEASE_CYCLE')
            chain.append(nxt[chain[-1]['record_digest']])
        require(len(chain)==len(rows),'LEASE_DISCONNECTED')
        chains[lid]=chain
        p=idx[first['approval_digest']]
        require(time(p,'valid_from')<=time(first,'created_at')<=time(first,'updated_at')<time(p,'valid_until'),'LEASE_APPROVAL_TIME')
        if len(chain)>1 and chain[1]['state']=='bound':
            require(time(chain[1],'updated_at')<time(p,'valid_until'),'LEASE_BIND_TIME')
    # Non-overlapping lease histories for same physical root, even aliases.
    for left,rows in chains.items():
        start,end=rows[0],rows[-1]
        for right,other in chains.items():
            if left==right or root_key(start['root'])!=root_key(other[0]['root']): continue
            if time(start,'created_at')<=time(other[0],'created_at'):
                require(end['state']=='released' and time(end,'updated_at')<time(other[0],'created_at'),'ROOT_LEASE_OVERLAP')

    def effective(lid,t):
        require(lid in chains,'LEASE_MISSING')
        prior=[r for r in chains[lid] if time(r,'updated_at')<=t]
        require(bool(prior),'LEASE_NOT_EFFECTIVE')
        return prior[-1]
    def active_q(lid,t):
        rows=[r for r in quarantine[lid] if time(r,'observed_at')<=t]
        resolved={r['previous_record_digest'] for r in rows if r['state']=='resolved'}
        return any(r['state']=='open' and r['record_digest'] not in resolved for r in rows)

    for lid,rows in physical.items():
        require(lid in chains,'PHYSICAL_LEASE')
        base=chains[lid][0]; request=idx[base['request_digest']]; manifest=idx[request['manifest_digest']]
        for r in rows:
            same(r,base,['root','logical_resource_id'],'PHYSICAL_LEASE')
            require(ref(r)['identity']==manifest['identity'] and r['examiner_id']==manifest['examiner_id'],'PHYSICAL_IDENTITY')
            l=effective(lid,time(r,'measured_at'))
            require(l['state']=='bound' and l['run_id']==ref(r)['run_id'],'PHYSICAL_LEASE')
            payload(r['initial_state_digest'])
        require(len({ref(r)['execution_id'] for r in rows})==len(rows),'PHYSICAL_EXECUTION_DUPLICATE')
        require(len({(r['volume_id'],r['resource_file_id']) for r in rows})==len(rows),'PHYSICAL_REUSE')
        require(len({r['session_id'] for r in rows})==len(rows),'PHYSICAL_SESSION_REUSE')

    for lid,rows in dispatch.items():
        for d in rows:
            t=time(d,'checked_at'); l=effective(lid,t)
            same(d,l,['request_digest','approval_digest','lease_id'],'DISPATCH_LEASE')
            require(l['run_id']==ref(d)['run_id'],'DISPATCH_RUN')
            p=idx[d['approval_digest']]; a=idx[d['authority_snapshot_digest']]
            if d['state']=='start_reserved':
                require(l['state']=='bound' and not active_q(lid,t),'DISPATCH_LEASE')
                require(p['record_digest'] in approvals and a['record_digest'] in authorities,'FIXTURE_AUTHORITY_PIN')
                request=idx[d['request_digest']]; manifest=idx[request['manifest_digest']]
                for artifact in manifest['artifacts']: payload(artifact['sha256'],artifact['bytes'])
                for key in ('environment_digest','planner_plan_digest','knowledge_digest','fixture_digest','containment_attestation_digest'):
                    payload(manifest[key])
                payload(manifest['binding']['digest'])
                for key in ('baseline_payload_sha256','scenario_payload_sha256','config_digest','policy_digest'):
                    payload(request[key])
                known=[v for v in kinds['authority_snapshot'] if v['authority_id']==a['authority_id'] and v['record_digest'] in authorities and time(v,'valid_from')<=t]
                require(all(v['generation']<=a['generation'] and (v['generation']!=a['generation'] or v['record_digest']==a['record_digest']) for v in known),'AUTHORITY_STALE')
                require(time(a,'valid_from')<=t<time(a,'valid_until'),'AUTHORITY_STALE')
                if ref(d)['phase']=='assessment':
                    b=one([v for v in rows if ref(v)['phase']=='baseline'],'BASELINE_REQUIRED')
                    require(b['state']=='start_reserved' and time(b,'checked_at')<=t and b['elapsed_ms']<=d['elapsed_ms'],'BASELINE_ORDER')
                    w=one(workers[b['record_digest']],'BASELINE_WORKER')
                    rec=one(recoveries[b['physical_resource_digest']],'BASELINE_RECOVERY')
                    require(w['completion_state']=='completed' and w['quiescence']=='verified' and rec['state']=='verified' and time(w,'observed_at')<=time(rec,'observed_at')<=t,'BASELINE_RECOVERY')

    for r in kinds['worker_receipt']:
        for h in r['termination_evidence']: payload(h)
        for key in ('output_digest','event_stream_digest'):
            if r[key] is not None: payload(r[key])
        require((r['reason']=='OK')==(r['completion_state']=='completed' and r['quiescence']=='verified'),'WORKER_REASON')
        if r['start_state']=='started':
            require(r['native_status']!='not_started','WORKER_STATUS')
        if r['completion_state']=='unknown': require(r['native_status']=='UNKNOWN','WORKER_STATUS')
    for r in kinds['recovery_receipt']:
        p=idx[r['physical_resource_digest']]; l=effective(r['lease_id'],time(r,'observed_at'))
        same(r,l,['request_digest','lease_id'],'RECOVERY_LEASE')
        require(r['examiner_id']==p['examiner_id'] and time(p,'measured_at')<=time(r,'observed_at'),'RECOVERY_EXAMINER')
        require(l['state'] in ('bound','quarantined'),'RECOVERY_LEASE')
        if r['dispatch_digest'] is None:
            require(not any(d['physical_resource_digest']==p['record_digest'] for d in dispatch[r['lease_id']]),'RECOVERY_DISPATCH_MISSING')
        for h in r['evidence']: payload(h)
    for lid,rows in quarantine.items():
        require(lid in chains,'QUARANTINE_LEASE')
        for q in rows:
            l=effective(lid,time(q,'observed_at'))
            same(q,l,['request_digest','root'],'QUARANTINE_LEASE')
            require(l['state'] in ('bound','reserved','quarantined'),'QUARANTINE_LEASE')
            if q['physical_resource_digest'] is not None:
                p=idx[q['physical_resource_digest']]
                require(p['lease_id']==lid and ref(p)==q['execution_ref'],'QUARANTINE_PHYSICAL')
    for lid,chain in chains.items():
        last=chain[-1]; t=time(last,'updated_at')
        if last['state']=='quarantined':
            require(any(q['state']=='open' and time(q,'observed_at')<=t for q in quarantine[lid]),'QUARANTINE_REQUIRED')
        if last['state']=='released':
            require(not active_q(lid,t) and bool(physical[lid]),'RELEASE_QUARANTINE')
            for p in physical[lid]:
                r=one(recoveries[p['record_digest']],'RELEASE_RECOVERY')
                require(r['state']=='verified' and r['quiescence']=='verified' and time(r,'observed_at')<=t,'RELEASE_RECOVERY')
            for d in dispatch[lid]:
                if d['state']=='start_reserved':
                    w=one(workers[d['record_digest']],'RELEASE_WORKER')
                    require(w['quiescence']=='verified' and time(w,'observed_at')<=t,'RELEASE_WORKER')

    for h in kinds['evidence_handoff']:
        manifest=idx[h['manifest_digest']]
        require(h['examiner_id']==manifest['examiner_id'],'HANDOFF_EXAMINER')
        linked_ds=[d for d in kinds['dispatch_receipt'] if d['request_digest']==h['request_digest']]
        require({d['record_digest'] for d in linked_ds}==set(h['dispatch_digests']),'HANDOFF_DISPATCH_SET')
        require({w['record_digest'] for d in linked_ds for w in workers[d['record_digest']]}==set(h['worker_receipt_digests']),'HANDOFF_WORKER_SET')
        require({v['record_digest'] for v in kinds['recovery_receipt'] if v['request_digest']==h['request_digest']}==set(h['recovery_receipt_digests']),'HANDOFF_RECOVERY_SET')
        if h['completeness']=='complete':
            for dh in h['dispatch_digests']:
                d=idx[dh]
                require(any(e['physical_resource_digest']==d['physical_resource_digest'] and e['origin']=='independent-readback' for e in h['evidence_refs']),'EVIDENCE_PHASE_MISSING')
        for e in h['evidence_refs']:
            p=idx[e['physical_resource_digest']]
            require(time(p,'measured_at')<=time(e,'observed_at')<=time(h,'created_at'),'EVIDENCE_TIME')
            if e['origin']=='independent-readback':
                require(e['producer_id']==h['examiner_id'],'EVIDENCE_EXAMINER')
            payload(e['payload_sha256'],e['bytes'])
        for key in ('dispatch_digests','worker_receipt_digests','recovery_receipt_digests'):
            require(all(time(idx[x],'checked_at' if key=='dispatch_digests' else 'observed_at')<=time(h,'created_at') for x in h[key]),'HANDOFF_TIME')

    for r in kinds['runtime_receipt']:
        lid=r['lease_id']; ds=[idx[h] for h in r['dispatch_digests']]
        ws=[idx[h] for h in r['worker_receipt_digests']]
        rs=[idx[h] for h in r['recovery_receipt_digests']]
        t=time(r,'created_at')
        if lid is None: require(not ds and not ws and not rs and r['run_id'] is None,'RECEIPT_NO_LEASE')
        else:
            l=effective(lid,t); same(r,l,['request_digest','approval_digest','run_id'],'RECEIPT_LEASE')
            require(all(d['lease_id']==lid for d in ds) and all(v['lease_id']==lid for v in rs),'RECEIPT_LEASE')
            require({d['record_digest'] for d in ds}=={d['record_digest'] for d in dispatch[lid]},'RECEIPT_DISPATCH_SET')
            require({w['record_digest'] for w in ws}=={w['record_digest'] for d in ds for w in workers[d['record_digest']]},'RECEIPT_WORKER_SET')
            require({v['record_digest'] for v in rs}=={v['record_digest'] for p in physical[lid] for v in recoveries[p['record_digest']]},'RECEIPT_RECOVERY_SET')
            if r['recovery']=='verified': require(l['state']=='released','RECEIPT_RECOVERY')
            if r['recovery']=='quarantined': require(l['state']=='quarantined' and active_q(lid,t),'RECEIPT_QUARANTINE')
        if r['handoff_digest']: require(time(idx[r['handoff_digest']],'created_at')<=t,'RECEIPT_TIME')
        if r['core_report_digest']: payload(r['core_report_digest'])
        require(all(time(d,'checked_at')<=t for d in ds) and all(time(v,'observed_at')<=t for v in ws+rs),'RECEIPT_TIME')
        # Known counts are compared to the observed lower bound. Missing/unknown
        # worker observations make exact start/completion counts unknowable.
        c=r['counters']; wmap={w['dispatch_digest']:w for w in ws}
        def observed(field,value,phase=None):
            selected=[d for d in ds if phase is None or ref(d)['phase']==phase]
            unknown=any(d['state']=='start_reserved' and (d['record_digest'] not in wmap or wmap[d['record_digest']][field]=='unknown') for d in selected)
            count=sum(wmap[d['record_digest']][field]==value for d in selected if d['record_digest'] in wmap)
            return None if unknown else count
        expected={'runner_invocations':len(ds),'authorized_attempts':sum(d['state']=='start_reserved' for d in ds),
                  'native_starts':observed('start_state','started'),
                  'native_completions':observed('completion_state','completed'),
                  'baseline_starts':observed('start_state','started','baseline'),
                  'scenario_starts':observed('start_state','started','assessment')}
        for key,value in expected.items():
            if value is None: require(c[key] is None,'COUNTER_UNKNOWN')
            elif c[key] is not None: require(c[key]==value,'COUNTER_RECONCILIATION')
        if any(ref(d)['phase']=='assessment' for d in ds): require(c['iterations'] in (1,None),'COUNTER_ITERATION')
        if r['status']=='complete':
            require(lid is not None and l['state']=='released' and r['core_report_digest'] is not None and None not in c.values() and r['elapsed_ms'] is not None,'RECEIPT_COMPLETE')
            require(all(d['state']=='start_reserved' for d in ds) and all(w['completion_state']=='completed' and w['quiescence']=='verified' for w in ws) and len(ws)==len(ds)==len(rs) and all(v['state']=='verified' for v in rs),'RECEIPT_COMPLETE')
            require(len(ds) in (1,2) and r['reason']==('OK' if len(ds)==2 else 'CAPABILITY_MISSING') and idx[r['handoff_digest']]['completeness']=='complete','RECEIPT_COMPLETE')
            require(c['iterations']==(1 if len(ds)==2 else 0),'COUNTER_ITERATION')
        else:
            require(r['reason']!='OK','RECEIPT_REASON')
            if any(v is None for v in expected.values()): require(r['status'] in ('incomplete','error') and r['reason']=='COUNTERS_UNKNOWN','COUNTER_UNKNOWN')
        if r['elapsed_ms'] is not None:
            require(all(d['elapsed_ms']<=r['elapsed_ms'] for d in ds),'RECEIPT_ELAPSED')
        if lid is not None and r['status'] in ('incomplete','error','cancelled','blocked'):
            uncertain=any(d['state']=='start_reserved' and (d['record_digest'] not in wmap or wmap[d['record_digest']]['quiescence']=='unknown') for d in ds)
            if uncertain:
                require(l['state']=='quarantined' and r['recovery']=='quarantined' and active_q(lid,t),'RECEIPT_UNCERTAIN_QUARANTINE')
