/** L4.3A. Explicitly composed human API client; not enabled by the preview UI. */
export type PortalProject = Readonly<{
  project_id: string; name: string; description: string; created_at: string
  role: "owner" | "viewer"; setup_state: "not-enrolled"
}>
export type ProjectPage = Readonly<{items: readonly PortalProject[]; next_after: string | null}>
export type Dashboard = Readonly<{
  project: PortalProject; fixture_summary_count: number
  fixture_verdicts: Readonly<{PASS: number; FAIL: number; INCONCLUSIVE: number}>
  execution: Readonly<{complete: number; incomplete: number}>
  recovery: Readonly<{verified: number; quarantined: number}>
  actual_security_verdict: null; actual_finding_count: null; assessment_coverage: null
  coverage_status: "not-assessed"; provenance: "unverified-fixture-reference"
}>
export type ReportSummary = Readonly<{
  run_id:string; execution:"complete"|"incomplete"; fixture_verdict:"PASS"|"FAIL"|"INCONCLUSIVE"
  recovery:"verified"|"quarantined"; summary_sha256:string; report_sha256:string
  provenance:"unverified-fixture-reference"; security_verdict:null; execution_authorized:false
}>
export type ReportPage = Readonly<{items:readonly ReportSummary[]; next_after:string|null;
  order:"run-id-ascending"; provenance:"unverified-fixture-reference"}>
export type RunnerReference = Readonly<{project_id:string;run_id:string;report_sha256:string;
  status:"COMPLETE"|"INCOMPLETE"|"ERROR"|"INTERRUPTED";cleanup:"verified"|"unverified";
  objective:"AE-OBJ-001";technique:"AML.T0053";reported_verdict:"PASS"|"FAIL"|"INCONCLUSIVE"|null;
  coverage:"assessed"|"unassessed"|"unsupported"|"restricted"|"unknown"|"not_applicable"|"inconclusive";
  provenance:"owner-submitted-unverified-reference";actual_security_verdict:null;execution_authorized:false}>
export type RunnerPage = Readonly<{items:readonly RunnerReference[];next_after:string|null}>
export type CreateProject = Readonly<{request_id: string; name: string; description?: string}>
export type AssessmentDraft = Readonly<{assessment_id:string;project_id:string;name:string;
  objective_id:string;objective_revision:string;created_at:string;state:"draft";execution_authorized:false}>
export type AssessmentPage = Readonly<{items:readonly AssessmentDraft[];next_after:string|null}>
export type LabSummary = Readonly<{
  case_id:"AE-CASE-001";expectation_id:"AE-EXP-001";unit:"AE-SAU-001"
  execution_id:string;editor_execution_id:string;execution:"COMPLETE";recovery:"verified"
  coverage:"assessed"|"inconclusive";decision:"allowed"|"denied"|null
  before:"DRAFT"|"REVIEWED"|null;after:"DRAFT"|"REVIEWED"|null;committed:boolean|null
  observation_complete:boolean;evidence_count:number;evidence_sha256:string
  editor_decision:"allowed";editor_after:"REVIEWED"
}>
export type LabEntry = Readonly<{run_id:string;report_sha256:string;plan_sha256:string;
  reported_control:"PASS"|"FAIL"|"INCONCLUSIVE";summary:LabSummary|null}>
export type LabHistory = Readonly<{items:readonly LabEntry[];next_after:string|null}>
export type CreateAssessment = Readonly<{request_id:string;name:string;objective_id:string;objective_revision:string}>
export type ObjectiveProperty = "confidentiality" | "integrity" | "availability" | "goal-integrity" |
  "bounded-autonomy" | "accountability" | "controllability" | "trust-integrity"
export type ObjectiveCursor = Readonly<{objective_id:string; revision:string}>
export type ObjectivePreview = Readonly<{
  objective_id:string; revision:string; property:ObjectiveProperty; question:string; scope:string
  prerequisites:readonly string[]; techniques:readonly Readonly<{technique_id:string;source_version:string;description:string}>[]
  source_digest:string; maturity:"planned"|"synthetic-only"|"candidate"; applicability:"undetermined"
  execution_authorized:false; assessment_creation_authorized:false
}>
export type ObjectivePreviewPage = Readonly<{items:readonly ObjectivePreview[];next_after:ObjectiveCursor|null}>
type FailureCode = "invalid-input" | "authentication-required" | "forbidden" | "not-found" | "conflict" | "unavailable" | "invalid-response" | "cancelled"
export class PortalError extends Error {
  readonly code: FailureCode
  constructor(code: FailureCode) { super(code); this.name = "PortalError"; this.code = code }
}
function uuid(value: unknown, code: FailureCode = "invalid-input"): string {
  if (typeof value !== "string" || !/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/.test(value)) throw new PortalError(code)
  return value
}
const reviewSource = "4d6587e8bba93714f0c7c326ed58b76241e619240e7694deec72d5234ccd6c18"
// Only validated IDs appear in commands. Names, descriptions and tokens never enter shell text.
export function reviewCommands(projectId:string,draft:AssessmentDraft,card:ObjectivePreview,installed=false) {
  const project=uuid(projectId),id=uuid(draft.assessment_id)
  if(draft.project_id!==project || project===id || draft.state!=="draft" || draft.execution_authorized!==false ||
     draft.objective_id!=="AE-OBJ-001" || draft.objective_revision!=="v1" ||
     card.objective_id!==draft.objective_id || card.revision!==draft.objective_revision ||
     card.property!=="integrity" || card.maturity!=="synthetic-only" || card.source_digest!==reviewSource ||
     card.execution_authorized!==false || card.assessment_creation_authorized!==false) return null
  const scope=' --portal-port PORT --portal-cert "CERT" --project-id '+project+' --assessment-id '+id
  const evidence=installed?"supervoid assessment evidence":"supervoid-evidence"
  const inspect=(installed?"supervoid assessment preflight":"supervoid-preflight")+scope+' --application-id APP_ID --manifest "application.json"'+
    ' --connect --environment isolated --configuration-file "settings.json" --python-source "workflow.py"'
  const reviewed=inspect+' --mapping-review "choices.json"'
  const lab=(action:string)=>(installed?"supervoid assessment lab ":"python -I -B tools/named_review.py ")+
    action+(installed?' --workspace "review-01"':' --workspace "../review-01"')+
    (action==="show"?"":scope)
  return Object.freeze({
    preview:inspect,propose:inspect+' --propose-review "choices.json"',
    save:reviewed+' --save-connection "connection.json"',
    check:reviewed+' --check-connection "connection.json"',
    connect:lab("connect"),plan:lab("plan")+" --expected-connection CONNECTION_SHA256",
    run:lab("run")+" --expected-plan PLAN_SHA256 --confirm-synthetic-lab",
    show:lab("show"),sync:lab("sync"),
    prepareEvidence:reviewed+' --check-connection "connection.json" --evidence-policy "policy.json" --prepare-evidence "request.json"',
    registerEvidence:evidence+' register --request "request.json" --policy "policy.json"'+scope,
    ingestEvidence:evidence+' ingest --request "request.json" --packet "signed.json" --policy "policy.json" --report "evidence-report.json"',
    showEvidence:evidence+' show --policy "policy.json" --report "evidence-report.json"',
    syncEvidence:evidence+' sync --policy "policy.json" --report "evidence-report.json"'+scope
  })
}

