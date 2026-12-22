"""Exercise the installed entry point without a source checkout on sys.path."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from supervoid_engine_local.demo import specimens
import supervoid_engine_local

class InstalledCLI(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.workspace=self.root/"workspace"

    def invoke(self,*args,ok=True):
        r=subprocess.run([sys.executable,"-I","-B","-m","supervoid_engine_local.cli",*map(str,args)],
                         cwd=self.root,capture_output=True)
        self.assertEqual(r.returncode,0 if ok else 2,r.stderr.decode())
        return r.stdout

    def test_demo_readback_and_export(self):
        d=json.loads(self.invoke("demo","--workspace",self.workspace))
        self.assertFalse(d["native_execution_authorized"])
        self.assertIsNone(d["security_verdict"])
        pid=d["project_id"]
        self.assertEqual(len(d["runs"]),4)
        projects=json.loads(self.invoke("projects","--workspace",self.workspace))
        self.assertEqual(projects[0]["project_id"],pid)
        runs=json.loads(self.invoke("runs","--workspace",self.workspace,"--project",pid))
        self.assertEqual(runs,d["runs"])
        for run in runs:
            args=("--workspace",self.workspace,"--project",pid,"--run",run["run_id"])
            report=json.loads(self.invoke("report",*args))
            self.assertIsNone(report["security_verdict"])
            self.assertFalse(report["native_execution_authorized"])
            self.assertTrue(self.invoke("export",*args))
            view=json.loads(self.invoke("explain",*args,"--format","json"))
            self.assertEqual(view["result"]["verdict"],report["fixture_verdict"])
            self.assertIn(b"Actual application security verdict: Not established",self.invoke("explain",*args))
        self.invoke("demo","--workspace",self.workspace,ok=False)

    def test_catalog_and_restricted_commands(self):
        cat=json.loads(self.invoke("catalog"))
        self.assertFalse(cat["objectives"][0]["execution_authorized"])
        self.invoke("run",ok=False)
        self.invoke("sync",ok=False)
        self.invoke("demo",ok=False)

    def test_resealed_index_rejected(self):
        import shutil
        examples=Path(supervoid_engine_local.__file__).with_name("examples")
        target=self.root/"examples"
        shutil.copytree(examples,target)
        index=target/"index.json"
        index.write_bytes(index.read_bytes()+b" ")
        with self.assertRaises(ValueError):
            list(specimens(target))

if __name__=="__main__":
    unittest.main()
