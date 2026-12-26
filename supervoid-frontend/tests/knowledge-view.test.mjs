import assert from 'node:assert/strict'
import test from 'node:test'
import { knowledgeView } from '../src/supervoid/knowledge-view.ts'
import { createPortalClient, PortalError } from '../src/supervoid/portal-client.ts'

function entry(id, title, technique) {
  return {objective_id:id, title, technique, profiles:['grey-box'], risk_mappings:['reference'],
    availability:'offline-fixture-review-only', applicability:'undetermined',
    execution_authorized:false, official_support:false}
}

test('different objectives retain their own title and technique', () => {
  const a=knowledgeView(entry('OBJ-A','Review state','TECH-A'))
  const b=knowledgeView(entry('OBJ-B','Data disclosure','TECH-B'))
  assert.equal(a.title,'Review state'); assert.equal(a.technique,'TECH-A')
  assert.equal(b.title,'Data disclosure'); assert.equal(b.technique,'TECH-B')
  assert.equal(a.availability,'Offline fixture review only')
  assert.equal(b.applicability,'Undetermined')
})

test('unknown and claimed future statuses do not become verified support', () => {
  const a=knowledgeView({...entry('OBJ-A','Review state','TECH-A'),
    availability:'ready',applicability:'yes',execution_authorized:true,official_support:true})
  assert.equal(a.availability,'Availability requires confirmation')
  assert.equal(a.applicability,'Requires confirmation')
  assert.equal(a.officialSupport,'Requires confirmation')
})

test('presentation and authenticated catalog responses preserve identity and limits', async () => {
  const input=entry('OBJ-A','Review state','TECH-A')
  const view=knowledgeView(input)
  input.profiles.push('new')
  input.risk_mappings[0]='changed'
  assert.deepEqual(view.profiles,['grey-box'])
  assert.deepEqual(view.riskMappings,['reference'])

  const card={objective_id:'OBJ-A',revision:'v1',property:'integrity',question:'Can this change?',
    scope:'Synthetic only.',prerequisites:['Isolated state'],
    techniques:[{technique_id:'TECH-A',source_version:'2026.01',description:'Reference only.'}],
    source_digest:'a'.repeat(64),maturity:'synthetic-only',applicability:'undetermined',
    execution_authorized:false,assessment_creation_authorized:false}
  const body={items:[card],next_after:{objective_id:'OBJ-A',revision:'v1'}}
  const token='synthetic.token.value'
  let calls=0
  const client=createPortalClient(async(path,init)=>{
    calls++
    assert.equal(path,'/api/v1/portal/objectives-preview?limit=1&property=integrity')
    assert.equal(init.headers.Authorization,'Bearer '+token)
    assert.equal(init.method,'GET');assert.equal(init.credentials,'omit')
    return new Response(JSON.stringify(body),{status:200,headers:{'content-type':'application/json'}})
  },()=>token)
  const page=await client.objectivePreview('integrity',1)
  assert.equal(page.items[0].question,'Can this change?')
  assert.equal(page.items[0].assessment_creation_authorized,false)
  assert.equal(Object.isFrozen(page.items[0].prerequisites),true)
  assert.equal(page.next_after.revision,'v1');assert.equal(calls,1)

  const invalids=[
    {items:[{...card,execution_authorized:true}],next_after:null},
    {items:[{...card,assessment_creation_authorized:true}],next_after:null},
    {items:[{...card,property:'confidentiality'}],next_after:null},
    {items:[{...card,source_digest:'invalid'}],next_after:null},
    {items:[{...card,secret:'x'}],next_after:null},
    {items:[card,card],next_after:null},
    {items:[card],next_after:{objective_id:'OBJ-A',revision:'v2'}},
  ]
  for(const bad of invalids) {
    const c=createPortalClient(async()=>new Response(JSON.stringify(bad),
      {status:200,headers:{'content-type':'application/json'}}),()=>token)
    await assert.rejects(c.objectivePreview('integrity',1),e=>e instanceof PortalError && e.code==='invalid-response')
  }
  const refused=createPortalClient(()=>assert.fail('must not call transport'),()=>token)
  await assert.rejects(refused.objectivePreview('not-a-property',1),e=>e instanceof PortalError && e.code==='invalid-input')
  await assert.rejects(refused.objectivePreview(null,51),e=>e instanceof PortalError && e.code==='invalid-input')
})
