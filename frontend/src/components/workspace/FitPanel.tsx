import { useState } from "react"
import { useResource } from "@/hooks/useResource"
import { obj, str, when, ws, WsError, type WsRecord } from "@/lib/workspace"
import { Btn, ErrorNotice, Field, Notice } from "@/components/workspace/ui"

// UC-09 S1.3: fit shown as separate dimensions. No hiring chance and no single blended number.

export interface Proposal {
  requirement_index: number
  classification: string
  candidate_fact_ids: string[]
  reason: string
  gap_type: string
}

type Counts = Record<string, Record<string, number>>
interface FitView {
  revision: number
  work: { state: string; basis: string; counts: Counts; coverage: { must: number | null; all: number | null }; unknown: number; resting_on_unconfirmed_facts: number }
  salary: { state: string; reason: string; basis: string | null }
  freshness: { jd_received_at: string | null; last_checked_at: string | null; recheck_required: boolean; problem: string | null }
  proposals: { producer: string; at: string; items: Proposal[] } | null
}
type Opp = WsRecord<Record<string, unknown>>

const CLASSES = ["direct", "partial", "adjacent", "none", "unknown"]
const KINDS = [["must", "Must have"], ["nice", "Nice to have"], ["other", "Other"], ["all", "All"]]
const PERIODS = ["year", "month", "week", "day", "hour"]
const SALARY_LABEL: Record<string, string> = { meets: "Meets your target", below: "Below your target", unknown: "Unknown", not_comparable: "Not comparable" }

function pct(v: number | null) {
  return v === null ? "not assessed yet" : `${Math.round(v * 100)}%`
}

function num(v: string): number | null {
  const n = Number(v.replace(/,/g, ""))
  return v.trim() && Number.isFinite(n) ? n : null
}

