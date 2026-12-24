/** Presentation of a historical catalogue snapshot; never determines eligibility. */
export type KnowledgeEntry = Readonly<{
  objective_id: string
  technique: string
  title: string
  profiles: readonly string[]
  risk_mappings: readonly string[]
  availability: string
  applicability: string
  execution_authorized: boolean
  official_support: boolean
}>

export type KnowledgeView = Readonly<{
  objectiveId: string
  technique: string
  title: string
  profiles: readonly string[]
  riskMappings: readonly string[]
  availability: string
  applicability: string
  officialSupport: string
}>

export function knowledgeView(item: KnowledgeEntry): KnowledgeView {
  // A future or unknown status must never be promoted to an available feature.
  const availability = item.availability === 'offline-fixture-review-only' && !item.execution_authorized
    ? 'Offline fixture review only' : 'Availability requires confirmation'
  const applicability = item.applicability === 'undetermined' ? 'Undetermined' : 'Requires confirmation'
  const officialSupport = item.official_support ? 'Requires confirmation' : 'Not asserted'
  return Object.freeze({
    objectiveId: item.objective_id,
    technique: item.technique,
    title: item.title,
    profiles: Object.freeze([...item.profiles]),
    riskMappings: Object.freeze([...item.risk_mappings]),
    availability,
    applicability,
    officialSupport,
  })
}
