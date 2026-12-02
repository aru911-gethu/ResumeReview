// UC-09 S1.7: one screen per job. Reads GET /opportunities/{id}/workspace (read-only aggregate) and reuses the
// existing role detail and application form; it never writes on its own.
import { useState } from "react"
import { useResource } from "@/hooks/useResource"
import { href } from "@/hooks/useHashRoute"
import { arr, obj, reasonText, str, when, ws, WsError, type WsRecord } from "@/lib/workspace"
import { Btn, Empty, ErrorNotice, Field, Loading, Notice, PageHeader, StatusTag } from "@/components/workspace/ui"
import { OpportunityDetail } from "@/pages/workspace/OpportunitiesPage"
import { ApplicationRow, Applications } from "@/pages/workspace/ResumePreview"

type Rec = WsRecord<Record<string, unknown>>

interface DraftRow {
  id: string; title: string; revision: number; updated_at: string; current: boolean; confirmation_current?: boolean; undecided: number
  gate_ready: boolean; blockers: number; review_notes: number; release_id: string | null; changed_since_release: boolean
  candidate: { id: string; status: string } | null
}
interface ReleaseRow {
  release_id: string; resume_id: string; resume_revision: number; released_at: string; pdf_sha256: string
  stale_reasons: unknown[]; unconfirmed_fact_ids: string[]; download_url: string
}
interface AppRow { id: string; stage: string; release_id: string; resume_id: string; recorded_at: string; applied_confirmed: boolean; has_pack: boolean }
interface JobWorkspace {
  opportunity: { id: string; revision: number; title: string; company: string; url: string | null; status: string; requirement_count: number }
  fit: { work: { state: string; counts: Record<string, Record<string, number>>; unknown: number }; salary: { state: string; reason: string; basis: string | null }; freshness: { jd_received_at: string | null; last_checked_at: string | null; recheck_required: boolean } }
  drafts: DraftRow[]
  releases: ReleaseRow[]
  applications: AppRow[]
  next_step: { code: string; reason: string; href: string; blocked: string | null }
}

const TABS = [
  { sub: "", label: "Overview" },
  { sub: "fit", label: "Requirements and fit" },
  { sub: "resume", label: "Résumé" },
  { sub: "apply", label: "PDF and apply" },
  { sub: "history", label: "History" },
] as const
const INTERVIEW_TAB = { sub: "interview", label: "Interview" }
const INTERVIEW_STAGES: readonly string[] = ["shortlisted", "interviewing"]

const STEP_LABEL: Record<string, string> = {
  confirm_jd: "Confirm requirements", resolve_stale: "Review what changed", assess_fit: "Assess fit",
  create_draft: "Create résumé draft", review_draft: "Review lines", render_pdf: "Render PDF",
  approve_pdf: "Check and approve PDF", record_application: "Record application",
  prepare_interview: "Prepare for the interview",
}
const SALARY_LABEL: Record<string, string> = { meets: "meets your target", below: "below your target", unknown: "unknown", not_comparable: "not comparable" }