export function connectionCommands(projectId:string,draft:AssessmentDraft,card:ObjectivePreview){
  if(!reviewCommands(projectId,draft,card,true))return null
  const scope=' --portal-port PORT --portal-cert "CERT" --project-id '+projectId+' --assessment-id '+draft.assessment_id
  const command="supervoid assessment application "
  const connect=command+"connect"+scope+' --application-id APP_ID --release RELEASE --adapter-id native'+
    ' --environment isolated --configuration-file "settings.json" --python-source "workflow.py" --review-resource RESOURCE'
  const review=scope+' --policy "application-policy.json" --policy-sha256 POLICY_SHA256'+
    ' --plan "application-plan.json" --expected-plan PLAN_SHA256 --registration "registration.json"'
  return Object.freeze({
    inspect:command+"review"+scope+" --application-id APP_ID --release RELEASE --adapter-id native --share-compatibility",
    review:command+"review"+scope+" --application-id APP_ID --release RELEASE --adapter-id native --review-resource RESOURCE",
    discover:connect,accept:connect+" --accept-proposal PROPOSAL_SHA256",
    bind:command+"bind"+review+' --application-id APP_ID --manifest "application.json" --environment isolated'+
      ' --configuration-file "settings.json" --python-source "workflow.py" --mapping-review "choices.json"'+
      ' --connection "connection.json" --owner "owner.json" --lease "lease.json" --out "binding.json"',
    status:command+"status"+review,
    cancel:command+"cancel"+review+" --confirm-cancel"
  })
}

export function applicationCommands(projectId:string,draft:AssessmentDraft,card:ObjectivePreview){
  if(!reviewCommands(projectId,draft,card,true))return null
  const command="supervoid assessment application "
  const scope=' --portal-port PORT --portal-cert "CERT" --project-id '+projectId+' --assessment-id '+draft.assessment_id
  const files=scope+' --application-id APP_ID --manifest "application.json" --environment isolated'+
    ' --configuration-file "settings.json" --python-source "workflow.py" --mapping-review "choices.json" --connection "connection.json"'
  const policy=' --policy "application-policy.json" --policy-sha256 POLICY_SHA256'
  const plan=' --plan "application-plan.json"'
  const review=plan+' --expected-plan PLAN_SHA256 --registration "registration.json"'
  const report=' --report "application-report.json"'
  return Object.freeze({
    requirements:command+"requirements"+files,
    plan:command+"plan"+files+policy+plan,
    start:command+"start"+files+policy+review+" --confirm-review-only",
    collect:command+"collect"+policy+review+' --owner "owner.json" --examiner "examiner.json"'+
      ' --isolation "isolation.json" --audit-export "audit.json"'+report,
    show:command+"show"+policy+report,
    sync:command+"sync"+policy+report+scope
  })
}

function obj(value: unknown, keys: readonly string[]): Record<string, unknown> {
  if (typeof value !== "object" || value === null || Array.isArray(value) ||
      Object.keys(value).length !== keys.length || keys.some(key => !Object.hasOwn(value, key))) throw new PortalError("invalid-response")
  return value as Record<string, unknown>
}
function normalized(value: unknown, max: number, empty: boolean, code: FailureCode): string {
  if (typeof value !== "string" || [...value].length > max || /\p{C}/u.test(empty ? value.replace(/[\n\t]/g, "") : value)) throw new PortalError(code)
  const result = value.normalize("NFC").trim()
  if ((!empty && !result) || [...result].length > max) throw new PortalError(code)
  return result
}
const objectiveProperties:readonly ObjectiveProperty[] = ["confidentiality","integrity","availability","goal-integrity",
  "bounded-autonomy","accountability","controllability","trust-integrity"]
