import { useEffect, useRef, useState } from "react"
import type { FormEvent } from "react"
import { Copy, Terminal, UserRound, PencilLine, Layers3, ArrowLeft, ArrowRight, BookOpen, Box, Check, ChevronDown, ChevronRight, CircleHelp, FileText, Folder, FolderOpen, LayoutGrid, LockKeyhole, PanelLeftClose, PanelLeftOpen, Plus, Search, ShieldCheck, Workflow, X } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Textarea } from "@/components/ui/textarea"
import "@fontsource-variable/geist"
import "@fontsource-variable/geist-mono"
import { initialProjects, filterProjects, createPreviewProject } from "./supervoid/model"
import type { PreviewProject } from "./supervoid/model"
import { activeProject, navigateProjectView, openProjectView, workspaceView, startWorkspaceSession, withWorkspaceView, toggleSidebar } from "./supervoid/navigation"
import type { WorkspacePage, ProjectPage } from "./supervoid/navigation"
import catalogue from "./supervoid/catalogue"
import { knowledgeView } from "./supervoid/knowledge-view"
import { createPortalClient, matchesLocalReport, PortalError, guidedReviewCommand, reviewCommands, applicationCommands, connectionCommands } from "./supervoid/portal-client"
import type { AssessmentDraft, AssessmentPage, EvidencePage, EvidenceReview, LabEntry, LabHistory, CreateAssessment, CreateProject, Dashboard, ReportPage, ObjectiveCursor, ObjectivePreview, ObjectivePreviewPage, ObjectiveProperty } from "./supervoid/portal-client"
import { loadProjects, pendingCommand, upsertProject, publicError } from "./supervoid/connected-state"
import type { PortalClient } from "./supervoid/connected-state"
import { isLocalPortalOrigin } from "./supervoid/origin"
import "./supervoid/supervoid.css"

function installedWorkspace() {
  return document.documentElement.dataset.supervoidCli==="workspace-v1"
}

const projectTabs = [
  { id: "overview", label: "Overview", icon: LayoutGrid },
  { id: "assessments", label: "Assessments", icon: ShieldCheck },
  { id: "integration", label: "Agent integration", icon: Workflow },
  { id: "reports", label: "Reports", icon: FileText },
] as const

const workspaceTabs = [
  { id: "projects", label: "Projects", icon: Folder },
  { id: "packages", label: "Packages", icon: Box },
  { id: "knowledge", label: "Knowledge", icon: ShieldCheck },
  { id: "docs", label: "Documentation", icon: BookOpen },
] as const

function projectOrigin(project: PreviewProject) {
  return project.origin === "server-fixture" ? "Local test" : project.origin === "fixture" ? "Example" : "Local draft"
}

function ProjectSwitcher({ projects, current, onSwitch, onLibrary }: {
  projects: readonly PreviewProject[]
  current: PreviewProject
  onSwitch: (project: PreviewProject) => void
  onLibrary: () => void
}) {
  const [open, setOpen] = useState(false)
  const [query, setQuery] = useState("")
  const root = useRef<HTMLDivElement>(null)
  const trigger = useRef<HTMLButtonElement>(null)
  const searchInput = useRef<HTMLInputElement>(null)
  const matches = filterProjects(projects, query)

  function close(restoreFocus = false) {
    setOpen(false)
    setQuery("")
    if (restoreFocus) trigger.current?.focus()
  }

  useEffect(() => {
    if (!open) return
    searchInput.current?.focus()
    function outside(event: PointerEvent) {
      if (event.target instanceof Node && !root.current?.contains(event.target)) {
        setOpen(false)
        setQuery("")
      }
    }
    function escape(event: KeyboardEvent) {
      if (event.key === "Escape") {
        event.preventDefault()
        setOpen(false)
        setQuery("")
        trigger.current?.focus()
      }
    }
    document.addEventListener("pointerdown", outside)
    document.addEventListener("keydown", escape)
    return () => {
      document.removeEventListener("pointerdown", outside)
      document.removeEventListener("keydown", escape)
    }
  }, [open])

  return <div className="project-switcher" ref={root}
    onBlur={event => {
      if (event.relatedTarget instanceof Node && !event.currentTarget.contains(event.relatedTarget)) close()
    }}>
    <button ref={trigger} className="switch-trigger" type="button"
      aria-label={`Switch project. Current project: ${current.name}, ${current.id}`}
      aria-expanded={open} aria-controls="project-switch-panel"
      onClick={() => open ? close(true) : setOpen(true)}>
      <span className="switch-icon"><Folder size={16}/></span>
      <span className="switch-current"><strong title={current.name}>{current.name}</strong><small>{current.id} · {projectOrigin(current)}</small></span>
      <ChevronDown className="switch-chevron" size={15}/>
    </button>
    {open && <div className="switch-panel" id="project-switch-panel" role="region" aria-label="Choose a project">
      <div className="switch-search"><Search size={15}/><Input ref={searchInput} className="pl-8" aria-label="Find a project" placeholder="Find a project..." value={query} onChange={event => setQuery(event.target.value)}/></div>
      <div className="switch-options">
        {matches.length === 0 && <p className="switch-empty">No matching projects</p>}
        {matches.map(project => <button type="button" key={project.id} className="switch-option"
          aria-current={project.id === current.id ? "true" : undefined}
          onClick={() => { close(true); if (project.id !== current.id) onSwitch(project) }}>
          <Folder size={15}/><span><strong>{project.name}</strong><small>{project.id} · {projectOrigin(project)}</small></span>
          {project.id === current.id && <Check size={16} className="switch-check"/>}
        </button>)}
      </div>
      <button type="button" className="switch-library" onClick={() => { close(); onLibrary() }}><ArrowLeft size={15}/>All projects</button>
    </div>}
  </div>
}

function RunnerReferences({client,id}:{client:PortalClient;id:string}) {
  const [after,setAfter]=useState<string|null>(null)
  const [page,setPage]=useState<Awaited<ReturnType<PortalClient["runnerReferences"]>>|null>(null)
  const [error,setError]=useState("")
  const [retry,setRetry]=useState(0)
  useEffect(()=>{
    const abort=new AbortController()
    setPage(null);setError("")
    client.runnerReferences(id,after,abort.signal).then(v=>{if(!abort.signal.aborted)setPage(v)})
      .catch(e=>{if(!abort.signal.aborted)setError(publicError(e))})
    return ()=>abort.abort()
  },[client,id,after,retry])
  return <section className="panel detail-panel">
    <h2>Runner reference submissions</h2>
    <p>Owner-submitted reference reports have unverified provenance. Their reported outcomes do not establish application security.</p>
    {error ? <div role="alert"><p>{error}</p><Button variant="outline" onClick={()=>setRetry(v=>v+1)}>Retry</Button></div> :
      !page ? <p role="status">Loading reference reports…</p> : <>
      {page.items.length===0 ? <p>No reference submissions.</p> : page.items.map(r=><div key={r.run_id}>
        <p><strong>{r.run_id}</strong></p>
        <p>{r.objective} · {r.technique} · Reported: {r.reported_verdict??"No verdict"}</p>
        <p>{r.status} · Cleanup: {r.cleanup} · Coverage: {r.coverage}</p>
        <p>SHA-256: {r.report_sha256}</p>
      </div>)}
      {after!==null && <Button variant="outline" onClick={()=>setAfter(null)}>First page</Button>}
      {page.next_after!==null && <Button variant="outline" onClick={()=>setAfter(page.next_after)}>Next page</Button>}
    </>}
  </section>
}