export function JobWorkspacePage({ id, sub }: { id: string; sub?: string }) {
  const job = useResource<JobWorkspace>(`/opportunities/${encodeURIComponent(id)}/workspace`)
  if (job.loading && !job.data) return <Loading what="the job" />
  if (job.error && !job.data) return <ErrorNotice error={job.error} what="this job" onRetry={() => void job.reload()} />
  if (!job.data) return null
  const j = job.data
  const shortlisted = j.applications.find((a) => INTERVIEW_STAGES.includes(a.stage))
  const tabs: readonly { sub: string; label: string }[] = shortlisted ? [...TABS, INTERVIEW_TAB] : TABS
  const tab = tabs.some((t) => t.sub === (sub ?? "")) ? sub ?? "" : ""
  return (
    <>
      <PageHeader
        eyebrow="Job"
        title={j.opportunity.title || "Untitled role"}
        lede={j.opportunity.company}
        actions={<a className="ws-btn ws-btn--ghost" href={href("opportunities")}>All roles</a>}
      />
      <nav aria-label="This job">
        <ul className="ws-subnav">
          {tabs.map((t) => (
            <li key={t.sub}>
              <a href={href("opportunities", id, t.sub || undefined)} aria-current={tab === t.sub ? "page" : undefined}>{t.label}</a>
            </li>
          ))}
        </ul>
      </nav>
      {tab === "" && <Overview job={j} />}
      {tab === "fit" && <>
        <OpportunityDetail id={id} onChanged={() => void job.reload()} />
        <TracePanel id={id} revision={j.opportunity.revision} />
      </>}
      {tab === "resume" && <Drafts job={j} />}
      {tab === "apply" && <Apply job={j} onChanged={() => void job.reload()} />}
      {tab === "history" && <History job={j} />}
      {tab === "interview" && shortlisted && <Interview app={shortlisted} onChanged={() => void job.reload()} />}
    </>
  )
}

function Overview({ job }: { job: JobWorkspace }) {
  const step = job.next_step
  const all = job.fit.work.counts.all ?? {}
  const label = STEP_LABEL[step.code]
  return (
    <section className="ws-section" aria-labelledby="job-next">
      <p className="ws-eyebrow"><StatusTag status={job.opportunity.status} /></p>
      <h2 id="job-next" className="ws-h2">Next step</h2>
      {label && (step.blocked
        ? <button type="button" className="ws-btn ws-btn--primary" disabled>{label} — PDF service is not running</button>
        : str(step.href).startsWith("#/") ? <a className="ws-btn ws-btn--primary" href={step.href}>{label}</a> : <button type="button" className="ws-btn ws-btn--primary" disabled>{label}</button>)}
      <p className="ws-hint">{step.reason}</p>
      <ul className="ws-plain">
        <li>Fit ({job.fit.work.state.replace(/_/g, " ")}): {all.direct ?? 0} direct, {all.partial ?? 0} partial, {all.adjacent ?? 0} adjacent, {all.none ?? 0} none, {all.unknown ?? 0} not assessed, of {job.opportunity.requirement_count} requirements.</li>
        <li>Pay: {SALARY_LABEL[job.fit.salary.state] ?? job.fit.salary.state} — {job.fit.salary.reason}{job.fit.salary.basis ? ` (${job.fit.salary.basis.replace(/_/g, " ")})` : ""}.</li>
        <li>Job text saved {when(job.fit.freshness.jd_received_at ?? "")}{job.fit.freshness.last_checked_at ? ` · listing last checked ${when(job.fit.freshness.last_checked_at)}` : ""}{job.fit.freshness.recheck_required ? " · recheck the listing" : ""}.</li>
        <li>{job.drafts.length} draft{job.drafts.length === 1 ? "" : "s"}, {job.releases.length} approved PDF{job.releases.length === 1 ? "" : "s"}, {job.applications.length} application{job.applications.length === 1 ? "" : "s"}.</li>
      </ul>
    </section>
  )
}

