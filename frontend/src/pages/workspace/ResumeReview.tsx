// Resume Studio review (P0, 2026-12-01): the Vercel-style line review on a workspace draft.
// Left: one card per résumé line with your original, stored and AI versions, "edit myself",
// "ask AI for another version" and the JD question. Right: the live page in the PDF template.
// Picking a version is your approval of that wording (decision D-12); the gate still checks numbers.
import { useEffect, useMemo, useRef, useState } from "react"
import { useResource } from "@/hooks/useResource"
import { useUnsaved } from "@/hooks/useUnsaved"
import { href } from "@/hooks/useHashRoute"
import { arr, obj, reasonText, str, when, ws, WsError, type WsRecord } from "@/lib/workspace"
import { Btn, ErrorNotice, Loading, Notice, StatusTag } from "@/components/workspace/ui"
import { sectionsOf, type Alternative, type Section } from "@/pages/workspace/ResumeStudioPage"

type Rec = WsRecord<Record<string, unknown>>
interface Choice { text: string; decision: string | null; fact_ids: string[] }
interface AltX extends Alternative { why: string; question: string; fact_ids: string[]; critic: { passed: boolean; reasons: string[] } | null }

function altsOf(raw: unknown): AltX[] {
  return arr(raw).map(obj).filter((a) => str(a.text)).map((a) => ({
    id: str(a.id), text: str(a.text), score: typeof a.score === "number" ? a.score : null, origin: str(a.origin),
    needs_input: a.needs_input === true, why: str(a.why), question: str(a.question), fact_ids: arr(a.fact_ids).map(String),
    serves: arr(a.serves).map(Number).filter(Number.isInteger),
    critic: a.critic && typeof a.critic === "object" ? { passed: obj(a.critic).passed === true, reasons: arr(obj(a.critic).reasons).map(String) } : null,
  }))
}

function kindOf(raw: Record<string, unknown>, s: Section, index: number): "line" | "fixed" {
  const k = str(raw.kind)
  if (k) return k === "line" ? "line" : "fixed"
  const t = s.original_text.trim()
  return index > 0 && !t.includes("\n") && t.length > 40 ? "line" : "fixed"
}

const ORIGIN: Record<string, string> = { legacy_recommended: "Recommended", legacy_alternative: "Alternative", ai: "AI version", ai_answer: "From your answer" }
const strip = (t: string) => t.replace(/\*\*/g, "").replace(/^\s*[-•]\s+/, "")

function Option({ label, note, text, selected, onClick }: { label: string; note?: string; text: string; selected: boolean; onClick: () => void }) {
  return (
    <button type="button" className={`rv-opt${selected ? " rv-opt--on" : ""}`} aria-pressed={selected} onClick={onClick}>
      <span className="rv-opt-head"><span className="rv-opt-label">{label}</span>{note && <span className="rv-opt-note">{note}</span>}</span>
      <span className="rv-opt-text">{strip(text)}</span>
    </button>
  )
}

