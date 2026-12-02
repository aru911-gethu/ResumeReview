import { filterEvidence } from "../src/lib/evidence-search"
// UC-13 S4.1: `fact.skill_ids` holds skill registry IDs. The search matches the name the screen shows for an ID.
const KAFKA = "0123456789abcdef0123456789abcdef"
const UNKNOWN = "feedfacefeedfacefeedfacefeedface"
const skills = [{ id: KAFKA, data: { name: "Kafka streaming", aliases: ["event bus"] } }]
const records = [
  { id: "a", data: { status: "staged", fact: { title: "API rollout", skill_ids: [KAFKA] } } },
  { id: "b", data: { status: "staged", fact: { title: "Search", skill_ids: ["retry"] } } },
  { id: "c", data: { status: "staged", fact: { title: "Audit", skill_ids: [UNKNOWN] } } },
]
const ids = (query: string, known = skills) => filterEvidence(records, query, "", known).map((r) => r.id)
const same = (actual: unknown, expected: unknown) => { if (JSON.stringify(actual) !== JSON.stringify(expected)) throw Error(`expected ${JSON.stringify(expected)}, got ${JSON.stringify(actual)}`) }
same(ids("kafka"), ["a"])                      // found by the skill's name
same(ids("STREAMING rollout"), ["a"])          // every term, across the name and the other fields
same(ids("0123456789abcdef"), [])              // not by the ID once the name is known
same(ids("retry"), ["b"])                      // older free text is still found as typed
same(ids("event bus"), [])                     // no alias inference
same(ids("feedface"), ["c"])                   // an ID the registry does not hold is shown, and found, as stored
same(ids("kafka", []), [])                     // registry not loaded: nothing is guessed
same(filterEvidence(records, "retry", "").map((r) => r.id), ["b"])   // the skill list is optional
console.log("evidence search by skill name: 8 executable cases passed")
