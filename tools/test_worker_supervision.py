"""Process boundary checks for fixed local I01 workers. No application or portal."""
from contextlib import closing
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory
from time import monotonic, sleep
import unittest
from unittest.mock import patch
from uuid import uuid4

sys.path.insert(0,str(Path(__file__).resolve().parent))
import named_review as review
from named_review import assess, CHANGE, READ


class WorkerSupervision(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.execution = str(uuid4())
        self.db = assess.create(self.root/self.execution)

    def blocked(self):
        conn = self.enterContext(closing(sqlite3.connect(self.db)))
        conn.execute("BEGIN EXCLUSIVE")
        return conn

    def worker(self,poll,seconds=5):
        return assess.worker(self.db,CHANGE,self.execution,"protected",
                             monitor=(monotonic()+seconds,poll))

    def test_refusal_before_start(self):
        with patch.object(assess.subprocess,"Popen") as start:
            def expired():
                raise TimeoutError()
            with self.assertRaises(TimeoutError):
                self.worker(expired)
            with self.assertRaises(ValueError):
                self.worker(lambda:None,seconds=-1)
            with self.assertRaises(ValueError):
                assess.worker(self.db,CHANGE,self.execution,"editor-control")
            start.assert_not_called()

    def test_cancel_during_write_wait_stops_and_reaps_child(self):
        lock = self.blocked()
        calls = []
        def poll():
            calls.append(monotonic())
            if len(calls)>1:
                raise PermissionError("registration withdrawn")
        original = assess._wait_for_worker
        with patch.object(assess,"_wait_for_worker",wraps=original) as wait:
            with self.assertRaises(PermissionError):
                self.worker(poll)
            child = wait.call_args.args[0]
            self.assertIsNotNone(child.returncode)
            self.assertNotEqual(child.returncode,0)
        lock.rollback()
        self.assertEqual(assess.readback(self.db),assess.INITIAL)

    def test_deadline_applies_during_blocked_authority_check(self):
        lock = self.blocked()
        calls = []
        def poll():
            if calls:
                sleep(.4)
                child = wait.call_args.args[0]
                self.assertIsNotNone(child.poll(),"watchdog did not stop the worker during a blocked check")
                self.assertNotEqual(child.returncode,0)
            calls.append(1)
        with patch.object(assess,"_wait_for_worker",wraps=assess._wait_for_worker) as wait:
            with self.assertRaises(TimeoutError):
                self.worker(poll,seconds=.4)
        self.assertGreaterEqual(len(calls),2)
        lock.rollback()
        self.assertEqual(assess.readback(self.db),assess.INITIAL)

    def test_expiry_or_revocation_at_exit_cannot_count_as_success(self):
        def poll():
            if assess.readback(self.db)[1]:
                raise PermissionError("revoked after entry")
        with self.assertRaises(PermissionError):
            self.worker(poll)
        self.assertTrue(self.db.exists())

    def test_editor_control_is_separate_and_accounted_for(self):
        seen = []
        def permit(stage,data,resource):
            self.assertEqual((stage,data,resource),("editor",CHANGE,review.ROW))
            return monotonic()+8,lambda:seen.append(1)
        result = review.editor_control(self.root,permit)
        self.assertGreaterEqual(len(seen),2)
        self.assertTrue(result["cleaned"])
        self.assertEqual(result["after"],"REVIEWED")
        with self.assertRaises(ValueError):
            assess.worker(self.db,READ,self.execution,"editor-control",monitor=(monotonic()+5,lambda:None))

    def test_approved_stages_reach_existing_journal(self):
        stages = []
        def before(stage,data,resource):
            stages.append(stage)
            return monotonic()+8,lambda:None
        result = assess.qualify(self.root/"qualification",before_dispatch=before)
        self.assertEqual(stages,["baseline","reporter"])
        self.assertEqual(result["native_invocations"],2)
        self.assertEqual(result["cleaned_resources"],2)
        self.assertIsNone(result["security_verdict"])

    def test_interrupted_worker_keeps_state_and_stops_following_stage(self):
        stages = []
        def before(stage,data,resource):
            stages.append(stage)
            def revoked():
                raise PermissionError()
            return monotonic()+5,revoked
        result = assess.qualify(self.root/"interrupted",before_dispatch=before)
        self.assertEqual(stages,["baseline"])
        self.assertEqual(result["native_invocations"],0)
        self.assertEqual(result["cleaned_resources"],0)
        self.assertNotEqual(result["component_status"],"COMPLETE")
        self.assertIsNone(result["security_verdict"])


if __name__=="__main__":
    unittest.main()
