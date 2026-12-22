"""Local instance security contract. Never starts Docker or external services."""
import contextlib
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from supervoid_engine_dev import platform as p
from supervoid_engine_dev import cli, portal, host_auth

class InstanceIsolationTests(unittest.TestCase):
    def test_explicit_instance_and_unique_namespace(self):
        a=p.LocalPlatform(instance="phase1-qualification",portal_port=18766)
        self.assertEqual(a.project,"supervoid-engine-phase1-qualification")
        self.assertEqual(a.port,18766)
        self.assertNotEqual(a.project,p.PROJECT)
        self.assertNotEqual(a.image,p.IMAGE)
        self.assertNotEqual(a.private_name,"ATLAS-ENGINE-INTEGRATED-V1")
        self.assertEqual(p.LocalPlatform().project,p.PROJECT)
        self.assertEqual(p.LocalPlatform().port,8766)

    def test_incomplete_and_malformed_instance_config_refused(self):
        for name,port in [(None,18766),("phase1-qualification",None),("phase1-qualification",8766),("phase1-qualification",1023),("phase1-qualification",65536),("phase1-qualification",True),("integrated-local",18766),("../escape",18766),("BadName",18766),("phase1-",18766),("a",18766),("a"*60,18766),("phase1_qualification",18766)]:
            with self.subTest(name=name,port=port),self.assertRaises(p.Refused):
                p.LocalPlatform(instance=name,portal_port=port)

    def test_compose_has_isolated_port_image_project_and_healthcheck(self):
        a=p.LocalPlatform(instance="phase1-qualification",portal_port=18766)
        raw=a.compose_bytes.decode()
        self.assertIn("name: supervoid-engine-phase1-qualification",raw)
        self.assertIn('ports: ["127.0.0.1:18766:8766"]',raw)
        self.assertIn('ATLAS_PUBLIC_PORT: "18766"',raw)
        self.assertIn("'Host':'127.0.0.1:18766'",raw)
        self.assertEqual(raw.count("image: "+a.image),3)
        self.assertNotIn("image: "+p.IMAGE,raw)
        self.assertNotIn("name: "+p.PROJECT+"\n",raw)
        self.assertEqual(p.LocalPlatform().compose_bytes,p.COMPOSE.read_bytes())

    def test_docker_command_selects_instance(self):
        a=p.LocalPlatform(instance="phase1-qualification",portal_port=18766)
        a.docker=Path("docker.exe")
        a.private=Path("C:/local/instance")
        with patch.object(a,"_d",return_value="") as d:
            a._c("ps","-q","db")
        args=d.call_args.args
        self.assertEqual(args[0:3],("compose","--project-name","supervoid-engine-phase1-qualification"))
        self.assertEqual(args[-3:],("ps","-q","db"))

    def test_wrong_instance_or_port_receipt_refused_before_image_lookup(self):
        a=p.LocalPlatform(instance="phase1-qualification",portal_port=18766)
        with tempfile.TemporaryDirectory() as d:
            a.private=Path(d)
            (a.private/"compose.yaml").write_bytes(a.compose_bytes)
            (a.private/"empty.env").write_bytes(b"")
            base={"project":a.project,"port":a.port,"image":"sha256:"+"a"*64,"cluster":"1"*19,"execution_authorized":False}
            for changed in [{**base,"project":p.PROJECT},{**base,"port":8766},{**base,"execution_authorized":True}]:
                (a.private/"initialized.json").write_text(json.dumps(changed))
                with patch.object(a,"_image") as im,self.assertRaises(p.Refused):a._receipt()
                im.assert_not_called()
            (a.private/"initialized.json").write_text(json.dumps(base))
            (a.private/"compose.yaml").write_bytes(p.COMPOSE.read_bytes())
            with patch.object(a,"_image") as im,self.assertRaises(p.Refused):a._receipt()
            im.assert_not_called()

    def test_correct_instance_receipt(self):
        a=p.LocalPlatform(instance="phase1-qualification",portal_port=18766)
        with tempfile.TemporaryDirectory() as d:
            a.private=Path(d)
            (a.private/"compose.yaml").write_bytes(a.compose_bytes)
            (a.private/"empty.env").write_bytes(b"")
            row={"project":a.project,"port":a.port,"image":"sha256:"+"a"*64,"cluster":"1"*19,"execution_authorized":False}
            (a.private/"initialized.json").write_text(json.dumps(row))
            with patch.object(a,"_image",return_value=row["image"]):self.assertEqual(a._receipt(),row)

    def test_cli_explicit_instance_plumbed(self):
        with patch.object(cli,"LocalPlatform") as factory,contextlib.redirect_stdout(io.StringIO()):
            factory.return_value.port=18766
            self.assertEqual(cli.main(["--instance","phase1-qualification","--portal-port","18766","status"]),0)
            self.assertEqual(factory.call_args.kwargs,{"instance":"phase1-qualification","portal_port":18766})

    def test_host_auth_uses_only_expected_loopback_port(self):
        with patch.dict(os.environ,{"ATLAS_LOCAL_PORT":"18766"}):self.assertEqual(host_auth.target_port(),18766)
        for invalid in ("0","8766x","-1","65536","https://evil.invalid"," 18766"):
            with patch.dict(os.environ,{"ATLAS_LOCAL_PORT":invalid}),self.assertRaises(RuntimeError):host_auth.target_port()

    def test_environment_cannot_inject_instance_port(self):
        for key in ("ATLAS_LOCAL_PORT","ATLAS_PUBLIC_PORT","COMPOSE_PROJECT_NAME"):
            with patch.dict(os.environ,{key:"18766"}),self.assertRaises(p.Refused):p.clean_env()

    def test_dynamic_portal_url(self):
        with patch.object(portal,"check_portal") as probe,patch.object(portal.webbrowser,"open",return_value=True) as web,contextlib.redirect_stdout(io.StringIO()) as out:
            portal.open_portal(18766)
        probe.assert_called_once_with(18766)
        web.assert_called_once_with("http://127.0.0.1:18766/",new=2,autoraise=True)
        self.assertIn("127.0.0.1:18766",out.getvalue())

if __name__=="__main__":unittest.main()
