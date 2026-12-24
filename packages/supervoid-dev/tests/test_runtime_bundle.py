"""Tests use invented context bytes; never build an image or start services."""
import contextlib
from hashlib import sha256
import io
import json
from pathlib import Path
import stat
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile, ZipInfo

from supervoid_engine_dev import platform as p
from supervoid_engine_dev import runtime_bundle as b
from supervoid_engine_dev import build_profile as profile
from supervoid_engine_dev.cli import main


class RuntimeBundleTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.build = self.root / "build"
        self.ctx = self.build / "context"
        self.ctx.mkdir(parents=True)
        def put(name, data=b"TEST_ONLY"):
            f = self.ctx / name
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(data)
            return sha256(data).hexdigest()
        back = {f"test{x}.py": put(f"backend/test{x}.py") for x in range(44)}
        assets = {"index.html": put("dist/index.html")}
        platform = {"compose.yaml": put("compose.yaml", p.COMPOSE.read_bytes())}
        wheels = {"offline-requirements.txt": put("offline-requirements.txt")}
        for n in ("supervoid-engine", "supervoid-engine-ske", "supervoid-engine-adv-001", "supervoid-engine-offline"):
            f = f"wheelhouse/{n.replace('-', '_')}-{p.PINS[n]}-py3-none-any.whl"
            wheels[f] = put(f)
        put("assets.json", json.dumps(assets).encode())
        (self.build / "build-receipt.json").write_text(json.dumps({
            "frontend_tests": 55, "backend_sources": 44, "host_gate_mode":"loopback-instance-v1", "execution_authorized": False,
            "backend": back, "assets": assets, "platform": platform, "wheels": wheels
        }))
        self.archive = self.root / "runtime.zip"

    def pack(self):
        return b.package_bundle(self.build, self.archive)

    def invalid(self, entries):
        with ZipFile(self.archive, "w") as z:
            for n, data in entries:
                z.writestr(n, data)
        return sha256(self.archive.read_bytes()).hexdigest()

    def foundation_receipt(self):
        receipt=self.build/"build-receipt.json"
        row=json.loads(receipt.read_text())
        for name in row["backend"]:
            (self.ctx/"backend"/name).unlink()
        backend={}
        for name in profile.BACKEND_FILES:
            target=self.ctx/"backend"/name
            target.parent.mkdir(parents=True,exist_ok=True)
            target.write_bytes(b"TEST_ONLY")
            backend[name]=sha256(b"TEST_ONLY").hexdigest()
        row.update(build_profile=profile.PROFILE_ID,backend_tests=profile.BACKEND_TEST_COUNT,
                   frontend_tests=profile.FRONTEND_TEST_COUNT,
                   frontend_test_files=list(profile.FRONTEND_TEST_FILES),
                   frontend={"tests/"+name:sha256(b"TEST_ONLY").hexdigest()
                             for name in profile.FRONTEND_TEST_FILES},
                   backend_sources=len(backend),backend=backend)
        receipt.write_text(json.dumps(row))
        return receipt,row

    def reject(self, pin):
        with self.assertRaises((p.Refused, KeyError, OSError, ValueError)):
            with b.open_bundle(self.archive, pin):
                self.fail("invalid bundle admitted")

    def test_previous_frontend_without_origin_regression_is_refused(self):
        receipt=self.build/"build-receipt.json"
        row=json.loads(receipt.read_text())
        row["frontend_tests"]=52
        receipt.write_text(json.dumps(row))
        with self.assertRaises(p.Refused):p.verify_build(self.build)

    def test_legacy_and_foundation_profiles_choose_exact_test_counts(self):
        self.assertEqual(p.verify_build_profile(self.build)[1],124)
        self.foundation_receipt()
        self.assertEqual(p.verify_build_profile(self.build)[1],profile.BACKEND_TEST_COUNT)
        pin=self.pack()
        with b.open_bundle(self.archive,pin) as root:
            self.assertEqual(p.verify_build_profile(root)[1],profile.BACKEND_TEST_COUNT)

    def test_unknown_profile_and_wrong_test_counts_refused(self):
        receipt,row=self.foundation_receipt()
        for change in ({"build_profile":"unknown"},{"frontend_tests":55},
                       {"backend_tests":124},{"backend_tests":True},{"backend_sources":44}):
            with self.subTest(change=change):
                receipt.write_text(json.dumps(row|change))
                with self.assertRaises(p.Refused):p.verify_build(self.build)

    def test_foundation_receipt_cannot_be_relabelled_as_legacy(self):
        receipt,row=self.foundation_receipt()
        row.pop("build_profile")
        row.update(frontend_tests=55,backend_sources=44)
        receipt.write_text(json.dumps(row))
        with self.assertRaises(p.Refused):p.verify_build(self.build)

    def test_missing_or_duplicated_frontend_test_registration_refused(self):
        receipt,row=self.foundation_receipt()
        tests=row["frontend_test_files"]
        for altered in (tests[:-1],tests[:-1]+[tests[0]],list(reversed(tests))):
            with self.subTest(altered=altered):
                receipt.write_text(json.dumps(row|{"frontend_test_files":altered}))
                with self.assertRaises(p.Refused):p.verify_build(self.build)

    def test_frontend_snapshot_must_match_registered_test_files(self):
        receipt,row=self.foundation_receipt()
        frontend=dict(row["frontend"])
        frontend.pop(next(iter(frontend)))
        for changed in (frontend, row["frontend"]|{"tests/unregistered.test.mjs":"0"*64}):
            with self.subTest(frontend=changed):
                receipt.write_text(json.dumps(row|{"frontend":changed}))
                with self.assertRaises(p.Refused):p.verify_build(self.build)

    def test_substituted_backend_name_with_same_count_refused(self):
        receipt,row=self.foundation_receipt()
        backend=dict(row["backend"])
        backend["tests/replaced.py"]=backend.pop(next(iter(backend)))
        self.assertEqual(len(backend),len(profile.BACKEND_FILES))
        receipt.write_text(json.dumps(row|{"backend":backend}))
        with self.assertRaises(p.Refused):p.verify_build(self.build)

    def test_foundation_profile_missing_or_changed_file_refused(self):
        receipt,row=self.foundation_receipt()
        target=self.ctx/"backend"/profile.BACKEND_FILES[0]
        target.write_bytes(b"tampered")
        with self.assertRaises(p.Refused):p.verify_build(self.build)
        target.unlink()
        with self.assertRaises(p.Refused):p.verify_build(self.build)

    def test_previous_build_without_instance_host_gate_is_refused(self):
        receipt=self.build/"build-receipt.json"
        row=json.loads(receipt.read_text())
        row.pop("host_gate_mode")
        receipt.write_text(json.dumps(row))
        with self.assertRaises(p.Refused):p.verify_build(self.build)

    def test_round_trip_and_cleanup(self):
        pin = self.pack()
        with b.open_bundle(self.archive, pin) as root:
            self.assertEqual(p.verify_build(root).joinpath("dist/index.html").read_bytes(), b"TEST_ONLY")
        self.assertFalse(root.exists())

    def test_pack_refuses_overwrite(self):
        self.pack()
        original = self.archive.read_bytes()
        with self.assertRaises(p.Refused):
            self.pack()
        self.assertEqual(original, self.archive.read_bytes())

    def test_pack_refuses_inside_build(self):
        with self.assertRaises(p.Refused):
            b.package_bundle(self.build, self.build / "bad.zip")

    def test_pack_refuses_tampered_context(self):
        (self.ctx / "dist/index.html").write_bytes(b"changed")
        with self.assertRaises(p.Refused):
            self.pack()
        self.assertFalse(self.archive.exists())

    def test_wrong_pin(self):
        self.pack()
        self.reject("0" * 64)

    def test_malformed_pin(self):
        self.pack()
        self.reject("invalid")

    def test_traversal(self):
        self.reject(self.invalid([("context/../escape", b"x"), ("build-receipt.json", b"{}")]))
        self.assertFalse((self.root / "escape").exists())

    def test_case_prefix_collision(self):
        self.reject(self.invalid([("context/Folder/a", b"x"), ("context/folder/b", b"x"), ("build-receipt.json", b"{}")]))

    def test_file_directory_collision(self):
        self.reject(self.invalid([("context/a", b"x"), ("context/a/b", b"x"), ("build-receipt.json", b"{}")]))

    def test_reserved_windows_name(self):
        self.reject(self.invalid([("context/CON.txt", b"x"), ("build-receipt.json", b"{}")]))

    def test_symlink_entry(self):
        entry = ZipInfo("context/link")
        entry.create_system = 3
        entry.external_attr = (stat.S_IFLNK | 0o777) << 16
        self.reject(self.invalid([(entry, b"target"), ("build-receipt.json", b"{}")]))

    def test_unexpected_member(self):
        self.reject(self.invalid([("credentials.txt", b"x"), ("build-receipt.json", b"{}")]))

    def test_expanded_limit(self):
        pin = self.pack()
        with patch.object(b, "MAX_CONTENT", 1):
            self.reject(pin)

    def test_archive_limit(self):
        pin = self.pack()
        with patch.object(b, "MAX_ARCHIVE", 1):
            self.reject(pin)

    def test_cli_invalid_pin_never_initializes(self):
        self.pack()
        with patch("supervoid_engine_dev.cli.LocalPlatform") as platform, contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(main(["init", "--runtime-bundle", str(self.archive), "--runtime-sha256", "0"*64]), 2)
            platform.assert_not_called()

    def test_cli_missing_pin_never_initializes(self):
        with patch("supervoid_engine_dev.cli.LocalPlatform") as platform, contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(main(["init", "--runtime-bundle", str(self.archive)]), 2)
            platform.assert_not_called()

    def test_cli_bundle_uses_existing_init(self):
        pin = self.pack()
        def check_init():
            p.verify_build(platform.call_args.args[1])
        with patch("supervoid_engine_dev.cli.LocalPlatform") as platform:
            platform.return_value.init.side_effect = check_init
            self.assertEqual(main(["init", "--runtime-bundle", str(self.archive), "--runtime-sha256", pin]), 0)
            platform.return_value.init.assert_called_once()
        self.assertFalse(platform.call_args.args[1].exists())

    def test_cli_verify_never_initializes(self):
        pin = self.pack()
        with patch("supervoid_engine_dev.cli.LocalPlatform") as platform, contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(main(["verify-runtime", "--runtime-bundle", str(self.archive), "--runtime-sha256", pin]), 0)
            platform.assert_not_called()


if __name__ == "__main__":
    unittest.main()
