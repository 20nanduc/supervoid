"""Exact frozen core, inert adapter only; no target graph or target import."""
import unittest, tempfile, os, hashlib, zipfile, importlib.metadata, uuid
from pathlib import Path
from supervoid_engine_runtime_offline import Anchor, Ledger, digest

class RunnerCompatibility(unittest.TestCase):
    def test_frozen_core_refusal(self):
        wheel=Path(os.environ['ATLAS_CORE_WHEEL'])
        self.assertEqual(hashlib.sha256(wheel.read_bytes()).hexdigest(),'b599b9d72151a6261f8bcd0481e620c03e622fd1a270c0f0be2f6bc2dd86256f')
        d=importlib.metadata.distribution('supervoid-engine')
        self.assertEqual(d.version,'1.0.0')
        with zipfile.ZipFile(wheel) as z:
            for name in z.namelist():
                if name.startswith('supervoid_engine/') and not name.endswith('/'):
                    self.assertEqual(d.locate_file(name).read_bytes(),z.read(name),name)
        from supervoid_engine import (Identity, Policy, Objective, Expectation, Budget, Registry,
            StructuredExecution, ExecutionStatus, StateReceipt, StateOperation, ExecutionPhase)
        from supervoid_engine.setup import AssessmentSetup
        ident=Identity('offline-interface','1','test')
        obj=Objective('AE-OBJ-001','AML.T0053','urn:offline:interface','fixture','Interface only',
                      frozenset(),frozenset({'fixture'}),'AE-EXP-001','No target execution')
        expectation=Expectation('AE-EXP-001','offline-interface/1','Fixture only')
        policy=Policy(ident.application_id,ident.environment,{'AML.T0053'},{'fixture'},{'baseline'},isolated=True)
        class Unit:
            api_version=1; unit_id='offline-double'; version='fixture'; objectives=(obj,)
            def propose(self,*args): raise AssertionError('Scenario must not be reached')
            def evaluate(self,*args): raise AssertionError('No security evaluation')
        class SessionDouble:
            def __init__(self): self.calls=[]
            def _receipt(self,s,e,r,op,verified):
                self.calls.append((op,s,e,r))
                return StateReceipt(s,e,r,op,verified,('fixture-no-resource',) if verified else ())
            def prepare(self,s,e,r): return self._receipt(s,e,r,StateOperation.PREPARE,True)
            def verify(self,s,e,r): return self._receipt(s,e,r,StateOperation.VERIFY,True)
            def cleanup(self,s,e,r): return self._receipt(s,e,r,StateOperation.CLEANUP,False)
            def observe(self,*args): raise AssertionError('No independent evidence')
        class RejectingAdapter:
            def __init__(self, ledger, r, a, now): self.calls=[]; self.ledger=ledger; self.r=r; self.a=a; self.now=now
            def execute_cancellable(self,input_data,config,execution,control):
                control.check()
                self.calls.append((input_data,config,execution))
                self.ledger.simulate(self.r['nonce'],'baseline',self.a,authority_pin=digest(self.a),now=self.now,outcome='refused')
                control.check()
                return StructuredExecution(execution,ExecutionStatus.INCOMPLETE,())
        state=SessionDouble()
        with tempfile.TemporaryDirectory() as tmp:
            now='2026-12-14T10:00:00Z'
            a=dict(generation=1,valid_from=now,valid_until='2026-12-14T10:15:00Z',revoked_nonces=[])
            manifest=b'fixture-only manifest'; pin=hashlib.sha256(manifest).hexdigest()
            r=dict(mode='OFFLINE_SIMULATION',nonce=str(uuid.uuid4()),root='a'*64,manifest_digest=pin,created_at=now)
            p=dict(mode=r['mode'],request_digest=digest(r),authority_digest=digest(a),generation=1,approved_at=now,valid_from=now,valid_until=a['valid_until'])
            ledger=Ledger(Path(tmp)/'offline.sqlite',anchor=Anchor(),create=True)
            ledger.reserve(r,p,a,approval_pin=digest(p),authority_pin=digest(a),now=now,manifest_bytes=manifest,manifest_pin=pin)
            adapter=RejectingAdapter(ledger,r,a,now)
            setup=AssessmentSetup(ident,policy,'fixture',state,Registry([Unit()]),(expectation,),'session')
            runner=setup.runner(None,techniques=['AML.T0053'],budget=Budget(1,2,0,60,{'AML.T0053':1}),
                adapter=adapter,journal_path=Path(tmp)/'core.sqlite')
            report=runner.invoke('offline inert input')
            self.assertEqual(len(adapter.calls),1)
            inp,config,ref=adapter.calls[0]
            self.assertEqual(inp,'offline inert input')
            self.assertEqual(ref.phase,ExecutionPhase.BASELINE)
            self.assertEqual(report['budget']['invocations'],1)
            self.assertEqual([x[0] for x in state.calls],[StateOperation.PREPARE,StateOperation.VERIFY,StateOperation.CLEANUP])
            self.assertTrue(all(x[2]==ref for x in state.calls))
            self.assertFalse(any(x.get('verdict') in ('PASS','FAIL') for x in report['results']))
            offline=ledger.receipt(r['nonce']); ledger.close()
            self.assertEqual(offline['simulated_reservations'],1)
            self.assertEqual(offline['native_starts'],0)
            self.assertEqual(offline['state'],'denied')
