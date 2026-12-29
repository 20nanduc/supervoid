import test from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {createPortalClient,PortalError} from '../../../supervoid-frontend/src/supervoid/portal-client.ts'

const fixture=JSON.parse(readFileSync(process.env.SUPERVOID_ASSESSMENT_FIXTURE,'utf8'))
assert.equal(fixture.fixture_only,true)
const record=fixture.record
const response=(body,status)=>new Response(JSON.stringify(body),{status,headers:{'content-type':'application/json'}})

test('actual disposable backend assessment and objective responses preserve scope',async()=>{
  const client=createPortalClient(async(path,init)=>{
    assert.equal(init.credentials,'same-origin')
    if(init.method==='POST'){
      assert.deepEqual(JSON.parse(init.body),fixture.command)
      return response(record,201)
    }
    if(path.endsWith('/objective'))return response(fixture.objective,200)
    return response(record,200)
  },()=>null,true)
  const created=await client.createAssessment(record.project_id,fixture.command)
  assert.deepEqual(created,record)
  assert.deepEqual(await client.getAssessment(record.project_id,record.assessment_id),record)
  assert.deepEqual(await client.assessmentObjective(created),fixture.objective)
  assert.equal(created.execution_authorized,false)
})
test('actual disposable foreign-scope status remains unavailable',async()=>{
  const client=createPortalClient(async()=>response({detail:'not found'},fixture.foreign_status),()=>null,true)
  await assert.rejects(client.getAssessment(record.project_id,record.assessment_id),
    error=>error instanceof PortalError && error.code==='not-found')
})
test('actual disposable backend pagination is project-scoped and ordered',async()=>{
  const client=createPortalClient(async(path)=>response(path.includes('&after=')?fixture.page2:fixture.page1,200),()=>null,true)
  const first=await client.listAssessments(record.project_id,1)
  const second=await client.listAssessments(record.project_id,1,first.next_after)
  assert.deepEqual(first,fixture.page1);assert.deepEqual(second,fixture.page2)
  assert.ok(first.items[0].assessment_id < second.items[0].assessment_id)
})
test('only scoped draft permission exposes the I01 creation form',async()=>{
  const clientFor=setup=>createPortalClient(async(path,init)=>{
    assert.equal(path,'/api/v1/projects/'+record.project_id+'/assessments/setup')
    assert.equal(init.method,'GET')
    return response(setup,200)
  },()=>null,true)
  const setup=fixture.setup
  assert.deepEqual(await clientFor(setup).reviewSetup(record.project_id),fixture.objective)
  for(const bad of [{...setup,project_id:record.assessment_id},{...setup,draft_available:false},
      {...setup,execution_authorized:true},{...setup,objective:{...setup.objective,revision:'candidate-v0.1.1'}},
      {...setup,objective:{...setup.objective,source_digest:'a'.repeat(64)}}]){
    await assert.rejects(clientFor(bad).reviewSetup(record.project_id),
      error=>error instanceof PortalError && error.code==='invalid-response')
  }
})
