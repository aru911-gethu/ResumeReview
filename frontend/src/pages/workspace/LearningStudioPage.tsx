import { useEffect, useMemo, useRef, useState } from "react"
import { useResource } from "@/hooks/useResource"
import { useUnsaved } from "@/hooks/useUnsaved"
import { href, navigate } from "@/hooks/useHashRoute"
import { arr, obj, str, when, ws, WS, WsError, type WsRecord } from "@/lib/workspace"
import { sliceLines } from "@/lib/source"
import { NOTE_TYPES, noteTypeLabel, noteBody, type NoteType, type NoteCitation } from "@/lib/learning-notes"
import { egressFrom } from "@/lib/capabilities"
import { SkillPicker, skillName } from "@/components/workspace/SkillPicker"
import { AskPanel, ProgressView } from "@/components/workspace/LearningProgress"
import { SourceView, type SpanRef } from "@/components/workspace/SourceView"
import { Btn, Drawer, Empty, ErrorNotice, Field, Loading, Notice, PageHeader, RecordMeta, Segmented, StatusTag } from "@/components/workspace/ui"

type Rec = WsRecord<Record<string, unknown>>

export interface SessionSource {
  role: "transcript" | "code"
  text: string
  sha256?: string
  line_count?: number
  source_id?: string
  revoked: boolean
}

export function sessionSources(rec: unknown): { transcript?: SessionSource; code?: SessionSource } {
  const out: { transcript?: SessionSource; code?: SessionSource } = {}
  for (const raw of arr(obj(obj(rec).derived).sources)) {
    const src = obj(raw)
    const role = str(src.role)
    if (role === "transcript" || role === "code") {
      out[role] = {
        role,
        text: str(src.text),
        sha256: str(src.sha256) || undefined,
        line_count: typeof src.line_count === "number" ? src.line_count : undefined,
        source_id: str(src.source_id) || undefined,
        revoked: src.revoked === true,
      }
    }
  }
  return out
}

export function conceptSpan(data: Record<string, unknown>): { source: "transcript" | "code"; start: number; end: number } | null {
  const span = obj(data.span)
  const lines = arr<number>(span.lines)
  if (lines.length !== 2) return null
  return { source: str(span.source) === "code" ? "code" : "transcript", start: Number(lines[0]), end: Number(lines[1]) }
}

const LESSON_MODES = [
  { value: "quick_refresher", label: "Quick refresher" },
  { value: "beginner", label: "Beginner" },
  { value: "program_product", label: "Program and product" },
  { value: "deep_technical", label: "Deep technical" },
]
const modeLabel = (mode: unknown) => LESSON_MODES.find((m) => m.value === str(mode))?.label ?? str(mode, "unknown level")

// UC-13 S4.7: a step is "from your material" only when the server verified one of its quotes in the cited lines.
function StepList({ steps, onShow }: { steps: unknown; onShow?: (start: number, end: number) => void }) {
  const list = arr(steps).map(obj)
  if (list.length === 0) return <p className="ws-hint">The model returned no steps.</p>
  return (
    <>
      <ol className="ws-plain">
        {list.map((step, i) => (
          <li key={i}>
            {str(step.kind) === "from_source" ? <StatusTag status="confirmed" label="from your material" /> : <StatusTag status="unconfirmed" label="added guidance" />} {str(step.text)}
            {arr(step.source_refs).map(obj).map((ref, j) => (
              <blockquote key={j} className="ws-quote">
                <span className="ws-label">transcript lines {str(ref.start)}–{str(ref.end)}</span>
                {ref.quote === null ? "Quote withheld (source revoked)" : str(ref.quote)}
                {onShow && ref.quote !== null && <Btn variant="ghost" onClick={() => onShow(Number(ref.start), Number(ref.end))}>Show source</Btn>}
              </blockquote>
            ))}
          </li>
        ))}
      </ol>
      {list.some((step) => str(step.kind) !== "from_source") && <p className="ws-hint">Added guidance is not from your material.</p>}
    </>
  )
}

export function LearningStudioPage({ id }: { id?: string }) {
  const list = useResource<Rec[]>("/sessions")
  const [creating, setCreating] = useState(false)
  return (
    <>
      <PageHeader
        eyebrow="Learning Studio"
        title="Sessions, sources and concepts"
        lede="Transcripts and code are kept as immutable versions and never executed. A concept here records exposure to a cited span — not mastery."
        actions={!creating && <Btn onClick={() => setCreating(true)}>Add session</Btn>}
      />
      {creating && <SessionForm onCancel={() => setCreating(false)} onCreated={(r) => { setCreating(false); void list.reload(); navigate(href("learning", r.id)) }} />}
      <div className="ws-split">
        <section className="ws-split-list" aria-labelledby="ls-list">
          <h2 id="ls-list" className="ws-h3">Sessions</h2>
          {list.loading && !list.data && <Loading what="sessions" />}
          {list.error && <ErrorNotice error={list.error} what="sessions" onRetry={() => void list.reload()} />}
          {list.data?.length === 0 && <Empty title="No sessions">Paste a course transcript and, optionally, the code it discusses.</Empty>}
          <ul className="ws-index">
            {list.data?.map((r) => (
              <li key={r.id}>
                <a href={href("learning", r.id)} className="ws-index-item" aria-current={r.id === id ? "true" : undefined}>
                  <span className="ws-index-title">{str(r.data.title, "Untitled session")}</span>
                  <span className="ws-index-meta">{str(r.data.source_label)} · {str(r.data.publication, "private")}</span>
                </a>
              </li>
            ))}
          </ul>
        </section>
        <div className="ws-split-detail">{id ? <SessionDetail key={id} id={id} /> : <LandingTabs />}</div>
      </div>
    </>
  )
}

