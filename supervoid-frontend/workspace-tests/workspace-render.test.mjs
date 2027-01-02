import {test} from "node:test"
import assert from "node:assert/strict"
import {createElement} from "react"
import {renderToStaticMarkup} from "react-dom/server"
import {createServer} from "vite"

// Check the sign-in guidance before any browser session request. This is a
// component render test. It needs no browser, credential or listening socket.
test("sign-in guidance follows the local installation profile",async()=>{
  const vite=await createServer({appType:"custom",server:{middlewareMode:true,hmr:false,watch:null},
    optimizeDeps:{noDiscovery:true,include:[]}})
  try{
    const {default:App}=await vite.ssrLoadModule("/src/App.tsx")
    globalThis.window={location:{origin:"http://127.0.0.1:49212"}}
    globalThis.document={documentElement:{dataset:{}}}
    const render=()=>renderToStaticMarkup(createElement(App))
    assert.match(render(),/supervoid-dev login/)
    document.documentElement.dataset.supervoidCli="workspace-v1"
    const installed=render()
    assert.match(installed,/Enter <code>login<\/code> in the running portal terminal/)
    assert.doesNotMatch(installed,/supervoid-dev|tools\//)
    window.location.origin="https://example.invalid"
    assert.doesNotMatch(render(),/Sign in|supervoid-dev/)
  } finally {
    delete globalThis.window
    delete globalThis.document
    await vite.close()
  }
})

test("all future entries are searchable, inert and separate from the one reviewed objective",async()=>{
  const vite=await createServer({appType:"custom",server:{middlewareMode:true,hmr:false,watch:null},
    optimizeDeps:{noDiscovery:true,include:[]}})
  try {
    const {PlanningList}=await vite.ssrLoadModule("/src/App.tsx")
    const render=(query="",property=null)=>renderToStaticMarkup(createElement(PlanningList,{query,property}))
    const html=render()
    assert.equal(new Set(html.match(/[CIAGBKRT]\d{2}/g)).size,39)
    assert.equal(html.split("<summary>").length-1,8)
    assert.doesNotMatch(html,/I01|<button|<input|<a /)
    assert.match(render("C01"),/protected data access/)
    assert.equal(render("C01","integrity"),"")
  } finally { await vite.close() }
})

test("a developer sees the control, evidence boundary and private guided setup",async()=>{
  const vite=await createServer({appType:"custom",server:{middlewareMode:true,hmr:false,watch:null},
    optimizeDeps:{noDiscovery:true,include:[]}})
  try {
    const {ObjectiveCard,GuidedCommand}=await vite.ssrLoadModule("/src/App.tsx")
    const projectId="ca8fcb61-84ee-4b18-8cf3-6d9be9d41f61"
    const card={objective_id:"AE-OBJ-001",revision:"v1",question:"Protected review?",property:"integrity",
      maturity:"synthetic-only",scope:"Development only",prerequisites:["Independent evidence"],techniques:[],
      execution_authorized:false,assessment_creation_authorized:false,
      source_digest:"4d6587e8bba93714f0c7c326ed58b76241e619240e7694deec72d5234ccd6c18"}
    const draft={project_id:projectId,assessment_id:"6ed8f835-fdd4-4206-ad19-2cc802351534",name:"unsafe draft text",
      state:"draft",objective_id:card.objective_id,objective_revision:card.revision,execution_authorized:false}
    const html=renderToStaticMarkup(createElement(ObjectiveCard,{card}))
    for(const word of ["Reporting-only","Authorized editor","No change may be committed","inconclusive","Independent evidence","Protected review?"])assert.ok(html.includes(word))
    assert.doesNotMatch(html,/checkbox|<button/)
    const render=(d=draft)=>renderToStaticMarkup(createElement(GuidedCommand,{projectId,draft:d,card}))
    const form=render()
    assert.match(form,/Native Python/)
    assert.match(form,/LangGraph/)
    assert.match(form,/Copy command/)
    assert.match(form,/review --guided --project-id /)
    assert.doesNotMatch(form,/unsafe draft text|--share-compatibility|--token|--confirm|--sync|APP_ID|CERT|PORT|RELEASE/)
    assert.equal(render({...draft,execution_authorized:true}),"")
  } finally {await vite.close()}
})
