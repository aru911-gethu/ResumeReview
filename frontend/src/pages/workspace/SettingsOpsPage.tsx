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
  interview_feedback: "Give feedback on your mock interview answers",
  rank: "Give an opinion on how well inbox roles fit your facts (never reorders the list)",
  diagnose: "Propose concepts from a course transcript (kept only with a quote from its lines)",
  question_gen: "Draft practice questions for a concept (count only after you review the rubric)",
  teach: "Teach a concept from your course lines at a chosen level (steps not from your material are marked added guidance)",
  tutor: "Answer your question about a concept from your course lines (saved as a private note)",
  grade: "Propose a grade for your practice answer (a point is met only with a quote from your answer; you accept or change it)",
  query: "Answer your question about your skills, gaps and plan from record IDs and short labels (never fact text or pay; cites only what it was sent)",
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

// UC-10 R1: which model and reply size answers each usage. Empty fields mean "same as default".
interface Route { model?: string; max_tokens?: number; connection_id?: string; daily_request_cap?: number; daily_token_cap?: number }
interface Routes { default: Route; areas: Record<string, Route>; purposes: Record<string, Route> }
interface Draft { enabled: boolean; purposes: string[]; data_classes: string[]; daily_request_cap: number; daily_token_cap: number; routes: Routes }

function routeOf(v: unknown): Route {
  const o = obj(v)
  return {
    ...(typeof o.model === "string" ? { model: o.model } : {}), ...(typeof o.max_tokens === "number" ? { max_tokens: o.max_tokens } : {}),
    ...(typeof o.connection_id === "string" ? { connection_id: o.connection_id } : {}),
    ...(typeof o.daily_request_cap === "number" ? { daily_request_cap: o.daily_request_cap } : {}),
    ...(typeof o.daily_token_cap === "number" ? { daily_token_cap: o.daily_token_cap } : {}),
  }
}
function routesOf(v: unknown): Routes {
  const o = obj(v)
  const map = (x: unknown) => Object.fromEntries(Object.entries(obj(x)).map(([k, r]) => [k, routeOf(r)]))
  return { default: routeOf(o.default), areas: map(o.areas), purposes: map(o.purposes) }
}
// Drop empty entries so the stored object stays small.
function cleanRoutes(r: Routes): Routes {
  const keep = (m: Record<string, Route>) => Object.fromEntries(Object.entries(m).filter(([, x]) => x.model || x.max_tokens || x.connection_id || x.daily_request_cap || x.daily_token_cap))
  return { default: r.default, areas: keep(r.areas), purposes: keep(r.purposes) }
}

