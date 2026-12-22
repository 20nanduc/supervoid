export type ServiceState = "checking" | "ready" | "unavailable" | "offline" | "invalid"
type Transport = (path: string, init: RequestInit) => Promise<Response>
async function exactJSON(response: Response): Promise<Record<string, unknown>> {
  if (!response.headers.get("content-type")?.toLowerCase().startsWith("application/json")) throw new Error("media")
  const reader = response.body?.getReader()
  if (!reader) throw new Error("body")
  const chunks: Uint8Array[] = []
  let length = 0
  try {
    while (true) {
      const item = await reader.read()
      if (item.done) break
      length += item.value.length
      if (length > 1024) throw new Error("size")
      chunks.push(item.value)
    }
  } finally { await reader.cancel().catch(() => {}); reader.releaseLock() }
  const raw = new Uint8Array(length)
  let offset = 0
  for (const chunk of chunks) { raw.set(chunk, offset); offset += chunk.length }
  const obj: unknown = JSON.parse(new TextDecoder("utf-8", {fatal:true}).decode(raw))
  if (!obj || typeof obj !== "object" || Array.isArray(obj)) throw new Error("shape")
  return obj as Record<string, unknown>
}
const matches = (actual: Record<string, unknown>, expected: Record<string, unknown>) =>
  Object.keys(actual).length === Object.keys(expected).length &&
  Object.entries(expected).every(([key,value]) => Object.prototype.hasOwnProperty.call(actual,key) && actual[key] === value)
export async function probeService(transport: Transport, signal: AbortSignal): Promise<ServiceState> {
  const init: RequestInit = {method:"GET",credentials:"omit",cache:"no-store",redirect:"error",signal}
  let live:Response, ready:Response
  try {
    [live,ready]=await Promise.all([transport("/health/live",init),transport("/health/ready",init)])
  } catch { return "offline" }
  try {
    if (live.status !== 200 || !matches(await exactJSON(live),{service:"supervoid-engine-backend",version:"0.1.5",mode:"read-only",execution_authorized:false})) return "invalid"
    const data=await exactJSON(ready)
    if (ready.status===200 && matches(data,{ready:true,authentication:"locked",execution_authorized:false})) return "ready"
    if (ready.status===503 && matches(data,{ready:false,authentication:"unavailable",execution_authorized:false})) return "unavailable"
    return "invalid"
  } catch { return "invalid" }
}
