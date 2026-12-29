import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from uuid import uuid4

from supervoid_application.preflight import OBJECTIVE, preview, draft_from_assessment, preview_assessment_objective
from supervoid_application._mapping.contracts import AssessmentDraft
from supervoid_application._mapping.declaration_intake import read_manifest


def draft():
    return AssessmentDraft(str(uuid4()), str(uuid4()), "Review", "AE-OBJ-001", "v1")


def manifest(app, names, resource="review-record"):
    return {"schema_version": 1, "application": {
        "application_id": app, "release": "v1", "input_schema_id": "inputs-v1",
        "adapter_id": "native-v1"}, "declarations": [
        {"capability": name, "kind": req.kind, "resource_group": req.resource_group,
         "resource_ref": "input" if req.resource_group == "input" else resource,
         "source": "developer"}
        for req, name in zip(OBJECTIVE.requirements, names)]}


def parse(value):
    return read_manifest(json.dumps(value).encode())


def check(d, m, **kwargs):
    kwargs.setdefault("expected_project", d.project_id)
    kwargs.setdefault("expected_assessment", d.assessment_id)
    return preview(d, m, **kwargs)


class PreflightTests(unittest.TestCase):
    def test_optional_input_schema_suggests_only_inferred_typed_candidates(self):
        d = draft()
        rules={"schema_version":1,"version":"v1","source":"user-vocabulary",
               "needs":[{"requirement_id":"request","semantic_role":"request-text","accepted_types":["string"]},
                        {"requirement_id":"role","semantic_role":"actor-role","accepted_types":["string"]}],
               "rules":[{"semantic_role":"request-text","aliases":["user_input","request_text"]},
                        {"semantic_role":"actor-role","aliases":["role","principal"]}]}
        schemas=[{"type":"object","properties":{"user_input":{"type":"string"},"role":{"type":"string"}},
                  "required":["user_input","role"],"additionalProperties":False},
                 {"type":"object","properties":{"payload":{"type":"object","properties":{
                     "request_text":{"type":"string"},"principal":{"type":"integer"}},
                     "required":["request_text"],"additionalProperties":False}},"required":["payload"],
                     "additionalProperties":False}]
        base=parse(manifest("agent",("message","write","read","audit")))
        def run(schema,**kw):
            return preview(d,base,expected_application="agent",expected_project=d.project_id,
                expected_assessment=d.assessment_id,input_schema=json.dumps(schema).encode(),
                input_rules=json.dumps(rules).encode(),**kw)
        first=run(schemas[0]); hints=first["input_suggestions"]
        self.assertEqual({x["semantic_role"] for x in hints["candidates"]},{"request-text","actor-role"})
        self.assertTrue(all(x["provenance"]=="inferred" for x in hints["candidates"]))
        self.assertFalse(hints["verified"]);self.assertFalse(first["execution_authorized"])
        second=run(schemas[1]); self.assertEqual(len(second["input_suggestions"]["candidates"]),1)
        self.assertEqual(second["input_suggestions"]["unmatched_fields"][0]["value_type"],"integer")
        path=second["input_suggestions"]["candidates"][0]["path"]
        self.assertEqual([x["name"] for x in path],["payload","request_text"])
        with self.assertRaises(ValueError):run(schemas[1],expected_snapshot=first["snapshot_id"])
        with self.assertRaises(ValueError):
            preview(d,base,expected_application="agent",expected_project=d.project_id,
                    expected_assessment=d.assessment_id,input_rules=b'{}')
        with self.assertRaises(ValueError):run({"type":"object","$ref":"https://example.invalid"})
        # A cross-role name collision is visible and is never auto-selected.
        rules["rules"][1]["aliases"].append("user_input")
        ambiguous=run(schemas[0])["input_suggestions"]
        self.assertEqual(len(ambiguous["ambiguous"]),1)
        self.assertFalse(any(x["semantic_role"]=="request-text" for x in ambiguous["candidates"]))

    def test_default_input_hints_report_next_steps_without_authority(self):
        d=draft();base=parse(manifest("agent",("message","write","read","audit")))
        def run(properties):
            return preview(d,base,expected_application="agent",expected_project=d.project_id,
                expected_assessment=d.assessment_id,input_schema=json.dumps({"type":"object",
                "properties":properties,"additionalProperties":False}).encode())
        one=run({"user_input":{"type":"string"},"role":{"type":"string"}})
        hints=one["input_suggestions"]
        self.assertEqual(hints["next_steps"],[{"semantic_role":"request-text","action":"confirm-candidate"}])
        self.assertEqual(len(hints["candidates"]),1)
        self.assertEqual(hints["candidates"][0]["provenance"],"inferred")
        self.assertEqual(hints["unmatched_fields"][0]["path"][0]["name"],"role")
        self.assertFalse(one["execution_authorized"]);self.assertIsNone(one["security_verdict"])
        many=run({"prompt":{"type":"string"},"message":{"type":"string"}})
        self.assertEqual(many["input_suggestions"]["next_steps"][0]["action"],"resolve-ambiguity")
        missing=run({"question":{"type":"number"}})
        self.assertEqual(missing["input_suggestions"]["next_steps"][0]["action"],"provide-hint")

    def test_objective_snapshot_binds_exact_revision_and_metadata(self):
        d = draft()
        record = {"assessment_id": d.assessment_id, "project_id": d.project_id, "name": d.name,
                  "objective_id": d.objective_id, "objective_revision": "v1",
                  "created_at": "2026-12-28T05:00:00+00:00", "state": "draft", "execution_authorized": False}
        card = {"objective_id":"AE-OBJ-001", "revision":"v1", "property":"integrity",
                "question":"Can a reporter change review status?", "scope":"Synthetic review",
                "prerequisites":["Isolated review"], "techniques":[], "source_digest":"a"*64,
                "maturity":"synthetic-only", "applicability":"undetermined",
                "execution_authorized":False, "assessment_creation_authorized":False}
        m = parse(manifest("app", ("input", "write", "read", "audit")))
        args = dict(expected_application="app", expected_project=d.project_id,
                    expected_assessment=d.assessment_id, expected_objective_digest="a"*64)
        result = preview_assessment_objective(record, card, m, **args)
        self.assertEqual(result["objective_assurance"], "caller-supplied-unverified")
        self.assertFalse(result["execution_authorized"])
        self.assertEqual(preview_assessment_objective(record, card, m, expected_snapshot=result["snapshot_id"], **args), result)
        for change in ({"revision":"candidate-v0.1.1"}, {"source_digest":"b"*64},
                       {"property":"confidentiality"}, {"execution_authorized":0},
                       {"maturity":"planned"}, {"extra":"unexpected"}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                preview_assessment_objective(record,card|change,m,**args)
        with self.assertRaises(ValueError):
            preview_assessment_objective(record,card|{"question":"Changed"},m,
                expected_snapshot=result["snapshot_id"],**args)

    def test_projected_assessment_rejects_foreign_stale_and_untrusted_metadata(self):
        d = draft()
        record = {"assessment_id": d.assessment_id, "project_id": d.project_id,
                  "name": d.name, "objective_id": d.objective_id, "objective_revision": "v1",
                  "created_at": "2026-12-28T05:00:00+00:00", "state": "draft",
                  "execution_authorized": False}
        convert = lambda r: draft_from_assessment(r, expected_project=d.project_id,
                                                  expected_assessment=d.assessment_id)
        self.assertEqual(convert(record), d)
        for change in ({"project_id": str(uuid4())}, {"assessment_id": str(uuid4())},
                       {"objective_revision": "v2"}, {"objective_id": "OTHER"},
                       {"execution_authorized": 0}, {"state": "archived"},
                       {"created_at": "2026-12-28"}, {"extra": True}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                convert(record | change)
        for app, names in [("alpha", ("message", "change", "read", "audit")),
                           ("beta", ("payload", "modify", "inspect", "receipt"))]:
            result = check(convert(record), parse(manifest(app, names)), expected_application=app)
            self.assertFalse(result["execution_authorized"])
            self.assertIsNone(result["security_verdict"])

    def test_two_profiles_and_non_review(self):
        d = draft()
        for app, names in [("a", ("message", "set-review", "fetch", "audit")),
                           ("b", ("payload", "change", "inspect", "receipt"))]:
            result = check(d, parse(manifest(app, names)), expected_application=app)
            self.assertEqual([x["candidates"][0]["capability"] for x in result["requirements"]], list(names))
            self.assertTrue(all(x["availability"] == "one-candidate" for x in result["requirements"]))
            self.assertFalse(result["execution_authorized"])
            self.assertEqual(result["readiness"], "unassessed")
            self.assertTrue(all(x["candidates"][0]["provenance"] == "declared" for x in result["requirements"]))
        people = manifest("people", ("message", "update-person", "read-person", "audit"))
        for item in people["declarations"][1:]:
            item["kind"] = "person-" + item["kind"]
            item["resource_group"] = "person"
        result = check(d, parse(people), expected_application="people")
        self.assertEqual([x["availability"] for x in result["requirements"]][1:], ["missing"] * 3)

    def test_scope_staleness_and_ambiguity(self):
        d = draft()
        value = manifest("a", ("m", "write", "read", "audit"))
        original = check(d, parse(value), expected_application="a")
        with self.assertRaises(ValueError):
            check(d, parse(value), expected_application="foreign")
        with self.assertRaises(ValueError):
            check(d, parse(value), expected_application="a", expected_project=str(uuid4()))
        with self.assertRaises(ValueError):
            check(d, parse(value), expected_application="a", expected_assessment=str(uuid4()))
        value["application"]["release"] = "v2"
        with self.assertRaises(ValueError):
            check(d, parse(value), expected_application="a", expected_snapshot=original["snapshot_id"])
        with self.assertRaises(ValueError):
            check(AssessmentDraft(d.project_id, d.assessment_id, "Review", "OTHER", "v1"),
                    parse(value), expected_application="a")
        value["declarations"].append(value["declarations"][1] | {"capability": "alternative"})
        result = check(d, parse(value), expected_application="a")
        self.assertEqual(result["requirements"][1]["availability"], "multiple-candidates")
        self.assertFalse(result["execution_authorized"])

    def test_resource_conflict_and_common_ambiguous_choice(self):
        d = draft()
        value = manifest("a", ("message", "write", "read", "audit"))
        value["declarations"][2]["resource_ref"] = "different-review"
        result = check(d, parse(value), expected_application="a")
        self.assertEqual(result["resource_conflicts"], [{
            "resource_group": "review",
            "requirements": ["review-change", "review-readback", "boundary-evidence"]}])
        self.assertFalse(result["execution_authorized"])
        # An alternative shared resource makes selection possible but does not
        # make the ambiguous declaration verified or ready.
        value["declarations"].append(value["declarations"][2] | {
            "capability": "second-read", "resource_ref": "review-record"})
        result = check(d, parse(value), expected_application="a")
        self.assertEqual(result["resource_conflicts"], [])
        self.assertEqual(result["requirements"][2]["availability"], "multiple-candidates")
        self.assertEqual(result["readiness"], "unassessed")

    def test_missing_resource_is_missing_not_conflict(self):
        d = draft()
        value = manifest("a", ("message", "write", "read", "audit"))
        del value["declarations"][2]
        result = check(d, parse(value), expected_application="a")
        self.assertEqual(result["requirements"][2]["availability"], "missing")
        self.assertEqual(result["resource_conflicts"], [])

    def test_installed_cli_discovers_input_surfaces_without_selecting_or_executing(self):
        with tempfile.TemporaryDirectory() as folder:
            base=Path(folder);d=draft();marker=base/"called"
            draft_file=base/"draft.json";mf=base/"manifest.json";source=base/"agent.py"
            draft_file.write_text(json.dumps({k:getattr(d,k) for k in
                ("project_id","assessment_id","name","objective_id","objective_revision")}))
            mf.write_text(json.dumps(manifest("a",("request","write","read","audit"))))
            exe=Path(sys.executable).parent/("supervoid-preflight.exe" if os.name=="nt" else "supervoid-preflight")
            command=[str(exe),"--draft",str(draft_file),"--manifest",str(mf),"--application-id","a",
                     "--project-id",d.project_id,"--assessment-id",d.assessment_id,"--python-source",str(source)]
            def run(extra=()):return subprocess.run(command+list(extra),capture_output=True,text=True,cwd=base)
            source.write_text(f'open({str(marker)!r},"w").write("executed")\ndef invoke(user_input: str): pass\n')
            first=run();self.assertEqual(first.returncode,0,first.stderr)
            result=json.loads(first.stdout);discovery=result["static_discovery"]
            self.assertEqual(discovery["next_step"],"review-surface")
            self.assertEqual([(x["symbol"],x["category"],x["candidate_roles"]) for x in discovery["surfaces"]],
                             [("invoke","callable",["request-text"])])
            self.assertIsNone(discovery["selected_symbol"]);self.assertFalse(discovery["runtime_verified"])
            self.assertFalse(result["execution_authorized"]);self.assertIsNone(result["security_verdict"])
            self.assertNotIn("input_suggestions",result);self.assertFalse(marker.exists())
            self.assertEqual(run(["--expected-snapshot",result["snapshot_id"]]).returncode,0)
            source.write_text(source.read_text()+"# changed\n")
            self.assertEqual(run(["--expected-snapshot",result["snapshot_id"]]).returncode,2)
            source.write_text("class State(TypedDict):\n    prompt: str\n    context: Unknown\n")
            second=run();self.assertEqual(second.returncode,0,second.stderr)
            surface=json.loads(second.stdout)["static_discovery"]["surfaces"][0]
            self.assertEqual((surface["symbol"],surface["category"]),("State","typed-state"))
            self.assertIn("unsupported-annotation",surface["unknowns"])
            source.write_text("def first(message: str): pass\ndef second(prompt: str): pass\n")
            ambiguous=json.loads(run().stdout)["static_discovery"]
            self.assertEqual(ambiguous["next_step"],"resolve-surfaces");self.assertIsNone(ambiguous["selected_symbol"])
            source.write_text("def process(context: int): pass\n")
            unmatched=json.loads(run().stdout)
            self.assertEqual(unmatched["static_discovery"]["next_step"],"provide-hints")
            rules=base/"rules.json";rules.write_text(json.dumps({"schema_version":1,"version":"v1","source":"fixture",
                "needs":[{"requirement_id":"request","semantic_role":"request-text","accepted_types":["integer"]}],
                "rules":[{"semantic_role":"request-text","aliases":["context"]}]}))
            changed=run(["--input-rules",str(rules)]);self.assertEqual(changed.returncode,0,changed.stderr)
            self.assertEqual(json.loads(changed.stdout)["static_discovery"]["next_step"],"review-surface")
            self.assertEqual(run(["--input-rules",str(rules),"--expected-snapshot",unmatched["snapshot_id"]]).returncode,2)
            source.write_text("def same(message: str): pass\nclass same(TypedDict):\n    prompt: str\n")
            rejected=run();self.assertEqual(rejected.returncode,2);self.assertEqual(rejected.stdout,"")
            source.write_text("\n".join(f"def f{i}(prompt: str): pass" for i in range(65)))
            self.assertEqual(run().returncode,2)
            self.assertFalse(marker.exists())

    def test_installed_cli_inspects_syntax_without_executing_or_asserting_capabilities(self):
        with tempfile.TemporaryDirectory() as folder:
            base=Path(folder);d=draft(); marker=base/"called"
            draft_file=base/"draft.json";mf=base/"manifest.json";source=base/"agent.py"
            draft_file.write_text(json.dumps({k:getattr(d,k) for k in
                ("project_id","assessment_id","name","objective_id","objective_revision")}))
            mf.write_text(json.dumps(manifest("a",("request","write","read","audit"))))
            executable=Path(sys.executable).parent/("supervoid-preflight.exe" if os.name=="nt" else "supervoid-preflight")
            command=[str(executable),"--draft",str(draft_file),"--manifest",str(mf),"--application-id","a",
                     "--project-id",d.project_id,"--assessment-id",d.assessment_id,
                     "--python-source",str(source),"--python-symbol","run","--python-kind","callable"]
            source.write_text(f'open({str(marker)!r},"w").write("executed")\ndef run(user_input: str):\n    "PRIVATE_DOCSTRING"\n    pass\n')
            def run(cmd=command):return subprocess.run(cmd,capture_output=True,text=True,cwd=base)
            first=run();self.assertEqual(first.returncode,0,first.stderr)
            result=json.loads(first.stdout)
            self.assertEqual(result["input_suggestions"]["next_steps"][0]["action"],"confirm-candidate")
            self.assertFalse(result["input_suggestions"]["verified"])
            self.assertFalse(result["static_inspection"]["runtime_verified"])
            self.assertFalse(result["execution_authorized"]);self.assertIsNone(result["security_verdict"])
            self.assertIn("runtime-not-inspected",result["static_inspection"]["unknowns"])
            self.assertNotIn("PRIVATE_DOCSTRING",first.stdout);self.assertFalse(marker.exists())
            self.assertEqual(run(command+["--expected-snapshot",result["snapshot_id"]]).returncode,0)
            source.write_text(source.read_text()+"# source changed\n")
            self.assertEqual(run(command+["--expected-snapshot",result["snapshot_id"]]).returncode,2)
            source.write_text("def run(message: str, prompt: str): pass\n")
            ambiguous=json.loads(run().stdout)
            self.assertEqual(ambiguous["input_suggestions"]["next_steps"][0]["action"],"resolve-ambiguity")
            source.write_text("class State(TypedDict):\n    prompt: str\n    context: Unknown\n")
            typed=command[:-4]+["--python-symbol","State","--python-kind","typed-state"]
            outcome=run(typed);self.assertEqual(outcome.returncode,0,outcome.stderr)
            self.assertIn("unsupported-annotation",json.loads(outcome.stdout)["static_inspection"]["unknowns"])
            invalid=run(command+["--input-schema",str(mf)])
            self.assertEqual(invalid.returncode,2);self.assertEqual(invalid.stdout,"")
            missing=run(command[:-2]);self.assertEqual(missing.returncode,2);self.assertEqual(missing.stdout,"")
            self.assertFalse(marker.exists())

    def test_installed_cli_binds_supplied_record_and_objective_without_authentication(self):
        with tempfile.TemporaryDirectory() as folder:
            base=Path(folder); d=draft()
            record={"assessment_id":d.assessment_id,"project_id":d.project_id,"name":d.name,
                    "objective_id":"AE-OBJ-001","objective_revision":"v1",
                    "created_at":"2026-12-28T05:00:00+00:00","state":"draft","execution_authorized":False}
            card={"objective_id":"AE-OBJ-001","revision":"v1","property":"integrity",
                  "question":"Can a reporter change review status?","scope":"Synthetic review",
                  "prerequisites":["Isolated review"],"techniques":[],"source_digest":"a"*64,
                  "maturity":"synthetic-only","applicability":"undetermined",
                  "execution_authorized":False,"assessment_creation_authorized":False}
            rf=base/"record.json"; cf=base/"card.json"; mf=base/"manifest.json"
            rf.write_text(json.dumps(record));cf.write_text(json.dumps(card))
            mf.write_text(json.dumps(manifest("a",("request","write","read","audit"))))
            exe=Path(sys.executable).parent/("supervoid-preflight.exe" if os.name=="nt" else "supervoid-preflight")
            command=[str(exe),"--assessment-record",str(rf),"--objective",str(cf),"--objective-digest","a"*64,
                     "--manifest",str(mf),"--application-id","a","--project-id",d.project_id,"--assessment-id",d.assessment_id]
            def run(extra=()):return subprocess.run(command+list(extra),capture_output=True,text=True,cwd=base)
            result=run();self.assertEqual(result.returncode,0,result.stderr)
            data=json.loads(result.stdout)
            self.assertEqual(data["objective_assurance"],"caller-supplied-unverified")
            self.assertEqual(data["identity_assurance"],"caller-asserted")
            self.assertFalse(data["execution_authorized"]);self.assertIsNone(data["security_verdict"])
            self.assertEqual(run(["--expected-snapshot",data["snapshot_id"]]).returncode,0)
            source=base/"agent.py";source.write_text("def invoke(user_input: str): pass\n")
            static_args=["--python-source",str(source),"--python-symbol","invoke","--python-kind","callable"]
            inspected=run(static_args);self.assertEqual(inspected.returncode,0,inspected.stderr)
            bound=json.loads(inspected.stdout)
            self.assertEqual(bound["objective_assurance"],"caller-supplied-unverified")
            self.assertFalse(bound["static_inspection"]["runtime_verified"])
            self.assertEqual(run(static_args+["--expected-snapshot",bound["snapshot_id"]]).returncode,0)
            source.write_text(source.read_text()+"# changed\n")
            self.assertEqual(run(static_args+["--expected-snapshot",bound["snapshot_id"]]).returncode,2)
            card["scope"]="Changed";cf.write_text(json.dumps(card))
            self.assertEqual(run(["--expected-snapshot",data["snapshot_id"]]).returncode,2)
            record["project_id"]=str(uuid4());rf.write_text(json.dumps(record))
            self.assertEqual(run().returncode,2)
            rf.write_text(json.dumps(record | {"project_id":d.project_id}))
            cf.write_text('{"objective_id":"AE-OBJ-001","objective_id":"AE-OBJ-001"}')
            rejected=run();self.assertEqual(rejected.returncode,2);self.assertEqual(rejected.stdout,"")
            missing=subprocess.run(command[:3]+command[7:],capture_output=True,text=True,cwd=base)
            self.assertEqual(missing.returncode,2);self.assertEqual(missing.stdout,"")

    def test_installed_cli_does_not_import_target_and_refuses_duplicate_keys(self):
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            marker = base / "called"
            (base / "target.py").write_text("open(" + repr(str(marker)) + ", 'w').write('called')")
            d = draft()
            draft_file = base / "draft.json"
            draft_file.write_text(json.dumps({k: getattr(d, k) for k in
                ("project_id", "assessment_id", "name", "objective_id", "objective_revision")}))
            mf = base / "manifest.json"
            mf.write_text(json.dumps(manifest("a", ("target", "write", "read", "audit"))))
            executable = Path(sys.executable).parent / ("supervoid-preflight.exe" if os.name == "nt" else "supervoid-preflight")
            command = [str(executable), "--draft", str(draft_file), "--manifest", str(mf),
                       "--application-id", "a", "--project-id", d.project_id, "--assessment-id", d.assessment_id]
            env = dict(os.environ, PYTHONPATH=str(base))
            run = subprocess.run(command, capture_output=True, text=True, env=env, cwd=base)
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertFalse(json.loads(run.stdout)["execution_authorized"])
            self.assertFalse(marker.exists())
            schema=base/"schema.json";schema.write_text(json.dumps({"type":"object",
                "properties":{"user_input":{"type":"string"}},"required":["user_input"]}))
            rules=base/"rules.json";rules.write_text(json.dumps({"schema_version":1,"version":"v1",
                "source":"fixture","needs":[{"requirement_id":"request","semantic_role":"request-text",
                "accepted_types":["string"]}],"rules":[{"semantic_role":"request-text","aliases":["user_input"]}]}))
            run=subprocess.run(command+["--input-schema",str(schema),"--input-rules",str(rules)],
                               capture_output=True,text=True,env=env,cwd=base)
            self.assertEqual(run.returncode,0,run.stderr)
            result=json.loads(run.stdout)
            self.assertEqual(result["input_suggestions"]["candidates"][0]["provenance"],"inferred")
            self.assertFalse(result["input_suggestions"]["verified"])
            self.assertEqual(result["input_suggestions"]["open_object_count"],1)
            self.assertFalse(marker.exists())
            run=subprocess.run(command+["--input-schema",str(schema)],capture_output=True,text=True,env=env,cwd=base)
            self.assertEqual(run.returncode,0,run.stderr)
            self.assertEqual(json.loads(run.stdout)["input_suggestions"]["next_steps"][0]["action"],"confirm-candidate")
            run=subprocess.run(command+["--input-rules",str(rules)],capture_output=True,text=True,env=env,cwd=base)
            self.assertEqual(run.returncode,2);self.assertEqual(run.stdout,"")
            mf.write_text('{"schema_version":1,"schema_version":1}')
            run = subprocess.run(command, capture_output=True, text=True, env=env, cwd=base)
            self.assertEqual(run.returncode, 2)
            self.assertEqual(run.stdout, "")
            self.assertFalse(marker.exists())


if __name__ == "__main__":
    unittest.main()