function RouteFields({ label, route, models, allowSame, onChange, connections, caps }: { label: string; route: Route; models: string[]; allowSame: boolean; onChange: (r: Route) => void; connections: { id: string; name: string }[]; caps?: boolean }) {
  return (
    <>
      <td>
        <select className="ws-input ws-input--inline" aria-label={`${label} connection`} value={route.connection_id ?? ""}
          onChange={(e) => onChange({ ...route, connection_id: e.target.value || undefined })}>
          <option value="">{allowSame ? "Same as default" : "Default connection"}</option>
          {connections.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
        </select>
      </td>
      <td>
        <select className="ws-input ws-input--inline" aria-label={`${label} model`} value={route.model ?? ""}
          onChange={(e) => onChange({ ...route, model: e.target.value || undefined })}>
          <option value="">{allowSame ? "Same as default" : "From your model setting"}</option>
          {models.map((m) => <option key={m} value={m}>{m}</option>)}
        </select>
      </td>
      <td>
        <input className="ws-input ws-input--inline" type="number" min={256} max={8192} step={256} aria-label={`${label} reply size`}
          placeholder={allowSame ? "same as default" : "4096"} value={route.max_tokens ?? ""}
          onChange={(e) => onChange({ ...route, max_tokens: e.target.value ? Number(e.target.value) : undefined })} />
      </td>
      {caps !== undefined && (
        <td>
          {caps && <>
            <input className="ws-input ws-input--inline" type="number" min={1} max={1000} aria-label={`${label} calls per day`} placeholder="calls/day"
              value={route.daily_request_cap ?? ""} onChange={(e) => onChange({ ...route, daily_request_cap: e.target.value ? Number(e.target.value) : undefined })} />
            <input className="ws-input ws-input--inline" type="number" min={1000} max={2000000} step={1000} aria-label={`${label} tokens per day`} placeholder="tokens/day"
              value={route.daily_token_cap ?? ""} onChange={(e) => onChange({ ...route, daily_token_cap: e.target.value ? Number(e.target.value) : undefined })} />
          </>}
        </td>
      )}
    </>
  )
}

// UC-10 R2: named AI connections. A key is write-only: the field is never pre-filled and is cleared after saving.
function Connections({ onChanged }: { onChanged: () => void }) {
  const list = useResource<Rec[]>("/ai/connections")
  const [form, setForm] = useState<{ id?: string; revision?: number; name: string; provider: string; enabled: boolean; models: string; classes: string[] } | null>(null)
  const [keys, setKeys] = useState<Record<string, string>>({})
  const [note, setNote] = useState("")
  const [error, setError] = useState<WsError | null>(null)
  const [busy, setBusy] = useState(false)
  const run = async (fn: () => Promise<unknown>, done?: string) => {
    setBusy(true); setError(null); setNote("")
    try { await fn(); await list.reload(); onChanged(); if (done) setNote(done) } catch (err) { setError(err instanceof WsError ? err : new WsError(String(err), 0, null)) } finally { setBusy(false) }
  }
  const rows = list.data ?? []
  return (
    <div className="ws-section">
      <h3 className="ws-h3">Connections</h3>
      {list.error && <ErrorNotice error={list.error} what="connections" />}
      <ul className="ws-plain">
        {rows.map((c) => {
          const d = obj(c.data)
          const builtin = c.id === "default"
          return (
            <li key={c.id} className="ws-row">
              <strong>{str(d.name)}</strong> · {str(d.provider) === "claude_cli" ? "Claude CLI (admin)" : "Anthropic API"} · {d.enabled === true ? "on" : "off"} · {arr(d.models).map(String).join(", ")} · {arr(d.allowed_data_classes).map(String).join(", ") || "no data classes"}
              {" "}<StatusTag status={d.has_key === true ? "enabled" : "disabled"} label={d.has_key === true ? "key saved" : "no key"} />
              {builtin ? <a href={legacyHref("settings")}>Edit in settings</a> : <>
                <Btn variant="quiet" onClick={() => setForm({ id: c.id, revision: c.revision, name: str(d.name), provider: str(d.provider), enabled: d.enabled === true, models: arr(d.models).map(String).join(","), classes: arr(d.allowed_data_classes).map(String) })}>Edit</Btn>
                {str(d.provider) === "anthropic_api" && <>
                  <input className="ws-input ws-input--inline" type="password" autoComplete="off" aria-label={`New key for ${str(d.name)}`} placeholder="Replace key"
                    value={keys[c.id] ?? ""} onChange={(e) => setKeys({ ...keys, [c.id]: e.target.value })} />
                  <Btn variant="quiet" disabled={busy || !keys[c.id]} onClick={() => void run(async () => { await ws.put(`/ai/connections/${encodeURIComponent(c.id)}/key`, { api_key: keys[c.id] }, c.revision); setKeys({ ...keys, [c.id]: "" }) }, "Key saved.")}>Save key</Btn>
                </>}
                <Btn variant="danger" disabled={busy} onClick={() => window.confirm(`Delete ${str(d.name)}?`) && void run(() => ws.del(`/ai/connections/${encodeURIComponent(c.id)}`, c.revision), "Deleted.")}>Delete</Btn>
              </>}
              <Btn variant="ghost" disabled={busy} onClick={() => void run(async () => {
                const out = await ws.post<{ ok: boolean; code: string | null }>(`/ai/connections/${encodeURIComponent(c.id)}/test`, {})
                setNote(out.ok ? `${str(d.name)}: test call worked.` : `${str(d.name)}: ${String(out.code)}`)
              })}>Test</Btn>
            </li>
          )
        })}
      </ul>
      {form ? (
        <div className="ws-form">
          <Field label="Name">{(i) => <input id={i} className="ws-input" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />}</Field>
          <Field label="Provider">{(i) => <select id={i} className="ws-input" value={form.provider} onChange={(e) => setForm({ ...form, provider: e.target.value })}><option value="anthropic_api">Anthropic API</option><option value="claude_cli">Claude CLI (admin only)</option></select>}</Field>
          <Field label="Models (comma separated)">{(i) => <input id={i} className="ws-input" value={form.models} onChange={(e) => setForm({ ...form, models: e.target.value })} />}</Field>
          <label className="ws-check"><input type="checkbox" checked={form.enabled} onChange={(e) => setForm({ ...form, enabled: e.target.checked })} /> On</label>
          <fieldset className="ws-fieldset"><legend className="ws-label">Data it may receive</legend>
            {Object.keys(CLASS_LABEL).map((k) => <label key={k} className="ws-check"><input type="checkbox" checked={form.classes.includes(k)} onChange={(e) => setForm({ ...form, classes: e.target.checked ? [...form.classes, k] : form.classes.filter((x) => x !== k) })} /> {CLASS_LABEL[k]}</label>)}
          </fieldset>
          <div className="ws-row">
            <Btn disabled={busy} onClick={() => void run(async () => {
              const body = { name: form.name.trim(), provider: form.provider, enabled: form.enabled, allowed_data_classes: form.classes, models: form.models.split(",").map((m) => m.trim()).filter(Boolean) }
              if (form.id) await ws.put(`/ai/connections/${encodeURIComponent(form.id)}`, body, form.revision)
              else await ws.post("/ai/connections", body)
              setForm(null)
            }, "Saved.")}>Save connection</Btn>
            <Btn variant="ghost" onClick={() => setForm(null)}>Cancel</Btn>
          </div>
        </div>
      ) : <Btn variant="quiet" onClick={() => setForm({ name: "", provider: "anthropic_api", enabled: true, models: "claude-sonnet-5-5", classes: ["jd_public"] })}>Add connection</Btn>}
      {note && <p className="ws-hint" role="status">{note}</p>}
      {error && <Notice tone="error" title="Not saved">{error.message}</Notice>}
    </div>
  )
}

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
    routes: routesOf(g.routes),
  }
  const models = arr(d.models).map(String)
  const areas = Object.entries(obj(d.areas)).map(([k, v]) => ({ id: k, label: str(obj(v).label, k), purposes: arr(obj(v).purposes).map(String) }))
  const resolved = obj(d.resolved)
  const byArea = obj(d.usage_by_area)
  const setRoutes = (routes: Routes) => edit({ routes })
  const connections = arr(d.connections).map(obj).filter((c) => str(c.id) !== "default").map((c) => ({ id: str(c.id), name: str(obj(c.data).name) }))
  const problems = arr(d.route_problems).map(obj)
  const inEffect = (purpose: string) => {
    const r = obj(resolved[purpose]); const from = obj(r.resolved_from)
    return r.model ? `${str(r.model)} (${str(from.model)}) · ${String(r.max_tokens)} (${str(from.max_tokens)})` : ""
  }
  const edit = (patch: Partial<Draft>) => { setSaved(false); setDraft({ ...current, ...patch }) }
  const toggle = (list: string[], value: string, on: boolean) => (on ? [...new Set([...list, value])] : list.filter((x) => x !== value))
  const missing = (p: string) => arr(purposes[p]).map(String).filter((c) => !current.data_classes.includes(c))

  async function save(enabled: boolean) {
    setBusy(true); setError(null)
    try {
      await ws.put<Rec>("/ai", { ...current, routes: cleanRoutes(current.routes), enabled }, grant ? grant.revision : (undefined as unknown as number))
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
      <Connections onChanged={() => void ai.reload()} />
      {problems.length > 0 && <Notice tone="warn" title="Some usages cannot run">
        <ul className="ws-plain">{problems.map((p, i) => <li key={i}>{PURPOSE_LABEL[str(p.purpose)] ?? str(p.purpose)}: {str(p.code).replace(/_/g, " ")}</li>)}</ul>
      </Notice>}
      {models.length > 0 && (
        <div className="ws-table-wrap">
          <table className="ws-table">
            <caption className="ws-label">Which model does what</caption>
            <thead><tr><th scope="col">Usage</th><th scope="col">Connection</th><th scope="col">Model</th><th scope="col">Reply size</th><th scope="col">Daily budget</th><th scope="col">In effect</th><th scope="col">Used today</th></tr></thead>
            <tbody>
              <tr>
                <th scope="row">Default</th>
                <RouteFields label="Default" route={current.routes.default} models={models} allowSame={false} connections={connections} caps={false}
                  onChange={(r) => setRoutes({ ...current.routes, default: r })} />
                <td></td><td></td>
              </tr>
              {areas.map((a) => (
                <tr key={a.id}>
                  <th scope="row">
                    {a.label}
                    <span className="ws-min"> {a.purposes.map((p) => PURPOSE_LABEL[p] ?? p).join(" · ")}</span>
                    <details>
                      <summary className="ws-min">Override one task</summary>
                      {a.purposes.map((p) => (
                        <table key={p} className="ws-table"><tbody><tr>
                          <th scope="row" className="ws-min">{PURPOSE_LABEL[p] ?? p}</th>
                          <RouteFields label={p} route={current.routes.purposes[p] ?? {}} models={models} allowSame connections={connections}
                            onChange={(r) => setRoutes({ ...current.routes, purposes: { ...current.routes.purposes, [p]: r } })} />
                        </tr></tbody></table>
                      ))}
                    </details>
                  </th>
                  <RouteFields label={a.label} route={current.routes.areas[a.id] ?? {}} models={models} allowSame connections={connections} caps
                    onChange={(r) => setRoutes({ ...current.routes, areas: { ...current.routes.areas, [a.id]: r } })} />
                  <td className="ws-min">{a.purposes[0] ? inEffect(a.purposes[0]) : ""}</td>
                  <td>{String(obj(byArea[a.id]).requests ?? 0)} calls · {Number(obj(byArea[a.id]).tokens ?? 0).toLocaleString()} tokens</td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="ws-hint">Larger replies reserve more of the daily budget. An empty field uses the row above; nothing falls back to a model you did not choose.</p>
        </div>
      )}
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
    return { kind: str(o.kind), usesModel: o.uses_model === true, enabled: o.enabled === true, purpose: str(o.purpose) || null, maxAttempts: typeof o.max_attempts === "number" ? o.max_attempts : null }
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
        <TaskLauncher handlers={handlers} loaded={!!ops.data} modelReason={str(obj(obj(ops.data).model_jobs).reason)} onCreated={() => void tasks.reload()} />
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

type Handler = { kind: string; usesModel: boolean; enabled: boolean; purpose: string | null; maxAttempts: number | null }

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

function TaskLauncher({ handlers, loaded, modelReason, onCreated }: { handlers: Handler[]; loaded: boolean; modelReason: string; onCreated: () => void }) {
  const [kind, setKind] = useState("")
  const [inputs, setInputs] = useState("")
  const [error, setError] = useState<WsError | null>(null)
  const [busy, setBusy] = useState(false)
  // One key per intended submission so a retried click after a network failure is deduplicated server-side.
  const [idemKey, setIdemKey] = useState(() => crypto.randomUUID())
  if (!loaded) return <p className="ws-hint">Task handlers are listed once operations load.</p>
  if (handlers.length === 0) return <p className="ws-hint">No task handlers are registered for manual start.</p>
  // UC-10 R4: a model task is offered when the server says it may run now (granted purpose, AI on).
  const startable = handlers.filter((h) => h.enabled)
  const blocked = handlers.filter((h) => !h.enabled)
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
          <li key={h.kind}><StatusTag status="disabled" label={h.usesModel ? "needs AI — blocked" : "disabled"} /> <span className="ws-mono">{h.kind}</span>{h.usesModel && <span className="ws-min"> {h.purpose ? (modelReason || "this task is not granted").replace(/_/g, " ") : "no AI purpose registered"}</span>}</li>
        ))}
      </ul>
    )}
    </>
  )
}
