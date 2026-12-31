"""Installed SDK and scoped API regression tests. Disposable metadata and in-memory graphs."""
import asyncio
import time
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import json
from pathlib import Path
import sys
from typing import TypedDict
import unittest
from unittest.mock import patch
from uuid import uuid4

from supervoid import application_cli, application_review as api
from supervoid.capture import capture, retry_close
from supervoid.application_cli import live as original_login
from supervoid_application.evidence import canonical

sys.path.insert(0,str(Path(__file__).resolve().parent))
from test_passive_lifecycle import BoundReview


class CaptureFixture(BoundReview):
    def setUp(self):
        super().setUp()
        self.prepare()
        self.bound = self.post(self.bind).json()["receipt"]
        self.start = dict(self.bind,action="open-capture",binding=self.bound,role="reporter",digest=None)
        self.folder = self.bridge.root/"draft"
        self.folder.mkdir()
        for name,value in (("connection",self.connection),("application-policy",self.policy),
                           ("application-plan",self.plan),("registration",self.receipt),("owner",self.owner),
                           ("lease",self.lease),("binding",self.bound)):
            (self.folder/(name+".json")).write_bytes(canonical(value))
        self.opts = dict(policy_sha256=api._digest(self.policy),expected_plan=api._digest(self.plan),
                         portal_port=7443,portal_cert="unused")
        self.submitted = []
        self.scope = {k:self.policy[k] for k in api.SCOPE}
        self.login = self.enterContext(patch.object(application_cli,"live",
            return_value=(self.bridge.data,self.bridge.peer,self.scope,self.submit)))

    def align_fixture_clock(self):
        # complete() represents both synthetic controls at a single instant.
        self.enterContext(patch("time.time",return_value=int(time.time())))

    def submit(self,packet):
        self.submitted.append(packet)
        return self.post(packet).json()["receipt"]

    def stored(self,role="reporter"):
        raw = (self.folder/(role+"-observation.json")).read_bytes()
        self.assertNotIn(b"private",raw)
        self.assertNotIn(b"setReviewStatus",raw)
        self.assertNotIn(b"private",canonical(self.submitted))
        return json.loads(raw)

    def close(self,digest,role="reporter"):
        return dict(self.start,role=role,action="close-capture",digest=digest)


