import unittest, shutil, sqlite3, threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from supervoid_engine_runtime_offline import *
from test_offline import Tests

class Hardening(Tests):
    # Exercise new cases in addition to inherited compatibility scenarios.
    def test_generation_persists_after_refusal(self):
        r,p=self.records(); self.reserve(r,p)
        a={**self.a,'generation':2,'revoked_nonces':[r['nonce']]}
        with self.assertRaises(Refused):
            self.l.simulate(r['nonce'],'baseline',a,authority_pin=digest(a),now=self.now,outcome='completed')
        with self.assertRaisesRegex(Refused,'AUTHORITY_ROLLBACK'): self.sim(r,'baseline')
    def test_time_persists_after_expiry(self):
        r,p=self.records(); self.reserve(r,p)
        with self.assertRaises(Refused):
            self.l.simulate(r['nonce'],'baseline',self.a,authority_pin=digest(self.a),now=self.a['valid_until'],outcome='completed')
        with self.assertRaisesRegex(Refused,'AUTHORITY_ROLLBACK'): self.sim(r,'baseline')
    def test_bad_manifest_bytes(self):
        r,p=self.records()
        with self.assertRaisesRegex(Refused,'MANIFEST_PIN'):
            self.l.reserve(r,p,self.a,approval_pin=digest(p),authority_pin=digest(self.a),now=self.now,manifest_bytes=b'changed',manifest_pin=self.pin)
        self.assertEqual(self.reserve(r,p),'reserved')
    def test_rollback_db(self):
        self.l.close(); backup=self.path.with_suffix('.bak'); shutil.copyfile(self.path,backup)
        self.l=Ledger(self.path,anchor=self.anchor); r,p=self.records(); self.reserve(r,p)
        self.l.close(); shutil.copyfile(backup,self.path)
        with self.assertRaisesRegex(Refused,'ANCHOR_MISMATCH'): Ledger(self.path,anchor=self.anchor)
        # Make tearDown safe after the expected refusal.
        self.l=sqlite3.connect(':memory:')
    def test_unbound_anchor(self):
        with self.assertRaisesRegex(Refused,'ANCHOR_UNBOUND'): Ledger(self.path,anchor=Anchor())
    def test_delete_tail(self):
        r,p=self.records(); self.reserve(r,p); self.sim(r,'baseline')
        self.l.db.execute('DELETE FROM events WHERE seq=2')
        with self.assertRaisesRegex(Refused,'ANCHOR_MISMATCH'): self.l.receipt(r['nonce'])
    def test_reorder(self):
        r,p=self.records(); self.reserve(r,p); self.sim(r,'baseline')
        self.l.db.execute('UPDATE events SET seq=seq+10')
        with self.assertRaises(Refused): self.l.receipt(r['nonce'])
    def test_rehash(self):
        r,p=self.records(); self.reserve(r,p)
        b=self.l.db.execute('SELECT payload FROM events').fetchone()[0]; o=parse(b); o['kind']='different'
        self.l.db.execute('UPDATE events SET payload=?,digest=?',(canonical(o),digest(o)))
        with self.assertRaises(Refused): self.l.receipt(r['nonce'])
    def test_concurrent_duplicate(self):
        r,p=self.records(); gate=threading.Barrier(2)
        def run():
            ledger=Ledger(self.path,anchor=self.anchor)
            try:
                gate.wait(timeout=5)
                return ledger.reserve(r,p,self.a,approval_pin=digest(p),authority_pin=digest(self.a),now=self.now,manifest_bytes=self.manifest,manifest_pin=self.pin)
            except Refused as e: return str(e)
            finally: ledger.close()
        with ThreadPoolExecutor(2) as pool: results=list(pool.map(lambda _:run(),range(2)))
        self.assertCountEqual(results,['reserved','REPLAY'])
        self.assertEqual(self.l.receipt(r['nonce'])['ledger_event_count'],1)
    def test_concurrent_roots(self):
        pairs=[self.records(),self.records()]; gate=threading.Barrier(2)
        def run(pair):
            r,p=pair; ledger=Ledger(self.path,anchor=self.anchor)
            try:
                gate.wait(timeout=5)
                return ledger.reserve(r,p,self.a,approval_pin=digest(p),authority_pin=digest(self.a),now=self.now,manifest_bytes=self.manifest,manifest_pin=self.pin)
            finally: ledger.close()
        with ThreadPoolExecutor(2) as pool: results=list(pool.map(run,pairs))
        self.assertCountEqual(results,['reserved','denied'])
    def test_receipt_chain(self):
        r,p=self.records(); self.reserve(r,p); self.sim(r,'baseline'); self.sim(r,'scenario'); self.l.finish(r['nonce'])
        receipt=self.l.receipt(r['nonce'])
        self.assertEqual(receipt['ledger_event_count'],4)
        self.assertEqual(receipt['ledger_event_head'],digest(receipt['events'][-1]))
        self.assertEqual(receipt['fixture_anchor'],self.anchor.pin)

# Discover only hardening-specific tests here; original cases run in test_offline.
def load_tests(loader, suite, pattern):
    return unittest.TestSuite(Hardening(name) for name in loader.getTestCaseNames(Hardening) if name not in loader.getTestCaseNames(Tests))
