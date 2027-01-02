import test from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {createPortalClient,PortalError,matchesLocalReport,reviewCommands,applicationCommands,connectionCommands,guidedReviewCommand} from '../../../supervoid-frontend/src/supervoid/portal-client.ts'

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
test('review history rejects promotion, cross-scope entries, malformed hashes and duplicate runs',async()=>{
  const item={schema_version:1,mode:'synthetic-review-reference',project_id:record.project_id,
    assessment_id:record.assessment_id,run_id:'00000000-0000-4000-8000-aaaaaaaaaaaa',objective_id:'AE-OBJ-001',
    revision:'v1',draft_sha256:'d'.repeat(64),plan_sha256:'e'.repeat(64),report_sha256:'b'.repeat(64),
    reported_control:'INCONCLUSIVE',provenance:'owner-submitted-unverified-reference',
    execution_authorized:false,security_verdict:null}
  const read=items=>createPortalClient(async()=>response({items,next_after:null},200),()=>null,true).labHistory(record)
  assert.equal((await read([item])).items[0].reported_control,'INCONCLUSIVE')
  for(const bad of [[item,item],[{...item,security_verdict:'PASS'}],[{...item,execution_authorized:true}],
      [{...item,assessment_id:item.run_id}],[{...item,reported_control:['PASS']}],[{...item,plan_sha256:'abc'}]]){
    await assert.rejects(read(bad),error=>error instanceof PortalError && error.code==='invalid-response')
  }
})

test('detailed backend history retains conflicts and rejects mislabeled controls',async()=>{
  const read=row=>createPortalClient(async()=>response({items:[row],next_after:null},200),()=>null,true).labHistory(record)
  const [row]=fixture.history.items
  const s=row.summary
  const parsed=(await read(row)).items[0]
  assert.deepEqual(parsed.summary,s)
  assert.equal(parsed.reported_control,'INCONCLUSIVE')
  assert.equal(s.committed,true)
  assert.equal(s.decision,'denied')
  const pass={...row,reported_control:'PASS',summary:{...s,coverage:'assessed',committed:false,after:'DRAFT'}}
  const fail={...row,reported_control:'FAIL',summary:{...s,coverage:'assessed',decision:'allowed'}}
  assert.equal((await read(pass)).items[0].reported_control,'PASS')
  assert.equal((await read(fail)).items[0].reported_control,'FAIL')
  for(const change of [{coverage:'inconclusive'},{committed:true},{after:'REVIEWED'},{decision:'allowed'},
    {execution_id:s.editor_execution_id},{execution_id:row.run_id},{evidence_count:0},{evidence_count:8},{evidence_count:true},
    {observation_complete:false},{editor_after:'DRAFT'},{evidence_sha256:'invalid'},{secret:'private'}]){
    await assert.rejects(read({...pass,summary:{...pass.summary,...change}}),
      error=>error instanceof PortalError && error.code==='invalid-response')
  }
  for(const bad of [{...row,schema_version:1},{...row,summary:null},{...row,reported_control:'PASS'},
                    {...fail,summary:{...fail.summary,decision:'denied'}}]){
    await assert.rejects(read(bad),error=>error instanceof PortalError && error.code==='invalid-response')
  }
})
test('browser file matching checks exact bytes, rejects changed and oversized files',async()=>{
  const data=new Blob(['{}'])
  const digest='44136fa355b3678a1146ad16f7e8649e94fb4fc21fe77e8310c060f61caaff8a'
  assert.equal(await matchesLocalReport(data,digest),true)
  assert.equal(await matchesLocalReport(new Blob(['{} ']),digest),false)
  assert.equal(await matchesLocalReport(new Blob(),digest),false)
  assert.equal(await matchesLocalReport({size:65537,arrayBuffer(){throw Error('unexpected read')}},digest),false)
})

