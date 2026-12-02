import { arr, obj, recordStatus, str } from "./workspace"

export interface SearchEvidence {
  id: string
  data: Record<string, unknown>
}

export interface SearchSkill {
  id: string
  data: Record<string, unknown>
}

// UC-13 S4.1: `fact.skill_ids` holds skill registry IDs. A fact is found by what the screen shows for each value:
// the skill's name when the registry holds the ID, else the stored value as typed.
export function filterEvidence<T extends SearchEvidence>(records: T[], query: string, status: string, skills: SearchSkill[] = []): T[] {
  const terms = query.trim().toLocaleLowerCase().split(/\s+/).filter(Boolean)
  return records.filter((record) => {
    const data = record.data
    if (status && recordStatus(data) !== status) return false
    const fact = obj(data.fact)
    const fields = [fact.title, fact.official_title, fact.period, fact.contribution, fact.mechanism, fact.outcome,
      fact.metric_context, ...arr(fact.skill_ids).map((v) => str(skills.find((k) => k.id === v)?.data.name) || v), data.status, data.publication]
    const searchable = fields.map((v) => str(v)).join(" ").toLocaleLowerCase()
    return terms.every((term) => searchable.includes(term))
  })
}
