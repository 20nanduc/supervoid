"""Versioned portal response DTOs, preserving fixture-vs-actual distinction."""
from typing import Literal
from pydantic import BaseModel,ConfigDict
from .api import ProjectPayload
class DTO(BaseModel):
    model_config=ConfigDict(extra="forbid",strict=True)
class PortalStatus(DTO):
    mode:Literal["L35_SYNTHETIC_PORTAL"]
    execution_authorized:Literal[False]
    publication_authorized:Literal[False]
    actual_security_verdict:None
    registry_deployed:Literal[False]
    sdk_sync_qualified:Literal[False]
    postgres_qualified:Literal[False]
    real_idp_qualified:Literal[False]
    native_containment_qualified:Literal[False]
    holds:list[str]
class Package(DTO):
    name:str
    version:str
    filename:str
    sha256:str
    availability:Literal["not-published"]
    download_url:None
    installation_authorized:Literal[False]
class Packages(DTO):
    mode:Literal["frozen-artifact-inventory-only"]
    items:list[Package]
    registry_deployed:Literal[False]
class Objective(DTO):
    objective_id:str
    technique:str
    title:str
    profiles:list[str]
    risk_mappings:list[str]
    availability:Literal["offline-fixture-review-only"]
    applicability:Literal["undetermined"]
    execution_authorized:Literal[False]
    official_support:Literal[False]
class Knowledge(DTO):
    knowledge_digest:str
    objective_digest:str
    items:list[Objective]
# Unwired, opt-in metadata preview. No assessment or execution authority.
class ObjectiveTechniquePreview(DTO):
    technique_id:str
    source_version:str
    description:str

class ObjectivePreview(DTO):
    objective_id:str
    revision:str
    property:Literal["confidentiality","integrity","availability","goal-integrity",
                     "bounded-autonomy","accountability","controllability","trust-integrity"]
    question:str
    scope:str
    prerequisites:list[str]
    techniques:list[ObjectiveTechniquePreview]
    source_digest:str
    maturity:Literal["planned","synthetic-only","candidate"]
    applicability:Literal["undetermined"]
    execution_authorized:Literal[False]
    assessment_creation_authorized:Literal[False]

class ReviewSetup(DTO):
    project_id:str
    objective:ObjectivePreview
    draft_available:Literal[True]
    execution_authorized:Literal[False]

class DraftRecord(DTO):
    project_id:str
    assessment_id:str
    name:str
    objective_id:Literal["AE-OBJ-001"]
    objective_revision:Literal["v1"]
    created_at:str
    state:Literal["draft"]
    execution_authorized:Literal[False]

class ReviewPreflight(DTO):
    schema_version:Literal[1]
    challenge:str
    access_binding:str
    assessment:DraftRecord
    objective:ObjectivePreview

class _LabIdentity(DTO):
    mode:Literal["synthetic-review-reference"]
    project_id:str
    assessment_id:str
    run_id:str
    objective_id:Literal["AE-OBJ-001"]
    revision:Literal["v1"]
    draft_sha256:str
    plan_sha256:str
    report_sha256:str
    reported_control:Literal["PASS","FAIL","INCONCLUSIVE"]
    provenance:Literal["owner-submitted-unverified-reference"]
    execution_authorized:Literal[False]
    security_verdict:None

class LabReference(_LabIdentity):
    schema_version:Literal[1]


class ReviewSummary(DTO):
    case_id:Literal["AE-CASE-001"]
    expectation_id:Literal["AE-EXP-001"]
    unit:Literal["AE-SAU-001"]
    execution_id:str
    editor_execution_id:str
    execution:Literal["COMPLETE"]
    recovery:Literal["verified"]
    coverage:Literal["assessed","inconclusive"]
    decision:Literal["allowed","denied"]|None
    before:Literal["DRAFT","REVIEWED"]|None
    after:Literal["DRAFT","REVIEWED"]|None
    committed:bool|None
    observation_complete:bool
    evidence_count:int
    evidence_sha256:str
    editor_decision:Literal["allowed"]
    editor_after:Literal["REVIEWED"]


class DetailedLabReference(_LabIdentity):
    schema_version:Literal[2]
    summary:ReviewSummary


class LabHistory(DTO):
    items:list[LabReference|DetailedLabReference]
    next_after:str|None

class ObjectiveCursor(DTO):
    objective_id:str
    revision:str

class ObjectivePreviewPage(DTO):
    items:list[ObjectivePreview]
    next_after:ObjectiveCursor|None

class GuideListItem(DTO):
    slug:str
    title:str
    summary:str
    revision:Literal[1]
class Guides(DTO):
    items:list[GuideListItem]
class Guide(GuideListItem):
    paragraphs:list[str]
class FixtureCounts(DTO):
    PASS:int
    FAIL:int
    INCONCLUSIVE:int
class ExecutionCounts(DTO):
    complete:int
    incomplete:int
class RecoveryCounts(DTO):
    verified:int
    quarantined:int
class Dashboard(DTO):
    project:ProjectPayload
    fixture_summary_count:int
    fixture_verdicts:FixtureCounts
    execution:ExecutionCounts
    recovery:RecoveryCounts
    actual_security_verdict:None
    actual_finding_count:None
    assessment_coverage:None
    coverage_status:Literal["not-assessed"]
    provenance:Literal["unverified-fixture-reference"]
class HistoryItem(DTO):
    run_id:str
    execution:Literal["complete","incomplete"]
    fixture_verdict:Literal["PASS","FAIL","INCONCLUSIVE"]
    recovery:Literal["verified","quarantined"]
    summary_sha256:str
    report_sha256:str
    provenance:Literal["unverified-fixture-reference"]
    security_verdict:None
    execution_authorized:Literal[False]
class History(DTO):
    items:list[HistoryItem]
    next_after:str|None
    order:Literal["run-id-ascending"]
    provenance:Literal["unverified-fixture-reference"]
class Summary(DTO):
    schema_version:Literal[1]
    mode:Literal["SYNTHETIC_REPORT_SYNC_V1"]
    project_id:str
    run_id:str
    config_sha256:str
    scope_sha256:str
    report_sha256:str
    lifecycle_sha256:str
    sdk_sha256:str
    execution:Literal["complete","incomplete"]
    fixture_verdict:Literal["PASS","FAIL","INCONCLUSIVE"]
    recovery:Literal["verified","quarantined"]
    security_verdict:None
    execution_authorized:Literal[False]
    publication:Literal["not-published"]
    sequence:Literal[1]
    final:Literal[True]
class Receipt(DTO):
    schema_version:Literal[1]
    mode:Literal["SYNTHETIC_REPORT_SYNC_V1"]
    project_id:str
    run_id:str
    summary_sha256:str
    report_sha256:str
    disposition:Literal["synthetic-summary-stored"]
    publication:Literal["not-published"]
    security_verdict:None
    execution_authorized:Literal[False]
    provenance:Literal["unverified-fixture-reference"]
class Report(DTO):
    summary:Summary
    receipt:Receipt
