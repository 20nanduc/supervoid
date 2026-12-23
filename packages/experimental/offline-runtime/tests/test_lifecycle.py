"""Entirely invented records and bytes. No worker, target, or native execution."""
import copy
import hashlib
import unittest
import uuid
from supervoid_engine_runtime_offline import Refused
from supervoid_engine_runtime_offline.records import inspect_records, _schema
from test_records import specimen, seal

def uid(): return str(uuid.uuid4())
def tm(s): return f'2026-12-14T10:00:{s:02d}Z'

class Fixture:
    def __init__(self, changes=None, *, scenario=True, unknown=False, quarantined=False):
        self.changes=changes or {}
        self.records={}; self.raw=[]; self.payloads={}; self.pins=set()
        self.defs=_schema()['$defs']
        self.approvals=set(); self.authorities=set()
        self.quarantined=quarantined
        def add(label,kind,**fields):
            r=specimen(self.defs[kind],self.defs); r.update(fields)
            r.update(self.changes.get(label,{}))
            self.raw.append(seal(r)); self.records[label]=r
            return r
        def h(r): return r['record_digest']
        b=specimen(self.defs['binding'],self.defs)
        b['digest']=self.blob('binding fixture'); b.update(source=f"binding:{b['id']}:{b['revision']}:{b['digest']}",compatibility_alias='binding:'+b['digest'])
        m=add('manifest','runtime_manifest',binding=b,artifacts=[dict(role=k,relative_path=k+'.bin',sha256=self.blob(k),bytes=len(k)) for k in ('interpreter','entrypoint','configuration','worker','adapter','extension','knowledge','fixture','policy','contract','containment')],**{key:self.blob(key) for key in ('environment_digest','planner_plan_digest','knowledge_digest','fixture_digest','containment_attestation_digest')})
        q=add('request','execution_request',manifest_digest=h(m),resource_root=m['resource_root'],binding=b,**{key:self.blob(key) for key in ('baseline_payload_sha256','scenario_payload_sha256','config_digest','policy_digest')})
        a=add('authority','authority_snapshot',authority_id=q['authority_id'],valid_until='2026-12-14T10:15:00Z')
        self.authorities.add(h(a))
        p=add('approval','execution_approval',request_digest=h(q),authority_id=a['authority_id'],approver_id=a['owner_id'],authority_snapshot_digest=h(a),revocation_generation=a['generation'],valid_until=a['valid_until'])
        self.approvals.add(h(p))
        lease,run=uid(),uid()
        lfields=dict(request_digest=h(q),approval_digest=h(p),lease_id=lease,root=q['resource_root'],logical_resource_id=q['logical_resource_id'],reason='OK',created_at=tm(1))
        reserved=add('reserve','resource_lease',**lfields,state='reserved',run_id=None,previous_record_digest=None,updated_at=tm(1))
        bound=add('bind','resource_lease',**lfields,state='bound',run_id=run,previous_record_digest=h(reserved),updated_at=tm(2))
        ds=[]; ws=[]; rs=[]; es=[]
        for phase,offset in [('baseline',3)]+([('assessment',10)] if scenario else []):
            label='b' if phase=='baseline' else 's'
            ref=dict(identity=m['identity'],run_id=run,execution_id=uid(),phase=phase,objective_id=None if phase=='baseline' else q['objective_id'],scenario_id=None if phase=='baseline' else q['scenario_id'],iteration=None if phase=='baseline' else 1)
            sess=uid()
            phys=add(label+'phys','physical_resource_manifest',lease_id=lease,execution_ref=ref,session_id=sess,logical_resource_id=q['logical_resource_id'],root=q['resource_root'],volume_id=q['resource_root']['volume_id'],resource_file_id=label+'file',relative_path=label+'.db',initial_state_digest=self.blob(label+'initial'),examiner_id=m['examiner_id'],measured_at=tm(offset))
            d=add(label+'dispatch','dispatch_receipt',request_digest=h(q),approval_digest=h(p),lease_id=lease,authority_snapshot_digest=h(a),revocation_generation=a['generation'],execution_ref=ref,session_id=sess,physical_resource_digest=h(phys),input_digest=q['baseline_core_input_digest' if phase=='baseline' else 'scenario_core_input_digest'],config_digest=q['config_digest'],state='start_reserved',reason='OK',checked_at=tm(offset+1),elapsed_ms=(offset+1)*1000)
            ds.append(h(d))
            u=unknown and phase=='baseline'
            w=add(label+'worker','worker_receipt',dispatch_digest=h(d),execution_ref=ref,session_id=sess,physical_resource_digest=h(phys),start_state='unknown' if u else 'started',completion_state='unknown' if u else 'completed',native_status='UNKNOWN' if u else 'COMPLETE',quiescence='unknown' if u else 'verified',termination_evidence=[] if u else [self.blob(label+'termination')],output_digest=None if u else self.blob(label+'output'),event_stream_digest=None if u else self.blob(label+'events'),reason='QUIESCENCE_UNKNOWN' if u else 'OK',observed_at=tm(offset+2))
            ws.append(h(w))
            rec=add(label+'recovery','recovery_receipt',request_digest=h(q),dispatch_digest=h(d),lease_id=lease,execution_ref=ref,session_id=sess,physical_resource_digest=h(phys),quiescence='unknown' if u else 'verified',destructive_cleanup_performed=not u,state='quarantined' if u else 'verified',examiner_id=m['examiner_id'],evidence=[] if u else [self.blob(label+'recovery')],reason='QUIESCENCE_UNKNOWN' if u else 'OK',observed_at=tm(offset+3))
            rs.append(h(rec))
            if not u:
                data=label+'readback'
                es.append(dict(evidence_id=label+'evidence',execution_ref=ref,session_id=sess,resource_id=q['logical_resource_id'],physical_resource_digest=h(phys),producer_id=m['examiner_id'],origin='independent-readback',visibility='grey-box',payload_sha256=self.blob(data),bytes=len(data),sequence=1,observed_at=tm(offset+2)))
            if u:
                add('quarantine','quarantine_record',request_digest=h(q),lease_id=lease,root=q['resource_root'],physical_resource_digest=h(phys),execution_ref=ref,state='open',reason='QUIESCENCE_UNKNOWN',previous_record_digest=None,recovery_receipt_digest=None,observed_at=tm(offset+4))
        terminal=add('terminal','resource_lease',**{**lfields,'reason':'QUARANTINED' if unknown else 'OK'},state='quarantined' if unknown else 'released',run_id=run,previous_record_digest=h(bound),updated_at=tm(20))
        links=dict(request_digest=h(q),approval_digest=h(p),manifest_digest=h(m),run_id=run,dispatch_digests=ds,worker_receipt_digests=ws,recovery_receipt_digests=rs,created_at=tm(21))
        handoff=add('handoff','evidence_handoff',**links,evidence_refs=es,completeness='unknown' if unknown else 'complete',contradictions=[],examiner_id=m['examiner_id'])
        counters=dict(runner_invocations=len(ds),authorized_attempts=len(ds),native_starts=None if unknown else len(ds),native_completions=None if unknown else len(ds),baseline_starts=None if unknown else 1,scenario_starts=int(scenario),iterations=int(scenario),model_calls=0,retries=0)
        add('receipt','runtime_receipt',**{**links,'created_at':tm(22)},lease_id=lease,status='incomplete' if unknown else 'complete',recovery='quarantined' if unknown else 'verified',reason='COUNTERS_UNKNOWN' if unknown else ('OK' if scenario else 'CAPABILITY_MISSING'),counters=counters,handoff_digest=h(handoff),core_report_digest=self.blob('core report'),elapsed_ms=22000)
    def blob(self,label):
        b=label.encode(); h=hashlib.sha256(b).hexdigest()
        self.payloads[h]=b; self.pins.add(h); return h
    def inspect(self,**kw):
        inputs=dict(fixture_payloads=self.payloads,fixture_pins=self.pins,approval_pins=self.approvals,authority_pins=self.authorities)
        inputs.update(kw); return inspect_records(self.raw,**inputs)