class CaptureAPI(CaptureFixture):
    def test_inspect_is_read_only_and_rechecks_the_owner_and_nonce(self):
        query = dict(self.query,action="inspect")
        self.post(self.start)
        status = self.post(query,scope="projects:read").json()["receipt"]
        self.assertFalse(status["execution_authorized"])
        self.assertIsNone(status["security_verdict"])
        self.assertNotIn("reservation",self.post(self.query).json()["receipt"])
        reservation = status["reservation"]
        self.assertEqual(reservation["lease_sha256"],api._digest(self.lease))
        self.assertIsNone(reservation["captures"]["reporter"]["closed"])
        self.assertNotIn("editor",reservation["captures"])
        self.post(query,404,path=self.path.replace(self.plan["assessment_id"],str(uuid4())))
        self.post(dict(query,registration=dict(self.receipt,nonce="0"*64)),400)
        self.post(self.start,409)
        with self.portal.db.connection() as db:
            db.execute("DELETE FROM project_member WHERE project_id=?",(self.portal.pid,))
        self.post(query,404)

    def test_disjoint_signed_execution_and_capture_windows_cannot_sync(self):
        packet = self.complete()
        timestamp = packet["examiner"]["statement"]["ended"]
        credential = self.portal.h(scope="projects:read projects:write")
        with patch.object(self.portal,"h",return_value=credential), patch("time.time",return_value=timestamp+10):
            for role in api.ROLES:
                self.post(dict(self.start,role=role))
                item = packet["examiner"]["statement"]["observations"][role]
                self.post(self.close(api._digest(item),role))
            self.post(packet,409)
            self.assertEqual(self.post(self.query).json()["receipt"]["state"],"pending")

    def test_corrupt_or_reordered_status_never_qualifies(self):
        self.post(self.start)
        session = self.login.return_value
        valid = self.post(dict(self.query,action="inspect")).json()["receipt"]
        for invalid in ("extra","closed","foreign","skipped","lost","stale"):
            bad = deepcopy(valid)
            rows = bad["reservation"]["captures"]
            if invalid=="extra":
                rows["reporter"]["raw_input"] = "private"
            elif invalid=="closed":
                rows["reporter"]["closed"] = rows["reporter"]["opened"]
            elif invalid=="foreign":
                bad["request_sha256"] = "a"*64
            elif invalid=="skipped":
                rows["editor"] = rows.pop("reporter")
            elif invalid=="lost":
                del bad["reservation"]
            else:
                rows["reporter"]["opened"] = self.bound["bound_at"]-1
            with self.subTest(invalid=invalid), self.assertRaises((ValueError,KeyError)):
                application_cli.registration_status(self.plan,self.receipt,self.policy,(*session[:3],lambda q:bad))

    def test_exactly_one_open_under_contention(self):
        def attempt(_):
            return self.client.post(self.path,content=canonical(self.start),headers=self.portal.h(scope="projects:read projects:write")|
                {"x-supervoid-challenge":"b"*64,"content-type":"application/json"}).status_code
        with ThreadPoolExecutor(max_workers=3) as pool:
            self.assertEqual(sorted(pool.map(attempt,range(3))),[200,409,409])

    def test_cannot_skip_controls_or_substitute_issuer_records(self):
        packet = self.complete()
        self.post(dict(self.start,role="editor"),409)
        self.post(self.close("a"*64),409)
        self.post(self.start)
        self.post(dict(self.start,role="editor"),409)
        self.post(packet,409)
        self.post(self.close("a"*64))
        self.post(self.close("b"*64),409)
        self.post(dict(self.start,role="editor"))
        self.post(self.close("c"*64,"editor"))
        self.post(packet,409)
        self.assertEqual(self.post(self.query).json()["receipt"]["state"],"pending")

    def test_signed_report_matches_and_history_rechecks_both_observations(self):
        self.align_fixture_clock()
        packet = self.complete()
        for role in api.ROLES:
            self.post(dict(self.start,role=role))
            item = packet["examiner"]["statement"]["observations"][role]
            self.post(self.close(api._digest(item),role))
        self.assert_history(packet)
        self.post(self.start,409)
        lookup = dict(action="recover-report",run_id=self.plan["run_id"],policy_sha256=api._digest(self.policy),
                      report_sha256=api._digest(api.report(packet,self.policy)))
        self.assertEqual(self.post(lookup).json()["receipt"]["packet"],packet)
        with self.portal.db.connection() as db:
            db.execute("UPDATE observation_capture SET digest=? WHERE role='editor'",("f"*64,))
        self.post(self.query,409)
        self.post(lookup,409)
        self.assertEqual(self.client.get(self.path,headers=self.portal.h()).status_code,409)

    def test_stale_foreign_and_cancelled(self):
        self.post(self.start,403,scope="projects:read")
        self.post(self.start,404,path=self.path.replace(self.plan["assessment_id"],str(uuid4())))
        self.post(dict(self.start,binding=dict(self.bound,signature="0"*512)),400)
        self.post(dict(self.start,digest="c"*64),400)
        self.post(dict(self.start,role="admin"),400)
        with patch("time.time",return_value=self.lease_claims["expires"]):
            with self.assertRaises(ValueError):
                with capture(self.folder,"reporter","private",**self.opts):
                    self.fail()
        self.post(self.start)
        self.post(dict(self.query,action="cancel"))
        self.post(self.close("d"*64),400)
        self.post(dict(self.start,role="editor"),400)

    def test_revoked_during_capture(self):
        self.post(self.start)
        with self.portal.db.connection() as db:
            db.execute("DELETE FROM project_member WHERE project_id=?",(self.portal.pid,))
        self.post(self.close("d"*64),404)
        self.post(dict(self.start,role="editor"),404)


