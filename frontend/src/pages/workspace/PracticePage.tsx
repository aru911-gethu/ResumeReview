import { useCallback, useEffect, useMemo, useRef, useState } from "react"
import { useResource } from "@/hooks/useResource"
import { useUnsaved } from "@/hooks/useUnsaved"
import { href, navigate } from "@/hooks/useHashRoute"
import { arr, obj, str, when, ws, WsError, type WsRecord } from "@/lib/workspace"
import { sliceLines } from "@/lib/source"
import { egressFrom } from "@/lib/capabilities"
import { SourceView, type SpanRef } from "@/components/workspace/SourceView"
import { Btn, Drawer, Empty, ErrorNotice, Field, Loading, Notice, PageHeader, RecordMeta, Segmented, StatusTag } from "@/components/workspace/ui"
import { conceptSpan, sessionSources } from "@/pages/workspace/LearningStudioPage"

type Rec = WsRecord<Record<string, unknown>>

const MODES = [
  { value: "concept", label: "Concept" },
  { value: "production-reasoning", label: "Production reasoning" },
  { value: "work-interview", label: "Work interview" },
]

function useAction() {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<WsError | null>(null)
  async function run(fn: () => Promise<unknown>) {
    setBusy(true)
    setError(null)
    try {
      await fn()
      return true
    } catch (err) {
      setError(err instanceof WsError ? err : new WsError(String(err), 0, null))
      return false
    } finally {
      setBusy(false)
    }
  }
  return { busy, error, run }
}

export function PracticePage({ id, sub }: { id?: string; sub?: string }) {
  if (id === "bridge") return <BridgePage />
  if (id === "new") return <NewPractice conceptId={sub} />
  if (id) return <PracticeItem id={id} />
  return <PracticeList />
}

function rubricLabel(status: string) {
  if (status === "user_reviewed") return "rubric reviewed"
  if (status === "user_authored_unreviewed") return "rubric unreviewed"
  if (status === "ai_drafted_unreviewed") return "rubric AI-drafted, not reviewed"
  return status ? `rubric ${status.replace(/_/g, " ")}` : "rubric not reported"
}

function Tabs({ current }: { current: "items" | "bridge" }) {
  return (
    <nav aria-label="Practice sections" className="ws-subnav">
      <a href={href("practice")} aria-current={current === "items" ? "page" : undefined}>Practice items</a>
      <a href={href("practice", "bridge")} aria-current={current === "bridge" ? "page" : undefined}>Bridge notes</a>
    </nav>
  )
}

function PracticeList() {
  const list = useResource<Rec[]>("/practice")
  const concepts = useResource<Rec[]>("/concepts")
  const name = (cid: string) => str(concepts.data?.find((c) => c.id === cid)?.data.name, cid)
  return (
    <>
      <PageHeader
        eyebrow="Practice"
        title="Explain it, out loud"
        lede="Write your own questions from cited sources. Answers are recorded for your review — there is no automatic grade, and nothing here advances mastery until a rubric is reviewed."
        actions={<a className="ws-btn ws-btn--primary" href={href("practice", "new")}>New question</a>}
      />
      <Tabs current="items" />
      {list.loading && !list.data && <Loading what="practice items" />}
      {list.error && <ErrorNotice error={list.error} what="practice items" onRetry={() => void list.reload()} />}
      {list.data?.length === 0 && <Empty title="No questions yet">Questions start from a concept you recorded in <a href={href("learning")}>Learning Studio</a>.</Empty>}
      <ul className="ws-index">
        {list.data?.map((p) => (
          <li key={p.id}>
            <a className="ws-index-item" href={href("practice", p.id)}>
              <span className="ws-index-title">{str(p.data.prompt).slice(0, 140) || "Untitled"}</span>
              <span className="ws-index-meta">{name(str(p.data.concept_id))} · {str(p.data.mode) || "mode not reported"} · {str(p.data.label) || (str(p.data.basis) === "hypothetical" ? "hypothetical scenario" : "source fact")} · <StatusTag status={str(p.data.status, "not reported")} /> <StatusTag status={str(obj(p.data.rubric).status, "unassessed")} label={rubricLabel(str(obj(p.data.rubric).status))} /></span>
            </a>
          </li>
        ))}
      </ul>
    </>
  )
}

