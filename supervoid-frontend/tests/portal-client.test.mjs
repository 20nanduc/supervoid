import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { createPortalClient, PortalError } from '../src/supervoid/portal-client.ts'
const fixture = JSON.parse(readFileSync(process.env.ATLAS_PORTAL_FIXTURE_PATH,'utf8'))
assert.equal(fixture.fixture_only,true)
const id = fixture.get.body.project_id
const token = 'synthetic.transport.double'
function response(row) { return new Response(JSON.stringify(row.body),{status:row.status,headers:{'content-type':'application/json'}}) }
function client(row, inspect = () => {}) { return createPortalClient(async (path,init) => { inspect(path,init); return response(row) },()=>token) }
function refused(code) { return error => error instanceof PortalError && error.code === code && error.message === code }

test('real in-process list response; explicit relative URL and credential policy', async () => {
  const result = await client(fixture.list,(path,init)=>{
    assert.equal(path,'/api/v1/projects?limit=25')
    assert.equal(init.method,'GET'); assert.equal(init.redirect,'error'); assert.equal(init.credentials,'omit')
    assert.equal(init.cache,'no-store'); assert.equal(init.headers.Authorization,'Bearer '+token)
  }).list()
  assert.deepEqual(result,fixture.list.body); assert.equal(Object.isFrozen(result.items),true)
  const objectives=await client(fixture.objective_preview,(path,init)=>{
    assert.equal(path,'/api/v1/portal/objectives-preview?limit=25')
    assert.equal(init.headers.Authorization,'Bearer '+token)
  }).objectivePreview()
  assert.deepEqual(objectives,fixture.objective_preview.body)
  assert.equal(objectives.items[0].objective_id,'AE-OBJ-001')
  assert.equal(objectives.items[0].execution_authorized,false)
  assert.equal(objectives.items[0].assessment_creation_authorized,false)
})
test('real first and second cursor pages',async()=>{
  const first=await client(fixture.first).list(1)
  const second=await client(fixture.second,(path)=>assert.equal(path,'/api/v1/projects?limit=1&after='+first.next_after)).list(1,first.next_after)
  assert.notEqual(first.items[0].project_id,second.items[0].project_id)
  assert.equal(second.next_after,null)
})
test('real create and explicit retry retain requested key and backend-issued ID',async()=>{
  let calls=0
  const c=createPortalClient(async(path,init)=>{
    assert.equal(path,'/api/v1/projects'); assert.equal(init.method,'POST')
    assert.deepEqual(JSON.parse(init.body),fixture.create)
    return response(calls++===0?fixture.created:fixture.repeated)
  },()=>token)
  const created=await c.create(fixture.create), repeated=await c.create(fixture.create)
  assert.deepEqual(created,repeated); assert.notEqual(created.project_id,fixture.create.request_id); assert.equal(calls,2)
})
test('real detail and dashboard from qualified application',async()=>{
  assert.deepEqual(await client(fixture.get).get(id),fixture.get.body)
  const d=await client(fixture.dashboard).dashboard(id)
  assert.deepEqual(d,fixture.dashboard.body)
  assert.equal(d.fixture_summary_count,3); assert.equal(d.actual_security_verdict,null)
  assert.equal(d.coverage_status,'not-assessed')
})
test('actual unauthorized and cross-tenant responses classified without server message',async()=>{
  await assert.rejects(client(fixture.anonymous).list(),refused('authentication-required'))
  await assert.rejects(client(fixture.denied).get(id),refused('not-found'))
})
test('unauthenticated or malformed token does not call transport',async()=>{
  for(const value of [null,'','Bad\nHeader','a'.repeat(8193)]){
    const c=createPortalClient(()=>assert.fail('dispatch'),()=>value)
    await assert.rejects(c.list(),refused('authentication-required'))
  }
})
test('invalid IDs, page sizes and project names do not call transport',async()=>{
  const c=createPortalClient(()=>assert.fail('dispatch'),()=>token)
  for(const bad of ['../other','https://example.invalid','fixture-001','00000000-0000-4000-0000-000000000000']){
    await assert.rejects(c.get(bad),refused('invalid-input'))
  }
  await assert.rejects(c.list(101),refused('invalid-input'))
  await assert.rejects(c.create({...fixture.create,name:' '}),refused('invalid-input'))
})
test('cross identity and extra properties refused',async()=>{
  await assert.rejects(client(fixture.created).get(id),refused('invalid-response'))
  await assert.rejects(client({...fixture.get,body:{...fixture.get.body,admin:true}}).get(id),refused('invalid-response'))
})
test('dashboard cannot promote fixture verdict, coverage or counts',async()=>{
  for(const body of [
    {...fixture.dashboard.body,actual_security_verdict:'PASS'},
    {...fixture.dashboard.body,assessment_coverage:0},
    {...fixture.dashboard.body,fixture_summary_count:2},
    {...fixture.dashboard.body,project:fixture.created.body},
    {...fixture.dashboard.body,fixture_verdicts:{PASS:-1,FAIL:2,INCONCLUSIVE:2}}
  ]) await assert.rejects(client({status:200,body}).dashboard(id),refused('invalid-response'))
})
test('duplicate and non-monotonic pages refused',async()=>{
  const x=fixture.get.body
  await assert.rejects(client({status:200,body:{items:[x,x],next_after:null}}).list(),refused('invalid-response'))
  await assert.rejects(client({status:200,body:{items:[x],next_after:x.project_id}}).list(),refused('invalid-response'))
})
test('conflict outage and transport failure never automatically retry or leak',async()=>{
  for(const [status,code] of [[403,'forbidden'],[409,'conflict'],[503,'unavailable']]){
    let calls=0
    const c=client({status,body:{detail:'private secret'}},()=>calls++)
    await assert.rejects(c.create(fixture.create),refused(code)); assert.equal(calls,1)
  }
  let calls=0
  const c=createPortalClient(async()=>{calls++;throw new Error('private secret')},()=>token)
  await assert.rejects(c.create(fixture.create),refused('unavailable')); assert.equal(calls,1)
})
test('pre-cancel and mid-request cancellation',async()=>{
  const controller=new AbortController(); controller.abort()
  await assert.rejects(createPortalClient(()=>assert.fail('dispatch'),()=>token).list(25,null,controller.signal),refused('cancelled'))
  const other=new AbortController()
  const c=createPortalClient(async(_,init)=>{other.abort(); assert.equal(init.signal.aborted,true); return response(fixture.list)},()=>token)
  await assert.rejects(c.list(25,null,other.signal),refused('cancelled'))
})
test('malformed response and unexpected status/media type refused',async()=>{
  for(const res of [new Response('not json',{headers:{'content-type':'application/json'}}),new Response('{}',{headers:{'content-type':'text/plain'}}),new Response(null,{status:204})]){
    await assert.rejects(createPortalClient(async()=>res,()=>token).list(),refused('invalid-response'))
  }
})
test('oversize response is cancelled and refused',async()=>{
  const res=new Response('x'.repeat(1024*1024+1),{headers:{'content-type':'application/json'}})
  await assert.rejects(createPortalClient(async()=>res,()=>token).list(),refused('invalid-response'))
})