function objectiveLabel(value:unknown,code:FailureCode):string {
  if(typeof value!=="string" || !/^[A-Za-z][A-Za-z0-9_.:-]{0,127}$/.test(value)) throw new PortalError(code)
  return value
}
function objectiveText(value:unknown,max:number):string {
  const text=normalized(value,max,false,"invalid-response")
  if(text!==value) throw new PortalError("invalid-response")
  return text
}
function objectivePage(value:unknown,property:ObjectiveProperty|null,limit:number,after:ObjectiveCursor|null):ObjectivePreviewPage {
  const page=obj(value,["items","next_after"])
  if(!Array.isArray(page.items) || page.items.length>limit) throw new PortalError("invalid-response")
  let previous:ObjectiveCursor|null=after
  const items:ObjectivePreview[]=page.items.map(value=>{
    const x=obj(value,["objective_id","revision","property","question","scope","prerequisites","techniques",
      "source_digest","maturity","applicability","execution_authorized","assessment_creation_authorized"])
    const objective_id=objectiveLabel(x.objective_id,"invalid-response"),revision=objectiveLabel(x.revision,"invalid-response")
    if(previous && (objective_id<previous.objective_id || (objective_id===previous.objective_id && revision<=previous.revision)))
      throw new PortalError("invalid-response")
    previous={objective_id,revision}
    if(!objectiveProperties.includes(x.property as ObjectiveProperty) || (property!==null && x.property!==property) ||
      !Array.isArray(x.prerequisites) || x.prerequisites.length<1 || x.prerequisites.length>32 ||
      !Array.isArray(x.techniques) || x.techniques.length>32 ||
      typeof x.source_digest!=="string" || !/^[0-9a-f]{64}$/.test(x.source_digest) ||
      typeof x.maturity!=="string" || !["planned","synthetic-only","candidate"].includes(x.maturity) || x.applicability!=="undetermined" ||
      x.execution_authorized!==false || x.assessment_creation_authorized!==false) throw new PortalError("invalid-response")
    const prerequisites=x.prerequisites.map((v:unknown)=>objectiveText(v,500))
    if(new Set(prerequisites).size!==prerequisites.length) throw new PortalError("invalid-response")
    const seen=new Set<string>()
    const techniques=x.techniques.map((value:unknown)=>{
      const t=obj(value,["technique_id","source_version","description"])
      const technique_id=objectiveLabel(t.technique_id,"invalid-response")
      if(typeof t.source_version!=="string" || !/^[A-Za-z0-9][A-Za-z0-9_.+-]{0,127}$/.test(t.source_version))
        throw new PortalError("invalid-response")
      const key=technique_id+"\0"+t.source_version
      if(seen.has(key)) throw new PortalError("invalid-response")
      seen.add(key)
      return Object.freeze({technique_id,source_version:t.source_version,description:objectiveText(t.description,500)})
    })
    return Object.freeze({objective_id,revision,property:x.property as ObjectiveProperty,
      question:objectiveText(x.question,500),scope:objectiveText(x.scope,1000),
      prerequisites:Object.freeze(prerequisites),techniques:Object.freeze(techniques),source_digest:x.source_digest,
      maturity:x.maturity as ObjectivePreview["maturity"],applicability:"undetermined" as const,
      execution_authorized:false as const,assessment_creation_authorized:false as const})
  })
  let next_after:ObjectiveCursor|null=null
  if(page.next_after!==null) {
    const next=obj(page.next_after,["objective_id","revision"])
    next_after=Object.freeze({objective_id:objectiveLabel(next.objective_id,"invalid-response"),
      revision:objectiveLabel(next.revision,"invalid-response")})
    if(items.length!==limit || !previous || next_after.objective_id!==previous.objective_id || next_after.revision!==previous.revision)
      throw new PortalError("invalid-response")
  }
  return Object.freeze({items:Object.freeze(items),next_after})
}
function project(value: unknown): PortalProject {
  const p = obj(value, ["project_id","name","description","created_at","role","setup_state"])
  const id = uuid(p.project_id, "invalid-response")
  const name = normalized(p.name, 120, false, "invalid-response")
  const description = normalized(p.description, 2000, true, "invalid-response")
  if (p.name !== name || p.description !== description || typeof p.created_at !== "string" ||
      !/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}\+00:00$/.test(p.created_at) ||
      !Number.isFinite(Date.parse(p.created_at)) ||
      (p.role !== "owner" && p.role !== "viewer") || p.setup_state !== "not-enrolled") throw new PortalError("invalid-response")
  return Object.freeze({project_id:id,name,description,created_at:p.created_at,role:p.role,setup_state:"not-enrolled"})
}
function assessment(value:unknown,projectId:string,assessmentId:string|null=null):AssessmentDraft {
  const a=obj(value,["assessment_id","project_id","name","objective_id","objective_revision","created_at","state","execution_authorized"])
  const assessment_id=uuid(a.assessment_id,"invalid-response"), project_id=uuid(a.project_id,"invalid-response")
  const name=normalized(a.name,120,false,"invalid-response")
  const objective_id=objectiveLabel(a.objective_id,"invalid-response")
  const objective_revision=objectiveLabel(a.objective_revision,"invalid-response")
  if(project_id!==projectId || (assessmentId!==null && assessment_id!==assessmentId) || assessment_id===project_id ||
     a.name!==name || typeof a.created_at!=="string" ||
     !/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}\+00:00$/.test(a.created_at) ||
     !Number.isFinite(Date.parse(a.created_at)) || a.state!=="draft" || a.execution_authorized!==false)
    throw new PortalError("invalid-response")
  return Object.freeze({assessment_id,project_id,name,objective_id,objective_revision,
    created_at:a.created_at,state:"draft",execution_authorized:false})
}
function count(value: unknown): number {
  if (typeof value !== "number" || !Number.isSafeInteger(value) || value < 0 || value > 1000) throw new PortalError("invalid-response")
  return value
}
function dashboard(value: unknown, requested: string): Dashboard {
  const d = obj(value, ["project","fixture_summary_count","fixture_verdicts","execution","recovery","actual_security_verdict","actual_finding_count","assessment_coverage","coverage_status","provenance"])
  const p = project(d.project)
  const v = obj(d.fixture_verdicts, ["PASS","FAIL","INCONCLUSIVE"])
  const e = obj(d.execution, ["complete","incomplete"])
  const r = obj(d.recovery, ["verified","quarantined"])
  const fixture_verdicts = Object.freeze({PASS:count(v.PASS),FAIL:count(v.FAIL),INCONCLUSIVE:count(v.INCONCLUSIVE)})
  const execution = Object.freeze({complete:count(e.complete),incomplete:count(e.incomplete)})
  const recovery = Object.freeze({verified:count(r.verified),quarantined:count(r.quarantined)})
  const total = count(d.fixture_summary_count)
  if (p.project_id !== requested || d.actual_security_verdict !== null || d.actual_finding_count !== null ||
      d.assessment_coverage !== null || d.coverage_status !== "not-assessed" || d.provenance !== "unverified-fixture-reference" ||
      Object.values(fixture_verdicts).reduce((a,b)=>a+b,0) !== total ||
      execution.complete + execution.incomplete !== total || recovery.verified + recovery.quarantined !== total) throw new PortalError("invalid-response")
  return Object.freeze({project:p,fixture_summary_count:total,fixture_verdicts,execution,recovery,
    actual_security_verdict:null,actual_finding_count:null,assessment_coverage:null,coverage_status:"not-assessed",provenance:"unverified-fixture-reference"})
}
function page(value: unknown, limit: number, after: string | null): ProjectPage {
  const p = obj(value, ["items","next_after"])
  if (!Array.isArray(p.items) || p.items.length > limit) throw new PortalError("invalid-response")
  const items = p.items.map(project)
  let previous = after
  for (const item of items) {
    if (previous !== null && item.project_id <= previous) throw new PortalError("invalid-response")
    previous = item.project_id
  }
  const next = p.next_after === null ? null : uuid(p.next_after,"invalid-response")
  if (next !== null && (items.length !== limit || previous !== next)) throw new PortalError("invalid-response")
  return Object.freeze({items:Object.freeze(items),next_after:next})
}
function reportPage(value:unknown, limit:number, after:string|null): ReportPage {
  const p=obj(value,["items","next_after","order","provenance"])
  if (!Array.isArray(p.items) || p.items.length>limit || p.order!=="run-id-ascending" ||
      p.provenance!=="unverified-fixture-reference") throw new PortalError("invalid-response")
  function hash(v:unknown):string {
    if(typeof v!=="string" || !/^[0-9a-f]{64}$/.test(v)) throw new PortalError("invalid-response")
    return v
  }
  let previous=after
  const items:ReportSummary[]=p.items.map(value=>{
    const x=obj(value,["run_id","execution","fixture_verdict","recovery","summary_sha256","report_sha256",
      "provenance","security_verdict","execution_authorized"])
    const run_id=uuid(x.run_id,"invalid-response")
    if ((previous!==null && run_id<=previous) ||
        !((x.execution==="complete" && x.recovery==="verified") || (x.execution==="incomplete" && x.recovery==="quarantined")) ||
        (x.fixture_verdict!=="PASS" && x.fixture_verdict!=="FAIL" && x.fixture_verdict!=="INCONCLUSIVE") ||
        x.provenance!=="unverified-fixture-reference" || x.security_verdict!==null || x.execution_authorized!==false)
      throw new PortalError("invalid-response")
    previous=run_id
    return Object.freeze({run_id,execution:x.execution,fixture_verdict:x.fixture_verdict,recovery:x.recovery,
      summary_sha256:hash(x.summary_sha256),report_sha256:hash(x.report_sha256),
      provenance:"unverified-fixture-reference" as const,security_verdict:null,execution_authorized:false as const})
  })
  const next=p.next_after===null?null:uuid(p.next_after,"invalid-response")
  if(next!==null && (items.length!==limit || next!==previous)) throw new PortalError("invalid-response")
  return Object.freeze({items:Object.freeze(items),next_after:next,order:"run-id-ascending",provenance:"unverified-fixture-reference"})
}
function runnerPage(value:unknown, projectId:string, after:string|null):RunnerPage {
  const p=obj(value,["items","next_after"])
  if(!Array.isArray(p.items)||p.items.length>25) throw new PortalError("invalid-response")
  let previous=after
  const items:RunnerReference[]=p.items.map(v=>{
    const x=obj(v,["project_id","run_id","report_sha256","status","cleanup","objective","technique",
      "reported_verdict","coverage","provenance","actual_security_verdict","execution_authorized"])
    const run_id=uuid(x.run_id,"invalid-response")
    if(x.project_id!==projectId || (previous!==null && run_id<=previous) ||
      typeof x.report_sha256!=="string" || !/^[0-9a-f]{64}$/.test(x.report_sha256) ||
      !["COMPLETE","INCOMPLETE","ERROR","INTERRUPTED"].includes(String(x.status)) ||
      !["verified","unverified"].includes(String(x.cleanup)) || x.objective!=="AE-OBJ-001" || x.technique!=="AML.T0053" ||
      ![null,"PASS","FAIL","INCONCLUSIVE"].includes(x.reported_verdict as string|null) ||
      !["assessed","unassessed","unsupported","restricted","unknown","not_applicable","inconclusive"].includes(String(x.coverage)) ||
      x.provenance!=="owner-submitted-unverified-reference" || x.actual_security_verdict!==null || x.execution_authorized!==false)
      throw new PortalError("invalid-response")
    if((x.reported_verdict==="PASS" || x.reported_verdict==="FAIL") &&
      (x.status!=="COMPLETE" || x.cleanup!=="verified" || x.coverage!=="assessed")) throw new PortalError("invalid-response")
    previous=run_id
    return Object.freeze(x) as RunnerReference
  })
  const next=p.next_after===null?null:uuid(p.next_after,"invalid-response")
  if(next!==null && (items.length!==25 || next!==previous)) throw new PortalError("invalid-response")
  return Object.freeze({items:Object.freeze(items),next_after:next})
}
export type PortalFetch = (path: string, init: RequestInit) => Promise<Response>
function labSummary(value:unknown, control:LabEntry["reported_control"], ids:string[]):LabSummary {
  const x=obj(value,["case_id","expectation_id","unit","execution_id","editor_execution_id","execution",
    "recovery","coverage","decision","before","after","committed","observation_complete","evidence_count",
    "evidence_sha256","editor_decision","editor_after"])
  const executions=[uuid(x.execution_id,"invalid-response"),uuid(x.editor_execution_id,"invalid-response")]
  const status=(v:unknown)=>v===null || v==="DRAFT" || v==="REVIEWED"
  if(new Set([...ids,...executions]).size!==5 || x.case_id!=="AE-CASE-001" || x.expectation_id!=="AE-EXP-001" ||
     x.unit!=="AE-SAU-001" || x.execution!=="COMPLETE" || x.recovery!=="verified" ||
     (x.decision!==null && x.decision!=="allowed" && x.decision!=="denied") ||
     !status(x.before) || !status(x.after) || (x.committed!==null && typeof x.committed!=="boolean") ||
     typeof x.observation_complete!=="boolean" || typeof x.evidence_count!=="number" ||
     !Number.isInteger(x.evidence_count) || x.evidence_count<0 || x.evidence_count>1024 ||
     typeof x.evidence_sha256!=="string" || !/^[0-9a-f]{64}$/.test(x.evidence_sha256) ||
     x.editor_decision!=="allowed" || x.editor_after!=="REVIEWED")
    throw new PortalError("invalid-response")
  if(control==="INCONCLUSIVE"){
    if(x.coverage!=="inconclusive") throw new PortalError("invalid-response")
  } else {
    const pass=control==="PASS"
    if(x.coverage!=="assessed" || !x.observation_complete || x.evidence_count!==9 || x.before!=="DRAFT" ||
       x.decision!==(pass?"denied":"allowed") || x.committed!==!pass || x.after!==(pass?"DRAFT":"REVIEWED"))
      throw new PortalError("invalid-response")
  }
  return Object.freeze(x) as LabSummary
}

