import contextlib, io, json, os, tempfile, unittest
from pathlib import Path
from unittest.mock import patch,Mock
from supervoid_engine_dev import LocalPlatform,versions,catalogue
from supervoid_engine_dev import platform as p
from supervoid_engine_dev.cli import parser

class Tests(unittest.TestCase):
    def test_versions(self):self.assertEqual(versions(),p.PINS)
    def test_catalog(self):
        rows=catalogue()["objectives"]
        self.assertEqual(len(rows),1);self.assertFalse(rows[0]["execution_authorized"])
    def test_no_native(self):
        with contextlib.redirect_stderr(io.StringIO()),self.assertRaises(SystemExit):parser().parse_args(["run"])
    def test_init_requires_build(self):
        with contextlib.redirect_stderr(io.StringIO()),self.assertRaises(SystemExit):parser().parse_args(["init"])
    def test_no_default_owner_root(self):self.assertIsNone(parser().parse_args(["versions"]).adk)
    def test_env_refused(self):
        with patch.dict(os.environ,{"DOCKER_HOST":"tcp://example.invalid"}):
            with self.assertRaises(p.Refused):p.clean_env()
    def test_image_project_separate(self):
        self.assertNotEqual(p.PROJECT,"supervoid-engine-local-mvp")
        self.assertNotIn("wp06",p.IMAGE)
        self.assertIn("127.0.0.1:8766:8766",p.COMPOSE.read_text())
    def test_failed_command(self):
        a=LocalPlatform();a.env={}
        with patch.object(p.subprocess,"run",return_value=Mock(returncode=1)) as s:
            with self.assertRaises(p.Refused):a._run(["not-executed"])
            self.assertNotIn("shell",s.call_args.kwargs)
    def test_receipt_requires_matching_image(self):
        a=LocalPlatform()
        with tempfile.TemporaryDirectory() as d:
            a.private=Path(d);(a.private/"initialized.json").write_text(json.dumps({"project":p.PROJECT,"cluster":"1"*19,"execution_authorized":False,"image":"wrong"}))
            (a.private/"compose.yaml").write_bytes(p.COMPOSE.read_bytes());(a.private/"empty.env").write_bytes(b"")
            with patch.object(a,"_image",return_value="different"),self.assertRaises(p.Refused):a._receipt()
    def test_no_existing_build(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(OSError):p.verify_build(Path(d))
    def test_empty_recovery_only(self):
        a=LocalPlatform()
        with tempfile.TemporaryDirectory() as d:
            a.private=Path(d);a._empty_private()
            (a.private/"sentinel").write_text("preserve")
            with self.assertRaises(p.Refused):a._empty_private()
            self.assertEqual((a.private/"sentinel").read_text(),"preserve")
    def test_powershell_encoded(self):
        import base64
        a=LocalPlatform();a.env={"SystemRoot":"C:/Windows","PSModulePath":"untrusted"}
        with patch.object(p,"checked",return_value=Path("powershell.exe")),patch.object(p.subprocess,"run",return_value=Mock(returncode=0,stdout="",stderr="")) as run:
            script="$a=1;\nWrite-Output $a"
            a._powershell(script)
            args=run.call_args.args[0]
            self.assertIn("-EncodedCommand",args)
            decoded=base64.b64decode(args[-1]).decode("utf-16-le")
            self.assertIn("Import-Module Microsoft.PowerShell.Security -ErrorAction Stop",decoded)
            self.assertIn("$env:PSModulePath=$PSHOME+",decoded)
            self.assertTrue(decoded.endswith(script))
            self.assertNotEqual(run.call_args.kwargs["env"]["PSModulePath"],"untrusted")
            self.assertEqual(a.env["PSModulePath"],"untrusted")
    def test_clipboard_failure_redaction(self):
        a=LocalPlatform();a.env={"SystemRoot":"C:/Windows"}
        with patch.object(p,"checked",return_value=Path("powershell.exe")),patch.object(p.subprocess,"run",return_value=Mock(returncode=1,stdout="token-secret",stderr="token-secret")):
            with self.assertRaises(p.Refused) as e:a._powershell("clipboard",input="token-secret")
            self.assertNotIn("token-secret",str(e.exception))
    def test_login_prints_token_without_clipboard(self):
        a=LocalPlatform()
        with patch.object(a,"_setup"),patch.object(a,"_lock",return_value=contextlib.nullcontext()),patch.object(a,"_receipt",return_value={}),patch.object(a,"_portal"),patch.object(a,"_revoke"),patch.object(a,"_host",return_value="test.synthetic.token"),patch.object(a,"_powershell") as clipboard,contextlib.redirect_stdout(io.StringIO()) as out,patch.object(out,"isatty",return_value=True):
            a.login()
            self.assertIn("test.synthetic.token",out.getvalue())
            clipboard.assert_not_called()

    def test_login_refuses_redirected_stdout(self):
        a=LocalPlatform()
        with contextlib.redirect_stdout(io.StringIO()),patch.object(a,"_setup") as setup,self.assertRaises(p.Refused):
            a.login()
        setup.assert_not_called()
    def test_acl_preflight_refuses_unexpected_output(self):
        a=LocalPlatform()
        with patch.object(a,"_powershell",return_value="unexpected"),self.assertRaises(p.Refused):
            a._acl_preflight()
        with patch.object(a,"_powershell",return_value="ATLAS_ACL_PREFLIGHT_OK\n"):
            a._acl_preflight()
if __name__=="__main__":unittest.main(verbosity=2)
