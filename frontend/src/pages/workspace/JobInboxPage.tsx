// UC-11: the daily job inbox. One list per search, in the deterministic rank order; the owner triages rows and
// sends selected ones into the job flow. Listing text is shown as text only (React escapes it); nothing is applied.
import { useRef, useState } from "react"
import { useResource } from "@/hooks/useResource"
import { href } from "@/hooks/useHashRoute"
import { arr, obj, str, when, ws, WsError, type WsRecord } from "@/lib/workspace"
import { Btn, Empty, ErrorNotice, Loading, Notice, PageHeader, StatusTag } from "@/components/workspace/ui"
import { RankedItem } from "@/pages/workspace/DiscoveryPage"
import { lensesFrom } from "@/lib/capabilities"

const MAX_PREPARE = 5   // UC-11 S2.5, owner decision O11

type Obj = Record<string, unknown>
type Rec = WsRecord<Obj>

const TABS = [
  { sub: "", state: "new", label: "New" },
  { sub: "saved", state: "saved", label: "Saved" },
  { sub: "selected", state: "selected", label: "Selected" },
  { sub: "dismissed", state: "dismissed", label: "Dismissed" },
] as const
const SALARY: Record<string, string> = { meets: "meets your target", below: "below your target", unknown: "pay unknown", not_comparable: "pay not comparable" }