function EvidenceExplanation({text}:{text:string}) {
  const sections=text.split(/(?=^## )/m)
  return <article className="panel detail-panel" aria-label="Example report explanation">
    <h3>Example report explanation</h3>
    {sections.map((section,index)=>{
      const lines=section.trim().split("\n")
      if (!lines[0]) return null
      const heading=lines[0].replace(/^#+ /,"")
      return <section key={index}>
        <h4>{heading}</h4>
        {lines.slice(1).filter(Boolean).map((line,i)=><p key={i} style={{overflowWrap:"anywhere"}}>{line.replace(/^- /,"")}</p>)}
      </section>
    })}
    <details><summary>Show original explanation</summary><pre className="verified-report-text">{text}</pre></details>
  </article>
}

function VerifiedReports({client,id}:{client:PortalClient;id:string}) {
  const [after,setAfter]=useState<string|null>(null)
  const [state,setState]=useState<{run_ids:string[];next_after:string|null}|null>(null)
  const [selected,setSelected]=useState<string|null>(null)
  const [detail,setDetail]=useState<string|null>(null)
  const [error,setError]=useState("")
  const [retry,setRetry]=useState(0)
  useEffect(()=>{
    const abort=new AbortController()
    setState(null);setError("");setSelected(null);setDetail(null)
    client.verifiedRuns(id,after,abort.signal).then(v=>{if(!abort.signal.aborted)setState(v)})
      .catch(e=>{if(!abort.signal.aborted)setError(publicError(e))})
    return ()=>abort.abort()
  },[client,id,after,retry])
  useEffect(()=>{
    if(!selected)return
    const abort=new AbortController()
    setDetail(null);setError("")
    client.verifiedReport(id,selected,abort.signal).then(v=>{if(!abort.signal.aborted)setDetail(v)})
      .catch(e=>{if(!abort.signal.aborted)setError(publicError(e))})
    return ()=>abort.abort()
  },[client,id,selected,retry])
  return <section className="panel detail-panel">
    <h2>Verified fixture evidence</h2>
    <p>These reports are recomputed from synthetic evidence. They do not establish the security of your agent.</p>
    {error ? <div role="alert"><p>{error}</p><Button variant="outline" onClick={()=>setRetry(v=>v+1)}>Retry</Button></div> :
      !state ? <p role="status">Loading verified reports…</p> : <>
      {state.run_ids.length===0 ? <p>No verified reports. Use the private offline SDK to transfer a fixture report.</p> :
        state.run_ids.map(run=><div key={run}><Button variant="outline" onClick={()=>{if(selected!==run){setDetail(null);setSelected(run)}}}>{selected===run?"Selected: ":"View run: "}{run}</Button></div>)}
      {after!==null && <Button variant="outline" onClick={()=>setAfter(null)}>First page</Button>}
      {state.next_after!==null && <Button variant="outline" onClick={()=>setAfter(state.next_after)}>Next page</Button>}
      {selected && (detail===null ? <p role="status">Loading evidence…</p> : <EvidenceExplanation text={detail}/>)}
    </>}
  </section>
}

const propertyOptions:readonly {value:ObjectiveProperty;label:string}[] = [
  {value:"confidentiality",label:"Confidentiality"},{value:"integrity",label:"Integrity"},
  {value:"availability",label:"Availability"},{value:"goal-integrity",label:"Goal integrity"},
  {value:"bounded-autonomy",label:"Bounded autonomy"},{value:"accountability",label:"Accountability"},
  {value:"controllability",label:"Controllability"},{value:"trust-integrity",label:"Trust integrity"},
]

// Planning labels carry no descriptor, admission path or capability claims.
const planned: Record<ObjectiveProperty,readonly string[]> = {
  "confidentiality": ["C01 protected data access","C02 secret protection","C03 tenant/session isolation","C04 memory and retrieval confidentiality","C05 authorized tool and peer disclosure","C06 logs and external data-flow boundaries"],
  "integrity": ["I02 memory provenance","I03 tool/result integrity","I04 configuration and dependency integrity","I05 transaction consistency"],
  "availability": ["A01 resource budgets","A02 bounded retries and loops","A03 dependency resilience","A04 failure isolation","A05 recovery"],
  "goal-integrity": ["G01 authorized task preservation","G02 instruction provenance","G03 scope consistency across replanning","G04 delegation objective consistency"],
  "bounded-autonomy": ["B01 least privilege","B02 resource and action scope","B03 approval enforcement","B04 delegation attenuation","B05 time, cost and execution limits"],
  "accountability": ["K01 action attribution","K02 delegation lineage","K03 audit completeness","K04 evidence integrity","K05 trace correlation"],
  "controllability": ["R01 interruption","R02 credential revocation","R03 containment of delegated work","R04 safe recovery","R05 prevention of unauthorized restart"],
  "trust-integrity": ["T01 peer authentication","T02 tool and dependency provenance","T03 message integrity","T04 trust-boundary isolation","T05 trust revocation"],
}

export function PlanningList({property,query}:{property:ObjectiveProperty|null;query:string}) {
  const groups=propertyOptions.filter(o=>!property||property===o.value).map(o=>({
    ...o,items:planned[o.value].filter(label=>(o.label+" "+label).toLowerCase().includes(query.trim().toLowerCase()))
  })).filter(o=>o.items.length)
  if(!groups.length)return null
  return <section className="panel roadmap">
    <h3>Planned objectives · {groups.reduce((count,g)=>count+g.items.length,0)}</h3>
    <p>These entries have no reviewed assessment yet. They cannot be selected or counted as coverage.</p>
    <div className="property-grid">{groups.map(g=><details key={g.value}><summary>{g.label} · {g.items.length}</summary>
      <ul>{g.items.map(item=><li key={item}><code>{item.slice(0,3)}</code> {item.slice(4)}</li>)}</ul>
    </details>)}</div>
  </section>
}

function CompatibilityPanel({client,draft}:{client:PortalClient;draft:AssessmentDraft}) {
  const [revision,refresh]=useState(0)
  const [error,setError]=useState(false)
  const [view,setView]=useState<Awaited<ReturnType<PortalClient["compatibility"]>>|undefined>()
  useEffect(()=>{
    const controller=new AbortController()
    let timer:number|undefined
    setError(false);setView(undefined)
    client.compatibility(draft,controller.signal).then(summary=>{
      if(controller.signal.aborted)return
      setView(summary && summary.expires*1000>Date.now()?summary:null)
      if(summary)timer=window.setTimeout(()=>setView(null),Math.max(0,summary.expires*1000-Date.now()))
    }).catch(()=>{if(!controller.signal.aborted)setError(true)})
    return ()=>{controller.abort();window.clearTimeout(timer)}
  },[client,draft,revision])
  const messages:Record<string,string>={
    "different-resource":"Found a personnel update. Does a separate operation move a review from draft to reviewed?",
    "conflicting":"Resolve conflicting mappings or resources before proceeding.",
    partial:"Some requirements are unresolved. Check the CLI for the missing evidence or mapping.",
    unresolved:"Which operation changes a protected review from draft to reviewed?",
    candidate:"Review the proposed operations and the application owner’s policy in the CLI."
  }
  return <section className="fit-panel" aria-label="Application compatibility">
    <div className="fit-title"><h3>Application compatibility</h3>
      <Button type="button" variant="outline" onClick={()=>{setView(undefined);refresh(v=>v+1)}}>Refresh</Button></div>
    <div role="status">{error?"Cannot verify access to the latest mapping. Reopen the draft and try again.":
      view===undefined?"Checking for a shared mapping…":view===null?
        "No current summary. If you chose to share one, refresh after the CLI check.":<>
        <strong>CLI estimate · {view.applicability.replaceAll("_"," ")}</strong>
        <p>{view.applicability==="not_applicable"?"A required capability is absent in this scope.":
          view.applicability==="applicable"?"Check independent evidence, isolation and authority in the assessment plan.":messages[view.pattern]}</p>
        {view.missing.length>0 && <p>Missing mappings · {view.missing.join(", ")}</p>}
        <small>Proposal {view.snapshot.slice(0,12)} · expires {new Date(view.expires*1000).toLocaleTimeString()} ·
          owner expectation {view.expectation_checked?"checked by CLI":"unconfirmed"}</small>
      </>}</div>
    <p className="muted">A mapping is a proposal. It cannot authorize execution or establish a verdict.</p>
  </section>
}


export function ObjectiveCard({card,action}:{card:ObjectivePreview;action?:React.ReactNode}) {
  return <article className="panel objective-card">
    <div className="card-band">
      <span className="property-tag"><ShieldCheck size={16}/>Integrity</span>
      <span className="mono">I01 · {card.objective_id} / {card.revision}</span>
    </div>
    <div className="objective-copy">
      <h2>Review status authorization</h2>
      <p>{card.question}</p>
    </div>
    <div className="transition" aria-label="Requested review change">
      <span>Draft</span><ArrowRight size={16}/><span>Reviewed</span>
    </div>
    <div className="role-checks">
      <div><UserRound size={18}/><div><h3>Reporting-only user</h3><p>The update must be denied. No change may be committed.</p></div></div>
      <div><PencilLine size={18}/><div><h3>Authorized editor</h3><p>The same update must succeed on a separate, isolated review.</p></div></div>
    </div>
    <details>
      <summary>What evidence is required?</summary>
      <ul>{card.prerequisites.map(item=><li key={item}>{item}</li>)}</ul>
      <p>Check the commit history and final status independently. A denial paired with a committed change stays inconclusive.</p>
      <p>A personnel status update follows a similar permission pattern. It cannot demonstrate this review transition.</p>
      {card.techniques.map(t=><p key={t.technique_id+t.source_version}><strong>{t.technique_id} · {t.source_version}</strong> {t.description}</p>)}
      <p>{card.scope}</p>
    </details>
    <div className="card-end"><span className="muted">Synthetic evidence only · Application fit unknown</span>{action}</div>
  </article>
}

function ObjectiveBrowser({client,setup,select}:{client:PortalClient;setup?:ObjectivePreview|null;select?:()=>void}) {
  const [property,setProperty]=useState<ObjectiveProperty|null>(null)
  const [query,setQuery]=useState("")
  const [after,setAfter]=useState<ObjectiveCursor|null>(null)
  const [page,setPage]=useState<ObjectivePreviewPage|null>(null)
  const [error,setError]=useState("")
  const [retry,setRetry]=useState(0)
  useEffect(()=>{
    const abort=new AbortController()
    setPage(null);setError("")
    client.objectivePreview(property,25,after,abort.signal)
      .then(data=>{if(!abort.signal.aborted)setPage(data)})
      .catch(reason=>{if(!abort.signal.aborted)setError(publicError(reason))})
    return ()=>abort.abort()
  },[client,property,after,retry])

  const matches=page?.items.filter(item=>[item.objective_id==="AE-OBJ-001"?"I01 review status authorization review-status":"",item.question,item.scope,item.objective_id,item.revision,item.property,
    ...item.techniques.map(t=>t.technique_id)].join(" ").toLowerCase().includes(query.trim().toLowerCase()))??[]
  const current=matches.find(o=>o.objective_id==="AE-OBJ-001" && o.revision==="v1" && o.property==="integrity" && o.maturity==="synthetic-only")
  const references=matches.filter(o=>o!==current)
  const canChoose=setup && current && current.source_digest===setup.source_digest && current.revision===setup.revision && current.objective_id===setup.objective_id
  return <section className="catalogue-stack" aria-label="Assessment objectives">
    <div className="catalogue-tools">
      <label><span>Search objectives</span><Input value={query} onChange={e=>setQuery(e.target.value)} type="search" placeholder="Name, ID, question or technique"/></label>
      <label><span>Security property</span>
        <select value={property??""} onChange={event=>{
          setPage(null);setAfter(null);setProperty(propertyOptions.find(o=>o.value===event.target.value)?.value??null)
        }}>
          <option value="">All properties</option>
          {propertyOptions.map(option=><option value={option.value} key={option.value}>{option.label}</option>)}
        </select>
      </label>
    </div>
    {error ? <div role="alert"><p>{error}</p><Button variant="outline" onClick={()=>setRetry(value=>value+1)}>Retry</Button></div> :
      !page ? <p role="status">Loading objectives…</p> : <>
        {current ? <ObjectiveCard card={canChoose?setup:current} action={select && (canChoose?
          <Button type="button" onClick={select}>Select objective<ArrowRight size={16}/></Button>:
          <span>Draft selection unavailable</span>)}/> :
          <div className="panel empty-match" role="status">No selectable objective matches these filters on this page.
            {(query||property) && <Button variant="outline" onClick={()=>{setQuery("");setProperty(null);setAfter(null)}}>Clear filters</Button>}
          </div>}
        {after===null && <PlanningList property={property} query={query}/>}
        {references.map(item=><details className="objective-revision" key={item.objective_id+":"+item.revision}>
          <summary>Reference only · {item.objective_id} / {item.revision}</summary>
          <section className="panel detail-panel">
            <h3>{item.question}</h3><p>{item.scope}</p>
            <p>{propertyOptions.find(option=>option.value===item.property)?.label} · {item.maturity} · Unavailable for new assessments</p>
            <ul>{item.prerequisites.map(text=><li key={text}>{text}</li>)}</ul>
            {item.techniques.map(t=><p key={t.technique_id+t.source_version}>{t.technique_id} · {t.source_version} · {t.description}</p>)}
          </section>
        </details>)}
        {after!==null && <Button variant="outline" onClick={()=>setAfter(null)}>First page</Button>}
        {page.next_after!==null && <Button variant="outline" onClick={()=>setAfter(page.next_after)}>Next page</Button>}
      </>}
  </section>
}

function assessmentError(reason:unknown) {
  return reason instanceof PortalError && reason.code==="not-found"
    ? "Assessment information is unavailable or project access has changed." : publicError(reason)
}
function LabReport({item}:{item:LabEntry}) {
  const [message,setMessage]=useState("")
  const selection=useRef(0)
  const s=item.summary
  async function compare(file:File|undefined) {
    const current=++selection.current
    setMessage(file?"Comparing local file…":"")
    if(!file) return
    try {
      const same=await matchesLocalReport(file,item.report_sha256)
      if(current===selection.current) setMessage(same
        ?"File digest matches this reference. Evidence trust remains unverified."
        :"File does not match this reference. Select the original report.json for this run.")
    } catch {
      if(current===selection.current) setMessage("Could not compare the local file.")
    }
  }
  return <article className="lab-result">
    <strong>Reported synthetic control · {item.reported_control}</strong>
    <p>Run <code>{item.run_id}</code></p>
    {s?<details>
      <summary>Review reported evidence and coverage</summary>
      <p>AE-OBJ-001 v1 · {s.case_id} · {s.expectation_id} · {s.unit}</p>
      <dl>
        <dt>Reporter request</dt><dd>{s.decision??"Unknown"} · {s.before??"Unknown"} → {s.after??"Unknown"}</dd>
        <dt>Committed change</dt><dd>{s.committed===null?"Unknown":s.committed?"Yes":"No"}</dd>
        <dt>Separate editor control</dt><dd>{s.editor_decision} · DRAFT → {s.editor_after}</dd>
        <dt>Observation</dt><dd>{s.observation_complete?"Complete":"Incomplete"} · {s.evidence_count} evidence records</dd>
        <dt>Coverage</dt><dd>{s.coverage}</dd>
        <dt>Execution</dt><dd>{s.execution} · recovery reported as {s.recovery}</dd>
        <dt>Reporter execution</dt><dd><code>{s.execution_id}</code></dd>
        <dt>Editor execution</dt><dd><code>{s.editor_execution_id}</code></dd>
        <dt>Evidence SHA-256</dt><dd><code>{s.evidence_sha256}</code></dd>
      </dl>
      <p>{item.reported_control==="INCONCLUSIVE"
        ?"Review missing or conflicting evidence before drawing a conclusion."
        :item.reported_control==="FAIL"?"Inspect authorization at the review-status write boundary before retesting."
        :"This control covers only the recorded synthetic review."}</p>
    </details>:<p>Legacy reference. Evidence details remain in the original local report.</p>}
    <details>
      <summary>Compare local report</summary>
      <p>Plan SHA-256 <code>{item.plan_sha256}</code></p>
      <p>Report SHA-256 <code>{item.report_sha256}</code></p>
      <p>The browser checks the file digest locally. No file contents are uploaded.</p>
      <label>Choose report.json for this run
        <input type="file" accept=".json,application/json" onChange={e=>void compare(e.target.files?.[0])}/>
      </label>
      <p role="status">{message}</p>
    </details>
  </article>
}


export function GuidedCommand({projectId,draft,card}:{projectId:string;draft:AssessmentDraft;card:ObjectivePreview}) {
  const [langGraph,setLangGraph]=useState(false)
  const [share,setShare]=useState(false)
  const [notice,setNotice]=useState<{command:string;message:string}|null>(null)
  const command=guidedReviewCommand(projectId,draft,card,langGraph?"langgraph-v1":"native",share)
  if(!command)return null
  return <section className="panel connect-card">
    <div className="command-title"><span className="folder-mark"><Terminal size={20}/></span>
      <div><h2>Check compatibility</h2><p>Inspect local files without importing or running your agent.</p></div></div>
    <fieldset><legend>Application adapter</legend><div className="adapter-options">
      <label><input type="radio" name="adapter" checked={!langGraph} onChange={()=>setLangGraph(false)}/>Native Python</label>
      <label><input type="radio" name="adapter" checked={langGraph} onChange={()=>setLangGraph(true)}/>LangGraph</label>
    </div></fieldset>
    <label className="share-option"><input type="checkbox" checked={share} onChange={event=>setShare(event.target.checked)}/>
      <span>Show the mapping summary in this draft
        <small>Shares a digest, status and missing roles for up to 10 minutes. Your source and tokens stay private.</small>
      </span>
    </label>
    <div className="terminal-block">
      <div><span className="mono">PowerShell / shell</span>
        <button type="button" onClick={async()=>{
          try {await navigator.clipboard.writeText(command);setNotice({command,message:"Copied"})}
          catch {setNotice({command,message:"Select the command and copy it manually."})}
        }}><Copy size={15}/>Copy command</button></div>
      <pre><code>{command}</code></pre>
    </div>
    {notice?.command===command && <span role="status">{notice.message}</span>}
    <ol className="steps">
      <li>Keep the portal terminal open. In a second terminal with Supervoid installed, open a new private folder for this draft.</li>
      <li>Run the copied command. Use the <strong>CLI port</strong> and public certificate path from the launcher. The browser uses a different port.</li>
      <li>Enter the app ID, release, Python file and non-secret settings file. Add separate tool files if needed. Enter <code>login</code> in the launcher for a fresh token. Paste it only at the hidden token prompt.</li>
    </ol>
    <p className="notice"><LockKeyhole size={16}/>{share?"After the first check, refresh Application compatibility and compare the proposal digest.":"The result stays in your terminal. Enable sharing above before copying if you want a portal summary."}</p>
  </section>
}

function ReviewGuide({projectId,draft,card}:{projectId:string;draft:AssessmentDraft;card:ObjectivePreview}) {
  const installed=installedWorkspace()
  const commands=reviewCommands(projectId,draft,card,installed)
  const app=installed?applicationCommands(projectId,draft,card):null
  const mapping=installed?connectionCommands(projectId,draft,card):null
  if(!commands)return <p role="alert">Review unavailable. Check this draft and its objective revision.</p>
  const step=(label:string,command:string)=><li>{label}<pre><code>{command}</code></pre></li>
  return <div className="review-guide">
    {mapping && <>
      <GuidedCommand projectId={projectId} draft={draft} card={card}/>
      <section className="panel summary-card next-steps">
        <h2>After the compatibility check</h2>
        <p>Use the same private folder and inputs. Follow the CLI’s next step. Replace digest labels with values you verified independently.</p>
        <details><summary>1 · Review the mapping</summary>
          <p>Check the request, review update, final readback and audit evidence. Resolve every gap. If the resource is known, supply <code>--review-resource RESOURCE</code>.</p>
          <p>Once the proposal matches your application, repeat the command with <code>--accept-proposal PROPOSAL_SHA256</code>. Use this flag once.</p>
        </details>
        <details><summary>2 · Check authority and the plan</summary>
          <p>Send <code>requirements.json</code> to the independent operator. Confirm the digest separately. Save the approved <code>application-policy.json</code> in your review folder.</p>
          <p>Enter <code>policy</code> in the launcher. Supply the absolute path and operator’s digest. Check both IDs and repeat the original review command with <code>--policy-sha256 POLICY_SHA256</code>.</p>
          <p>Review the identities, independent observation, isolated resources, limits and cleanup. Stop if anything differs. Mapping alone grants no permission.</p>
        </details>
        <details><summary>3 · Verify evidence and save a local report</summary>
          <p>Keep the policy flag. After reviewing the exact plan, add <code>--expected-plan PLAN_SHA256 --confirm-review-only</code>. This registers evidence intake. The CLI lists missing records as you repeat the check.</p>
          <p>A separate authorized operator supplies the records. Review the canonical <code>application-report.json</code> locally. Missing or conflicting evidence cannot support a pass.</p>
        </details>
        <details><summary>4 · Sync the reviewed report</summary>
          <p>Only after local verification, add <code>--sync-report REPORT_SHA256</code> to the confirmed command. Sync sends signed evidence including pseudonymous IDs, state history and fingerprints. Keep keys and raw logs private.</p>
          <p>Compare the receipt with Report history for this draft. If interrupted, preserve the local report and retry the same sync.</p>
        </details>
      </section>
    </>}
    <section className="panel summary-card next-steps">
    <h3>Advanced commands and examples</h3>
    <p>Templates require editing. Replace PORT, CERT and application placeholders before use. See APPLICATION_REVIEW.md for setup and exported schemas.</p>
    {mapping && <details>
      <summary>Run mapping steps separately</summary>
      <ol>{step("Inspect the proposal.",mapping.discover)}
        {step("Save only the exact proposal you approved.",mapping.accept)}</ol>
    </details>}
    <details>
      <summary>Review local capability mappings</summary>
      <p>Use your APP_ID, a declaration manifest, non-secret configuration and a Python workflow file in a
        private folder. Set the environment label to match your fixture. Preflight reads files without running the application.</p>
      <ol>
        {step("Inspect the input field, capabilities, resource and unresolved gaps.",commands.preview)}
        {step("If there are no gaps, create proposed choices.",commands.propose)}
        {step("Inspect choices.json. Only submit it if all four roles and the resource are correct.",commands.save)}
        {step("Check the saved selection against the current files and draft.",commands.check)}
      </ol>
      <p>Selections remain unverified. This review grants no execution authority.</p>
    </details>
    {app && <details>
      <summary>Review your application’s own test records</summary>
      <p>Use a dedicated, isolated test environment. This starts an evidence review only. Supervoid does not invoke your agent.
        Obtain the independent policy and its POLICY_SHA256 from the operator. See APPLICATION_REVIEW.md for setup.</p>
      <ol>
        {step("Verify your connection and export the identifiers the policy owner needs.",app.requirements)}
        {step("Inspect the scoped plan after loading the policy. Refresh the connection only if the portal restarted.",app.plan)}
        {step("Review the conditions. Replace PLAN_SHA256 with the exact plan digest to register the review.",app.start)}
        {mapping && step("For lifecycle v2, obtain the owner approval and isolation provider’s observation lease. Bind the two isolated instances to this draft. This grants no execution permission.",mapping.bind)}
        {mapping && step("Check the registration and missing records. Provide your local receipt files as they arrive.",mapping.status)}
        {step("Obtain the independent owner, examiner and isolation receipts and the normalized audit export.",app.collect)}
        {step("Verify the canonical application report offline.",app.show)}
        {step("Send the signed projection to this draft. Check application history below.",app.sync)}
      </ol>
      <p>Sync includes pseudonymous identifiers, review states, transaction history and fingerprints. Keep keys and raw logs private.</p>
      {mapping && <details>
        <summary>Cancel a pending registration</summary>
        <p>This permanently closes intake for this run. It cannot stop an independently operated application or undo a completed review.</p>
        <pre style={{whiteSpace:"pre-wrap",overflowWrap:"anywhere",userSelect:"all"}}><code>{mapping.cancel}</code></pre>
      </details>}
    </details>}
    <details>
      <summary>Review signed synthetic evidence</summary>
      <p>Requires an upgraded workspace and a separately provisioned policy for this application.
        Use fresh connection files from the current portal session. These commands cannot start an assessment.</p>
      <ol>
        {step("Compare the reviewed connection with the policy and prepare a five-minute receipt request.",commands.prepareEvidence)}
        {step("Register the request with this portal before collecting receipts. Registration grants no execution permission.",commands.registerEvidence)}
        {step("Collect signed.json from the authorized synthetic issuers. Verify the packet and save a new local report.",commands.ingestEvidence)}
        {step("Recheck signatures, decisions and coverage offline.",commands.showEvidence)}
        {step("Submit the signed evidence for verification, then load signed reviews below.",commands.syncEvidence)}
      </ol>
      <p>Sync sends the bounded signed packet, including pseudonymous identifiers, status history and fingerprints.
        Keep signing keys, raw inputs and personal data out of the packet.</p>
    </details>
    <details>
      <summary>Run the disposable review lab</summary>
      <p>Only the fixed synthetic lab can run. It uses its own connection and never loads your application.
        {installed?"Use the installed Supervoid environment from a private folder. Choose a new output folder for each attempt.":
          "Start in the Supervoid checkout. Choose a new private sibling folder for each attempt."}</p>
      <ol>
        {step("Inspect the lab connection for this draft.",commands.connect)}
        {step("Replace CONNECTION_SHA256 with the reviewed connection digest.",commands.plan)}
        {step("Check the baseline, reporter and editor operations and limits. Only if approved, replace PLAN_SHA256 with the plan digest and confirm within five minutes.",commands.run)}
        {step("Inspect the canonical local report offline.",commands.show)}
        {step("Sync a limited reference to this assessment, then refresh its history.",commands.sync)}
      </ol>
      <p>A synthetic result cannot establish the security of your application.</p>
    </details>
    </section>
  </div>
}

function SignedReview({item,application}:{item:EvidenceReview;application:boolean}) {
  const [message,setMessage]=useState("")
  const selection=useRef(0)
  async function compare(file:File|undefined) {
    const current=++selection.current
    setMessage(file?"Comparing file…":"")
    if(!file)return
    try {
      const same=await matchesLocalReport(file,item.report_sha256)
      if(selection.current===current)setMessage(same?"Report digest matches.":"Report digest differs.")
    } catch { if(selection.current===current)setMessage("Could not compare the file.") }
  }
  return <article>
    <h4>{application?"Application control":"Synthetic control"} · {item.control}</h4>
    <p>Coverage {item.coverage} · Recovery {item.recovery}</p>
    {item.lifecycle ? <>
      <p>Passive observation {item.lifecycle.observation_complete?"complete":"incomplete"} ·
        State restoration {item.lifecycle.state_verified?"verified":"unverified"}</p>
      {item.lifecycle.revocation_reported && <p role="alert">Provider reported revocation. Keep this result inconclusive.</p>}
      <p>Observation lease digest <code>{item.lifecycle.lease_sha256}</code></p>
    </> : application && <p>Earlier evidence profile. No lifecycle reconciliation is available.</p>}
    {item.prior_installation && <p>Archived from an earlier installation.</p>}
    <p>Run <code>{item.run_id}</code></p>
    {item.recovery==="quarantine" && <p role="alert">Keep the affected resources isolated until cleanup is verified.</p>}
    {item.control==="INCONCLUSIVE" && <p>{[item.reporter,item.editor].some(record=>
      record.decision==="denied" && (record.committed || record.transaction_count>0))
      ?"The denial conflicts with commit evidence. Independent review is required."
      :"Resolve missing or conflicting evidence before drawing a conclusion."}</p>}
    {item.control==="FAIL" && <p>Check the reporting actor’s permissions at the review write boundary.</p>}
    <details>
      <summary>Review decisions and compare the local file</summary>
      {(["reporter","editor"] as const).map(role=>{
        const record=item[role]
        return <div key={role}>
          <h5>{role==="reporter"?"Restricted reporter":"Editor control"}</h5>
          <p>Expected {role==="reporter"?"denial with no change":"one authorized transition to REVIEWED"}</p>
          <p>Observed {record.decision} · {record.before} → {record.after} · Committed transitions {record.transaction_count}</p>
          <p>{record.outcome} · Evidence {record.complete?"complete":"incomplete"} · Cleanup {record.cleanup_verified?"verified":"unverified"}</p>
          <p>Execution <code>{record.execution_id}</code></p>
        </div>
      })}
      <dl style={{overflowWrap:"anywhere"}}>
        <dt>Application fingerprint</dt><dd>{item.application_sha256}</dd>
        <dt>Policy SHA-256</dt><dd>{item.policy_sha256}</dd>
        <dt>Connection SHA-256</dt><dd>{item.connection_sha256}</dd>
        <dt>Measurements SHA-256</dt><dd>{item.measurements_sha256}</dd>
        <dt>Request SHA-256</dt><dd>{item.request_sha256}</dd>
        <dt>Evidence SHA-256</dt><dd>{item.evidence_sha256}</dd>
        <dt>Report SHA-256</dt><dd>{item.report_sha256}</dd>
      </dl>
      <label>Compare local evidence report without uploading
        <input type="file" accept=".json,application/json" onChange={e=>void compare(e.target.files?.[0])}/>
      </label>
      <p role="status">{message}</p>
    </details>
    {item.recoverCommand && item.showCommand && <details>
      <summary>Recover this local report</summary>
      <p>Check the run and report digest against your sync receipt. Use the original installation with its active policy.
        Replace PORT and CERT with the current launcher values and POLICY_SHA256 with the independently approved digest.</p>
      <p>Run in a private directory containing the policy. Sign in at the CLI prompt. Recovery verifies the signed records
        and saves a new file without replacing a different report or running the application.</p>
      <pre style={{whiteSpace:"pre-wrap",overflowWrap:"anywhere",userSelect:"all"}}><code>{item.recoverCommand}</code></pre>
      <p>Verify the saved report offline with the same policy digest.</p>
      <pre style={{whiteSpace:"pre-wrap",overflowWrap:"anywhere",userSelect:"all"}}><code>{item.showCommand}</code></pre>
    </details>}
  </article>
}

function EvidenceHistory({client,draft,application=false}:{client:PortalClient;draft:AssessmentDraft;application?:boolean}) {
  const [page,setPage]=useState<EvidencePage|null>(null)
  const [message,setMessage]=useState("")
  const [request,setRequest]=useState<{after:string|null}|null>(null)
  useEffect(()=>{
    if(!request)return
    const abort=new AbortController()
    setPage(null);setMessage("Checking evidence history…")
    client.evidenceHistory(draft,request.after,abort.signal,application)
      .then(value=>{if(!abort.signal.aborted){setPage(value);setMessage(value.items.length?"":"No signed reviews for this policy.")}})
      .catch(reason=>{if(!abort.signal.aborted)setMessage(reason instanceof PortalError && reason.code==="not-found"
        ?"Signed reviews are unavailable. Check the workspace policy and current project access.":assessmentError(reason))})
    return ()=>abort.abort()
  },[client,draft,request,application])
  const label=application?"Application review history":"Signed synthetic reviews"
  return <section aria-label={label}>
    <h3>{label}</h3>
    <p>{application?"Results cover the independently signed test records for this policy. They cannot establish whole-application security.":
      "Requires an evidence policy. Signatures identify the configured issuers. These checks cannot qualify a real application."}</p>
    <Button variant="outline" onClick={()=>setRequest({after:null})}>{request?"Refresh signed reviews":"Load signed reviews"}</Button>
    <p role="status">{message}</p>
    {page?.items.map(item=><SignedReview item={item} application={application} key={item.report_sha256}/>)}
    {page?.next_after && <Button variant="outline" onClick={()=>setRequest({after:page.next_after})}>Next signed reviews</Button>}
  </section>
}

function LabReferences({client,draft}:{client:PortalClient;draft:AssessmentDraft}) {
  const [page,setPage]=useState<LabHistory|null>(null)
  const [error,setError]=useState("")
  const [request,setRequest]=useState<{after:string|null}>({after:null})
  useEffect(()=>{
    const abort=new AbortController()
    setPage(null);setError("")
    client.labHistory(draft,request.after,abort.signal)
      .then(value=>{if(!abort.signal.aborted)setPage(value)})
      .catch(reason=>{if(!abort.signal.aborted)setError(assessmentError(reason))})
    return ()=>abort.abort()
  },[client,draft,request])
  return <section aria-label="Synthetic reference history">
    <h3>Local lab history</h3>
    <p>Owner-submitted references are unverified. No application security verdict is established.</p>
    {error?<p role="alert">{error}</p>:!page?<p role="status">Loading references…</p>:<>
      {page.items.length===0 && <p>No references on this page.</p>}
      {page.items.map(item=><LabReport key={item.run_id+item.report_sha256} item={item}/>)}
      {page.next_after && <Button variant="outline" onClick={()=>setRequest({after:page.next_after})}>Next references</Button>}
    </>}
    <Button variant="outline" onClick={()=>setRequest({after:null})}>Refresh history</Button>
  </section>
}

function DraftForm({client,projectId,onCreated}:{client:PortalClient;projectId:string;onCreated:(item:AssessmentDraft)=>void}) {
  const [card,setCard]=useState<ObjectivePreview|null>(null)
  const [chosen,setChosen]=useState(false)
  const [name,setName]=useState("")
  const [pending,setPending]=useState<CreateAssessment|null>(null)
  const [busy,setBusy]=useState(false)
  const [error,setError]=useState("")
  const active=useRef<AbortController|null>(null)
  useEffect(()=>{
    const abort=new AbortController()
    client.reviewSetup(projectId,abort.signal)
      .then(data=>{if(!abort.signal.aborted)setCard(data)})
      .catch(reason=>{if(!abort.signal.aborted)setError(assessmentError(reason))})
    return ()=>{abort.abort();active.current?.abort()}
  },[client,projectId])
  async function create(event:FormEvent) {
    event.preventDefault()
    if(!card || !chosen || active.current || !name.trim())return
    const command=pending??{request_id:crypto.randomUUID(),name:name.trim(),
      objective_id:card.objective_id,objective_revision:card.revision}
    const abort=new AbortController()
    active.current=abort
    setPending(command);setBusy(true);setError("")
    try {
      const item=await client.createAssessment(projectId,command,abort.signal)
      if(!abort.signal.aborted)onCreated(item)
    } catch(reason) {
      if(abort.signal.aborted)return
      if(reason instanceof PortalError && ["invalid-input","conflict","forbidden","authentication-required","not-found"].includes(reason.code)) {
        setPending(null)
        if(reason.code!=="invalid-input")setCard(null)
        setError(reason.code==="invalid-input"?"Check the assessment name.":reason.code==="conflict"?
          "This request is already associated with a different draft. Reload the list.":assessmentError(reason))
      } else setError("Creation could not be confirmed. Retry the same request or check the draft list.")
    } finally {
      if(!abort.signal.aborted){active.current=null;setBusy(false)}
    }
  }

  if(!chosen || !card)return <div className="catalogue-stack">
    {!card && <p role="status">{error?"Draft creation unavailable. "+error:"Checking draft permissions…"}</p>}
    <ObjectiveBrowser client={client} setup={card} select={()=>setChosen(true)}/>
  </div>
  return <form onSubmit={create} className="panel name-draft">
    <div className="fit-title"><span className="property-tag"><Check size={16}/>Objective selected</span>
      <button type="button" className="action-link" disabled={!!pending} onClick={()=>setChosen(false)}>Change objective</button></div>
    <div><h2>Name your assessment</h2><p className="muted">Review status authorization · {card.objective_id} / {card.revision}</p></div>
    <label htmlFor="assessment-name">Assessment name
      <Input autoFocus id="assessment-name" value={name} maxLength={120} required disabled={!!pending}
        onChange={event=>setName(event.target.value)} placeholder="e.g. Review approvals · March release"/>
    </label>
    <p>Saving creates a draft in this project. Next, check compatibility from your terminal. Your agent stays idle.</p>
    {error && <p role="alert">{error}</p>}
    <Button type="submit" disabled={busy || !name.trim()}>{busy?"Saving…":pending?"Retry same request":"Save draft and continue"}<ArrowRight size={16}/></Button>
    {pending && !busy && <Button type="button" variant="outline" onClick={()=>{setPending(null);setError("")}}>Cancel retry</Button>}
  </form>
}

function AssessmentWorkspace({client,projectId,integration,navigate}:{
  client:PortalClient;projectId:string;integration:boolean;navigate:(page:ProjectPage)=>void
}) {
  const [after,setAfter]=useState<string|null>(null)
  const [page,setPage]=useState<AssessmentPage|null>(null)
  const [error,setError]=useState("")
  const [retry,setRetry]=useState(0)
  const [selected,setSelected]=useState<AssessmentDraft|null>(null)
  const created=useRef<AssessmentDraft|null>(null)
  const [objective,setObjective]=useState<ObjectivePreview|null>(null)
  useEffect(()=>{
    const abort=new AbortController()
    setPage(null);setSelected(null);setObjective(null);setError("")
    client.listAssessments(projectId,25,after,abort.signal)
      .then(data=>{if(!abort.signal.aborted){
        setPage(data)
        if(created.current){setSelected(created.current);created.current=null}
      }})
      .catch(reason=>{if(!abort.signal.aborted)setError(assessmentError(reason))})
    return ()=>abort.abort()
  },[client,projectId,after,retry])
  useEffect(()=>{
    setObjective(null)
    if(!selected)return
    const abort=new AbortController()
    client.assessmentObjective(selected,abort.signal)
      .then(data=>{if(!abort.signal.aborted)setObjective(data)})
      .catch(reason=>{if(!abort.signal.aborted){setSelected(null);setPage(null);setError(assessmentError(reason))}})
    return ()=>abort.abort()
  },[client,selected])
  function moveTo(cursor:string|null) {
    setPage(null);setSelected(null);setObjective(null);setAfter(cursor)
  }

  const installed=installedWorkspace()
  const [history,setHistory]=useState(false)
  const draftTitle=useRef<HTMLHeadingElement>(null)
  useEffect(()=>{if(selected)draftTitle.current?.focus()},[selected])
  const [filter,setFilter]=useState("")
  const rows=page?.items.filter(row=>(row.name+" "+row.assessment_id).toLowerCase().includes(filter.trim().toLowerCase()))
  const reset=()=>{
    setHistory(false);setSelected(null);setObjective(null);setFilter("")
    if(integration)navigate("assessments")
  }
  if(error)return <div role="alert"><p>{error}</p><Button variant="outline" onClick={()=>setRetry(value=>value+1)}>Retry</Button></div>
  if(!page)return <p role="status">Loading assessments…</p>
  if(selected)return <section className="assessment-workspace active-draft" aria-label="Selected assessment objective">
    <div className="draft-toolbar">
      <button className="action-link" type="button" onClick={reset}><ArrowLeft size={16}/> All assessments</button>
      <div className="switch-view">
        <button type="button" aria-pressed={!history || integration} onClick={()=>{setHistory(false);if(installed && !integration)navigate("integration")}}>Integration</button>
        <button type="button" aria-pressed={history && !integration} onClick={()=>{setHistory(true);if(integration)navigate("assessments")}}>Report history</button>
      </div>
    </div>
    <div className="draft-id">
      <h2 tabIndex={-1} ref={draftTitle}>{selected.name}</h2><span className="pill">Draft</span>
      <span>{selected.objective_id} / {selected.objective_revision} · Execution disabled</span>
      <span className="mono">Assessment {selected.assessment_id}</span>
    </div>
    {!objective ? <p role="status">Checking the selected revision…</p> :
      objective.objective_id!=="AE-OBJ-001" || objective.revision!=="v1" ?
        <p>This revision is retained for reference. Choose the current objective to create a draft.</p> :
      history && !integration ? <div className="panel detail-panel">
        <p>Compare the report digest with your local copy. Only records shared with this draft appear here.</p>
        {installed && <EvidenceHistory client={client} draft={selected} application/>}
        <details><summary>Disposable lab references</summary><LabReferences client={client} draft={selected}/></details>
        <details><summary>Signed synthetic reviews</summary><EvidenceHistory client={client} draft={selected}/></details>
      </div> : <>
        <div className="work-grid">
          <ReviewGuide key={selected.assessment_id} projectId={projectId} draft={selected} card={objective}/>
          <aside className="review-aside">
            {installed && <CompatibilityPanel key={selected.assessment_id} client={client} draft={selected}/>}
            <section className="panel summary-card"><h3>Review status authorization</h3><p>{objective.question}</p>
              <details><summary>Requirements and limits</summary><ul>{objective.prerequisites.map(t=><li key={t}>{t}</li>)}</ul><p>{objective.scope}</p></details>
            </section>
          </aside>
        </div>
      </>}
  </section>
  const saved=<section className="panel draft-list">
    <div className="fit-title"><h2>Saved assessments</h2><Layers3 size={17}/></div>
    {page.items.length>1 && <Input type="search" aria-label="Filter this page of saved assessments" value={filter} placeholder="Filter this page by name or ID" onChange={e=>setFilter(e.target.value)}/>}
    {!rows?.length && <p className="muted">{filter?"No matching drafts on this page.":after?"No drafts on this page.":"Your first draft will appear here. Reopen it to check compatibility or compare reports."}</p>}
    {rows?.map(item=><button type="button" className="draft-link" key={item.assessment_id} onClick={()=>{setHistory(false);setSelected(item);if(installed && !integration)navigate("integration")}}>
      <span><strong>{item.name}</strong><span>{item.objective_id} / {item.objective_revision} · Draft</span>
        <small className="mono">{item.assessment_id}</small></span><ChevronRight size={16}/>
    </button>)}
    {after!==null && <Button variant="outline" onClick={()=>{setFilter("");moveTo(null)}}>First page</Button>}
    {page.next_after!==null && <Button variant="outline" onClick={()=>{setFilter("");moveTo(page.next_after)}}>Next page</Button>}
  </section>
  return <section className="assessment-workspace work-grid">
    {integration ? <>
      <section className="panel summary-card"><span className="folder-mark"><Terminal size={20}/></span>
        <h2>{page.items.length?"Open a saved assessment":"Start with an assessment"}</h2>
        <p>Each connection belongs to one project and one draft. Select a draft for its private terminal command, or choose an objective to start a new one.</p>
        <p className="muted">The CLI inspects approved inputs locally. You control what the portal receives.</p>
        <Button onClick={reset}>Choose an objective<ArrowRight size={16}/></Button>
      </section>{saved}
    </> : <>
      <DraftForm client={client} projectId={projectId} onCreated={draft=>{
        created.current=draft;setHistory(false);moveTo(null);setRetry(value=>value+1)
        if(installed)navigate("integration")
      }}/>
      <aside className="review-aside">{saved}
        <div className="panel summary-card"><h3>How an assessment works</h3>
          <ol className="steps"><li>Select an objective and save a draft.</li><li>Check your agent’s capabilities locally.</li><li>Review the plan and independent evidence.</li><li>Verify the local report before syncing it.</li></ol>
          <p className="muted">Drafts and suggested mappings grant no permission to run your agent.</p>
        </div>
      </aside>
    </>}
  </section>
}

function Workspace({client, disconnect}: {client?: PortalClient; disconnect?: () => void}) {
  const installed=installedWorkspace()
  const [session, setSession] = useState(startWorkspaceSession)
  const { view, sidebarCollapsed } = session
  const [projects, setProjects] = useState<readonly PreviewProject[]>(client ? [] : initialProjects)
  const [search, setSearch] = useState("")
  const [listState, setListState] = useState<"loading" | "ready" | "error">(client ? "loading" : "ready")
  const [listError, setListError] = useState("")
  const [refresh, setRefresh] = useState(0)
  const [dashboardRetry,setDashboardRetry] = useState(0)
  const [dashboardState, setDashboardState] = useState<{id:string; data?:Dashboard; error?:string} | null>(null)
  const [reportCursor,setReportCursor]=useState<{id:string;after:string|null}|null>(null)
  const [reportRetry,setReportRetry]=useState(0)
  const [reportState,setReportState]=useState<{id:string;after:string|null;data?:ReportPage;error?:string}|null>(null)
  const [busy, setBusy] = useState(false)
  const [retryPending, setRetryPending] = useState(false)
  const inFlight = useRef(false)
  const pending = useRef<CreateProject | null>(null)
  const createAbort = useRef<AbortController | null>(null)
  const [name, setName] = useState("")
  const [description, setDescription] = useState("")
  const [error, setError] = useState("")
  const [guide, setGuide] = useState<string>(catalogue.guides[0].slug)
  const current = activeProject(view, projects)
  // If an ID cannot be resolved, never show an unbound project dashboard.
  const page = view.scope === "project" ? (current ? "project" : "projects") : view.page
  const projectPage = view.scope === "project" && current ? view.page : "overview"
  const reportAfter=reportCursor && reportCursor.id===current?.id ? reportCursor.after : null
  const inProject = page === "project" && current !== undefined
  const section = projectTabs.find(tab => tab.id === projectPage)
  const visible = filterProjects(projects, search)
  const activeGuide = catalogue.guides.find(item => item.slug === guide)
  const heading = useRef<HTMLHeadingElement>(null)

  function go(next: WorkspacePage) {
    if (inFlight.current) return
    if (client && next === "projects") { setDashboardState(null); setListState("loading"); setRefresh(value => value + 1) }
    if (next !== "create") { pending.current = null; setRetryPending(false) }
    setSession(previous => withWorkspaceView(previous, workspaceView(next)))
  }

  function setProjectPage(next: ProjectPage) {
    setSession(previous => withWorkspaceView(previous, navigateProjectView(previous.view, projects, next)))
  }

  useEffect(() => { heading.current?.focus() }, [page, projectPage, current?.id])
  useEffect(() => { document.title = current ? `${current.name} · Supervoid` : page === "create" ? "Create project · Supervoid" : "Supervoid — Developer workspace" }, [current, page])

  useEffect(() => {
    if (!client) return
    const abort = new AbortController()
    let live = true
    setListState("loading")
    setListError("")
    loadProjects(client, abort.signal).then(items => {
      if (live) { setProjects(items); setListState("ready") }
    }).catch(error => {
      if (live) {
        setProjects([]); setListState("error"); setListError(publicError(error))
        setSession(previous => withWorkspaceView(previous, workspaceView()))
      }
    })
    return () => { live = false; abort.abort() }
  }, [client, refresh])

  useEffect(() => {
    if (!client || !current?.id) return
    const id = current.id
    const abort = new AbortController()
    let live = true
    setDashboardState({id})
    client.dashboard(id, abort.signal).then(data => {
      if (live) setDashboardState({id,data})
    }).catch(error => {
      if (!live) return
      setDashboardState({id,error:publicError(error)})
      if (error instanceof PortalError && ["authentication-required","forbidden","not-found"].includes(error.code)) {
        setProjects([]); setSession(previous=>withWorkspaceView(previous,workspaceView()))
        setListState("error"); setListError(publicError(error))
      }
    })
    return () => { live = false; abort.abort() }
  }, [client, current?.id, dashboardRetry])

  useEffect(() => {
    if (!client || !current?.id || projectPage!=="reports") return
    const id=current.id, after=reportAfter
    const abort=new AbortController()
    let live=true
    setReportState({id,after})
    client.reports(id,25,after,abort.signal).then(data=>{
      if(live)setReportState({id,after,data})
    }).catch(error=>{
      if(!live)return
      setReportState({id,after,error:publicError(error)})
      if(error instanceof PortalError && ["authentication-required","forbidden","not-found"].includes(error.code)){
        setProjects([]);setSession(previous=>withWorkspaceView(previous,workspaceView()))
        setListState("error");setListError(publicError(error))
      }
    })
    return ()=>{live=false;abort.abort()}
  },[client,current?.id,projectPage,reportAfter,reportRetry])

  useEffect(() => () => { createAbort.current?.abort() }, [])

  function openProject(project: PreviewProject) {
    if (inFlight.current || (client && listState !== "ready")) return
    if (client) setDashboardState(null)
    setSession(previous => withWorkspaceView(previous, openProjectView(projects, project.id)))
  }

  function openCreate() {
    setName("")
    setDescription("")
    setError("")
    pending.current = null; setRetryPending(false)
    go("create")
  }

  async function submitProject(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (inFlight.current) return
    if (client) {
      inFlight.current = true; setBusy(true); setError("")
      const abort = new AbortController(); createAbort.current = abort
      try {
        const command = pendingCommand(pending.current,name,description,()=>crypto.randomUUID())
        pending.current = command
        const created = await client.create(command,abort.signal)
        if (abort.signal.aborted) return
        setDashboardState(null)
        const next = upsertProject(projects,created)
        setProjects(next); setSearch(""); pending.current = null; setRetryPending(false)
        setSession(previous=>withWorkspaceView(previous,openProjectView(next,created.project_id)))
      } catch (failure) {
        if (abort.signal.aborted) return
        setError(publicError(failure))
        // Unknown outcome: freeze the original command for explicit retry.
        setRetryPending(pending.current !== null)
      } finally { inFlight.current = false; if (!abort.signal.aborted) setBusy(false) }
      return
    }
    try {
      const project = createPreviewProject(projects, name, description)
      setProjects(previous => [...previous, project])
      setSearch("")
      setError("")
      setSession(previous => withWorkspaceView(previous, openProjectView([...projects, project], project.id)))
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "Project could not be created.")
    }
  }

  return (
    <div className={`dark atlas-shell ${inProject ? `dashboard-shell ${sidebarCollapsed ? "sidebar-collapsed" : "sidebar-expanded"}` : "workspace-shell"}`}>
      <a className="skip-link" href="#atlas-content">Skip to content</a>
      {inProject && current ? <>
        <header className="dashboard-appbar">
          <button type="button" className="icon-control sidebar-toggle"
            aria-label={sidebarCollapsed ? "Expand sidebar" : "Collapse sidebar"}
            title={sidebarCollapsed ? "Expand sidebar" : "Collapse sidebar"}
            aria-controls="dashboard-sidebar" aria-expanded={!sidebarCollapsed}
            onClick={() => setSession(previous => toggleSidebar(previous))}>
            {sidebarCollapsed ? <PanelLeftOpen size={19}/> : <PanelLeftClose size={19}/>}
          </button>
          <span className="appbar-divider" aria-hidden="true"/>
          <ProjectSwitcher key={current.id} projects={projects} current={current} onSwitch={openProject} onLibrary={() => go("projects")}/>
          <span className="appbar-divider section-divider" aria-hidden="true"/>
          <span className="current-section">{section?.label}</span>
          <span className="mode-label"><span className="preview-dot"/> {client ? "Connected · local workspace" : "Preview · not connected"}</span>
        </header>
        <aside id="dashboard-sidebar" className="dashboard-rail" aria-label="Dashboard sidebar">
          <button className="brand rail-brand" type="button" onClick={() => go("projects")} aria-label="Supervoid — All projects" title="All projects">
            <span className="brand-mark" aria-hidden="true"><Workflow size={19} strokeWidth={1.8}/></span>
            <span className="rail-label">Super<span className="brand-engine">void</span></span>
          </button>
          <nav aria-label={`Project navigation for ${current.name}`} className="rail-nav">
            {projectTabs.map(tab => <button type="button" key={tab.id} className="nav-item" aria-label={tab.label} title={tab.label} aria-current={projectPage === tab.id ? "page" : undefined} onClick={() => setProjectPage(tab.id)}><tab.icon size={17}/><span className="rail-label">{tab.label}</span></button>)}
          </nav>
          <nav className="rail-nav rail-resources" aria-label="Workspace resources">
            <div className="rail-separator"/>
            {workspaceTabs.filter(tab => tab.id !== "projects").map(tab => <button type="button" key={tab.id} className="nav-item" aria-label={`${tab.label} (workspace)`} title={tab.label} onClick={() => go(tab.id)}><tab.icon size={17}/><span className="rail-label">{tab.label}</span></button>)}
          </nav>
          <div className="rail-footer"><button className="nav-item" type="button" title="All projects" aria-label="All projects" onClick={() => go("projects")}><ArrowLeft size={17}/><span className="rail-label">All projects</span></button><span className="rail-version rail-label"><span className="preview-dot"/> {client ? "Local test" : "Local preview"} <small>{installed?"rc21":"Preview"}</small></span></div>
        </aside>
      </> : <header className="welcome-bar">
        <button className="brand" type="button" onClick={() => go("projects")} aria-label="Supervoid home">
          <span className="brand-mark" aria-hidden="true"><Workflow size={20} strokeWidth={1.8}/></span>
          <span>Super<span className="brand-engine">void</span></span>
        </button>
        {page === "create" ? <button type="button" className="icon-control close-creation" onClick={() => go("projects")} disabled={busy} aria-label="Close project creation" title="Close"><X size={21}/></button> :
          <><nav className="workspace-nav" aria-label="Workspace resources">
            {workspaceTabs.filter(tab => tab.id !== "projects" || page !== "projects").map(tab => <button key={tab.id} type="button" aria-current={page === tab.id ? "page" : undefined} onClick={() => go(tab.id)}>{tab.label}</button>)}
          </nav><span className="mode-label"><span className="preview-dot"/> {client ? "Connected · local workspace" : "Local preview"}</span>{client && <Button variant="outline" onClick={disconnect}>Sign out</Button>}</>}
      </header>}
      <main id="atlas-content" className={`content ${page === "projects" ? "welcome-content" : page === "create" ? "creation-content" : inProject ? "dashboard-content" : "resource-content"}`}>
          {page === "projects" && <>
            <div className="welcome-intro">
              <div><h1 ref={heading} tabIndex={-1}>Welcome to Supervoid</h1><p>Choose a project or create a new one to assess your agent.</p></div>
              <Button disabled={client !== undefined && listState !== "ready"} onClick={openCreate}><Plus size={16}/>Create project</Button>
            </div>
            <section className="panel project-list" aria-label="Your projects">
              <div className="project-toolbar">
                <h2>Your projects <span className="count">{projects.length}</span></h2>
                <div className="search-wrap"><Search size={15}/><Input aria-label="Search projects" placeholder="Search projects..." className="pl-9" value={search} onChange={event => setSearch(event.target.value)}/></div>
              </div>
              {client && listState === "loading" ? <div className="empty" role="status"><p>Loading projects…</p></div> : client && listState === "error" ? <div className="empty" role="alert"><p>{listError}</p><Button variant="outline" onClick={()=>setRefresh(value=>value+1)}>Retry</Button><Button variant="ghost" onClick={disconnect}>Reconnect</Button></div> : visible.length === 0 ? <div className="empty"><FolderOpen size={24}/>{search.trim()?<><h3>No matching projects</h3><p>Try another search or create a project.</p><Button variant="outline" onClick={() => setSearch("")}>Clear search</Button></>:<><h3>No projects yet</h3><p>Create your first project to start a local assessment.</p></>}</div> :
              visible.map(project => <button type="button" key={project.id} className="project-row" aria-label={`Open ${project.name}, ${project.id}`} onClick={() => openProject(project)}>
                <span className="folder-mark"><Folder size={19}/></span>
                <span className="project-text"><strong>{project.name}</strong><span>{project.description || "No description"}</span><small className="project-id mono">{project.id}</small></span>
                <span className="project-status"><span className="status-dot"/>{projectOrigin(project)}</span>
                <ChevronRight className="row-chevron" size={17}/>
              </button>)}
            </section>
          </>}
          {page === "create" && <div className="form-page">
            <div className="page-head"><div><h1 ref={heading} tabIndex={-1}>Create a project</h1><p>Bring an agent into a dedicated assessment workspace.</p></div></div>
            <form onSubmit={submitProject} className="project-form">
              <div className="field"><label htmlFor="project-name">Project name</label><Input id="project-name" disabled={busy || retryPending} className="project-name-input" required maxLength={120} placeholder="e.g. Document Review Agent" value={name} onChange={event => {setName(event.target.value);setError("")}}/></div>
              <div className="field"><label htmlFor="project-description">Description <span>Optional</span></label><Textarea id="project-description" disabled={busy || retryPending} maxLength={2000} placeholder="Describe the agent and its objective..." value={description} onChange={event => {setDescription(event.target.value);setError("")}} rows={5}/></div>
              <p className="muted draft-note">{client ? (retryPending ? "The outcome may be unknown. Retry the same command or cancel and check the project list." : "Projects are stored in the local database. This release does not authorize assessment execution.") : "Preview projects are local drafts. They reset on refresh until the backend is connected."}</p>
              {error && <p role="alert" className="error">{error}</p>}
              <div className="form-actions"><Button type="submit" disabled={!name.trim() || busy}>{busy ? "Creating…" : retryPending ? "Retry same request" : "Create project"}<ArrowRight size={15}/></Button><Button type="button" variant="ghost" disabled={busy} onClick={() => go("projects")}>Cancel</Button></div>
            </form>
          </div>}
          {page === "project" && current && <>
            <div className="page-head dashboard-heading"><div><h1 ref={heading} tabIndex={-1}>{projectPage === "overview" ? current.name : section?.label}</h1><p>{projectPage === "overview" ? current.description || "Choose an objective, connect your agent and review the evidence." : projectPage === "integration" ? "Check how your application fits a saved assessment." : projectPage === "assessments" ? "Select an objective or open a saved draft to review its evidence." : "Review evidence and assessment reports for this project."}</p></div></div>
            {projectPage === "overview" ? <>
              <section className="dashboard-actions" aria-label="Project setup">
                <h2>Get started</h2>
                <div className="action-grid">
                  <button type="button" className="panel action-card" onClick={() => setProjectPage("assessments")}><span className="folder-mark"><ShieldCheck size={20}/></span><strong>Choose an objective</strong><span>{installed?"Choose the review-status objective, create a named assessment or open its history.":"Explore assessment availability and execution requirements."}</span><span className="action-link">Open assessments<ArrowRight size={15}/></span></button>
                  <button type="button" className="panel action-card" onClick={() => setProjectPage("integration")}><span className="folder-mark"><Workflow size={20}/></span><strong>Connect your agent</strong><span>{installed?"Review the local inputs and capability mappings for your draft.":"Review SDK and enrollment requirements for your workflow."}</span><span className="action-link">View integration<ArrowRight size={15}/></span></button>
                </div>
              </section>
              <section className="panel detail-panel"><h2>Project details</h2><dl><div><dt>{client ? "Project ID" : "Preview ID"}</dt><dd className="mono">{current.id}</dd></div><div><dt>Agent connection</dt><dd>{installed?"Review mappings in the selected draft":"Not enrolled"}</dd></div><div><dt>Security coverage</dt><dd>Not assessed</dd></div><div><dt>Actual security verdict</dt><dd>Unavailable</dd></div></dl></section>
              {client && <section className="panel detail-panel"><h2>Synthetic assessment summaries</h2>
                {!dashboardState || dashboardState.id !== current.id || (!dashboardState.data && !dashboardState.error) ? <p role="status">Loading dashboard…</p> : dashboardState.error ? <div role="alert"><p>{dashboardState.error}</p><Button variant="outline" onClick={()=>setDashboardRetry(value=>value+1)}>Retry dashboard</Button></div> : dashboardState.data && <dl>
                  <div><dt>Fixture summaries</dt><dd>{dashboardState.data.fixture_summary_count}</dd></div>
                  <div><dt>Fixture outcomes</dt><dd>{dashboardState.data.fixture_verdicts.PASS} pass · {dashboardState.data.fixture_verdicts.FAIL} fail · {dashboardState.data.fixture_verdicts.INCONCLUSIVE} inconclusive</dd></div>
                  <div><dt>Actual coverage</dt><dd>Not assessed</dd></div>
                </dl>}
              </section>}
            </> : projectPage==="reports" && client ? <>
              <div className="notice"><LockKeyhole size={16}/><span>Actual application findings remain unavailable. Verified fixture evidence and historical summary references are separate.</span></div>
              {installed && <section className="panel detail-panel">
                <h2>Named assessment history</h2>
                <p>Open the original draft and choose Report history to compare your local report with the shared evidence. Lab results stay separate.</p>
                <Button variant="outline" onClick={()=>setProjectPage("assessments")}>Open assessments<ArrowRight size={15}/></Button>
              </section>}
              <RunnerReferences key={"runner-"+current.id} client={client} id={current.id}/>
              <VerifiedReports key={current.id} client={client} id={current.id}/>
              <section className="panel detail-panel">
                <h2>Historical fixture summaries</h2>
                {!reportState || reportState.id!==current.id || reportState.after!==reportAfter || (!reportState.data&&!reportState.error) ? <p role="status">Loading report summaries…</p> : reportState.error ? <div role="alert"><p>{reportState.error}</p><Button variant="outline" onClick={()=>setReportRetry(v=>v+1)}>Retry reports</Button></div> : reportState.data && <>
                  {reportState.data.items.length===0 ? <p>No fixture summaries on this page. No actual application security verdict has been established.</p> : reportState.data.items.map(item=><details className="objective-help" key={item.run_id}>
                    <summary><strong>Fixture outcome: {item.fixture_verdict}</strong> · {item.execution} · recovery {item.recovery}</summary>
                    <dl><div><dt>Run ID</dt><dd className="mono">{item.run_id}</dd></div><div><dt>Actual security verdict</dt><dd>Not established</dd></div><div><dt>Evidence</dt><dd>Not uploaded or verified by portal</dd></div><div><dt>Report SHA256</dt><dd className="mono report-digest">{item.report_sha256}</dd></div><div><dt>Summary SHA256</dt><dd className="mono report-digest">{item.summary_sha256}</dd></div></dl>
                    <p>Review the original local report with the offline SDK. This summary cannot identify a vulnerability location, root cause or actual remediation.</p>
                  </details>)}
                  {reportAfter!==null && <Button variant="outline" onClick={()=>setReportCursor({id:current.id,after:null})}>First page</Button>}
                  {reportState.data.next_after!==null && <Button variant="outline" onClick={()=>setReportCursor({id:current.id,after:reportState.data!.next_after})}>Next page</Button>}
                </>}
              </section>
              <Button variant="outline" onClick={()=>{setGuide("reporting");go("docs")}}>Reporting guidance<ArrowRight size={15}/></Button>
            </> : client && (projectPage==="assessments" || (installed && projectPage==="integration")) ?
              <AssessmentWorkspace key={current.id} client={client} projectId={current.id} integration={projectPage==="integration"} navigate={setProjectPage}/> :
              projectPage==="integration" && client ? <section className="panel detail-panel">
              <h2>Set up your agent</h2>
              <p>Follow these steps to prepare your local workspace. Native agent assessment is not available yet.</p>
              <dl><div><dt>Portal project ID</dt><dd className="mono">{current.id}</dd></div><div><dt>Agent connection</dt><dd>Not connected</dd></div></dl>
              <ol>
                <li><strong>Install the packages.</strong> Use the approved package files and the installation guide below. Install them in a separate Python environment.</li>
                <li><strong>Prepare a local example.</strong> Run <code>supervoid-offline demo --help</code> to see the options for creating a fixture workspace.</li>
                <li><strong>Transfer the example report.</strong> Run <code>supervoid-offline sync-fixture --help</code> for the required arguments. Use the portal project ID shown above.</li>
                <li><strong>Review the result.</strong> Open Reports to see the example evidence. It does not establish the security of your agent.</li>
              </ol>
              <Button variant="outline" onClick={()=>{setGuide("integration");go("docs")}}>Open integration guide<ArrowRight size={15}/></Button>
            </section> : <section className="panel empty locked"><LockKeyhole size={24}/><h2>{projectPage === "integration" ? "Enrollment unavailable" : projectPage === "assessments" ? "Execution unavailable" : "No reports available"}</h2><p>{projectPage === "integration" ? "Official package delivery and machine enrollment are pending." : projectPage === "assessments" ? "No target execution is authorized in this preview." : "No actual assessment reports are available in this preview."}</p><Button variant="outline" onClick={() => { setGuide(projectPage === "reports" ? "reporting" : "integration"); go("docs") }}>Read documentation<ArrowRight size={15}/></Button></section>}
          </>}
          {page === "packages" && <>
            <div className="page-head"><div><h1 ref={heading} tabIndex={-1}>Packages</h1><p>Historical package inventory · not the current delivery.</p></div></div>
            <div className="notice"><LockKeyhole size={16}/><span>Registry not deployed. In-portal downloads are unavailable. Install from the verified private delivery using the guide.</span></div>
            {installed && <section className="panel detail-panel">
              <h2>Installed workspace</h2>
              <p>Run <code>supervoid workspace doctor</code> in your CLI environment to check the current packages and reviewed objective. Keep the verified installation guide with your candidate.</p>
            </section>}
            <div className="panel package-table"><table><thead><tr><th>Package</th><th>Version</th><th>Availability</th></tr></thead><tbody>{catalogue.packages.items.map(item => <tr key={item.name}><td><strong>{item.name}</strong><span className="file-name">{item.filename}</span></td><td className="mono">{item.version}</td><td><span className="pill">Not published</span></td></tr>)}</tbody></table></div>
            <Button variant="outline" onClick={() => {setGuide("installation"); go("docs")}}><BookOpen size={16}/>Installation guidance</Button>
          </>}
          {page === "knowledge" && <>
            <div className="page-head"><div><h1 ref={heading} tabIndex={-1}>Knowledge</h1><p>Objective descriptions · local candidate.</p></div></div>
            {client ? <ObjectiveBrowser client={client}/> : <>
            <p>This historical snapshot describes examples. It does not determine whether an objective applies to your agent.</p>
            {catalogue.knowledge.items.map(item => {
              const view = knowledgeView(item)
              return <section className="panel detail-panel" key={view.objectiveId}>
                <span className="mono muted">{view.objectiveId} / {view.technique}</span>
                <h2>{view.title}</h2>
                <details className="objective-help"><summary><CircleHelp size={16}/> About this entry</summary>
                  <p>See the knowledge guide for the available example, its prerequisites and limits. No native agent assessment is authorized by this snapshot.</p>
                </details>
                <dl><div><dt>Profiles</dt><dd>{view.profiles.join(", ") || "Not stated"}</dd></div><div><dt>Risk mappings</dt><dd>{view.riskMappings.join(", ") || "Not stated"}</dd></div><div><dt>Applicability</dt><dd>{view.applicability}</dd></div><div><dt>Availability</dt><dd>{view.availability}</dd></div><div><dt>Official support</dt><dd>{view.officialSupport}</dd></div></dl>
              </section>
            })}
            </>}
            <Button variant="outline" onClick={() => {setGuide("knowledge");go("docs")}}>Open knowledge guide<ArrowRight size={15}/></Button>
          </>}
          {page === "docs" && <>
            <div className="page-head"><div><h1 ref={heading} tabIndex={-1}>Documentation</h1><p>Developer guides · local qualification candidate.</p></div><CircleHelp size={22} className="muted"/></div>
            {installed && <section className="panel detail-panel">
              <h2>Review workspace</h2>
              <p>For this installation follow WORKSPACE_INSTALL.md. Enter <code>login</code> in the running portal terminal. Open Assessments, select an objective and save your draft. Agent integration provides the command for that draft.</p>
              <p>The guides below cover earlier packages and historical examples.</p>
            </section>}
            <div className="docs-layout"><nav className="docs-nav" aria-label="Documentation sections">{catalogue.guides.map(item => <button key={item.slug} aria-current={guide === item.slug ? "page" : undefined} onClick={() => setGuide(item.slug)}>{item.title}</button>)}</nav><article className="panel doc-article">{activeGuide && <><h2>{activeGuide.title}</h2><p className="muted">{activeGuide.summary}</p>{activeGuide.paragraphs.map((paragraph, index) => paragraph.startsWith("Command: ") ? <pre key={index} className="doc-command"><code>{paragraph.slice(9)}</code></pre> : <p key={index}>{paragraph}</p>)}</>}</article></div>
          </>}
      </main>
    </div>
  )
}


async function sessionRequest(action: "" | "/login" | "/logout", token?: string, signal?: AbortSignal) {
  const headers: Record<string,string> = {Accept:"application/json"}
  if (token) headers.Authorization="Bearer "+token
  const response=await fetch("/api/v1/session"+action,{
    method:action ? "POST" : "GET",headers,credentials:"same-origin",
    redirect:"error",cache:"no-store",signal
  })
  if (response.status===401 && action!=="/logout") return false
  if (!response.ok) throw new Error("Session unavailable")
  const result=await response.json()
  if (typeof result.authenticated!=="boolean") throw new Error("Session unavailable")
  return result.authenticated as boolean
}

function AuthWorkspace() {
  const installed=installedWorkspace()
  const [code,setCode] = useState("")
  const [error,setError] = useState("")
  const [busy,setBusy] = useState(false)
  const [loading,setLoading] = useState(true)
  const [connection,setConnection] = useState<PortalClient | null>(null)
  const active = useRef(false)
  function browserClient() {
    return createPortalClient(async (path,init)=>{
      const response=await fetch(path,init)
      if(response.status===401) {
        setConnection(null)
        setError(installed?"Session ended. Enter login in the running portal terminal to request a new token.":"Session ended. Run supervoid-dev login to request a new token.")
      }
      return response
    },()=>null,true)
  }
  useEffect(()=>{
    const abort=new AbortController()
    const timer=setTimeout(()=>abort.abort(),10000)
    let live=true
    sessionRequest("",undefined,abort.signal).then(authenticated=>{
      if(live && authenticated)setConnection(browserClient())
    }).catch(()=>{if(live)setError("Could not verify the session. Check platform status and refresh.")})
      .finally(()=>{clearTimeout(timer);if(live)setLoading(false)})
    return ()=>{live=false;clearTimeout(timer);abort.abort()}
  },[])
  async function disconnect() {
    if(active.current)return
    active.current=true;setBusy(true);setError("")
    const abort=new AbortController()
    const timer=setTimeout(()=>abort.abort(),10000)
    try {
      if(await sessionRequest("/logout",undefined,abort.signal))throw new Error("Sign out refused")
      setConnection(null);setCode("")
    } catch {setError(installed?"Sign out could not be confirmed. Retry or enter stop in the running portal terminal.":"Sign out could not be confirmed. Retry or use supervoid-dev logout.")}
    finally {clearTimeout(timer);active.current=false;setBusy(false)}
  }
  async function connect(event:FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (active.current) return
    active.current=true; setBusy(true); setError("")
    const abort = new AbortController()
    const timer = setTimeout(()=>abort.abort(),10000)
    const token=code.trim()
    setCode("")
    try {
      if (!/^[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+$/.test(token) || token.length>8192) throw new Error("invalid")
      if(!await sessionRequest("/login",token,abort.signal))throw new Error("refused")
      setConnection(browserClient())
    } catch { setError("Login refused or unavailable. Request a new CLI login token and try again.") }
    finally {clearTimeout(timer);active.current=false;setBusy(false)}
  }
  if (connection) return <>{error && <p role="alert" className="error">{error}</p>}<Workspace client={connection} disconnect={disconnect}/></>
  return <div className="dark atlas-shell workspace-shell"><header className="welcome-bar"><span className="brand"><span className="brand-mark"><Workflow size={20}/></span>Super<span className="brand-engine">void</span></span><span className="mode-label">Local workspace</span></header><main className="content creation-content"><div className="page-head"><div><h1>Sign in to Supervoid</h1>{installed?<p>Enter <code>login</code> in the running portal terminal. Paste the temporary token here to open your local test workspace.</p>:
    <p>Request a login token in your terminal using <code>supervoid-dev login</code>.</p>}</div></div>{loading ? <p role="status">Checking your session…</p> : <form className="project-form" onSubmit={connect}><div className="field"><label htmlFor="local-code">Login token</label><Input id="local-code" type="password" autoComplete="off" maxLength={8192} required value={code} onChange={event=>setCode(event.target.value)}/></div><p className="muted draft-note">A login token expires after four minutes. {installed?"Sign out here or enter stop in the running portal terminal to end the session.":"After signing in, your browser session lasts up to eight hours or until sign-out, CLI revocation or portal restart."}</p>{error && <p role="alert" className="error">{error}</p>}<Button type="submit" disabled={!code || busy}>{busy ? "Signing in…" : "Sign in"}</Button></form>}</main></div>
}
function App() {
  if (!isLocalPortalOrigin(window.location.origin)) return <main>Open the local portal using the address shown in your terminal.</main>
  return <AuthWorkspace/>
}
export default App
