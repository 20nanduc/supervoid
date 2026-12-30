"""Offline refusal checks. No network, third-party wheels or application required."""
from importlib.util import module_from_spec, spec_from_file_location
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]


def load(path):
    spec = spec_from_file_location(path.stem,path)
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


installer = load(ROOT/"tools/install_workspace.py")
cli = load(ROOT/"packages/workspace-cli/workspace.py")


class SupplyTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name).resolve()
        # A test runner may itself lack isolated mode. Exercise the validation
        # paths independently of that runner, then check the real CLI guard below.
        flags = SimpleNamespace(isolated=1)
        runtime = SimpleNamespace(flags=flags,dont_write_bytecode=True,
                                  version_info=sys.version_info,implementation=sys.implementation)
        scope = patch.object(installer,"sys",runtime)
        scope.start()
        self.addCleanup(scope.stop)
        self.env = self.folder/"fresh environment"
        self.root = self.folder/"internal"
        self.deps = self.folder/"dependencies"
        self.wheels = self.root/"wheelhouse"
        self.wheels.mkdir(parents=True)
        self.deps.mkdir()
        for folder, names in ((self.wheels,installer.INTERNAL),(self.deps,installer.EXTERNAL)):
            for name in names:
                version = installer.REQUIRED.get(name,"1")
                (folder/f"{name}-{version}-py3-none-any.whl").write_bytes(name.encode())
        self.release = self.root/"candidate.json"
        for name in ("install_workspace.py","WORKSPACE_INSTALL.md","APPLICATION_REVIEW.md"):
            (self.root/name).write_bytes(name.encode())
        files = {p.relative_to(self.root).as_posix():installer.digest(p.read_bytes())
                 for p in self.root.rglob("*") if p.is_file()}
        self.release.write_text(json.dumps(dict(schema_version=1,version=installer.VERSION,
            profile="local-review-workspace",files=files)))
        self.pin = installer.digest(self.release.read_bytes())
        self.supply = installer.supply_pin(installer.inventory(self.deps,installer.EXTERNAL))

    def refused(self,reason):
        with patch.object(installer.venv,"EnvBuilder") as create:
            with self.assertRaisesRegex(installer.Refused,reason):
                installer.install(self.root,self.pin,self.deps,self.supply,self.env)
            create.assert_not_called()
            self.assertFalse(self.env.exists())

    def test_candidate_digest_and_file_content(self):
        self.assertEqual(len(installer.verify(self.root,self.pin)),9)
        self.release.write_bytes(self.release.read_bytes()+b" ")
        self.refused("candidate-digest-mismatch")
        self.pin = installer.digest(self.release.read_bytes())
        next(self.wheels.glob("supervoid_application-*")).write_bytes(b"changed")
        self.refused("changed-candidate")

    def test_altered_installer_or_unexpected_payload(self):
        (self.root/"install_workspace.py").write_bytes(b"changed")
        self.refused("changed-candidate")
        (self.root/"unrelated.db").touch()
        self.refused("unexpected-candidate-file")

    def test_install_requires_isolated_interpreter(self):
        cmd = [sys.executable,"-B",str(ROOT/"tools/install_workspace.py"),"install",
               "--environment",str(self.env),"--dependencies",str(self.deps),
               "--sha256",self.pin,"--dependency-sha256",self.supply]
        result = subprocess.run(cmd,cwd=self.folder,capture_output=True,text=True,timeout=10)
        self.assertEqual(result.returncode,2)
        self.assertIn("use-python-I-B",result.stderr)
        self.assertFalse(self.env.exists())

    def test_missing_dependency(self):
        next(self.deps.glob("httpx-*")).unlink()
        self.refused("missing-httpx")

    def test_duplicate_and_unexpected(self):
        extra = self.deps/"HTTPX-0.28.1-py2-none-any.whl"
        extra.write_bytes(b"conflict")
        self.refused("duplicate-or-unexpected-package")
        extra.rename(self.deps/"extra.pth")
        self.refused("unexpected-artifact")

    def test_incompatible_dependency(self):
        next(self.deps.glob("httpx-*")).rename(self.deps/"httpx-1-py3-none-any.whl")
        self.refused("incompatible-httpx")

    def graph_options(self):
        graph = self.folder/"graph wheels"
        graph.mkdir()
        for name in installer.LANGGRAPH:
            version = installer.REQUIRED.get(name,"1")
            (graph/f"{name}-{version}-py3-none-any.whl").write_bytes(name.encode())
        return dict(graph_dependencies=graph,graph_pin=installer.supply_pin(
            installer.inventory(graph,installer.LANGGRAPH)))

    def application(self):
        app = self.folder/"existing application"
        site = app/("Lib/site-packages" if os.name=="nt" else "lib/python3.12/site-packages")
        site.mkdir(parents=True)
        (app/"pyvenv.cfg").write_text("version = 3.12.16\ninclude-system-site-packages = false\n")
        (site/"do_not_import.py").write_text("raise AssertionError")
        return app,site

    def dist(self,site,name,version):
        dist = site/(name+"-"+version+".dist-info")
        dist.mkdir()
        (dist/"METADATA").write_text(f"Name: {name.replace('_','-')}\nVersion: {version}\n")
        return dist

    def check(self,**kw):
        return installer.prepare(self.root,self.pin,self.deps,self.supply,**kw)

    def test_read_only_check_with_separate_adapter_and_private_app(self):
        graph = self.graph_options()
        app,site = self.application()
        for name in ("langgraph","langchain_core","fastapi"):
            self.dist(site,name,installer.REQUIRED[name])
        self.dist(site,"private_project","0.1")
        def snapshot():
            return {p:p.read_bytes() for p in app.rglob("*") if p.is_file()}
        before = snapshot()
        with patch.object(installer.subprocess,"run",side_effect=AssertionError):
            sets,result = self.check(application_environment=app,**graph)
        self.assertEqual(len(sets),3)
        self.assertEqual(result["application_metadata"],dict(shared_versions_checked=3,
            outside_inventory=1,application_imported=False,application_compatibility_verified=False))
        self.assertNotIn("private_project",json.dumps(result))
        self.assertFalse(result["execution_authorized"])
        self.assertIsNone(result["security_verdict"])
        self.assertEqual(before,snapshot())
        self.assertFalse(self.env.exists())

    def test_adapter_inventory_is_separate_and_requires_both_pins(self):
        graph = self.graph_options()
        for k,v in graph.items():
            with self.assertRaisesRegex(installer.Refused,"directory-and-pin"):
                self.check(**{k:v})
        with self.assertRaisesRegex(installer.Refused,"langgraph-digest-mismatch"):
            self.check(**dict(graph,graph_pin=self.supply))
        extra = graph["graph_dependencies"]/"langgraph-1.3.0-py3-none-any.whl"
        extra.rename(extra.with_name("langgraph-1.4.0-py3-none-any.whl"))
        with self.assertRaisesRegex(installer.Refused,"incompatible-langgraph"):
            self.check(**graph)

    def test_graph_conflict_aborts_before_creating_environment(self):
        graph = self.graph_options()
        app,site = self.application()
        self.dist(site,"langgraph","1.3.0")
        with self.assertRaisesRegex(installer.Refused,"application-missing-langchain_core"):
            self.check(application_environment=app,**graph)
        self.dist(site,"langchain_core","1.1.1")
        with self.assertRaisesRegex(installer.Refused,"application-conflict-langchain_core"):
            installer.install(self.root,self.pin,self.deps,self.supply,self.env,
                              application_environment=app,**graph)
        self.assertFalse(self.env.exists())

    def test_application_wrong_python_shared_sites_and_redirects(self):
        app,site = self.application()
        for cfg in ("version = 3.11.9\ninclude-system-site-packages = false\n",
                    "version = 3.12.0\ninclude-system-site-packages = true\n",
                    "version = 3.12.0\nversion = 3.12.1\ninclude-system-site-packages = false\n"):
            (app/"pyvenv.cfg").write_text(cfg)
            with self.assertRaises(installer.Refused):
                self.check(application_environment=app)
        (app/"pyvenv.cfg").write_text("version = 3.12.0\ninclude-system-site-packages = false\n")
        (site/"external.pth").write_text("import do_not_import\n")
        with self.assertRaisesRegex(installer.Refused,"unsupported-application-layout"):
            self.check(application_environment=app)

    def test_ambiguous_application_packages(self):
        app,site = self.application()
        self.dist(site,"unrelated","1")
        self.dist(site,"unrelated","2")
        with self.assertRaisesRegex(installer.Refused,"duplicate-application-distribution"):
            self.check(application_environment=app)

    def test_missing_or_changed_graph_artifact(self):
        graph = self.graph_options()
        wheel = next(graph["graph_dependencies"].glob("langgraph_sdk-*"))
        wheel.write_bytes(b"drift")
        with self.assertRaisesRegex(installer.Refused,"langgraph-digest-mismatch"):
            self.check(**graph)
        wheel.unlink()
        with self.assertRaisesRegex(installer.Refused,"missing-langgraph_sdk"):
            self.check(**graph)

    def test_invalid_supply_digest(self):
        self.supply = "0"*64
        self.refused("dependency-digest-mismatch")

    def test_changed_after_inventory(self):
        real = installer.inventory
        def alter(directory,allowed):
            files = real(directory,allowed)
            if directory==self.deps:
                next(directory.glob("httpx-*")).write_bytes(b"changed between reads")
            return files
        with patch.object(installer,"inventory",side_effect=alter):
            self.refused("wheel-changed")

    @unittest.skipUnless(os.name=="posix","link privileges vary")
    def test_hard_and_symbolic_links(self):
        original = next(self.deps.glob("httpx-*"))
        second = self.folder/"second"
        os.link(original,second)
        self.refused("invalid-input-file")
        original.unlink()
        original.symlink_to(second)
        self.refused("invalid-input-file")

    def test_existing_application_is_preserved(self):
        self.env.mkdir()
        sentinel = self.env/"unchanged"
        sentinel.write_text("existing application")
        with self.assertRaisesRegex(installer.Refused,"choose-new-environment"):
            installer.install(self.root,self.pin,self.deps,self.supply,self.env)
        self.assertEqual(sentinel.read_text(),"existing application")
        self.assertEqual(list(self.env.iterdir()),[sentinel])

    def test_refuse_nested_install(self):
        for path in (self.deps,self.root,self.folder/"checkout",self.folder/"active"):
            if path.name in ("checkout","active"):
                path.mkdir()
                (path/(".git" if path.name=="checkout" else "pyvenv.cfg")).touch()
            self.env = path/"environment"
            self.refused("choose-new-environment")

    def test_failed_installation_does_not_delete_or_reuse(self):
        with patch.object(installer.venv,"EnvBuilder") as create:
            create.return_value.create.side_effect = subprocess.CalledProcessError(1,["ensurepip"])
            with self.assertRaises(subprocess.CalledProcessError):
                installer.install(self.root,self.pin,self.deps,self.supply,self.env)
        self.assertTrue(self.env.is_dir())
        with self.assertRaisesRegex(installer.Refused,"choose-new-environment"):
            installer.install(self.root,self.pin,self.deps,self.supply,self.env)