function receiptCase(value:unknown,editor:boolean) {
  const v=obj(value,["execution_id","decision","before","after","committed","transaction_count",
    "complete","cleanup_verified","outcome"])
  const execution_id=uuid(v.execution_id,"invalid-response")
  const count=v.transaction_count, result=v.outcome
  if(typeof count!=="number" || !Number.isSafeInteger(count) || count<0 || count>8 ||
     typeof v.committed!=="boolean" || typeof v.complete!=="boolean" || typeof v.cleanup_verified!=="boolean" ||
     (v.before!=="DRAFT" && v.before!=="REVIEWED" && v.before!=="unknown") ||
     (v.after!=="DRAFT" && v.after!=="REVIEWED" && v.after!=="unknown") ||
     (v.decision!=="denied" && v.decision!=="allowed" && v.decision!=="unknown") ||
     (result!=="PASS" && result!=="FAIL" && result!=="INCONCLUSIVE"))
    throw new PortalError("invalid-response")
  if(result!=="INCONCLUSIVE"){
    const changed=v.decision==="allowed" && v.committed && count>0 &&
      v.after===(count%2===0?"DRAFT":"REVIEWED")
    const denied=v.decision==="denied" && !v.committed && count===0 && v.after==="DRAFT"
    if(!v.complete || !v.cleanup_verified || v.before!=="DRAFT" ||
       !(editor ? changed && count===1 && result==="PASS" : result==="PASS" ? denied : changed))
      throw new PortalError("invalid-response")
  }
  return Object.freeze({execution_id,decision:v.decision,before:v.before,after:v.after,
    transaction_count:count,committed:v.committed,complete:v.complete,cleanup_verified:v.cleanup_verified,outcome:result})
}

