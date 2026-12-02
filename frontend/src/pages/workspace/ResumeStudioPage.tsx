import { useEffect, useMemo, useRef, useState } from "react"
import { useResource } from "@/hooks/useResource"
import { useUnsaved } from "@/hooks/useUnsaved"
import { href, navigate } from "@/hooks/useHashRoute"
import { arr, evidenceTitle, obj, reasonText, recordStatus, str, when, ws, WsError, type WsRecord } from "@/lib/workspace"
import { Btn, Empty, ErrorNotice, Field, Loading, Notice, PageHeader, RecordMeta, SaveState, Segmented, StatusTag, type SaveStatus } from "@/components/workspace/ui"
import { ResumePreview } from "@/pages/workspace/ResumePreview"
import { ResumeReview } from "@/pages/workspace/ResumeReview"

type Rec = WsRecord<Record<string, unknown>>

// Mirrors the release gate (decision D-12): a changed heading must be a standard label; a changed line must cite a
// usable fact and every number in it must come from the original line or a cited fact. The title is never printed.
const STANDARD_TITLES = ["Resume", "Résumé", "Curriculum Vitae", "CV"]
const STANDARD_HEADINGS = ["Summary", "Professional Summary", "Experience", "Professional Experience", "Work Experience", "Employment History", "Education", "Skills", "Technical Skills", "Core Competencies", "Certifications", "Projects", "Publications", "Awards", "Languages", "Volunteering", "Contact"]
const TITLE_HINT = "The title is your private label and is not printed."
const HEADING_HINT = "A changed heading must be a standard label such as Experience or Skills."

// Approved public wording of linked facts: offered as a ready-made choice, not required by the gate.
function approvedWordings(factIds: string[], byId: Map<string, Rec>): { id: string; wording: string }[] {
  return factIds.flatMap((fid) => {
    const e = byId.get(fid)
    if (!e || recordStatus(e.data) !== "approved" || str(e.data.publication) !== "public" || e.data.public_wording_approved !== true) return []
    const wording = str(e.data.approved_public_wording)
    return wording ? [{ id: fid, wording }] : []
  })
}

function HeadingOptions({ id }: { id: string }) {
  return <datalist id={id}>{STANDARD_HEADINGS.map((h) => <option key={h} value={h} />)}</datalist>
}

export interface Section {
  id: string
  heading: string
  original_text: string
  selected_text: string
  fact_ids: string[]
  decision: string | null
  proposed_text?: string
  proposal_reason?: string
  // Present on drafts migrated from an earlier review (UC-01); stored server-side and kept on save.
  alternatives: Alternative[]
  needs_resolution: boolean
  legacy: LegacySection | null
  // UC-09 S1.4: questions AI asked instead of writing a claim; stored server-side and kept on save.
  open_questions: OpenQuestion[]
}

export interface OpenQuestion {
  id: string
  text: string
  serves: number[]
}

export interface Alternative {
  id: string
  text: string
  score: number | null
  origin: string
  needs_input: boolean
  serves: number[]
}

export interface LegacySection {
  label: string
  why: string
  question: string
  resolution: string
  raw: string
}

function legacyOf(value: unknown): LegacySection | null {
  if (!value || typeof value !== "object") return null
  const l = obj(value)
  const choice = obj(l.choice)
  const raw = choice.raw
  return {
    label: str(l.label),
    why: str(l.why),
    question: str(l.question),
    resolution: str(choice.resolution),
    raw: raw == null ? "" : typeof raw === "string" ? raw : JSON.stringify(raw),
  }
}

function alternativesOf(value: unknown): Alternative[] {
  return arr(value).map(obj).filter((a) => str(a.text)).map((a) => ({
    id: str(a.id),
    text: str(a.text),
    score: typeof a.score === "number" ? a.score : null,
    origin: str(a.origin),
    needs_input: a.needs_input === true,
    serves: arr(a.serves).map(Number).filter(Number.isInteger),
  }))
}

function openQuestionsOf(value: unknown): OpenQuestion[] {
  return arr(value).map(obj).filter((q) => str(q.text)).map((q) => ({
    id: str(q.id), text: str(q.text), serves: arr(q.serves).map(Number).filter(Number.isInteger),
  }))
}

const CHOICE_NOTE: Record<string, string> = {
  resolved: "Restored from your earlier review. Confirm it with a decision.",
  inferred_from_legacy_flag: "Selected from a tick in your earlier review. Confirm it with a decision.",
  needs_resolution: "Your earlier choice can't be restored without guessing, so the original is shown. Pick again.",
}

const UNPLACED_REASON: Record<string, string> = {
  anchor_not_found: "its line is no longer in the base résumé",
  anchor_ambiguous: "its line appears more than once",
  anchor_not_line_aligned: "it edits only part of a line",
  anchor_overlap: "another suggestion already covers this line",
  new_line_not_migrated: "it adds a new line",
}

function sectionTitle(s: Section): string {
  if (s.heading) return s.heading
  if (s.legacy?.label) return s.legacy.label
  const first = s.original_text.split("\n").find((l) => l.trim()) ?? ""
  return first ? (first.length > 60 ? `${first.slice(0, 57)}…` : first) : "Untitled section"
}

