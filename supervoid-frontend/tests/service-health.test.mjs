import test from "node:test"
import assert from "node:assert/strict"
import {probeService} from "../src/supervoid/service-health.ts"
const live={service:"supervoid-engine-backend",version:"0.1.5",mode:"read-only",execution_authorized:false}
const ready={ready:true,authentication:"locked",execution_authorized:false}
const unavailable={ready:false,authentication:"unavailable",execution_authorized:false}
const response=(value,status=200)=>new Response(JSON.stringify(value),{status,headers:{"Content-Type":"application/json"}})
const probe=(make)=>probeService(make,new AbortController().signal)
test("same origin health requests only, no credentials",async()=>{
 const paths=[]
 assert.equal(await probe((p,i)=>{paths.push(p);assert.equal(i.method,"GET");assert.equal(i.credentials,"omit");assert.equal(i.redirect,"error");return Promise.resolve(response(p.endsWith("live")?live:ready))}),"ready")
 assert.deepEqual(paths,["/health/live","/health/ready"])
})
test("database outage is not readiness",async()=>assert.equal(await probe(p=>Promise.resolve(p.endsWith("live")?response(live):response(unavailable,503))),"unavailable"))
test("transport outage is offline",async()=>assert.equal(await probe(async()=>{throw Error("private")}),"offline"))
test("unexpected authentication or execution refused",async()=>{
 for(const r of [{...ready,authentication:"enabled"},{...ready,execution_authorized:true},{...ready,extra:true}])
 assert.equal(await probe(p=>Promise.resolve(response(p.endsWith("live")?live:r))),"invalid")
})
test("wrong status, type and oversized refused",async()=>{
 for(const make of [()=>response(ready,401),()=>new Response("html"),()=>response({x:"a".repeat(2000)})])
 assert.equal(await probe(p=>Promise.resolve(p.endsWith("live")?response(live):make())),"invalid")
})

// Exercise the entry guard's exact helper and ensure App uses it before rendering.
test("application entry accepts only supported local HTTP origins", async()=>{
 const {isLocalPortalOrigin}=await import("../src/supervoid/origin.ts")
 const {readFileSync}=await import("node:fs")
 const app=readFileSync(new URL("../src/App.tsx", import.meta.url),"utf8")
 assert.match(app,/if \(!isLocalPortalOrigin\(window\.location\.origin\)\) return/ )
 for(const origin of ["http://127.0.0.1:8766","http://127.0.0.1:18766","http://127.0.0.1:1024","http://127.0.0.1:65535"]) assert.equal(isLocalPortalOrigin(origin),true,origin)
 for(const origin of ["http://localhost:8766","http://127.0.0.2:8766","https://127.0.0.1:8766","http://example.com:8766","http://127.0.0.1:80","http://127.0.0.1:1023","http://127.0.0.1:65536","http://127.0.0.1:018766","http://127.0.0.1:18766.evil.invalid","http://127.0.0.1:18766/path","null", "http://127.0.0.1"]) assert.equal(isLocalPortalOrigin(origin),false,origin)
})