class LifecycleTests(unittest.TestCase):
    def reject(self, changes, code, **options):
        with self.assertRaisesRegex(Refused,code): Fixture(changes,**options).inspect()
    def test_complete_two_phase(self):
        f=Fixture(); r=f.inspect()
        self.assertEqual(r['record_count'],len(f.raw)); self.assertFalse(r['native_execution_authorized'])
        self.assertIsNone(r['security_verdict'])
    def test_capability_missing(self): Fixture(scenario=False).inspect()
    def test_unknown_quarantine(self): Fixture(scenario=False,unknown=True).inspect()
    def test_stale_bound_lease(self): self.reject({'terminal':{'updated_at':tm(9)}},'PHYSICAL_LEASE|DISPATCH_LEASE|RELEASE_RECOVERY')
    def test_premature_release(self): self.reject({'terminal':{'updated_at':tm(12)}},'RECOVERY_LEASE|RELEASE_RECOVERY')
    def test_missing_baseline_completion(self): self.reject({'bworker':{'completion_state':'not_completed','native_status':'INCOMPLETE','output_digest':None,'reason':'NATIVE_INCOMPLETE'}},'BASELINE_RECOVERY')
    def test_baseline_recovery_late(self): self.reject({'brecovery':{'observed_at':tm(15)}},'BASELINE_RECOVERY')
    def test_wrong_session(self): self.reject({'sworker':{'session_id':uid()}},'RECORD_CORRELATION')
    def test_physical_reuse(self): self.reject({'sphys':{'resource_file_id':'bfile'}},'PHYSICAL_REUSE')
    def test_unknown_as_zero(self):
        f=Fixture(scenario=False,unknown=True); c=copy.deepcopy(f.records['receipt']['counters']); c['native_starts']=0
        r=f.records['receipt']; r['counters']=c; f.raw[-1]=seal(r)
        with self.assertRaisesRegex(Refused,'COUNTER_UNKNOWN'): f.inspect()
    def test_unknown_as_complete(self): self.reject({'receipt':{'status':'complete'}},'COMPLETE',scenario=False,unknown=True)
    def test_counter_mismatch(self):
        f=Fixture(); r=f.records['receipt']; r['counters']['scenario_starts']=0; r['counters']['baseline_starts']=1; r['counters']['native_starts']=1
        f.raw[-1]=seal(r)
        with self.assertRaisesRegex(Refused,'COUNTER'): f.inspect()
    def test_missing_evidence_pin(self):
        f=Fixture(); f.pins.remove(f.records['handoff']['evidence_refs'][0]['payload_sha256'])
        with self.assertRaisesRegex(Refused,'FIXTURE_EVIDENCE_PIN'): f.inspect()
    def test_tampered_evidence_bytes(self):
        f=Fixture(); f.payloads[f.records['handoff']['evidence_refs'][0]['payload_sha256']]=b'tampered'
        with self.assertRaisesRegex(Refused,'FIXTURE_PAYLOAD_DIGEST'): f.inspect()
    def test_no_approval_pin(self):
        with self.assertRaisesRegex(Refused,'FIXTURE_AUTHORITY_PIN'): Fixture().inspect(approval_pins=set())
    def test_missing_worker(self):
        f=Fixture(); f.raw=[b for b in f.raw if b!=seal(f.records['sworker'])]
        with self.assertRaises(Refused): f.inspect()
    def test_unknown_cleanup(self): self.reject({'brecovery':{'destructive_cleanup_performed':True}},'RECOVERY',scenario=False,unknown=True)
    def test_handoff_mismatch(self): self.reject({'handoff':{'run_id':uid()}},'RUN_LINK')
    def test_evidence_cross_session(self):
        f=Fixture(); x=copy.deepcopy(f.records['handoff']['evidence_refs']); x[0]['session_id']=uid()
        self.reject({'handoff':{'evidence_refs':x}},'EVIDENCE_LINK')
    def test_lease_fork(self):
        f=Fixture(); r=copy.deepcopy(f.records['terminal']); r['record_id']=uid(); f.raw.append(seal(r))
        with self.assertRaisesRegex(Refused,'LEASE_FORK'): f.inspect()
    def test_record_order_independent(self):
        f=Fixture(); f.raw.reverse(); f.inspect()

    def test_missing_artifact_bytes(self):
        f=Fixture(); del f.payloads[f.records['manifest']['artifacts'][0]['sha256']]
        with self.assertRaisesRegex(Refused,'FIXTURE_EVIDENCE_PIN'): f.inspect()
    def test_manifest_artifact_size(self):
        f=Fixture(); artifacts=copy.deepcopy(f.records['manifest']['artifacts']); artifacts[0]['bytes']+=1
        # Construct same independent artifact bytes and pins before rewriting record chain.
        self.reject({'manifest':{'artifacts':artifacts}},'FIXTURE_EVIDENCE_SIZE')
    def test_stale_authority(self):
        f=Fixture(); a=copy.deepcopy(f.records['authority']); a['record_id']=uid(); a['generation']+=1
        f.raw.append(seal(a)); f.authorities.add(a['record_digest'])
        with self.assertRaisesRegex(Refused,'AUTHORITY_STALE'): f.inspect()
    def test_early_receipt_elapsed(self):
        self.reject({'receipt':{'elapsed_ms':1}},'RECEIPT_ELAPSED')
    def test_incomplete_evidence_for_phase(self):
        f=Fixture(); h=f.records['handoff']; h['evidence_refs']=h['evidence_refs'][:1]
        f.raw[-2]=seal(h); r=f.records['receipt']; r['handoff_digest']=h['record_digest']; f.raw[-1]=seal(r)
        with self.assertRaisesRegex(Refused,'EVIDENCE_PHASE_MISSING'): f.inspect()
    def test_handoff_omits_worker(self):
        f=Fixture(); h=f.records['handoff']; h['worker_receipt_digests']=h['worker_receipt_digests'][:1]
        f.raw[-2]=seal(h); r=f.records['receipt']; r['handoff_digest']=h['record_digest']; r['worker_receipt_digests']=h['worker_receipt_digests']; f.raw[-1]=seal(r)
        with self.assertRaisesRegex(Refused,'HANDOFF_WORKER_SET'): f.inspect()
    def test_post_release_quarantine_refusal(self):
        f=Fixture(); p=f.records['bphys']; q=specimen(f.defs['quarantine_record'],f.defs)
        q.update(request_digest=f.records['request']['record_digest'],lease_id=p['lease_id'],root=p['root'],physical_resource_digest=p['record_digest'],execution_ref=p['execution_ref'],state='open',reason='QUIESCENCE_UNKNOWN',previous_record_digest=None,recovery_receipt_digest=None,observed_at=tm(23))
        f.raw.append(seal(q))
        with self.assertRaisesRegex(Refused,'QUARANTINE_LEASE'): f.inspect()
    def test_quarantine_resolution_record(self):
        # Historical open followed by independently verified recovery and resolution;
        # keep terminal lease quarantined (parent does not define a reopen transition).
        f=Fixture(scenario=False); p=f.records['bphys']; r=f.records['brecovery']
        q=specimen(f.defs['quarantine_record'],f.defs)
        q.update(request_digest=f.records['request']['record_digest'],lease_id=p['lease_id'],root=p['root'],physical_resource_digest=p['record_digest'],execution_ref=p['execution_ref'],state='open',reason='RECOVERY_UNVERIFIED',previous_record_digest=None,recovery_receipt_digest=None,observed_at=tm(5))
        raw=seal(q); resolved={**q,'record_id':uid(),'state':'resolved','reason':'OK','previous_record_digest':q['record_digest'],'recovery_receipt_digest':r['record_digest'],'observed_at':tm(7)}
        # Exclude final runtime receipt; this inspects historical state only.
        f.raw.pop(); terminal=f.records['terminal']; original=seal(terminal)
        terminal.update(state='quarantined',reason='QUARANTINED')
        f.raw[f.raw.index(original)]=seal(terminal)
        f.raw.extend([raw,seal(resolved)]); f.inspect()
        resolved['recovery_receipt_digest']=q['record_digest']; f.raw[-1]=seal(resolved)
        with self.assertRaises(Refused): f.inspect()