// UC-09 S1.8: "Why?" per requirement, from GET /opportunities/{id}/trace (read-only). A line is never shown as a fact.
function TracePanel({ id, revision }: { id: string; revision: number }) {
  const t = useResource<Record<string, unknown>>(`/opportunities/${encodeURIComponent(id)}/trace?r=${revision}`)
  if (!t.data) return t.error ? <ErrorNotice error={t.error} what="the trace" /> : null
  const reqs = arr(t.data.requirements).map(obj)
  const unlinked = arr(t.data.unlinked_lines).map(obj)
  return (
    <section className="ws-section" aria-labelledby="job-why">
      <h2 id="job-why" className="ws-h2">Why each line is there</h2>
      <ol className="ws-plain">
        {reqs.map((q) => {
          const facts = arr(q.facts).map(obj)
          const lines = arr(q.lines).map(obj)
          const rels = arr(q.releases).map(obj)
          const apps = arr(q.applications).map(obj)
          return (
            <li key={String(q.index)}>
              <details>
                <summary>Why? — {str(q.text)}</summary>
                <p className="ws-meta">Facts: {facts.length === 0 ? "none" : ""}</p>
                <ul className="ws-plain">
                  {facts.map((f) => (
                    <li key={str(f.evidence_id)}>
                      <a href={href("evidence", str(f.evidence_id))}>{str(f.title, str(f.evidence_id))}</a> <StatusTag status={str(f.status)} />
                      {str(f.problem) && <span className="ws-issues"> {str(f.problem)}</span>}
                    </li>
                  ))}
                </ul>
                <p className="ws-meta">Lines: {lines.length === 0 ? "none" : ""}</p>
                <ul className="ws-plain">
                  {lines.map((l) => <li key={`${str(l.resume_id)}-${str(l.section_id)}`}><a href={href("resumes", str(l.resume_id))}>{str(l.heading) || "Line"}</a> ({str(l.via) === "serves" ? "chosen for this requirement" : "shares a fact with it"})</li>)}
                </ul>
                {rels.length > 0 && <p className="ws-meta">In {rels.length} approved PDF{rels.length === 1 ? "" : "s"}{apps.length > 0 && `, sent in ${apps.length} application${apps.length === 1 ? "" : "s"}`}.</p>}
              </details>
            </li>
          )
        })}
      </ol>
      {unlinked.length > 0 && (
        <p className="ws-hint">{unlinked.length} changed line{unlinked.length === 1 ? "" : "s"} serve no listed requirement: {unlinked.map((u) => str(u.heading) || str(u.section_id)).join(", ")}.</p>
      )}
    </section>
  )
}

function Drafts({ job }: { job: JobWorkspace }) {
  return (
    <section className="ws-section" aria-labelledby="job-drafts">
      <h2 id="job-drafts" className="ws-h2">Résumé drafts</h2>
      {job.drafts.length === 0 && <Empty title="No draft yet">Start one from your master résumé.</Empty>}
      <ul className="ws-index">
        {job.drafts.map((d) => (
          <li key={d.id} className="ws-index-item">
            <span className="ws-index-title">{d.title}</span>
            <span className="ws-index-meta">
              revision {d.revision} · {d.undecided} undecided · {d.blockers} blocking{d.confirmation_current === false && " · from an older JD confirmation"}
              {d.changed_since_release && " · changed since its PDF was approved"}
            </span>
            <span className="ws-row">
              <a href={href("resumes", d.id)}>Review lines</a>
              <a href={href("resumes", d.id, "compare")}>Compare</a>
            </span>
          </li>
        ))}
      </ul>
      <a className="ws-btn ws-btn--quiet" href={href("resumes", "new", job.opportunity.id)}>New draft from master</a>
    </section>
  )
}

function EmployerLink({ url }: { url: string | null }) {
  if (!url || !(url.startsWith("https://") || url.startsWith("http://"))) return null
  return (
    <div className="ws-employer-link">
      <a href={url} target="_blank" rel="noopener noreferrer" className="ws-btn ws-btn--quiet">Open the employer page</a>
      <p className="ws-hint">Opens in a new tab. Nothing is sent and no status changes. Record the application here after you submit it.</p>
    </div>
  )
}

