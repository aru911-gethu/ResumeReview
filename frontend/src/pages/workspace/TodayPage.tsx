import { useResource } from "@/hooks/useResource"
import { href } from "@/hooks/useHashRoute"
import { arr, obj, str, type WsRecord } from "@/lib/workspace"
import { egressFrom, featuresFrom, rendererFrom } from "@/lib/capabilities"
import { Empty, ErrorNotice, Loading, Notice, PageHeader, StatusTag } from "@/components/workspace/ui"

const COUNT_LABELS: Record<string, string> = {
  evidence: "Career evidence",
  opportunities: "Opportunities",
  resumes: "Resume drafts",
  applications: "Applications",
  sessions: "Learning sessions",
  concepts: "Concepts",
  practice: "Practice items",
  bridge: "Bridge notes",
}

export function TodayPage() {
  const summary = useResource<Record<string, unknown>>("/summary")
  const caps = useResource<Record<string, unknown>>("/capabilities")
  const tasks = useResource<WsRecord[]>("/tasks")

  const s = obj(summary.data)
  const counts = Object.entries(obj(s.counts)).filter(([, v]) => typeof v === "number") as [string, number][]
  const total = counts.reduce((n, [, v]) => n + v, 0)
  // UC-09 S1.9: the decision queue, ordered by what blocks an application first; older servers send next_actions only.
  const queue = arr(s.queue).map(obj).filter((q) => str(q.title) && str(q.href).startsWith("#/"))
  const actions = queue.length > 0
    ? queue.map((q) => ({ label: str(q.title), href: str(q.href), reason: str(q.reason), count: typeof q.count === "number" ? q.count : 1 }))
    : arr(s.next_actions).map(obj).filter((a) => str(a.label) && str(a.href).startsWith("#/"))
        .map((a) => ({ label: str(a.label), href: str(a.href), reason: str(a.reason), count: 1 }))
  const pending = typeof s.pending_approvals === "number" ? s.pending_approvals : undefined
  const egress = egressFrom(caps.data)
  const renderer = rendererFrom(caps.data)
  const openTasks = (tasks.data ?? []).filter((t) => ["queued", "running", "awaiting_input"].includes(str(t.data.state)))

  return (
    <>
      <PageHeader
        eyebrow="Today"
        title="Where things stand"
        lede="What needs you, ordered by what blocks an application first. Everything comes straight from your workspace records; nothing is estimated or filled in for you."
      />

      {summary.loading && !summary.data && <Loading what="the workspace summary" />}
      {summary.error && <ErrorNotice error={summary.error} what="the workspace summary" onRetry={() => void summary.reload()} />}

      {summary.data && total === 0 && (
        <section className="ws-section ws-firstrun" aria-labelledby="firstrun">
          <h2 id="firstrun" className="ws-h2">Set up the workspace</h2>
          <ol className="ws-steps">
            <li>
              <a href={href("evidence")}>Add career evidence</a> — paste a work note or résumé excerpt. It is kept verbatim and stays private until you approve it.
            </li>
            <li>
              <a href={href("opportunities")}>Paste a job description</a> — confirm the requirements yourself before anything is matched.
            </li>
            <li>
              <a href={href("resumes")}>Start a résumé draft</a> — your original wording stays selected until you choose otherwise.
            </li>
            <li>
              <a href={href("learning")}>Record a learning session</a> — transcripts and code are stored as immutable sources, never executed.
            </li>
          </ol>
        </section>
      )}

      {summary.data && (
        <div className="ws-today-grid">
          <section className="ws-section" aria-labelledby="next">
            <h2 id="next" className="ws-h2">Needs you</h2>
            {actions.length === 0 ? (
              <Empty title="No next actions reported">The service has not suggested a next step. Pick any area from the navigation.</Empty>
            ) : (
              <ul className="ws-actions">
                {actions.map((a, i) => (
                  <li key={i}>
                    <a href={a.href} className="ws-action">
                      <span className="ws-action-label">{a.label}{a.count > 1 && <span className="ws-meta"> ({a.count})</span>}</span>
                      {a.reason && <span className="ws-action-reason">{a.reason}</span>}
                      <span aria-hidden="true" className="ws-arrow">→</span>
                    </a>
                  </li>
                ))}
              </ul>
            )}
            {pending !== undefined && (
              <p className="ws-meta">
                {pending} item{pending === 1 ? "" : "s"} awaiting your approval.
              </p>
            )}
          </section>

          <section className="ws-section" aria-labelledby="ledger">
            <h2 id="ledger" className="ws-h2">Ledger</h2>
            {counts.length === 0 ? (
              <p className="ws-hint">No counts reported.</p>
            ) : (
              <dl className="ws-ledger">
                {counts.map(([k, v]) => (
                  <div key={k}>
                    <dt>{COUNT_LABELS[k] ?? k.replace(/_/g, " ")}</dt>
                    <dd>{v}</dd>
                  </div>
                ))}
              </dl>
            )}
          </section>
        </div>
      )}

      <section className="ws-section" aria-labelledby="health">
        <h2 id="health" className="ws-h2">Health</h2>
        {caps.error && <ErrorNotice error={caps.error} what="capabilities" onRetry={() => void caps.reload()} />}
        {caps.data && (
          <ul className="ws-health">
            <li>
              <StatusTag status={egress === false ? "disabled" : egress ? "enabled" : "not reported"} />
              External model and network egress {egress === false ? "is off" : egress ? "is on" : "state was not reported"}
            </li>
            <li>
              <StatusTag status={renderer.available ? "validated" : "unavailable"} label={renderer.available ? "available" : "unavailable"} />
              PDF renderer {renderer.available ? "available" : `— ${renderer.reason}`}
            </li>
            {featuresFrom(caps.data)
              .filter((f) => !f.on)
              .map((f) => (
                <li key={f.name}>
                  <StatusTag status={f.status} />
                  {f.name.replace(/[_-]/g, " ")}
                  {f.reason ? ` — ${f.reason}` : ""}
                </li>
              ))}
          </ul>
        )}
        {tasks.error && <ErrorNotice error={tasks.error} what="tasks" />}
        {tasks.data && (
          <p className="ws-meta">
            {openTasks.length === 0 ? "No open background tasks." : `${openTasks.length} background task${openTasks.length === 1 ? "" : "s"} not finished.`}{" "}
            <a href={href("settings")}>Task history</a>
          </p>
        )}
        {egress === undefined && caps.data && <Notice tone="warn" title="Egress state not reported">Treat external processing as unavailable.</Notice>}
      </section>
    </>
  )
}
