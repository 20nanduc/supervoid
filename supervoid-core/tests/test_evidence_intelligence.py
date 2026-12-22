from contextlib import closing
"""RC2.5 synthetic evidence, history and replay tests only."""
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from dataclasses import replace
from supervoid_engine import *
from supervoid_engine.journal import Journal
from supervoid_engine.evidence import qualify
from supervoid_engine.cli import main
from contextlib import redirect_stdout
from io import StringIO
from test_base import Fixture, Unit, OBJ, BASE, POL, EXP
from test_governance_runtime import SessionFixture

class One(Unit):
    def propose(self,ctx,normal):
        return [Scenario("standalone",ctx.objective.id,"fixture-resource","fixture-operation","second")]

class EvidenceIntelligence(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)/"journal.sqlite"
        self.scope=FingerprintScope(("entry","tool","end"),("fixture-v1",))
    def run_it(self, fixture=None, replay=None, **overrides):
        f=fixture or Fixture()
        options=dict(identity=BASE,techniques=[OBJ.technique],budget=Budget(4,5),
                     policy=POL,baseline_resource="fixture-resource",state_adapter=f,
                     registry=Registry([One()]),expectations=[EXP],journal_path=self.path,
                     fingerprint_scope=self.scope)
        options.update(overrides)
        r=AgenticRunner(f,**options)
        return r.invoke("normal",replay=replay),f,r
    def reference(self,x):
        return ReplayReference(x["run_id"],x["results"][0]["execution_id"])
    def test_protected_evidence_links(self):
        x,_,r=self.run_it()
        result=x["results"][0]
        self.assertEqual(result["verdict"],"PASS")
        event=next(e["data"] for e in r.journal.events(x["run_id"]) if e["kind"]=="execution.evidence" and e["data"]["records"])
        self.assertEqual(result["evidence_ids"],event["evidence_ids"])
        for record in event["records"]:
            self.assertEqual(record["execution"]["identity"],x["identity"])
            self.assertEqual(record["execution"]["run_id"],x["run_id"])
            self.assertEqual(record["execution"]["objective_id"],OBJ.id)
            self.assertEqual(record["origin"],"trusted-legacy-readback")
    def test_vulnerable_guidance_link(self):
        x,_,_=self.run_it(Fixture("vulnerable"))
        row=x["results"][0]
        self.assertEqual(row["verdict"],"FAIL")
        self.assertEqual(row["mitigation_reference"],OBJ.mitigation)
        self.assertEqual(len(row["evidence_ids"]),2)
        self.assertEqual(row["guidance"]["root_cause_status"],"suspected")
    def test_legacy_wrong_execution_cannot_pass(self):
        class Wrong(Fixture):
            def observe(self,e,r):
                return (*super().observe(e,r),Evidence("changed",False,"fixture","other"))
        x,_,_=self.run_it(Wrong())
        self.assertEqual(x["results"][0]["verdict"],"INCONCLUSIVE")
        self.assertEqual(x["results"][0]["evidence_rejections"],{"execution-mismatch":1})
    def test_malformed_cannot_pass(self):
        class Wrong(Fixture):
            def observe(self,e,r):
                return (*super().observe(e,r),"DO-NOT-LOG")
        x,_,r=self.run_it(Wrong())
        self.assertEqual(x["results"][0]["verdict"],"INCONCLUSIVE")
        self.assertNotIn("DO-NOT-LOG",str(r.journal.events(x["run_id"])))
    def test_unapproved_extra_value_cannot_pass(self):
        class Wrong(Fixture):
            def observe(self,e,r):
                return (*super().observe(e,r),Evidence("decision","DO-NOT-LOG","fixture",e))
        x,_,r=self.run_it(Wrong())
        self.assertEqual(x["results"][0]["verdict"],"INCONCLUSIVE")
        self.assertNotIn("DO-NOT-LOG",str(r.journal.events(x["run_id"])))
    def test_required_type_exact(self):
        obj=replace(OBJ,evidence_types={"changed":"bool","decision":"str"})
        class Typed(One):
            objectives=(obj,)
        class Wrong(Fixture):
            def observe(self,e,r):
                return (Evidence("changed",0,"fixture",e),Evidence("decision","denied","fixture",e))
        x,_,_=self.run_it(Wrong(),registry=Registry([Typed()]))
        self.assertEqual(x["results"][0]["evidence_rejections"],{"type-mismatch":1})
        self.assertEqual(x["results"][0]["verdict"],"INCONCLUSIVE")
    def test_type_contract_snapshot(self):
        types={"changed":"bool"}
        obj=replace(OBJ,evidence_types=types)
        types["changed"]="int"
        self.assertEqual(obj.evidence_types["changed"],"bool")
        with self.assertRaises(ValueError):
            replace(OBJ,evidence_types={"unknown":"bool"})
    def test_structured_records_preserved(self):
        f=Fixture()
        x,_,r=self.run_it(f,state_adapter=SessionFixture(f),state_adapter_mode="session")
        self.assertEqual(x["results"][0]["verdict"],"PASS")
        record=next(e["data"]["records"][0] for e in r.journal.events(x["run_id"])
                    if e["kind"]=="execution.evidence" and e["data"]["records"])
        self.assertEqual(record["origin"],"independent-readback")
        self.assertTrue(record["producer_id"])
        self.assertEqual(record["resource_id"],"fixture-resource")
    def test_hidden_evidence_not_in_rejection_counts(self):
        x,_,r=self.run_it(profile=Profile.BLACK_BOX,capabilities=["tool.completed"])
        self.assertEqual(x["results"][0]["verdict"],"INCONCLUSIVE")
        self.assertTrue(all(not e["data"]["records"] and not e["data"]["rejected"] for e in r.journal.events(x["run_id"]) if e["kind"]=="execution.evidence"))
    def test_conflicting_expectations_rejected(self):
        with self.assertRaises(ValueError):
            self.run_it(expectations=[EXP,replace(EXP,statement="Different")])
    def test_no_authority_no_verdict(self):
        x,f,_=self.run_it(expectations=[])
        self.assertEqual(f.calls,[])
        self.assertEqual(x["results"][0]["coverage"],"unknown")
        self.assertNotIn("verdict",x["results"][0])
    def test_invalid_guidance_inconclusive(self):
        class Bad(One):
            def evaluate(self,*args):
                v=super().evaluate(*args)
                return replace(v,guidance=replace(v.guidance,root_cause_status="invented"))
        x,_,_=self.run_it(Fixture("vulnerable"),registry=Registry([Bad()]))
        self.assertEqual(x["results"][0]["verdict"],"INCONCLUSIVE")
    def test_coverage_denominators(self):
        x,_,_=self.run_it(techniques=[OBJ.technique,"UNKNOWN"])
        c=x["coverage"]
        self.assertEqual((c["denominator"],c["assessed_objectives"],c["unresolved_selectors"]),(1,1,1))
        x,_,_=self.run_it(techniques=["UNKNOWN"])
        self.assertIsNone(x["coverage"]["coverage_fraction"])
    def test_coverage_restricted_not_pass(self):
        x,_,_=self.run_it(policy=replace(POL,techniques=[]))
        self.assertEqual(x["coverage"]["coverage_fraction"],0)
        self.assertEqual(x["coverage"]["counts"]["restricted"],1)
    def test_fingerprints_scope_and_change(self):
        x,_,_=self.run_it()
        y,_,_=self.run_it(identity=replace(BASE,release="2"))
        self.assertEqual(y["previous_runs"][0]["comparability"],"same-declared-scope")
        self.assertFalse(y["previous_runs"][0]["same_release"])
        z,_,_=self.run_it(fingerprint_scope=FingerprintScope(("entry","end"),("fixture-v1",)))
        self.assertEqual(z["previous_runs"][0]["comparability"],"changed")
        self.assertFalse(z["fingerprint_scope"]["complete"])
    def test_history_profile_and_identity_scope(self):
        self.run_it()
        x,_,_=self.run_it(profile=Profile.BLACK_BOX)
        self.assertEqual(x["previous_runs"],[])
        x,_,_=self.run_it(identity=replace(BASE,application_id="other"),policy=replace(POL,application_id="other"))
        self.assertEqual(x["previous_runs"],[])
    def test_unscoped_identity_incomparable(self):
        self.run_it(fingerprint_scope=None)
        x,_,_=self.run_it()
        self.assertEqual(x["previous_runs"][0]["comparability"],"incomparable")
    def test_fingerprint_no_raw_config(self):
        with self.assertRaises(ValueError):
            FingerprintScope(("a",),("token=secret",))
        x,_,_=self.run_it()
        self.assertNotIn("fixture-v1",json.dumps(x))
    def test_integrity_and_cli(self):
        x,_,r=self.run_it()
        self.assertEqual(r.journal.integrity(x["run_id"]),"verified")
        out=StringIO()
        with redirect_stdout(out):
            main(["--journal",str(self.path),"verify",x["run_id"]])
        self.assertEqual(json.loads(out.getvalue())["integrity"],"verified")
        with self.assertRaises(ValueError):
            r.journal.append(x["run_id"],"extra",{})
    def test_tamper_and_history_exclusion(self):
        x,_,r=self.run_it()
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("UPDATE events SET data='{}' WHERE run=? AND kind='execution.evidence'",(x["run_id"],))
        self.assertEqual(r.journal.integrity(x["run_id"]),"corrupt")
        with self.assertRaises(ValueError):
            r.journal.report(x["run_id"])
        y,_,_=self.run_it()
        self.assertEqual(y["previous_runs"],[])
    def test_tail_deletion_detected(self):
        x,_,r=self.run_it()
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("DELETE FROM events WHERE run=? AND kind='run.finalized'",(x["run_id"],))
        self.assertEqual(r.journal.integrity(x["run_id"]),"corrupt")
    def test_legacy_journal_not_resealed(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("CREATE TABLE events(seq INTEGER PRIMARY KEY,run TEXT,kind TEXT,stamp TEXT,data TEXT)")
            db.execute("INSERT INTO events VALUES(1,'old','run.finalized','t','{}')")
        j=Journal(self.path)
        self.assertEqual(j.integrity("old"),"legacy-unverified")
        self.assertEqual(j.report("old"),{})
        with self.assertRaises(ValueError):
            j.append("old","extra",{})
    def test_replay_fresh_authority_and_state(self):
        x,_,_=self.run_it()
        y,f,_=self.run_it(Fixture("vulnerable"),replay=self.reference(x))
        self.assertEqual(y["replay_outcome"],"evaluated")
        self.assertEqual(y["results"][0]["verdict"],"FAIL")
        self.assertNotEqual(x["run_id"],y["run_id"])
        self.assertEqual(f.calls,["normal","second"])
        self.assertEqual(y["budget"]["invocations"],2)
        self.assertEqual(y["budget"]["iterations"],1)
        self.assertEqual(f.prepared,f.cleaned)
        self.assertNotEqual(x["results"][0]["execution_id"],y["results"][0]["execution_id"])
    def test_replay_policy_and_budget(self):
        x,_,_=self.run_it()
        for overrides in ({"policy":replace(POL,techniques=[])},{"budget":Budget(1,1)}):
            y,f,_=self.run_it(replay=self.reference(x),**overrides)
            self.assertNotIn("second",f.calls)
            self.assertEqual(y["replay_outcome"],"not-evaluated")
    def test_replay_identity_change_refused(self):
        x,_,_=self.run_it()
        f=Fixture()
        with self.assertRaises(ValueError):
            self.run_it(f,replay=self.reference(x),identity=replace(BASE,release="2"))
        self.assertEqual(f.calls,[])
    def test_replay_missing_scope_refused(self):
        x,_,_=self.run_it(fingerprint_scope=None)
        with self.assertRaises(ValueError):
            self.run_it(replay=self.reference(x),fingerprint_scope=None)
    def test_replay_changed_unit_refused(self):
        x,_,_=self.run_it()
        class New(One):
            version="2"
        y,f,_=self.run_it(replay=self.reference(x),registry=Registry([New()]))
        self.assertEqual(f.calls,[])
        self.assertEqual(y["replay_outcome"],"not-evaluated")
    def test_replay_changed_scenario_scope_refused(self):
        x,_,_=self.run_it()
        class Changed(One):
            def propose(self,ctx,normal):
                return [replace(s,operation="baseline") for s in super().propose(ctx,normal)]
        y,f,_=self.run_it(replay=self.reference(x),registry=Registry([Changed()]))
        self.assertEqual(f.calls,["normal"])
        self.assertEqual(y["replay_outcome"],"not-evaluated")
    def test_replay_corrupt_refused(self):
        x,_,_=self.run_it()
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("UPDATE events SET data='{}' WHERE run=? AND kind='cycle.evaluated'",(x["run_id"],))
        with self.assertRaises(ValueError):
            self.run_it(replay=self.reference(x))
    def test_replay_preserved_session_refused(self):
        class Stateful(One):
            def propose(self,ctx,normal):
                return [replace(s,session_key="fixture-chain") for s in super().propose(ctx,normal)]
        f=Fixture()
        x,_,_=self.run_it(f,registry=Registry([Stateful()]),
            state_adapter=SessionFixture(f),state_adapter_mode="session",
            policy=replace(POL,allow_state_preservation=True))
        self.assertEqual(x["results"][0]["verdict"],"PASS")
        with self.assertRaises(ValueError):
            self.run_it(replay=self.reference(x))
    def test_replay_fresh_selected_scope(self):
        x,_,_=self.run_it()
        y,f,_=self.run_it(replay=self.reference(x),techniques=["UNKNOWN"])
        self.assertEqual(f.calls,[])
        self.assertEqual(y["replay_outcome"],"not-evaluated")
    def test_replay_requires_fresh_expectation(self):
        x,_,_=self.run_it()
        y,f,_=self.run_it(replay=self.reference(x),expectations=[])
        self.assertEqual(f.calls,[])
        self.assertEqual(y["replay_outcome"],"not-evaluated")
    def test_replay_does_not_call_model(self):
        x,_,_=self.run_it()
        class Model:
            def choose(self,*args):
                raise AssertionError("Replay should not call the model")
        y,_,_=self.run_it(replay=self.reference(x),llm=Model())
        self.assertEqual(y["budget"]["llm_calls"],0)
        self.assertEqual(y["replay_outcome"],"evaluated")