class Native(CaptureFixture):
    def test_native_metadata_and_retry_after_lost_reply(self):
        def lost(packet):
            result = self.submit(packet)
            if packet["action"]=="close-capture":
                raise TimeoutError()
            return result
        self.login.return_value = (*self.login.return_value[:3],lost)
        with self.assertRaises(TimeoutError):
            with capture(self.folder,"reporter","private",**self.opts) as recorder:
                recorder.record("lifecycle.start")
                recorder.record("tool.started","setReviewStatus","task")
                recorder.record("tool.completed",native_id="task")
                recorder.record("lifecycle.end")
        item = self.stored()
        self.assertTrue(item["balanced"])
        self.assertEqual(item["matched_operations"],1)
        self.login.return_value = (*self.login.return_value[:3],self.submit)
        with self.assertRaises(ValueError):
            retry_close(self.folder,"reporter",observation_sha256="0"*64,**self.opts)
        retry_close(self.folder,"reporter",observation_sha256=api._digest(item),**self.opts)
        with self.assertRaises(ValueError):
            with capture(self.folder,"reporter","private",**self.opts):
                self.fail("local replay")
        self.assertEqual([x["action"] for x in self.submitted],["open-capture","close-capture","close-capture"])

    def test_retry_refuses_malformed_metadata_even_with_matching_digest(self):
        path = self.folder/"reporter-observation.json"
        record = self.projection("reporter")
        self.post(self.start)
        for changes in (dict(event_count=True),dict(matched_operations=999),
                        dict(balanced=1),dict(raw="private"),dict(events_sha256="0"*64)):
            invalid = dict(record,**changes)
            path.write_bytes(canonical(invalid))
            with self.assertRaises(ValueError):
                retry_close(self.folder,"reporter",observation_sha256=api._digest(invalid),**self.opts)
        self.login.assert_not_called()
        self.assertFalse(self.submitted)

    def test_live_checks_installation_before_credential(self):
        from types import SimpleNamespace
        options = SimpleNamespace(portal_cert="unused",token_stdin=False)
        # Exercise the actual credential boundary without requesting a login.
        with (patch.object(application_cli,"read_local",return_value=b"public certificate"),
              patch.object(application_cli,"installation",return_value="1"*64),
              patch.object(application_cli,"_credential") as prompt,
              self.assertRaises(ValueError)):
            original_login(options,expected_installation="2"*64)
        prompt.assert_not_called()

    def test_pinned_review_rejects_foreign_draft_or_key_before_credential(self):
        from types import SimpleNamespace
        leaf = self.folder/"public"
        leaf.write_bytes(b"public certificate")
        options = SimpleNamespace(action="review",directory=self.folder,portal_cert=leaf,
            policy_sha256=self.opts["policy_sha256"],project_id=self.plan["project_id"],
            assessment_id=self.plan["assessment_id"],token_stdin=False)
        with (patch.object(application_cli,"installation",return_value="1"*64),
              patch.object(application_cli,"_credential") as prompt):
            with self.assertRaises(ValueError):
                original_login(options)
            options.assessment_id = str(uuid4())
            with self.assertRaises(ValueError):
                original_login(options)
            prompt.assert_not_called()

    def test_ambiguous_start_is_consumed(self):
        def lost(packet):
            self.submit(packet)
            raise TimeoutError()
        self.login.return_value = (*self.login.return_value[:3],lost)
        with self.assertRaises(TimeoutError):
            with capture(self.folder,"reporter","private",**self.opts):
                self.fail()
        self.post(self.start,409)
        self.post(dict(self.start,role="editor"),409)

    def test_local_drift_foreign_login_and_replaced_policy(self):
        with self.assertRaises(ValueError):
            with capture(self.folder,"reporter",{"foreign":"private"},**self.opts):
                self.fail()
        self.login.assert_not_called()
        self.scope["principal_sha256"] = "1"*64
        with self.assertRaises(ValueError):
            with capture(self.folder,"reporter","private",**self.opts):
                self.fail()
        self.scope["principal_sha256"] = self.policy["principal_sha256"]
        with self.assertRaises(ValueError):
            with capture(self.folder,"reporter","private",**self.opts):
                (self.folder/"application-policy.json").write_bytes(b"{}")
        self.assertEqual(len(self.submitted),1)

    def test_application_error_survives_lost_close(self):
        def lost(packet):
            if packet["action"]=="close-capture":
                raise TimeoutError()
            return self.submit(packet)
        self.login.return_value = (*self.login.return_value[:3],lost)
        with self.assertRaisesRegex(RuntimeError,"private") as raised:
            with capture(self.folder,"reporter","private",**self.opts):
                raise RuntimeError("private")
        self.assertIn("could not confirm",raised.exception.__notes__[0])
        self.assertEqual(self.stored()["status"],"ERROR")


