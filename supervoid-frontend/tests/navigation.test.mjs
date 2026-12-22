import assert from 'node:assert/strict'
import test from 'node:test'
import { initialProjects, createPreviewProject } from '../src/supervoid/model.ts'
import { workspaceView, activeProject, openProjectView, navigateProjectView } from '../src/supervoid/navigation.ts'

test('workspace pages carry no selected project', () => {
  for (const page of ['projects', 'create', 'packages', 'knowledge', 'docs']) {
    const view = workspaceView(page)
    assert.deepEqual(view, {scope:'workspace', page})
    assert.equal(activeProject(view, initialProjects), undefined)
  }
})
test('open and switch are ID-bound and reset to overview', () => {
  const first = openProjectView(initialProjects, 'fixture-001')
  const section = navigateProjectView(first, initialProjects, 'reports')
  assert.equal(section.page, 'reports')
  assert.equal(activeProject(section, initialProjects).id, 'fixture-001')
  const second = openProjectView(initialProjects, 'fixture-002')
  assert.deepEqual(second, {scope:'project', projectId:'fixture-002', page:'overview'})
  assert.equal(activeProject(second, initialProjects).name, 'Research Assistant')
  assert.equal(section.projectId, 'fixture-001')
})
test('missing and stale IDs never resolve as a different project', () => {
  assert.deepEqual(openProjectView(initialProjects, 'absent'), workspaceView())
  const first = openProjectView(initialProjects, 'fixture-001')
  assert.equal(activeProject(first, initialProjects.slice(1)), undefined)
  assert.deepEqual(navigateProjectView(first, initialProjects.slice(1), 'reports'), workspaceView())
})
test('project view navigation is unavailable in the library', () => {
  assert.deepEqual(navigateProjectView(workspaceView(), initialProjects, 'reports'), workspaceView())
})
test('newly created local draft opens its own overview', () => {
  const draft = createPreviewProject(initialProjects, 'My agent', 'Local only')
  const projects = [...initialProjects, draft]
  const view = openProjectView(projects, draft.id)
  assert.equal(activeProject(view, projects), draft)
  assert.equal(view.page, 'overview')
})
test('same display name does not merge distinct project identities', () => {
  const duplicate = createPreviewProject(initialProjects, initialProjects[0].name, '')
  const projects = [...initialProjects, duplicate]
  const view = openProjectView(projects, duplicate.id)
  assert.equal(activeProject(view, projects).id, duplicate.id)
  assert.notEqual(activeProject(view, projects).id, initialProjects[0].id)
})

test('session opens in the welcome workspace, without a project', async () => {
  const { startWorkspaceSession } = await import('../src/supervoid/navigation.ts')
  const session = startWorkspaceSession()
  assert.deepEqual(session.view, workspaceView())
  assert.equal(session.sidebarCollapsed, false)
})
test('sidebar collapse is independent of active project identity and section', async () => {
  const { startWorkspaceSession, withWorkspaceView, toggleSidebar } = await import('../src/supervoid/navigation.ts')
  const active = navigateProjectView(openProjectView(initialProjects, 'fixture-001'), initialProjects, 'reports')
  const session = withWorkspaceView(startWorkspaceSession(), active)
  const compact = toggleSidebar(session)
  assert.equal(compact.sidebarCollapsed, true)
  assert.deepEqual(compact.view, session.view)
  assert.equal(activeProject(compact.view, initialProjects).id, 'fixture-001')
  assert.equal(toggleSidebar(compact).sidebarCollapsed, false)
  assert.equal(session.sidebarCollapsed, false)
})
test('density preference survives project switches; welcome never has a sidebar action', async () => {
  const { startWorkspaceSession, withWorkspaceView, toggleSidebar } = await import('../src/supervoid/navigation.ts')
  const compact = toggleSidebar(withWorkspaceView(startWorkspaceSession(), openProjectView(initialProjects, 'fixture-001')))
  const other = withWorkspaceView(compact, openProjectView(initialProjects, 'fixture-002'))
  assert.equal(other.sidebarCollapsed, true)
  assert.equal(other.view.page, 'overview')
  assert.equal(activeProject(other.view, initialProjects).id, 'fixture-002')
  const welcome = withWorkspaceView(other, workspaceView())
  assert.equal(activeProject(welcome.view, initialProjects), undefined)
  assert.equal(toggleSidebar(welcome), welcome)
})