function SessionForm({ onCancel, onCreated }: { onCancel: () => void; onCreated: (r: Rec) => void }) {
  const [f, setF] = useState({ title: "", text: "", code: "", code_version: "", source_label: "", publication: "private" as "private" | "public" })
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<WsError | null>(null)
  const [link, setLink] = useState("")
  const [reading, setReading] = useState(false)
  const [readNote, setReadNote] = useState<string | null>(null)
  const dirty = !!(f.title || f.text || f.code || f.code_version || f.source_label || link)
  useUnsaved(dirty)

  async function readLink() {
    setReading(true); setError(null); setReadNote(null)
    try {
      const out = await ws.post<Record<string, unknown>>("/sessions/from-link", { url: link.trim() })
      setF((cur) => ({ ...cur, title: cur.title.trim() ? cur.title : str(out.title), text: str(out.text), source_label: str(out.url) }))
      setReadNote(`Read ${str(out.text).length.toLocaleString()} characters${out.truncated ? " (trimmed to the source limit)" : ""}. Nothing is saved until you save the session.`)
    } catch (err) { setError(err instanceof WsError ? err : new WsError(String(err), 0, null)) } finally { setReading(false) }
  }

  async function submit(e: React.FormEvent) {
    e.preventDefault()
    setBusy(true)
    setError(null)
    const body: Record<string, unknown> = { title: f.title.trim(), text: f.text, publication: f.publication }
    if (f.code) body.code = f.code
    if (f.code && f.code_version.trim()) body.code_version = f.code_version.trim()
    if (f.source_label.trim()) body.source_label = f.source_label.trim()
    try {
      onCreated(await ws.post<Rec>("/sessions", body))
    } catch (err) {
      setError(err instanceof WsError ? err : new WsError(String(err), 0, null))
    } finally {
      setBusy(false)
    }
  }

  return (
    <form className="ws-form ws-section" onSubmit={submit}>
      <h2 className="ws-h2">New learning session</h2>
      <div className="ws-grid-2">
        <Field label="Title" required>{(i) => <input id={i} className="ws-input" value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} required />}</Field>
        <Field label="Source label" hint="Course and lesson name, as you know it.">{(i, d) => <input id={i} aria-describedby={d} className="ws-input" value={f.source_label} onChange={(e) => setF({ ...f, source_label: e.target.value })} />}</Field>
      </div>
      <Field label="Public link">
        {(i) => (
          <div className="ws-row">
            <input id={i} className="ws-input" type="url" placeholder="https://…" value={link} maxLength={300} onChange={(e) => setLink(e.target.value)} />
            <Btn variant="quiet" disabled={!link.trim().startsWith("https://") || reading || busy} onClick={() => void readLink()}>{reading ? "Reading…" : "Read page"}</Btn>
          </div>
        )}
      </Field>
      {readNote && <Notice tone="good" title="Page text loaded">{readNote}</Notice>}
      <Field label="Transcript or notes" required>{(i) => <textarea id={i} className="ws-input ws-textarea" rows={10} value={f.text} onChange={(e) => setF({ ...f, text: e.target.value })} required />}</Field>
      <Field label="Code (optional)" hint="Stored as text for reading. It is never run.">{(i, d) => <textarea id={i} aria-describedby={d} className="ws-input ws-textarea ws-mono" rows={8} value={f.code} onChange={(e) => setF({ ...f, code: e.target.value })} spellCheck={false} />}</Field>
      <Field label="Code version or commit" hint="Optional; leave blank if unknown. Recorded as supplied, not verified. This does not select or read a local repository.">{(i, d) => <input id={i} aria-describedby={d} className="ws-input" value={f.code_version} onChange={(e) => setF({ ...f, code_version: e.target.value })} disabled={!f.code} maxLength={200} />}</Field>
      <Notice tone="info" title="Intake before walkthrough">One pasted transcript or notes source{f.code ? " and one code text source" : ""}. No files or archives are read, a link only when you click Read page, and no code runs. Missing references remain unresolved; private content stays local. Review the saved source and unknowns before recording concepts.</Notice>
      <fieldset className="ws-fieldset">
        <legend className="ws-label">Publication</legend>
        <Segmented label="Publication" value={f.publication} onChange={(v) => setF({ ...f, publication: v })} options={[{ value: "private", label: "Private" }, { value: "public", label: "Public (exportable)" }]} />
      </fieldset>
      {error && <Notice tone="error" title="Not saved — your text is still here">{error.message}</Notice>}
      <div className="ws-row">
        <Btn type="submit" disabled={busy || !f.title.trim() || !f.text.trim()}>{busy ? "Saving…" : "Save session"}</Btn>
        <Btn variant="ghost" onClick={() => (!dirty || window.confirm("Discard this session?")) && onCancel()}>Cancel</Btn>
      </div>
    </form>
  )
}

