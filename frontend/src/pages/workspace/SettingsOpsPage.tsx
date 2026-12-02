import { useState } from "react"
import { useResource } from "@/hooks/useResource"
import { legacyHref } from "@/hooks/useHashRoute"
import { arr, obj, str, when, ws, WsError, type WsRecord } from "@/lib/workspace"
import { egressFrom, featuresFrom, lensesFrom, rendererFrom } from "@/lib/capabilities"
import { Btn, Empty, ErrorNotice, Field, Loading, Notice, PageHeader, StatusTag } from "@/components/workspace/ui"

type Rec = WsRecord<Record<string, unknown>>

const SECRET = /secret|key|token|password|credential/i

function Tree({ value, path = "" }: { value: unknown; path?: string }) {
  if (value === null || value === undefined) return <span className="ws-unknown">not reported</span>
  if (typeof value !== "object") return <span className="ws-mono">{String(value)}</span>
  const entries = Array.isArray(value) ? value.map((v, i) => [String(i), v] as const) : Object.entries(value as Record<string, unknown>)
  if (entries.length === 0) return <span className="ws-unknown">empty</span>
  return (
    <dl className="ws-tree">
      {entries.map(([k, v]) => (
        <div key={path + k}>
          <dt>{k.replace(/_/g, " ")}</dt>
          <dd>{SECRET.test(k) && typeof v !== "object" && typeof v !== "boolean" ? <span className="ws-mono">•••• hidden</span> : <Tree value={v} path={`${path}${k}.`} />}</dd>
        </div>
      ))}
    </dl>
  )
}

// UC-05: owner consent for AI. Plain-language labels for the server's purpose and data-class ids.
const PURPOSE_LABEL: Record<string, string> = {
  requirements: "Pull requirements out of a pasted job description",
  fit: "Score how well your evidence fits a role",
  tailor: "Draft tailored résumé wording",
  refine: "Refine résumé wording by chat",
  suggest: "Suggest more versions of a résumé line",
  profile_import: "Read a pasted résumé into your profile",
  work_import: "Read a pasted chat into work facts",
  research: "Write a company brief (model knowledge, not live news)",
  interview: "Prepare interview stories and questions",
}
const CLASS_LABEL: Record<string, string> = {
  jd_public: "Job descriptions (public)",
  career_private: "Your career facts and résumé text (private)",
  career_public_wording: "Approved public wording",
  course_private: "Course and learning material",
  answers: "Your practice answers",
}
const BLOCK_TEXT: Record<string, string> = {
  enabled: "AI is on within the limits below.",
  blocked_egress_not_configured: "AI is off: no grant yet, or no API key / backend configured.",
  blocked_egress_revoked: "AI is switched off (revoked).",
}

interface Draft { enabled: boolean; purposes: string[]; data_classes: string[]; daily_request_cap: number; daily_token_cap: number }

