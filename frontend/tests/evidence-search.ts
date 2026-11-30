import { filterEvidence } from "../src/lib/evidence-search"
const records = [
  { id: "a", data: { status: "staged", publication: "private", fact: { title: "API rollout", skill_ids: ["retry"] } } },
  { id: "b", data: { status: "approved", publication: "public", fact: { title: "Search", outcome: "Coverage", skill_ids: ["search"] } } },
  { id: "c", data: { status: "revoked", fact: { title: "Résumé", contribution: "co-led" } } },
]
const ids = (query: string, status = "") => filterEvidence(records, query, status).map((r) => r.id)
const same = (actual: unknown, expected: unknown) => { if (JSON.stringify(actual) !== JSON.stringify(expected)) throw Error(`expected ${JSON.stringify(expected)}, got ${JSON.stringify(actual)}`) }
same(ids(""), ["a", "b", "c"])
same(ids("API Retry"), ["a"])
same(ids("coverage", "approved"), ["b"])
same(ids("coverage", "staged"), [])
same(ids("RÉSUMÉ"), ["c"])
same(ids("unknown"), [])
same(ids("CO-LED"), ["c"])
console.log("evidence search: 7 executable cases passed")