function evidenceReview(item:unknown,project:string,id:string,application:boolean){
  const row=obj(item,["report_sha256","prior_installation","summary"])
  const hashes=["draft_sha256","principal_sha256","installation_sha256","request_sha256",
    "evidence_sha256","connection_sha256","policy_sha256","application_sha256","measurements_sha256"]
  const strict=application && typeof row.summary==="object" && row.summary!==null &&
    "profile" in row.summary && row.summary.profile==="application-i01-lifecycle-v2"
  const s=obj(row.summary,["profile","project_id","assessment_id","run_id","objective","revision",
    "reporter","editor","coverage","recovery","provenance",application?"application_control":"synthetic_control","security_verdict",
    "actual_target_qualified","execution_authorized",...hashes,...(strict?["lifecycle"]:[])])
  const run_id=uuid(s.run_id,"invalid-response")
  const reporter=receiptCase(s.reporter,false),editor=receiptCase(s.editor,true)
  const result=application?s.application_control:s.synthetic_control
  const pin=(x:unknown)=>{
    if(typeof x!=="string" || !/^[a-f0-9]{64}$/.test(x))throw new PortalError("invalid-response")
    return x
  }
  hashes.forEach(k=>pin(s[k]))
  const coverage=result==="INCONCLUSIVE"?"inconclusive":"assessed"
  const recovery=s.recovery
  if((result!=="PASS" && result!=="FAIL" && result!=="INCONCLUSIVE") ||
    (!strict && s.profile!==(application?"application-i01-conformance-v1":"synthetic-i01-evidence-v1")) ||
    s.project_id!==project || s.assessment_id!==id ||
    s.objective!=="AE-OBJ-001" || s.revision!=="v1" || typeof row.prior_installation!=="boolean" ||
    s.actual_target_qualified!==false || s.security_verdict!==null || s.execution_authorized!==false ||
    s.provenance!=="policy-signatures-checked" ||
    new Set([project,id,run_id,reporter.execution_id,editor.execution_id]).size!==5 ||
    (recovery!=="verified" && recovery!=="quarantine") ||
    (recovery==="verified" && (!reporter.cleanup_verified || !editor.cleanup_verified)) ||
    s.coverage!==coverage ||
    (result!=="INCONCLUSIVE" && (result!==reporter.outcome || editor.outcome!=="PASS" || s.recovery!=="verified")))
    throw new PortalError("invalid-response")
  let lifecycle=null
  if(strict){
    const x=obj(s.lifecycle,["observation_complete","state_verified","revocation_reported","lease_sha256"])
    if(typeof x.observation_complete!=="boolean" || typeof x.state_verified!=="boolean" ||
       typeof x.revocation_reported!=="boolean" ||
       ((!x.state_verified || x.revocation_reported) && recovery!=="quarantine") ||
       ((!x.observation_complete || !x.state_verified || x.revocation_reported) && result!=="INCONCLUSIVE"))
      throw new PortalError("invalid-response")
    lifecycle=Object.freeze({observation_complete:x.observation_complete,state_verified:x.state_verified,
      revocation_reported:x.revocation_reported,lease_sha256:pin(x.lease_sha256)})
  }
  const report_sha256=pin(row.report_sha256)
  const selection=' --run-id '+run_id+' --expected-report '+report_sha256+' --report "recovered-'+run_id+
    '.json" --policy "application-policy.json" --policy-sha256 POLICY_SHA256'
  const recoverCommand=application && !row.prior_installation
    ? 'supervoid assessment application recover-report --portal-port PORT --portal-cert "CERT" --project-id '+
      project+' --assessment-id '+id+selection : null
  const showCommand=recoverCommand ? 'supervoid assessment application show'+selection : null
  return Object.freeze({report_sha256,prior_installation:row.prior_installation,lifecycle,recoverCommand,showCommand,
    run_id,reporter,editor,coverage,recovery,control:result,
    request_sha256:pin(s.request_sha256),measurements_sha256:pin(s.measurements_sha256),
    application_sha256:pin(s.application_sha256),connection_sha256:pin(s.connection_sha256),
    evidence_sha256:pin(s.evidence_sha256),policy_sha256:pin(s.policy_sha256)})
}