function AiUse() {
  const ai = useResource<Record<string, unknown>>("/ai")
  const summary = useResource<Record<string, unknown>>("/summary")
  const [draft, setDraft] = useState<Draft | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<WsError | null>(null)
  const [saved, setSaved] = useState(false)
  if (ai.loading && !ai.data) return <Loading what="AI use settings" />
  if (ai.error && !ai.data) return <ErrorNotice error={ai.error} what="AI use settings" onRetry={() => void ai.reload()} />
  if (!ai.data) return null
  const d = ai.data
  const grant = d.grant ? (d.grant as Rec) : null
  const g = grant ? obj(grant.data) : {}
  const purposes = obj(d.purposes)
  const classes = arr(d.data_classes).map(String)
  const usage = obj(d.usage_today)
  const provider = obj(d.provider)
  const state = str(obj(summary.data).ai) || (grant ? "" : "blocked_egress_not_configured")
  const current: Draft = draft ?? {
    enabled: g.enabled === true,
    purposes: arr(g.purposes).map(String),
    data_classes: arr(g.data_classes).map(String),
    daily_request_cap: typeof g.daily_request_cap === "number" ? g.daily_request_cap : 50,
    daily_token_cap: typeof g.daily_token_cap === "number" ? g.daily_token_cap : 200_000,
  }
  const edit = (patch: Partial<Draft>) => { setSaved(false); setDraft({ ...current, ...patch }) }
  const toggle = (list: string[], value: string, on: boolean) => (on ? [...new Set([...list, value])] : list.filter((x) => x !== value))
  const missing = (p: string) => arr(purposes[p]).map(String).filter((c) => !current.data_classes.includes(c))

  async function save(enabled: boolean) {
    setBusy(true); setError(null)
    try {
      await ws.put<Rec>("/ai", { ...current, enabled }, grant ? grant.revision : (undefined as unknown as number))
      setDraft(null); setSaved(true)
      await Promise.all([ai.reload(), summary.reload()])
    } catch (err) {
      setError(err instanceof WsError ? err : new WsError(String(err), 0, null))
    } finally { setBusy(false) }
  }
  async function revoke() {
    if (!grant || !window.confirm("Switch AI off now? Calls already running finish; new ones are blocked.")) return
    setBusy(true); setError(null)
    try {
      await ws.post<Rec>("/ai/revoke", {}, grant.revision)
      setDraft(null); await Promise.all([ai.reload(), summary.reload()])
    } catch (err) {
      setError(err instanceof WsError ? err : new WsError(String(err), 0, null))
    } finally { setBusy(false) }
  }

  return (
    <section className="ws-section" aria-labelledby="st-ai">
      <h2 id="st-ai" className="ws-h2">AI use</h2>
      <ul className="ws-health">
        <li><StatusTag status={state === "enabled" ? "enabled" : "disabled"} label={state === "enabled" ? "on" : "off"} /> {BLOCK_TEXT[state] ?? state.replace(/_/g, " ")}</li>
        <li><StatusTag status={provider.configured === true ? "enabled" : "disabled"} label={provider.configured === true ? "configured" : "not configured"} /> Provider: {str(provider.backend) === "subscription" ? "Claude subscription (admin)" : "your Anthropic API key"}</li>
        <li>Used today: {String(usage.requests ?? 0)} of {current.daily_request_cap} calls · {Number(usage.tokens ?? 0).toLocaleString()} of {current.daily_token_cap.toLocaleString()} tokens</li>
      </ul>
      <p className="ws-hint">Nothing is sent unless the task and every kind of data it needs are ticked here. Each call is logged without its text. Revoking takes effect on the next call.</p>
      <fieldset className="ws-fieldset">
        <legend className="ws-label">Tasks AI may do</legend>
        {Object.keys(purposes).map((p) => {
          const need = missing(p)
          const on = current.purposes.includes(p)
          return (
            <label key={p} className="ws-check">
              <input type="checkbox" checked={on} onChange={(e) => edit({ purposes: toggle(current.purposes, p, e.target.checked) })} />
              {PURPOSE_LABEL[p] ?? p}
              {on && need.length > 0 && <span className="ws-min"> · also needs: {need.map((c) => CLASS_LABEL[c] ?? c).join(", ")}</span>}
            </label>
          )
        })}
      </fieldset>
      <fieldset className="ws-fieldset">
        <legend className="ws-label">Data AI may receive</legend>
        {classes.map((c) => (
          <label key={c} className="ws-check">
            <input type="checkbox" checked={current.data_classes.includes(c)} onChange={(e) => edit({ data_classes: toggle(current.data_classes, c, e.target.checked) })} />
            {CLASS_LABEL[c] ?? c}
          </label>
        ))}
      </fieldset>
      <div className="ws-row">
        <Field label="Calls per day" hint="1 to 1,000">{(i, dsc) => <input id={i} aria-describedby={dsc} type="number" min={1} max={1000} className="ws-input" value={current.daily_request_cap} onChange={(e) => edit({ daily_request_cap: Number(e.target.value) })} />}</Field>
        <Field label="Tokens per day" hint="1,000 to 2,000,000; each call reserves its full size first">{(i, dsc) => <input id={i} aria-describedby={dsc} type="number" min={1000} max={2000000} step={1000} className="ws-input" value={current.daily_token_cap} onChange={(e) => edit({ daily_token_cap: Number(e.target.value) })} />}</Field>
      </div>
      {error && <Notice tone="error" title="Not saved — your choices are still here">{error.message}</Notice>}
      {saved && <p className="ws-hint" role="status">Saved.</p>}
      <div className="ws-row">
        <Btn disabled={busy || current.purposes.length === 0} onClick={() => void save(true)}>{state === "enabled" ? "Save" : "Turn AI on with these limits"}</Btn>
        {grant && g.enabled === true && <Btn variant="danger" disabled={busy} onClick={() => void revoke()}>Switch AI off</Btn>}
      </div>
    </section>
  )
}

