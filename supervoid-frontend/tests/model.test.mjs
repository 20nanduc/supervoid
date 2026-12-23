import assert from 'node:assert/strict'
import test from 'node:test'
import { initialProjects, filterProjects, createPreviewProject } from '../src/supervoid/model.ts'
import catalogue from '../src/supervoid/catalogue.ts'

test('fixture seeds are explicitly local', () => {
  assert.equal(initialProjects.length, 2)
  assert.ok(initialProjects.every(p => p.origin === 'fixture' && p.id.startsWith('fixture-')))
})
test('search by name, literal text, id and empty query', () => {
  assert.equal(filterProjects(initialProjects, ' REVIEW ').length, 1)
  assert.equal(filterProjects(initialProjects, 'fixture-002').length, 1)
  assert.equal(filterProjects(initialProjects, '.*').length, 0)
  assert.equal(filterProjects(initialProjects, '').length, 2)
})
test('create normalizes and does not modify prior list', () => {
  const p = createPreviewProject(initialProjects, '  Cafe\u0301 ', '  test  ')
  assert.deepEqual(p, {id:'preview-001', name:'Café', description:'test', origin:'preview'})
  assert.equal(initialProjects.length, 2)
  assert.equal(createPreviewProject([...initialProjects, p], 'Second', '').id, 'preview-002')
})
test('validation rejects empty, oversized or control text', () => {
  for (const name of ['', ' ', 'x'.repeat(121), 'a\n', 'a\u202e', 'a\u0000']) {
    assert.throws(() => createPreviewProject(initialProjects, name, ''))
  }
  assert.throws(() => createPreviewProject(initialProjects, 'Test', 'x'.repeat(2001)))
  assert.throws(() => createPreviewProject(initialProjects, 'Test', '\u202e'))
  assert.equal(createPreviewProject(initialProjects, 'Test', 'a\nb\tc').description, 'a\nb\tc')
})
test('literal user text is not interpreted', () => {
  const p = createPreviewProject([], '<script>alert(1)</script>', 'literal')
  assert.equal(p.name, '<script>alert(1)</script>')
})
test('bounded preview size', () => {
  assert.throws(() => createPreviewProject(Array.from({length:100}, (_,i)=>({...initialProjects[0], id:'fixture-'+i})), 'X', ''))
})
test('unpublished inventory and no install authority', () => {
  assert.equal(catalogue.packages.items.length, 5)
  assert.equal(catalogue.packages.registry_deployed, false)
  for (const p of catalogue.packages.items) {
    assert.equal(p.availability, 'not-published')
    assert.equal(p.download_url, null)
    assert.equal(p.installation_authorized, false)
    assert.match(p.sha256, /^[a-f0-9]{64}$/)
  }
})
test('knowledge and status preserve all holds', () => {
  assert.equal(catalogue.knowledge.items.length, 1)
  const obj = catalogue.knowledge.items[0]
  assert.equal(obj.applicability, 'undetermined')
  assert.equal(obj.official_support, false)
  assert.equal(obj.execution_authorized, false)
  assert.equal(catalogue.status.actual_security_verdict, null)
  assert.equal(catalogue.status.execution_authorized, false)
  assert.equal(catalogue.status.publication_authorized, false)
  assert.deepEqual(catalogue.status.holds, ['P05B2B','RT-P02-001','P05C','P06'])
})
test('guide catalogue has no runnable illustrative domain', () => {
  assert.equal(catalogue.guides.length, 5)
  assert.ok(catalogue.guides.every(g => g.revision === 1 && !g.paragraphs.join(' ').includes('https://')))
})
