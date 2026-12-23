import type { PreviewProject } from "./model.ts"
import { PortalError, createPortalClient } from "./portal-client.ts"
import type { PortalProject, CreateProject } from "./portal-client.ts"

export type PortalClient = ReturnType<typeof createPortalClient>
export function serverProject(project: PortalProject): PreviewProject {
  return Object.freeze({id:project.project_id, name:project.name, description:project.description, origin:"server-fixture"})
}
export async function loadProjects(client: Pick<PortalClient,"list">, signal?: AbortSignal): Promise<readonly PreviewProject[]> {
  const items: PreviewProject[] = []
  let cursor: string | null = null
  const seen = new Set<string>()
  for (let page=0; page<40; page++) {
    if (signal?.aborted) throw new PortalError("cancelled")
    const result = await client.list(25,cursor,signal)
    if (signal?.aborted) throw new PortalError("cancelled")
    for (const item of result.items) {
      if (seen.has(item.project_id) || items.length>=1000) throw new PortalError("invalid-response")
      seen.add(item.project_id); items.push(serverProject(item))
    }
    if (result.next_after===null) return Object.freeze(items)
    if (result.next_after===cursor) throw new PortalError("invalid-response")
    cursor=result.next_after
  }
  throw new PortalError("invalid-response")
}
export function pendingCommand(existing: CreateProject | null, name: string, description: string, newId: ()=>string): CreateProject {
  if (existing) {
    if (existing.name!==name || existing.description!==description) throw new PortalError("conflict")
    return existing
  }
  return Object.freeze({request_id:newId(),name,description})
}
export function upsertProject(items: readonly PreviewProject[], project: PortalProject): readonly PreviewProject[] {
  return Object.freeze([...items.filter(item=>item.id!==project.project_id),serverProject(project)].sort((a,b)=>a.id.localeCompare(b.id)))
}
export function publicError(error: unknown): string {
  if (!(error instanceof PortalError)) return "The local service is unavailable. Try again."
  switch(error.code) {
    case "authentication-required": return "Your local test session has expired. Reconnect."
    case "forbidden": return "This account has no permission for that action."
    case "not-found": return "This project is unavailable."
    case "conflict": return "The request conflicts with an existing project. Return to the project list before proceeding."
    case "invalid-input": return "Check the project name and description."
    case "invalid-response": return "Unexpected backend response. No data was accepted."
    case "cancelled": return "Request cancelled."
    default: return "The local service is unavailable. Try again."
  }
}