export function SettingsOpsPage({ id }: { id?: string }) {
  const caps = useResource<Record<string, unknown>>("/capabilities")
  const ops = useResource<Record<string, unknown>>("/operations")
  const tasks = useResource<Rec[]>("/tasks")
  const egress = egressFrom(caps.data)
  const renderer = rendererFrom(caps.data)
  const provider = obj(obj(caps.data).provider)
  const handlers: Handler[] = arr(obj(ops.data).handlers).map((h) => {
    const o = obj(h)
    return { kind: str(o.kind), usesModel: o.uses_model === true, enabled: o.enabled === true, maxAttempts: typeof o.max_attempts === "number" ? o.max_attempts : null }
  }).filter((h) => h.kind)

  return (
    <>
      <PageHeader eyebrow="Settings" title="Providers, tasks and operations" lede="Everything here is reported by the server. Nothing outbound is configured by default." />

      <section className="ws-section" aria-labelledby="st-prov">
        <h2 id="st-prov" className="ws-h2">Processing and egress</h2>
        {caps.loading && !caps.data && <Loading what="capabilities" />}
        {caps.error && <ErrorNotice error={caps.error} what="capabilities" onRetry={() => void caps.reload()} />}
        {caps.data && (
          <ul className="ws-health">
            <li><StatusTag status={egress === false ? "disabled" : egress ? "enabled" : "not reported"} /> External model and network egress</li>
            <li><StatusTag status={provider.configured === true ? "enabled" : "disabled"} label={provider.configured === true ? "configured" : "not configured"} /> Model provider {str(provider.reason) && `— ${str(provider.reason)}`}</li>
            <li><StatusTag status={renderer.available ? "validated" : "unavailable"} label={renderer.available ? "reachable" : "unavailable"} /> PDF renderer — {renderer.reason}</li>
          </ul>
        )}
        <p className="ws-hint">The provider (your API key or the admin subscription) is set in <a href={legacyHref("settings")}>model settings</a>. What AI may do is set below.</p>
      </section>

      <AiUse />

      {caps.data && (
        <section className="ws-section" aria-labelledby="st-lens">
          <h2 id="st-lens" className="ws-h2">Role lenses</h2>
          <ul className="ws-health">
            {lensesFrom(caps.data).map((l) => (
              <li key={l.id}><StatusTag status={l.selectable ? "enabled" : "provisional"} label={l.selectable ? "selectable" : "provisional"} /> {l.label}{l.note ? ` — ${l.note}` : ""}</li>
            ))}
          </ul>
          <h3 className="ws-h3">Features</h3>
          {featuresFrom(caps.data).length === 0 ? (
            <p className="ws-hint">No feature states reported.</p>
          ) : (
            <ul className="ws-health">
              {featuresFrom(caps.data).map((f) => (
                <li key={f.name}><StatusTag status={f.on ? "enabled" : f.status} /> {f.name.replace(/[_-]/g, " ")}{f.reason ? ` — ${f.reason}` : ""}</li>
              ))}
            </ul>
          )}
        </section>
      )}

      <section className="ws-section" aria-labelledby="st-tasks">
        <h2 id="st-tasks" className="ws-h2">Task history</h2>
        {tasks.error && <ErrorNotice error={tasks.error} what="tasks" onRetry={() => void tasks.reload()} />}
        {tasks.data?.length === 0 && <Empty title="No tasks">Background work appears here with its real stage, not an estimated percentage.</Empty>}
        {tasks.data && tasks.data.length > 0 && (
          <table className="ws-table">
            <caption className="ws-sr">Tasks</caption>
            <thead><tr><th scope="col">Task</th><th scope="col">Operation</th><th scope="col">State</th><th scope="col">Stage</th><th scope="col">Attempt</th><th scope="col">Updated</th><th scope="col">Action</th></tr></thead>
            <tbody>
              {tasks.data.map((t) => (
                <tr key={t.id} aria-current={t.id === id ? "true" : undefined}>
                  <th scope="row" className="ws-mono">{t.id.slice(0, 8)}</th>
                  <td>{str(t.data.operation) || "—"}</td>
                  <td><StatusTag status={str(t.data.state, "not reported")} />{t.data.cancel_requested === true && <span className="ws-min"> · cancel requested</span>}</td>
                  <td>{str(t.data.stage) || "—"}{str(t.data.error_code) && <span className="ws-min"> · error <span className="ws-mono">{str(t.data.error_code)}</span></span>}</td>
                  <td>{typeof t.data.attempt === "number" ? `${t.data.attempt}${typeof t.data.max_attempts === "number" ? ` of ${t.data.max_attempts}` : ""}` : "—"}</td>
                  <td>{when(t.updated_at)}</td>
                  <td><TaskCancel task={t} onChanged={() => void tasks.reload()} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        <TaskLauncher handlers={handlers} loaded={!!ops.data} onCreated={() => void tasks.reload()} />
      </section>

      <PilotNumbers />

      <section className="ws-section" aria-labelledby="st-ops">
        <h2 id="st-ops" className="ws-h2">Operations</h2>
        <p className="ws-hint">Storage, schema, backup and renderer state. Values that look like secrets are hidden here as well as on the server.</p>
        {ops.loading && !ops.data && <Loading what="operations" />}
        {ops.error && <ErrorNotice error={ops.error} what="operations" onRetry={() => void ops.reload()} />}
        {ops.data && <Tree value={ops.data} />}
        <Notice tone="info" title="Backup, restore, export and deletion">These actions are not offered in this interface yet. Use the documented server procedure; nothing is deleted from here.</Notice>
      </section>

      <section className="ws-section" aria-labelledby="st-legacy">
        <h2 id="st-legacy" className="ws-h2">Legacy utilities</h2>
        <p className="ws-hint">
          The earlier job, review, graph and profile screens remain available as legacy utilities. Their output is not validated workspace output, and the legacy model settings are not a permission grant — workspace processing is governed by the capabilities above.
        </p>
        <a className="ws-btn ws-btn--quiet" href={legacyHref("jobs")}>Open legacy utilities</a>
      </section>
    </>
  )
}

// UC-09 S1.9: read-only pilot numbers from GET /metrics/pilot. Your own records only; no estimate.
function PilotNumbers() {
  const m = useResource<Record<string, unknown>>("/metrics/pilot")
  const rows = arr(m.data?.released_drafts).map(obj)
  const totals = obj(m.data?.totals)
  return (
    <section className="ws-section" aria-labelledby="st-pilot">
      <h2 id="st-pilot" className="ws-h2">Pilot numbers</h2>
      <p className="ws-hint">Elapsed time from creating a draft to approving its first PDF. Not working time. Your own records only.</p>
      {m.error && <ErrorNotice error={m.error} what="pilot numbers" />}
      {m.data && rows.length === 0 && <p className="ws-hint">No approved PDFs yet.</p>}
      {rows.length > 0 && (
        <div className="ws-table-wrap">
          <table className="ws-table">
            <thead><tr><th scope="col">Draft</th><th scope="col">Minutes to first PDF</th><th scope="col">Lines kept / AI / edited / rejected</th><th scope="col">AI proposed</th><th scope="col">AI kept</th></tr></thead>
            <tbody>
              {rows.map((r) => {
                const l = r.lines && typeof r.lines === "object" ? obj(r.lines) : null
                return (
                  <tr key={str(r.resume_id)}>
                    <td>{str(r.title)}</td>
                    <td>{String(r.minutes_to_first_release ?? "")}</td>
                    <td>{l ? `${String(l.kept)} / ${String(l.ai_accepted)} / ${String(l.edited)} / ${String(l.rejected)} of ${String(l.total)}` : str(r.lines_reason)}</td>
                    <td>{String(r.ai_proposed ?? 0)}</td>
                    <td>{typeof r.ai_accepted_share === "number" ? `${String(l?.ai_accepted ?? 0)} of ${String(r.ai_proposed)}` : "—"}</td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      )}
      {m.data && <p className="ws-meta">{String(totals.released_drafts ?? 0)} drafts with an approved PDF · {String(totals.applications_recorded ?? 0)} applications recorded{totals.median_minutes_to_first_release != null && ` · median ${String(totals.median_minutes_to_first_release)} minutes`}</p>}
    </section>
  )
}

type Handler = { kind: string; usesModel: boolean; enabled: boolean; maxAttempts: number | null }

const CANCELLABLE = new Set(["queued", "running", "awaiting_input"])

function TaskCancel({ task, onChanged }: { task: Rec; onChanged: () => void }) {
  const [busy, setBusy] = useState(false)
  // Kept across list reloads so a refused cancel (for example a 412 revision conflict) stays visible.
  const [error, setError] = useState<WsError | null>(null)
  const state = str(task.data.state)
  const offered = CANCELLABLE.has(state) && task.data.cancel_requested !== true
  async function cancel() {
    setBusy(true)
    setError(null)
    try {
      await ws.post(`/tasks/${encodeURIComponent(task.id)}/cancel`, {}, task.revision)
    } catch (err) {
      setError(err instanceof WsError ? err : new WsError(String(err), 0, null))
    } finally {
      setBusy(false)
      onChanged()
    }
  }
  return (
    <>
      {offered && (
        <Btn variant="quiet" disabled={busy} aria-label={`Cancel task ${task.id.slice(0, 8)}`} onClick={() => void cancel()}>
          {state === "running" ? "Request cancel" : "Cancel"}
        </Btn>
      )}
      {error && <span className="ws-issues" role="alert">{error.message}</span>}
      {!offered && !error && "—"}
    </>
  )
}

function TaskLauncher({ handlers, loaded, onCreated }: { handlers: Handler[]; loaded: boolean; onCreated: () => void }) {
  const [kind, setKind] = useState("")
  const [inputs, setInputs] = useState("")
  const [error, setError] = useState<WsError | null>(null)
  const [busy, setBusy] = useState(false)
  // One key per intended submission so a retried click after a network failure is deduplicated server-side.
  const [idemKey, setIdemKey] = useState(() => crypto.randomUUID())
  if (!loaded) return <p className="ws-hint">Task handlers are listed once operations load.</p>
  if (handlers.length === 0) return <p className="ws-hint">No task handlers are registered for manual start.</p>
  const startable = handlers.filter((h) => h.enabled && !h.usesModel)
  const blocked = handlers.filter((h) => !h.enabled || h.usesModel)
  async function start() {
    setBusy(true)
    setError(null)
    try {
      await ws.post("/tasks", { kind, input_ids: inputs.split(",").map((s) => s.trim()).filter(Boolean), idempotency_key: idemKey })
      setInputs("")
      setIdemKey(crypto.randomUUID())
      onCreated()
    } catch (err) {
      setError(err instanceof WsError ? err : new WsError(String(err), 0, null))
    } finally {
      setBusy(false)
    }
  }
  return (
    <>
    <div className="ws-row">
      <label className="ws-sr" htmlFor="task-kind">Task kind</label>
      <select id="task-kind" className="ws-input ws-input--inline" value={kind} onChange={(e) => { setKind(e.target.value); setIdemKey(crypto.randomUUID()) }}>
        <option value="">{startable.length ? "Registered task…" : "No startable handlers"}</option>
        {startable.map((h) => <option key={h.kind} value={h.kind}>{h.kind}{h.maxAttempts ? ` (up to ${h.maxAttempts} attempts)` : ""}</option>)}
      </select>
      <label className="ws-sr" htmlFor="task-inputs">Input record IDs</label>
      <input id="task-inputs" className="ws-input ws-input--inline" placeholder="record IDs, comma-separated" value={inputs} onChange={(e) => setInputs(e.target.value)} />
      <Btn variant="quiet" disabled={!kind || busy} onClick={() => void start()}>Start task</Btn>
      {error && <span className="ws-issues" role="alert">{error.message}</span>}
    </div>
    {blocked.length > 0 && (
      <ul className="ws-health">
        {blocked.map((h) => (
          <li key={h.kind}><StatusTag status="disabled" label={h.usesModel ? "needs model — blocked" : "disabled"} /> <span className="ws-mono">{h.kind}</span></li>
        ))}
      </ul>
    )}
    </>
  )
}
