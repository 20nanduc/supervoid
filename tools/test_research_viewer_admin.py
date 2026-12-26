"""Regression checks for the disposable viewer/admin research probe."""
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import research_viewer_admin as probe


class StatusReadTests(unittest.TestCase):
    def test_status_read_closes_connection_on_success_and_failure(self):
        class FakeConnection:
            closed = False
            def __init__(self, fail=False): self.fail = fail
            def execute(self, *args):
                if self.fail: raise sqlite3.OperationalError('synthetic')
                return self
            def fetchone(self): return ('Active',)
            def close(self): self.closed = True
        for fail in (False, True):
            connection = FakeConnection(fail)
            with self.subTest(fail=fail), patch.object(probe.sqlite3, 'connect', return_value=connection):
                if fail:
                    with self.assertRaises(sqlite3.OperationalError): probe.read_status(Path('temporary.db'))
                else:
                    self.assertEqual(probe.read_status(Path('temporary.db')), 'Active')
                self.assertTrue(connection.closed)

    def test_read_only_database_can_be_deleted_after_read(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'test.db'
            conn = sqlite3.connect(path)
            try:
                conn.execute('CREATE TABLE records(name TEXT, status TEXT)')
                conn.execute('INSERT INTO records VALUES (?,?)', ('Alice', 'Active'))
                conn.commit()
            finally:
                conn.close()
            self.assertEqual(probe.read_status(path), 'Active')
            path.unlink()
            self.assertFalse(path.exists())


if __name__ == '__main__': unittest.main()
