import { useId, useState } from "react"
import { str, ws, WsError, type WsRecord } from "@/lib/workspace"
import { Btn, Notice } from "@/components/workspace/ui"

// UC-13 S4.1: values are skill registry IDs. Older records may hold free text, which reads as typed.
export function skillName(skills: WsRecord[] | undefined, value: string): string {
  return str(skills?.find((s) => s.id === value)?.data.name) || value
}

export function SkillPicker({ id, describedBy, skills, value, onChange, onAdded, limit }: {
  id: string
  describedBy?: string
  skills: WsRecord[]
  value: string[]
  onChange: (next: string[]) => void
  onAdded: () => void
  limit?: number
}) {
  const listId = useId()
  const [name, setName] = useState("")
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<WsError | null>(null)
  const full = limit !== undefined && value.length >= limit

  async function add() {
    if (busy || full || !name.trim()) return
    setBusy(true)
    setError(null)
    try {
      const skill = await ws.post<WsRecord>("/skills", { name: name.trim() })
      if (!value.includes(skill.id)) onChange([...value, skill.id])
      setName("")
      onAdded()
    } catch (err) {
      setError(err instanceof WsError ? err : new WsError(String(err), 0, null))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div>
      {value.length > 0 && (
        <div className="ws-row">
          {value.map((v) => (
            <span key={v} className="ws-row">
              <span className="ws-tag ws-tag--muted">{skillName(skills, v)}</span>
              <Btn variant="ghost" disabled={busy} onClick={() => onChange(value.filter((x) => x !== v))} aria-label={`Remove skill ${skillName(skills, v)}`}>Remove</Btn>
            </span>
          ))}
        </div>
      )}
      <div className="ws-row">
        <input id={id} aria-describedby={describedBy} className="ws-input ws-input--inline" list={listId} value={name} disabled={full}
          onChange={(e) => setName(e.target.value)}
          onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); void add() } }} />
        <datalist id={listId}>
          {skills.filter((s) => !s.data.merged_into).map((s) => <option key={s.id} value={str(s.data.name)} />)}
        </datalist>
        <Btn variant="quiet" disabled={busy || full || !name.trim()} onClick={() => void add()}>{busy ? "Adding…" : "Add skill"}</Btn>
      </div>
      {error && <Notice tone="error" title="Skill not added">{error.message}{error.status ? ` (HTTP ${error.status})` : ""}</Notice>}
    </div>
  )
}
