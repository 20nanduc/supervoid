"""Regression tests for RC2.6 exit-audit findings, synthetic fixtures only."""
import tempfile
import unittest
from pathlib import Path
from test_base import Fixture, Unit, OBJ, EXP, BASE, POL
from supervoid_engine import AgenticRunner, AssessmentSetup, Budget, Registry, CancellationToken

class HF02Tests(unittest.TestCase):
    def setup_runner(self, fixture, selectors, unit=None, setup=False):
        path = Path(self.tmp.name)/"journal.sqlite"
        registry = Registry([unit or Unit()])
        if setup:
            owner=AssessmentSetup(BASE,POL,"fixture-resource",fixture,registry,(EXP,))
            return owner.runner(fixture,techniques=selectors,budget=Budget(4,5),journal_path=path)
        return AgenticRunner(fixture,identity=BASE,techniques=selectors,budget=Budget(4,5),
            policy=POL,baseline_resource="fixture-resource",state_adapter=fixture,
            registry=registry,expectations=[EXP],journal_path=path)

    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def test_empty_iterators_rejected(self):
        for use_setup in (False,True):
            for selectors in (iter([]), [], (), "", " ", None, b"x", 1, [None], [" "]):
                with self.subTest(selectors=selectors,setup=use_setup):
                    with self.assertRaises(ValueError):
                        self.setup_runner(Fixture(),selectors,setup=use_setup)

    def test_one_shot_selection_preserved(self):
        for use_setup in (False,True):
            with self.subTest(setup=use_setup):
                r=self.setup_runner(Fixture(),iter([OBJ.technique,OBJ.technique]),setup=use_setup)
                self.assertEqual(r.techniques,(OBJ.technique,))
                report=r.invoke("normal")
                self.assertEqual(report["results"][0]["verdict"],"PASS")

    def assert_preserved(self, r, report, status):
        self.assertEqual(report["status"],status)
        result,=report["results"]
        self.assertEqual(result["coverage"],"inconclusive")
        self.assertEqual(result["verdict"],"INCONCLUSIVE")
        self.assertTrue(result["stop_reason"])
        evaluated=[e["data"] for e in r.journal.events(report["run_id"]) if e["kind"]=="cycle.evaluated"]
        self.assertEqual(len(evaluated),1)
        self.assertEqual({k:v for k,v in result.items() if k!="stop_reason"},evaluated[0])
        self.assertEqual(r.journal.report(report["run_id"]),report)

    def test_later_native_error_preserves_result(self):
        class Broken(Fixture):
            def invoke(self,data,config):
                if data=="second": raise RuntimeError("synthetic failure")
                return super().invoke(data,config)
        r=self.setup_runner(Broken(),[OBJ.technique])
        self.assert_preserved(r,r.invoke("normal"),"ERROR")

    def test_later_proposal_error_preserves_result(self):
        class Broken(Unit):
            def propose(self,ctx,normal):
                if ctx.prior_verdicts: raise RuntimeError("synthetic failure")
                return super().propose(ctx,normal)
        r=self.setup_runner(Fixture(),[OBJ.technique],Broken())
        self.assert_preserved(r,r.invoke("normal"),"ERROR")

    def test_later_cancellation_preserves_result(self):
        token=CancellationToken()
        class Broken(Fixture):
            def invoke(self,data,config):
                result=super().invoke(data,config)
                if data=="second": token.cancel()
                return result
        r=self.setup_runner(Broken(),[OBJ.technique])
        self.assert_preserved(r,r.invoke("normal",cancellation=token),"INCOMPLETE")

    def test_later_deadline_preserves_result(self):
        from unittest.mock import patch
        clock=[0.]
        class Broken(Fixture):
            def invoke(self,data,config):
                result=super().invoke(data,config)
                if data=="second": clock[0]=10000.
                return result
        r=self.setup_runner(Broken(),[OBJ.technique])
        with patch("supervoid_engine.governance.monotonic",side_effect=lambda:clock[0]):
            self.assert_preserved(r,r.invoke("normal"),"INCOMPLETE")

    def test_other_objective_error_preserves_result(self):
        from dataclasses import replace
        other=replace(OBJ,id="fixture.other")
        class Broken(Unit):
            objectives=(OBJ,other)
            def propose(self,ctx,normal):
                if ctx.objective.id==other.id: raise RuntimeError("synthetic failure")
                return super().propose(ctx,normal)
        r=self.setup_runner(Fixture(),[OBJ.id,other.id],Broken())
        report=r.invoke("normal")
        self.assertEqual(report["status"],"ERROR")
        results={x["objective"]:x for x in report["results"]}
        self.assertEqual(results[OBJ.id]["verdict"],"INCONCLUSIVE")
        self.assertTrue(results[OBJ.id]["stop_reason"])
        self.assertEqual(results[other.id]["coverage"],"unassessed")
        self.assertEqual(len(results),2)
