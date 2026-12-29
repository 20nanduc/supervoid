"""Synthetic HTTP-to-preflight contract; no product runtime is enabled."""
import json
from uuid import uuid4

from supervoid_application.preflight import draft_from_assessment, preview_assessment_record, preview_assessment_objective
from supervoid_application._mapping.declaration_intake import read_manifest
from test_assessment_api_candidate import AssessmentApiTests


class AssessmentPreflightContractTests(AssessmentApiTests):
    def test_session_listing_checks_identity_order_and_scope(self):
        from datetime import datetime, timezone
        from uuid import UUID
        from test_assessment_session_postgres_candidate import Connection, Cursor
        from supervoid_engine_backend.assessments import Assessments
        from supervoid_engine_backend.assessment_session_postgres_candidate import SessionBoundAssessmentCandidate
        from supervoid_engine_backend.projects import Invalid, Missing
        class ListCursor(Cursor):
            def fetchall(self): return self.conn.rows.pop(0)
        class ListConnection(Connection):
            def cursor(self): return ListCursor(self)
        identity=(UUID(self.owner.organization_id),UUID(self.owner.user_id))
        aid=str(uuid4());stamp=datetime.now(timezone.utc)
        row=("ok",UUID(aid),UUID(self.project.project_id),"Review","AE-OBJ-001","v1",stamp)
        conn=ListConnection([identity,[row]])
        service=Assessments(SessionBoundAssessmentCandidate(lambda _:conn,acknowledge_disposable_identity_risk=True))
        self.assertEqual(service.list(self.owner,self.project.project_id)["items"][0]["assessment_id"],aid)
        self.assertEqual((conn.commits,conn.rollbacks,conn.closes),(1,0,1))
        conn=ListConnection([(UUID(self.owner.organization_id),uuid4())])
        service=Assessments(SessionBoundAssessmentCandidate(lambda _:conn,acknowledge_disposable_identity_risk=True))
        with self.assertRaises(Missing):service.list(self.owner,self.project.project_id)
        self.assertEqual((conn.commits,conn.rollbacks,conn.closes),(0,1,1))
        for rows,error in (([("not_found",None,None,None,None,None,None)],Missing),
                           ([row,row],Invalid),([("ok",UUID(aid),UUID(str(uuid4())),"Review","AE-OBJ-001","v1",stamp)],Invalid)):
            conn=ListConnection([identity,rows])
            service=Assessments(SessionBoundAssessmentCandidate(lambda _:conn,acknowledge_disposable_identity_risk=True))
            with self.assertRaises(error):service.list(self.owner,self.project.project_id)
            self.assertEqual((conn.commits,conn.rollbacks,conn.closes),(0,1,1))

    def test_pinned_catalog_v1_reaches_preflight_without_aliasing(self):
        from pathlib import Path
        from fastapi.testclient import TestClient
        from catalog_manifest import load_runtime_catalog
        from fixture_reports import FixtureReports
        from fixture_portal import FixturePortal
        from supervoid_engine_backend.projects import Projects
        from supervoid_engine_backend.assessments import Assessments
        from supervoid_engine_backend.portal import Portal
        from supervoid_engine_backend.reports import Reports
        from supervoid_engine_backend.portal_api import build_portal_app
        root=Path(__file__).resolve().parents[3]
        catalog=load_runtime_catalog(root/"supervoid-platform/objective_catalog.json",root/"release/wheelhouse")
        with self.projects_repo.connection() as db:
            db.execute("INSERT INTO fixture_objective VALUES (?,?,?)",("AE-OBJ-001","v1",1))
        app=build_portal_app(human=self.access,projects=Projects(self.projects_repo),
            reports=Reports(FixtureReports(self.projects_repo,create=True)),
            portal=Portal(FixturePortal(self.projects_repo)),assessment_service=Assessments(self.repository),
            objective_preview=catalog)
        with TestClient(app) as client:
            created=client.post(self.path,json=self.body|{"objective_id":"AE-OBJ-001"},headers=self.headers())
            self.assertEqual(created.status_code,201)
            record=created.json();aid=record["assessment_id"]
            response=client.get(self.path+"/"+aid+"/objective",headers=self.headers())
            self.assertEqual(response.status_code,200,response.text)
            self.assertEqual(response.json()["revision"],"v1")
            document={"schema_version":1,"application":{"application_id":"app","release":"v1",
                "input_schema_id":"inputs-v1","adapter_id":"native-v1"},"declarations":[]}
            result=preview_assessment_objective(record,response.json(),read_manifest(json.dumps(document).encode()),
                expected_application="app",expected_project=self.project.project_id,expected_assessment=aid,
                expected_objective_digest="4d6587e8bba93714f0c7c326ed58b76241e619240e7694deec72d5234ccd6c18")
            self.assertEqual(result["objective_assurance"],"caller-supplied-unverified")
            self.assertFalse(result["execution_authorized"])
            self.assertTrue(all(r["availability"]=="missing" for r in result["requirements"]))
            # Exercise the installed command with the actual synthetic API response.
            import os, subprocess, sys, tempfile
            with tempfile.TemporaryDirectory() as folder:
                folder=Path(folder)
                record_path=folder/"record.json";card_path=folder/"objective.json";manifest_path=folder/"manifest.json"
                record_path.write_text(json.dumps(record));card_path.write_text(json.dumps(response.json()))
                manifest_path.write_text(json.dumps(document))
                exe=Path(sys.executable).parent/("supervoid-preflight.exe" if os.name=="nt" else "supervoid-preflight")
                command=[str(exe),"--assessment-record",str(record_path),"--objective",str(card_path),
                         "--objective-digest","4d6587e8bba93714f0c7c326ed58b76241e619240e7694deec72d5234ccd6c18",
                         "--manifest",str(manifest_path),"--application-id","app","--project-id",self.project.project_id,
                         "--assessment-id",aid]
                completed=subprocess.run(command,capture_output=True,text=True,cwd=folder)
                self.assertEqual(completed.returncode,0,completed.stderr)
                self.assertEqual(json.loads(completed.stdout),result)
                source=folder/"target.py"; marker=folder/"executed"
                source.write_text(f'open({str(marker)!r},"w").write("called")\ndef process(user_input: str): pass\n')
                inspect=["--python-source",str(source),"--python-symbol","process","--python-kind","callable"]
                completed=subprocess.run(command+inspect,capture_output=True,text=True,cwd=folder)
                self.assertEqual(completed.returncode,0,completed.stderr)
                inspected=json.loads(completed.stdout)
                self.assertEqual(inspected["scope"]["assessment_id"],aid)
                self.assertEqual(inspected["input_suggestions"]["next_steps"][0]["action"],"confirm-candidate")
                self.assertFalse(inspected["static_inspection"]["runtime_verified"])
                self.assertFalse(inspected["execution_authorized"]);self.assertFalse(marker.exists())
                discovered=subprocess.run(command+["--python-source",str(source)],capture_output=True,text=True,cwd=folder)
                self.assertEqual(discovered.returncode,0,discovered.stderr)
                report=json.loads(discovered.stdout)
                self.assertEqual(report["scope"]["assessment_id"],aid)
                self.assertEqual(report["static_discovery"]["next_step"],"review-surface")
                self.assertIsNone(report["static_discovery"]["selected_symbol"])
                self.assertFalse(report["execution_authorized"]);self.assertFalse(marker.exists())
                rejected=subprocess.run(command+["--assessment-id",str(uuid4())],capture_output=True,text=True,cwd=folder)
                self.assertEqual(rejected.returncode,2);self.assertEqual(rejected.stdout,"")

    def test_scoped_descriptor_to_installed_preview(self):
        from fastapi.testclient import TestClient
        from fixture_reports import FixtureReports
        from fixture_portal import FixturePortal
        from supervoid_engine_backend.projects import Projects
        from supervoid_engine_backend.assessments import Assessments
        from supervoid_engine_backend.portal import Portal
        from supervoid_engine_backend.reports import Reports
        from supervoid_engine_backend.portal_api import build_portal_app
        from supervoid_engine_backend.objective_catalog_candidate import ObjectiveCard,ObjectiveCatalog,Property,Maturity
        with self.projects_repo.connection() as db:
            db.execute("INSERT INTO fixture_objective VALUES (?,?,?)", ("AE-OBJ-001", "v1", 1))
        card=ObjectiveCard("AE-OBJ-001","v1",Property.INTEGRITY,"Review status?",
                           "Synthetic",("Isolated state",),(),"a"*64,Maturity.SYNTHETIC)
        app=build_portal_app(human=self.access,projects=Projects(self.projects_repo),
            reports=Reports(FixtureReports(self.projects_repo,create=True)),
            portal=Portal(FixturePortal(self.projects_repo)),assessment_service=Assessments(self.repository),
            objective_preview=ObjectiveCatalog((card,)))
        with TestClient(app) as client:
            created=client.post(self.path,json=self.body|{"objective_id":"AE-OBJ-001"},headers=self.headers())
            self.assertEqual(created.status_code,201)
            record=created.json();aid=record["assessment_id"]
            objective=client.get(self.path+"/"+aid+"/objective",headers=self.headers())
            self.assertEqual(objective.status_code,200)
            document={"schema_version":1,"application":{"application_id":"app","release":"v1",
                "input_schema_id":"inputs-v1","adapter_id":"native-v1"},"declarations":[]}
            result=preview_assessment_objective(record,objective.json(),read_manifest(json.dumps(document).encode()),
                expected_application="app",expected_project=self.project.project_id,
                expected_assessment=aid,expected_objective_digest="a"*64)
            self.assertTrue(all(item["availability"]=="missing" for item in result["requirements"]))
            self.assertFalse(result["execution_authorized"])
            self.assertEqual(result["objective_assurance"],"caller-supplied-unverified")

    def test_authenticated_record_maps_without_authorizing_execution(self):
        with self.projects_repo.connection() as db:
            db.execute("INSERT INTO fixture_objective VALUES (?,?,?)", ("AE-OBJ-001", "v1", 1))
        payload = self.body | {"objective_id": "AE-OBJ-001"}
        created = self.client.post(self.path, json=payload, headers=self.headers())
        self.assertEqual(created.status_code, 201)
        assessment_id = created.json()["assessment_id"]
        url = self.path + "/" + assessment_id
        record = self.client.get(url, headers=self.headers()).json()
        for app, names in (("flat", ("message", "set-review", "read", "audit")),
                           ("nested", ("payload", "change", "inspect", "receipt"))):
            document = {"schema_version": 1, "application": {"application_id": app,
                "release": "v1", "input_schema_id": "inputs-v1", "adapter_id": "native-v1"},
                "declarations": [dict(capability=name, kind=kind, resource_group=group,
                    resource_ref="input" if group == "input" else "review-record", source="developer")
                    for name, kind, group in zip(names,
                        ("request", "review-change", "review-readback", "boundary-evidence"),
                        ("input", "review", "review", "review"))]}
            result = preview_assessment_record(record, read_manifest(json.dumps(document).encode()),
                expected_application=app, expected_project=self.project.project_id,
                expected_assessment=assessment_id)
            self.assertEqual([row["availability"] for row in result["requirements"]], ["one-candidate"]*4)
            self.assertEqual(result["identity_assurance"], "caller-asserted")
            self.assertFalse(result["execution_authorized"])
            self.assertIsNone(result["security_verdict"])
        with self.assertRaises(ValueError):
            draft_from_assessment(record, expected_project=str(uuid4()), expected_assessment=assessment_id)
        with self.projects_repo.connection() as db:
            db.execute("DELETE FROM project_member WHERE project_id=? AND user_id=?",
                       (self.project.project_id, self.owner.user_id))
        self.assertEqual(self.client.get(url, headers=self.headers()).status_code, 404)