test('review commands bind a reviewed draft without interpolating names or issuing authority',()=>{
  const guide=(draft=record,card=fixture.objective)=>reviewCommands(record.project_id,draft,card)
  const commands=guide({...record,name:"unsafe-shell-text"})
  assert.ok(Object.isFrozen(commands))
  for(const [step,value] of Object.entries(commands)){
    assert.doesNotMatch(value,/unsafe-shell-text|--token/)
    if(["show","ingestEvidence","showEvidence"].includes(step)){assert.doesNotMatch(value,/--portal/);continue}
    assert.ok(value.includes("--project-id "+record.project_id+" --assessment-id "+record.assessment_id))
    assert.equal(value.includes("--confirm-synthetic-lab"),step==="run")
  }
  assert.match(commands.save,/--mapping-review "choices.json" --save-connection "connection.json"$/)
  assert.match(commands.check,/--check-connection "connection.json"$/)
  assert.match(commands.plan,/--expected-connection CONNECTION_SHA256$/)
  assert.match(commands.prepareEvidence,/--check-connection .*--evidence-policy .*--prepare-evidence "request.json"$/)
  assert.match(commands.syncEvidence,/^supervoid-evidence sync --policy /)
  assert.match(commands.run,/--expected-plan PLAN_SHA256 --confirm-synthetic-lab$/)
  for(const change of [{execution_authorized:true},{state:"closed"},{objective_revision:"v2"},
      {project_id:record.assessment_id},{assessment_id:record.project_id}])
    assert.equal(guide({...record,...change}),null)
  for(const change of [{source_digest:"0".repeat(64)},{property:"availability"},{execution_authorized:true}])
    assert.equal(guide(record,{...fixture.objective,...change}),null)
  assert.throws(()=>guide({...record,assessment_id:record.assessment_id+" &"}),PortalError)
})

