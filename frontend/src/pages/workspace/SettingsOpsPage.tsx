import { useState } from "react"
import { useResource } from "@/hooks/useResource"
import { legacyHref } from "@/hooks/useHashRoute"
import { arr, obj, str, when, ws, WsError, type WsRecord } from "@/lib/workspace"
import { egressFrom, featuresFrom, lensesFrom, rendererFrom } from "@/lib/capabilities"
import { Btn, Empty, ErrorNotice, Loading, Notice, PageHeader, StatusTag } from "@/components/workspace/ui"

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
        <p className="ws-hint">Enabling egress or a provider is not available from the UI; it needs an explicit, reviewed server configuration.</p>
      </section>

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
