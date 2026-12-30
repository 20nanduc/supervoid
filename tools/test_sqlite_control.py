"""Disposable store boundaries and issuer compatibility. No external app or model."""
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import patch
from uuid import uuid4

from supervoid import application_review as api
from supervoid.application_cli import persist
from supervoid.isolation import SQLiteControl

sys.path.insert(0,str(Path(__file__).resolve().parent))
import test_passive_lifecycle as tests


def seed():
    db = sqlite3.connect(":memory:")
    db.execute("CREATE TABLE review(status TEXT)")
    db.execute("INSERT INTO review VALUES ('DRAFT')")
    db.commit()
    return db


class StoreLimits(unittest.TestCase):
    def test_disk_seed_never_copied(self):
        with TemporaryDirectory() as folder,closing(sqlite3.connect(Path(folder)/"db")) as db:
            db.execute("CREATE TABLE other(x)")
            with self.assertRaises(ValueError):
                SQLiteControl(db)

    def test_pending_write_or_additional_store_never_copied(self):
        with closing(seed()) as db:
            db.execute("UPDATE review SET status='REVIEWED'")
            with self.assertRaises(ValueError):
                SQLiteControl(db)
            db.rollback()
            db.execute("ATTACH DATABASE ':memory:' AS other")
            with self.assertRaises(ValueError):
                SQLiteControl(db)

    def test_empty_or_oversized_seed_is_refused(self):
        with closing(sqlite3.connect(":memory:")) as db:
            with self.assertRaises(ValueError):
                SQLiteControl(db)
        with closing(seed()) as db,patch("supervoid.isolation.MAX_BYTES",1024):
            with self.assertRaises(ValueError):
                SQLiteControl(db)


class StoreFixture(tests.BoundReview):
    def setUp(self):
        super().setUp()
        super().prepare()
        self.seed = self.enterContext(closing(seed()))
        self.stores = {r:SQLiteControl(self.seed) for r in api.ROLES}
        for store in self.stores.values():
            self.addCleanup(store.close)
        self.lease_claims["stores"] = {r:s.store_sha256 for r,s in self.stores.items()}
        self.lease = self.issue("lease",self.lease_claims,owner=self.owner)
        self.bind["lease"] = self.lease
        self.binding = self.post(self.bind).json()["receipt"]
        self.folder = self.bridge.root/"draft"
        self.folder.mkdir()
        for name,value in (("connection",self.connection),("application-policy",self.policy),
                           ("application-plan",self.plan),("registration",self.receipt),("owner",self.owner),
                           ("lease",self.lease),("binding",self.binding)):
            persist(self.folder/(name+".json"),value)
        self.pins = dict(policy_sha256=api._digest(self.policy),expected_plan=api._digest(self.plan))

    def start(self,role="reporter"):
        store = self.stores[role]
        store.prepare(self.folder,role,**self.pins)
        return store

    def enter(self,role="reporter"):
        store = self.start(role)
        store.record_entry(store.connection,calls_before=api.ROLES.index(role),**self.claims["owner"][role])
        return store

    def end(self,role="reporter",observe=True):
        store = self.enter(role)
        db = store.connection
        self.assertEqual(db.execute("SELECT status FROM review").fetchone(),("DRAFT",))
        if role=="editor":
            db.execute("UPDATE review SET status='REVIEWED'")
            db.commit()
        store.record_exit(db,calls_after=api.ROLES.index(role)+1)
        if observe:
            persist(self.folder/(role+"-observation.json"),self.projection(role))
        return store



