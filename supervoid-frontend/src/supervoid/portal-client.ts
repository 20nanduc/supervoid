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
type FailureCode = "invalid-input" | "authentication-required" | "forbidden" | "not-found" | "conflict" | "unavailable" | "invalid-response" | "cancelled"
export class PortalError extends Error {
  readonly code: FailureCode
  constructor(code: FailureCode) { super(code); this.name = "PortalError"; this.code = code }
}
function uuid(value: unknown, code: FailureCode = "invalid-input"): string {
  if (typeof value !== "string" || !/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/.test(value)) throw new PortalError(code)
  return value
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
  async function call(path: string, method: "GET"|"POST", statuses: readonly number[], body?: CreateProject, signal?: AbortSignal): Promise<unknown> {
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