export function FitPanel({ id, opportunity, aiEnabled, onOpportunity, note, onNote }: { id: string; opportunity: Opp; aiEnabled: boolean; onOpportunity: (next: Opp) => void; note: string; onNote: (next: string) => void }) {
  const base = `/opportunities/${encodeURIComponent(id)}`
  const fit = useResource<FitView>(`${base}/fit`)
  const prefs = useResource<WsRecord<Record<string, unknown>> | null>("/preferences")
  const comp = obj(opportunity.data.compensation)
  const target = obj(prefs.data?.data.salary)
  const [busy, setBusy] = useState("")
  const [error, setError] = useState<WsError | null>(null)
  const [pay, setPay] = useState({ min: str(comp.min), max: str(comp.max), currency: str(comp.currency), pay_period: str(comp.pay_period, "year"), basis: str(comp.basis, "unknown") })
  const [goal, setGoal] = useState<{ min: string; currency: string; pay_period: string } | null>(null)
  const goalView = goal ?? { min: str(target.min), currency: str(target.currency), pay_period: str(target.pay_period, "year") }

  async function run(label: string, fn: () => Promise<void>) {
    setBusy(label); setError(null); onNote("")
    try { await fn() } catch (err) { setError(err instanceof WsError ? err : new WsError(String(err), 0, null)) } finally { setBusy("") }
  }

  const propose = (producer: "offline" | "model") => run(producer, async () => {
    const out = await ws.post<{ opportunity: Opp; replayed: boolean }>(`${base}/fit/propose`, { producer })
    onNote(out.replayed ? "Nothing changed since the last suggestion; showing it again." : "Suggestions added under each requirement. They are not saved as your fit until you save matches.")
    onOpportunity(out.opportunity)
  })

  const savePay = () => run("pay", async () => {
    const next = await ws.put<Opp>(`${base}/compensation`, {
      min: num(pay.min), max: num(pay.max), currency: pay.currency.trim() || null, pay_period: pay.pay_period || null, basis: pay.basis,
    }, opportunity.revision)
    onOpportunity(next)
  })

  const saveGoal = () => run("goal", async () => {
    const salary = num(goalView.min) === null ? null : { min: num(goalView.min), currency: goalView.currency.trim() || null, pay_period: goalView.pay_period || null }
    const next = await ws.put<WsRecord<Record<string, unknown>>>("/preferences", { salary }, prefs.data?.revision)
    prefs.replace(next); setGoal(null); await fit.reload()
  })

  const view = fit.data
  return (
    <section className="ws-section ws-fit" aria-labelledby="op-fit">
      <h3 id="op-fit" className="ws-h3">Fit, as you classify it</h3>
      <div className="ws-row">
        <Btn variant="quiet" disabled={!!busy} onClick={() => void propose("offline")}>{busy === "offline" ? "Suggesting…" : "Suggest matches (keyword overlap)"}</Btn>
        {aiEnabled && <Btn variant="quiet" disabled={!!busy} onClick={() => void propose("model")}>{busy === "model" ? "AI is reading…" : "Suggest matches with AI"}</Btn>}
      </div>
      {note && <Notice tone="good" title="Suggestions">{note}</Notice>}
      {error && <Notice tone="error" title="Not saved">{error.message}</Notice>}
      {fit.error && <ErrorNotice error={fit.error} what="the fit summary" onRetry={() => void fit.reload()} />}
      {view && (
        <>
          <p className="ws-hint">{view.work.basis}.</p>
          <div className="ws-table-wrap"><table className="ws-table ws-fit-counts">
            <caption className="ws-label">Requirements by classification</caption>
            <thead><tr><th scope="col">Kind</th>{CLASSES.map((c) => <th key={c} scope="col">{c}</th>)}</tr></thead>
            <tbody>
              {KINDS.map(([k, label]) => (
                <tr key={k}><th scope="row">{label}</th>{CLASSES.map((c) => <td key={c}>{view.work.counts[k]?.[c] ?? 0}</td>)}</tr>
              ))}
            </tbody>
          </table></div>
          <p className="ws-meta">
            Must-have coverage: {pct(view.work.coverage.must)} · All requirements: {pct(view.work.coverage.all)} (direct counts 1, partial ½, of the requirements you have assessed).
            {view.work.unknown > 0 && ` ${view.work.unknown} not assessed.`}
            {view.work.resting_on_unconfirmed_facts > 0 && ` ${view.work.resting_on_unconfirmed_facts} rest on facts you have not confirmed.`}
          </p>
          <p className="ws-meta">Pay: <strong>{SALARY_LABEL[view.salary.state] ?? view.salary.state}</strong> — {view.salary.reason}{view.salary.basis ? ` (${view.salary.basis.replace(/_/g, " ")})` : ""}.</p>
          <p className="ws-meta">
            Job text saved {when(view.freshness.jd_received_at ?? "")}
            {view.freshness.last_checked_at && ` · listing last checked ${when(view.freshness.last_checked_at)}`}
            {view.freshness.recheck_required && " · recheck the listing"}
            {view.freshness.problem && ` · ${view.freshness.problem}`}
          </p>
        </>
      )}
      <details className="ws-fit-pay">
        <summary>Pay for this role and your target (never sent to AI)</summary>
        <div className="ws-grid-2">
          <Field label="Listed minimum">{(i) => <input id={i} className="ws-input" inputMode="numeric" value={pay.min} onChange={(e) => setPay({ ...pay, min: e.target.value })} />}</Field>
          <Field label="Listed maximum">{(i) => <input id={i} className="ws-input" inputMode="numeric" value={pay.max} onChange={(e) => setPay({ ...pay, max: e.target.value })} />}</Field>
          <Field label="Currency (3 letters)">{(i) => <input id={i} className="ws-input" maxLength={3} value={pay.currency} onChange={(e) => setPay({ ...pay, currency: e.target.value })} />}</Field>
          <Field label="Per">{(i) => <select id={i} className="ws-input" value={pay.pay_period} onChange={(e) => setPay({ ...pay, pay_period: e.target.value })}>{PERIODS.map((p) => <option key={p} value={p}>{p}</option>)}</select>}</Field>
          <Field label="Where this figure comes from">{(i) => (
            <select id={i} className="ws-input" value={pay.basis} onChange={(e) => setPay({ ...pay, basis: e.target.value })}>
              <option value="employer_listed">Listed by the employer</option>
              <option value="estimated">My estimate</option>
              <option value="unknown">Unknown</option>
            </select>
          )}</Field>
        </div>
        <Btn variant="quiet" disabled={!!busy} onClick={() => void savePay()}>{busy === "pay" ? "Saving…" : "Save role pay"}</Btn>
        <div className="ws-grid-2">
          <Field label="Your target minimum">{(i) => <input id={i} className="ws-input" inputMode="numeric" value={goalView.min} onChange={(e) => setGoal({ ...goalView, min: e.target.value })} />}</Field>
          <Field label="Currency (3 letters)">{(i) => <input id={i} className="ws-input" maxLength={3} value={goalView.currency} onChange={(e) => setGoal({ ...goalView, currency: e.target.value })} />}</Field>
          <Field label="Per">{(i) => <select id={i} className="ws-input" value={goalView.pay_period} onChange={(e) => setGoal({ ...goalView, pay_period: e.target.value })}>{PERIODS.map((p) => <option key={p} value={p}>{p}</option>)}</select>}</Field>
        </div>
        <Btn variant="quiet" disabled={!!busy || goal === null} onClick={() => void saveGoal()}>{busy === "goal" ? "Saving…" : "Save my target"}</Btn>
        <p className="ws-hint">No currency conversion is done: a role in another currency or period shows as not comparable.</p>
      </details>
    </section>
  )
}
