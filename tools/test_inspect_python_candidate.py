"""Subprocess checks for inert, sanitized local Python syntax preview."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPT=Path(__file__).resolve().with_name("inspect_python_candidate.py")


class InspectorCommandTests(unittest.TestCase):
    def test_local_source_is_not_executed_or_echoed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); marker=root/"must-not-exist"; source=root/"agent.py"
            code=(f"open({str(marker)!r}, 'w').write('unexpected')\n"
                  "@bad_decorator('PRIVATE_DECORATOR')\n"
                  "def run_agent(role: str, user_input: str, *, app: Any = dangerous('PRIVATE_DEFAULT')): pass\n"
                  "class AgentState(TypedDict):\n    role: str\n    extra: Annotated[list, reducer]\n")
            source.write_text(code,encoding="utf-8")
            result=subprocess.run([sys.executable,"-I","-B",str(SCRIPT),"--source",str(source),
                "--entrypoint","run_agent","--state-class","AgentState"],capture_output=True,text=True,timeout=10)
            self.assertEqual(result.returncode,0,result.stderr)
            self.assertFalse(marker.exists())
            self.assertNotIn("PRIVATE",result.stdout)
            self.assertNotIn(code,result.stdout)
            data=json.loads(result.stdout)
            self.assertEqual(data["mode"],"static-syntax-only")
            self.assertFalse(data["execution_authorized"])
            self.assertFalse(data["runtime_verified"])
            self.assertFalse(data["raw_source_included"])
            self.assertFalse(data["default_values_included"])
            self.assertEqual([x["name"] for x in data["callable"]["fields"]],["role","user_input","app"])
            self.assertIn("unsupported-annotation",data["state"]["unknowns"])

    def test_invalid_and_missing_sources_fail_without_echo(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); source=root/"example.py"; source.write_text("def f(): pass",encoding="utf-8")
            for path,entry,state in ((source,"missing",None),(root/"missing.py","f",None),
                                     (source,"f","MissingState")):
                args=[sys.executable,"-I","-B",str(SCRIPT),"--source",str(path),"--entrypoint",entry]
                if state: args.extend(["--state-class",state])
                result=subprocess.run(args,capture_output=True,text=True,timeout=10)
                self.assertEqual(result.returncode,2)
                self.assertEqual(result.stdout,"")
                self.assertNotIn(str(path),result.stderr)

    def test_source_over_limit_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            source=Path(tmp)/"large.py";source.write_bytes(b"#"*65537)
            result=subprocess.run([sys.executable,"-I","-B",str(SCRIPT),"--source",str(source),
                                   "--entrypoint","f"],capture_output=True,text=True,timeout=10)
            self.assertEqual(result.returncode,2)
            self.assertEqual(result.stdout,"")

    def test_requires_isolated_python_without_bytecode(self):
        result=subprocess.run([sys.executable,str(SCRIPT)],capture_output=True,text=True,timeout=10)
        self.assertEqual(result.returncode,2)
        self.assertEqual(result.stdout,"")

    def test_optional_rules_produce_only_inferred_suggestions(self):
        rules=SCRIPT.parent.parent/"packages/experimental/assessment_contract/examples/generic-input-rules.json"
        with tempfile.TemporaryDirectory() as tmp:
            source=Path(tmp)/"agent.py"
            source.write_text("raise RuntimeError('PRIVATE')\ndef run_agent(role: str, user_input: str): pass",encoding="utf-8")
            result=subprocess.run([sys.executable,"-I","-B",str(SCRIPT),"--source",str(source),
                "--entrypoint","run_agent","--rules",str(rules)],capture_output=True,text=True,timeout=10)
            self.assertEqual(result.returncode,0,result.stderr)
            self.assertNotIn("PRIVATE",result.stdout)
            data=json.loads(result.stdout)
            hints=data["name_suggestions"]["hints"]
            self.assertEqual({h["path"][-1]["name"] for h in hints},{"role","user_input"})
            self.assertTrue(all(h["provenance"] == "inferred" for h in hints))
            self.assertEqual(data["name_suggestions"]["rules_source"],"unverified-example")
            self.assertFalse(data["name_suggestions"]["verified"])
            self.assertFalse(data["execution_authorized"])

    def test_malformed_rules_fail_closed_without_echo(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);source=root/"agent.py";rules=root/"rules.json"
            source.write_text("def f(role: str): pass",encoding="utf-8")
            rules.write_text('{"SECRET_MARKER": 123}',encoding="utf-8")
            result=subprocess.run([sys.executable,"-I","-B",str(SCRIPT),"--source",str(source),
                "--entrypoint","f","--rules",str(rules)],capture_output=True,text=True,timeout=10)
            self.assertEqual(result.returncode,2)
            self.assertEqual(result.stdout,"")
            self.assertNotIn("SECRET_MARKER",result.stderr)


if __name__ == "__main__": unittest.main()
