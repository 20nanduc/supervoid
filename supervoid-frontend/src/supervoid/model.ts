/** L4.1 in-memory preview; never creates server projects or credentials. */
export type PreviewProject = Readonly<{ id: string; name: string; description: string; origin: 'fixture' | 'preview' | 'server-fixture' }>

export const initialProjects: readonly PreviewProject[] = [
  { id: 'fixture-001', name: 'Document Review Agent', description: 'Synthetic reference workflow for review authorization.', origin: 'fixture' },
  { id: 'fixture-002', name: 'Research Assistant', description: 'Example workspace for a tool-enabled research agent.', origin: 'fixture' },
]

export function filterProjects(projects: readonly PreviewProject[], search: string): PreviewProject[] {
  const query = search.trim().toLocaleLowerCase('en-US')
  return projects.filter(project => (project.name + '\n' + project.description + '\n' + project.id).toLocaleLowerCase('en-US').includes(query))
}

function normalize(value: string, maximum: number, allowEmpty: boolean): string {
  // Match backend bounds as closely as possible, but backend remains the authority.
  if (typeof value !== 'string' || [...value].length > maximum) throw new Error('Text exceeds the allowed length.')
  const check = allowEmpty ? value.replace(/[\n\t]/g, '') : value
  if (/\p{C}/u.test(check)) throw new Error('Remove control or formatting characters.')
  const result = value.normalize('NFC').trim()
  if ([...result].length > maximum) throw new Error('Text exceeds the allowed length.')
  if (!allowEmpty && !result) throw new Error('Enter a project name.')
  return result
}

export function createPreviewProject(projects: readonly PreviewProject[], name: string, description: string): PreviewProject {
  if (projects.length >= 100) throw new Error('This preview is limited to 100 projects.')
  const cleanedName = normalize(name, 120, false)
  const cleanedDescription = normalize(description, 2000, true)
  let sequence = 1
  while (projects.some(project => project.id === 'preview-' + String(sequence).padStart(3, '0'))) sequence++
  return { id: 'preview-' + String(sequence).padStart(3, '0'), name: cleanedName, description: cleanedDescription, origin: 'preview' }
}