function SessionDetail({ id }: { id: string }) {
  const rec = useResource<Rec & { derived?: unknown }>(`/sessions/${encodeURIComponent(id)}`)
  const concepts = useResource<Rec[]>(`/concepts?session_id=${encodeURIComponent(id)}`)
  const caps = useResource<Record<string, unknown>>("/capabilities")
  const skills = useResource<Rec[]>("/skills")
  const ai = useResource<Record<string, unknown>>("/ai")
  const [tab, setTab] = useState<"transcript" | "code">("transcript")
  const [selection, setSelection] = useState<(NoteCitation & { range: SpanRef }) | null>(null)
  const [concept, setConcept] = useState({ name: "", skill_id: "" })
  const [note, setNote] = useState("")
  const [noteType, setNoteType] = useState<NoteType>("note")
  const [noteTitle, setNoteTitle] = useState("")
  const [notePublication, setNotePublication] = useState<"private" | "public">("private")
  const [noteCitation, setNoteCitation] = useState<NoteCitation | null>(null)
  const [version, setVersion] = useState<{ text: string; code: string; code_version: string } | null>(null)
  const [imageSha, setImageSha] = useState<string | null>(null)
  const [error, setError] = useState<WsError | null>(null)
  const [busy, setBusy] = useState(false)
  const [exported, setExported] = useState<{ revision: number; text: string } | null>(null)
  const [previewCleared, setPreviewCleared] = useState(false)
  const [proposal, setProposal] = useState<string | null>(null)
  const [lessonConcept, setLessonConcept] = useState("")
  const [lessonMode, setLessonMode] = useState("")
  const [tutorQuestion, setTutorQuestion] = useState("")
  const [walkthroughStatus, setWalkthroughStatus] = useState<string | null>(null)
  const exportRequest = useRef(0)
  const exportPreview = useRef<HTMLPreElement>(null)
  const previewStatus = useRef<HTMLParagraphElement>(null)
  const restorePreviewFocus = useRef(false)
  // A visible export is a snapshot, not a durable permission grant. Another tab may
  // revoke the source or make the session private while this view is out of focus.
  useEffect(() => {
    const refreshOnReturn = () => {
      if (document.activeElement === exportPreview.current) restorePreviewFocus.current = true
      exportRequest.current += 1
      setExported(null)
      setPreviewCleared(true)
      if (!document.hidden) {
        void rec.reload()
        if (restorePreviewFocus.current) {
          previewStatus.current?.focus()
          restorePreviewFocus.current = false
        }
      }
    }
    document.addEventListener("visibilitychange", refreshOnReturn)
    window.addEventListener("focus", refreshOnReturn)
    return () => {
      document.removeEventListener("visibilitychange", refreshOnReturn)
      window.removeEventListener("focus", refreshOnReturn)
      exportRequest.current += 1
    }
  }, [rec.reload])
  const [drawer, setDrawer] = useState<{ start: number; end: number; source: "transcript" | "code" } | null>(null)
  useUnsaved(!!note || !!noteTitle || !!noteCitation || notePublication === "public" || !!concept.name || version !== null || !!tutorQuestion)

  const mine = useMemo(() => concepts.data ?? [], [concepts.data])
  const lessons = useResource<(Rec & { derived?: unknown })[]>(lessonConcept ? `/concepts/${encodeURIComponent(lessonConcept)}/lessons` : null)

  if (rec.loading && !rec.data) return <Loading what="the session" />
  if (rec.error && !rec.data) return <ErrorNotice error={rec.error} what="this session" onRetry={() => void rec.reload()} />
  if (!rec.data) return null
  const r = rec.data
  const d = r.data
  const derived = obj(r.derived)
  const analysis = obj(derived.analysis)
  const sources = sessionSources(r)
  const active = sources[tab]
  const activeText = active?.text ?? ""
  const selectionIsCurrent = !!selection && selection.source === tab && selection.source_id === active?.source_id &&
    selection.sha256 === active?.sha256 && selection.session_version === Number(d.current_version) && !active?.revoked
  const span = selectionIsCurrent ? selection.range : null
  const quote = selectionIsCurrent ? selection.quote : ""

  function selectSourceLines(range: SpanRef, role: "transcript" | "code" = tab) {
    const selectedSource = sources[role]
    if (!selectedSource?.source_id || !selectedSource.sha256 || selectedSource.revoked) {
      setSelection(null)
      return
    }
    const selectedQuote = sliceLines(selectedSource.text, range.start, range.end)
    if (!selectedQuote.trim()) { setSelection(null); return }
    setSelection({ source: role, source_id: selectedSource.source_id, sha256: selectedSource.sha256,
      session_version: Number(d.current_version), start: range.start, end: range.end, quote: selectedQuote, range })
  }
  const notes = arr(derived.notes).map(obj)
  const references = arr(analysis.references).map(obj)
  const openRefs = references.filter((x) => str(x.state) !== "supported")
  const unknowns = arr(analysis.unknowns).map(String)
  const versions = arr(d.versions).map(obj)
  const images = arr(d.images).map(obj)
  const egress = egressFrom(caps.data)
  const isPublic = str(d.publication) === "public"
  const revocation = obj(d.revocation)
  const sessionRevoked = Object.keys(revocation).length > 0
  const revokedSources = arr(d.revoked_sources).map(obj)
  const revokedSourceIds = new Set(revokedSources.map((source) => str(source.source_id)))
  const anyRevoked = sessionRevoked || !!sources.transcript?.revoked || !!sources.code?.revoked
  const activeUsable = !!active && !active.revoked
  const noteCitationSource = noteCitation ? sources[noteCitation.source] : undefined
  const noteCitationCurrent = !noteCitation || (!!noteCitationSource && !noteCitationSource.revoked &&
    noteCitation.source_id === noteCitationSource.source_id && noteCitation.sha256 === noteCitationSource.sha256 &&
    noteCitation.session_version === Number(d.current_version))
  const aiInfo = obj(ai.data)
  const aiGrant = obj(obj(aiInfo.grant).data)
  // UC-13 S4.7: a lesson or tutor call is offered only when /ai shows the purpose granted for course material and its route has no problem.
  function aiBlock(purpose: string) {
    if (anyRevoked) return "a source in this session is revoked"
    if (egress === false) return "external model processing is off"
    if (ai.error) return "AI use settings could not be read"
    if (!ai.data) return "checking AI use settings"
    if (aiGrant.enabled !== true) return "AI use is off in Settings"
    if (!arr(aiGrant.purposes).map(String).includes(purpose) || !arr(aiGrant.data_classes).map(String).includes("course_private")) return `the ${purpose} purpose is not granted for course material in Settings`
    const problem = arr(aiInfo.route_problems).map(obj).find((p) => str(p.purpose) === purpose)
    return problem ? `its model route is blocked (${str(problem.code)})` : ""
  }
  const teachBlock = aiBlock("teach")
  const tutorBlock = aiBlock("tutor")
  const teachable = mine.filter((c) => Number(obj(c.data.span).session_version) === Number(d.current_version))

  async function run(fn: () => Promise<unknown>) {
    exportRequest.current += 1
    setExported(null)
    setPreviewCleared(false)
    setBusy(true)
    setError(null)
    try {
      await fn()
      return true
    } catch (err) {
      const nextError = err instanceof WsError ? err : new WsError(String(err), 0, null)
      setError(nextError)
      if (nextError.isConflict || (nextError.status === 409 && nextError.message.includes("citation identity changed"))) void rec.reload()
      return false
    } finally {
      setBusy(false)
    }
  }

  async function addConcept() {
    if (!span || !selectionIsCurrent || !selection) return
    const body: Record<string, unknown> = { name: concept.name.trim(), session_id: id, source: selection.source,
      source_start: span.start, source_end: span.end, quote, source_id: selection.source_id,
      source_sha256: selection.sha256, session_version: selection.session_version }
    if (concept.skill_id.trim()) body.skill_id = concept.skill_id.trim()
    if (await run(() => ws.post("/concepts", body))) {
      setConcept({ name: "", skill_id: "" })
      setSelection(null)
      void concepts.reload()
    }
  }

  async function propose(path: string, what: string) {
    let outcome = ""
    if (await run(async () => {
      const out = await ws.post<Record<string, unknown>>(path)
      const kept = arr(out.concepts ?? out.items).length
      outcome = `${out.replayed ? "Same source as last time, so no new AI call. " : ""}${kept} ${what} kept as AI drafts; ${Number(out.dropped_unverifiable ?? 0)} dropped because the quote is not in the cited lines.`
    })) {
      setProposal(outcome)
      void concepts.reload()
    }
  }

  async function confirmDrafted(conceptId: string) {
    if (!window.confirm("Confirm every AI-drafted rubric for this concept? Reviewed attempts on them will then count.")) return
    let outcome = ""
    if (await run(async () => {
      const items = await ws.get<Rec[]>(`/practice?concept_id=${encodeURIComponent(conceptId)}`)
      const drafted = items.filter((p) => str(p.data.status) === "active" && str(obj(p.data.rubric).status) === "ai_drafted_unreviewed")
      if (drafted.length === 0) {
        outcome = "No AI-drafted rubric is waiting for review."
        return
      }
      await ws.post(`/concepts/${encodeURIComponent(conceptId)}/rubric-review`, { decision: "confirm", items: drafted.map((p) => ({ id: p.id, revision: p.revision })) })
      outcome = `${drafted.length} AI-drafted rubric${drafted.length === 1 ? "" : "s"} confirmed by you.`
    })) setProposal(outcome)
  }

  async function makeLesson(force: boolean) {
    let outcome = ""
    if (await run(async () => {
      const body: Record<string, unknown> = { force }
      if (lessonMode) body.mode = lessonMode
      const out = await ws.post<Record<string, unknown>>(`/concepts/${encodeURIComponent(lessonConcept)}/lessons`, body)
      outcome = out.replayed ? "Same concept, level and source as last time, so no new AI call." : `AI drafted a ${modeLabel(obj(out.data).mode).toLowerCase()} walkthrough.`
    })) {
      setWalkthroughStatus(outcome)
      void lessons.reload()
    }
  }

  async function askTutor() {
    let outcome = ""
    if (await run(async () => {
      const out = await ws.post<Record<string, unknown>>(`/concepts/${encodeURIComponent(lessonConcept)}/ask`, { question: tutorQuestion.trim() })
      outcome = out.replayed ? "You asked this before on the same source, so no new AI call; the answer is in Notes." : "The tutor's answer is saved as a private note in Notes."
    })) {
      setTutorQuestion("")
      setWalkthroughStatus(outcome)
      await rec.reload()
    }
  }

  async function setRevisit(conceptId: string, action: "pause" | "resume") {
    if (await run(() => ws.post(`/concepts/${encodeURIComponent(conceptId)}/revisit`, { action }))) void concepts.reload()
  }

  async function addNote() {
    const body = noteBody(note, noteType, noteTitle, notePublication, noteCitation)
    if (await run(() => ws.post(`/sessions/${encodeURIComponent(id)}/notes`, body, r.revision))) {
      setNote("")
      setNoteTitle("")
      setNoteType("note")
      setNotePublication("private")
      setNoteCitation(null)
      await rec.reload()
    }
  }

  async function addVersion() {
    if (!version) return
    const body: Record<string, unknown> = { text: version.text }
    if (version.code) body.code = version.code
    if (version.code && version.code_version.trim()) body.code_version = version.code_version.trim()
    if (imageSha) body.image_sha256 = imageSha
    if (await run(() => ws.post(`/sessions/${encodeURIComponent(id)}/versions`, body, r.revision))) {
      setVersion(null)
      setImageSha(null)
      setSelection(null)
      void rec.reload()
    }
  }

  async function addImage(file: File) {
    if (await run(() => ws.upload(`/sessions/${encodeURIComponent(id)}/images`, file))) void rec.reload()
  }

  async function setPublication(publication: "private" | "public") {
    if (publication === "public" && !window.confirm("Make this session public? Its study pack becomes exportable.")) return
    if (await run(() => ws.post(`/sessions/${encodeURIComponent(id)}/publication`, { publication }, r.revision))) void rec.reload()
  }

  async function doExport() {
    await run(async () => {
      const requestId = exportRequest.current
      const res = await fetch(`${WS}/sessions/${encodeURIComponent(id)}/export`, { credentials: "same-origin", mode: "same-origin", headers: { "If-Match": `"${r.revision}"` } })
      const body = await res.text()
      if (!res.ok) {
        let detail = body
        try { detail = str(JSON.parse(body).detail, body) } catch { /* plain text */ }
        throw new WsError(detail || `HTTP ${res.status}`, res.status, null)
      }
      if (exportRequest.current === requestId) { setExported({ revision: r.revision, text: body }); setPreviewCleared(false) }
    })
  }

  return (
    <article className="ws-detail" aria-labelledby="ls-title">
      <p className="ws-eyebrow"><StatusTag status={isPublic ? "public" : "private"} /> {str(d.source_label)} · version {str(d.current_version, "1")}</p>
      <h2 id="ls-title" className="ws-h2">{str(d.title, "Untitled session")}</h2>
      <RecordMeta record={r} />
      {rec.error && <ErrorNotice error={rec.error} what="the current session permissions" onRetry={() => void rec.reload()} />}
      {sessionRevoked && (
        <Notice tone="blocked" title="Session revoked">
          <p>Revoked {when(str(revocation.at))}{str(revocation.reason) && ` — “${str(revocation.reason)}”`}. Source text, quotes, analysis and export are withheld; dependent concepts and questions no longer count toward assessment or bridge notes. Stored history is kept for audit.</p>
        </Notice>
      )}
      {!sessionRevoked && revokedSources.map((x) => (
        <Notice key={str(x.source_id)} tone="blocked" title="A source in this session was revoked">
          <p><span className="ws-mono">{str(x.source_id).slice(0, 12)}</span> revoked {when(str(x.at))}{str(x.reason) && ` — “${str(x.reason)}”`}. Its text and quotes are withheld and export is blocked.</p>
        </Notice>
      ))}
      <section className="ws-section" aria-labelledby="ls-intake">
        <h3 id="ls-intake" className="ws-h3">Source intake summary</h3>
        <p className="ws-hint">Only the sources listed here were saved for this version. Static scanning is not a generated lesson, a claim of complete parsing, or permission for external processing.</p>
        <ul className="ws-plain">
          {(["transcript", "code"] as const).map((role) => {
            const saved = sources[role]
            return <li key={role}>{role}: {saved ? saved.revoked ? "revoked, withheld (source metadata hidden)" : `accepted as text · ${saved.line_count ?? "unknown"} lines · SHA-256 ${saved.sha256 ?? "unknown"}` : "not supplied"}</li>
          })}
        </ul>
        <p className="ws-hint">Code version: {sources.code && !sources.code.revoked ? str(obj(versions[versions.length - 1]).code_version, "unknown (not verified)") : sources.code?.revoked ? "withheld (source revoked)" : "not applicable; no code supplied"}. {str(analysis.status) === "withheld_source_revoked" ? "Analysis withheld because a source was revoked; reference counts cannot be shown." : `${openRefs.length} unresolved reference${openRefs.length === 1 ? "" : "s"}; see below.`} Permission: {anyRevoked ? "export blocked by revocation" : isPublic ? "public study-pack export selected" : "private, no export"}. {teachBlock ? "External model processing stays off unless you ask for an AI proposal below." : "External model processing runs only when you ask for an AI proposal, a walkthrough or the tutor below."}</p>
      </section>
      {!sources.transcript && <Notice tone="error" title="Transcript not returned">The service did not return this session's source text, so spans cannot be cited.</Notice>}
      {!sources.code && <Notice tone="info" title="No code supplied">References to code stay unresolved until you add code in a new version.</Notice>}
      {unknowns.length > 0 && (
        <details className="ws-details">
          <summary>Unknowns ({unknowns.length})</summary>
          <ul className="ws-plain">{unknowns.map((u, i) => <li key={i}>{u}</li>)}</ul>
        </details>
      )}
      {openRefs.length > 0 && (
        <Notice tone="warn" title={`${openRefs.length} teacher reference${openRefs.length === 1 ? "" : "s"} not resolved`}>
          <ul className="ws-plain">
            {openRefs.map((x) => (
              <li key={str(x.id)}>
                <StatusTag status={str(x.state)} /> line {str(x.line)}: “{str(x.phrase)}” — {str(x.reason)}{" "}
                <Btn variant="ghost" onClick={() => { setTab("transcript"); selectSourceLines({ start: Number(x.line), end: Number(x.line) }, "transcript") }}>Show transcript line</Btn>
                {arr(x.candidates).length > 0 && <ul className="ws-plain" aria-label="Possible code locations, not verified matches">
                   {arr(x.candidates).slice(0, 20).map((candidate, index) => {
                     const c = obj(candidate)
                     const line = Number(c.line)
                     return <li key={`${str(x.id)}-${index}`}>
                       <StatusTag status="inferred" label="possible match, inferred" /> {str(c.symbol)} · code line {str(c.line)}
                       {sources.code && !sources.code.revoked && Number.isInteger(line) && line > 0 && line <= (sources.code.line_count ?? 0) &&
                         <Btn variant="ghost" onClick={() => { setTab("code"); selectSourceLines({ start: line, end: line }, "code") }}>Show code line {line}</Btn>}
                     </li>
                   })}
                   {arr(x.candidates).length > 20 && <li>Showing the first 20 of {arr(x.candidates).length} inferred locations. Narrow the source in a new version; no match is confirmed.</li>}
                 </ul>}
              </li>
            ))}
          </ul>
        </Notice>
      )}
      <section className="ws-section" aria-labelledby="ls-walkthrough">
        <h3 id="ls-walkthrough" className="ws-h3">Walkthrough and tutor</h3>
        <div className="ws-grid-2">
          <Field label="Concept">{(i) => <select id={i} className="ws-input" value={lessonConcept} onChange={(e) => { setLessonConcept(e.target.value); setWalkthroughStatus(null) }}>
            <option value="">Choose a concept</option>
            {teachable.map((c) => <option key={c.id} value={c.id}>{str(c.data.name)}</option>)}
          </select>}</Field>
          <Field label="Level">{(i) => <select id={i} className="ws-input" value={lessonMode} onChange={(e) => setLessonMode(e.target.value)}>
            <option value="">From the assessed stage</option>
            {LESSON_MODES.map((m) => <option key={m.value} value={m.value}>{m.label}</option>)}
          </select>}</Field>
        </div>
        <div className="ws-row">
          <Btn variant="quiet" disabled={!!teachBlock || busy || !lessonConcept} title={teachBlock || undefined} onClick={() => void makeLesson(false)}>Generate walkthrough</Btn>
          {!teachBlock && !!lessonConcept && (lessons.data ?? []).length > 0 && <Btn variant="ghost" disabled={busy} onClick={() => void makeLesson(true)}>Generate again</Btn>}
          {teachBlock && <span className="ws-hint">Unavailable — {teachBlock}.</span>}
        </div>
        {walkthroughStatus && <p className="ws-hint" role="status">{walkthroughStatus}</p>}
        {lessons.error && <ErrorNotice error={lessons.error} what="walkthroughs" />}
        {!!lessonConcept && lessons.data?.length === 0 && <p className="ws-hint">No walkthrough for this concept yet.</p>}
        {(lessons.data ?? []).map((l, index) => {
          const ld = obj(l.data)
          const state = obj(l.derived)
          const current = state.stale !== true && state.revoked !== true
          return (
            <details key={l.id} className="ws-details" open={index === 0}>
              <summary>{modeLabel(ld.mode)} · {when(str(ld.created_at))} <StatusTag status="provisional" label="AI drafted" />{state.stale === true && <StatusTag status="stale" label="older source version" />}{state.revoked === true && <StatusTag status="revoked" label="source withheld" />}</summary>
              <StepList steps={ld.steps} onShow={current ? (start, end) => setDrawer({ source: "transcript", start, end }) : undefined} />
            </details>
          )
        })}
        <Field label="Question for the tutor">{(i) => <textarea id={i} className="ws-input" rows={2} maxLength={2000} value={tutorQuestion} onChange={(e) => setTutorQuestion(e.target.value)} />}</Field>
        <div className="ws-row">
          <Btn variant="quiet" disabled={!!tutorBlock || busy || !lessonConcept || !tutorQuestion.trim()} title={tutorBlock || undefined} onClick={() => void askTutor()}>Ask the tutor</Btn>
          {tutorBlock && <span className="ws-hint">Unavailable — {tutorBlock}.</span>}
        </div>
      </section>

      <Segmented label="Source" value={tab} onChange={(v) => { setTab(v); setSelection(null) }} options={[{ value: "transcript", label: "Transcript" }, { value: "code", label: "Code", disabled: !sources.code, note: sources.code ? undefined : "none" }]} />
      {active && active.revoked && <Notice tone="blocked" title={`${tab === "code" ? "Code" : "Transcript"} withheld`}>This source was revoked, so its text is not shown and no new spans can be cited from it.</Notice>}
      {activeUsable && <SourceView text={activeText} expectedHash={active.sha256} label={tab === "code" ? "Code (static, never run)" : "Transcript"} highlight={span ?? undefined} onSelectRange={selectSourceLines} />}

      <section className="ws-section" aria-labelledby="ls-concept">
        <h3 id="ls-concept" className="ws-h3">Record a concept from the selected lines</h3>
        {!activeUsable || sessionRevoked ? (
          <p className="ws-hint">Not available — this source is revoked or missing.</p>
        ) : !span ? (
          <p className="ws-hint">Enter start and end line numbers above, or select text with the mouse. Only a matching saved source can be cited.</p>
        ) : (
          <>
            <blockquote className="ws-quote"><span className="ws-label">{tab} lines {span.start}–{span.end}</span>{quote}</blockquote>
            <div className="ws-grid-2">
              <Field label="Concept name" required>{(i) => <input id={i} className="ws-input" value={concept.name} onChange={(e) => setConcept({ ...concept, name: e.target.value })} />}</Field>
              <Field label="Skill">{(i, dsc) => <SkillPicker id={i} describedBy={dsc} skills={skills.data ?? []} value={concept.skill_id ? [concept.skill_id] : []} onChange={(ids) => setConcept({ ...concept, skill_id: ids[0] ?? "" })} onAdded={() => void skills.reload()} limit={1} />}</Field>
            </div>
            <Btn disabled={busy || rec.loading || !!rec.error || !concept.name.trim() || !quote.trim()} onClick={() => void addConcept()}>Record exposure</Btn>
          </>
        )}
      </section>

      {error && <Notice tone={error.status === 422 || error.status === 403 ? "warn" : "error"} title={error.isConflict ? "Session changed elsewhere — your text is kept" : error.status === 403 ? "Blocked" : "Not saved"}>{error.message}</Notice>}

      <section className="ws-section" aria-labelledby="ls-concepts">
        <h3 id="ls-concepts" className="ws-h3">Concepts from this session</h3>
        {concepts.error && <ErrorNotice error={concepts.error} what="concepts" />}
        {!sessionRevoked && <div className="ws-row">
          <Btn variant="quiet" disabled={busy || egress === false || anyRevoked} onClick={() => void propose(`/sessions/${encodeURIComponent(id)}/propose-concepts`, "concepts")}>Propose concepts (AI)</Btn>
          {egress === false && <span className="ws-hint">AI is off; record concepts from the selected lines.</span>}
        </div>}
        {proposal && <p className="ws-hint" role="status">{proposal}</p>}
        {mine.length === 0 && concepts.data && <p className="ws-hint">None recorded.</p>}
        <ul className="ws-index">
          {mine.map((c) => {
            const cs = conceptSpan(c.data)
            const staleVersion = Number(obj(c.data.span).session_version) !== Number(d.current_version)
            const revisit = obj(c.data.revisit)
            const paused = revisit.paused === true
            return (
              <li key={c.id} className="ws-index-item">
                <span className="ws-index-title">{str(c.data.name)} <StatusTag status="exposure" label="exposure · not mastery" />{str(obj(c.data.origin).producer) === "model" && <> <StatusTag status="provisional" label="AI drafted" /></>}{staleVersion && <StatusTag status="stale" label="older source version" />}</span>
                <span className="ws-index-meta">
                  {skillName(skills.data, str(c.data.skill_id)) || "no skill ID"} · {cs ? `${cs.source} lines ${cs.start}–${cs.end}` : "span not reported"}{" "}
                  {cs && !staleVersion && sources[cs.source] && !sources[cs.source]!.revoked && <Btn variant="ghost" onClick={() => setDrawer(cs)}>Show source</Btn>}
                  {cs && sources[cs.source]?.revoked && <StatusTag status="revoked" label="source withheld" />}
                  <a href={href("practice", "new", c.id)}>Write a question</a>
                  {!staleVersion && !anyRevoked && egress !== false && <> <Btn variant="ghost" disabled={busy} onClick={() => void propose(`/concepts/${encodeURIComponent(c.id)}/propose-questions`, "questions")}>Propose questions (AI)</Btn></>}
                  {" "}<Btn variant="ghost" disabled={busy || anyRevoked} onClick={() => void confirmDrafted(c.id)}>Confirm AI-drafted rubrics</Btn>
                  {str(revisit.due_at) && <>{" "}{paused ? "Revisits paused" : `Next revisit ${when(str(revisit.due_at))}`}{" "}<Btn variant="ghost" disabled={busy} onClick={() => void setRevisit(c.id, paused ? "resume" : "pause")}>{paused ? "Resume revisits" : "Pause revisits"}</Btn></>}
                </span>
              </li>
            )
          })}
        </ul>
      </section>

      <section className="ws-section" aria-labelledby="ls-notes">
        <h3 id="ls-notes" className="ws-h3">Notes and corrections</h3>
        <ol className="ws-timeline">{notes.map((n, i) => {
          const nd = obj(n.data)
          const state = obj(n.derived)
          const citation = obj(nd.span)
          const citedLines = arr<number>(citation.lines)
          const citationRole = str(citation.source) === "code" ? "code" : "transcript"
          const currentCitation = Number(citation.session_version) === Number(d.current_version) && str(citation.source_id) === sources[citationRole]?.source_id
          const byModel = str(nd.authorship) === "model"
          return <li key={str(n.id, String(i))}>
            <p className="ws-label">{noteTypeLabel(nd.note_type)}{str(nd.title) && `: ${str(nd.title)}`} <StatusTag status={str(nd.publication, "private")} />{byModel && <StatusTag status="provisional" label="AI tutor answer" />}{state.needs_review === true && <StatusTag status="stale" label={state.invalidated === true ? "source invalidated" : "older source version"} />}</p>
            {byModel ? <>
              <p className="ws-prose">{str(nd.question)}</p>
              <StepList steps={nd.steps} onShow={state.needs_review === true ? undefined : (start, end) => setDrawer({ source: "transcript", start, end })} />
            </> : <p className="ws-prose">{str(nd.text) || str(n.text)}</p>}
            <p className="ws-meta">{when(str(n.created_at))} · version {str(nd.session_version, "?")} · {byModel ? "AI-written, not verified" : "user-authored, not verified"}</p>
            {citedLines.length === 2 && <p className="ws-meta">{citationRole} lines {citedLines.join("–")} · SHA-256 <span className="ws-mono">{str(citation.sha256)}</span>{currentCitation && state.invalidated !== true && <Btn variant="ghost" onClick={() => setDrawer({ source: citationRole, start: Number(citedLines[0]), end: Number(citedLines[1]) })}>Show source</Btn>}</p>}
          </li>
        })}</ol>
        <div className="ws-grid-2">
          <Field label="Note type">{(i) => <select id={i} className="ws-input" value={noteType} onChange={(e) => setNoteType(e.target.value as NoteType)}>{NOTE_TYPES.map((t) => <option key={t.value} value={t.value}>{t.label}</option>)}</select>}</Field>
          <Field label={noteType === "glossary" ? "Term" : "Title (optional)"} required={noteType === "glossary"}>{(i) => <input id={i} className="ws-input" value={noteTitle} maxLength={200} onChange={(e) => setNoteTitle(e.target.value)} />}</Field>
        </div>
        <Field label="Note text" required>{(i) => <textarea id={i} className="ws-input" rows={3} maxLength={20000} value={note} onChange={(e) => setNote(e.target.value)} />}</Field>
        <div className="ws-row">
          <Btn variant="ghost" disabled={!span || !quote.trim() || !activeUsable || !active?.source_id || !active.sha256 || rec.loading || !!rec.error || sessionRevoked} onClick={() => {
            if (selectionIsCurrent && selection) {
              setNoteCitation({ source: selection.source, source_id: selection.source_id, sha256: selection.sha256,
                session_version: selection.session_version, start: selection.start, end: selection.end, quote: selection.quote })
            }
          }}>Attach selected lines</Btn>
          {noteCitation && <><span className="ws-meta">{noteCitation.source} v{noteCitation.session_version}, lines {noteCitation.start}–{noteCitation.end}</span><Btn variant="ghost" onClick={() => setNoteCitation(null)}>Remove citation</Btn></>}
        </div>
        {!noteCitationCurrent && <Notice tone="warn" title="Attached citation is out of date">Remove the citation and select current source lines again. Your note text is unchanged.</Notice>}
        <Field label="Note publication">{(i) => <select id={i} className="ws-input" value={notePublication} onChange={(e) => setNotePublication(e.target.value as "private" | "public")}><option value="private">Private</option><option value="public">Public (include in study pack)</option></select>}</Field>
        <Btn variant="quiet" disabled={busy || !note.trim() || sessionRevoked || rec.loading || !!rec.error || !noteCitationCurrent || (noteType === "glossary" && !noteTitle.trim()) || (noteType === "bookmark" && !noteCitation)} onClick={() => void addNote()}>Save note</Btn>
      </section>

      <section className="ws-section" aria-labelledby="ls-img">
        <h3 id="ls-img" className="ws-h3">Snapshots</h3>
        <p className="ws-hint">A snapshot is a reference and cannot be cited; its typed text can.</p>
        {images.length > 0 && <ul className="ws-plain">{images.map((img) => {
          const sha = str(img.sha256)
          const typed = str(img.text_source_id)
          return <li key={sha}>
            <span className="ws-mono">{sha.slice(0, 12)}</span> · {str(img.media_type)} · {Number(img.bytes).toLocaleString()} bytes · {when(str(img.added_at))} · {typed ? <>text in source <span className="ws-mono">{typed.slice(0, 12)}</span></> : "text not typed yet"}{" "}
            {version === null && !anyRevoked && <Btn variant="ghost" onClick={() => { setImageSha(sha); setVersion({ text: sources.transcript?.text ?? "", code: sources.code?.text ?? "", code_version: "" }) }}>Type its text as a new version</Btn>}
          </li>
        })}</ul>}
        <Field label="Add a snapshot (PNG or JPEG, up to 5 MB)">{(i) => <input id={i} className="ws-input" type="file" accept="image/png,image/jpeg" disabled={busy || sessionRevoked || rec.loading || !!rec.error} onChange={(e) => { const file = e.target.files?.[0]; e.target.value = ""; if (file) void addImage(file) }} />}</Field>
      </section>

      <section className="ws-section" aria-labelledby="ls-ver">
        <h3 id="ls-ver" className="ws-h3">Source versions</h3>
        <p className="ws-hint">Versions are immutable. Adding one makes concepts recorded on older versions stale rather than rewriting them.</p>
        <ol className="ws-timeline">
          {versions.map((v, i) => (
            <li key={i}>
              <span className="ws-mono">v{str(v.version, String(i + 1))} · transcript {sessionRevoked || revokedSourceIds.has(str(obj(v.transcript).source_id)) ? "withheld" : str(obj(v.transcript).sha256).slice(0, 12) || "—"} · code {sessionRevoked || revokedSourceIds.has(str(obj(v.code).source_id)) ? "withheld" : str(obj(v.code).sha256).slice(0, 12) || "none"}{!!v.code && !sessionRevoked && !revokedSourceIds.has(str(obj(v.code).source_id)) && str(v.code_version) &&` @ ${str(v.code_version)}`}</span> {when(str(v.created_at))}
            </li>
          ))}
        </ol>
        {version === null ? (
          <Btn variant="quiet" disabled={sessionRevoked || anyRevoked} title={anyRevoked ? "Versions cannot be added while a source is revoked" : undefined} onClick={() => { setImageSha(null); setVersion({ text: sources.transcript?.text ?? "", code: sources.code?.text ?? "", code_version: "" }) }}>Add a new version</Btn>
        ) : (
          <div className="ws-form">
            {imageSha && <p className="ws-meta">Text for snapshot <span className="ws-mono">{imageSha.slice(0, 12)}</span></p>}
            <Field label="Transcript" required>{(i) => <textarea id={i} className="ws-input ws-textarea" rows={8} value={version.text} onChange={(e) => setVersion({ ...version, text: e.target.value })} />}</Field>
            <Field label="Code (optional, never run)">{(i) => <textarea id={i} className="ws-input ws-textarea ws-mono" rows={8} spellCheck={false} value={version.code} onChange={(e) => setVersion({ ...version, code: e.target.value })} />}</Field>
            <Field label="Code version or commit" hint="Leave blank if unknown; it will be recorded as unknown.">{(i, dsc) => <input id={i} aria-describedby={dsc} className="ws-input" value={version.code_version} onChange={(e) => setVersion({ ...version, code_version: e.target.value })} />}</Field>
            <div className="ws-row">
              <Btn disabled={busy || !version.text.trim()} onClick={() => void addVersion()}>Save version</Btn>
              <Btn variant="ghost" onClick={() => window.confirm("Discard this version draft?") && setVersion(null)}>Cancel</Btn>
            </div>
          </div>
        )}
      </section>

      <section className="ws-section" aria-labelledby="ls-exp">
        <h3 id="ls-exp" className="ws-h3">Study pack</h3>
        <p ref={previewStatus} className="ws-hint" role="status" tabIndex={-1}>{previewCleared ? "Study-pack preview cleared on return. Export again after the session refresh finishes." : ""}</p>
        <p className="ws-hint">{anyRevoked ? "Export is blocked because a source in this session was revoked." : "Markdown export is allowed only for public sessions."}</p>
        <div className="ws-row">
          <Btn variant="quiet" disabled={busy || !isPublic || anyRevoked || rec.loading || !!rec.error} onClick={() => void doExport()}>Export Markdown</Btn>
          <Btn variant="ghost" disabled={busy || sessionRevoked} onClick={() => void setPublication(isPublic ? "private" : "public")}>{isPublic ? "Make private" : "Make public"}</Btn>
        </div>
        {exported && exported.revision === r.revision && isPublic && !anyRevoked && !rec.loading && !rec.error && <pre ref={exportPreview} className="ws-code ws-export" tabIndex={0} aria-label="Exported Markdown">{exported.text}</pre>}
      </section>

      {!sessionRevoked && <RevokePanel sessionId={id} revision={r.revision} sources={sources} onRevoked={() => { exportRequest.current += 1; setExported(null); setSelection(null); setDrawer(null); void rec.reload(); void concepts.reload() }} />}

      <Drawer open={drawer !== null} title="Cited source span" onClose={() => setDrawer(null)}>
        {drawer && sources[drawer.source] && !sources[drawer.source]!.revoked && <SourceView text={sources[drawer.source]!.text} expectedHash={sources[drawer.source]!.sha256} label={drawer.source === "code" ? "Code" : "Transcript"} highlight={{ start: drawer.start, end: drawer.end }} />}
      </Drawer>
    </article>
  )
}

function RevokePanel({ sessionId, revision, sources, onRevoked }: { sessionId: string; revision: number; sources: { transcript?: SessionSource; code?: SessionSource }; onRevoked: () => void }) {
  const [open, setOpen] = useState(false)
  const [reason, setReason] = useState("")
  const [confirmed, setConfirmed] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<WsError | null>(null)
  const deps = useResource<Record<string, unknown>>(open ? `/sessions/${encodeURIComponent(sessionId)}/dependents` : null)
  useUnsaved(open && !!reason)
  const base = `/sessions/${encodeURIComponent(sessionId)}`
  const targets = (["transcript", "code"] as const).filter((role) => sources[role]?.source_id && !sources[role]!.revoked)
  const count = (k: string) => arr(obj(deps.data)[k]).length

  async function revoke(path: string) {
    setBusy(true)
    setError(null)
    try {
      await ws.post(path, { reason: reason.trim(), confirm: true }, revision)
      setReason("")
      setConfirmed(false)
      setOpen(false)
      onRevoked()
    } catch (err) {
      setError(err instanceof WsError ? err : new WsError(String(err), 0, null))
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className="ws-section" aria-labelledby="ls-revoke">
      <h3 id="ls-revoke" className="ws-h3">Revoke a source</h3>
      {!open ? (
        <>
          <p className="ws-hint">Revocation withholds source text, quotes, analysis and export, and removes dependent items from assessment and bridge use. It cannot be undone here; stored history is kept for audit.</p>
          <Btn variant="danger" onClick={() => setOpen(true)}>Review revocation impact</Btn>
        </>
      ) : (
        <div className="ws-form">
          {deps.loading && !deps.data && <Loading what="dependent records" />}
          {deps.error && <ErrorNotice error={deps.error} what="dependent records" onRetry={() => void deps.reload()} />}
          {deps.data && (
            <Notice tone="warn" title="Records affected">
              <p>{count("concept_ids")} concept(s), {count("practice_ids")} practice question(s), {count("bridge_ids")} bridge note(s) and {count("note_ids")} note(s) depend on this session.</p>
              {str(obj(deps.data).effect) && <p>{str(obj(deps.data).effect)}</p>}
            </Notice>
          )}
          <Field label="Reason" required hint="Recorded with the revocation.">{(i, dsc) => <textarea id={i} aria-describedby={dsc} className="ws-input ws-textarea" rows={3} value={reason} onChange={(e) => setReason(e.target.value)} />}</Field>
          <label className="ws-check"><input type="checkbox" checked={confirmed} onChange={(e) => setConfirmed(e.target.checked)} /> I understand dependent concepts, questions and bridge notes will stop counting.</label>
          {error && <Notice tone={error.isConflict ? "warn" : "error"} title={error.isConflict ? "Session changed elsewhere — reload before revoking" : "Revocation failed"}>{error.message}</Notice>}
          <div className="ws-row">
            {targets.map((role) => (
              <Btn key={role} variant="danger" disabled={busy || !reason.trim() || !confirmed} onClick={() => void revoke(`${base}/sources/${encodeURIComponent(sources[role]!.source_id!)}/revoke`)}>
                Revoke {role} source
              </Btn>
            ))}
            <Btn variant="danger" disabled={busy || !reason.trim() || !confirmed} onClick={() => void revoke(`${base}/revoke`)}>Revoke entire session</Btn>
            <Btn variant="ghost" disabled={busy} onClick={() => { setOpen(false); setReason(""); setConfirmed(false); setError(null) }}>Cancel</Btn>
          </div>
        </div>
      )}
    </section>
  )
}

function ConceptIndex() {
  const concepts = useResource<Rec[]>("/concepts")
  const skills = useResource<Rec[]>("/skills")
  const [q, setQ] = useState("")
  const shown = (concepts.data ?? []).filter((c) => `${str(c.data.name)} ${skillName(skills.data, str(c.data.skill_id))}`.toLowerCase().includes(q.toLowerCase()))
  return (
    <section aria-labelledby="ci" className="ws-detail">
      <h2 id="ci" className="ws-h2">Concept map</h2>
      <p className="ws-hint">Each concept shows where you met it. No overall expertise score is computed; "not assessed" is a valid state.</p>
      <Field label="Search concepts">{(i) => <input id={i} type="search" className="ws-input" value={q} onChange={(e) => setQ(e.target.value)} />}</Field>
      {concepts.error && <ErrorNotice error={concepts.error} what="concepts" />}
      {concepts.data?.length === 0 && <Empty title="No concepts yet">Open a session and select lines to record one.</Empty>}
      <ul className="ws-index">
        {shown.map((c) => (
          <li key={c.id}>
            <a className="ws-index-item" href={href("learning", str(c.data.session_id))}>
              <span className="ws-index-title">{str(c.data.name)}</span>
              <span className="ws-index-meta">{skillName(skills.data, str(c.data.skill_id)) || "no skill ID"} · <StatusTag status="exposure" label="exposure · open the practice item for review state" /></span>
            </a>
          </li>
        ))}
      </ul>
    </section>
  )
}

// UC-13 S4.2: counts of the owner's own roles only. No percentage and no claim about jobs outside them.
type DemandScope = "applied" | "saved" | "all"
interface DemandRow {
  skill_id: string
  name: string
  roles: number
  roles_total: number
  as_must: number
  requirements: number
  classifications: Record<string, number>
  gap_types: Record<string, number>
  role_ids: string[]
  window: { from: string; to: string }
}
interface Demand {
  scope: DemandScope
  roles_total: number
  unconfirmed_roles: number
  skills: DemandRow[]
  unassigned_requirements: number
}

const CLASSES = ["direct", "partial", "adjacent", "none", "unknown"]
const SCOPE_WORD: Record<DemandScope, string> = { applied: "applied ", saved: "saved ", all: "" }

function askedBy(roles: number, total: number, scope: DemandScope) {
  return `Asked by ${roles} of your ${total} ${SCOPE_WORD[scope]}role${total === 1 ? "" : "s"}`
}

function DemandView() {
  const [scope, setScope] = useState<DemandScope>("saved")
  const demand = useResource<Demand>(`/learning/demand?scope=${scope}`)
  const d = demand.data
  return (
    <section aria-labelledby="ld" className="ws-detail">
      <h2 id="ld" className="ws-h2">Skills your roles ask for</h2>
      <p className="ws-hint">Counted from the requirements you confirmed on each role and the matches you set for them.</p>
      <Segmented label="Roles" value={scope} onChange={setScope} options={[{ value: "applied", label: "Applied" }, { value: "saved", label: "Saved" }, { value: "all", label: "All roles" }]} />
      {demand.loading && !d && <Loading what="skill counts" />}
      {demand.error && <ErrorNotice error={demand.error} what="skill counts" onRetry={() => void demand.reload()} />}
      {d && d.skills.length === 0 && <Empty title="No skills counted">Add skills to the requirements of a confirmed role.</Empty>}
      {d && d.skills.length > 0 && (
        <div className="ws-table-wrap"><table className="ws-table">
          <caption className="ws-label">Requirements by classification, per skill</caption>
          <thead><tr><th scope="col">Skill</th><th scope="col">Roles</th><th scope="col">Must have</th>{CLASSES.map((c) => <th key={c} scope="col">{c}</th>)}<th scope="col">Confirmed</th></tr></thead>
          <tbody>
            {d.skills.map((s) => (
              <tr key={s.skill_id}>
                <th scope="row">{s.name}</th>
                <td>{askedBy(s.roles, s.roles_total, d.scope)}</td>
                <td>{s.as_must}</td>
                {CLASSES.map((c) => <td key={c}>{s.classifications[c] ?? 0}</td>)}
                <td>{s.window.from === s.window.to ? when(s.window.from) : `${when(s.window.from)} to ${when(s.window.to)}`}</td>
              </tr>
            ))}
          </tbody>
        </table></div>
      )}
      {d && d.unassigned_requirements > 0 && <p className="ws-meta">{d.unassigned_requirements} requirement{d.unassigned_requirements === 1 ? " has" : "s have"} no skill.</p>}
      {d && d.unconfirmed_roles > 0 && <p className="ws-meta">{d.unconfirmed_roles} role{d.unconfirmed_roles === 1 ? " is" : "s are"} not confirmed yet; {d.unconfirmed_roles === 1 ? "its" : "their"} requirements are not counted.</p>}
    </section>
  )
}

// UC-13 S4.9: concepts due for a revisit, oldest first. A due concept keeps its stage; time never lowers it.
interface Due {
  items: Rec[]
  message: string | null
}

function DueView() {
  const due = useResource<Due>("/learning/due?limit=10")
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<WsError | null>(null)
  const items = due.data?.items ?? []

  async function revisit(conceptId: string, body: { action: "snooze"; days: number } | { action: "pause" }) {
    setBusy(true)
    setError(null)
    try {
      await ws.post(`/concepts/${encodeURIComponent(conceptId)}/revisit`, body)
      void due.reload()
    } catch (err) {
      setError(err instanceof WsError ? err : new WsError(String(err), 0, null))
    } finally {
      setBusy(false)
    }
  }

  return (
    <section aria-labelledby="lr" className="ws-detail">
      <h2 id="lr" className="ws-h2">Due to revisit</h2>
      {due.loading && !due.data && <Loading what="revisits" />}
      {due.error && <ErrorNotice error={due.error} what="revisits" onRetry={() => void due.reload()} />}
      {due.data?.message && <p className="ws-hint" role="status">{due.data.message}</p>}
      {due.data && items.length === 0 && <Empty title="Nothing due" />}
      {error && <Notice tone="error" title="Not changed">{error.message}</Notice>}
      <ul className="ws-index">
        {items.map((c) => (
          <li key={c.id} className="ws-index-item">
            <a className="ws-index-title" href={href("learning", str(c.data.session_id))}>{str(c.data.name)}</a>
            <span className="ws-index-meta">
              Due {when(str(obj(c.data.revisit).due_at))}{" "}
              <Btn variant="ghost" disabled={busy} onClick={() => void revisit(c.id, { action: "snooze", days: 1 })}>Snooze 1 day</Btn>{" "}
              <Btn variant="ghost" disabled={busy} onClick={() => void revisit(c.id, { action: "pause" })}>Pause</Btn>
            </span>
          </li>
        ))}
      </ul>
    </section>
  )
}

function LandingTabs() {
  const [tab, setTab] = useState<"overview" | "plan" | "progress">("overview")
  return (
    <>
      <Segmented label="View" value={tab} onChange={setTab} options={[{ value: "overview", label: "Concepts and demand" }, { value: "plan", label: "Plan" }, { value: "progress", label: "Progress" }]} />
      {tab === "plan" ? <PlanView /> : tab === "progress" ? <><ProgressView /><AskPanel /></> : <><DueView /><ConceptIndex /><DemandView /></>}
    </>
  )
}

type PlanStatus = "proposed" | "active" | "paused" | "done"
type NextStep = "diagnose" | "learn" | "practise" | "revisit"
interface PlanItem {
  skill_id: string
  name: string
  reason: string
  next_step: NextStep
  status: PlanStatus
  note?: string
}
interface LearningPlan {
  plan: WsRecord<{ weekly_minutes: number; items: PlanItem[] }> | null
  proposals: PlanItem[]
}
type PlanEntry = { skill_id: string; status: PlanStatus }

const NEXT_STEP: Record<NextStep, string> = { diagnose: "Diagnose", learn: "Learn", practise: "Practise", revisit: "Revisit" }
const DEFAULT_WEEKLY_MINUTES = 180
const MAX_WEEKLY_MINUTES = 10080

function PlanView() {
  const plan = useResource<LearningPlan>("/learning/plan")
  const [minutes, setMinutes] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<WsError | null>(null)
  const p = plan.data
  const items = p?.plan?.data.items ?? []
  const saved = p?.plan?.data.weekly_minutes ?? DEFAULT_WEEKLY_MINUTES
  const weekly = minutes ?? String(saved)
  const valid = /^\d+$/.test(weekly) && Number(weekly) <= MAX_WEEKLY_MINUTES
  const entries: PlanEntry[] = items.map((it) => ({ skill_id: it.skill_id, status: it.status }))
  useUnsaved(minutes !== null && minutes !== String(saved))

  async function save(weeklyMinutes: number, next: PlanEntry[]) {
    setBusy(true)
    setError(null)
    try {
      await ws.put("/learning/plan", { weekly_minutes: weeklyMinutes, items: next }, p?.plan?.revision)
      await plan.reload()
      return true
    } catch (err) {
      const e = err instanceof WsError ? err : new WsError(String(err), 0, null)
      setError(e)
      if (e.isConflict) void plan.reload()
      return false
    } finally {
      setBusy(false)
    }
  }

  async function saveWeekly() {
    if (await save(Number(weekly), entries)) setMinutes(null)
  }

  return (
    <section aria-labelledby="lp" className="ws-detail">
      <h2 id="lp" className="ws-h2">Learning plan</h2>
      {plan.loading && !p && <Loading what="the learning plan" />}
      {plan.error && <ErrorNotice error={plan.error} what="the learning plan" onRetry={() => void plan.reload()} />}
      {p && (
        <>
          <Field label="Weekly time (minutes)">
            {(fid) => <input id={fid} className="ws-input" type="number" inputMode="numeric" min={0} max={MAX_WEEKLY_MINUTES} step={1} value={weekly} onChange={(e) => setMinutes(e.target.value)} />}
          </Field>
          <Btn variant="quiet" disabled={busy || !valid || Number(weekly) === saved} onClick={() => void saveWeekly()}>Save weekly time</Btn>
          {error && <Notice tone={error.isConflict ? "warn" : "error"} title="Plan not saved">{error.message}</Notice>}
          <h3 className="ws-h3">Your plan</h3>
          {items.length === 0 && <Empty title="Nothing planned">Add a proposed skill below.</Empty>}
          <ol className="ws-plain">
            {items.map((it, i) => (
              <li key={it.skill_id}>
                <p>{it.name} <StatusTag status={it.status} /></p>
                <p className="ws-meta">{it.reason} · Next: {NEXT_STEP[it.next_step]}</p>
                {it.note && <p className="ws-hint">{it.note}</p>}
                <div className="ws-row">
                  <Btn variant="ghost" disabled={busy || i === 0} onClick={() => { const n = [...entries]; [n[i - 1], n[i]] = [n[i], n[i - 1]]; void save(saved, n) }} aria-label={`Move ${it.name} up`}>Up</Btn>
                  <Btn variant="ghost" disabled={busy || i === items.length - 1} onClick={() => { const n = [...entries]; [n[i + 1], n[i]] = [n[i], n[i + 1]]; void save(saved, n) }} aria-label={`Move ${it.name} down`}>Down</Btn>
                  {(it.status === "active" || it.status === "paused") && (
                    <Btn variant="quiet" disabled={busy} onClick={() => void save(saved, entries.map((e, j): PlanEntry => (j === i ? { ...e, status: it.status === "paused" ? "active" : "paused" } : e)))}>
                      {it.status === "paused" ? "Resume" : "Pause"}
                    </Btn>
                  )}
                </div>
              </li>
            ))}
          </ol>
          <h3 className="ws-h3">Proposed from your saved roles</h3>
          {p.proposals.length === 0 && <p className="ws-hint">No other skill has a study gap on a saved role.</p>}
          <ol className="ws-plain">
            {p.proposals.map((s) => (
              <li key={s.skill_id}>
                <p>{s.name}</p>
                <p className="ws-meta">{s.reason} · Next: {NEXT_STEP[s.next_step]}</p>
                {s.note && <p className="ws-hint">{s.note}</p>}
                <Btn variant="quiet" disabled={busy} onClick={() => void save(saved, [...entries, { skill_id: s.skill_id, status: "active" }])}>Add to plan</Btn>
              </li>
            ))}
          </ol>
        </>
      )}
    </section>
  )
}
