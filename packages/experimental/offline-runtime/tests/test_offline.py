import unittest,tempfile,uuid
from pathlib import Path
from supervoid_engine_runtime_offline import *
class Tests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory(); self.path=Path(self.tmp.name)/'ledger.db'; self.anchor=Anchor(); self.manifest=b"synthetic inert manifest"; self.pin=hashlib.sha256(self.manifest).hexdigest(); self.l=Ledger(self.path,anchor=self.anchor,create=True); self.now='2026-12-14T10:00:00Z'; self.a=dict(generation=1,valid_from=self.now,valid_until='2026-12-14T10:15:00Z',revoked_nonces=[])
 def tearDown(self): self.l.close(); self.tmp.cleanup()
 def records(self,root='a'*64):
  r=dict(mode='OFFLINE_SIMULATION',nonce=str(uuid.uuid4()),root=root,manifest_digest=self.pin,created_at=self.now); p=dict(mode=r['mode'],request_digest=digest(r),authority_digest=digest(self.a),generation=1,approved_at=self.now,valid_from=self.now,valid_until=self.a['valid_until']); return r,p
 def reserve(self,r,p): return self.l.reserve(r,p,self.a,approval_pin=digest(p),authority_pin=digest(self.a),now=self.now,manifest_bytes=self.manifest,manifest_pin=self.pin)
 def sim(self,r,phase,outcome='completed'): return self.l.simulate(r['nonce'],phase,self.a,authority_pin=digest(self.a),now=self.now,outcome=outcome)
 def test_flow(self):
  r,p=self.records(); self.assertEqual(self.reserve(r,p),'reserved'); self.sim(r,'baseline'); self.sim(r,'scenario'); self.l.finish(r['nonce']); x=self.l.receipt(r['nonce']); self.assertEqual(x['native_starts'],0); self.assertFalse(x['containment_qualified']); self.assertIsNone(x['security_verdict'])
 def test_replay(self):
  r,p=self.records(); self.reserve(r,p); self.assertRaises(Refused,self.reserve,r,p)
 def test_busy_burn(self):
  r,p=self.records(); self.reserve(r,p); s,q=self.records(); self.assertEqual(self.reserve(s,q),'denied'); self.assertRaises(Refused,self.reserve,s,q)
 def test_quarantine_restart(self):
  r,p=self.records(); self.reserve(r,p); self.sim(r,'baseline','unknown'); self.l.close(); self.l=Ledger(self.path,anchor=self.anchor); s,q=self.records(); self.assertEqual(self.reserve(s,q),'denied'); self.assertRaises(Refused,self.l.finish,r['nonce'])
 def test_order(self):
  r,p=self.records(); self.reserve(r,p); self.assertRaises(Refused,self.sim,r,'scenario'); self.sim(r,'baseline'); self.assertRaises(Refused,self.sim,r,'baseline')
 def test_bad_pin(self):
  r,p=self.records(); self.assertRaises(Refused,self.l.reserve,r,p,self.a,approval_pin='0'*64,authority_pin=digest(self.a),now=self.now,manifest_bytes=self.manifest,manifest_pin=self.pin)
 def test_expiry(self):
  r,p=self.records(); self.reserve(r,p); self.assertRaises(Refused,self.l.simulate,r['nonce'],'baseline',self.a,authority_pin=digest(self.a),now=self.a['valid_until'],outcome='completed')
 def test_duplicate(self): self.assertRaises(Refused,parse,b'{"a":1,"a":2}')
 def test_float(self): self.assertRaises(Refused,parse,b'{"a":1.0}')
 def test_native_mode(self):
  r,p=self.records(); r['mode']='NATIVE'; self.assertRaises(Refused,self.reserve,r,p)
 def test_refusal(self):
  r,p=self.records(); self.reserve(r,p); self.sim(r,'baseline','refused'); self.assertRaises(Refused,self.sim,r,'scenario')
 def test_tamper(self):
  r,p=self.records(); self.reserve(r,p); self.l.db.execute("UPDATE events SET digest='bad'"); self.assertRaises(Refused,self.l.receipt,r['nonce'])
if __name__=='__main__': unittest.main()
