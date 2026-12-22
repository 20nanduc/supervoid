import type { PreviewProject } from './model'

export type WorkspacePage = 'projects' | 'create' | 'packages' | 'knowledge' | 'docs'
export type ProjectPage = 'overview' | 'integration' | 'assessments' | 'reports'
export type WorkspaceView =
  | Readonly<{ scope: 'workspace'; page: WorkspacePage }>
  | Readonly<{ scope: 'project'; projectId: string; page: ProjectPage }>

export function workspaceView(page: WorkspacePage = 'projects'): WorkspaceView {
  return { scope: 'workspace', page }
}

export function activeProject(view: WorkspaceView, projects: readonly PreviewProject[]): PreviewProject | undefined {
  if (view.scope !== 'project') return undefined
  return projects.find(project => project.id === view.projectId)
}

// A switch is atomic: set the selected ID and reset the project section.
export function openProjectView(projects: readonly PreviewProject[], id: string): WorkspaceView {
  return projects.some(project => project.id === id)
    ? { scope: 'project', projectId: id, page: 'overview' }
    : workspaceView()
}

export function navigateProjectView(view: WorkspaceView, projects: readonly PreviewProject[], page: ProjectPage): WorkspaceView {
  const project = activeProject(view, projects)
  return project ? { scope: 'project', projectId: project.id, page } : workspaceView()
}

/** Sidebar density is presentation state, independent of project identity. */
export type WorkspaceSession = Readonly<{ view: WorkspaceView; sidebarCollapsed: boolean }>

export function startWorkspaceSession(): WorkspaceSession {
  return { view: workspaceView(), sidebarCollapsed: false }
}

export function withWorkspaceView(session: WorkspaceSession, view: WorkspaceView): WorkspaceSession {
  return { ...session, view }
}

export function toggleSidebar(session: WorkspaceSession): WorkspaceSession {
  // No dashboard to collapse on welcome/creation/resource pages.
  if (session.view.scope !== 'project') return session
  return { ...session, sidebarCollapsed: !session.sidebarCollapsed }
}
