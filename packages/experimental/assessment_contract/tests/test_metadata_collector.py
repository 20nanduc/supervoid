import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from uuid import uuid4
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from contracts import ApplicationProfile
from metadata_collector import MetadataCollector, RecordResult
from observation_mapping import EventCategory, MetadataEvent, RunContext, propose_reported_observations
from workflow_mapping import ObjectivePlan, Requirement, Step, propose_plan, snapshot_id
from contracts import AssessmentDraft


def uid(): return str(uuid4())


class MetadataCollectorTests(unittest.TestCase):
    def setUp(self):
        self.app=ApplicationProfile('app','v1','input','adapter')
        self.draft=AssessmentDraft(uid(),uid(),'test','OBJ','v1')
        objective=ObjectivePlan('OBJ','v1','p1',(Requirement('write','action','target'),),(Step('one',('write',)),))
        self.base=propose_plan(self.draft,self.app,objective,[])
        self.ctx=RunContext(self.draft.project_id,self.draft.assessment_id,uid(),uid(),self.app,
                            'OBJ','v1','p1',snapshot_id(self.base),'a'*64)

    def event(self,seq):
        return MetadataEvent(self.ctx,uid(),seq,EventCategory.TOOL,'adapter','write','action','target','resource')

    def test_snapshot_is_immutable_and_close_refuses_later_events(self):
        collector=MetadataCollector(self.ctx); first=self.event(1)
        self.assertEqual(collector.record(first),RecordResult.ACCEPTED)
        before=collector.snapshot(); collector.record(self.event(2)); end=collector.close()
        self.assertEqual(len(before.trace.events),1);self.assertEqual(len(end.trace.events),2)
        self.assertEqual(collector.close(),end)
        self.assertEqual(collector.record(self.event(3)),RecordResult.CLOSED)
        self.assertEqual(end.late_events,0)
        self.assertEqual(collector.snapshot().late_events,1)
        self.assertFalse(end.observation_complete);self.assertFalse(end.independently_verified)
        self.assertFalse(end.execution_authorized)
        self.assertEqual(propose_reported_observations(self.base,end.trace).readiness,'unassessed')

    def test_duplicate_foreign_out_of_order_and_capacity_are_visible(self):
        collector=MetadataCollector(self.ctx,capacity=1);event=self.event(2)
        self.assertEqual(collector.record(event),RecordResult.ACCEPTED)
        self.assertEqual(collector.record(event),RecordResult.REJECTED)
        foreign=replace(event,context=replace(self.ctx,run_id=uid()),event_id=uid())
        self.assertEqual(collector.record(foreign),RecordResult.REJECTED)
        self.assertEqual(collector.record(self.event(1)),RecordResult.REJECTED)
        self.assertEqual(collector.record(self.event(3)),RecordResult.FULL)
        snap=collector.snapshot()
        self.assertEqual((snap.rejected,snap.capacity_drops),(3,1))
        self.assertEqual(snap.trace.sequence_gaps,((1,1),))
        self.assertFalse(snap.observation_complete)

    def test_concurrent_duplicate_delivery_is_accepted_once(self):
        collector=MetadataCollector(self.ctx);event=self.event(1)
        with ThreadPoolExecutor(max_workers=4) as pool:
            results=list(pool.map(collector.record,[event]*16))
        self.assertEqual(results.count(RecordResult.ACCEPTED),1)
        self.assertEqual(results.count(RecordResult.REJECTED),15)
        self.assertEqual(len(collector.snapshot().trace.events),1)

    def test_configuration_and_untrusted_input_refused(self):
        for capacity in (0,513,True,'2'):
            with self.subTest(capacity=capacity),self.assertRaises(ValueError):
                MetadataCollector(self.ctx,capacity=capacity)
        collector=MetadataCollector(self.ctx)
        self.assertEqual(collector.record({'payload':'secret'}),RecordResult.REJECTED)
        self.assertEqual(collector.snapshot().rejected,1)


if __name__=='__main__': unittest.main()