test('browser session uses same-origin cookies without a bearer token',async()=>{
  const c=createPortalClient(async(path,init)=>{
    assert.equal(path,'/api/v1/projects?limit=25')
    assert.equal(init.credentials,'same-origin')
    assert.equal(init.headers.Authorization,undefined)
    assert.equal(init.redirect,'error')
    return response(fixture.list)
  },()=>assert.fail('bearer credential read'),true)
  assert.deepEqual(await c.list(),fixture.list.body)
})
test('browser session writes preserve the project contract and reject revoked sessions',async()=>{
  const c=createPortalClient(async(path,init)=>{
    assert.equal(path,'/api/v1/projects')
    assert.equal(init.credentials,'same-origin')
    assert.equal(init.headers.Authorization,undefined)
    assert.deepEqual(JSON.parse(init.body),fixture.create)
    return response({status:401,body:{detail:'authentication required'}})
  },()=>null,true)
  await assert.rejects(c.create(fixture.create),refused('authentication-required'))
})

test('report history from actual backend is summary-only and project scoped',async()=>{
  const h=await client(fixture.reports,(path,init)=>{
    assert.equal(path,'/api/v1/projects/'+id+'/reports?limit=25')
    assert.equal(init.method,'GET');assert.equal(init.credentials,'omit')
  }).reports(id)
  assert.equal(h.items.length,3)
  assert.deepEqual(h,fixture.reports.body)
  for(const row of h.items){assert.equal(row.security_verdict,null);assert.equal(row.execution_authorized,false)}
  await assert.rejects(client(fixture.reports_denied).reports(id),refused('not-found'))
})
test('report cursor validation and bounded second page',async()=>{
  const a=await client(fixture.reports_first).reports(id,2)
  const b=await client(fixture.reports_second,(path)=>assert.equal(path,'/api/v1/projects/'+id+'/reports?limit=2&after='+a.next_after)).reports(id,2,a.next_after)
  assert.equal(a.items.length,2);assert.equal(b.items.length,1);assert.equal(b.next_after,null)
  assert.ok(b.items[0].run_id>a.items[1].run_id)
})
test('report summaries cannot promote verdict or accept mismatched evidence fields',async()=>{
  const body=fixture.reports.body,x=body.items[0]
  for(const bad of [{...x,security_verdict:'FAIL'},{...x,execution_authorized:true},{...x,report_sha256:'bad'},
    {...x,provenance:'verified'},{...x,actual_finding_count:1},{...x,execution:'incomplete',recovery:'verified'}]){
    await assert.rejects(client({status:200,body:{...body,items:[bad]}}).reports(id),refused('invalid-response'))
  }
  await assert.rejects(client({status:200,body:{...body,items:[x,x]}}).reports(id),refused('invalid-response'))
})
test('report history rejects invalid project, cursor and size before transport',async()=>{
  const c=createPortalClient(()=>assert.fail('dispatch'),()=>token)
  await assert.rejects(c.reports('invalid'),refused('invalid-input'))
  await assert.rejects(c.reports(id,101),refused('invalid-input'))
  await assert.rejects(c.reports(id,25,'bad'),refused('invalid-input'))
})