class Controls(StoreFixture):
    def test_actual_restore_and_signed_receipt_replay(self):
        started = int(time.time())
        states = {}
        for role in api.ROLES:
            store = self.end(role)
            db = store.connection
            self.assertEqual(db.execute("SELECT status FROM review").fetchone(),
                             ("DRAFT" if role=="reporter" else "REVIEWED",))
            record = store.restore(quiescent=True,revoked=False)
            self.assertFalse(store.quarantined)
            self.assertEqual(record["before_sha256"],record["restored_sha256"])
            self.assertEqual(record,json.loads((self.folder/(role+"-state.json")).read_bytes()))
            with self.assertRaises(sqlite3.ProgrammingError):
                db.execute("SELECT 1")
            states[role] = record
        self.assertNotEqual(states["reporter"]["store_sha256"],states["editor"]["store_sha256"])
        self.assertEqual(self.seed.execute("SELECT status FROM review").fetchone(),("DRAFT",))
        now = int(time.time())
        examiner = dict(started=started,ended=now,expectation_verified=True,lease=self.lease,binding=self.binding,
                        observations={role:self.projection(role) for role in api.ROLES})
        evidence = self.claims["examiner"]
        self.audit = api.audit_record(self.plan,self.receipt,self.claims["owner"]["instances"],
                                      evidence["reporter"],evidence["editor"])
        verified = self.issue("examiner",examiner,owner=self.owner,audit=self.audit)
        isolation = dict(self.claims["isolation"],released=now,lifecycle=states)
        result = self.issue("isolation",isolation,owner=self.owner,examiner=verified)
        self.assert_history(dict(request=self.plan,registration=self.receipt,owner=self.owner,
                                 examiner=verified,isolation=result))

    def test_different_store_or_wrong_subject(self):
        with self.assertRaises(ValueError):
            self.stores["reporter"].prepare(self.folder,"editor",**self.pins)
        self.assertTrue(self.stores["reporter"].quarantined)

    def test_wrong_subject(self):
        other = self.start()
        with self.assertRaises(ValueError):
            other.record_entry(other.connection,calls_before=0,**self.claims["owner"]["editor"])
        self.assertTrue(other.quarantined)

    def test_drift_before_entry(self):
        store = self.start()
        conn = store.connection
        conn.execute("UPDATE review SET status='OTHER'")
        conn.commit()
        with self.assertRaises(ValueError):
            store.record_entry(conn,calls_before=0,**self.claims["owner"]["reporter"])
        self.assertTrue(store.quarantined)

    def test_another_connection_with_identical_bytes_is_refused(self):
        store = self.start()
        with self.assertRaises(ValueError):
            store.record_entry(self.seed,calls_before=0,**self.claims["owner"]["reporter"])
        self.assertTrue(store.quarantined)

    def test_no_attached_database_and_no_excess_calls(self):
        store = self.enter()
        with self.assertRaises(sqlite3.DatabaseError):
            store.connection.execute("ATTACH DATABASE ':memory:' AS other")
        with self.assertRaises(ValueError):
            store.record_exit(store.connection,calls_after=2)
        self.assertTrue(store.quarantined)

    def test_stale_lease_and_missing_observation(self):
        store = self.end(observe=False)
        with self.assertRaises(FileNotFoundError):
            store.restore(quiescent=True,revoked=False)
        with self.assertRaises(FileNotFoundError):
            self.start("editor")
        self.assertTrue(store.quarantined and self.stores["editor"].quarantined)

    def test_lease_expires_before_entry(self):
        store = self.start()
        with patch("time.time",return_value=self.lease_claims["expires"]),self.assertRaises(ValueError):
            store.record_entry(store.connection,calls_before=0,**self.claims["owner"]["reporter"])
        self.assertTrue(store.quarantined)

    def test_post_exit_change_cannot_be_erased_by_restore(self):
        store = self.end()
        db = store.connection
        db.execute("UPDATE review SET status='LATE'")
        db.commit()
        with self.assertRaises(ValueError):
            store.restore(quiescent=True,revoked=False)
        self.assertTrue(store.quarantined)
        self.assertEqual(db.execute("SELECT status FROM review").fetchone(),("LATE",))
        self.assertFalse((self.folder/"reporter-state.json").exists())

    def test_lack_of_quiescence_and_revocation(self):
        store = self.end()
        with self.assertRaises(ValueError):
            store.restore(quiescent=False,revoked=False)
        self.assertTrue(store.quarantined)

    def test_revocation_blocks_later_role(self):
        store = self.end()
        self.assertTrue(store.restore(quiescent=True,revoked=True)["revoked"])
        with self.assertRaises(ValueError):
            self.start("editor")
        self.assertTrue(store.quarantined and self.stores["editor"].quarantined)

    def test_role_substitution_and_repeated_entry(self):
        store = self.end(observe=False)
        persist(self.folder/"reporter-observation.json",self.projection("editor"))
        with self.assertRaises(ValueError):
            store.restore(quiescent=True,revoked=False)
        self.assertTrue(store.quarantined)

    def test_repeated_entry(self):
        other = self.enter()
        with self.assertRaises(ValueError):
            other.record_entry(other.connection,calls_before=0,**self.claims["owner"]["reporter"])
        self.assertTrue(other.quarantined)


class GraphControls(StoreFixture):
    schema_mode = True

    def test_both_stores_with_observed_message_calls(self):
        import test_message_input as inputs
        from supervoid import application_cli, capture
        from supervoid_application.connection import project_request
        graph = inputs.compiled()
        value = project_request(self.connection,"private")
        scope = {key:self.policy[key] for key in api.SCOPE}
        submit = lambda packet:self.post(packet).json()["receipt"]
        session = (self.bridge.data,self.bridge.peer,scope,submit)
        for number,role in enumerate(api.ROLES):
            store = self.start(role)
            db = store.connection
            with patch.object(application_cli,"live",return_value=session):
                with capture.capture(self.folder,role,value,portal_cert="test",portal_port=7443,
                                     **self.pins) as cfg:
                    store.record_entry(db,calls_before=number,**self.claims["owner"][role])
                    graph.invoke(value,config=cfg)
                    store.record_exit(db,calls_after=number+1)
            # No facts about a commit are inferred from the passive echo.
            state = store.restore(quiescent=True,revoked=False)
            observed = json.loads((self.folder/(role+"-observation.json")).read_bytes())
            self.assertEqual(state["observation_sha256"],api._digest(observed))
            self.assertEqual(observed["matched_operations"],1)
        self.assertEqual(self.post(self.query).json()["receipt"]["state"],"pending")

    def setUp(self):
        import test_auto_connect as connect
        import test_message_input as inputs
        normal = connect.Contracts.as_schema
        schema = inputs.compiled().get_input_jsonschema()
        def as_messages(instance):
            normal(instance)
            instance.args.input_schema.write_text(json.dumps(schema))
        with patch.object(connect.Contracts,"as_schema",as_messages):
            super().setUp()


if __name__=="__main__":
    unittest.main()