function NewPractice({ conceptId }: { conceptId?: string }) {
  const concepts = useResource<Rec[]>("/concepts")
  const [cid, setCid] = useState(conceptId ?? "")
  const concept = concepts.data?.find((c) => c.id === cid)
  const sessionId = concept ? str(concept.data.session_id) : null
  const session = useResource<Rec>(sessionId ? `/sessions/${encodeURIComponent(sessionId)}` : null)
  const [mode, setMode] = useState("production-reasoning")
  const [basis, setBasis] = useState<"source_fact" | "hypothetical">("source_fact")
  const [prompt, setPrompt] = useState("")
  const [points, setPoints] = useState<string[]>([""])
  const [hints, setHints] = useState("")
  const [span, setSpan] = useState<SpanRef | null>(null)
  const { busy, error, run } = useAction()
  useUnsaved(!!prompt || points.some(Boolean))

  const cs = concept ? conceptSpan(concept.data) : null
  const role = cs?.source ?? "transcript"
  const rawSource = session.data ? sessionSources(session.data)[role] : undefined
  const sourceRevoked = !!rawSource?.revoked
  const source = sourceRevoked ? undefined : rawSource
  const effective = span ?? (cs ? { start: cs.start, end: cs.end } : null)
  const quote = source && effective ? sliceLines(source.text, effective.start, effective.end) : ""
  const cleanPoints = points.map((p) => p.trim()).filter(Boolean)
  const staleConcept = concept && session.data ? Number(obj(concept.data.span).session_version) !== Number(session.data.data.current_version) : false

  async function submit(e: React.FormEvent) {
    e.preventDefault()
    if (!effective) return
    const out: { rec?: Rec } = {}
    const body: Record<string, unknown> = {
      concept_id: cid, mode, prompt: prompt.trim(), expected_points: cleanPoints, source: role,
      source_start: effective.start, source_end: effective.end, basis,
      hints: hints.split("\n").map((h) => h.trim()).filter(Boolean),
    }
    // A source-fact item must carry the exact cited text; the server re-checks it against the span.
    if (basis === "source_fact") body.quotes = [quote]
    const ok = await run(async () => {
      out.rec = await ws.post<Rec>("/practice", body)
    })
    if (ok && out.rec) {
      setPrompt("")
      setPoints([""])
      navigate(href("practice", out.rec.id))
    }
  }

  return (
    <>
      <PageHeader eyebrow="Practice · new question" title="Write a question you can check" lede="Expected points are your own rubric. The item stays unassessed and is not mastery evidence until you review the rubric and your attempts." />
      <Tabs current="items" />
      <form className="ws-form ws-section" onSubmit={submit}>
        {concepts.error && <ErrorNotice error={concepts.error} what="concepts" />}
        <Field label="Concept" required>
          {(i) => (
            <select id={i} className="ws-input" value={cid} onChange={(e) => { setCid(e.target.value); setSpan(null) }} required>
              <option value="">Choose a concept…</option>
              {concepts.data?.map((c) => <option key={c.id} value={c.id}>{str(c.data.name)}{str(c.data.skill_id) && ` (${str(c.data.skill_id)})`}</option>)}
            </select>
          )}
        </Field>
        {staleConcept && <Notice tone="warn" title="Concept is on an older source version">Record the concept again against the current version before writing questions.</Notice>}
        <fieldset className="ws-fieldset">
          <legend className="ws-label">Mode</legend>
          <Segmented label="Mode" value={mode} onChange={setMode} options={MODES} />
          {mode === "production-reasoning" && <p className="ws-hint">Interfaces, failure paths, observability and trade-offs — no code writing required. Not proof of hands-on engineering readiness.</p>}
          {mode === "work-interview" && <p className="ws-hint">Practice only. A good answer does not create or approve a work fact, and is not concept assessment.</p>}
        </fieldset>
        <fieldset className="ws-fieldset">
          <legend className="ws-label">Basis</legend>
          <Segmented label="Basis" value={basis} onChange={setBasis} options={[{ value: "source_fact", label: "Source fact (quoted)" }, { value: "hypothetical", label: "Hypothetical scenario" }]} />
          <p className="ws-hint">{basis === "source_fact" ? "The cited lines are sent as an exact quote. Lines with an unresolved teacher reference cannot be quizzed as fact." : "Practice only; hypothetical items never count toward assessment."}</p>
        </fieldset>
        <Field label="Question" required>{(i) => <textarea id={i} className="ws-input" rows={3} value={prompt} onChange={(e) => setPrompt(e.target.value)} />}</Field>
        <fieldset className="ws-fieldset">
          <legend className="ws-label">Expected points</legend>
          {points.map((p, i) => (
            <div key={i} className="ws-row">
              <label className="ws-sr" htmlFor={`pt-${i}`}>Expected point {i + 1}</label>
              <input id={`pt-${i}`} className="ws-input" value={p} onChange={(e) => setPoints(points.map((x, j) => (j === i ? e.target.value : x)))} />
              {points.length > 1 && <Btn variant="ghost" onClick={() => setPoints(points.filter((_, j) => j !== i))} aria-label={`Remove point ${i + 1}`}>Remove</Btn>}
            </div>
          ))}
          <Btn variant="ghost" onClick={() => setPoints([...points, ""])}>Add point</Btn>
        </fieldset>
        <Field label="Hints (optional)" hint="One per line, written by you. Using a hint is logged on the attempt.">{(i, dsc) => <textarea id={i} aria-describedby={dsc} className="ws-input" rows={2} value={hints} onChange={(e) => setHints(e.target.value)} />}</Field>
        {session.error && <ErrorNotice error={session.error} what="the concept's session" />}
        {sourceRevoked && <Notice tone="blocked" title="Cited source revoked">This concept's {role} source was revoked, so new questions cannot cite it.</Notice>}
        {concept && session.data && !source && !sourceRevoked && <Notice tone="error" title="Cited source not available">The session did not return its {role} text, so no span can be quoted.</Notice>}
        {source && (
          <fieldset className="ws-fieldset">
            <legend className="ws-label">Cited span</legend>
            <p className="ws-hint">Defaults to the concept's lines. Enter start and end line numbers to cite another {role} span, or select text with the mouse.</p>
            <SourceView text={source.text} expectedHash={source.sha256} label={`${str(session.data?.data.title)} — ${role}`} highlight={effective ?? undefined} onSelectRange={setSpan} />
            {quote && <blockquote className="ws-quote"><span className="ws-label">{basis === "source_fact" ? "Quote sent for source check" : "Context (not quoted)"}</span>{quote}</blockquote>}
          </fieldset>
        )}
        {error && <Notice tone={error.status === 422 || error.status === 409 ? "warn" : "error"} title="Not saved — your question is still here">{error.message}</Notice>}
        <Btn type="submit" disabled={busy || !cid || !prompt.trim() || cleanPoints.length === 0 || !effective || !source || staleConcept || (basis === "source_fact" && !quote.trim())}>Save question</Btn>
      </form>
    </>
  )
}

function PracticeItem({ id }: { id: string }) {
  const rec = useResource<Rec & { derived?: unknown }>(`/practice/${encodeURIComponent(id)}`)
  const concepts = useResource<Rec[]>("/concepts")
  const caps = useResource<Record<string, unknown>>("/capabilities")
  const ai = useResource<Record<string, unknown>>("/ai")
  const [answer, setAnswer] = useState("")
  const [hinted, setHinted] = useState(false)
  const [revealed, setRevealed] = useState(false)
  const [challenge, setChallenge] = useState("")
  const [sourceOpen, setSourceOpen] = useState(false)
  const { busy, error, run } = useAction()
  useUnsaved(!!answer || !!challenge)

  const concept = concepts.data?.find((c) => c.id === str(rec.data?.data.concept_id))
  const sessionId = str(obj(rec.data?.data.span).session_id) || (concept ? str(concept.data.session_id) : "")
  const citedSourceId = str(obj(rec.data?.data.span).source_id)


  if (rec.loading && !rec.data) return <Loading what="the question" />
  if (rec.error && !rec.data) return <ErrorNotice error={rec.error} what="this question" onRetry={() => void rec.reload()} />
  if (!rec.data) return null
  const r = rec.data
  const d = r.data
  const derived = obj(r.derived)
  const rubric = obj(d.rubric)
  const points = arr(rubric.points).map(String)
  const hintList = arr(d.hints).map(String)
  const attempts = arr(derived.attempts).map(obj)
  const reviews = arr(derived.reviews).map(obj)
  const challenges = arr(derived.challenges).map(obj)
  const states = arr(derived.attempt_states).map(obj)
  const issues = arr(derived.eligibility_issues).map(String)
  const span = obj(d.span)
  const lines = arr<number>(span.lines)
  const role = str(span.source) === "code" ? "code" : "transcript"
  const retired = str(d.status, "active") !== "active"
  const revoked = derived.revoked === true
  const active = !retired && !revoked
  const base = `/practice/${encodeURIComponent(id)}`
  const egress = egressFrom(caps.data)
  const aiInfo = obj(ai.data)
  const aiGrant = obj(obj(aiInfo.grant).data)
  // UC-13 S4.8: a grade is proposed only when /ai shows `grade` granted for course material and answers and its route has no problem.
  function gradeBlock() {
    if (!active) return "practice on this item is closed"
    if (egress === false) return "external model processing is off"
    if (ai.error) return "AI use settings could not be read"
    if (!ai.data) return "checking AI use settings"
    if (aiGrant.enabled !== true) return "AI use is off in Settings"
    const classes = arr(aiGrant.data_classes).map(String)
    if (!arr(aiGrant.purposes).map(String).includes("grade") || !classes.includes("course_private") || !classes.includes("answers")) return "the grade purpose is not granted for course material and answers in Settings"
    const problem = arr(aiInfo.route_problems).map(obj).find((p) => str(p.purpose) === "grade")
    return problem ? `its model route is blocked (${str(problem.code)})` : ""
  }
  const gradeBlocked = gradeBlock()
  const ungraded = attempts.some((a) => { const ad = obj(a.data); return !ad.ai_grade && ad.dont_know !== true })

  async function submitAttempt(dontKnow: boolean) {
    const body = { answer: dontKnow ? "" : answer, hinted, revealed, dont_know: dontKnow }
    if (await run(() => ws.post(`${base}/attempts`, body))) {
      setAnswer("")
      setHinted(false)
      setRevealed(false)
      await rec.reload()
    }
  }

  return (
    <>
      <PageHeader eyebrow={`Practice · ${str(d.mode)} · ${str(d.label, str(d.basis))}`} title={str(concept?.data.name, "Practice question")} actions={<a className="ws-btn ws-btn--ghost" href={href("practice")}>All questions</a>} />
      <Tabs current="items" />
      <RecordMeta record={r} />
      <p className="ws-eyebrow">
        <StatusTag status={retired ? "retired" : "active"} />{revoked && <> <StatusTag status="revoked" label="source revoked" /></>} <StatusTag status={str(rubric.status) === "user_reviewed" ? "confirmed" : "unassessed"} label={`rubric ${str(rubric.status, "not reported").replace(/_/g, " ")}`} /> <StatusTag status={str(obj(d.source_check).status) === "passed" ? "validated" : "provisional"} label={`source check ${str(obj(d.source_check).status, "not reported").replace(/_/g, " ")}`} />
      </p>
      {revoked && <Notice tone="blocked" title="Practice closed — cited source revoked">The cited text is withheld; new attempts and rubric confirmation are blocked. Earlier history stays visible.</Notice>}
      {issues.length > 0 && (
        <Notice tone="info" title="Attempts on this item do not count toward assessment yet">
          <ul className="ws-plain">{issues.map((x, i) => <li key={i}>{x}</li>)}</ul>
        </Notice>
      )}
      <blockquote className="ws-prompt">{str(d.prompt)}</blockquote>
      <div className="ws-row">
        <Btn variant="ghost" onClick={() => setSourceOpen(true)} disabled={revoked || !sessionId || !citedSourceId || lines.length !== 2} title={revoked ? "Cited source revoked; text withheld" : undefined}>Show cited source ({role} lines {lines.join("–") || "?"})</Btn>
      </div>

      {active ? (
        <section className="ws-section" aria-labelledby="pr-ans">
          <h2 id="pr-ans" className="ws-h3">Your answer</h2>
          <Field label="Answer" hint="Plain language is fine. Language polish is not what is being checked.">
            {(i, dsc) => <textarea id={i} aria-describedby={dsc} className="ws-input ws-textarea" rows={6} value={answer} onChange={(e) => setAnswer(e.target.value)} />}
          </Field>
          <div className="ws-row">
            <Btn disabled={busy || !answer.trim()} onClick={() => void submitAttempt(false)}>Record attempt</Btn>
            <Btn variant="quiet" disabled={busy} onClick={() => void submitAttempt(true)}>I don't know</Btn>
            <Btn variant="ghost" disabled={hinted || hintList.length === 0} title={hintList.length === 0 ? "No hints were written for this item" : undefined} onClick={() => setHinted(true)}>Hint</Btn>
            <Btn variant="ghost" disabled={revealed} onClick={() => window.confirm("Reveal the expected points? This attempt will be logged as revealed.") && setRevealed(true)}>Reveal</Btn>
          </div>
          {(hinted || revealed) && (
            <div className="ws-proposal">
              <p className="ws-label">{revealed ? "Expected points (revealed — logged on this attempt)" : "Hints (logged on this attempt)"}</p>
              <ul className="ws-plain">{(revealed ? points : hintList).map((p, i) => <li key={i}>{p}</li>)}</ul>
            </div>
          )}
        </section>
      ) : (
        retired && <Notice tone="info" title="This item is retired">Its history is kept; new attempts are not accepted.</Notice>
      )}

      {error && <Notice tone={error.isConflict ? "warn" : "error"} title={error.isConflict ? "Item changed elsewhere — your text is kept" : "Not saved"}>{error.message} {error.isConflict && <Btn variant="quiet" onClick={() => void rec.reload()}>Load latest</Btn>}</Notice>}

      <section className="ws-section" aria-labelledby="pr-att">
        <h2 id="pr-att" className="ws-h3">Attempts</h2>
        {attempts.length === 0 && <p className="ws-hint">No attempts yet.</p>}
        {ungraded && gradeBlocked && <p className="ws-hint">Propose a grade (AI) unavailable — {gradeBlocked}.</p>}
        <ol className="ws-timeline">
          {attempts.map((a) => {
            const aid = str(a.id)
            return (
              <AttemptReview
                key={aid}
                attempt={a}
                state={states.find((x) => str(x.attempt_id) === aid)}
                reviews={reviews.filter((x) => str(obj(x.data).attempt_id) === aid)}
                points={points}
                disabled={busy}
                gradeBlocked={!!gradeBlocked}
                onProposeGrade={() => void run(() => ws.post(`${base}/attempts/${encodeURIComponent(aid)}/propose-grade`)).then((ok) => { if (ok) void rec.reload() })}
                onReview={(body) => void run(() => ws.post(`${base}/attempts/${encodeURIComponent(aid)}/review`, body)).then((ok) => { if (ok) void rec.reload() })}
                onChallenge={(reason) => void run(() => ws.post(`${base}/challenge`, { reason, attempt_id: aid })).then((ok) => { if (ok) void rec.reload() })}
              />
            )
          })}
        </ol>
      </section>

      <section className="ws-section" aria-labelledby="pr-rub">
        <h2 id="pr-rub" className="ws-h3">Rubric and challenges</h2>
        <ol className="ws-plain">{points.map((p, i) => <li key={i}>{i + 1}. {p}</li>)}</ol>
        <p className="ws-hint">Confirm the rubric only if the points are correct and supported by the cited lines; retire the item if not. Only quoted source-fact items can be confirmed.</p>
        {active && (
          <div className="ws-row">
            <Btn variant="quiet" disabled={busy || str(rubric.status) === "user_reviewed" || str(d.basis) !== "source_fact"} onClick={() => void run(() => ws.post(`${base}/rubric-review`, { decision: "confirm" }, r.revision)).then((ok) => { if (ok) void rec.reload() })}>Confirm rubric</Btn>
            <Btn variant="danger" disabled={busy} onClick={() => window.confirm("Retire this question? Its history is kept.") && void run(() => ws.post(`${base}/rubric-review`, { decision: "retire" }, r.revision)).then((ok) => { if (ok) void rec.reload() })}>Retire</Btn>
          </div>
        )}
        <Field label="Challenge this question">{(i) => <textarea id={i} className="ws-input" rows={2} value={challenge} onChange={(e) => setChallenge(e.target.value)} />}</Field>
        <Btn variant="quiet" disabled={busy || !challenge.trim()} onClick={() => void run(() => ws.post(`${base}/challenge`, { reason: challenge.trim() })).then((ok) => { if (ok) { setChallenge(""); void rec.reload() } })}>Submit challenge</Btn>
        {challenges.length > 0 && (
          <ol className="ws-timeline">
            {challenges.map((c) => {
              const cd = obj(c.data)
              const open = str(cd.status) === "open"
              return (
                <li key={str(c.id)}>
                  <StatusTag status={open ? "disputed" : "resolved"} label={open ? "open challenge" : `resolved: ${str(cd.outcome)}`} /> {str(cd.reason)} <span className="ws-meta">{when(str(c.created_at))}{str(cd.attempt_id) && " · on one attempt"}</span>
                  {open && (
                    <div className="ws-row">
                      {(["upheld", "changed", "retire_item"] as const).map((o) => (
                        <Btn key={o} variant="ghost" disabled={busy} onClick={() => void run(() => ws.post(`${base}/challenges/${encodeURIComponent(str(c.id))}/resolve`, { outcome: o }, Number(c.revision))).then((ok) => { if (ok) void rec.reload() })}>
                          {o === "upheld" ? "Item stands" : o === "changed" ? "Item was wrong — re-review" : "Retire item"}
                        </Btn>
                      ))}
                    </div>
                  )}
                </li>
              )
            })}
          </ol>
        )}
      </section>

      <Drawer open={sourceOpen} title="Cited source" onClose={() => setSourceOpen(false)}>
        {sourceOpen && <CitedSource sessionId={sessionId} sourceId={citedSourceId} span={span} role={role} lines={lines} />}
      </Drawer>
    </>
  )
}


function CitedSource({ sessionId, sourceId, span, role, lines }: {
  sessionId: string
  sourceId: string
  span: Record<string, unknown>
  role: "code" | "transcript"
  lines: number[]
}) {
  // Mount only while the drawer is open; a fresh open cannot flash cached source text.
  const cited = useResource<Rec & { session_version: number; current_version: number }>(`/sessions/${encodeURIComponent(sessionId)}/sources/${encodeURIComponent(sourceId)}`)
  const region = useRef<HTMLDivElement>(null)
  const status = useRef<HTMLParagraphElement>(null)
  const restoreSourceFocus = useRef(false)
  const { reload } = cited
  const start = lines.length === 2 ? Number(lines[0]) : NaN
  const end = lines.length === 2 ? Number(lines[1]) : NaN
  // A fresh highlight object would make SourceView scroll back to the cited lines on every render.
  const highlight = useMemo(() => (Number.isNaN(start) || Number.isNaN(end) ? undefined : { start, end }), [start, end])

  // The viewer is about to be hidden or removed; park focus on the persistent status so it is not dropped to the page.
  const holdFocus = useCallback(() => {
    const active = document.activeElement
    if (!region.current || !status.current || !active || active === status.current || !region.current.contains(active)) return
    restoreSourceFocus.current = true
    status.current.focus()
  }, [])

  useEffect(() => {
    const onReturn = () => {
      if (document.hidden) return
      holdFocus()
      void reload()
    }
    document.addEventListener("visibilitychange", onReturn)
    window.addEventListener("focus", onReturn)
    return () => {
      document.removeEventListener("visibilitychange", onReturn)
      window.removeEventListener("focus", onReturn)
    }
  }, [reload, holdFocus])

  const source = cited.data
  const identityMatches = !!source && source.id === sourceId && str(source.data.sha256) === str(span.sha256) && str(source.data.role) === role && Number(source.session_version) === Number(span.session_version)
  // Text stays in the DOM only while re-checking a source that was verified and has not since failed; errors and mismatches unmount it.
  // visibility (not display) keeps layout so both scroll positions survive; inert and aria-hidden keep it unreachable meanwhile.
  const verified = identityMatches && !cited.error
  const showSource = verified && !cited.loading
  const message = cited.loading
    ? verified ? "Re-checking the exact cited source; its text is hidden until the check finishes." : "Loading the exact cited source…"
    : cited.error
      ? "The exact cited source could not be loaded; its text is withheld."
      : !source
        ? ""
        : identityMatches
          ? `Showing the exact cited ${role} version ${str(source.session_version)}.`
          : "Cited source identity mismatch; its text is withheld."

  useEffect(() => {
    if (cited.loading || !restoreSourceFocus.current) return
    restoreSourceFocus.current = false
    if (!showSource || document.activeElement !== status.current) return
    region.current?.querySelector<HTMLElement>(".ws-source-body")?.focus()
  }, [cited.loading, showSource])

  return (
    <div ref={region}>
      <p ref={status} className="ws-hint" role="status" tabIndex={-1}>{message}</p>
      {cited.error && <ErrorNotice error={cited.error} what="the exact cited source" onRetry={() => { holdFocus(); void reload() }} />}
      {!cited.loading && !cited.error && source && !identityMatches && <Notice tone="blocked" title="Cited source identity mismatch">The returned source does not match the question stored ID, version, hash and role. Its text is withheld.</Notice>}
      {verified && source && (
        <div style={showSource ? undefined : { visibility: "hidden" }} inert={!showSource || undefined} aria-hidden={!showSource || undefined}>
          {Number(source.current_version) !== Number(source.session_version) && <Notice tone="info" title="Historical source version">This question cites version {str(source.session_version)}. The session is now at version {str(source.current_version)}; the immutable cited version is shown below.</Notice>}
          <SourceView text={str(source.data.text)} expectedHash={str(span.sha256)} label={`${role} — cited version ${str(source.session_version)}`} highlight={highlight} />
        </div>
      )}
    </div>
  )
}

function AttemptReview({ attempt, state, reviews, points, disabled, gradeBlocked, onProposeGrade, onReview, onChallenge }: {
  attempt: Record<string, unknown>
  state?: Record<string, unknown>
  reviews: Record<string, unknown>[]
  points: string[]
  disabled: boolean
  gradeBlocked: boolean
  onProposeGrade: () => void
  onReview: (body: unknown) => void
  onChallenge: (reason: string) => void
}) {
  const [verdict, setVerdict] = useState("")
  const [met, setMet] = useState<number[]>([])
  const [note, setNote] = useState("")
  const a = obj(attempt.data)
  const excluded = arr(state?.excluded_reasons).map(String)
  const latest = str(state?.verdict)
  const dontKnow = a.dont_know === true
  const grade = obj(a.ai_grade)
  const gradePoints = arr(grade.points).map(obj)
  const accepted = str(state?.basis) === "ai_proposed_owner_accepted"
  return (
    <li>
      <p className="ws-prose">{dontKnow ? <em>I don't know</em> : str(a.answer)}</p>
      <p className="ws-meta">
        Attempt {str(a.sequence)} · {when(str(attempt.created_at))}
        {a.hinted === true && " · hinted"}
        {a.revealed === true && " · revealed"} · <StatusTag status={latest || "unassessed"} label={latest ? `self-review: ${latest.replace(/_/g, " ")}` : "not graded"} />
        {state && (state.counts_toward_mastery === true ? " · counts toward assessment" : " · does not count")}
      </p>
      {excluded.length > 0 && <p className="ws-hint">Why not: {excluded.join("; ")}</p>}
      {reviews.length > 0 && <p className="ws-hint">{reviews.length} review{reviews.length === 1 ? "" : "s"} recorded.</p>}
      {gradePoints.length > 0 ? (
        <div className="ws-proposal">
          <p className="ws-label"><StatusTag status={accepted ? "accepted" : "proposed"} label={accepted ? "AI grade accepted by you" : "AI-proposed grade, not a review"} /> {str(grade.verdict).replace(/_/g, " ")}</p>
          <ul className="ws-plain">
            {gradePoints.map((p) => (
              <li key={Number(p.index)}>{p.met === true ? "Met" : "Not met"}: {points[Number(p.index)] ?? `point ${Number(p.index) + 1}`}{str(p.quote_from_answer) && <> — <q>{str(p.quote_from_answer)}</q></>}</li>
            ))}
          </ul>
          {!accepted && <Btn variant="quiet" disabled={disabled} onClick={() => onReview({ verdict: str(grade.verdict), points_met: gradePoints.filter((p) => p.met === true).map((p) => Number(p.index)), accepted_ai_grade: true })}>Accept AI grade</Btn>}
        </div>
      ) : (
        !dontKnow && <Btn variant="ghost" disabled={disabled || gradeBlocked} onClick={onProposeGrade}>Propose a grade (AI)</Btn>
      )}
      <details className="ws-details">
        <summary>Review this attempt yourself</summary>
        <fieldset className="ws-fieldset">
          <legend className="ws-label">Points covered</legend>
          {points.map((p, i) => (
            <label key={i} className="ws-check">
              <input type="checkbox" checked={met.includes(i)} onChange={(e) => setMet(e.target.checked ? [...met, i] : met.filter((x) => x !== i))} /> {p}
            </label>
          ))}
        </fieldset>
        <Segmented
          label="Verdict"
          value={verdict}
          onChange={setVerdict}
          options={[
            { value: "meets", label: "Meets", disabled: met.length !== points.length || dontKnow, note: met.length !== points.length ? "needs every point" : undefined },
            { value: "partial", label: "Partial" },
            { value: "not_yet", label: "Not yet" },
            { value: "unsure", label: "Unsure" },
          ]}
        />
        <label className="ws-sr" htmlFor={`rv-${str(attempt.id)}`}>Review note</label>
        <input id={`rv-${str(attempt.id)}`} className="ws-input" placeholder="Note (optional)" value={note} onChange={(e) => setNote(e.target.value)} />
        <div className="ws-row">
          <Btn variant="quiet" disabled={disabled || !verdict} onClick={() => onReview(note.trim() ? { verdict, points_met: met, note: note.trim() } : { verdict, points_met: met })}>Save review</Btn>
          <Btn variant="ghost" disabled={disabled} onClick={() => { const reason = window.prompt("Why should this attempt be excluded or re-reviewed?"); if (reason?.trim()) onChallenge(reason.trim()) }}>Challenge attempt</Btn>
        </div>
      </details>
    </li>
  )
}

const PREFIXES = ["Studied ", "Self-study: ", "Assessed in practice: "]

function BridgePage() {
  const list = useResource<Rec[]>("/bridge")
  const concepts = useResource<Rec[]>("/concepts")
  const [cid, setCid] = useState("")
  const [prefix, setPrefix] = useState(PREFIXES[0])
  const [rest, setRest] = useState("")
  const { busy, error, run } = useAction()
  useUnsaved(!!rest)
  const name = (id: string) => str(concepts.data?.find((c) => c.id === id)?.data.name, id)

  async function propose(e: React.FormEvent) {
    e.preventDefault()
    if (await run(() => ws.post("/bridge", { concept_id: cid, wording: prefix + rest.trim(), destination: "learning-note" }))) {
      setRest("")
      await list.reload()
    }
  }

  return (
    <>
      <PageHeader
        eyebrow="Practice · bridge"
        title="Learning notes, not work claims"
        lede="A bridge note records what you studied. It never becomes employment history, impact or production ownership — those need real evidence in Career Evidence."
      />
      <Tabs current="bridge" />
      <form className="ws-form ws-section" onSubmit={propose}>
        <h2 className="ws-h2">Propose a learning note</h2>
        <Field label="Concept" required>
          {(i) => (
            <select id={i} className="ws-input" value={cid} onChange={(e) => setCid(e.target.value)} required>
              <option value="">Choose a concept…</option>
              {concepts.data?.map((c) => <option key={c.id} value={c.id}>{str(c.data.name)}</option>)}
            </select>
          )}
        </Field>
        <fieldset className="ws-fieldset">
          <legend className="ws-label">Wording starts with</legend>
          <Segmented label="Wording prefix" value={prefix} onChange={setPrefix} options={PREFIXES.map((p) => ({ value: p, label: p.trim() }))} />
          {prefix.startsWith("Assessed") && <p className="ws-hint">Accepted only when a reviewed practice attempt shows you can explain this concept.</p>}
        </fieldset>
        <Field label="Wording" hint="No production, impact or numeric claims.">{(i, d) => <input id={i} aria-describedby={d} className="ws-input" value={rest} onChange={(e) => setRest(e.target.value)} />}</Field>
        <p className="ws-meta">Preview: <q>{prefix + rest.trim()}</q> → destination: learning note</p>
        {error && <Notice tone="error" title="Not saved">{error.message}</Notice>}
        <Btn type="submit" disabled={busy || !cid || !rest.trim()}>Propose note</Btn>
      </form>
      <section className="ws-section" aria-labelledby="br-list">
        <h2 id="br-list" className="ws-h2">Proposals</h2>
        {list.error && <ErrorNotice error={list.error} what="bridge notes" />}
        {list.data?.length === 0 && <p className="ws-hint">No proposals.</p>}
        <ul className="ws-index">
          {list.data?.map((b) => {
            const st = str(b.data.status) || str(b.data.decision) || "proposed"
            return (
              <li key={b.id} className="ws-index-item">
                <span className="ws-index-title">{str(b.data.wording)}</span>
                <span className="ws-index-meta"><StatusTag status={st} /> {name(str(b.data.concept_id))} · learning note</span>
                <RecordMeta record={b} />
                {(st === "proposed" || st === "deferred") && (
                  <div className="ws-row">
                    {(["accept", "reject", "defer"] as const).map((dc) => (
                      <Btn key={dc} variant={dc === "accept" ? "primary" : "quiet"} disabled={busy} onClick={() => void run(() => ws.post(`/bridge/${encodeURIComponent(b.id)}/decision`, { decision: dc }, b.revision)).then((ok) => { if (ok) void list.reload() })}>
                        {dc[0].toUpperCase() + dc.slice(1)}
                      </Btn>
                    ))}
                  </div>
                )}
              </li>
            )
          })}
        </ul>
      </section>
    </>
  )
}
