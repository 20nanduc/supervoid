"""Mapping uses reported collector state without claiming observation proof."""
import sys
import unittest
from dataclasses import replace
from pathlib import Path
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from collected_mapping import propose_collected_observations
from contracts import ApplicationProfile, AssessmentDraft
from metadata_collector import CollectorSnapshot, MAX_LOSS_COUNT, MetadataCollector, RecordResult
from observation_mapping import EventCategory, MetadataEvent, RunContext
from workflow_mapping import (Choice, ObjectivePlan, Requirement, Step, propose_plan,
                              select_mappings, snapshot_id)


def uid(): return str(uuid4())


class CollectedMappingTests(unittest.TestCase):
    def setUp(self):
        app = ApplicationProfile("app", "v1", "input", "adapter")
        draft = AssessmentDraft(uid(), uid(), "candidate", "OBJ", "v1")
        objective = ObjectivePlan("OBJ", "v1", "p1", (Requirement("write", "action", "target"),),
                                  (Step("attempt", ("write",)),))
        self.base = propose_plan(draft, app, objective, [])
        self.context = RunContext(draft.project_id, draft.assessment_id, uid(), uid(), app,
                                  "OBJ", "v1", "p1", snapshot_id(self.base), "a" * 64)
        self.collector = MetadataCollector(self.context, capacity=1)
        self.event = MetadataEvent(self.context, uid(), 1, EventCategory.TOOL, "caller",
                                   "write", "action", "target", "record")
        self.assertEqual(self.collector.record(self.event), RecordResult.ACCEPTED)

    def proposal(self):
        return propose_collected_observations(self.base, self.collector.snapshot())

    def choice(self, result):
        return Choice(snapshot_id(result.reported.proposal_plan), "write", "write", "record")

    def test_gap_free_snapshot_remains_unverified_and_unassessed(self):
        result = self.proposal()
        self.assertEqual(result.loss_status, "no-loss-reported")
        self.assertEqual(result.reported.matching_event_ids, (self.event.event_id,))
        self.assertEqual(select_mappings(result.reported.proposal_plan, [self.choice(result)]).missing_requirements, ())
        self.assertFalse(result.observation_complete)
        self.assertFalse(result.independently_verified)
        self.assertEqual(result.readiness, "unassessed")
        self.assertFalse(result.execution_authorized)

    def test_loss_with_unchanged_trace_stales_old_choice(self):
        before = self.proposal()
        self.assertEqual(self.collector.record(self.event), RecordResult.REJECTED)
        after = self.proposal()
        self.assertEqual(before.snapshot.trace, after.snapshot.trace)
        self.assertEqual(after.snapshot.rejected, 1)
        self.assertEqual(after.loss_status, "reported-loss")
        self.assertNotEqual(snapshot_id(before.reported.proposal_plan), snapshot_id(after.reported.proposal_plan))
        with self.assertRaises(ValueError):
            select_mappings(after.reported.proposal_plan, [self.choice(before)])
        self.assertEqual(select_mappings(after.reported.proposal_plan, [self.choice(after)]).missing_requirements, ())

    def test_capacity_close_and_late_delivery_invalidate_prior_snapshots(self):
        first = self.proposal()
        second_event = replace(self.event, event_id=uid(), sequence=2)
        self.assertEqual(self.collector.record(second_event), RecordResult.FULL)
        full = self.proposal()
        closed = propose_collected_observations(self.base, self.collector.close())
        self.assertEqual(self.collector.record(second_event), RecordResult.CLOSED)
        late = self.proposal()
        self.assertEqual((full.snapshot.capacity_drops, late.snapshot.late_events), (1, 1))
        ids = {snapshot_id(value.reported.proposal_plan) for value in (first, full, closed, late)}
        self.assertEqual(len(ids), 4)
        self.assertEqual(closed.snapshot.late_events, 0)
        self.assertEqual(late.loss_status, "reported-loss")

    def test_bad_and_foreign_contexts_fail_closed(self):
        snapshot = self.collector.snapshot()
        for bad in (None, snapshot.trace, {}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                propose_collected_observations(self.base, bad)
        revised = propose_plan(self.base.draft, self.base.application, self.base.objective, [], context_digest="b" * 64)
        with self.assertRaises(ValueError): propose_collected_observations(revised, snapshot)
        for bad in (-1, MAX_LOSS_COUNT + 1, True, "0"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                replace(snapshot, rejected=bad)
        with self.assertRaises(ValueError): replace(snapshot, closed=1)
        with self.assertRaises(ValueError): replace(snapshot, late_events=1)

    def test_repeated_mapping_is_stable_but_not_a_trust_boundary(self):
        snapshot = self.collector.snapshot()
        one = propose_collected_observations(self.base, snapshot)
        two = propose_collected_observations(self.base, snapshot)
        self.assertEqual(one.reported, two.reported)
        # Public snapshots are constructible: counts and source are not authenticated.
        copied = CollectorSnapshot(snapshot.trace, 0, 0, 0, True)
        self.assertFalse(propose_collected_observations(self.base, copied).independently_verified)


if __name__ == "__main__": unittest.main()
