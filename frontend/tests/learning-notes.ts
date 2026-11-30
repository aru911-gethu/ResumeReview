import { NOTE_TYPES, noteBody, noteTypeLabel, type NoteCitation } from "../src/lib/learning-notes"
const same = (actual: unknown, expected: unknown) => { if (JSON.stringify(actual) !== JSON.stringify(expected)) throw Error(`expected ${JSON.stringify(expected)}, got ${JSON.stringify(actual)}`) }
const text = "  a correction $& café\n"
same(noteBody(text, "note", "", "private", null), { text, note_type: "note", publication: "private" })
same(noteBody(text, "glossary", "  term  ", "public", null), { text, note_type: "glossary", publication: "public", title: "term" })
const citation: NoteCitation = { source: "code", source_id: "exact-source", sha256: "immutable-hash", session_version: 3, start: 2, end: 4, quote: "return call()" }
same(noteBody(text, "bookmark", "", "private", citation).citation, citation)
same(NOTE_TYPES.length, 6)
same(noteTypeLabel("pinned_summary"), "Pinned summary")
same(noteTypeLabel(undefined), "Note")
console.log("learning note body: 6 executable cases passed")
