// UC-09 S1.7: one screen per job. Reads GET /opportunities/{id}/workspace (read-only aggregate) and reuses the
// existing role detail and application form; it never writes on its own.
import { useEffect, useState } from "react"
import { useResource } from "@/hooks/useResource"
import { useUnsaved } from "@/hooks/useUnsaved"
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
interface GapAction {
  opportunity_id: string; requirement_index: number; requirement: string; skill_id: string | null; gap_type: string
  action: "reword" | "answer_question" | "plan_item" | "none"; href?: string; section_id?: string | null; note?: string
  question_id?: string | null; question?: string | null; status?: string; answer_evidence_id?: string | null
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
      {tab === "" && <><AgentPanel id={id} onChanged={() => void job.reload()} /><Overview job={j} /></>}
      {tab === "fit" && <>
        <OpportunityDetail id={id} onChanged={() => void job.reload()} />
        <GapActions id={id} revision={j.opportunity.revision} />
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

// UC-13 S4.3: what can close each gap, from GET /learning/gap-actions (that read may ask a templated question). The only
// fact this creates is the owner's own answer, saved staged and private.
function GapActions({ id, revision }: { id: string; revision: number }) {
  const g = useResource<GapAction[]>(`/learning/gap-actions?opportunity_id=${encodeURIComponent(id)}&r=${revision}`)
  if (!g.data) return g.error ? <ErrorNotice error={g.error} what="gap actions" /> : null
  return (
    <section className="ws-section" aria-labelledby="job-gaps">
      <h2 id="job-gaps" className="ws-h2">What closes each gap</h2>
      {g.data.length === 0 && <p className="ws-hint">No gaps on the requirements you assessed.</p>}
      <ol className="ws-plain">
        {g.data.map((a) => (
          <li key={a.requirement_index}>
            <p className="ws-meta">{a.requirement} · {a.gap_type.replace(/-/g, " ")} gap</p>
            <GapActionRow gap={a} onChanged={() => void g.reload()} />
          </li>
        ))}
      </ol>
    </section>
  )
}

function GapActionRow({ gap, onChanged }: { gap: GapAction; onChanged: () => void }) {
  const [text, setText] = useState("")
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<WsError | null>(null)
  useUnsaved(text.trim() !== "")

  async function send(step: "answer" | "dismiss") {
    if (!gap.question_id) return
    setBusy(true)
    setError(null)
    try {
      await ws.post(`/evidence-questions/${encodeURIComponent(gap.question_id)}/${step}`, step === "answer" ? { text: text.trim() } : {})
      setText("")
      onChanged()
    } catch (err) {
      setError(err instanceof WsError ? err : new WsError(String(err), 0, null))
    } finally {
      setBusy(false)
    }
  }

  if (gap.action === "reword") return <a href={gap.href}>{gap.section_id ? "Reword the line" : "Open the drafts"}</a>
  if (gap.action === "plan_item") return <p>Study the concept in <a href={href("learning")}>Learning Studio</a>.{gap.note && ` ${gap.note}`}</p>
  if (gap.action === "none") return <p>{gap.note}</p>
  if (gap.status === "answered") return <p>Answered. <a href={href("evidence", gap.answer_evidence_id ?? undefined)}>Your answer</a> is a staged, private fact.</p>
  if (gap.status === "dismissed") return <p className="ws-hint">Dismissed.</p>
  if (gap.status !== "open") return <p className="ws-hint">{gap.note}</p>
  return (
    <div>
      <Field label={gap.question ?? ""} hint="Saved as a new fact, staged and private.">
        {(fid, d) => <textarea id={fid} aria-describedby={d} className="ws-input ws-textarea" rows={3} value={text} onChange={(e) => setText(e.target.value)} />}
      </Field>
      <div className="ws-row">
        <Btn disabled={busy || !text.trim()} onClick={() => void send("answer")}>Save answer</Btn>
        <Btn variant="quiet" disabled={busy} onClick={() => void send("dismiss")}>Dismiss</Btn>
      </div>
      {error && <Notice tone={error.status === 409 ? "warn" : "error"} title="Not saved — your text is still here">{error.message}</Notice>}
    </div>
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

// UC-12 S3.4: the mock interview on the current pack, one question at a time. The timer only measures; the owner's own
// verdict works with AI off, and AI feedback is advice on one answer, never a score.
interface AttemptData {
  pack_id: string; question_id: string; sequence: number; answer: string; duration_seconds: number; revealed: boolean
  created_at: string
  self_review: { verdict: string; note: string | null; at: string } | null
  ai_feedback: {
    covered_points: number[]; missing_points: number[]; unsupported_claims: { quote: string; why: string; source: string }[]
    suggestions: string[]; fact_ids: string[]
  } | null
}
type Attempt = WsRecord<AttemptData>
const VERDICTS = [["strong", "Strong"], ["ok", "OK"], ["weak", "Weak"]] as const
const MAX_DURATION = 86_400

function clock(seconds: number): string {
  return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`
}

function verdictLabel(verdict: string): string {
  return VERDICTS.find(([v]) => v === verdict)?.[1] ?? verdict
}

function MockInterview({ pack, aiOn, startedAt, onClose }: { pack: PackView; aiOn: boolean; startedAt: number; onClose: () => void }) {
  const questions = pack.data.questions
  const [index, setIndex] = useState(0)
  const [answer, setAnswer] = useState("")
  const [revealed, setRevealed] = useState(false)
  const [start, setStart] = useState(startedAt)
  const [now, setNow] = useState(startedAt)
  const [attempt, setAttempt] = useState<Attempt | null>(null)
  const [fact, setFact] = useState<WsRecord | null>(null)
  const [busy, setBusy] = useState("")
  const [error, setError] = useState<WsError | null>(null)
  const done = index >= questions.length
  const attempts = useResource<Attempt[]>(done ? `/interview-packs/${encodeURIComponent(pack.id)}/attempts` : null)
  useEffect(() => {
    if (attempt || done) return
    const timer = window.setInterval(() => setNow(Date.now()), 1000)
    return () => window.clearInterval(timer)
  }, [attempt, done])
  async function run(label: string, fn: () => Promise<void>) {
    setBusy(label); setError(null)
    try { await fn() } catch (err) { setError(err instanceof WsError ? err : new WsError(String(err), 0, null)) } finally { setBusy("") }
  }
  const save = (q: PackQuestion) => run("save", async () => {
    const seconds = Math.min(MAX_DURATION, Math.max(0, Math.round((Date.now() - start) / 1000)))
    setAttempt(await ws.post<Attempt>(`/interview-packs/${encodeURIComponent(pack.id)}/attempts`, { question_id: q.id, answer, duration_seconds: seconds, revealed }))
  })
  const review = (current: Attempt, verdict: string) => run(verdict, async () => {
    setAttempt(await ws.post<Attempt>(`/interview-attempts/${encodeURIComponent(current.id)}/self-review`, { verdict }, current.revision))
  })
  const askAi = (current: Attempt) => run("feedback", async () => {
    setAttempt(await ws.post<Attempt>(`/interview-attempts/${encodeURIComponent(current.id)}/feedback`, {}))
  })
  const saveFact = (current: Attempt, q: PackQuestion) => run("fact", async () => {
    setFact(await ws.post<WsRecord>(`/interview-attempts/${encodeURIComponent(current.id)}/save-as-fact`, { title: q.text.slice(0, 500), text: current.data.answer }))
  })
  const goTo = (next: number) => {
    const t = Date.now()
    setIndex(next); setAnswer(""); setRevealed(false); setAttempt(null); setFact(null); setError(null); setStart(t); setNow(t)
  }
  if (done) {
    const latest = new Map((attempts.data ?? []).map((a): [string, Attempt] => [a.data.question_id, a]))
    const answered = questions.flatMap((q) => {
      const a = latest.get(q.id)
      return a ? [{ q, a }] : []
    })
    return (
      <div>
        <h3 className="ws-h3">Mock interview summary</h3>
        {attempts.error && <ErrorNotice error={attempts.error} what="your answers" onRetry={() => void attempts.reload()} />}
        {!attempts.data ? !attempts.error && <Loading what="your answers" /> : <>
          <p>{answered.length} of {questions.length} questions answered.</p>
          <ol className="ws-plain">
            {answered.map(({ q, a }) => {
              const claims = a.data.ai_feedback?.unsupported_claims ?? []
              return (
                <li key={q.id}>
                  <p>{q.text}</p>
                  <p className="ws-meta">Your verdict: {a.data.self_review ? verdictLabel(a.data.self_review.verdict) : "not given"} · {clock(a.data.duration_seconds)}{a.data.revealed ? " · talking points shown" : ""}</p>
                  {claims.length > 0 && (
                    <ul className="ws-plain">
                      {claims.map((c, i) => <li key={i}>Not supported by your facts: “{c.quote}”. {c.why}</li>)}
                    </ul>
                  )}
                </li>
              )
            })}
          </ol>
        </>}
        <div className="ws-row">
          <Btn variant="quiet" onClick={() => goTo(0)}>Practise again</Btn>
          <Btn variant="ghost" onClick={onClose}>Back to the pack</Btn>
        </div>
      </div>
    )
  }
  const q = questions[index]
  const seconds = attempt ? attempt.data.duration_seconds : Math.max(0, Math.round((now - start) / 1000))
  const fb = attempt?.data.ai_feedback ?? null
  const covered = fb ? q.talking_points.filter((_, i) => fb.covered_points.includes(i)) : []
  const missing = fb ? q.talking_points.filter((_, i) => fb.missing_points.includes(i)) : []
  const last = index + 1 >= questions.length
  return (
    <div>
      <h3 className="ws-h3">Mock interview</h3>
      <p className="ws-meta">Question {index + 1} of {questions.length} · {clock(seconds)}</p>
      {error && <ErrorNotice error={error} what="the mock interview" />}
      <p>{q.text}</p>
      {basisText(q) && <p className="ws-meta">{basisText(q)}</p>}
      <Field label="Your answer">
        {(i) => <textarea id={i} className="ws-input ws-textarea" rows={6} value={attempt ? attempt.data.answer : answer} readOnly={!!attempt} onChange={(e) => setAnswer(e.target.value)} />}
      </Field>
      {q.talking_points.length > 0 && (revealed || attempt
        ? <ul className="ws-plain">
            {q.talking_points.map((t, i) => (
              <li key={i}>
                {t.text} {t.fact_ids.map((f) => <a key={f} href={href("evidence", f)}>View fact</a>)}
              </li>
            ))}
          </ul>
        : <Btn variant="quiet" onClick={() => setRevealed(true)}>Show talking points</Btn>)}
      {!attempt && <Btn disabled={!!busy || !answer.trim()} onClick={() => void save(q)}>{busy === "save" ? "Saving…" : "Save answer"}</Btn>}
      {attempt && <>
        <div className="ws-row" role="group" aria-label="Your verdict on this answer">
          {VERDICTS.map(([v, label]) => (
            <Btn key={v} variant="quiet" aria-pressed={attempt.data.self_review?.verdict === v} disabled={!!busy} onClick={() => void review(attempt, v)}>{label}</Btn>
          ))}
          {aiOn && !fb && <Btn variant="quiet" disabled={!!busy} onClick={() => void askAi(attempt)}>{busy === "feedback" ? "AI is reading…" : "Get AI feedback"}</Btn>}
          <Btn variant="ghost" disabled={!!busy || !!fact} onClick={() => void saveFact(attempt, q)}>{busy === "fact" ? "Saving…" : "Save my answer as a fact"}</Btn>
        </div>
        {fact && <Notice tone="good" title="Saved as a private, staged fact"><p><a href={href("evidence", fact.id)}>View fact</a></p></Notice>}
        {fb && <>
          <h4 className="ws-h3">AI feedback, not a score</h4>
          {covered.length > 0 && <><p className="ws-meta">Talking points you covered</p><ul className="ws-plain">{covered.map((t, i) => <li key={i}>{t.text}</li>)}</ul></>}
          {missing.length > 0 && <><p className="ws-meta">Talking points you missed</p><ul className="ws-plain">{missing.map((t, i) => <li key={i}>{t.text}</li>)}</ul></>}
          {fb.unsupported_claims.length > 0 && <><p className="ws-meta">Not supported by your facts</p><ul className="ws-plain">{fb.unsupported_claims.map((c, i) => <li key={i}>“{c.quote}”. {c.why}</li>)}</ul></>}
          {fb.suggestions.length > 0 && <><p className="ws-meta">Suggestions</p><ul className="ws-plain">{fb.suggestions.map((s, i) => <li key={i}>{s}</li>)}</ul></>}
        </>}
      </>}
      <div className="ws-row">
        <Btn variant={attempt ? "primary" : "quiet"} disabled={!!busy} onClick={() => goTo(index + 1)}>{last ? "See summary" : "Next question"}</Btn>
        {!last && <Btn variant="ghost" disabled={!!busy} onClick={() => goTo(questions.length)}>End and see summary</Btn>}
      </div>
    </div>
  )
}

function Interview({ app, onChanged }: { app: AppRow; onChanged: () => void }) {
  const path = `/applications/${encodeURIComponent(app.id)}/interview-pack`
  const pack = useResource<PackView>(path)
  const summary = useResource<Record<string, unknown>>("/summary")
  const aiOn = str(obj(summary.data).ai) === "enabled"
  const [busy, setBusy] = useState("")
  const [error, setError] = useState<WsError | null>(null)
  const [notes, setNotes] = useState<string | null>(null)
  const [mock, setMock] = useState<number | null>(null)
  async function run(label: string, fn: () => Promise<void>) {
    setBusy(label); setError(null)
    try { await fn() } catch (err) { setError(err instanceof WsError ? err : new WsError(String(err), 0, null)) } finally { setBusy("") }
  }
  const build = (producer: "template" | "model", force = false) => run(producer, async () => {
    pack.replace(await ws.post<PackView>(path, force ? { producer, force: true } : { producer }))
    onChanged()
  })
  const saveNotes = (current: PackView) => run("notes", async () => {
    pack.replace(await ws.put<PackView>(`/interview-packs/${encodeURIComponent(current.id)}/notes`, { text: notes ?? "" }, current.revision))
    setNotes(null)
  })
  const p = pack.data
  if (!p && pack.loading) return <Loading what="the interview pack" />
  const retryAi = aiOn && !!p?.data.fallback_reason
  const buildButton = <>
    <Btn disabled={!!busy} onClick={() => void build("template")}>{busy === "template" ? "Building…" : p ? "Build a new pack" : "Build interview pack"}</Btn>
    {aiOn && <Btn variant="quiet" disabled={!!busy} onClick={() => void build("model", retryAi)}>{busy === "model" ? "AI is writing…" : retryAi ? "Try AI again" : "Build with AI"}</Btn>}
  </>
  const stale = p ? arr(p.stale_reasons).map(reasonText) : []
  return (
    <section className="ws-section" aria-labelledby="job-interview">
      <h2 id="job-interview" className="ws-h2">Interview pack</h2>
      {error && <ErrorNotice error={error} what="the interview pack" />}
      {!p && pack.error && pack.error.status !== 404 && <ErrorNotice error={pack.error} what="the interview pack" onRetry={() => void pack.reload()} />}
      {!p && pack.error?.status === 404 && <Empty title="No interview pack yet" action={buildButton} />}
      {p && mock !== null && <MockInterview key={p.id} pack={p} aiOn={aiOn} startedAt={mock} onClose={() => setMock(null)} />}
      {p && mock === null && <>
        <p className="ws-meta">{p.data.producer === "model" ? "Questions written by AI · " : "Template questions, no AI · "}Built {when(p.data.created_at)} from the PDF you sent · application <StatusTag status={app.stage} /></p>
        {p.data.fallback_reason && <p className="ws-meta">AI was not used: {p.data.fallback_reason.replace(/_/g, " ")}.</p>}
        {stale.length > 0 ? <Notice tone="warn" title="This pack may be out of date"><p>{stale.join("; ")}</p>{buildButton}</Notice> : aiOn && p.data.producer !== "model" && buildButton}
        <Btn variant="quiet" disabled={!!busy || p.data.questions.length === 0} onClick={() => setMock(Date.now())}>Start mock interview</Btn>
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

// UC-14: the job agent. One press does every machine step for this role and stops at your next checkpoint.
// It never confirms, selects, releases, applies or changes a stage; each run is logged below.
function AgentPanel({ id, onChanged }: { id: string; onChanged: () => void }) {
  const base = `/opportunities/${encodeURIComponent(id)}`
  const last = useResource<Record<string, unknown> | null>(`${base}/agent`)
  const [busy, setBusy] = useState("")
  const [error, setError] = useState<WsError | null>(null)
  const act = async (key: string, fn: () => Promise<unknown>) => {
    setBusy(key); setError(null)
    try { await fn(); await last.reload(); onChanged() } catch (err) { setError(err instanceof WsError ? err : new WsError(String(err), 0, null)) } finally { setBusy("") }
  }
  const run = (body: Record<string, unknown> = {}) => act("run", () => ws.post(`${base}/agent`, body))
  const accept = () => act("accept", async () => {
    const role = await ws.get<{ revision: number }>(base)
    await ws.post(`${base}/fit/accept`, {}, role.revision)
    await ws.post(`${base}/agent`, {})
  })
  const data = obj(last.data?.data)
  const gate = obj(data.gate)
  const steps = arr(data.steps).map(obj)
  const code = str(gate.code)
  return (
    <section className="ws-section ws-agent" aria-labelledby="job-agent">
      <h2 id="job-agent" className="ws-h2">Job agent</h2>
      <p className="ws-hint">Does the machine steps (requirements, fit suggestion, draft, tailoring, line check, PDF) and stops when your judgement is needed. It never confirms, picks, releases or applies for you.</p>
      {error && <Notice tone="error" title="The agent stopped">{error.message}</Notice>}
      {last.data && (
        <Notice tone={code === "done" ? "good" : "info"} title={code === "stopped" ? "Stopped" : "Waiting for you"}>
          {str(gate.message)}{" "}
          {code === "confirm_fit" && <Btn variant="quiet" disabled={!!busy} onClick={() => void accept()}>Accept suggested fit and continue</Btn>}
          {code === "review_lines" && <Btn variant="quiet" disabled={!!busy} onClick={() => void run({ lines_reviewed: true })}>I reviewed the lines: continue</Btn>}
          {str(gate.href) && <a href={str(gate.href)}>Open</a>}
        </Notice>
      )}
      <div className="ws-row">
        <Btn disabled={!!busy} onClick={() => void run()}>{busy === "run" ? "Agent working…" : last.data ? "Run the agent again" : "Let the agent prepare this job"}</Btn>
        {last.data && str(data.state) === "waiting_for_owner" && <Btn variant="ghost" disabled={!!busy} onClick={() => void act("stop", () => ws.post(`/agent-runs/${encodeURIComponent(str(last.data?.id))}/stop`, {}))}>Stop</Btn>}
      </div>
      {steps.length > 0 && (
        <details>
          <summary>What the agent did ({steps.length} step{steps.length === 1 ? "" : "s"}{data.ai === false ? ", AI off" : ""})</summary>
          <ol className="ws-plain">
            {steps.map((s, i) => <li key={i}>{str(s.name).replace(/_/g, " ")}: {str(s.outcome)}{str(s.detail) && ` (${str(s.detail)})`}</li>)}
          </ol>
        </details>
      )}
    </section>
  )
}
