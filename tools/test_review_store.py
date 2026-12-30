"""Refusal and recovery checks for the private, synthetic portal."""
from contextlib import closing
import os
from pathlib import Path
import shutil
import sqlite3
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parent))
from review_workspace import review_store as store


class StoreTests(unittest.TestCase):
    def setUp(self):
        root = TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.parent = Path(root.name)
        self.home = store.initialize(self.parent/"review home")

    def refused(self, folder):
        with self.assertRaises((OSError,ValueError,sqlite3.Error)):
            with store.open_store(folder):
                self.fail("invalid workspace was served")

    def test_no_adoption_reinitialization_or_silent_replacement(self):
        self.refused(self.parent/"absent")
        self.assertFalse((self.parent/"absent").exists())
        with self.assertRaises(FileExistsError):
            store.initialize(self.home)
        (self.home/store.DB).unlink()
        self.refused(self.home)
        self.assertFalse((self.home/store.DB).exists())

    def test_wrong_key_or_copied_installation(self):
        copied = shutil.copytree(self.home,self.parent/"copy")
        self.refused(copied)
        other = store.initialize(self.parent/"other")
        (self.home/store.KEY).write_bytes((other/store.KEY).read_bytes())
        self.refused(self.home)

    def test_schema_drift_and_unsupported_version(self):
        with closing(sqlite3.connect(self.home/store.DB)) as db:
            db.execute("PRAGMA user_version=2")
        self.refused(self.home)
        with closing(sqlite3.connect(self.home/store.DB)) as db:
            db.execute("PRAGMA user_version=1")
            db.execute("CREATE TABLE alien (value TEXT)")
        self.refused(self.home)

    def test_attached_file_or_unexpected_file(self):
        unexpected = self.home/"extra"
        unexpected.write_bytes(b"do not remove")
        self.refused(self.home)
        self.assertEqual(unexpected.read_bytes(),b"do not remove")
        unexpected.unlink()
        os.link(self.home/store.DB,self.parent/"alias")
        self.refused(self.home)

    def test_new_private_snapshot_only_and_checksum(self):
        snapshot = self.parent/"backup"
        store.backup(self.home,snapshot)
        with self.assertRaises(FileExistsError):
            store.backup(self.home,snapshot)
        with self.assertRaises(FileExistsError):
            store.initialize(self.home,snapshot=snapshot)
        with (snapshot/store.DB).open("ab") as output:
            output.write(b"invalid")
        with self.assertRaises(ValueError):
            store.initialize(self.parent/"new",snapshot=snapshot)
        self.assertFalse((self.parent/"new").exists())
        with store.open_store(self.home):
            pass

    def test_evidence_upgrade_rolls_back_ddl_and_preserves_snapshot(self):
        from unittest.mock import patch
        original = store._validate
        def reject_after_ddl(db):
            if db.execute("PRAGMA user_version").fetchone()==(2,):
                raise ValueError("injected validation failure")
            return original(db)
        key = (self.home/store.KEY).read_bytes()
        snapshot = self.parent/"old backup"
        with patch.object(store,"_validate",side_effect=reject_after_ddl):
            with self.assertRaises(ValueError):
                store.backup(self.home,snapshot,enable_evidence=True)
        self.assertEqual((self.home/store.KEY).read_bytes(),key)
        rollback = store.initialize(self.parent/"rollback",snapshot=snapshot)
        for location in (self.home,rollback):
            with store.open_store(location,serving=False) as (projects,_,_,_):
                with projects.connection() as db:
                    self.assertEqual(db.execute("PRAGMA user_version").fetchone(),(1,))
                    self.assertFalse(db.execute("SELECT 1 FROM sqlite_master WHERE name='signed_review'").fetchall())
        store.backup(self.home,self.parent/"before retry",enable_evidence=True)
        with store.open_store(self.home,serving=False) as (projects,_,_,_):
            with projects.connection() as db:
                self.assertEqual(db.execute("PRAGMA user_version").fetchone(),(2,))
        self.assertEqual((self.home/store.KEY).read_bytes(),key)

    def test_application_upgrade_and_rollback_from_both_supported_versions(self):
        from unittest.mock import patch
        validate = store._validate
        def reject(db):
            if db.execute("PRAGMA user_version").fetchone()==(3,):
                raise ValueError("injected validation failure")
            return validate(db)
        for version in (1,2):
            home = store.initialize(self.parent/("prior-"+str(version)))
            if version==2:
                store.backup(home,self.parent/"v1",enable_evidence=True)
            backup = self.parent/("fallback-"+str(version))
            key = (home/store.KEY).read_bytes()
            with patch.object(store,"_validate",side_effect=reject),self.assertRaises(ValueError):
                store.backup(home,backup,enable_application=True)
            restored = store.initialize(self.parent/("restored-"+str(version)),snapshot=backup)
            for folder in (home,restored):
                with store.open_store(folder,serving=False) as (projects,_,_,_),projects.connection() as db:
                    self.assertEqual(db.execute("PRAGMA user_version").fetchone(),(version,))
            store.backup(home,self.parent/("upgrade-"+str(version)),enable_application=True)
            self.assertEqual((home/store.KEY).read_bytes(),key)
            with store.open_store(home,serving=False) as (projects,_,_,_),projects.connection() as db:
                self.assertEqual(db.execute("PRAGMA user_version").fetchone(),(3,))
                self.assertEqual(db.execute("SELECT * FROM application_registration").fetchall(),[])
            with self.assertRaises(ValueError):
                store.backup(home,self.parent/"again",enable_application=True)

    def test_no_nested_backup_or_restore(self):
        with self.assertRaises(ValueError):
            store.backup(self.home,self.home/"nested")
        with self.assertRaises(ValueError):
            store.initialize(self.home/"bad",snapshot=self.home)
        with store.open_store(self.home):
            self.assertEqual({p.name for p in self.home.iterdir()},{store.DB,store.LOCK,store.KEY})

    def test_path_and_permission_checks(self):
        if os.name=="posix":
            link = self.parent/"link"
            link.symlink_to(self.home,target_is_directory=True)
            self.refused(link)
            (self.home/store.KEY).chmod(0o644)
            self.refused(self.home)
            (self.home/store.KEY).chmod(0o600)
            self.home.chmod(0o755)
            self.refused(self.home)
        else:
            with self.assertRaises(ValueError):
                store.initialize(store.ROOT/"forbidden")


if __name__=="__main__":
    unittest.main()