class InstalledChecks(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name).resolve()
        self.root = base/"supervoid"
        self.root.mkdir()
        self.file = self.root/"example.py"
        self.file.write_bytes(b"pass")
        (self.root/"workspace-lock.json").write_text(json.dumps({
            "packages":{"supervoid":"1"},"internal":["supervoid"],
            "files":{"supervoid/example.py":installer.digest(b"pass")}}))
        self.dist = SimpleNamespace(name="supervoid",version="1",locate_file=lambda _:base)
        self.installed = [self.dist]
        for scope in (patch.object(sys,"prefix",str(base)),patch.object(cli,"ROOT",self.root),
                      patch.object(cli,"distributions",return_value=self.installed)):
            scope.start()
            self.addCleanup(scope.stop)

    def test_missing_or_extra_file(self):
        self.assertIs(cli.doctor()["execution_authorized"],False)
        self.assertIsNone(cli.doctor()["security_verdict"])
        extra = self.root/"unknown.py"
        extra.touch()
        with self.assertRaisesRegex(cli.Refusal,"inventory"):
            cli.doctor()
        extra.unlink()
        self.file.unlink()
        with self.assertRaisesRegex(cli.Refusal,"inventory"):
            cli.doctor()

    def test_graph_doctor_requires_optional_dependencies(self):
        self.assertFalse(cli.doctor()["langgraph_import_checked"])
        with self.assertRaisesRegex(cli.Refusal,"missing-or-mixed-langgraph"):
            cli.doctor(langgraph=True)

    def test_payload_drift(self):
        self.file.write_bytes(b"changed")
        with self.assertRaisesRegex(cli.Refusal,"digest"):
            cli.installed(["workspace","init","unused"])

    def test_mixed_or_foreign(self):
        self.installed.append(self.dist)
        with self.assertRaisesRegex(cli.Refusal,"mixed"):
            cli.doctor()
        self.installed.pop()
        self.dist.locate_file = lambda _:self.root
        with self.assertRaisesRegex(cli.Refusal,"foreign"):
            cli.doctor()


if __name__=="__main__":
    unittest.main()
