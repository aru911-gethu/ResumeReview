import { useState } from "react"
import { useResource } from "@/hooks/useResource"
import { sliceLines } from "@/lib/source"
import type { WsRecord } from "@/lib/workspace"
import { SkillPicker } from "@/components/workspace/SkillPicker"
import { SourceView, type SpanRef } from "@/components/workspace/SourceView"
import { Btn } from "@/components/workspace/ui"
import { asKind, type RequirementKind } from "@/lib/requirements"

export interface Requirement {
  text: string
  quote?: string
  kind?: RequirementKind
  skill_ids?: string[]
}

const KIND_OPTIONS: { value: RequirementKind; label: string }[] = [
  { value: "must", label: "Must have" },
  { value: "nice", label: "Nice to have" },
  { value: "other", label: "Other" },
]

export function RequirementsEditor({ jd, value, onChange }: { jd: string; value: Requirement[]; onChange: (next: Requirement[]) => void }) {
  const [span, setSpan] = useState<SpanRef | null>(null)
  const skills = useResource<WsRecord[]>("/skills")
  const selected = span ? sliceLines(jd, span.start, span.end) : ""

  const update = (i: number, patch: Partial<Requirement>) => onChange(value.map((r, j) => (j === i ? { ...r, ...patch } : r)))

  return (
    <div className="ws-req-editor">
      {jd.trim() ? (
        <>
          <p className="ws-hint">Enter start and end line numbers or select text with the mouse, then add the cited JD span as a requirement. The quote is copied exactly; you may reword the requirement text.</p>
          <SourceView text={jd} label="Job description" highlight={span ?? undefined} onSelectRange={setSpan} />
          <div className="ws-row">
            <Btn variant="quiet" disabled={!selected.trim()} onClick={() => { onChange([...value, { text: selected.trim(), quote: selected }]); setSpan(null) }}>
              {span ? `Add lines ${span.start}–${span.end} as requirement` : "Select JD lines to add"}
            </Btn>
            <Btn variant="ghost" onClick={() => onChange([...value, { text: "" }])}>Add blank requirement</Btn>
          </div>
        </>
      ) : (
        <Btn variant="ghost" onClick={() => onChange([...value, { text: "" }])}>Add requirement</Btn>
      )}
      {value.length > 0 && (
        <ol className="ws-req-list">
          {value.map((r, i) => (
            <li key={i} className="ws-req-item">
              <label className="ws-label" htmlFor={`req-${i}`}>Requirement {i + 1}</label>
              <textarea id={`req-${i}`} className="ws-input" rows={2} value={r.text} onChange={(e) => update(i, { text: e.target.value })} />
              <label className="ws-label" htmlFor={`req-kind-${i}`}>Kind</label>
              <select id={`req-kind-${i}`} className="ws-input" value={asKind(r.kind)} onChange={(e) => update(i, { kind: asKind(e.target.value) })}>
                {KIND_OPTIONS.map((k) => <option key={k.value} value={k.value}>{k.label}</option>)}
              </select>
              <label className="ws-label" htmlFor={`req-skills-${i}`}>Skills</label>
              <SkillPicker id={`req-skills-${i}`} skills={skills.data ?? []} value={r.skill_ids ?? []} onChange={(ids) => update(i, { skill_ids: ids })} onAdded={() => void skills.reload()} />
              {r.quote !== undefined && (
                <blockquote className="ws-quote">
                  <span className="ws-label">Quoted from JD</span>
                  {r.quote}
                </blockquote>
              )}
              <div className="ws-row">
                <Btn variant="ghost" disabled={i === 0} onClick={() => { const n = [...value]; [n[i - 1], n[i]] = [n[i], n[i - 1]]; onChange(n) }} aria-label={`Move requirement ${i + 1} up`}>Up</Btn>
                <Btn variant="ghost" disabled={i === value.length - 1} onClick={() => { const n = [...value]; [n[i + 1], n[i]] = [n[i], n[i + 1]]; onChange(n) }} aria-label={`Move requirement ${i + 1} down`}>Down</Btn>
                {r.quote !== undefined && <Btn variant="ghost" onClick={() => update(i, { quote: undefined })}>Drop quote</Btn>}
                <Btn variant="danger" onClick={() => onChange(value.filter((_, j) => j !== i))} aria-label={`Remove requirement ${i + 1}`}>Remove</Btn>
              </div>
            </li>
          ))}
        </ol>
      )}
    </div>
  )
}

export function cleanRequirements(value: Requirement[]): Requirement[] {
  return value
    .map((r) => {
      const base: Requirement = r.quote !== undefined && r.quote !== ""
        ? { text: r.text.trim(), quote: r.quote, kind: asKind(r.kind) }
        : { text: r.text.trim(), kind: asKind(r.kind) }
      return r.skill_ids?.length ? { ...base, skill_ids: r.skill_ids } : base
    })
    .filter((r) => r.text)
}