export function JobInboxPage({ sub }: { sub?: string }) {
  const tab = TABS.find((t) => t.sub === (sub ?? "")) ?? TABS[0]
  const intents = useResource<Rec[]>("/discovery/intents")
  const [picked, setPicked] = useState("")
  const intentId = picked || intents.data?.[0]?.id || ""
  const intentRef = useRef(intentId)
  intentRef.current = intentId
  const inbox = useResource<Obj>(intentId ? `/discovery/inbox?intent_id=${encodeURIComponent(intentId)}&include_dismissed=true` : null)
  const [busy, setBusy] = useState("")
  const [error, setError] = useState<WsError | null>(null)
  const [note, setNote] = useState("")
  const run = async (key: string, fn: () => Promise<void>) => {
    setBusy(key); setError(null); setNote("")
    try { await fn(); await inbox.reload() } catch (err) { setError(err instanceof WsError ? err : new WsError(String(err), 0, null)) } finally { setBusy("") }
  }
  const data = obj(inbox.data)
  const items = arr(data.items).map(obj)
  const shown = items.filter((i) => str(i.triage, "new") === tab.state)
  const counts = obj(data.counts)
  const last = obj(obj(data.last_check).data)
  const cov = obj(data.coverage)

  const check = () => run("check", async () => {
    const out = await ws.post<Rec>("/discovery/check", { force: false })
    const d = obj(out.data)
    setNote(`Checked: ${String(d.network_requests)} source request${d.network_requests === 1 ? "" : "s"}, ${String(d.new)} new listing${d.new === 1 ? "" : "s"}.`)
  })
  const summary = useResource<Obj>("/summary")
  const caps = useResource<Obj>("/capabilities")
  const masters = useResource<Rec[]>("/masters")
  const lenses = lensesFrom(caps.data).filter((l) => l.selectable)
  const [lens, setLens] = useState("")
  const [master, setMaster] = useState("")
  const [prepared, setPrepared] = useState<{ intentId: string; rows: Obj[] } | null>(null)
  const prepare = (ids: string[]) => run("prepare", async () => {
    const out = await ws.post<{ results: Obj[] }>("/discovery/prepare", { group_ids: ids, lens: lens || lenses[0]?.id, master_id: master || null, intent_id: intentId || null })
    if (intentRef.current === intentId) setPrepared({ intentId, rows: out.results })
  })
  const aiOn = str(obj(summary.data).ai) === "enabled"
  const opinion = (force: boolean) => run("ai", async () => {
    const out = await ws.post<Obj>("/discovery/inbox/model-rank", { intent_id: intentId, force })
    setNote(str(out.state) === "not_requested" ? "No AI opinion: this search has no listings."
      : str(out.state) === "degraded" ? `No AI opinion: ${str(out.reason).replace(/_/g, " ")}. The list is unchanged.`
      : out.replayed === true ? "Nothing changed since the last AI opinion; showing it again." : "AI opinion added to each row. The order is unchanged.")
  })
  const triage = (groupId: string, state: string) => run(groupId, async () => {
    const group = await ws.get<{ revision: number }>(`/discovery/groups/${encodeURIComponent(groupId)}`)
    await ws.post(`/discovery/groups/${encodeURIComponent(groupId)}/triage`, { state }, group.revision)
  })

  return (
    <>
      <PageHeader eyebrow="Opportunities · inbox" title="Today's roles"
        lede="Roles from the sources you registered, in a fixed order. Nothing is applied to; you choose what goes forward."
        actions={<a className="ws-btn ws-btn--ghost" href={href("opportunities")}>All roles</a>} />
      {intents.error && <ErrorNotice error={intents.error} what="searches" />}
      {intents.data?.length === 0 && <Empty title="No search yet">Create a search in <a href={href("opportunities", "discovery", "searches")}>Discovery</a> first.</Empty>}
      {intentId && (
        <div className="ws-row">
          <label className="ws-label">Search{" "}
            <select className="ws-input ws-input--inline" value={intentId} onChange={(e) => { setPicked(e.target.value); setPrepared(null) }}>
              {(intents.data ?? []).map((i) => <option key={i.id} value={i.id}>{str(i.data.name)}</option>)}
            </select>
          </label>
          <Btn variant="quiet" disabled={!!busy} onClick={() => void check()}>{busy === "check" ? "Checking…" : "Check sources now"}</Btn>
          {aiOn && <Btn variant="quiet" disabled={!!busy} onClick={() => void opinion(false)}>{busy === "ai" ? "AI is reading…" : "Ask AI for an opinion"}</Btn>}
          <span className="ws-meta">{last.started_at ? `Last check ${when(str(last.started_at))}: ${String(last.new ?? 0)} new` : "No check yet"}</span>
        </div>
      )}
      {cov.coverage_scope !== undefined && <p className="ws-hint">Counts cover only your registered sources, never the whole job market.</p>}
      {note && <Notice tone="good" title="Done">{note}</Notice>}
      {error && <Notice tone="error" title="That didn't work">{error.message}</Notice>}
      <nav aria-label="Inbox">
        <ul className="ws-subnav">
          {TABS.map((t) => (
            <li key={t.sub}><a href={href("opportunities", "inbox", t.sub || undefined)} aria-current={t === tab ? "page" : undefined} onClick={() => setPrepared(null)}>{t.label} ({String(counts[t.state] ?? 0)})</a></li>
          ))}
        </ul>
      </nav>
      {inbox.loading && !inbox.data && <Loading what="the inbox" />}
      {inbox.error && <ErrorNotice error={inbox.error} what="the inbox" onRetry={() => void inbox.reload()} />}
      {inbox.data && shown.length === 0 && <p className="ws-hint">Nothing here.</p>}
      {tab.state === "selected" && shown.length > 0 && (
        <div className="ws-row">
          <label className="ws-label">Lens{" "}
            <select className="ws-input ws-input--inline" value={lens || lenses[0]?.id || ""} onChange={(e) => setLens(e.target.value)}>
              {lenses.map((l) => <option key={l.id} value={l.id}>{l.label}</option>)}
            </select>
          </label>
          <label className="ws-label">Master résumé (optional){" "}
            <select className="ws-input ws-input--inline" value={master} onChange={(e) => setMaster(e.target.value)}>
              <option value="">None</option>
              {(masters.data ?? []).map((m) => <option key={m.id} value={m.id}>{str(m.data.name)}</option>)}
            </select>
          </label>
          <Btn disabled={!!busy || shown.length > MAX_PREPARE || lenses.length === 0}
            title={shown.length > MAX_PREPARE ? `At most ${MAX_PREPARE} at a time; move some back to Saved` : undefined}
            onClick={() => void prepare(shown.map((i) => str(i.group_id)))}>
            {busy === "prepare" ? "Preparing…" : `Prepare ${shown.length} selected role${shown.length === 1 ? "" : "s"}`}
          </Btn>
          {shown.length > MAX_PREPARE && <span className="ws-hint">At most {MAX_PREPARE} at a time.</span>}
        </div>
      )}
      {prepared && prepared.intentId === intentId && prepared.rows.length > 0 && (
        <Notice tone="info" title="Prepared">
          <ul className="ws-plain">
            {prepared.rows.map((r) => (
              <li key={str(r.group_id)}>
                {str(r.outcome).replace(/_/g, " ")}{str(r.reason) && `: ${str(r.reason)}`}
                {str(r.opportunity_id) && <> · <a href={href("opportunities", str(r.opportunity_id))}>Open the job</a></>}
              </li>
            ))}
          </ul>
          <p className="ws-hint">Roles start unconfirmed: confirm the requirements on each job page. Nothing was applied to.</p>
        </Notice>
      )}
      <ol className="ws-cands">
        {shown.map((item) => {
          const gid = str(item.group_id)
          const pay = obj(item.salary_fit)
          return (
            <li key={gid} className="ws-inbox-row">
              <ul className="ws-plain"><RankedItem item={item} /></ul>
              <p className="ws-meta">
                {item.is_new === true && <StatusTag status="enabled" label="new since last check" />}{" "}
                Pay: {SALARY[str(pay.state)] ?? str(pay.state)}{pay.reason ? ` (${str(pay.reason)})` : ""}{str(pay.basis) ? ` (${str(pay.basis).replace(/_/g, " ")})` : ""}
              </p>
              {item.model_fit != null && (
                <p className="ws-meta"><StatusTag status="info" label="AI opinion" /> {str(obj(item.model_fit).fit)}{str(obj(item.model_fit).reason) ? `: ${str(obj(item.model_fit).reason)}` : ""}</p>
              )}
              <div className="ws-row">
                {tab.state !== "saved" && <Btn variant="quiet" disabled={!!busy} onClick={() => void triage(gid, "saved")}>Save</Btn>}
                {tab.state !== "selected" && <Btn variant="quiet" disabled={!!busy} onClick={() => void triage(gid, "selected")}>Select</Btn>}
                {tab.state !== "dismissed" && <Btn variant="ghost" disabled={!!busy} onClick={() => void triage(gid, "dismissed")}>Dismiss</Btn>}
                {tab.state !== "new" && <Btn variant="ghost" disabled={!!busy} onClick={() => void triage(gid, "new")}>Back to new</Btn>}
                {str(item.opportunity_id) && <a href={href("opportunities", str(item.opportunity_id))}>Open the job</a>}
              </div>
            </li>
          )
        })}
      </ol>
    </>
  )
}
