"""P05A-DEF-001 regression: native and simulated metadata disagreement."""
import os
import stat
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from supervoid_engine_integration import measurement as m

class MeasurementHF01(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.p=Path(self.tmp.name)/"probe.json"
        self.p.write_bytes(b"synthetic")
    def snap(self, **changes):
        fields=dict(st_dev=10880227019255491821, st_ino=5629499534712096,
            st_size=9, st_mtime_ns=200, st_ctime_ns=100,
            st_birthtime_ns=100, st_mode=stat.S_IFREG|0o666,
            st_nlink=1, st_file_attributes=32)
        return SimpleNamespace(**(fields|changes))
    def simulate(self,paths,handles,windows=True,reason=None):
        with patch.object(m,"_WINDOWS",windows), patch.object(m,"no_link",side_effect=paths), patch.object(m.os,"fstat",side_effect=handles):
            if reason:
                with self.assertRaisesRegex(m.PlanningError,"^"+reason+"$"):
                    m.read_regular(self.p)
            else:
                self.assertEqual(m.read_regular(self.p),b"synthetic")
    def test_windows_ctime_view_disagreement(self):
        a=self.snap()
        b=self.snap(st_ctime_ns=200)
        self.simulate([a,a,b],[b,b,b,b])
    def test_windows_handle_change(self):
        a=self.snap(); b=self.snap(st_ctime_ns=200)
        self.simulate([a,a,a],[b,self.snap(st_ctime_ns=201)],reason="FILE_CHANGED")
    def test_windows_reopen_replacement(self):
        a=self.snap(); b=self.snap(st_ctime_ns=200)
        self.simulate([a,a,a],[b,b,self.snap(st_ino=99,st_ctime_ns=200),b],reason="FILE_CHANGED")
    def test_windows_birthtime_mismatch(self):
        a=self.snap()
        self.simulate([a],[self.snap(st_birthtime_ns=101)],reason="FILE_CHANGED")
    def test_windows_mtime_mismatch(self):
        a=self.snap()
        self.simulate([a],[self.snap(st_mtime_ns=201)],reason="FILE_CHANGED")
    def test_windows_link_on_handle(self):
        self.simulate([self.snap()],[self.snap(st_nlink=2)],reason="NOT_BOUNDED_REGULAR_FILE")
    def test_windows_reparse_on_handle(self):
        self.simulate([self.snap()],[self.snap(st_file_attributes=0x400)],reason="LINK_OR_REPARSE")
    def test_missing_birthtime_fails_closed(self):
        self.simulate([self.snap(st_birthtime_ns=None)],[],reason="FILE_IDENTITY_UNAVAILABLE")
    def test_posix_ctime_still_required(self):
        a=self.snap()
        self.simulate([a],[self.snap(st_ctime_ns=200)],windows=False,reason="FILE_CHANGED")
    def test_native_fresh_files(self):
        for i in range(60):
            p=self.p.with_name(f"native-{i:02}.json")
            data=f"synthetic-{i}".encode()
            p.write_bytes(data)
            self.assertEqual(m.read_regular(p),data)
        print("NATIVE FRESH FILES: 60/60",os.name)
    def test_final_path_replacement(self):
        a=self.snap(); b=self.snap(st_ctime_ns=200)
        self.simulate([a,a,self.snap(st_ino=99)],[b,b,b,b],reason="FILE_CHANGED")
    def test_windows_handle_ctime_reopen_mismatch(self):
        a=self.snap(); b=self.snap(st_ctime_ns=200)
        self.simulate([a,a],[b,b,self.snap(st_ctime_ns=201),b],reason="FILE_CHANGED")