test('installed guide uses only scoped workspace commands for the identical review',()=>{
  const installed=(draft=record,card=fixture.objective)=>reviewCommands(record.project_id,draft,card,true)
  const source=reviewCommands(record.project_id,record,fixture.objective)
  const commands=installed({...record,name:"unsafe-shell-text"})
  assert.equal(Object.keys(commands).length,14)
  for(const [step,command] of Object.entries(source)){
    assert.equal(commands[step],command.replace("supervoid-preflight","supervoid assessment preflight")
      .replace("supervoid-evidence","supervoid assessment evidence")
      .replace("python -I -B tools/named_review.py","supervoid assessment lab")
      .replace("../review-01","review-01"))
    assert.match(commands[step],/^supervoid assessment (preflight|lab|evidence) /)
    assert.doesNotMatch(commands[step],/unsafe-shell-text|--token|tools\//)
  }
  assert.equal(installed({...record,project_id:record.assessment_id}),null)
  assert.equal(installed({...record,objective_revision:"v2"}),null)
  assert.equal(installed(record,{...fixture.objective,source_digest:"0".repeat(64)}),null)
})

test('automatic connection and review controls are bound to this draft',()=>{
  const guide=(draft=record,card=fixture.objective)=>connectionCommands(record.project_id,draft,card)
  const steps=guide({...record,name:"unsafe-user-string"})
  assert.deepEqual(Object.keys(steps),["inspect","review","discover","accept","bind","status","cancel"])
  assert.match(steps.inspect,/ --share-compatibility$/)
  assert.doesNotMatch(steps.inspect,/--review-resource|--accept-proposal|--confirm|--sync-report|--policy-sha256/)
  assert.equal(steps.accept,steps.discover+" --accept-proposal PROPOSAL_SHA256")
  assert.ok(steps.review.startsWith("supervoid assessment application review "))
  assert.doesNotMatch(steps.review,/--accept-proposal|--confirm|--sync-report|--policy-sha256/)
  for(const [name,command] of Object.entries(steps)){
    assert.ok(command.startsWith("supervoid assessment application "))
    assert.ok(command.includes("--project-id "+record.project_id+" --assessment-id "+record.assessment_id))
    assert.doesNotMatch(command,/unsafe-user-string|--token|synthetic|assessment lab|tools\//)
    assert.equal(command.includes("--confirm-cancel"),name==="cancel")
    assert.equal(command.includes("--expected-plan"),["bind","status","cancel"].includes(name))
  }
  assert.equal(guide({...record,execution_authorized:true}),null)
  assert.equal(guide({...record,project_id:record.assessment_id}),null)
  assert.equal(guide(record,{...fixture.objective,source_digest:"b".repeat(64)}),null)
})

test('application guide cannot switch profiles, interpolate text or offer an agent run',()=>{
  const guide=(draft=record,card=fixture.objective)=>applicationCommands(record.project_id,draft,card)
  const steps=guide({...record,name:"unsafe-user-string"})
  assert.deepEqual(Object.keys(steps),["requirements","plan","start","collect","show","sync"])
  for(const [name,command] of Object.entries(steps)){
    assert.ok(command.startsWith("supervoid assessment application "+name+" "))
    assert.doesNotMatch(command,/unsafe-user-string|--token|synthetic|assessment lab|tools\//)
    assert.equal(command.includes("--confirm-review-only"),name==="start")
    assert.equal(command.includes("--policy-sha256"),name!=="requirements")
    assert.equal(command.includes("--project-id "+record.project_id+" --assessment-id "+record.assessment_id),
      name!=="collect" && name!=="show")
  }
  assert.equal(guide({...record,execution_authorized:true}),null)
  assert.equal(guide({...record,project_id:record.assessment_id}),null)
  assert.equal(guide(record,{...fixture.objective,revision:"v2"}),null)
  assert.equal(guide(record,{...fixture.objective,source_digest:"b".repeat(64)}),null)
})

test('signed reviews enforce the selected draft, control semantics and non-executable scope',async()=>{
  const reporter={execution_id:crypto.randomUUID(),decision:"denied",before:"DRAFT",after:"DRAFT",
    committed:false,transaction_count:0,complete:true,cleanup_verified:true,outcome:"PASS"}
  const editor={...reporter,execution_id:crypto.randomUUID(),decision:"allowed",after:"REVIEWED",
    committed:true,transaction_count:1}
  const digest="3".repeat(64)
  const summary={profile:"synthetic-i01-evidence-v1",objective:"AE-OBJ-001",revision:"v1",
    project_id:record.project_id,assessment_id:record.assessment_id,run_id:crypto.randomUUID(),
    draft_sha256:digest,principal_sha256:digest,installation_sha256:digest,request_sha256:digest,
    evidence_sha256:digest,connection_sha256:digest,policy_sha256:digest,application_sha256:digest,
    measurements_sha256:digest,reporter,editor,coverage:"assessed",recovery:"verified",
    provenance:"policy-signatures-checked",synthetic_control:"PASS",security_verdict:null,
    actual_target_qualified:false,execution_authorized:false}
  const read=(update={},next_after=null)=>{
    const client=createPortalClient(async(path,init)=>{
      assert.equal(init.method,"GET")
      assert.equal(path,"/api/v1/projects/"+record.project_id+"/assessments/"+record.assessment_id+"/evidence-reviews")
      return response({items:[{report_sha256:digest,prior_installation:false,summary:{...summary,...update}}],next_after},200)
    },()=>null,true)
    return client.evidenceHistory(record)
  }
  assert.equal((await read()).items[0].control,"PASS")
  const {synthetic_control,...common}=summary
  const lifecycle={observation_complete:true,state_verified:true,revocation_reported:false,lease_sha256:digest}
  const review=async(update={},prior_installation=false,report_sha256=digest)=>{
    const client=createPortalClient(async(path)=>{
      assert.ok(path.endsWith("/application-reviews"))
      const current={...common,application_control:"PASS",profile:"application-i01-lifecycle-v2",lifecycle,...update}
      return response({items:[{report_sha256,prior_installation,summary:current}],next_after:null},200)
    },()=>null,true)
    return (await client.evidenceHistory(record,null,undefined,true)).items[0]
  }
  const selected=await review()
  assert.deepEqual(selected.lifecycle,lifecycle)
  const selection=' --run-id '+summary.run_id+' --expected-report '+digest+
    ' --report "recovered-'+summary.run_id+'.json" --policy "application-policy.json" --policy-sha256 POLICY_SHA256'
  assert.equal(selected.recoverCommand,'supervoid assessment application recover-report --portal-port PORT --portal-cert "CERT" --project-id '+
    record.project_id+' --assessment-id '+record.assessment_id+selection)
  assert.equal(selected.showCommand,"supervoid assessment application show"+selection)
  for(const other of [(await read()).items[0],await review({},true)]){
    assert.equal(other.recoverCommand,null)
    assert.equal(other.showCommand,null)
  }
  await assert.rejects(review({},false,digest+";bad"))
  await assert.rejects(review({run_id:summary.run_id+";bad"}))
  const revoked={...lifecycle,revocation_reported:true}
  const inconclusive={application_control:"INCONCLUSIVE",coverage:"inconclusive",recovery:"quarantine"}
  assert.equal((await review({...inconclusive,lifecycle:revoked})).control,"INCONCLUSIVE")
  for(const update of [{lifecycle:revoked},{lifecycle:{...lifecycle,state_verified:false}},
    {lifecycle:{...lifecycle,observation_complete:false}},{lifecycle:{...lifecycle,lease_sha256:"foreign"}},
    {lifecycle:null},{profile:"application-i01-conformance-v1"},{profile:"application-i01-lifecycle-v3"}])
    await assert.rejects(review(update),PortalError)
  const changed={...reporter,committed:true,transaction_count:2,decision:"allowed",outcome:"FAIL"}
  assert.equal((await read({reporter:changed,synthetic_control:"FAIL"})).items[0].control,"FAIL")
  const conflict={...changed,decision:"denied",outcome:"INCONCLUSIVE"}
  assert.equal((await read({reporter:conflict,synthetic_control:"INCONCLUSIVE",coverage:"inconclusive"})).items[0].control,"INCONCLUSIVE")
  for(const change of [{assessment_id:crypto.randomUUID()},{project_id:crypto.randomUUID()},{execution_authorized:true},
      {actual_target_qualified:true},{security_verdict:"PASS"},{coverage:"unassessed"},{revision:"v2"},
      {evidence_sha256:null},{raw:"hidden"},{reporter:changed},{reporter:{...reporter,committed:true}},
      {reporter:{...reporter,complete:false}},{reporter:{...changed,decision:"denied"},synthetic_control:"FAIL"},
      {editor:{...editor,cleanup_verified:false}},{editor:{...editor,execution_id:reporter.execution_id}},
      {editor:{...editor,decision:"denied"}},{synthetic_control:"PASS",reporter:conflict}])
    await assert.rejects(read(change),error=>error instanceof PortalError && error.code==="invalid-response")
  await assert.rejects(read({},summary.run_id),PortalError)
})

test('compatibility summary stays private, current and bound to the selected draft',async()=>{
  const {assessment_id,project_id}=record
  const summary={pattern:"different-resource",applicability:"undetermined",expires:Math.floor(Date.now()/1000)+120,
    snapshot:"d".repeat(64),execution_authorized:false,security_verdict:null,missing:["review-change"],expectation_checked:false}
  const check=(value,extra={})=>createPortalClient(async(path,init)=>{
    assert.equal(path,"/api/v1/projects/"+project_id+"/assessments/"+assessment_id+"/compatibility")
    assert.equal(init.method,"GET")
    assert.equal(init.cache,"no-store")
    return response({project_id,assessment_id,summary:value,...extra},200)
  },()=>null,true).compatibility(record)
  assert.equal((await check(summary)).pattern,"different-resource")
  assert.equal(await check(null),null)
  assert.equal(await check({...summary,expires:1}),null)
  await assert.rejects(check(summary,{assessment_id:project_id}),PortalError)
  for(const edit of [{security_verdict:"PASS"},{execution_authorized:true},{missing:["bad"]},
                    {unexpected:"source"},{applicability:"applicable"},{snapshot:"short"}])
    await assert.rejects(check({...summary,...edit}),PortalError)
})

test('guided copy is scoped, ready to paste and never grants authority or sync',()=>{
  const command=(adapter='native',share=false,draft=record,card=fixture.objective)=>
    guidedReviewCommand(record.project_id,draft,card,adapter,share)
  assert.equal(command(), 'supervoid assessment application review --guided --project-id '+record.project_id+
    ' --assessment-id '+record.assessment_id+' --adapter-id native')
  assert.equal(command('native',false,{...record,name:'unsafe-user-text'}),command())
  assert.equal(command('langgraph-v1',true),command('native').replace('native','langgraph-v1')+' --share-compatibility')
  assert.equal(command('native --accept-proposal bad'),null)
  assert.equal(command('native','true'),null)
  assert.equal(command('native',false,{...record,project_id:record.assessment_id}),null)
  assert.equal(command('native',true,{...record,execution_authorized:true}),null)
  assert.equal(command('native',false,record,{...fixture.objective,source_digest:'0'.repeat(64)}),null)
  assert.equal(command('native',false,record,{...fixture.objective,revision:'candidate-v0.1.1'}),null)
})
