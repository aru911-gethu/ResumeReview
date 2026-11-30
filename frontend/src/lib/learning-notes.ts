export const NOTE_TYPES = [
  { value: "note", label: "Note" },
  { value: "bookmark", label: "Bookmark" },
  { value: "glossary", label: "Glossary" },
  { value: "question", label: "Question" },
  { value: "correction", label: "Correction" },
  { value: "pinned_summary", label: "Pinned summary" },
] as const

export type NoteType = typeof NOTE_TYPES[number]["value"]
export interface NoteCitation {
  source: "transcript" | "code"
  source_id: string
  sha256: string
  session_version: number
  start: number
  end: number
  quote: string
}

export function noteTypeLabel(value: unknown): string {
  return NOTE_TYPES.find((t) => t.value === value)?.label ?? "Note"
}

export function noteBody(text: string, noteType: NoteType, title: string, publication: "private" | "public", citation: NoteCitation | null) {
  return {
    text, note_type: noteType, publication,
    ...(title.trim() ? { title: title.trim() } : {}),
    ...(citation ? { citation } : {}),
  }
}
