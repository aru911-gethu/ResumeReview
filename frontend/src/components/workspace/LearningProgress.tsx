import { useState } from "react"
import { useResource } from "@/hooks/useResource"
import { arr, obj, str, when, ws, WsError } from "@/lib/workspace"
import { egressFrom } from "@/lib/capabilities"
import { Btn, Empty, ErrorNotice, Field, Loading, Notice, StatusTag } from "@/components/workspace/ui"

// UC-13 S4.10: work facts and the learning stage stay in separate columns; there is no combined number.
const STAGES = ["unknown", "introduced", "can_explain", "can_apply", "can_transfer"]
const STAGE_LABEL: Record<string, string> = { unknown: "Unknown", introduced: "Introduced", can_explain: "Can explain", can_apply: "Can apply", can_transfer: "Can transfer" }
const ASK_CLASSES = ["jd_public", "career_private", "course_private"]

interface ProgressRow {
  skill_id: string
  name: string
  demand: { roles: number; roles_total: number; as_must: number } | null
  work_facts: { confirmed: number; unconfirmed: number }
  learning_stage: string
  last_practised_at: string | null
  next_due_at: string | null
  plan_status: string | null
}
interface Citation {
  kind: string
  id: string
  label: string
  href: string
}
interface Answer {
  answer: string
  citations: Citation[]
}

function StageBar({ stage }: { stage: string }) {
  const reached = STAGES.indexOf(stage)
  return (
    <span className="ws-stage">
      <span className="ws-stagebar" aria-hidden="true">
        {STAGES.map((s, i) => <span key={s} className={i <= reached ? "ws-stagebar-step ws-stagebar-step--on" : "ws-stagebar-step"} />)}
      </span>
      {STAGE_LABEL[stage] ?? stage}
    </span>
  )
}

export function ProgressView() {
  const progress = useResource<{ skills: ProgressRow[] }>("/learning/progress")
  const rows = progress.data?.skills ?? []
  return (
    <section aria-labelledby="lg" className="ws-detail">
      <h2 id="lg" className="ws-h2">Progress by skill</h2>
      {progress.loading && !progress.data && <Loading what="progress" />}
      {progress.error && <ErrorNotice error={progress.error} what="progress" onRetry={() => void progress.reload()} />}
      {progress.data && rows.length === 0 && <Empty title="No skills yet">Add skills to your roles, facts or concepts.</Empty>}
      {rows.length > 0 && (
        <div className="ws-table-wrap"><table className="ws-table">
          <caption className="ws-label">Work facts and learning stage, per skill</caption>
          <thead><tr><th scope="col">Skill</th><th scope="col">Saved roles asking</th><th scope="col">Work facts</th><th scope="col">Learning stage</th><th scope="col">Last practised</th><th scope="col">Next revisit</th><th scope="col">Plan</th></tr></thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.skill_id}>
                <th scope="row">{r.name}</th>
                <td>{r.demand ? `${r.demand.roles} of ${r.demand.roles_total} (must have in ${r.demand.as_must})` : "None"}</td>
                <td>{r.work_facts.confirmed} confirmed, {r.work_facts.unconfirmed} unconfirmed</td>
                <td><StageBar stage={r.learning_stage} /></td>
                <td>{r.last_practised_at ? when(r.last_practised_at) : "Never"}</td>
                <td>{r.next_due_at ? when(r.next_due_at) : "None"}</td>
                <td>{r.plan_status ? <StatusTag status={r.plan_status} /> : "Not in plan"}</td>
              </tr>
            ))}
          </tbody>
        </table></div>
      )}
    </section>
  )
}

export function AskPanel() {
  const ai = useResource<Record<string, unknown>>("/ai")
  const caps = useResource<Record<string, unknown>>("/capabilities")
  const [question, setQuestion] = useState("")
  const [answer, setAnswer] = useState<Answer | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<WsError | null>(null)
  const aiInfo = obj(ai.data)
  const aiGrant = obj(obj(aiInfo.grant).data)

  function askBlock() {
    if (egressFrom(caps.data) === false) return "external model processing is off"
    if (ai.error) return "AI use settings could not be read"
    if (!ai.data) return "checking AI use settings"
    if (aiGrant.enabled !== true) return "AI use is off in Settings"
    const classes = arr(aiGrant.data_classes).map(String)
    if (!arr(aiGrant.purposes).map(String).includes("query") || !ASK_CLASSES.every((c) => classes.includes(c))) return "the query purpose is not granted for job, career and course data in Settings"
    const problem = arr(aiInfo.route_problems).map(obj).find((p) => str(p.purpose) === "query")
    return problem ? `its model route is blocked (${str(problem.code)})` : ""
  }
  const block = askBlock()

  async function ask() {
    setBusy(true)
    setError(null)
    try {
      setAnswer(await ws.post<Answer>("/ask", { question: question.trim() }))
    } catch (err) {
      setError(err instanceof WsError ? err : new WsError(String(err), 0, null))
    } finally {
      setBusy(false)
    }
  }

  return (
    <section aria-labelledby="la" className="ws-detail">
      <h2 id="la" className="ws-h2">Ask</h2>
      <Field label="Question about your skills, gaps and plan">{(i) => <textarea id={i} className="ws-input" rows={2} maxLength={2000} value={question} onChange={(e) => setQuestion(e.target.value)} />}</Field>
      <div className="ws-row">
        <Btn variant="quiet" disabled={!!block || busy || !question.trim()} onClick={() => void ask()}>Ask</Btn>
        {block && <span className="ws-hint">Unavailable — {block}.</span>}
      </div>
      {error && <Notice tone="error" title="No answer">{error.message}</Notice>}
      {answer && (
        <div role="status">
          <p>{answer.answer} <StatusTag status="provisional" label="AI drafted" /></p>
          {answer.citations.length > 0 && (
            <ul className="ws-plain">
              {answer.citations.map((c) => <li key={c.id}><a href={c.href}>{c.label}</a> <span className="ws-meta">{c.kind === "opportunity" ? "role" : c.kind}</span></li>)}
            </ul>
          )}
        </div>
      )}
    </section>
  )
}
