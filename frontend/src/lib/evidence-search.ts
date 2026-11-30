import { arr, obj, recordStatus, str } from "./workspace"

export interface SearchEvidence {
  id: string
  data: Record<string, unknown>
}

export function filterEvidence<T extends SearchEvidence>(records: T[], query: string, status: string): T[] {
  const terms = query.trim().toLocaleLowerCase().split(/\s+/).filter(Boolean)
  return records.filter((record) => {
    const data = record.data
    if (status && recordStatus(data) !== status) return false
    const fact = obj(data.fact)
    const fields = [fact.title, fact.official_title, fact.period, fact.contribution, fact.mechanism, fact.outcome,
      fact.metric_context, ...arr(fact.skill_ids), data.status, data.publication]
    const searchable = fields.map((v) => str(v)).join(" ").toLocaleLowerCase()
    return terms.every((term) => searchable.includes(term))
  })
}