export function sectionsOf(data: Record<string, unknown>): Section[] {
  return arr(data.sections).map(obj).map((s) => ({
    id: str(s.id),
    heading: str(s.heading),
    original_text: str(s.original_text),
    selected_text: typeof s.selected_text === "string" ? s.selected_text : str(s.original_text),
    fact_ids: arr(s.fact_ids).map(String),
    // A null decision means "not yet decided"; it must not be shown as Keep.
    decision: typeof s.decision === "string" ? s.decision : null,
    proposed_text: typeof s.proposed_text === "string" ? s.proposed_text : undefined,
    proposal_reason: str(s.proposal_reason) || str(s.reason) || undefined,
    alternatives: alternativesOf(s.alternatives),
    needs_resolution: s.needs_resolution === true,
    legacy: legacyOf(s.legacy),
    open_questions: openQuestionsOf(s.open_questions),
  }))
}

export function ResumeStudioPage({ id, sub }: { id?: string; sub?: string }) {
  if (id === "new") return <NewResume opportunityId={sub} />
  if (id && sub === "preview") return <ResumePreview key={id} id={id} />
  if (id && sub === "compare") return <ResumeCompare id={id} />
  if (id) return <ResumeReview key={id} id={id} />
  return <ResumeList />
}

function ResumeList() {
  const list = useResource<Rec[]>("/resumes")
  const opps = useResource<Rec[]>("/opportunities")
  const oppTitle = (oid: string) => {
    const o = opps.data?.find((x) => x.id === oid)
    return o ? `${str(o.data.title)} — ${str(o.data.company)}` : oid
  }
  return (
    <>
      <PageHeader
        eyebrow="Resume Studio"
        title="Drafts, candidates, releases"
        lede="Your original wording is the default everywhere. Changes are yours, saved exactly, and a document is only downloadable after you approve a validated render."
        actions={<a className="ws-btn ws-btn--primary" href={href("resumes", "new")}>New draft</a>}
      />
      {list.loading && !list.data && <Loading what="résumé drafts" />}
      {list.error && <ErrorNotice error={list.error} what="résumé drafts" onRetry={() => void list.reload()} />}
      {list.data?.length === 0 && (
        <Empty title="No drafts yet">
          Drafts start from a confirmed role. <a href={href("opportunities")}>Confirm a role</a> first, or start a <a href={href("resumes", "new")}>new draft</a>.
        </Empty>
      )}
      {list.data && list.data.length > 0 && (
        <table className="ws-table">
          <caption className="ws-sr">Résumé drafts</caption>
          <thead>
            <tr>
              <th scope="col">Draft</th>
              <th scope="col">Role</th>
              <th scope="col">Status</th>
              <th scope="col">Revision</th>
              <th scope="col">Updated</th>
            </tr>
          </thead>
          <tbody>
            {list.data.map((r) => (
              <tr key={r.id}>
                <th scope="row"><a href={href("resumes", r.id)}>{str(r.data.title, "Untitled draft")}</a></th>
                <td>{oppTitle(str(obj(r.data.opportunity).id) || str(r.data.opportunity_id))}</td>
                <td><StatusTag status={obj(r.data.release).candidate_id || obj(r.data.released).candidate_id ? "released" : recordStatus(r.data)} /></td>
                <td className="ws-mono">{r.revision}</td>
                <td>{when(r.updated_at)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </>
  )
}

interface NewSection {
  heading: string
  original_text: string
  fact_ids: string[]
}

function NewResume({ opportunityId }: { opportunityId?: string }) {
  const opps = useResource<Rec[]>("/opportunities")
  const evidence = useResource<Rec[]>("/evidence")
  const masters = useResource<Rec[]>("/masters")
  const [opp, setOpp] = useState(opportunityId ?? "")
  const [title, setTitle] = useState("Resume")
  const [sections, setSections] = useState<NewSection[]>([{ heading: "", original_text: "", fact_ids: [] }])
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<WsError | null>(null)
  const dirty = title !== "Resume" || sections.some((s) => s.heading || s.original_text)
  useUnsaved(dirty && !busy)

  const confirmed = (opps.data ?? []).filter((o) => ["confirmed", "stale"].includes(recordStatus(o.data)))
  const approved = (evidence.data ?? []).filter((e) => recordStatus(e.data) === "approved")
  const set = (i: number, patch: Partial<NewSection>) => setSections(sections.map((s, j) => (j === i ? { ...s, ...patch } : s)))
  const valid = opp && title.trim() && sections.length > 0 && sections.every((s) => s.original_text.trim())

  // UC-04: pre-fill from a master résumé brought over from proofcv; the text stays exactly as stored.
  const startFromMaster = (id: string) => {
    const m = (masters.data ?? []).find((x) => x.id === id)
    if (!m) return
    if (dirty && !window.confirm("Replace the sections you've entered with this master résumé?")) return
    const parsed = arr(m.data.sections).map(obj).map((s) => ({ heading: str(s.heading), original_text: str(s.original_text), fact_ids: [] as string[] }))
    if (parsed.length > 0) setSections(parsed)
  }

  async function submit(e: React.FormEvent) {
    e.preventDefault()
    setBusy(true)
    setError(null)
    try {
      const r = await ws.post<Rec>("/resumes", {
        opportunity_id: opp,
        title: title.trim(),
        sections: sections.map((s, i) => ({ id: `section-${i + 1}`, heading: s.heading.trim(), original_text: s.original_text, fact_ids: s.fact_ids })),
      })
      setSections([])
      setTitle("")
      navigate(href("resumes", r.id))
    } catch (err) {
      setError(err instanceof WsError ? err : new WsError(String(err), 0, null))
    } finally {
      setBusy(false)
    }
  }

  return (
    <>
      <PageHeader eyebrow="Resume Studio · new draft" title="Start from your own words" lede="Pick the job and the master résumé to start from. You then review it line by line with the page beside you, and AI can suggest versions." />
      <QuickStart roles={confirmed} masters={masters.data ?? []} initialRole={opp} />
      <details className="ws-details ws-section">
        <summary>Or paste sections by hand</summary>
      <form className="ws-form ws-section" onSubmit={submit}>
        {opps.error && <ErrorNotice error={opps.error} what="roles" />}
        <Field label="Confirmed role" required hint={confirmed.length === 0 && opps.data ? "No confirmed roles yet — confirm requirements on a role first." : undefined}>
          {(i, d) => (
            <select id={i} aria-describedby={d} className="ws-input" value={opp} onChange={(e) => setOpp(e.target.value)} required>
              <option value="">Choose a role…</option>
              {confirmed.map((o) => (
                <option key={o.id} value={o.id}>{str(o.data.title)} — {str(o.data.company)}</option>
              ))}
            </select>
          )}
        </Field>
        {(masters.data ?? []).length > 0 && (
          <Field label="Start from a master résumé" hint="Fills the sections below with that master's text, unchanged. You can still edit, add or remove sections.">
            {(i, d) => (
              <select id={i} aria-describedby={d} className="ws-input" defaultValue="" onChange={(e) => { startFromMaster(e.target.value); e.target.value = "" }}>
                <option value="">Choose a master…</option>
                {(masters.data ?? []).map((m) => (
                  <option key={m.id} value={m.id}>{str(m.data.name)} ({arr(m.data.sections).length} sections)</option>
                ))}
              </select>
            )}
          </Field>
        )}
        <Field label="Document title" required hint={TITLE_HINT}>{(i, d) => <input id={i} aria-describedby={d} className="ws-input" list="ws-titles" value={title} onChange={(e) => setTitle(e.target.value)} required />}</Field>
        <datalist id="ws-titles">{STANDARD_TITLES.map((t) => <option key={t} value={t} />)}</datalist>
        <HeadingOptions id="ws-headings" />
        <Notice tone="info" title="What release accepts">A line you change must be linked to at least one of your facts, and every number in it must appear in your original line or in a linked fact. Lines you keep are your own wording. You can still draft anything; the gate explains what blocks release.</Notice>
        <ol className="ws-req-list">
          {sections.map((s, i) => (
            <li key={i} className="ws-req-item">
              <Field label={`Section ${i + 1} heading`} hint={HEADING_HINT}>{(fid, d) => <input id={fid} aria-describedby={d} className="ws-input" list="ws-headings" value={s.heading} onChange={(e) => set(i, { heading: e.target.value })} />}</Field>
              <Field label="Original text" required hint="Stored verbatim as the original.">{(fid, d) => <textarea id={fid} aria-describedby={d} className="ws-input ws-textarea" rows={5} value={s.original_text} onChange={(e) => set(i, { original_text: e.target.value })} />}</Field>
              <fieldset className="ws-fieldset">
                <legend className="ws-label">Linked approved evidence</legend>
                {approved.length === 0 && <p className="ws-unknown">No approved evidence yet.</p>}
                {approved.map((e) => (
                  <label key={e.id} className="ws-check">
                    <input type="checkbox" checked={s.fact_ids.includes(e.id)} onChange={(ev) => set(i, { fact_ids: ev.target.checked ? [...s.fact_ids, e.id] : s.fact_ids.filter((x) => x !== e.id) })} />
                    {evidenceTitle(e)}
                  </label>
                ))}
              </fieldset>
              {sections.length > 1 && <Btn variant="danger" onClick={() => setSections(sections.filter((_, j) => j !== i))}>Remove section</Btn>}
            </li>
          ))}
        </ol>
        <Btn variant="quiet" onClick={() => setSections([...sections, { heading: "", original_text: "", fact_ids: [] }])}>Add section</Btn>
        {error && <Notice tone="error" title="Draft not created — your text is still here">{error.message}</Notice>}
        <div className="ws-row">
          <Btn type="submit" disabled={busy || !valid}>{busy ? "Creating…" : "Create draft"}</Btn>
          <a className="ws-btn ws-btn--ghost" href={href("resumes")}>Cancel</a>
        </div>
      </form>
      </details>
    </>
  )
}

function QuickStart({ roles, masters, initialRole }: { roles: Rec[]; masters: Rec[]; initialRole: string }) {
  const [role, setRole] = useState(initialRole)
  const [picked, setMaster] = useState("")
  const master = picked || (masters[0]?.id ?? "")
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [existing, setExisting] = useState<string | null>(null)
  async function start(fresh = false) {
    setBusy(true)
    setError(null)
    try {
      const r = await ws.post<Rec & { created?: boolean }>("/resumes/from-master", { opportunity_id: role, master_id: master, new: fresh })
      if (r.created === false) {
        // A repeat click opens the draft you already have for this job and master (UC-09 S1.4).
        setExisting(r.id)
        return
      }
      navigate(href("resumes", r.id))
    } catch (err) {
      setError(err instanceof WsError ? err.message : String(err))
    } finally {
      setBusy(false)
    }
  }
  return (
    <section className="ws-section ws-quick" aria-labelledby="quick">
      <h2 id="quick" className="ws-h2">Quick start</h2>
      {roles.length === 0 ? (
        <Notice tone="info" title="First add the job">Paste the job link in <a href={href("opportunities")}>Opportunities</a> and confirm its requirements; then come back here.</Notice>
      ) : (
        <div className="ws-row ws-quick-row">
          <label className="ws-label">Job
            <select className="ws-input" value={role} onChange={(e) => setRole(e.target.value)}>
              <option value="">Choose a job…</option>
              {roles.map((o) => <option key={o.id} value={o.id}>{str(o.data.company)} — {str(o.data.title)}</option>)}
            </select>
          </label>
          <label className="ws-label">Start from
            <select className="ws-input" value={master} onChange={(e) => setMaster(e.target.value)}>
              {masters.map((m) => <option key={m.id} value={m.id}>{str(m.data.name)}</option>)}
            </select>
          </label>
          <Btn disabled={busy || !role || !master} onClick={() => void start()}>{busy ? "Creating…" : "Start review"}</Btn>
        </div>
      )}
      {existing && (
        <Notice tone="info" title="You already have a draft for this job from this master">
          <a href={href("resumes", existing)}>Open it</a>{" "}
          <Btn variant="quiet" disabled={busy} onClick={() => { setExisting(null); void start(true) }}>Start another draft</Btn>
        </Notice>
      )}
      {error && <Notice tone="error" title="Draft not created">{error}</Notice>}
    </section>
  )
}

const DECISIONS = [
  { value: "keep", label: "Keep original" },
  { value: "edit", label: "Edit" },
  { value: "accept", label: "Accept proposal" },
  { value: "reject", label: "Reject change" },
  { value: "defer", label: "Defer" },
]

function same(a: Section, b: Section) {
  return a.selected_text === b.selected_text && a.decision === b.decision && a.fact_ids.join() === b.fact_ids.join() && a.heading === b.heading
}

export type DiffPart = { kind: "same" | "removed" | "added"; text: string }

const DIFF_CELL_LIMIT = 250_000

// Whitespace runs are tokens so trailing/inner spacing changes stay visible; parts concatenate back to the exact inputs.
export function diffText(before: string, after: string): DiffPart[] {
  if (before === after) return before ? [{ kind: "same", text: before }] : []
  const a = before.split(/(\s+)/).filter((t) => t !== "")
  const b = after.split(/(\s+)/).filter((t) => t !== "")
  const parts: DiffPart[] = []
  const push = (kind: DiffPart["kind"], text: string) => {
    const last = parts[parts.length - 1]
    if (last && last.kind === kind) last.text += text
    else parts.push({ kind, text })
  }
  if (a.length * b.length > DIFF_CELL_LIMIT) {
    if (before) push("removed", before)
    if (after) push("added", after)
    return parts
  }
  const lcs = Array.from({ length: a.length + 1 }, () => new Uint32Array(b.length + 1))
  for (let i = a.length - 1; i >= 0; i--) for (let j = b.length - 1; j >= 0; j--) lcs[i][j] = a[i] === b[j] ? lcs[i + 1][j + 1] + 1 : Math.max(lcs[i + 1][j], lcs[i][j + 1])
  let i = 0
  let j = 0
  while (i < a.length && j < b.length) {
    if (a[i] === b[j]) {
      push("same", a[i++])
      j++
    } else if (lcs[i + 1][j] >= lcs[i][j + 1]) push("removed", a[i++])
    else push("added", b[j++])
  }
  while (i < a.length) push("removed", a[i++])
  while (j < b.length) push("added", b[j++])
  return parts
}

const MARK = { outline: "1px dashed currentColor" }

function DiffView({ before, after }: { before: string; after: string }) {
  const parts = diffText(before, after)
  if (parts.length === 0) return <p className="ws-unknown">Empty in both</p>
  return (
    <p className="ws-prose" style={{ whiteSpace: "pre-wrap" }}>
      {parts.map((p, k) =>
        p.kind === "same" ? (
          <span key={k}>{p.text}</span>
        ) : p.kind === "removed" ? (
          <del key={k} style={MARK}><span className="ws-sr">only in prior revision: </span>{p.text}</del>
        ) : (
          <ins key={k} style={MARK}><span className="ws-sr">only in current revision: </span>{p.text}</ins>
        ),
      )}
    </p>
  )
}

interface HistoryEntry {
  revision: number
  created_at: string
  change: string
  restored_from_revision: number | null
  is_current: boolean
  restorable: boolean
  restore_blocked_reason: string | null
  title: string
  sections: Section[]
}

interface HistoryPage {
  current_revision: number
  total: number
  truncated: boolean
  revisions: HistoryEntry[]
}

const CHANGE_LABEL: Record<string, string> = { created: "Created", edited: "Edited", restored: "Restored", release_recorded: "Release recorded", metadata: "Metadata" }

function RevisionHistory({ resumeId, current, dirty, busy, onRestore, onLoadLatest }: {
  resumeId: string
  current: Rec
  dirty: boolean
  busy: boolean
  onRestore: (target: number, revision: number) => Promise<WsError | null>
  onLoadLatest: () => void
}) {
  const hist = useResource<HistoryPage>(`/resumes/${encodeURIComponent(resumeId)}/history`)
  const [selected, setSelected] = useState<number | null>(null)
  const [error, setError] = useState<WsError | null>(null)
  const { reload } = hist
  const listed = hist.data?.current_revision
  useEffect(() => {
    if (listed !== undefined && listed < current.revision) void reload()
  }, [listed, current.revision, reload])

  const page = hist.data
  const fresh = page?.current_revision === current.revision
  const entry = page?.revisions.find((x) => x.revision === selected)
  const currentSections = sectionsOf(current.data)
  const currentTitle = str(current.data.title)

  async function restore(target: number) {
    const revision = current.revision
    if (!window.confirm(`Restore revision ${target} as new draft revision ${revision + 1}? Revision ${revision} and all earlier revisions stay in history; releases are not changed.`)) return
    setError(null)
    const failed = await onRestore(target, revision)
    if (!failed) return setSelected(null)
    setError(failed)
    void reload()
  }

  return (
    <details className="ws-details ws-section">
      <summary>Revision history{page ? ` (${page.total})` : ""}</summary>
      {hist.loading && !page && <Loading what="revision history" />}
      {hist.error && <ErrorNotice error={hist.error} what="revision history" onRetry={() => void reload()} />}
      {page && !fresh && (
        <Notice tone="warn" title={`History lists revision ${page.current_revision}; this page shows revision ${current.revision}`}>
          <div className="ws-row">
            {page.current_revision > current.revision ? (
              <Btn variant="quiet" disabled={dirty} onClick={onLoadLatest}>Load latest revision</Btn>
            ) : (
              <Btn variant="quiet" onClick={() => void reload()}>Refresh history</Btn>
            )}
          </div>
        </Notice>
      )}
      {page && (
        <table className="ws-table">
          <caption className="ws-sr">Saved revisions, newest first</caption>
          <thead>
            <tr>
              <th scope="col">Revision</th>
              <th scope="col">Saved</th>
              <th scope="col">Change</th>
              <th scope="col">Title</th>
              <th scope="col">Undecided</th>
              <th scope="col"><span className="ws-sr">Actions</span></th>
            </tr>
          </thead>
          <tbody>
            {page.revisions.map((x) => (
              <tr key={x.revision} aria-current={x.revision === selected ? "true" : undefined}>
                <th scope="row" className="ws-mono">{x.revision}{x.is_current ? " (current)" : ""}</th>
                <td>{when(x.created_at)}</td>
                <td>{CHANGE_LABEL[x.change] ?? x.change}{x.restored_from_revision ? ` from ${x.restored_from_revision}` : ""}</td>
                <td>{x.title}</td>
                <td>{x.sections.filter((s) => s.decision === null).length}</td>
                <td>{!x.is_current && <Btn variant="quiet" aria-pressed={x.revision === selected} onClick={() => (setError(null), setSelected(x.revision === selected ? null : x.revision))}>Compare</Btn>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {page?.truncated && <p className="ws-meta">Showing the latest {page.revisions.length} of {page.total} revisions.</p>}
      {entry && (
        <section className="ws-section" aria-label={`Revision ${entry.revision} compared with current revision ${current.revision}`}>
          <h2 className="ws-h3">Revision {entry.revision} → current revision {current.revision}</h2>
          <p className="ws-meta"><del style={MARK}>prior revision only</del> · <ins style={MARK}>current revision only</ins></p>
          <p className="ws-label">Title</p>
          <DiffView before={entry.title} after={currentTitle} />
          <ol className="ws-plain">
            {sectionsOf({ sections: entry.sections }).map((s) => {
              const now = currentSections.find((c) => c.id === s.id)
              return (
                <li key={s.id}>
                  <p className="ws-label">{s.heading || "Untitled section"} <span className="ws-mono">{s.id}</span></p>
                  {now && now.heading !== s.heading && <div className="ws-meta">Heading: <DiffView before={s.heading} after={now.heading} /></div>}
                  <p className="ws-meta">Decision: {s.decision ?? "undecided"} → {now ? now.decision ?? "undecided" : "section missing"}</p>
                  {now ? <DiffView before={s.selected_text} after={now.selected_text} /> : <p className="ws-prose" style={{ whiteSpace: "pre-wrap" }}>{s.selected_text}</p>}
                </li>
              )
            })}
          </ol>
          {!entry.restorable && entry.restore_blocked_reason && <Notice tone="blocked" title="Cannot restore this revision">{entry.restore_blocked_reason}</Notice>}
          {dirty && <p className="ws-hint" role="status">Save or discard your unsaved changes before restoring.</p>}
          {error && (
            <Notice tone="error" title={error.isConflict ? "The draft changed elsewhere — nothing was restored" : "Restore failed — nothing was changed"}>
              <p>{error.message}{error.status ? ` (HTTP ${error.status})` : ""}</p>
              {error.isConflict && <Btn variant="quiet" disabled={dirty} onClick={onLoadLatest}>Load latest revision</Btn>}
            </Notice>
          )}
          <div className="ws-row">
            <Btn disabled={!entry.restorable || !fresh || dirty || busy} onClick={() => void restore(entry.revision)}>Restore as new draft</Btn>
          </div>
        </section>
      )}
    </details>
  )
}

function ResumeCompare({ id }: { id: string }) {
  const rec = useResource<Rec>(`/resumes/${encodeURIComponent(id)}`)
  const evidence = useResource<Rec[]>("/evidence")
  const [drafts, setDrafts] = useState<Record<string, Section>>({})
  const [title, setTitle] = useState<string | null>(null)
  const [save, setSave] = useState<SaveStatus>({ state: "idle" })
  const [conflictRevision, setConflictRevision] = useState<number | null>(null)
  const [pane, setPane] = useState<"both" | "original" | "selected">("both")

  const server = useMemo(() => (rec.data ? sectionsOf(rec.data.data) : []), [rec.data])
  const current = server.map((s) => drafts[s.id] ?? s)
  const changed = current.filter((s, i) => !same(s, server[i])).length
  const undecided = current.filter((s) => s.decision === null).length
  const titleChanged = title !== null && title !== str(rec.data?.data.title)
  const dirty = changed > 0 || titleChanged
  useUnsaved(dirty)
  const [restoring, setRestoring] = useState(false)
  const dirtyRef = useRef(dirty)
  dirtyRef.current = dirty

  useEffect(() => {
    if (dirty && (save.state === "idle" || save.state === "saved")) setSave({ state: "dirty" })
  }, [dirty, save.state])

  if (rec.loading && !rec.data) return <Loading what="the draft" />
  if (rec.error && !rec.data) return <ErrorNotice error={rec.error} what="this draft" onRetry={() => void rec.reload()} />
  if (!rec.data) return null
  const r = rec.data
  const d = r.data
  const evidenceById = new Map((evidence.data ?? []).map((e) => [e.id, e]))
  const approved = (evidence.data ?? []).filter((e) => recordStatus(e.data) === "approved")

  const edit = (s: Section, patch: Partial<Section>) => setDrafts({ ...drafts, [s.id]: { ...s, ...patch } })
  const decide = (s: Section, decision: string) => {
    if (decision === "keep" || decision === "reject") edit(s, { decision, selected_text: s.original_text })
    else if (decision === "accept" && s.proposed_text !== undefined) edit(s, { decision, selected_text: s.proposed_text })
    else edit(s, { decision })
  }

  async function persist(revision: number) {
    setSave({ state: "saving" })
    try {
      const body: Record<string, unknown> = {
        sections: current.map((s) => ({ id: s.id, heading: s.heading, original_text: s.original_text, selected_text: s.selected_text, fact_ids: s.fact_ids, decision: s.decision })),
      }
      if (titleChanged) body.title = (title ?? "").trim()
      const sent = new Map(current.map((s) => [s.id, s]))
      const sentTitle = title
      const next = await ws.patch<Rec>(`/resumes/${encodeURIComponent(id)}`, body, revision)
      rec.replace(next)
      // Only drop drafts that were saved; edits typed while the save was in flight stay unsaved.
      setDrafts((prev) => Object.fromEntries(Object.entries(prev).filter(([sid, s]) => !sent.has(sid) || !same(s, sent.get(sid)!))))
      setTitle((prev) => (prev === sentTitle ? null : prev))
      setConflictRevision(null)
      setSave({ state: "saved", revision: next.revision })
    } catch (err) {
      const e = err instanceof WsError ? err : new WsError(String(err), 0, null)
      if (e.isConflict) {
        const m = /current revision is (\d+)/.exec(e.message)
        setConflictRevision(m ? Number(m[1]) : null)
        setSave({ state: "conflict", message: "the draft was saved elsewhere. Your edits are still here." })
      } else {
        setSave({ state: "failed", message: `${e.message}${e.status ? ` (HTTP ${e.status})` : ""}. Your edits are still here.` })
      }
    }
  }

  async function restoreRevision(target: number, revision: number): Promise<WsError | null> {
    setRestoring(true)
    try {
      const next = await ws.post<Rec>(`/resumes/${encodeURIComponent(id)}/restore`, { target_revision: target }, revision)
      // Edits typed while the request was in flight are kept and resolved through the conflict flow, never replaced.
      if (dirtyRef.current) {
        setConflictRevision(next.revision)
        setSave({ state: "conflict", message: `revision ${target} was restored as revision ${next.revision} while you were editing. Your edits are still here.` })
      } else {
        rec.replace(next)
        setConflictRevision(null)
        setSave({ state: "saved", revision: next.revision })
      }
      return null
    } catch (err) {
      return err instanceof WsError ? err : new WsError(String(err), 0, null)
    } finally {
      setRestoring(false)
    }
  }

  async function overwrite() {
    const latest = await ws.get<Rec>(`/resumes/${encodeURIComponent(id)}`).catch(() => null)
    if (!latest) return
    const latestSections = sectionsOf(latest.data)
    const mine = new Map(current.filter((s, i) => !same(s, server[i])).map((s) => [s.id, s]))
    // UC-09 S1.6: only sections where my text, decision or heading differs from the latest revision are reapplied.
    const differing = latestSections.filter((s) => {
      const m = mine.get(s.id)
      return m && (m.selected_text !== s.selected_text || m.decision !== s.decision || m.heading !== s.heading)
    })
    const names = differing.map((s) => `• ${sectionTitle(s)}: ${(mine.get(s.id)!.selected_text.split(/\s+/).slice(0, 8).join(" "))}…`).join("\n")
    if (!window.confirm(`Keep your version of ${differing.length} section(s) over revision ${latest.revision}?\n${names}\nChanges made elsewhere to those sections will be replaced.`)) return
    rec.replace(latest)
    // Fact links come from the latest revision, never my stale copy; a changed text is sent unlinked so the server
    // links it again and flags the link as automatic.
    setDrafts(Object.fromEntries(differing.map((s) => {
      const m = mine.get(s.id)!
      return [s.id, { ...s, selected_text: m.selected_text, decision: m.decision, heading: m.heading,
        fact_ids: m.selected_text === s.selected_text ? s.fact_ids : [] }]
    })))
    setSave({ state: "dirty" })
  }

  const gate = obj(d.gate)
  const gateReasons = arr(gate.reasons).map(obj)
  const reasons = gateReasons.filter((x) => !str(x.section_id)).map(reasonText)
  const legacy = d.legacy && typeof d.legacy === "object" ? obj(d.legacy) : null
  const unplaced = legacy ? arr(legacy.unplaced_suggestions).map(obj) : []
  const scores = legacy ? obj(legacy.scores) : {}
  const toResolve = current.filter((s) => s.needs_resolution && s.decision === null).length
  return (
    <>
      <PageHeader
        eyebrow="Resume Studio · compare"
        title={str(d.title, "Untitled draft")}
        lede="Original on the left, your selected wording on the right. Quality of the selected text has not been evaluated."
        actions={
          <>
            <a className="ws-btn ws-btn--quiet" href={href("resumes", r.id, "preview")}>Preview and release</a>
            <a className="ws-btn ws-btn--ghost" href={href("resumes")}>All drafts</a>
          </>
        }
      />
      <RecordMeta record={r} />
      {legacy && (
        <Notice tone="info" title="Brought over from your earlier review">
          <p>
            From <span className="ws-mono">{str(legacy.file)}</span>. Nothing here is approved: every section needs your decision, and the job role
            still needs its requirements confirmed in <a href={href("opportunities", str(obj(d.opportunity).id))}>Opportunities</a>.
            {toResolve > 0 && <> <strong>{toResolve} section{toResolve === 1 ? "" : "s"}</strong> need you to pick again.</>}
          </p>
          {typeof scores.before === "number" && (
            <p className="ws-hint">
              Earlier review estimate: {String(scores.before)} → {String(scores.now ?? "?")} (ceiling {String(scores.cap ?? "?")}). These are the old app's estimates, not a new evaluation.
            </p>
          )}
          {unplaced.length > 0 && (
            <details className="ws-details">
              <summary>{unplaced.length} earlier suggestion{unplaced.length === 1 ? "" : "s"} could not be placed</summary>
              <ul className="ws-plain">
                {unplaced.map((u, k) => (
                  <li key={k}>
                    <strong>{str(u.label, `Item ${String(u.item_index)}`)}</strong>: {UNPLACED_REASON[str(u.reason)] ?? str(u.reason)}.
                    {str(u.text) && <p className="ws-prose" style={{ whiteSpace: "pre-wrap" }}>{str(u.text)}</p>}
                  </li>
                ))}
              </ul>
              <p className="ws-hint">Copy any of these into a section's selected text if you still want it.</p>
            </details>
          )}
        </Notice>
      )}
      {gate.ready === false && (
        <Notice tone="blocked" title="Release blocked">
          {reasons.length > 0 && <ul className="ws-plain">{reasons.map((x, i) => <li key={i}>{x}</li>)}</ul>}
          {gateReasons.length > reasons.length && <p>Section-level reasons are shown beside each section.</p>}
        </Notice>
      )}
      <div className="ws-sticky-bar">
        <SaveState status={save} />
        <div className="ws-row">
          <span className="ws-pane-switch">
            <Segmented label="Columns" value={pane} onChange={setPane} options={[{ value: "both", label: "Both" }, { value: "original", label: "Original" }, { value: "selected", label: "Selected" }]} />
          </span>
          {dirty && <Btn variant="ghost" onClick={() => window.confirm("Discard all unsaved changes?") && (setDrafts({}), setTitle(null), setSave({ state: "idle" }))}>Discard</Btn>}
          {undecided > 0 && dirty && (
            <Btn variant="quiet" onClick={() => window.confirm(`Mark ${undecided} undecided section(s) as Defer? Their text stays the original.`) && setDrafts({ ...drafts, ...Object.fromEntries(current.filter((s) => s.decision === null).map((s) => [s.id, { ...s, decision: "defer" }])) })}>
              Defer {undecided} undecided
            </Btn>
          )}
          <Btn disabled={!dirty || undecided > 0 || save.state === "saving" || restoring} title={undecided > 0 ? "Every section needs a decision before saving" : undefined} onClick={() => void persist(r.revision)}>
            Save {changed > 0 ? `${changed} section${changed === 1 ? "" : "s"}` : "changes"}
          </Btn>
        </div>
      </div>
      {dirty && undecided > 0 && <p className="ws-hint" role="status">Saving needs a decision on every section — {undecided} still undecided. Nothing is decided for you.</p>}
      {save.state === "conflict" && (
        <Notice tone="warn" title="Revision conflict">
          <p>
            You edited revision {r.revision}
            {conflictRevision ? `; the server now has revision ${conflictRevision}` : ""}. Nothing was overwritten.
          </p>
          <div className="ws-row">
            <Btn variant="quiet" onClick={() => void overwrite()}>Review latest and keep my edits</Btn>
            <Btn variant="ghost" onClick={() => window.confirm("Discard your edits and load the latest revision?") && (setDrafts({}), setTitle(null), setSave({ state: "idle" }), void rec.reload())}>Discard mine, load latest</Btn>
          </div>
        </Notice>
      )}
      <RevisionHistory resumeId={r.id} current={r} dirty={dirty} busy={restoring || save.state === "saving"} onRestore={restoreRevision} onLoadLatest={() => !dirtyRef.current && void rec.reload()} />
      <Field label="Document title" hint={TITLE_HINT}>{(i, dsc) => <input id={i} aria-describedby={dsc} className="ws-input" list="ws-titles-c" value={title ?? str(d.title)} onChange={(e) => setTitle(e.target.value)} />}</Field>
      <datalist id="ws-titles-c">{STANDARD_TITLES.map((t) => <option key={t} value={t} />)}</datalist>
      <HeadingOptions id="ws-headings-c" />
      {current.length === 0 && <Empty title="This draft has no sections" />}
      <ol className={`ws-compare ws-compare--${pane}`}>
        {current.map((s, i) => {
          const isDirty = !same(s, server[i])
          const wordings = approvedWordings(s.fact_ids, evidenceById)
          const exact = wordings.some((w) => w.wording === s.selected_text)
          const issues = gateReasons.filter((x) => str(x.section_id) === s.id)
          return (
            <li key={s.id} className="ws-compare-row" aria-labelledby={`h-${s.id}`}>
              <div className="ws-compare-head">
                <h2 id={`h-${s.id}`} className="ws-h3">{sectionTitle(s)}</h2>
                <StatusTag status={s.decision ?? "undecided"} label={s.decision ?? "undecided"} />
                {s.needs_resolution && s.decision === null && <StatusTag status="awaiting_input" label="needs your decision" />}
                {isDirty && <span className="ws-tag ws-tag--pending">unsaved</span>}
                {s.fact_ids.length > 0
                  ? <StatusTag status="validated" label={`linked to ${s.fact_ids.length} fact${s.fact_ids.length === 1 ? "" : "s"}`} />
                  : <StatusTag status={s.selected_text === s.original_text ? "draft" : "blocked"} label="no linked fact" />}
              </div>
              <div className="ws-decide">
                <Field label="Heading" hint={HEADING_HINT}>{(fid, dsc) => <input id={fid} aria-describedby={dsc} className="ws-input" list="ws-headings-c" value={s.heading} onChange={(e) => edit(s, { heading: e.target.value })} />}</Field>
              </div>
              <div className="ws-compare-cols">
                <section className="ws-col ws-col--orig" aria-label="Original">
                  <p className="ws-label">Original</p>
                  <p className="ws-prose">{s.original_text}</p>
                </section>
                <section className="ws-col ws-col--sel" aria-label="Selected">
                  <label className="ws-label" htmlFor={`sel-${s.id}`}>Selected</label>
                  <textarea
                    id={`sel-${s.id}`}
                    className="ws-input ws-textarea"
                    rows={Math.max(3, Math.ceil(s.selected_text.length / 70))}
                    value={s.selected_text}
                    onChange={(e) => edit(s, { selected_text: e.target.value, decision: e.target.value === s.original_text ? "keep" : "edit" })}
                  />
                  {wordings.length > 0 && !exact && (
                    <div className="ws-proposal">
                      <p className="ws-label">Approved public wording of linked facts (optional)</p>
                      {wordings.map((w) => (
                        <div key={w.id} className="ws-row">
                          <p className="ws-prose">{w.wording}</p>
                          <Btn variant="quiet" onClick={() => edit(s, { selected_text: w.wording, decision: w.wording === s.original_text ? "keep" : "edit" })}>Use this exact wording</Btn>
                        </div>
                      ))}
                    </div>
                  )}
                  {s.alternatives.length > 0 && (
                    <div className="ws-proposal">
                      <p className="ws-label">Alternatives from your earlier review (not selected until you choose)</p>
                      {s.alternatives.map((a) => {
                        const inUse = a.text === s.selected_text
                        return (
                          <div key={a.id} className="ws-row">
                            <p className="ws-prose" style={{ whiteSpace: "pre-wrap", flex: 1, minWidth: 0 }}>{a.text}</p>
                            <span className="ws-meta">
                              {a.origin === "legacy_recommended" ? "recommended" : "alternative"}
                              {a.score !== null ? ` · earlier score ${a.score}` : ""}
                            </span>
                            {a.needs_input && <StatusTag status="awaiting_input" label="has a blank to fill in" />}
                            {inUse ? (
                              <StatusTag status="validated" label="in use" />
                            ) : (
                              <Btn variant="quiet" onClick={() => edit(s, { selected_text: a.text, decision: "edit" })}>
                                {a.needs_input ? "Use and fill in" : "Use this"}
                              </Btn>
                            )}
                          </div>
                        )
                      })}
                    </div>
                  )}
                  {s.legacy && (s.legacy.why || s.legacy.question || CHOICE_NOTE[s.legacy.resolution]) && (
                    <div className="ws-proposal">
                      {CHOICE_NOTE[s.legacy.resolution] && <p className="ws-hint">{CHOICE_NOTE[s.legacy.resolution]}</p>}
                      {s.legacy.why && <p className="ws-hint">Why it was suggested: {s.legacy.why}</p>}
                      {s.legacy.question && <p className="ws-hint">Question to be ready for: {s.legacy.question}</p>}
                    </div>
                  )}
                  {s.proposed_text !== undefined && (
                    <div className="ws-proposal">
                      <p className="ws-label">Proposal (not selected)</p>
                      <p className="ws-prose">{s.proposed_text}</p>
                      {s.proposal_reason && <p className="ws-hint">Reason: {s.proposal_reason}</p>}
                    </div>
                  )}
                </section>
              </div>
              <fieldset className="ws-fieldset">
                <legend className="ws-label">Decision</legend>
                <Segmented
                  label={`Decision for ${s.heading}`}
                  value={s.decision ?? ""}
                  onChange={(v) => decide(s, v)}
                  options={DECISIONS.map((o) => ({ ...o, disabled: o.value === "accept" && s.proposed_text === undefined, note: o.value === "accept" && s.proposed_text === undefined ? "no proposal" : undefined }))}
                />
              </fieldset>
              <details className="ws-details">
                <summary>Evidence ({s.fact_ids.length})</summary>
                {s.fact_ids.map((fid) => {
                  const ev = evidenceById.get(fid)
                  return (
                    <p key={fid} className="ws-meta">
                      {ev ? <a href={href("evidence", fid)}>{evidenceTitle(ev)}</a> : <span className="ws-mono">{fid}</span>} {ev && <StatusTag status={recordStatus(ev.data)} />}
                    </p>
                  )
                })}
                {approved.map((e) => (
                  <label key={e.id} className="ws-check">
                    <input type="checkbox" checked={s.fact_ids.includes(e.id)} onChange={(ev) => edit(s, { fact_ids: ev.target.checked ? [...s.fact_ids, e.id] : s.fact_ids.filter((x) => x !== e.id) })} />
                    {evidenceTitle(e)}
                  </label>
                ))}
              </details>
              {issues.length > 0 && (
                <ul className="ws-plain ws-issues">
                  {issues.map((x, k) => <li key={k}>{reasonText(x)}</li>)}
                </ul>
              )}
            </li>
          )
        })}
      </ol>
    </>
  )
}