function Apply({ job, onChanged }: { job: JobWorkspace; onChanged: () => void }) {
  const current = job.drafts.find((d) => d.current)
  const draft = useResource<Rec>(current ? `/resumes/${encodeURIComponent(current.id)}` : null)
  return (
    <section className="ws-section" aria-labelledby="job-apply">
      <h2 id="job-apply" className="ws-h2">Approved PDFs</h2>
      {job.releases.length === 0 && <p className="ws-hint">No PDF approved yet. Render and approve one from the draft's preview.</p>}
      <ul className="ws-index">
        {job.releases.map((r) => {
          const stale = arr(r.stale_reasons).map(reasonText)
          return (
            <li key={r.release_id} className="ws-index-item">
              <span className="ws-index-title">{when(r.released_at)} · <span className="ws-mono">{r.pdf_sha256.slice(0, 12)}</span></span>
              <a href={r.download_url}>Download approved PDF</a>
              {stale.length > 0 && <Notice tone="warn" title="This PDF is out of date">{stale.join("; ")}</Notice>}
              {r.unconfirmed_fact_ids.length > 0 && <p className="ws-meta">Relies on {r.unconfirmed_fact_ids.length} fact{r.unconfirmed_fact_ids.length === 1 ? "" : "s"} you have not confirmed.</p>}
            </li>
          )
        })}
      </ul>
      <EmployerLink url={job.opportunity.url} />
      {current && draft.data && <Applications resume={draft.data} released={!!obj(draft.data.data.release).release_id} onRecorded={onChanged} />}
      {current && draft.error && <ErrorNotice error={draft.error} what="the current draft" />}
    </section>
  )
}

function History({ job }: { job: JobWorkspace }) {
  const apps = useResource<Rec[]>("/applications")
  const mine = (apps.data ?? []).filter((a) => job.applications.some((x) => x.id === a.id))
  const latest = job.drafts.find((d) => d.current)?.release_id ?? ""
  return (
    <section className="ws-section" aria-labelledby="job-history">
      <h2 id="job-history" className="ws-h2">Applications</h2>
      {apps.error && <ErrorNotice error={apps.error} what="applications" />}
      {job.applications.length === 0 && <p className="ws-hint">No application recorded for this job.</p>}
      <ul className="ws-index">
        {mine.map((a) => <ApplicationRow key={a.id} app={a} latestReleaseId={latest} onChanged={() => void apps.reload()} />)}
      </ul>
      <h2 className="ws-h2">Approved PDFs</h2>
      <ol className="ws-timeline">
        {[...job.releases].sort((a, b) => b.released_at.localeCompare(a.released_at)).map((r) => (
          <li key={r.release_id}>{when(r.released_at)} · <span className="ws-mono">{str(r.pdf_sha256).slice(0, 12)}</span></li>
        ))}
      </ol>
    </section>
  )
}

// UC-12 S3.2: the interview pack for the application at shortlisted or interviewing, built from the PDF it sent.
interface PackQuestion {
  id: string; group: string; text: string; note: string | null
  basis: { requirement_index: number | null; section_id: string | null; fact_ids: string[] }
  talking_points: { text: string; fact_ids: string[] }[]
}
interface PackData {
  created_at: string; producer: string; fallback_reason: string | null; questions: PackQuestion[]; questions_to_ask: string[]
  company_notes: { text: string; updated_at: string } | null
}
interface PackView extends WsRecord<PackData> {
  stale_reasons: unknown[]
}
const PACK_GROUPS = [
  ["role", "About the role"], ["resume_line", "About your résumé"], ["gap", "Where your facts are thin"],
  ["behavioural", "Behavioural"], ["company", "About the company"],
] as const

function basisText(q: PackQuestion): string {
  if (q.basis.section_id) return "From your line in the PDF you sent"
  if (q.basis.requirement_index !== null) return `From requirement ${q.basis.requirement_index + 1}`
  return ""
}

function Interview({ app, onChanged }: { app: AppRow; onChanged: () => void }) {
  const path = `/applications/${encodeURIComponent(app.id)}/interview-pack`
  const pack = useResource<PackView>(path)
  const summary = useResource<Record<string, unknown>>("/summary")
  const aiOn = str(obj(summary.data).ai) === "enabled"
  const [busy, setBusy] = useState("")
  const [error, setError] = useState<WsError | null>(null)
  const [notes, setNotes] = useState<string | null>(null)
  async function run(label: string, fn: () => Promise<void>) {
    setBusy(label); setError(null)
    try { await fn() } catch (err) { setError(err instanceof WsError ? err : new WsError(String(err), 0, null)) } finally { setBusy("") }
  }
  const build = (producer: "template" | "model") => run(producer, async () => {
    pack.replace(await ws.post<PackView>(path, { producer }))
    onChanged()
  })
  const saveNotes = (current: PackView) => run("notes", async () => {
    pack.replace(await ws.put<PackView>(`/interview-packs/${encodeURIComponent(current.id)}/notes`, { text: notes ?? "" }, current.revision))
    setNotes(null)
  })
  const p = pack.data
  if (!p && pack.loading) return <Loading what="the interview pack" />
  const buildButton = <>
    <Btn disabled={!!busy} onClick={() => void build("template")}>{busy === "template" ? "Building…" : p ? "Build a new pack" : "Build interview pack"}</Btn>
    {aiOn && <Btn variant="quiet" disabled={!!busy} onClick={() => void build("model")}>{busy === "model" ? "AI is writing…" : "Build with AI"}</Btn>}
  </>
  const stale = p ? arr(p.stale_reasons).map(reasonText) : []
  return (
    <section className="ws-section" aria-labelledby="job-interview">
      <h2 id="job-interview" className="ws-h2">Interview pack</h2>
      {error && <ErrorNotice error={error} what="the interview pack" />}
      {!p && pack.error && pack.error.status !== 404 && <ErrorNotice error={pack.error} what="the interview pack" onRetry={() => void pack.reload()} />}
      {!p && pack.error?.status === 404 && <Empty title="No interview pack yet" action={buildButton} />}
      {p && <>
        <p className="ws-meta">{p.data.producer === "model" ? "Questions written by AI · " : "Template questions, no AI · "}Built {when(p.data.created_at)} from the PDF you sent · application <StatusTag status={app.stage} /></p>
        {p.data.fallback_reason && <p className="ws-meta">AI was not used: {p.data.fallback_reason.replace(/_/g, " ")}.</p>}
        {stale.length > 0 ? <Notice tone="warn" title="This pack may be out of date"><p>{stale.join("; ")}</p>{buildButton}</Notice> : aiOn && p.data.producer !== "model" && buildButton}
        <Btn disabled>Start mock interview</Btn>
        {PACK_GROUPS.map(([group, label]) => {
          const questions = p.data.questions.filter((q) => q.group === group)
          if (questions.length === 0) return null
          return (
            <div key={group}>
              <h3 className="ws-h3">{label}</h3>
              <ol className="ws-plain">
                {questions.map((q) => (
                  <li key={q.id}>
                    <p>{q.text}</p>
                    {basisText(q) && <p className="ws-meta">{basisText(q)}</p>}
                    {q.note && <p className="ws-hint">{q.note}</p>}
                    {q.talking_points.length > 0 && (
                      <ul className="ws-plain">
                        {q.talking_points.map((t, i) => (
                          <li key={i}>
                            {t.text} {t.fact_ids.map((f) => <a key={f} href={href("evidence", f)}>View fact</a>)}
                          </li>
                        ))}
                      </ul>
                    )}
                  </li>
                ))}
              </ol>
            </div>
          )
        })}
        <h3 className="ws-h3">Questions to ask them</h3>
        <ul className="ws-plain">
          {p.data.questions_to_ask.map((q) => <li key={q}>{q}</li>)}
        </ul>
        <h3 className="ws-h3">Your notes on the company</h3>
        <Field label="Notes">
          {(i) => <textarea id={i} className="ws-input ws-textarea" rows={4} value={notes ?? p.data.company_notes?.text ?? ""} onChange={(e) => setNotes(e.target.value)} />}
        </Field>
        {p.data.company_notes && <p className="ws-meta">Saved {when(p.data.company_notes.updated_at)}</p>}
        <Btn disabled={!!busy || notes === null} onClick={() => void saveNotes(p)}>{busy === "notes" ? "Saving…" : "Save notes"}</Btn>
      </>}
    </section>
  )
}