export function ResumeReview({ id }: { id: string }) {
  const rec = useResource<Rec>(`/resumes/${encodeURIComponent(id)}`)
  const [choices, setChoices] = useState<Record<string, Choice>>({})
  const [editing, setEditing] = useState<Record<string, boolean>>({})
  const [answers, setAnswers] = useState<Record<string, string>>({})
  const [busy, setBusy] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [note, setNote] = useState<string | null>(null)
  const [preview, setPreview] = useState("")
  const [onlyChanged, setOnlyChanged] = useState(false)
  const [confirmLinks, setConfirmLinks] = useState<Record<string, boolean>>({})
  const evidence = useResource<Rec[]>("/evidence")
  const [tailorState, setTailorState] = useState<{ replayed: boolean; fitBasis: string } | null>(null)

  const data = rec.data?.data
  const roleId = str(obj(data?.opportunity).id)
  const role = useResource<Rec>(roleId ? `/opportunities/${encodeURIComponent(roleId)}` : null)
  const requirementText = (index: number) =>
    str(obj(arr(role.data?.data.requirements).map(obj).find((q) => Number(q.index) === index)).text, `requirement ${index + 1}`)
  const raw = useMemo(() => arr(data?.sections).map(obj), [data])
  const sections = useMemo(() => (data ? sectionsOf(data) : []), [data])
  const server = useMemo(() => Object.fromEntries(sections.map((s) => [s.id, { text: s.selected_text, decision: s.decision, fact_ids: s.fact_ids }])), [sections])
  const current = (s: Section): Choice => choices[s.id] ?? server[s.id]
  const dirtyIds = sections.filter((s) => confirmLinks[s.id] || (choices[s.id] && (choices[s.id].text !== server[s.id].text || choices[s.id].decision !== server[s.id].decision))).map((s) => s.id)
  const dirty = dirtyIds.length > 0
  useUnsaved(dirty)

  // Live page: the PDF template's HTML for your current choices (debounced).
  const docKey = JSON.stringify(sections.map((s) => [s.id, s.heading, current(s).text]))
  const timer = useRef<number | undefined>(undefined)
  useEffect(() => {
    if (!sections.length) return
    window.clearTimeout(timer.current)
    timer.current = window.setTimeout(async () => {
      try {
        const res = await fetch("/api/workspace/preview-html", {
          method: "POST", credentials: "same-origin", mode: "same-origin",
          headers: { "Content-Type": "application/json", "X-Forge-Request": "same-origin" },
          body: JSON.stringify({ sections: sections.map((s) => ({ id: s.id, heading: s.heading, selected_text: current(s).text })) }),
        })
        if (res.ok) setPreview(await res.text())
      } catch { /* keep the last preview */ }
    }, 350)
    return () => window.clearTimeout(timer.current)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [docKey])

  if (rec.loading && !rec.data) return <Loading what="the draft" />
  if (rec.error && !rec.data) return <ErrorNotice error={rec.error} what="this draft" onRetry={() => void rec.reload()} />
  if (!rec.data || !data) return null
  const r = rec.data
  const gate = obj(data.gate)
  const reasons = arr(gate.reasons).map(obj)
  const unconfirmed = arr(gate.unconfirmed_fact_ids).length
  // Lines the server linked to facts by word overlap; the owner confirms or changes the link.
  const autoLinked = new Map(arr(data.review_notes).map(obj).filter((n) => str(n.code) === "auto_linked_fact")
    .map((n) => [str(n.section_id), arr(n.fact_ids).map(String)]))
  const factTitle = (factId: string) => {
    const f = (evidence.data ?? []).find((e) => e.id === factId)
    return str(obj(obj(f?.data).fact).title, factId)
  }
  const lines = sections.map((s, i) => ({ s, raw: raw[i] ?? {}, kind: kindOf(raw[i] ?? {}, s, i) }))
  const reviewable = lines.filter((l) => l.kind === "line")
  const changed = reviewable.filter((l) => current(l.s).text !== l.s.original_text).length
  // Lines nobody has decided yet (hand-pasted or migrated drafts); drafts from a master start as "keep".
  const undecidedIds = sections.filter((s) => current(s).decision === null).map((s) => s.id)
  const pick = (s: Section, text: string, fact_ids: string[] = []) =>
    setChoices((p) => ({ ...p, [s.id]: { text, fact_ids, decision: text === s.original_text ? "keep" : s.alternatives.some((a) => a.text === text) ? "accept" : "edit" } }))

  async function save() {
    setBusy("save"); setError(null); setNote(null)
    try {
      const body = { sections: sections.map((s) => {
        const c = current(s)
        const decision = c.decision ?? "defer"          // an untouched, undecided line stays undecided
        const unchanged = decision === "keep" || decision === "reject" || decision === "defer"
        const confirm_fact_link = confirmLinks[s.id] === true
        return { id: s.id, heading: s.heading, original_text: s.original_text, selected_text: unchanged ? s.original_text : c.text, fact_ids: c.fact_ids, decision, confirm_fact_link }
      }) }
      const next = await ws.patch<Rec>(`/resumes/${encodeURIComponent(id)}`, body, r.revision)
      rec.replace(next)
      setChoices({})
      setConfirmLinks({})
      setNote("Saved. Your picks are approved wording; anything still blocking release is listed above.")
    } catch (e) {
      const err = e instanceof WsError ? e : new WsError(String(e), 0, null)
      setError(err.isConflict ? "This draft changed in another tab. Reload to see it (your unsaved picks will be lost)." : err.message)
    } finally { setBusy(null) }
  }

  async function ai(path: string, body: unknown, key: string, done: (out: Record<string, unknown>) => void) {
    setBusy(key); setError(null); setNote(null)
    try {
      const out = await ws.post<Record<string, unknown>>(path, body)
      rec.replace(obj(out.resume) as unknown as Rec)
      done(out)
    } catch (e) {
      const err = e instanceof WsError ? e : new WsError(String(e), 0, null)
      setError(err.status === 403 ? `AI is off for this: ${err.message}. Switch it on in Settings → AI use.` : err.message)
    } finally { setBusy(null) }
  }

  const tailorAll = (force = false) => ai(`/resumes/${encodeURIComponent(id)}/tailor`, force ? { force: true } : {}, "tailor", (out) => {
    setTailorState({ replayed: out.replayed === true, fitBasis: str(out.fit_basis, "none") })
    if (out.replayed === true) return
    setNote(Number(out.proposed) > 0 ? `AI proposed ${String(out.proposed)} line${out.proposed === 1 ? "" : "s"}. Nothing is selected for you — pick what you like.` : "AI found no lines worth changing for this job.")
  })

  const askMore = (s: Section, mode: "more" | "answer") =>
    ai(`/resumes/${encodeURIComponent(id)}/sections/${encodeURIComponent(s.id)}/suggest`,
      mode === "answer" ? { mode, answer: answers[s.id] ?? "", current_text: current(s).text } : { mode, current_text: current(s).text },
      s.id, (out) => {
        const v = arr(out.versions).map(String)
        if (!v.length) return setNote("No new version came back.")
        setNote(`${v.length} new version${v.length === 1 ? "" : "s"} added below. Nothing is selected for you.`)
        if (mode === "answer") setAnswers((p) => ({ ...p, [s.id]: "" }))
      })

  return (
    <div className="rv">
      <header className="rv-bar">
        <div className="rv-bar-main">
          <a className="rv-back" href={href("resumes")}>← All drafts</a>
          {roleId && <a className="rv-back" href={href("opportunities", roleId)}>Back to the job</a>}
          <h1 className="rv-title">{str(data.title, "Untitled draft")}</h1>
          <p className="rv-sub">{changed} of {reviewable.length} lines changed{dirty ? ` · ${dirtyIds.length} unsaved` : ""}{unconfirmed ? ` · uses ${unconfirmed} fact${unconfirmed === 1 ? "" : "s"} you haven't confirmed yet` : ""}</p>
        </div>
        <div className="rv-bar-actions">
          <Btn variant="quiet" disabled={!!busy} onClick={() => void tailorAll()}>{busy === "tailor" ? "AI is reading the job…" : "✦ Tailor with AI"}</Btn>
          {undecidedIds.length > 0 && (
            <Btn variant="ghost" disabled={!!busy} onClick={() => setChoices((p) => ({ ...p, ...Object.fromEntries(sections.filter((s) => undecidedIds.includes(s.id))
              .map((s) => [s.id, { text: s.original_text, decision: "keep", fact_ids: [] }])) }))}>
              Keep my original for the {undecidedIds.length} undecided line{undecidedIds.length === 1 ? "" : "s"}
            </Btn>
          )}
          <Btn disabled={!dirty || !!busy} onClick={() => void save()}>{busy === "save" ? "Saving…" : dirty ? `Save ${dirtyIds.length}` : "Saved"}</Btn>
          <a className="ws-btn ws-btn--ghost" href={href("resumes", r.id, "preview")}>Release PDF →</a>
        </div>
        <div className="rv-progress" aria-hidden="true"><span style={{ width: `${reviewable.length ? (changed / reviewable.length) * 100 : 0}%` }} /></div>
      </header>

      {arr(data.ai_runs).length > 0 && (
        <details className="rv-runs">
          <summary>What AI was sent ({arr(data.ai_runs).length} run{arr(data.ai_runs).length === 1 ? "" : "s"})</summary>
          <ul className="ws-plain">
            {arr(data.ai_runs).map(obj).reverse().map((run) => {
              const sent = arr(run.fact_ids_sent).map(String)
              return (
                <li key={str(run.id)}>
                  {when(str(run.at))} · {str(run.purpose)} · {sent.length} fact{sent.length === 1 ? "" : "s"}
                  {sent.length > 0 && <>: {sent.map(factTitle).join(", ")}</>}
                </li>
              )
            })}
          </ul>
          <p className="ws-hint">Only the facts listed were sent, never your salary. <a href={href("settings")}>Change what AI may use</a></p>
        </details>
      )}
      {error && <Notice tone="error" title="That didn't work" role="alert">{error}</Notice>}
      {note && <Notice tone="good" title="Done" role="status">{note}</Notice>}
      {tailorState?.replayed && (
        <Notice tone="info" title="Already tailored" role="status">
          Already tailored for this fit and these lines; nothing new was requested.{" "}
          <Btn variant="quiet" disabled={!!busy} onClick={() => void tailorAll(true)}>Run again</Btn>
        </Notice>
      )}
      {tailorState && tailorState.fitBasis === "none" && (
        <Notice tone="warn" title="Generic suggestions">
          These suggestions are generic. Fit has not been assessed for this job.{" "}
          {roleId && <a href={href("opportunities", roleId)}>Assess fit for this job</a>}
        </Notice>
      )}
      {gate.ready === false && reasons.length > 0 && !dirty && (
        <Notice tone="blocked" title={`${reasons.length} thing${reasons.length === 1 ? "" : "s"} block the PDF`}>
          Each one is shown on its line below.{reasons.some((x) => !str(x.section_id)) && <ul className="ws-plain">{reasons.filter((x) => !str(x.section_id)).map((x, i) => <li key={i}>{reasonText(x)}</li>)}</ul>}
        </Notice>
      )}

      <div className="rv-grid">
        <div className="rv-cards">
          <label className="ws-check rv-filter"><input type="checkbox" checked={onlyChanged} onChange={(e) => setOnlyChanged(e.target.checked)} /> Only lines with suggestions</label>
          {lines.map(({ s, raw: rs, kind }) => {
            if (kind === "fixed") {
              return onlyChanged ? null : (
                <div key={s.id} className="rv-fixed">
                  {s.heading && <span className="rv-fixed-h">{s.heading}</span>}
                  <span className="rv-fixed-t">{s.original_text.split("\n").map((l) => strip(l.replace(/^#+\s|^>\s|^@\s/, ""))).join(" · ").slice(0, 160)}</span>
                </div>
              )
            }
            const alts = altsOf(rs.alternatives)
            if (onlyChanged && alts.length === 0) return null
            const c = current(s)
            const legacy = s.legacy
            const question = alts.find((a) => a.question)?.question || s.open_questions[0]?.text || legacy?.question || ""
            const issues = reasons.filter((x) => str(x.section_id) === s.id)
            const custom = editing[s.id] || (c.text !== s.original_text && !alts.some((a) => a.text === c.text))
            return (
              <article key={s.id} className={`rv-card${dirtyIds.includes(s.id) ? " rv-card--dirty" : ""}`} aria-label={s.heading || legacy?.label || "Résumé line"}>
                <div className="rv-card-head">
                  <span className="rv-card-label">{s.heading || legacy?.label || (c.text === s.original_text ? "Your line" : "Changed line")}</span>
                  {s.needs_resolution && s.decision === null && <StatusTag status="awaiting_input" label="pick again" />}
                  {c.text !== s.original_text && <StatusTag status="validated" label="changed" />}
                </div>
                {legacy?.why && <p className="rv-why">{legacy.why}</p>}
                <Option label="Keep original" text={s.original_text} selected={c.text === s.original_text} onClick={() => { pick(s, s.original_text); setEditing((p) => ({ ...p, [s.id]: false })) }} />
                {alts.map((a) => (
                  <Option key={a.id + a.text} label={ORIGIN[a.origin] ?? "Alternative"} note={[a.score !== null ? `earlier score ${a.score}` : "", a.needs_input ? "has a blank to fill" : "", a.why,
                    a.serves.length ? `Serves: ${a.serves.map(requirementText).join("; ")}` : "",
                    a.critic ? (a.critic.passed ? "agent check passed" : `agent check: ${a.critic.reasons.join("; ")}`) : ""].filter(Boolean).join(" · ")}
                    text={a.text} selected={c.text === a.text} onClick={() => { pick(s, a.text, a.fact_ids); setEditing((p) => ({ ...p, [s.id]: false })) }} />
                ))}
                {custom && (
                  <textarea className="ws-input ws-textarea rv-edit" aria-label="Your own wording" rows={3} value={c.text}
                    onChange={(e) => setChoices((p) => ({ ...p, [s.id]: { text: e.target.value, fact_ids: [], decision: e.target.value === s.original_text ? "keep" : "edit" } }))} />
                )}
                {c.text !== s.original_text && (() => {
                  // UC-09 S1.8: requirements the chosen version serves, and the facts linked to it. No new call.
                  const serves = alts.find((a) => a.text === c.text)?.serves ?? []
                  const linked = c.fact_ids.length ? c.fact_ids : s.fact_ids
                  const factStatus = (fid: string) => str(obj((evidence.data ?? []).find((e) => e.id === fid)?.data).status, "missing")
                  return (
                    <details className="rv-why-line">
                      <summary>Why this line?</summary>
                      <p className="ws-meta">Serves: {serves.length ? serves.map(requirementText).join("; ") : "no requirement recorded"}</p>
                      <p className="ws-meta">Linked facts: {linked.length ? linked.map((fid) => `${factTitle(fid)} (${factStatus(fid)})`).join("; ") : "none yet"}</p>
                    </details>
                  )
                })()}
                <div className="rv-links">
                  {!custom && <button type="button" className="rv-link" onClick={() => setEditing((p) => ({ ...p, [s.id]: true }))}>✎ edit myself</button>}
                  <button type="button" className="rv-link rv-link--ai" disabled={!!busy} onClick={() => void askMore(s, "more")}>{busy === s.id ? "asking…" : "✦ ask AI for another version"}</button>
                </div>
                {question && (
                  <div className="rv-q">
                    <p className="rv-q-text">Fine-tune for the job — {question}</p>
                    <div className="ws-row">
                      <input className="ws-input" aria-label={`Your answer: ${question}`} placeholder="Your honest answer…" value={answers[s.id] ?? ""} onChange={(e) => setAnswers((p) => ({ ...p, [s.id]: e.target.value }))} />
                      <Btn variant="quiet" disabled={!!busy || !(answers[s.id] ?? "").trim()} onClick={() => void askMore(s, "answer")}>Apply</Btn>
                    </div>
                    <p className="ws-hint">Your answer is saved as a private fact for you to confirm later. Never type salary here.</p>
                  </div>
                )}
                {autoLinked.has(s.id) && !confirmLinks[s.id] && (
                  <div className="rv-q">
                    <p className="rv-q-text">Linked automatically to: {(autoLinked.get(s.id) ?? []).map(factTitle).join(", ")}. Do they support this line?</p>
                    <Btn variant="quiet" disabled={!!busy} onClick={() => setConfirmLinks((p) => ({ ...p, [s.id]: true }))}>Yes, they do</Btn>
                  </div>
                )}
                {issues.length > 0 && !dirtyIds.includes(s.id) && <ul className="rv-issues">{issues.map((x, k) => <li key={k}>{reasonText(x)}</li>)}</ul>}
              </article>
            )
          })}
        </div>
        <aside className="rv-page" aria-label="Live résumé preview">
          <div className="rv-page-head"><span>Live page · your PDF format</span><a href={href("resumes", r.id, "compare")}>Compare &amp; history</a></div>
          {preview ? <iframe title="Résumé preview" className="rv-frame" sandbox="" srcDoc={preview} /> : <p className="ws-hint">Building the preview…</p>}
        </aside>
      </div>
    </div>
  )
}
