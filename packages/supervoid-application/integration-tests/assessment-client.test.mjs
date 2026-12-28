import test from 'node:test'
import assert from 'node:assert/strict'
import {createPortalClient,PortalError} from '../../../supervoid-frontend/src/supervoid/portal-client.ts'

const project='11111111-1111-4111-8111-111111111111'
const assessment='22222222-2222-4222-8222-222222222222'
const request='33333333-3333-4333-8333-333333333333'
const draft={assessment_id:assessment,project_id:project,name:'Review',objective_id:'AE-OBJ-001',
  objective_revision:'v1',created_at:'2026-12-28T05:00:00.000+00:00',state:'draft',execution_authorized:false}
const objective={objective_id:'AE-OBJ-001',revision:'v1',property:'integrity',question:'Review?',scope:'Synthetic',
  prerequisites:['Isolated state'],techniques:[],source_digest:'a'.repeat(64),maturity:'synthetic-only',
  applicability:'undetermined',execution_authorized:false,assessment_creation_authorized:false}
const json=(body,status=200)=>new Response(JSON.stringify(body),{status,headers:{'content-type':'application/json'}})
const refused=code=>error=>error instanceof PortalError && error.code===code

test('create and retry preserve project, objective, request and browser credential boundary',async()=>{
  const calls=[]
  const c=createPortalClient(async(path,init)=>{calls.push({path,init});return json(draft,calls.length===1?201:200)},()=>null,true)
  const command={request_id:request,name:'Review',objective_id:'AE-OBJ-001',objective_revision:'v1'}
  assert.deepEqual(await c.createAssessment(project,command),draft)
  assert.deepEqual(await c.createAssessment(project,command),draft)
  assert.equal(calls.length,2)
  for(const {path,init} of calls){
    assert.equal(path,`/api/v1/projects/${project}/assessments`)
    assert.equal(init.credentials,'same-origin');assert.equal(init.redirect,'error')
    assert.equal(init.headers.Authorization,undefined);assert.deepEqual(JSON.parse(init.body),command)
  }
})
test('read and objective match exact project assessment and revision',async()=>{
  const c=createPortalClient(async path=>json(path.endsWith('/objective')?objective:draft),()=>null,true)
  const got=await c.getAssessment(project,assessment)
  assert.equal((await c.assessmentObjective(got)).revision,'v1')
  await assert.rejects(c.getAssessment(project,'44444444-4444-4444-8444-444444444444'),refused('invalid-response'))
  const stale=createPortalClient(async()=>json({...objective,revision:'v2'}),()=>null,true)
  await assert.rejects(stale.assessmentObjective(got),refused('invalid-response'))
})
test('assessment pages enforce project scope, order and cursor',async()=>{
  const c=createPortalClient(async(path)=>{
    assert.equal(path,`/api/v1/projects/${project}/assessments?limit=1`)
    return json({items:[draft],next_after:assessment})
  },()=>null,true)
  assert.deepEqual(await c.listAssessments(project,1),{items:[draft],next_after:assessment})
  const bad=createPortalClient(async()=>json({items:[draft,draft],next_after:null}),()=>null,true)
  await assert.rejects(bad.listAssessments(project,2),refused('invalid-response'))
  const foreign=createPortalClient(async()=>json({items:[{...draft,project_id:'44444444-4444-4444-8444-444444444444'}],next_after:null}),()=>null,true)
  await assert.rejects(foreign.listAssessments(project),refused('invalid-response'))
})
test('foreign, malformed and over-authorized records are rejected',async()=>{
  for(const change of [{project_id:'44444444-4444-4444-8444-444444444444'},
    {execution_authorized:true},{objective_revision:'v2'},{state:'ready'},{extra:'private'}]){
    const c=createPortalClient(async()=>json({...draft,...change}),()=>null,true)
    await assert.rejects(c.createAssessment(project,{request_id:request,name:'Review',objective_id:'AE-OBJ-001',objective_revision:'v1'}),refused('invalid-response'))
  }
})
test('scope errors and failed authentication do not expose or retry details',async()=>{
  for(const [status,code] of [[401,'authentication-required'],[403,'forbidden'],[404,'not-found'],[409,'conflict'],[503,'unavailable']]){
    let calls=0
    const c=createPortalClient(async()=>{calls++;return json({detail:'private'},status)},()=>null,true)
    await assert.rejects(c.getAssessment(project,assessment),refused(code));assert.equal(calls,1)
  }
})
test('invalid identifiers are rejected before requests',async()=>{
  let calls=0
  const c=createPortalClient(async()=>{calls++;return json(draft)},()=>null,true)
  await assert.rejects(c.getAssessment('bad',assessment),refused('invalid-input'))
  assert.equal(calls,0)
})
