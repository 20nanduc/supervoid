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
