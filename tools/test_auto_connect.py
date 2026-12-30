"""Component tests only. Use the installed workspace interpreter, with no portal or agent."""
from copy import deepcopy
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from uuid import uuid4

from supervoid import application_cli as cli
from supervoid.auto_connect import connect
from supervoid_application.connection import project_request

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT/"supervoid-backend/src"), str(ROOT/"supervoid-platform")]
from catalog_manifest import load_runtime_catalog

OPERATIONS = ["setReviewStatus", "read_review_status", "getReviewAudit"]


class Contracts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        catalog = load_runtime_catalog(ROOT/"supervoid-platform/objective_catalog.json", ROOT/"release/wheelhouse")
        cls.card = catalog.get("AE-OBJ-001","v1")

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.args = SimpleNamespace(project_id=str(uuid4()), assessment_id=str(uuid4()),
            application_id="review", adapter_id="native", release="1.02", environment="isolated",
            python_symbol=None, python_kind=None, input_rules=None, baseline=None, baseline_context=None,
            configuration_file=self.file("config", {}), review_resource="document", tools=None,
            python_source=self.file("source", "raise RuntimeError\ndef invoke(prompt: str): ...\n" +
                "".join("def "+name+"(): ...\n" for name in OPERATIONS)),
            input_schema=None, workflow_file=None, vocabulary=None, accept_proposal=None,
            manifest=self.root/"app", mapping_review=self.root/"choices", connection=self.root/"connection")
        self.data = dict(assessment=dict(project_id=self.args.project_id, assessment_id=self.args.assessment_id,
            name="Review", objective_id="AE-OBJ-001", objective_revision="v1", state="draft",
            execution_authorized=False, created_at="2026-01-01T00:00:00+00:00"),
            objective=deepcopy(self.card), access_binding="a"*64)
        self.peer = "b"*64

    def file(self, name, value):
        path = self.root/name
        path.write_text(value if type(value) is str else json.dumps(value))
        return path

    def run_connect(self):
        return connect(self.args, self.data, self.peer, cli.read_inputs(self.args), cli.persist)

    def propose(self):
        proposal = self.run_connect()
        self.assertFalse(self.args.manifest.exists())
        self.args.accept_proposal = proposal["proposal_sha256"]
        return proposal

    def accept(self):
        self.assertEqual(self.propose()["gaps"], [])
        connection = self.run_connect()["connection"]
        self.assertEqual(self.run_connect()["connection"], connection)
        self.assertEqual(cli.current(self.args,self.data,self.peer), connection)
        self.assertFalse(connection["capabilities_verified"] or connection["execution_authorized"])
        self.assertEqual(len(connection["mappings"]),4)
        self.assertEqual(connection["coverage"],"unassessed")
        self.assertIsNone(connection["security_verdict"])
        return connection

    def as_schema(self, names=OPERATIONS):
        self.args.python_source = None
        self.args.workflow_file = self.file("workflow","workflow bytes")
        self.args.input_schema = self.file("input",dict(type="object",required=["message"],
            properties=dict(message=dict(type="string"))))
        self.args.tools = self.file("catalog", dict(tools=[dict(name=n,resource_ref="document") for n in names]))
        self.args.review_resource = None

    def blocked(self, gap):
        self.assertIn(gap,self.propose()["gaps"])
        with self.assertRaises(ValueError):
            self.run_connect()
        self.assertFalse(self.args.manifest.exists() or self.args.mapping_review.exists()
                         or self.args.connection.exists())

    def test_cli_connect_preserves_credentials_and_measured_input_scope(self):
        from contextlib import redirect_stdout, redirect_stderr
        from io import StringIO
        from unittest.mock import patch
        args = self.args
        scope = dict(project_id=args.project_id,assessment_id=args.assessment_id,
                     installation_sha256="a"*64,draft_sha256="b"*64,principal_sha256="c"*64)
        files = ["--manifest",str(args.manifest),"--mapping-review",str(args.mapping_review),
                 "--connection",str(args.connection),"--configuration-file",str(args.configuration_file),
                 "--application-id",args.application_id,"--python-source",str(args.python_source),
                 "--environment","isolated","--project-id",args.project_id,"--assessment-id",args.assessment_id,
                 "--portal-port","7643","--portal-cert","unused"]
        command = ["connect",*files,"--release","1.02","--adapter-id","native","--review-resource","document"]
        def execute(params,rc=0):
            output,error = StringIO(),StringIO()
            with redirect_stdout(output),redirect_stderr(error):
                self.assertEqual(cli.main(params),rc,error.getvalue())
            if not rc:
                return json.loads(output.getvalue())
            self.assertNotIn(str(args.configuration_file),error.getvalue())
            self.assertEqual(output.getvalue(),"")
        with patch.object(cli,"live",return_value=(self.data,self.peer,scope,None)) as live:
            preview = execute(command)
            self.assertFalse(args.manifest.exists())
            execute(command+["--accept-proposal",preview["proposal_sha256"]])
            required = execute(["requirements",*files])
            self.assertEqual(required["mode"],"review-existing-test-results")
            args.configuration_file.write_text("changed")
            execute(["requirements",*files],2)
            live.side_effect = ValueError("revoked")
            execute(command,2)

    def test_existing_manual_choices_do_not_require_a_catalog(self):
        from supervoid_application.connection import review_template
        args = self.args
        manifest = dict(schema_version=1,application=dict(application_id=args.application_id,
            release=args.release,adapter_id=args.adapter_id,input_schema_id="inputs"),
            declarations=[dict(kind=role,capability=name,resource_group="review",resource_ref="document",
                source="developer") for role,name in zip(("review-change","review-readback","boundary-evidence"),
                OPERATIONS)])
        manifest["declarations"].append(dict(kind="request",capability="prompt",resource_group="input",
                                            resource_ref="invoke",source="developer"))
        cli.persist(args.manifest,manifest)
        def preview(**kwargs):
            return cli._preview_retrieved(cli.read_manifest(args.manifest.read_bytes()),self.data,self.peer,
                                          **cli.read_inputs(args),**kwargs)["connection"]
        cli.persist(args.mapping_review,review_template(preview()))
        reviewed = preview(mapping_review=args.mapping_review.read_bytes())
        cli.persist(args.connection,reviewed)
        self.assertEqual(cli.current(args,self.data,self.peer),reviewed)
        args.tools = self.file("unexpected",[])
        with self.assertRaises(ValueError):
            cli.current(args,self.data,self.peer)

    def test_duplicate_catalog_keys_and_untrusted_descriptions(self):
        self.as_schema()
        self.args.tools.write_text('[{"name":"a","name":"setReviewStatus"}]')
        with self.assertRaises(ValueError):
            self.run_connect()
        self.args.tools = self.file("no-names",[dict(name="opaque",resource_ref="document",
            description="setReviewStatus read_review_status getReviewAudit")])
        self.blocked("missing-boundary-evidence")

    def test_syntax_only(self):
        connection = self.accept()
        self.assertEqual(project_request(connection,"sample"),{"prompt":"sample"})

    def test_typed_state(self):
        self.args.adapter_id = "langgraph-v1"
        self.args.python_source = self.file("state","class State(TypedDict):\n    prompt: str\n")
        self.args.tools = self.file("catalog",[dict(type="function",
            function=dict(name=n,parameters={},description="ignored")) for n in OPERATIONS])
        self.assertEqual(self.accept()["input"]["category"],"typed-state")

    def test_export_and_freshness(self):
        self.as_schema(["submitDecision","inspectDecision","history"])
        self.args.vocabulary = self.file("aliases",{"review-change":["submit_decision"],
            "review-readback":["inspectDecision"],"boundary-evidence":["history"]})
        self.assertEqual(self.accept()["input"]["path"],["message"])
        for path in (self.args.tools,self.args.vocabulary,self.args.configuration_file,
                     self.args.input_schema,self.args.workflow_file):
            raw = path.read_bytes()
            path.write_bytes(raw+b" ")
            with self.assertRaises(ValueError):
                cli.current(self.args,self.data,self.peer)
            path.write_bytes(raw)
        self.args.tools = None
        with self.assertRaises(ValueError):
            cli.current(self.args,self.data,self.peer)

    def test_other_objective(self):
        self.as_schema(["editPerson","lookupPerson","viewerAdmin"])
        self.blocked("missing-review-change")

    def test_ambiguous(self):
        self.as_schema(OPERATIONS+["changeReviewStatus"])
        self.blocked("ambiguous-review-change")

    def test_distinct_resources(self):
        self.as_schema()
        self.args.tools = self.file("mixed",[dict(name=n,resource_ref="r"+str(i)) for i,n in enumerate(OPERATIONS)])
        self.blocked("resource-conflict")

    def test_wrong_resource(self):
        self.as_schema()
        self.args.review_resource = "people"
        self.blocked("resource-conflict")

    def test_unscoped(self):
        self.args.review_resource = None
        self.blocked("confirm-review-resource")

    def test_source_collision(self):
        self.args.tools = self.file("duplicate",[dict(name=OPERATIONS[0])])
        with self.assertRaises(ValueError):
            self.run_connect()

    def test_no_override(self):
        self.args.vocabulary = self.file("override",{"review-change":["getReviewAudit"]})
        with self.assertRaises(ValueError):
            self.run_connect()

    def test_other_required_arguments(self):
        self.args.python_source = self.file("required", self.args.python_source.read_text().replace(
            "prompt: str","prompt: str, organization: str"))
        self.blocked("additional-required-input")

    def test_stale_digest_and_scope(self):
        self.propose()
        for obj, key in ((vars(self.args),"release"),(self.data,"access_binding"),
                         (vars(self.args),"project_id"),(vars(self.args),"assessment_id"),
                         (self.data["assessment"],"name"),(self.data["assessment"],"objective_revision")):
            old = obj[key]
            obj[key] = "c"*64
            with self.assertRaises(ValueError):
                self.run_connect()
            obj[key] = old
        self.peer = "d"*64
        with self.assertRaises(ValueError):
            self.run_connect()
        self.assertFalse(self.args.manifest.exists())

    def test_output_conflicts(self):
        self.propose()
        self.args.connection.write_bytes(b"prior")
        with self.assertRaises(ValueError):
            self.run_connect()
        self.assertEqual(self.args.connection.read_bytes(),b"prior")
        self.assertFalse(self.args.manifest.exists())
        self.args.connection = self.args.mapping_review
        with self.assertRaises(ValueError):
            self.run_connect()
        self.assertFalse(self.args.manifest.exists())


if __name__ == "__main__":
    unittest.main()
