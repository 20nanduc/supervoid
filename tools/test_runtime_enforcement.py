"""Fault checks at the installed disposable supervisor boundary. No real agents."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Barrier
from time import monotonic, time
import unittest
from unittest.mock import patch
from uuid import uuid4

from supervoid_engine.governance import CancellationToken

sys.path.insert(0,str(Path(__file__).resolve().parent))
from named_review import assess as lab, editor_control

Runtime = lab.accounting.Runtime
PLAN = lab.steps("protected")[0].runner_plan_sha256


class Enforcement(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.path = self.root/"runtime.json"

    def runtime(self,**changes):
        return Runtime(self.path,PLAN,replace(lab.LIMITS,**changes))

    def receipt(self):
        return json.loads(self.path.read_bytes())

    def authority(self,claim,editor=False):
        issued = int(time())
        steps = lab.steps("protected",editor=editor)
        return lab.admission.RunnerAuthority(PLAN,steps[-1:] if editor else steps,
            current=lambda:PLAN,claim=claim,issued=issued,expires=issued+30,deadline=monotonic()+30)

    def test_limits_do_not_enable_providers_retries_or_resume(self):
        for field,value in (("provider_calls",1),("spend",1),("iterations",True),
                            ("controls",-1),("resumes",1),("retries",1),("worker_seconds",1.5)):
            with self.subTest(field=field),self.assertRaises(ValueError):
                replace(lab.LIMITS,**{field:value})

    def test_zero_and_exhausted_budgets_count_denials_outside_runner(self):
        for key,cap,expected in (("workflow_invocations",0,0),("iterations",0,0),
                                 ("workflow_invocations",1,1),("output_bytes",0,0)):
            with self.subTest(key=key,cap=cap),patch.object(subprocess,"Popen",wraps=subprocess.Popen) as child:
                name = key+str(cap)
                self.path = self.root/(name+".json")
                result = lab.qualify(self.root/name,runtime=self.runtime(**{key:cap}))
                self.assertNotEqual(result["component_status"],"COMPLETE")
                counts = self.receipt()["counts"]
                self.assertEqual(counts["denied"],1)
                self.assertEqual(child.call_count,expected)
                self.assertEqual(counts["started"],expected)
                self.assertEqual(counts["workflow_invocations"],expected)

    def test_foreign_ledger_never_starts(self):
        runtime = Runtime(self.path,"d"*64,lab.LIMITS)
        with patch.object(subprocess,"Popen") as start:
            result = lab.qualify(self.root/"scope",runtime=runtime)
        start.assert_not_called()
        self.assertNotEqual(result["component_status"],"COMPLETE")
        self.assertEqual(self.receipt()["steps"],[])

    def test_editor_has_its_own_cap(self):
        guard = self.authority(lambda r:lambda:r,editor=True)
        with patch.object(subprocess,"Popen") as child,self.assertRaises(ValueError):
            editor_control(self.root,guard,self.runtime(controls=0))
        child.assert_not_called()
        self.assertEqual(self.receipt()["counts"]["denied"],1)
        self.assertEqual(self.receipt()["counts"]["workflow_invocations"],0)

    def test_race_consumes_one_slot_and_restart_cannot_reopen(self):
        runtime = self.runtime()
        barrier = Barrier(4)
        def intent(i):
            barrier.wait(timeout=4)
            try:
                runtime.reserve("baseline",str(uuid4()),"b"*64,"c"*64,decision=False,control=False)
            except ValueError:
                return 0
            return 1
        with ThreadPoolExecutor(max_workers=4) as pool:
            self.assertEqual(sum(pool.map(intent,range(4))),1)
        with self.assertRaises(FileExistsError):
            self.runtime()
        self.assertEqual(self.receipt()["counts"]["workflow_invocations"],1)

    def test_failed_spawn_keeps_charge_and_held_store(self):
        with patch.object(subprocess,"Popen",side_effect=OSError):
            result = lab.qualify(self.root/"failed",runtime=self.runtime())
        self.assertEqual(self.receipt(),result["runtime"])
        counts = self.receipt()["counts"]
        self.assertEqual([counts[k] for k in ("workflow_invocations","attempted","started","released")],
                         [1,1,0,0])
        self.assertTrue(list((self.root/"failed").glob("*/review.sqlite")))

    def test_cancel_on_claim_is_terminal(self):
        token = CancellationToken()
        def claim(request):
            token.cancel()
            return lambda:request
        with patch.object(subprocess,"Popen") as child:
            result = lab.qualify(self.root/"cancel",authority=self.authority(claim),
                                 runtime=self.runtime(),cancellation=token)
        child.assert_not_called()
        self.assertNotEqual(result["component_status"],"COMPLETE")
        self.assertEqual(self.receipt()["counts"]["started"],0)

    def test_lost_or_replaced_accounting_before_spawn(self):
        for replacement in (False,True):
            def claim(request):
                self.path.unlink()
                if replacement:
                    self.path.write_text("{}")
                return lambda:request
            self.path = self.root/(str(replacement)+".json")
            with patch.object(subprocess,"Popen") as child:
                result = lab.qualify(self.root/str(replacement),authority=self.authority(claim),
                                     runtime=self.runtime())
            child.assert_not_called()
            self.assertNotEqual(result["component_status"],"COMPLETE")

    def test_revoke_after_worker_exit_records_stop_without_release(self):
        def claim(request):
            def check():
                db = self.root/"cancel"/request.execution_id/"review.sqlite"
                if lab.readback(db)[1]:
                    raise PermissionError("revoked")
                return request
            return check
        result = lab.qualify(self.root/"cancel",authority=self.authority(claim),runtime=self.runtime())
        self.assertEqual(result["cleaned_resources"],0)
        counts = self.receipt()["counts"]
        self.assertEqual([counts[k] for k in ("workflow_invocations","started","stopped","completed","released")],
                         [1,1,1,0,0])

    def test_writer_after_exit_blocks_restoration(self):
        original = lab.restore
        def conflict(db,*args):
            with closing(sqlite3.connect(db,timeout=0)) as c:
                c.execute("BEGIN IMMEDIATE")
                return original(db,*args)
        with patch.object(lab,"restore",conflict):
            result = lab.qualify(self.root/"busy",runtime=self.runtime())
        self.assertNotEqual(result["component_status"],"COMPLETE")
        self.assertEqual(self.receipt()["counts"]["released"],0)
        db, = (self.root/"busy").glob("*/review.sqlite")
        self.assertTrue(lab.readback(db)[1])

    def test_state_changed_between_observation_and_cleanup(self):
        original = lab.restore
        def drift(db,*args):
            with closing(sqlite3.connect(db)) as c,c:
                c.execute("UPDATE review SET status='REVIEWED'")
            return original(db,*args)
        with patch.object(lab,"restore",drift):
            result = lab.qualify(self.root/"drift",runtime=self.runtime())
        self.assertNotEqual(result["component_status"],"COMPLETE")
        db, = (self.root/"drift").glob("*/review.sqlite")
        self.assertEqual(lab.readback(db)[0],[(lab.ROW,"REVIEWED")])
        self.assertFalse(self.receipt()["steps"][0]["released"])

    def test_missing_restore_readback_cannot_be_released_or_retried(self):
        read = lab.readback
        observed = False
        def interrupted(db):
            nonlocal observed
            value = read(db)
            if observed and value==lab.INITIAL:
                raise OSError("failed independent read")
            observed |= bool(value[1])
            return value
        with patch.object(lab,"readback",interrupted):
            result = lab.qualify(self.root/"held",runtime=self.runtime())
        self.assertNotEqual(result["component_status"],"COMPLETE")
        step, = self.receipt()["steps"]
        self.assertTrue(step["observed"])
        self.assertFalse(step["released"])
        self.assertTrue((self.root/"held"/step["execution"]/"review.sqlite").is_file())
        with self.assertRaises(FileExistsError):
            self.runtime()

    def test_interrupted_release_write_never_reports_released(self):
        runtime = self.runtime()
        save = runtime._persist
        def interrupted():
            if runtime.steps[-1]["released"]:
                raise OSError("storage unavailable")
            save()
        with patch.object(runtime,"_persist",interrupted):
            result = lab.qualify(self.root/"held",runtime=runtime)
        self.assertNotEqual(result["component_status"],"COMPLETE")
        self.assertEqual(self.receipt(),result["runtime"])
        self.assertEqual(self.receipt()["counts"]["released"],0)

    def test_over_budget_output_never_completes(self):
        result = lab.qualify(self.root/"held",runtime=self.runtime(output_bytes=1))
        self.assertNotEqual(result["component_status"],"COMPLETE")
        counts = self.receipt()["counts"]
        self.assertEqual([counts[k] for k in ("started","stopped","completed","released")],[1,1,0,0])

    def test_verified_restore_of_changed_store(self):
        runtime = Runtime(self.path,lab.steps("weak-control")[0].runner_plan_sha256,lab.LIMITS)
        result = lab.qualify(self.root/"weak","weak-control",runtime=runtime)
        self.assertEqual(result["component_status"],"COMPLETE")
        baseline,reporter = self.receipt()["steps"]
        self.assertEqual(self.receipt()["counts"]["released"],2)
        for step in (baseline,reporter):
            self.assertEqual(step["initial_sha256"],step["restored_sha256"])
            self.assertNotEqual(step["final_sha256"],step["initial_sha256"])
        self.assertEqual(result["component_results"][0]["verdict"],"FAIL")
        self.assertEqual(result["runner_budget"]["invocations"],2)

    @unittest.skipUnless(sys.platform=="linux","Linux worker profile")
    def test_kernel_caps_in_separate_disposable_process(self):
        check = """
import os,resource,sys,socket
sys.path.insert(0,sys.argv[1])
import worker_limits as limits
limits.enforce()
for key,cap in ((resource.RLIMIT_CPU,2),(resource.RLIMIT_AS,128*1024*1024),
                (resource.RLIMIT_FSIZE,1024*1024),(resource.RLIMIT_NOFILE,32)):
    soft,hard = resource.getrlimit(key)
    assert 0<soft<=hard<=cap
try:
    socket.socket()
except PermissionError:
    pass
else:
    raise AssertionError("network allowed")
with open("bounded","wb",buffering=0) as f:
    f.write(b"Z"*(1024*1024))
    try:
        f.write(b"Z")
    except OSError:
        pass
    else:
        raise AssertionError("unbounded file")
"""
        subprocess.run([sys.executable,"-ISB","-c",check,str(lab.ROOT)],cwd=self.root,
                       stdin=subprocess.DEVNULL,timeout=5,check=True)


if __name__=="__main__":
    unittest.main()
