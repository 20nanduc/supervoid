import test from 'node:test'
import assert from 'node:assert/strict'
import { loadProjects,pendingCommand,serverProject,upsertProject,publicError } from '../src/supervoid/connected-state.ts'
import { PortalError } from '../src/supervoid/portal-client.ts'
const a={project_id:"a0000000-0000-4000-8000-000000000001",name:"A",description:"Synthetic",created_at:"2026-12-15T00:00:00.000+00:00",role:"owner",setup_state:"not-enrolled"}
const b={...a,project_id:"b0000000-0000-4000-8000-000000000002",name:"B"}
test("server project labels and exact identity",()=>assert.deepEqual(serverProject(a),{id:a.project_id,name:a.name,description:a.description,origin:"server-fixture"}))
test("bounded paginated server-only project catalogue",async()=>{
  let calls=0
  const items=await loadProjects({list:async(limit,after)=>{
    assert.equal(limit,25)
    assert.equal(after,calls===0?null:a.project_id)
    return calls++===0?{items:[a],next_after:a.project_id}:{items:[b],next_after:null}
  }})
  assert.deepEqual(items.map(p=>p.id),[a.project_id,b.project_id])
  assert.equal(items.every(p=>p.origin==="server-fixture"),true)
})
test("reject duplicate cross-page project",async()=>{
  let calls=0
  await assert.rejects(loadProjects({list:async()=>calls++===0?{items:[a],next_after:a.project_id}:{items:[a],next_after:null}}),{code:"invalid-response"})
})
test("reject stale cancelled list response",async()=>{
  const abort=new AbortController()
  await assert.rejects(loadProjects({list:async()=>{abort.abort();return {items:[a],next_after:null}}},abort.signal),{code:"cancelled"})
})
test("explicit retry retains exact idempotency command",()=>{
  const command=pendingCommand(null,"A","",()=>a.project_id)
  assert.equal(pendingCommand(command,"A","",()=>assert.fail()),command)
  assert.throws(()=>pendingCommand(command,"B","",()=>assert.fail()),{code:"conflict"})
})
test("upsert uses server-issued ID not display name",()=>{
  const items=upsertProject([serverProject(a)],{...b,name:a.name})
  assert.equal(items.length,2)
  const replay=upsertProject(items,{...b,name:"B relabelled"})
  assert.equal(replay.length,2);assert.equal(replay.find(x=>x.id===b.project_id).name,"B relabelled")
})
test("fixed user errors do not echo backend secrets",()=>{
  assert.equal(publicError(new PortalError("authentication-required")),"Your local test session has expired. Reconnect.")
  assert.ok(!publicError(new Error("secret")).includes("secret"))
})