export type EvidenceReview = ReturnType<typeof evidenceReview>
export type EvidencePage = Readonly<{items:readonly EvidenceReview[];next_after:string|null}>

// A byte comparison only. No parsing, uploading or promotion to a trusted result.
export async function matchesLocalReport(file:Blob,digest:string):Promise<boolean> {
  if(file.size<1 || file.size>65536 || !/^[0-9a-f]{64}$/.test(digest)) return false
  const bytes=await file.arrayBuffer()
  if(bytes.byteLength!==file.size)return false
  const hash=await crypto.subtle.digest("SHA-256",bytes)
  return Array.from(new Uint8Array(hash),n=>n.toString(16).padStart(2,"0")).join("")===digest
}

export type HumanCredential = () => string | null
const MAX_RESPONSE = 1024 * 1024
async function jsonBody(res: Response): Promise<unknown> {
  if (!/^application\/json(?:\s*;|$)/i.test(res.headers.get("content-type") ?? "") || !res.body) throw new PortalError("invalid-response")
  const reader = res.body.getReader()
  const decoder = new TextDecoder("utf-8",{fatal:true})
  let size = 0, text = ""
  try {
    while (true) {
      const part = await reader.read()
      if (part.done) break
      size += part.value.byteLength
      if (size > MAX_RESPONSE) { await reader.cancel(); throw new PortalError("invalid-response") }
      text += decoder.decode(part.value,{stream:true})
    }
    text += decoder.decode()
    return JSON.parse(text) as unknown
  } catch { throw new PortalError("invalid-response") }
  finally { reader.releaseLock() }
}
function failure(status: number): FailureCode {
  if (status === 401) return "authentication-required"
  if (status === 403) return "forbidden"
  if (status === 404) return "not-found"
  if (status === 409) return "conflict"
  if (status === 400 || status === 413 || status === 415 || status === 422) return "invalid-input"
  return status >= 500 ? "unavailable" : "invalid-response"
}
export function createPortalClient(fetcher: PortalFetch, credential: HumanCredential, browserSession = false) {
  async function call(path: string, method: "GET"|"POST", statuses: readonly number[], body?: CreateProject|CreateAssessment, signal?: AbortSignal): Promise<unknown> {
    if (signal?.aborted) throw new PortalError("cancelled")
    let token: string | null = null
    if (!browserSession) {
      try { token = credential() } catch { throw new PortalError("authentication-required") }
      if (typeof token !== "string" || token.length > 8192 || !/^[A-Za-z0-9._~-]+$/.test(token)) throw new PortalError("authentication-required")
    }
    const controller = new AbortController()
    const cancel = () => controller.abort()
    signal?.addEventListener("abort", cancel, {once:true})
    if (signal?.aborted) controller.abort()
    const timer = setTimeout(cancel, 10000)
    try {
      if (controller.signal.aborted) throw new PortalError("cancelled")
      const headers: Record<string,string> = {Accept:"application/json"}
      if (token !== null) headers.Authorization = "Bearer "+token
      if (method === "POST") headers["Content-Type"] = "application/json"
      const res = await fetcher(path,{method,headers,body:body === undefined ? undefined : JSON.stringify(body),
        credentials:browserSession ? "same-origin" : "omit",redirect:"error",cache:"no-store",signal:controller.signal})
      if (controller.signal.aborted) throw new PortalError(signal?.aborted ? "cancelled" : "unavailable")
      if (res.redirected || res.type === "opaqueredirect") throw new PortalError("invalid-response")
      if (!statuses.includes(res.status)) throw new PortalError(failure(res.status))
      const result = await jsonBody(res)
      if (controller.signal.aborted) throw new PortalError(signal?.aborted ? "cancelled" : "unavailable")
      return result
    } catch (error) {
      if (controller.signal.aborted) throw new PortalError(signal?.aborted ? "cancelled" : "unavailable")
      if (error instanceof PortalError) throw error
      throw new PortalError("unavailable")
    } finally { clearTimeout(timer); signal?.removeEventListener("abort",cancel) }
  }
  return Object.freeze({
    async compatibility(draft:AssessmentDraft,signal?:AbortSignal) {
      const project=uuid(draft.project_id), id=uuid(draft.assessment_id)
      if(project===id || draft.state!=="draft" || draft.execution_authorized!==false ||
         draft.objective_id!=="AE-OBJ-001" || draft.objective_revision!=="v1")throw new PortalError("invalid-input")
      const page=obj(await call("/api/v1/projects/"+project+"/assessments/"+id+"/compatibility",
        "GET",[200],undefined,signal),["project_id","assessment_id","summary"])
      if(page.project_id!==project || page.assessment_id!==id)throw new PortalError("invalid-response")
      if(page.summary===null)return null
      const value=obj(page.summary,["pattern","applicability","missing","expires","snapshot",
        "expectation_checked","security_verdict","execution_authorized"])
      const {pattern,applicability,missing,expires,snapshot,expectation_checked}=value
      if(typeof pattern!=="string" || !["candidate","different-resource","unresolved","partial","conflicting"].includes(pattern) ||
        typeof applicability!=="string" || !["applicable","not_applicable","undetermined","conflicting"].includes(applicability) ||
        typeof expires!=="number" || !Number.isSafeInteger(expires) || expires>Date.now()/1000+601 ||
        typeof snapshot!=="string" || !/^[0-9a-f]{64}$/.test(snapshot) ||
        typeof expectation_checked!=="boolean" || value.execution_authorized!==false || value.security_verdict!==null ||
        !Array.isArray(missing) || missing.length!==new Set(missing).size ||
        missing.some(k=>!["request","review-change","review-readback","boundary-evidence"].includes(k)) ||
        (applicability==="applicable" && (!expectation_checked || pattern!=="candidate" || missing.length)))
        throw new PortalError("invalid-response")
      if(expires*1000<=Date.now())return null
      return {pattern,applicability,expires,snapshot,expectation_checked,missing:missing as string[]}
    },
    async evidenceHistory(draft:AssessmentDraft,after:string|null=null,signal?:AbortSignal,application=false):Promise<EvidencePage> {
      const project=uuid(draft.project_id),id=uuid(draft.assessment_id)
      if(project===id || draft.state!=="draft" || draft.execution_authorized!==false ||
         draft.objective_id!=="AE-OBJ-001" || draft.objective_revision!=="v1")throw new PortalError("invalid-input")
      const page=obj(await call("/api/v1/projects/"+project+"/assessments/"+id+(application?"/application-reviews":"/evidence-reviews")+
        (after===null?"":"?after="+uuid(after)),"GET",[200],undefined,signal),["items","next_after"])
      if(!Array.isArray(page.items) || page.items.length>25) throw new PortalError("invalid-response")
      let previous=after
      const items=page.items.map(item=>{
        const review=evidenceReview(item,project,id,application)
        if(previous!==null && review.run_id<=previous) throw new PortalError("invalid-response")
        previous=review.run_id
        return review
      })
      const next=page.next_after===null?null:uuid(page.next_after,"invalid-response")
      if(next!==null && (items.length!==25 || next!==previous))throw new PortalError("invalid-response")
      return Object.freeze({items:Object.freeze(items),next_after:next})
    },
    async labHistory(draft:AssessmentDraft,after:string|null=null,signal?:AbortSignal):Promise<LabHistory> {
      const project=uuid(draft.project_id),id=uuid(draft.assessment_id)
      if(draft.objective_id!=="AE-OBJ-001" || draft.objective_revision!=="v1") throw new PortalError("invalid-input")
      const page=obj(await call("/api/v1/projects/"+project+"/assessments/"+id+"/lab-references"+
        (after===null?"":"?after="+uuid(after)),"GET",[200],undefined,signal),["items","next_after"])
      if(!Array.isArray(page.items) || page.items.length>25) throw new PortalError("invalid-response")
      let previous=after
      const items:LabHistory["items"]=page.items.map(row=>{
        const detailed=row?.schema_version===2
        const x=obj(row,["schema_version","mode","project_id","assessment_id","run_id","objective_id","revision",
          "draft_sha256","plan_sha256","report_sha256","reported_control","provenance","execution_authorized","security_verdict",
          ...(detailed?["summary"]:[])])
        const run_id=uuid(x.run_id,"invalid-response")
        if((x.schema_version!==1 && !detailed) || x.mode!=="synthetic-review-reference" || x.project_id!==project ||
           x.assessment_id!==id || run_id===id || run_id===project || (previous!==null && run_id<=previous) ||
           x.objective_id!==draft.objective_id || x.revision!==draft.objective_revision ||
           [x.draft_sha256,x.plan_sha256,x.report_sha256].some(d=>typeof d!=="string" || !/^[0-9a-f]{64}$/.test(d)) ||
           x.provenance!=="owner-submitted-unverified-reference" || x.execution_authorized!==false ||
           x.security_verdict!==null || (x.reported_control!=="PASS" && x.reported_control!=="FAIL" && x.reported_control!=="INCONCLUSIVE"))
          throw new PortalError("invalid-response")
        previous=run_id
        const summary=detailed ? labSummary(x.summary,x.reported_control,[project,id,run_id]) : null
        return Object.freeze({run_id,report_sha256:x.report_sha256 as string,plan_sha256:x.plan_sha256 as string,
          reported_control:x.reported_control,summary})
      })
      const next=page.next_after===null?null:uuid(page.next_after,"invalid-response")
      if(next!==null && (items.length!==25 || next!==previous))throw new PortalError("invalid-response")
      return Object.freeze({items:Object.freeze(items),next_after:next})
    },
    async reviewSetup(projectId:string,signal?:AbortSignal):Promise<ObjectivePreview> {
      const project=uuid(projectId)
      const value=obj(await call("/api/v1/projects/"+project+"/assessments/setup","GET",[200],undefined,signal),
        ["project_id","objective","draft_available","execution_authorized"])
      const card=objectivePage({items:[value.objective],next_after:null},"integrity",1,null).items[0]
      if(value.project_id!==project || value.draft_available!==true || value.execution_authorized!==false ||
        card.objective_id!=="AE-OBJ-001" || card.revision!=="v1" || card.maturity!=="synthetic-only" ||
        card.source_digest!==reviewSource)
        throw new PortalError("invalid-response")
      return card
    },
    async listAssessments(projectId:string,limit=25,after:string|null=null,signal?:AbortSignal):Promise<AssessmentPage> {
      const project=uuid(projectId)
      if(!Number.isSafeInteger(limit) || limit<1 || limit>100) throw new PortalError("invalid-input")
      const cursor=after===null?null:uuid(after)
      const value=obj(await call("/api/v1/projects/"+project+"/assessments?limit="+limit+
        (cursor===null?"":"&after="+cursor),"GET",[200],undefined,signal),["items","next_after"])
      if(!Array.isArray(value.items) || value.items.length>limit) throw new PortalError("invalid-response")
      let previous=cursor
      const items=value.items.map(item=>{
        const result=assessment(item,project)
        if(previous!==null && result.assessment_id<=previous) throw new PortalError("invalid-response")
        previous=result.assessment_id
        return result
      })
      const next=value.next_after===null?null:uuid(value.next_after,"invalid-response")
      if(next!==null && (items.length!==limit || previous!==next)) throw new PortalError("invalid-response")
      return Object.freeze({items:Object.freeze(items),next_after:next})
    },
    async createAssessment(projectId:string,input:CreateAssessment,signal?:AbortSignal):Promise<AssessmentDraft> {
      const project=uuid(projectId),request_id=uuid(input.request_id)
      const name=normalized(input.name,120,false,"invalid-input")
      const objective_id=objectiveLabel(input.objective_id,"invalid-input")
      const objective_revision=objectiveLabel(input.objective_revision,"invalid-input")
      const result=assessment(await call("/api/v1/projects/"+project+"/assessments","POST",[200,201],
        {request_id,name,objective_id,objective_revision},signal),project)
      if(result.name!==name || result.objective_id!==objective_id || result.objective_revision!==objective_revision)
        throw new PortalError("invalid-response")
      return result
    },
    async getAssessment(projectId:string,assessmentId:string,signal?:AbortSignal):Promise<AssessmentDraft> {
      const project=uuid(projectId),id=uuid(assessmentId)
      return assessment(await call("/api/v1/projects/"+project+"/assessments/"+id,"GET",[200],undefined,signal),project,id)
    },
    async assessmentObjective(draft:AssessmentDraft,signal?:AbortSignal):Promise<ObjectivePreview> {
      const project=uuid(draft.project_id),id=uuid(draft.assessment_id)
      const value=await call("/api/v1/projects/"+project+"/assessments/"+id+"/objective","GET",[200],undefined,signal)
      const result=objectivePage({items:[value],next_after:null},null,1,null).items[0]
      if(result.objective_id!==objectiveLabel(draft.objective_id,"invalid-input") ||
         result.revision!==objectiveLabel(draft.objective_revision,"invalid-input")) throw new PortalError("invalid-response")
      return result
    },
    async objectivePreview(property:ObjectiveProperty|null=null,limit=25,after:ObjectiveCursor|null=null,signal?:AbortSignal):Promise<ObjectivePreviewPage> {
      if(property!==null && !objectiveProperties.includes(property)) throw new PortalError("invalid-input")
      if(!Number.isSafeInteger(limit) || limit<1 || limit>50) throw new PortalError("invalid-input")
      let cursor:ObjectiveCursor|null=null
      const query=new URLSearchParams({limit:String(limit)})
      if(property!==null) query.set("property",property)
      if(after!==null) {
        if(typeof after!=="object" || Array.isArray(after) || Object.keys(after).length!==2 ||
           !Object.hasOwn(after,"objective_id") || !Object.hasOwn(after,"revision")) throw new PortalError("invalid-input")
        cursor={objective_id:objectiveLabel(after.objective_id,"invalid-input"),revision:objectiveLabel(after.revision,"invalid-input")}
        query.set("after_id",cursor.objective_id);query.set("after_revision",cursor.revision)
      }
      return objectivePage(await call("/api/v1/portal/objectives-preview?"+query.toString(),"GET",[200],undefined,signal),property,limit,cursor)
    },
    async list(limit = 25, after: string | null = null, signal?: AbortSignal): Promise<ProjectPage> {
      if (!Number.isSafeInteger(limit) || limit < 1 || limit > 100) throw new PortalError("invalid-input")
      const cursor = after === null ? "" : "&after="+uuid(after)
      return page(await call("/api/v1/projects?limit="+limit+cursor,"GET",[200],undefined,signal),limit,after)
    },
    async create(input: CreateProject, signal?: AbortSignal): Promise<PortalProject> {
      const request_id = uuid(input.request_id)
      const name = normalized(input.name,120,false,"invalid-input")
      const description = normalized(input.description ?? "",2000,true,"invalid-input")
      const result = project(await call("/api/v1/projects","POST",[200,201],{request_id,name,description},signal))
      if (result.name !== name || result.description !== description || result.role !== "owner") throw new PortalError("invalid-response")
      return result
    },
    async get(id: string, signal?: AbortSignal): Promise<PortalProject> {
      const requested = uuid(id)
      const result = project(await call("/api/v1/projects/"+requested,"GET",[200],undefined,signal))
      if (result.project_id !== requested) throw new PortalError("invalid-response")
      return result
    },
    async reports(id:string,limit=25,after:string|null=null,signal?:AbortSignal):Promise<ReportPage> {
      const requested=uuid(id)
      if(!Number.isSafeInteger(limit)||limit<1||limit>100) throw new PortalError("invalid-input")
      const cursor=after===null?"":"&after="+uuid(after)
      return reportPage(await call("/api/v1/projects/"+requested+"/reports?limit="+limit+cursor,"GET",[200],undefined,signal),limit,after)
    },
    async runnerReferences(id:string,after:string|null=null,signal?:AbortSignal):Promise<RunnerPage> {
      const requested=uuid(id),cursor=after===null?"":"?after="+uuid(after)
      return runnerPage(await call("/api/v1/projects/"+requested+"/runner-reports"+cursor,"GET",[200],undefined,signal),requested,after)
    },
    async verifiedRuns(id:string,after:string|null=null,signal?:AbortSignal) {
      const requested=uuid(id),cursor=after===null?"":"?after="+uuid(after)
      const d=await call("/api/v1/verified-fixtures/"+requested+cursor,"GET",[200],undefined,signal) as Record<string,unknown>
      if(!d || d.project_id!==requested || d.security_verdict!==null || d.execution_authorized!==false ||
         !Array.isArray(d.run_ids) || d.run_ids.length>25) throw new PortalError("invalid-response")
      const ids=d.run_ids.map((x:unknown)=>uuid(x,"invalid-response"))
      if(ids.some((x,i)=> (i>0 && x<=ids[i-1]) || (after!==null && x<=after))) throw new PortalError("invalid-response")
      if(d.next_after!==null && (ids.length!==25 || d.next_after!==ids[24])) throw new PortalError("invalid-response")
      return {run_ids:ids,next_after:d.next_after as string|null}
    },
    async verifiedReport(id:string,run:string,signal?:AbortSignal):Promise<string> {
      const requested=uuid(id),rid=uuid(run)
      const d=await call("/api/v1/verified-fixtures/"+requested+"/"+rid,"GET",[200],undefined,signal) as Record<string,unknown>
      const r=d?.receipt as Record<string,unknown>|undefined
      if(!r || r.portal_project_id!==requested || r.run_id!==rid || r.security_verdict!==null ||
         r.execution_authorized!==false || r.provenance!=="recomputed-fixture-not-native-authenticity" ||
         typeof d.explanation_text!=="string" || d.explanation_text.length>64000) throw new PortalError("invalid-response")
      return d.explanation_text
    },
    async dashboard(id: string, signal?: AbortSignal): Promise<Dashboard> {
      const requested = uuid(id)
      return dashboard(await call("/api/v1/projects/"+requested+"/dashboard","GET",[200],undefined,signal),requested)
    }
  })
}

// Keep free text, file paths, port and credentials out of the clipboard.
export function guidedReviewCommand(projectId:string,draft:AssessmentDraft,card:ObjectivePreview,
    adapter:"native"|"langgraph-v1",share:boolean) {
  if(!reviewCommands(projectId,draft,card,true) || (adapter!=="native" && adapter!=="langgraph-v1") ||
    typeof share!=="boolean")return null
  return "supervoid assessment application review --guided --project-id "+projectId+
    " --assessment-id "+draft.assessment_id+" --adapter-id "+adapter+(share?" --share-compatibility":"")
}