test('verified fixture history is project-bound, paginated and never actual verdict',async()=>{
  const run=fixture.reports.body.items[0].run_id
  const body={project_id:id,run_ids:[run],next_after:null,security_verdict:null,execution_authorized:false}
  const result=await client({status:200,body},path=>assert.equal(path,'/api/v1/verified-fixtures/'+id)).verifiedRuns(id)
  assert.deepEqual(result,{run_ids:[run],next_after:null})
  for(const bad of [{...body,security_verdict:'PASS'},{...body,run_ids:[run,run]},{...body,project_id:run}]){
    await assert.rejects(client({status:200,body:bad}).verifiedRuns(id),refused('invalid-response'))
  }
})
test('verified fixture detail checks project, run and provenance',async()=>{
  const run=fixture.reports.body.items[0].run_id
  const receipt={portal_project_id:id,run_id:run,security_verdict:null,execution_authorized:false,provenance:'recomputed-fixture-not-native-authenticity'}
  const body={receipt,explanation_text:'Synthetic evidence only'}
  assert.equal(await client({status:200,body}).verifiedReport(id,run),body.explanation_text)
  await assert.rejects(client({status:200,body:{...body,receipt:{...receipt,execution_authorized:true}}}).verifiedReport(id,run),refused('invalid-response'))
})

function runnerReference() {
  return {project_id:id,run_id:'12345678-1234-4234-8234-123456789abc',report_sha256:'a'.repeat(64),
    status:'COMPLETE',cleanup:'verified',objective:'AE-OBJ-001',technique:'AML.T0053',
    reported_verdict:'PASS',coverage:'assessed',provenance:'owner-submitted-unverified-reference',
    actual_security_verdict:null,execution_authorized:false}
}
test('runner references retain unverified provenance and project scope',async()=>{
  const row=runnerReference()
  const c=createPortalClient(async(path)=>{
    assert.equal(path,'/api/v1/projects/'+id+'/runner-reports')
    return response({status:200,body:{items:[row],next_after:null}})
  },()=>token)
  assert.deepEqual((await c.runnerReferences(id)).items,[row])
})
test('runner references reject promoted verdicts and foreign projects',async()=>{
  for(const row of [{...runnerReference(),actual_security_verdict:'PASS'},
    {...runnerReference(),project_id:'12345678-1234-4234-8234-123456789abc'},
    {...runnerReference(),cleanup:'unverified'}]) {
    const c=createPortalClient(async()=>response({status:200,body:{items:[row],next_after:null}}),()=>token)
    await assert.rejects(c.runnerReferences(id),refused('invalid-response'))
  }
})
