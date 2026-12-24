"""Real domain services + disposable SQLite fixtures, no running platform."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import tempfile
import unittest
from uuid import uuid4
from fixture_repository import FixtureProjects
from fixture_assessments import FixtureAssessments
from supervoid_engine_backend.projects import HumanPrincipal, Projects, NewProject, Conflict, Missing
from supervoid_engine_backend.assessments import Assessments, NewAssessment


def uid(): return str(uuid4())


class AssessmentProjectIntegration(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.projects_repo = FixtureProjects(Path(self.tmp.name) / "test.sqlite", create=True)
        self.principal = HumanPrincipal(uid(),uid())
        self.projects = Projects(self.projects_repo)
        self.p1 = self.projects.create(self.principal,NewProject(uid(),"Same name"))[0]
        self.p2 = self.projects.create(self.principal,NewProject(uid(),"Same name"))[0]
        self.repo = FixtureAssessments(self.projects_repo)
        self.repo.install_fixture_schema()
        with self.projects_repo.connection() as db:
            db.execute("INSERT INTO fixture_objective VALUES (?,?,?)",("OBJ-1","v1",1))
            db.execute("INSERT INTO fixture_objective VALUES (?,?,?)",("OBJ-1","v2",0))
        self.service = Assessments(self.repo)
        self.command = NewAssessment(uid(),"First assessment","OBJ-1","v1")

    def test_real_project_service_groups_multiple_distinct_assessments(self):
        first, _ = self.service.create(self.principal,self.p1.project_id,self.command)
        second, _ = self.service.create(self.principal,self.p1.project_id,
                                         NewAssessment(uid(),"First assessment","OBJ-1","v1"))
        self.assertNotEqual(first.assessment_id,second.assessment_id)
        self.assertEqual(self.service.get(self.principal,self.p1.project_id,first.assessment_id),first)
        with self.assertRaises(Missing):
            self.service.get(self.principal,self.p2.project_id,first.assessment_id)

    def test_parallel_retry_and_collision_are_atomic(self):
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(lambda _: self.service.create(
                self.principal,self.p1.project_id,self.command),range(4)))
        self.assertEqual(len({record.assessment_id for record,_ in results}),1)
        self.assertEqual(sum(made for _,made in results),1)
        with self.assertRaises(Conflict):
            self.service.create(self.principal,self.p1.project_id,
                                NewAssessment(self.command.request_id,"Changed","OBJ-1","v1"))

    def test_viewer_can_read_not_create_and_revocation_blocks_read(self):
        assessment, _ = self.service.create(self.principal,self.p1.project_id,self.command)
        viewer = HumanPrincipal(self.principal.organization_id,uid())
        with self.projects_repo.connection() as db:
            db.execute("INSERT INTO project_member VALUES (?,?,?,?)",
                       (viewer.organization_id,self.p1.project_id,viewer.user_id,"viewer"))
        self.assertEqual(self.service.get(viewer,self.p1.project_id,assessment.assessment_id),assessment)
        with self.assertRaises(PermissionError):
            self.service.create(viewer,self.p1.project_id,NewAssessment(uid(),"Try","OBJ-1","v1"))
        with self.projects_repo.connection() as db:
            db.execute("DELETE FROM project_member WHERE organization_id=? AND project_id=? AND user_id=?",
                       (viewer.organization_id,self.p1.project_id,viewer.user_id))
        with self.assertRaises(Missing):
            self.service.get(viewer,self.p1.project_id,assessment.assessment_id)

    def test_retired_objective_cannot_be_retried_as_newly_eligible(self):
        assessment, _ = self.service.create(self.principal,self.p1.project_id,self.command)
        with self.projects_repo.connection() as db:
            db.execute("UPDATE fixture_objective SET selectable=0 WHERE objective_id=? AND revision=?",
                       ("OBJ-1","v1"))
        with self.assertRaises(ValueError):
            self.service.create(self.principal,self.p1.project_id,self.command)
        self.assertEqual(self.service.get(self.principal,self.p1.project_id,assessment.assessment_id),assessment)

    def test_wrong_org_and_unavailable_objective_refused(self):
        foreign = HumanPrincipal(uid(),self.principal.user_id)
        with self.assertRaises(Missing):
            self.service.create(foreign,self.p1.project_id,self.command)
        with self.assertRaises(ValueError):
            self.service.create(self.principal,self.p1.project_id,NewAssessment(uid(),"Test","OBJ-1","v2"))
        with self.projects_repo.connection() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM fixture_assessment").fetchone()[0],0)


if __name__ == "__main__":
    unittest.main()
