"""Native authorization tests. Only ephemeral keys, disposable stores and a fixed toy worker."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from threading import Barrier
from time import monotonic, time
import unittest
from unittest.mock import patch

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from supervoid_application.evidence import canonical
from supervoid_engine.governance import BudgetController, CancellationToken, Denied
from supervoid_engine import Budget

sys.path.insert(0,str(Path(__file__).resolve().parent))
from named_review import assess
from assess import admission


class Admissions(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.key = Ed25519PrivateKey.generate()
        self.pin = self.current = "a"*64
        self.store = "b"*64
        self.issued = int(time())
        self.steps = assess.steps("protected",editor=True)
        self.calls,self.claims = [],[]
        self.change = lambda msg: msg
        self.on_claim = lambda request: None
        self.active = True
        self.authority = self.guard()

    def guard(self):
        return admission.RunnerAuthority.signed(self.pin,self.steps,
            issuer_key=self.key.public_key().public_bytes_raw().hex(),scope_sha256="c"*64,
            current=lambda:self.current,claim=self.claim,issued=self.issued,
            expires=self.issued+30,deadline=monotonic()+30)

    def claim(self,request):
        self.claims.append(request)
        self.on_claim(request)
        def check():
            if not self.active:
                return None
            msg = self.change(dict(domain="supervoid/native-admission/v1",permit=True,
                scope_sha256="c"*64,request=asdict(request),issued=self.issued,expires=self.issued+30))
            return dict(statement=msg,signature=self.key.sign(canonical(msg)).hex())
        return check

    def dispatch(self,index=0,*,control=None,fail=False):
        with self.authority.enter(self.steps[index],str(index),lambda:self.store,control=control):
            self.calls.append(index)
            if fail:
                raise RuntimeError("uncertain result")

    def test_exact_order_and_skip(self):
        for i in (1,2):
            with self.assertRaises(PermissionError):
                self.dispatch(i)
        self.dispatch()
        with self.assertRaises(PermissionError):
            self.dispatch(2)
        self.dispatch(1)
        self.dispatch(2)
        for i in range(3):
            with self.assertRaises(PermissionError):
                self.dispatch(i)
        self.assertEqual(self.calls,[0,1,2])
        self.assertTrue(self.authority.complete)

    def test_concurrent_single_claim(self):
        barrier = Barrier(4)
        def attempt(_):
            barrier.wait(timeout=5)
            try:
                self.dispatch()
                return True
            except PermissionError:
                return False
        with ThreadPoolExecutor(max_workers=4) as pool:
            self.assertEqual(sum(pool.map(attempt,range(4))),1)
        self.assertEqual(self.calls,[0])
        self.assertEqual(len(self.claims),1)

    def test_claimed_slot_stays_closed_even_after_error(self):
        with self.assertRaises(RuntimeError):
            self.dispatch(fail=True)
        for i in (0,1,2):
            with self.assertRaises(PermissionError):
                self.dispatch(i)
        self.assertFalse(self.authority.complete)
        self.assertEqual(self.calls,[0])

    def test_revocation_drift_and_store_swap_during_claim(self):
        for field,bad in (("active",False),("current","e"*64),("store","f"*64)):
            with self.subTest(field=field):
                original = getattr(self,field)
                self.authority = self.guard()
                self.on_claim = lambda _:setattr(self,field,bad)
                with self.assertRaises(PermissionError):
                    self.dispatch()
                setattr(self,field,original)
                with self.assertRaises(PermissionError):
                    self.dispatch()
        self.assertFalse(self.calls)

    def test_reject_resigned_denials_wrong_scope_and_review_domains(self):
        substitutions = [dict(permit=0),dict(permit=1),dict(permit=False),dict(scope_sha256="e"*64),
                         dict(expires=self.issued),dict(issued=self.issued+1),dict(unknown=True),
                         dict(domain="supervoid/i01/synthetic-control-reservation/v1"),
                         dict(domain="passive-observation-only"),dict(domain="B1")]
        for change in substitutions:
            self.authority = self.guard()
            self.change = lambda m:m|change
            with self.subTest(change=change),self.assertRaises(PermissionError):
                self.dispatch()
        for field in ("execution_id","plan_sha256","store_sha256","stage","actor",
                      "operation","resource","input_sha256","runner_plan_sha256"):
            self.authority = self.guard()
            def alter(m):
                r = m["request"]
                (r if field in r else r["step"])[field] = "d"*64
                return m
            self.change = alter
            with self.subTest(field=field),self.assertRaises(PermissionError):
                self.dispatch()
        self.assertFalse(self.calls)

    def test_wrong_signer_and_cancel_during_claim(self):
        self.key = Ed25519PrivateKey.generate()
        with self.assertRaises(PermissionError):
            self.dispatch()
        self.authority = self.guard()
        token = CancellationToken()
        self.on_claim = lambda _:token.cancel()
        control = BudgetController(Budget(1,2,0,30),token).control
        with self.assertRaises(Denied):
            self.dispatch(control=control)
        self.assertEqual(self.calls,[])

    def test_expiry_rollback_and_bad_plan_precede_claim(self):
        for now in (self.issued-1,self.issued+30):
            self.authority = self.guard()
            with patch.object(admission,"time",return_value=now),self.assertRaises(PermissionError):
                self.dispatch()
        self.current = "d"*64
        with self.assertRaises(PermissionError):
            self.guard().preflight(self.steps[0].runner_plan_sha256)
        self.assertFalse(self.claims)

    def test_existing_runner_consumes_signed_host_decisions(self):
        result = assess.qualify(self.root/"ok",authority=self.authority)
        self.assertEqual([r.step.stage for r in self.claims],["baseline","reporter"])
        self.assertEqual(result["native_invocations"],2)
        self.assertEqual(result["cleaned_resources"],2)
        self.assertIsNone(result["security_verdict"])
        self.assertFalse(result["actual_target_qualified"])

    def test_runner_stops_after_baseline_when_next_claim_is_revoked(self):
        def revoke(request):
            if request.step.stage=="reporter":
                self.active = False
        self.on_claim = revoke
        with patch.object(assess.subprocess,"Popen",wraps=assess.subprocess.Popen) as proc:
            result = assess.qualify(self.root/"cycle",authority=self.guard())
            self.assertEqual(proc.call_count,1)
        self.assertEqual([r.step.stage for r in self.claims],["baseline","reporter"])
        self.assertEqual(result["native_invocations"],1)
        self.assertNotEqual(result["component_status"],"COMPLETE")
        self.assertIsNone(result["security_verdict"])

    def test_runner_cannot_start_worker_with_fabricated_or_revoked_decision(self):
        for label in ("denied","revoked","plan","store","same-file"):
            self.active = True
            self.current = self.pin
            self.claims.clear()
            def refuse(request):
                if label=="denied":
                    self.change = lambda m:dict(m,permit=False)
                elif label=="revoked":
                    self.active = False
                elif label=="plan":
                    self.current = "e"*64
                else:
                    db = self.root/label/request.execution_id/"review.sqlite"
                    if label=="same-file":
                        with db.open("ab") as f:
                            f.write(b"drift")
                    else:
                        db.rename(db.with_suffix(".old"))
                        db.write_bytes(b"substitute")
            self.change = lambda m:m
            self.on_claim = refuse
            with self.subTest(label=label),patch.object(assess.subprocess,"Popen") as proc:
                report = assess.qualify(self.root/label,authority=self.guard())
                proc.assert_not_called()
                self.assertEqual(report["native_invocations"],0)
                self.assertNotEqual(report["component_status"],"COMPLETE")
                self.assertIsNone(report["security_verdict"])
                self.assertEqual(len(self.claims),1)


if __name__=="__main__":
    unittest.main()