class Graph(CaptureFixture):
    schema_mode = True

    def graph(self):
        from langchain_core.tools import tool
        from langchain_core.runnables import RunnableConfig
        from langgraph.graph import StateGraph, START, END
        class State(TypedDict):
            message: str
        @tool("setReviewStatus")
        def echo(message: str) -> str:
            """Return the supplied text in memory."""
            return message+"!"
        def update(state,config: RunnableConfig):
            return {"message":echo.invoke({"message":state["message"]},config=config)}
        builder = StateGraph(State)
        builder.add_node("update",update)
        builder.add_edge(START,"update")
        builder.add_edge("update",END)
        return builder.compile()

    def test_actual_callbacks_preserve_native_config_result_and_scope(self):
        from langchain_core.callbacks import BaseCallbackHandler
        observed = []
        class Existing(BaseCallbackHandler):
            def on_chain_start(self, serialized, inputs, **kw):
                if kw["parent_run_id"] is None:
                    observed.append(kw["run_id"])
        caller = Existing()
        config = dict(run_id=uuid4(),callbacks=[caller],metadata={"private":"value"},
                      configurable={"thread_id":"private-id","checkpoint_ns":""})
        graph = self.graph()
        value = dict(message="private input")
        ordinary = graph.invoke(value,config=config)
        original = deepcopy(config)
        original["callbacks"] = [caller]
        with capture(self.folder,"reporter",value,config=config,**self.opts) as attached:
            self.assertIs(attached["callbacks"][0],caller)
            self.assertIsNot(attached["callbacks"],config["callbacks"])
            self.assertEqual(graph.invoke(value,config=attached),ordinary)
        self.assertEqual(config,original)
        self.assertEqual(observed,[config["run_id"]]*2)
        row = self.stored()
        self.assertEqual((row["status"],row["balanced"],row["matched_operations"]),("COMPLETE",True,1))
        self.assertEqual(self.submitted[1]["digest"],api._digest(row))
        self.assertEqual(self.login.call_args.kwargs["expected_installation"],self.policy["installation_sha256"])

    def test_async_and_streaming_native_invocation(self):
        graph = self.graph()
        value = dict(message="private")
        with capture(self.folder,"reporter",value,**self.opts) as cfg:
            self.assertEqual(asyncio.run(graph.ainvoke(value,config=cfg)),{"message":"private!"})
        with capture(self.folder,"editor",value,**self.opts) as cfg:
            self.assertTrue(list(graph.stream(value,config=cfg)))
        for role in api.ROLES:
            row = self.stored(role)
            self.assertEqual((row["status"],row["balanced"],row["matched_operations"]),("COMPLETE",True,1))

    def test_mismatch_ignored_callbacks_and_second_root_cannot_pass(self):
        graph = self.graph()
        value = dict(message="private")
        with capture(self.folder,"reporter",value,**self.opts) as cfg:
            graph.invoke({"message":"different"},config=cfg)
        self.assertEqual(self.stored()["status"],"INCOMPLETE")
        with capture(self.folder,"editor",value,**self.opts) as cfg:
            graph.invoke(value,config=cfg)
            graph.invoke(value,config=cfg)
        self.assertEqual(self.stored("editor")["status"],"INCOMPLETE")

    def test_same_callback_records_are_replayed_by_the_signed_examiner(self):
        self.align_fixture_clock()
        graph = self.graph()
        value = dict(message="private")
        for role in api.ROLES:
            with capture(self.folder,role,value,**self.opts) as cfg:
                graph.invoke(value,config=cfg)
        with patch.object(self,"projection",side_effect=self.stored):
            packet = self.complete()
        self.assert_history(packet)

    def test_unexpected_model_event_blocks_complete_coverage(self):
        value = dict(message="private")
        with capture(self.folder,"reporter",value,**self.opts) as cfg:
            cfg["callbacks"][-1].on_chat_model_start(None,["private"])
            self.graph().invoke(value,config=cfg)
        self.assertEqual(self.stored()["status"],"INCOMPLETE")

    def test_actual_langgraph_interrupt_is_not_complete(self):
        from langgraph.graph import StateGraph, START, END
        from langgraph.types import interrupt
        class State(TypedDict):
            message: str
        builder = StateGraph(State)
        builder.add_node("pause",lambda _: {"message":interrupt("private")})
        builder.add_edge(START,"pause")
        builder.add_edge("pause",END)
        graph = builder.compile()
        value = dict(message="private")
        with capture(self.folder,"reporter",value,**self.opts) as cfg:
            self.assertIn("__interrupt__",graph.invoke(value,config=cfg))
        self.assertIn(self.stored()["status"],("INTERRUPTED","INCOMPLETE"))

    def test_wrong_parent_and_interrupt(self):
        value = dict(message="private")
        for role in api.ROLES:
            with capture(self.folder,role,value,**self.opts) as cfg:
                cb = cfg["callbacks"][-1]
                root = uuid4()
                cb.on_chain_start(None,value,run_id=root)
                if role=="reporter":
                    cb.on_tool_start({"name":"setReviewStatus"},"",run_id=uuid4(),parent_run_id=uuid4())
                    cb.on_chain_end({},run_id=root)
                else:
                    cb.on_chain_end({"__interrupt__":["private"]},run_id=root)
        self.assertEqual(self.stored()["status"],"INCOMPLETE")
        self.assertEqual(self.stored("editor")["status"],"INTERRUPTED")

    def test_missing_events_and_task_cancellation(self):
        value = dict(message="private")
        with capture(self.folder,"reporter",value,**self.opts):
            pass
        self.assertEqual(self.stored()["status"],"INCOMPLETE")
        with self.assertRaises(asyncio.CancelledError):
            with capture(self.folder,"editor",value,**self.opts):
                raise asyncio.CancelledError()
        self.assertEqual(self.stored("editor")["status"],"INTERRUPTED")


if __name__=="__main__":
    unittest.main()
