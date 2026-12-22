"""Offline consistency checks; no authentication or runtime authority."""
import re
from . import require, stamp


def path_key(path):
    parts=path.split('/')
    require(all(p and p not in ('.','..') and not p.endswith(('.', ' ')) and not re.search(r'[\\:<>"|?*\x00-\x1f]',p) and not re.fullmatch(r'(?i)(CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³])(?:\..*)?',p) for p in parts),'ARTIFACT_PATH')
    return path.casefold()


def validate(records, *, fixture_payloads=None, fixture_pins=None, approval_pins=None, authority_pins=None):
    idx={r['record_digest']:r for r in records}
    def of(kind): return [r for r in records if r['record_type']==kind]
    def unique(items,code): require(len(items)==len(set(items)),code)
    unique([r['request_nonce'] for r in of('execution_request')],'REQUEST_NONCE')
    unique([r['execution_ref']['execution_id'] for r in of('dispatch_receipt')],'EXECUTION_ID')
    unique([r['dispatch_digest'] for r in of('worker_receipt')],'WORKER_DUPLICATE')
    unique([r['previous_record_digest'] for r in of('resource_lease') if r['previous_record_digest']],'LEASE_FORK')
    unique([r['previous_record_digest'] for r in of('quarantine_record') if r['previous_record_digest']],'QUARANTINE_FORK')
    for r in records:
        k=r['record_type']
        if k=='runtime_manifest':
            artifacts=r['artifacts']; unique([path_key(a['relative_path']) for a in artifacts],'ARTIFACT_ALIAS')
            for role in ('interpreter','entrypoint','configuration','worker','adapter','extension','knowledge','fixture','policy','contract','containment'):
                require(sum(a['role']==role for a in artifacts)==1,'ARTIFACT_ROLE')
        if k=='authority_snapshot': require(stamp(r['valid_from'])<stamp(r['valid_until']),'AUTHORITY_INTERVAL')
        if k=='execution_request': require(stamp(idx[r['manifest_digest']]['measured_at'])<=stamp(r['created_at']),'MANIFEST_TIME')
        if k=='resource_lease':
            require(stamp(r['created_at'])<=stamp(r['updated_at']),'LEASE_TIME')
            require((r['reason']=='OK')==(r['state']!='quarantined'),'LEASE_REASON')
            if r['state'] in ('bound','released'): require(r['run_id'] is not None,'LEASE_RUN')
        if k=='physical_resource_manifest':
            path_key(r['relative_path']); require(r['volume_id']==r['root']['volume_id'],'PHYSICAL_VOLUME')
        if k=='dispatch_receipt':
            q=idx[r['request_digest']]; m=idx[q['manifest_digest']]; p=idx[r['approval_digest']]; physical=idx[r['physical_resource_digest']]
            require(r['execution_ref']['identity']==m['identity'] and physical['root']==q['resource_root'] and physical['logical_resource_id']==q['logical_resource_id'],'PHYSICAL_CORRELATION')
            require(stamp(physical['measured_at'])<=stamp(r['checked_at']),'PHYSICAL_TIME')
            if r['state']=='start_reserved':
                require(stamp(p['valid_from'])<=stamp(r['checked_at'])<stamp(p['valid_until']) and r['elapsed_ms']<60000,'DISPATCH_TIME')
                require(any(l['lease_id']==r['lease_id'] and l['state']=='bound' and l['request_digest']==r['request_digest'] and l['approval_digest']==r['approval_digest'] and l['run_id']==r['execution_ref']['run_id'] and stamp(l['updated_at'])<=stamp(r['checked_at']) for l in of('resource_lease')),'DISPATCH_LEASE')
        if k=='worker_receipt':
            d=idx[r['dispatch_digest']]; require(stamp(d['checked_at'])<=stamp(r['observed_at']),'WORKER_TIME')
            require((r['native_status']=='COMPLETE')==(r['completion_state']=='completed'),'WORKER_STATUS')
            if r['start_state']=='unknown': require(r['completion_state']=='unknown' and r['native_status']=='UNKNOWN','WORKER_UNKNOWN')
        if k=='recovery_receipt':
            if r['dispatch_digest']:
                d=idx[r['dispatch_digest']]; require(r['request_digest']==d['request_digest'] and r['lease_id']==d['lease_id'],'RECOVERY_LINK')
                if r['quiescence']=='verified': require(any(w['dispatch_digest']==d['record_digest'] and w['quiescence']=='verified' and stamp(w['observed_at'])<=stamp(r['observed_at']) for w in of('worker_receipt')),'RECOVERY_WORKER')
            require((r['state']=='verified')==(r['reason']=='OK'),'RECOVERY_REASON')
        if k=='quarantine_record':
            q=idx[r['request_digest']]; require(r['root']==q['resource_root'],'QUARANTINE_ROOT')
            prev=r['previous_record_digest']; recovery=r['recovery_receipt_digest']
            if r['state']=='open': require(prev is None and recovery is None and r['reason']!='OK','QUARANTINE_OPEN')
            else:
                require(prev in idx and idx[prev]['record_type']==k and recovery in idx,'QUARANTINE_LINK')
                old=idx[prev]; rec=idx[recovery]
                require(old['state']=='open' and rec['state']=='verified' and r['reason']=='OK' and all(r[x]==old[x] for x in ('request_digest','lease_id','root','physical_resource_digest','execution_ref')) and all(r[x]==rec[x] for x in ('request_digest','lease_id','physical_resource_digest','execution_ref')) and stamp(old['observed_at'])<=stamp(rec['observed_at'])<=stamp(r['observed_at']),'QUARANTINE_RESOLUTION')
        if k in ('evidence_handoff','runtime_receipt'):
            ds=set(r['dispatch_digests'])
            for h in r['worker_receipt_digests']+r['recovery_receipt_digests']:
                item=idx[h]; require(item['dispatch_digest'] in ds or (item['record_type']=='recovery_receipt' and item['dispatch_digest'] is None),'RECEIPT_DISPATCH')
            if k=='evidence_handoff':
                unique([e['evidence_id'] for e in r['evidence_refs']],'EVIDENCE_DUPLICATE')
                seq={}
                for e in r['evidence_refs']:
                    p=idx.get(e['physical_resource_digest']); require(p is not None and p['record_type']=='physical_resource_manifest' and e['execution_ref']==p['execution_ref'] and e['session_id']==p['session_id'] and e['resource_id']==p['logical_resource_id'] and e['visibility']=='grey-box' and any(idx[h]['physical_resource_digest']==p['record_digest'] for h in ds),'EVIDENCE_LINK')
                    key=(e['producer_id'],e['execution_ref']['execution_id']); require(e['sequence']>seq.get(key,-1),'EVIDENCE_SEQUENCE'); seq[key]=e['sequence']
                if r['completeness']=='complete': require(not r['contradictions'] and bool(r['evidence_refs']),'EVIDENCE_COMPLETE')
            else:
                if r['handoff_digest']:
                    h=idx[r['handoff_digest']]; require(all(r[x]==h[x] for x in ('request_digest','approval_digest','manifest_digest','run_id','dispatch_digests','worker_receipt_digests','recovery_receipt_digests')),'HANDOFF_LINK')
    from .lifecycle import validate_lifecycle
    validate_lifecycle(records, fixture_payloads, fixture_pins, approval_pins, authority_pins)
