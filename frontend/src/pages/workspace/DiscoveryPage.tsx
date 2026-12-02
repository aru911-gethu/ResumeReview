import { useState } from "react"
import { useResource } from "@/hooks/useResource"
import { useUnsaved } from "@/hooks/useUnsaved"
import { href } from "@/hooks/useHashRoute"
import { arr, obj, shortId, str, when, ws, WsError, type WsRecord } from "@/lib/workspace"
import {
  CAPABILITIES, CAPABILITY_LABEL, DISCOVERY, EMPLOYMENT_TYPES, PAY_PERIODS, REMOTE_MODES, SPONSORSHIP, WEIGHT_KEYS,
  coverageStateText, emptyIntent, emptyListing, emptySource, exclusionText, intentBody, intentFormFrom, intentProblems,
  TERMS_URL, isBoard, isFetchable, isNetwork, isSearch, listingProblems, newRunKey, runBody, runProblems, sourceBody, sourceProblems,
  type Capability, type IntentForm, type ListingForm, type RunForm, type SourceForm,
} from "@/lib/discovery"
import { Btn, Empty, ErrorNotice, Field, Loading, Notice, PageHeader, RecordMeta, StatusTag } from "@/components/workspace/ui"

type Rec = WsRecord<Record<string, unknown>>
type Obj = Record<string, unknown>
const TABS = [
  { sub: "", label: "Coverage" },
  { sub: "sources", label: "Sources" },
  { sub: "import", label: "Paste listings" },
  { sub: "searches", label: "Searches" },
  { sub: "listings", label: "Listings" },
] as const

const toErr = (err: unknown) => (err instanceof WsError ? err : new WsError(String(err), 0, null))
const label = (s: string) => s.replace(/_/g, " ")

export function DiscoveryPage({ sub }: { sub?: string }) {
  const tab = TABS.some((t) => t.sub === (sub ?? "")) ? sub ?? "" : ""
  return (
    <>
      <PageHeader
        eyebrow="Opportunities · discovery"
        title="Find roles from sources you track"
        lede="You register sources. Sources with an official API are fetched only when you press Check; others you paste. Nothing is crawled or applied to, and counts cover only your registered sources, never the job market."
        actions={<a className="ws-btn ws-btn--ghost" href={href("opportunities")}>Back to roles</a>}
      />
      <nav aria-label="Discovery">
        <ul className="ws-subnav">
          {TABS.map((t) => (
            <li key={t.sub}>
              <a href={href("opportunities", "discovery", t.sub || undefined)} aria-current={tab === t.sub ? "page" : undefined}>{t.label}</a>
            </li>
          ))}
        </ul>
      </nav>
      {tab === "" && <CoverageView />}
      {tab === "sources" && <SourcesView />}
      {tab === "import" && <ImportView />}
      {tab === "searches" && <SearchesView />}
      {tab === "listings" && <ListingsView />}
    </>
  )
}

function CapabilityList() {
  const caps = useResource<Obj>(`${DISCOVERY}/capabilities`)
  if (caps.loading && !caps.data) return <Loading what="discovery capabilities" />
  if (caps.error) return <ErrorNotice error={caps.error} what="discovery capabilities" onRetry={() => void caps.reload()} />
  const c = obj(caps.data)
  const reason = label(str(c.connector_reason))
  const row = (on: unknown, name: string, why?: string) => (
    <li key={name}>
      <StatusTag status={on === true ? "enabled" : "disabled"} label={on === true ? "on" : "off"} /> {name}
      {on !== true && why ? <span className="ws-min"> — {why}</span> : null}
    </li>
  )
  const fetchable = arr(c.fetchable_sources).map(String)
  const available = (name: string, what: string) => (
    <li key={name}>
      <StatusTag status="enabled" label="available" /> {what}
      <span className="ws-min"> — off until you switch a source on and confirm the provider's terms</span>
    </li>
  )
  return (
    <ul className="ws-plain">
      {row(c.manual_import, "Manual paste import")}
      {c.alert_email_import === true && <li><StatusTag status="enabled" label="on" /> Job-alert email import (Naukri, iimjobs, LinkedIn alerts you paste)</li>}
      {fetchable.includes("freehire") && available("freehire", "freehire search (official API, many ATS boards)")}
      {fetchable.includes("adzuna") && available("adzuna", "Adzuna search (official API; needs your free key)")}
      {fetchable.includes("greenhouse") ? available("ats", "Employer boards: Greenhouse, Lever, Ashby (official APIs)") : row(c.ats_adapters, "ATS board adapters (Greenhouse, Lever, Ashby)", reason)}
      {row(c.career_page_fetch, "Career page fetch", "not reviewed")}
      {row(c.ff_crawler, "Crawler", "not used: no scraping")}
      {row(c.other_boards, "Other job boards", "not reviewed")}
      {row(c.model_ranking, "Model ranking", label(str(c.model_reason)))}
      {row(c.automatic_apply, "Automatic apply", "never offered")}
    </ul>
  )
}

function CoverageTable({ coverage }: { coverage: Obj }) {
  const sources = arr(coverage.sources).map(obj)
  if (sources.length === 0) return <Empty title="No sources registered">Register a source to start tracking coverage. With no sources, discovery has seen nothing.</Empty>
  return (
    <div className="ws-table-wrap">
      <table className="ws-table">
        <caption className="ws-sr">Coverage by registered source</caption>
        <thead><tr><th scope="col">Source</th><th scope="col">Type</th><th scope="col">State</th><th scope="col">Open listings (last known)</th><th scope="col">Last success</th><th scope="col">Last error</th></tr></thead>
        <tbody>
          {sources.map((s) => (
            <tr key={str(s.source_id)}>
              <th scope="row">{str(s.name)}{str(s.employer) && <span className="ws-min"> · {str(s.employer)}</span>}</th>
              <td>{CAPABILITY_LABEL[str(s.capability) as Capability] ?? str(s.capability)}</td>
              <td><StatusTag status={s.is_gap === true ? "blocked" : "validated"} label={s.is_gap === true ? "gap" : "covered"} /> {coverageStateText(str(s.state))}</td>
              <td>{typeof s.open_listings_last_known === "number" ? s.open_listings_last_known : <span className="ws-unknown">unknown — never checked successfully</span>}</td>
              <td>{s.last_success_at ? when(str(s.last_success_at)) : <span className="ws-unknown">never</span>}</td>
              <td>{str(s.last_error) ? <span className="ws-mono">{str(s.last_error)}</span> : "—"}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function CoverageView() {
  const coverage = useResource<Obj>(`${DISCOVERY}/coverage`)
  const schedule = useResource<Obj[]>(`${DISCOVERY}/schedule`)
  const reminders = useResource<Rec[]>(`${DISCOVERY}/reminders`)
  const [catchUp, setCatchUp] = useState<Obj | null>(null)
  const [error, setError] = useState<WsError | null>(null)
  const [busy, setBusy] = useState(false)
  const gaps = arr(obj(coverage.data).gaps).length

  async function runCatchUp() {
    setBusy(true)
    setError(null)
    try {
      setCatchUp(await ws.post<Obj>(`${DISCOVERY}/catch-up`, {}))
      void schedule.reload()
      void reminders.reload()
    } catch (err) {
      setError(toErr(err))
    } finally {
      setBusy(false)
    }
  }

  return (
    <>
      <section className="ws-section" aria-labelledby="dc-caps">
        <h2 id="dc-caps" className="ws-h2">What discovery can do here</h2>
        <CapabilityList />
      </section>
      <section className="ws-section" aria-labelledby="dc-cov">
        <h2 id="dc-cov" className="ws-h2">Coverage</h2>
        <Notice tone="info" title="Registered sources only">
          These counts describe only sources you registered and last checked. They are not a complete view of open roles; zero means “none seen in your sources”, not “none exist”.
        </Notice>
        {coverage.loading && !coverage.data && <Loading what="coverage" />}
        {coverage.error && <ErrorNotice error={coverage.error} what="coverage" onRetry={() => void coverage.reload()} />}
        {coverage.data && (
          <>
            {gaps > 0 && <Notice tone="warn" title={`${gaps} source${gaps === 1 ? "" : "s"} with a coverage gap`}>Gaps are sources that are off, never checked or whose last check failed. Listings from them may be missing or out of date.</Notice>}
            <CoverageTable coverage={obj(coverage.data)} />
          </>
        )}
      </section>
      <section className="ws-section" aria-labelledby="dc-sched">
        <h2 id="dc-sched" className="ws-h2">Check reminders</h2>
        {/* UC-11 S2.4: reminders never fetch; a scheduled check (owner-created entry) fetches registered sources only. */}
        <p className="ws-hint">Reminders never fetch. A scheduled check, if you set one up, fetches only your enabled, acknowledged sources.</p>
        {schedule.loading && !schedule.data && <Loading what="check schedule" />}
        {schedule.error && <ErrorNotice error={schedule.error} what="schedule" onRetry={() => void schedule.reload()} />}
        {schedule.data?.length === 0 && <p className="ws-hint">No source has a reminder interval.</p>}
        {schedule.data && schedule.data.length > 0 && (
          <ul className="ws-plain">
            {schedule.data.map((s) => (
              <li key={str(s.dedupe_key)}>
                <StatusTag status={s.active === true ? "enabled" : "disabled"} label={s.active === true ? "active" : "inactive"} /> <span className="ws-mono">{shortId(str(s.source_id))}</span> ·{" "}
                {s.active === true ? `${String(s.missed_runs)}${s.missed_runs_capped === true ? "+" : ""} missed check${s.missed_runs === 1 ? "" : "s"} since ${when(str(s.anchor))}` : label(str(s.inactive_reason))}
              </li>
            ))}
          </ul>
        )}
        <Btn variant="quiet" disabled={busy} onClick={() => void runCatchUp()}>Create reminders for missed checks</Btn>
        {error && <Notice tone="error" title="Catch-up failed">{error.message}</Notice>}
        <h3 className="ws-h3">Manual-check reminder history</h3>
        <p className="ws-hint">Created reminders remain in this history after a source is checked or disabled; this list does not show which checks are still due. See the schedule above for current missed checks.</p>
        {reminders.loading && !reminders.data && <Loading what="reminders" />}
        {reminders.error && <ErrorNotice error={reminders.error} what="reminders" onRetry={() => void reminders.reload()} />}
        {reminders.data?.length === 0 && <p className="ws-hint">No reminders have been created. These are in-app notes, not notifications or automatic source checks.</p>}
        {reminders.data && reminders.data.length > 0 && (
          <ul className="ws-plain">
            {reminders.data.map((r) => (
              <li key={r.id}>
                <StatusTag status="staged" label="reminder created" /> {str(arr(obj(coverage.data).sources).map(obj).find((s) => str(s.source_id) === str(r.data.source_id))?.name, shortId(str(r.data.source_id)))} · {String(r.data.missed_runs)} missed check{r.data.missed_runs === 1 ? "" : "s"} · created {when(str(r.data.created_at))}
              </li>
            ))}
          </ul>
        )}
        {catchUp && (
          <Notice tone="good" title="Reminders updated" role="status">
            {arr(catchUp.created).length} created, {arr(catchUp.reused).length} already existed. Fetches started: {String(catchUp.fetches_started ?? 0)}. Applications started: {String(catchUp.applications_started ?? 0)}.
          </Notice>
        )}
      </section>
    </>
  )
}

function SourcesView() {
  const list = useResource<Rec[]>(`${DISCOVERY}/sources`)
  const [form, setForm] = useState<SourceForm | null>(null)
  const [error, setError] = useState<WsError | null>(null)
  const [busy, setBusy] = useState(false)
  const markSourceSaved = useUnsaved(!!form && JSON.stringify(form) !== JSON.stringify(emptySource()))
  const problems = form ? sourceProblems(form) : []

  async function create() {
    if (!form) return
    setBusy(true)
    setError(null)
    try {
      await ws.post(`${DISCOVERY}/sources`, sourceBody(form))
      markSourceSaved()
      setForm(null)
      void list.reload()
    } catch (err) {
      setError(toErr(err))
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className="ws-section" aria-labelledby="ds-list">
      <div className="ws-row">
        <h2 id="ds-list" className="ws-h2">Registered sources</h2>
        {!form && <Btn onClick={() => setForm(emptySource())}>Register a source</Btn>}
      </div>
      <Notice tone="info" title="How sources reach jobs">
        freehire, Adzuna, Greenhouse, Lever and Ashby are official read APIs: each stays off until you switch it on and confirm you have read the provider's terms. Nothing is scraped and no proxies are used. Naukri, iimjobs and LinkedIn have no public API: import their job-alert emails into a manual source instead. Career-page fetch, crawlers and other boards stay off.
      </Notice>
      {form && (
        <form className="ws-form ws-section" onSubmit={(e) => { e.preventDefault(); void create() }}>
          <div className="ws-grid-2">
            <Field label="Name" required>{(i) => <input id={i} className="ws-input" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />}</Field>
            <Field label="Type" hint={isFetchable(form.capability) ? "Fetched from the provider's official API once you switch it on." : isNetwork(form.capability) ? "Registration only — this connector stays off." : "You paste listings or job-alert emails yourself."}>
              {(i, d) => (
                <select id={i} aria-describedby={d} className="ws-input" value={form.capability} onChange={(e) => { const c = e.target.value as Capability; setForm({ ...form, capability: c, enabled: isNetwork(c) ? false : form.enabled, acknowledge_terms: false }) }}>
                  {CAPABILITIES.map((c) => <option key={c} value={c}>{CAPABILITY_LABEL[c]}{isNetwork(c) && !isFetchable(c) ? " (not available)" : ""}</option>)}
                </select>
              )}
            </Field>
            <Field label="Employer" hint="Optional; shown as the employer for every listing from this source.">{(i, d) => <input id={i} aria-describedby={d} className="ws-input" value={form.employer} onChange={(e) => setForm({ ...form, employer: e.target.value })} />}</Field>
            {(isBoard(form.capability) || !isNetwork(form.capability)) && (
              <Field label="Board ID" required={isBoard(form.capability)} hint={isBoard(form.capability) ? "The employer's name on the board, e.g. paytm in jobs.lever.co/paytm." : "Optional identifier as the source names it."}>{(i, d) => <input id={i} aria-describedby={d} className="ws-input" value={form.board_id} onChange={(e) => setForm({ ...form, board_id: e.target.value })} />}</Field>
            )}
            {isSearch(form.capability) && (
              <>
                <Field label="Search words" required hint="e.g. program manager">{(i, d) => <input id={i} aria-describedby={d} className="ws-input" value={form.query ?? ""} onChange={(e) => setForm({ ...form, query: e.target.value })} />}</Field>
                <Field label="Country" hint="Two-letter code; in = India.">{(i, d) => <input id={i} aria-describedby={d} className="ws-input" value={form.country ?? "in"} onChange={(e) => setForm({ ...form, country: e.target.value })} />}</Field>
              </>
            )}
            <Field label="Reminder interval (hours)" hint="Optional, 1–720. Creates in-app reminders only.">{(i, d) => <input id={i} aria-describedby={d} className="ws-input" inputMode="numeric" value={form.interval_hours} onChange={(e) => setForm({ ...form, interval_hours: e.target.value })} />}</Field>
          </div>
          <Field label="Notes">{(i) => <textarea id={i} className="ws-input ws-textarea" rows={2} value={form.notes} onChange={(e) => setForm({ ...form, notes: e.target.value })} />}</Field>
          {isFetchable(form.capability) && (
            <label className="ws-check">
              <input type="checkbox" checked={form.acknowledge_terms === true} onChange={(e) => setForm({ ...form, acknowledge_terms: e.target.checked, enabled: e.target.checked && form.enabled })} />
              I have read the provider's <a href={TERMS_URL[form.capability]} target="_blank" rel="noreferrer">terms</a> and use this for my own job search
            </label>
          )}
          <label className="ws-check">
            <input type="checkbox" checked={form.enabled} disabled={isNetwork(form.capability) && !(isFetchable(form.capability) && form.acknowledge_terms)} onChange={(e) => setForm({ ...form, enabled: e.target.checked })} />
            Switched on {isNetwork(form.capability) && !isFetchable(form.capability) ? "(unavailable for this connector)" : isFetchable(form.capability) ? "— fetch only when you press Fetch now" : "— you can record checks for this source"}
          </label>
          {problems.length > 0 && <ul className="ws-issues">{problems.map((p) => <li key={p}>{p}</li>)}</ul>}
          {error && <Notice tone="error" title="Source not saved — your entries are kept">{error.message}</Notice>}
          <div className="ws-row">
            <Btn type="submit" disabled={busy || problems.length > 0}>Save source</Btn>
            <Btn variant="ghost" onClick={() => { if (!form || JSON.stringify(form) === JSON.stringify(emptySource()) || window.confirm("Discard this source draft?")) { markSourceSaved(); setForm(null) } }}>Cancel</Btn>
          </div>
        </form>
      )}
      {list.loading && !list.data && <Loading what="sources" />}
      {list.error && <ErrorNotice error={list.error} what="sources" onRetry={() => void list.reload()} />}
      {list.data?.length === 0 && !form && <Empty title="No sources yet">Register each place you look for roles — even ones you only check by hand — so gaps stay visible.</Empty>}
      <ul className="ws-cands">{list.data?.map((s) => <SourceCard key={s.id} source={s} onChanged={() => void list.reload()} />)}</ul>
    </section>
  )
}

function SourceCard({ source, onChanged }: { source: Rec; onChanged: () => void }) {
  const d = source.data
  const capability = str(d.capability)
  const fetchable = isFetchable(capability)
  const network = isNetwork(capability) && !fetchable
  const acknowledged = str(d.terms_review) === "acknowledged"
  const schedule = obj(d.schedule)
  const [hoursText, setHoursText] = useState("")
  const [error, setError] = useState<WsError | null>(null)
  const [busy, setBusy] = useState(false)
  const [ack, setAck] = useState(false)
  const [outcome, setOutcome] = useState<string | null>(null)
  const [alertText, setAlertText] = useState<string | null>(null)
  const hours = Number(hoursText)

  async function fetchNow() {
    setBusy(true); setError(null); setOutcome(null)
    try {
      const run = await ws.post<Obj>(`${DISCOVERY}/sources/${encodeURIComponent(source.id)}/fetch`, {})
      const data = obj(run.data), counts = obj(data.counts)
      setOutcome(str(data.status) === "failed"
        ? `Fetch failed (${str(data.error_code)}). Nothing was closed; existing listings stay as they were.`
        : `Fetched ${String(counts.imported ?? 0)} listings: ${String(counts.new ?? 0)} new, ${String(counts.new_version ?? 0)} changed, ${String(counts.closed_count ?? 0)} closed.`)
      onChanged()
    } catch (err) {
      setError(toErr(err))
    } finally { setBusy(false) }
  }

  async function importAlert() {
    if (!alertText?.trim()) return
    setBusy(true); setError(null); setOutcome(null)
    try {
      const run = await ws.post<Obj>(`${DISCOVERY}/sources/${encodeURIComponent(source.id)}/alerts`, { text: alertText })
      const a = obj(run.alert), counts = obj(obj(run.data).counts)
      setOutcome(run.replayed === true ? "This email was already imported." :
        `Found ${String(a.listings ?? 0)} jobs in ${String(a.links_seen ?? 0)} job links (${String(counts.new ?? 0)} new).${Number(a.unparsed ?? 0) > 0 ? ` ${String(a.unparsed)} links had no readable title.` : ""}`)
      setAlertText(null)
      onChanged()
    } catch (err) {
      setError(toErr(err))
    } finally { setBusy(false) }
  }

  async function patch(body: Obj) {
    setBusy(true)
    setError(null)
    try {
      await ws.patch(`${DISCOVERY}/sources/${encodeURIComponent(source.id)}`, body, source.revision)
      setHoursText("")
      onChanged()
    } catch (err) {
      setError(toErr(err))
    } finally {
      setBusy(false)
    }
  }

  return (
    <li className="ws-cand">
      <div className="ws-cand-head">
        <p className="ws-h3">{str(d.name)}{str(d.employer) && <span className="ws-min"> · {str(d.employer)}</span>}</p>
        <span className="ws-row">
          <StatusTag status={network || d.enabled !== true ? "disabled" : "enabled"} label={network ? "connector off" : d.enabled === true ? "on" : "off"} />
          <StatusTag status={str(d.last_status) === "succeeded" ? "validated" : str(d.last_status) === "failed" ? "failed" : "unassessed"} label={label(str(d.last_status, "never_run"))} />
        </span>
      </div>
      <p className="ws-meta">
        {CAPABILITY_LABEL[str(d.capability) as Capability] ?? str(d.capability)} · terms review {label(str(d.terms_review))}
        {str(d.board_id) && <> · board <span className="ws-mono">{str(d.board_id)}</span></>}
        {str(d.query) && <> · search “{str(d.query)}” in {str(d.country).toUpperCase()}</>} · last attempt {d.last_attempt_at ? when(str(d.last_attempt_at)) : "never"}
        {str(d.last_error) && <> · last error <span className="ws-mono">{str(d.last_error)}</span></>}
      </p>
      {str(d.notes) && <p className="ws-prose">{str(d.notes)}</p>}
      <RecordMeta record={source} />
      <div className="ws-row">
        {network ? (
          <span className="ws-hint">Cannot be switched on: this connector type has not been reviewed.</span>
        ) : fetchable && !acknowledged && d.enabled !== true ? (
          <>
            <label className="ws-check">
              <input type="checkbox" checked={ack} onChange={(e) => setAck(e.target.checked)} />
              I have read the <a href={TERMS_URL[capability as Capability]} target="_blank" rel="noreferrer">terms</a>
            </label>
            <Btn variant="quiet" disabled={busy || !ack} onClick={() => void patch({ enabled: true, acknowledge_terms: true })}>Switch on</Btn>
          </>
        ) : (
          <Btn variant="quiet" disabled={busy} onClick={() => void patch({ enabled: d.enabled !== true })}>{d.enabled === true ? "Switch off" : "Switch on"}</Btn>
        )}
        {fetchable && d.enabled === true && <Btn disabled={busy} onClick={() => void fetchNow()}>{busy ? "Fetching…" : "Fetch now"}</Btn>}
        {!isNetwork(capability) && d.enabled === true && <a className="ws-btn ws-btn--ghost" href={href("opportunities", "discovery", "import")}>Paste listings</a>}
        {!isNetwork(capability) && d.enabled === true && alertText === null && <Btn variant="ghost" onClick={() => setAlertText("")}>Import job-alert email</Btn>}
        <span className="ws-min">{typeof schedule.interval_hours === "number" ? `Reminder every ${schedule.interval_hours} h` : "No reminder"}</span>
        <label className="ws-sr" htmlFor={`int-${source.id}`}>Reminder interval in hours</label>
        <input id={`int-${source.id}`} className="ws-input ws-input--inline" inputMode="numeric" placeholder="hours" value={hoursText} onChange={(e) => setHoursText(e.target.value)} />
        <Btn variant="ghost" disabled={busy || !(Number.isInteger(hours) && hours >= 1 && hours <= 720)} onClick={() => void patch({ schedule: { interval_hours: hours } })}>Set reminder</Btn>
        {typeof schedule.interval_hours === "number" && <Btn variant="ghost" disabled={busy} onClick={() => void patch({ clear_schedule: true })}>Clear reminder</Btn>}
      </div>
      {alertText !== null && (
        <div className="ws-section">
          <Field label="Job-alert email" hint="Paste a Naukri, iimjobs or LinkedIn job-alert email (the text, the HTML, or the whole .eml). Only your pasted email is read; nothing is fetched from those sites.">
            {(i, dsc) => <textarea id={i} aria-describedby={dsc} className="ws-input ws-textarea" rows={8} value={alertText} onChange={(e) => setAlertText(e.target.value)} />}
          </Field>
          <div className="ws-row">
            <Btn disabled={busy || !alertText.trim()} onClick={() => void importAlert()}>Import jobs from this email</Btn>
            <Btn variant="ghost" onClick={() => setAlertText(null)}>Cancel</Btn>
          </div>
        </div>
      )}
      {outcome && <p className="ws-hint" role="status">{outcome}</p>}
      {error && <Notice tone={error.isConflict ? "warn" : "error"} title={error.isConflict ? "Source changed elsewhere — reload and retry" : "Not saved"}>{error.message}</Notice>}
    </li>
  )
}

const BASIS_OPTIONS = (
  <>
    <option value="">—</option>
    <option value="source_field">shown on the listing</option>
    <option value="user_entered">my own note</option>
  </>
)

function ListingEditor({ value, index, onChange, onRemove }: { value: ListingForm; index: number; onChange: (v: ListingForm) => void; onRemove: () => void }) {
  const set = (patch: Partial<ListingForm>) => onChange({ ...value, ...patch })
  const problems = listingProblems(value)
  const input = (key: keyof ListingForm, name: string, hint?: string, extra?: { required?: boolean; inputMode?: "numeric" | "decimal"; maxLength?: number; type?: string }) => (
    <Field label={name} hint={hint} required={extra?.required}>
      {(i, d) => <input id={i} aria-describedby={d} className="ws-input" type={extra?.type} inputMode={extra?.inputMode} maxLength={extra?.maxLength} value={String(value[key])} onChange={(e) => set({ [key]: e.target.value } as Partial<ListingForm>)} />}
    </Field>
  )
  const select = <K extends keyof ListingForm>(key: K, name: string, options: readonly string[], blankLabel?: string) => (
    <Field label={name}>
      {(i) => (
        <select id={i} className="ws-input" value={String(value[key])} onChange={(e) => set({ [key]: e.target.value } as Partial<ListingForm>)}>
          {blankLabel !== undefined && <option value="">{blankLabel}</option>}
          {options.map((o) => <option key={o} value={o}>{label(o)}</option>)}
        </select>
      )}
    </Field>
  )
  return (
    <li className="ws-req-item">
      <div className="ws-req-text ws-form">
        <p className="ws-h3">Listing {index + 1}</p>
        <Field label="Listing text, pasted verbatim" required hint="Stored exactly as pasted. Only you supplied it; nothing was fetched.">
          {(i, d) => <textarea id={i} aria-describedby={d} className="ws-input ws-textarea" rows={6} value={value.raw} onChange={(e) => set({ raw: e.target.value })} />}
        </Field>
        <div className="ws-grid-2">
          {input("employer", "Employer", undefined, { required: true })}
          {input("title", "Title", undefined, { required: true })}
          {input("requisition_id", "Requisition ID", "Strongest duplicate signal when present.")}
          {input("apply_url", "Apply URL", "Stored as text; the app never opens it.", { type: "url" })}
        </div>
        <Field label="Locations" hint='One per line: "Label" or "Label | CC" with an ISO two-letter country code. Leave blank if the listing does not say.'>
          {(i, d) => <textarea id={i} aria-describedby={d} className="ws-input ws-textarea" rows={2} value={value.locations} onChange={(e) => set({ locations: e.target.value })} />}
        </Field>
        <div className="ws-grid-2">
          {select("remote_mode", "Work arrangement", REMOTE_MODES)}
          {input("remote_countries", "Remote eligible countries", "Comma-separated codes, or * for anywhere. Blank = not stated.")}
          {select("employment_type", "Employment type", EMPLOYMENT_TYPES, "not stated")}
          {select("sponsorship", "Sponsorship", SPONSORSHIP)}
          {input("seniority", "Seniority")}
          {input("industry", "Industry")}
        </div>
        <fieldset className="ws-fieldset">
          <legend>Pay, only if the listing states it</legend>
          <div className="ws-grid-2">
            {input("salary_min", "Minimum", undefined, { inputMode: "decimal" })}
            {input("salary_max", "Maximum", undefined, { inputMode: "decimal" })}
            {input("salary_currency", "Currency", "Three-letter code, e.g. USD.", { maxLength: 3 })}
            {select("salary_period", "Pay period", PAY_PERIODS, "not stated")}
          </div>
        </fieldset>
        <fieldset className="ws-fieldset">
          <legend>Dates, with where each came from</legend>
          <div className="ws-grid-2">
            {input("posted_at", "Posted (YYYY-MM-DD)")}
            <Field label="Posted date basis">{(i) => <select id={i} className="ws-input" value={value.posted_at_basis} onChange={(e) => set({ posted_at_basis: e.target.value as ListingForm["posted_at_basis"] })}>{BASIS_OPTIONS}</select>}</Field>
            {input("updated_at", "Updated (YYYY-MM-DD)")}
            <Field label="Updated date basis">{(i) => <select id={i} className="ws-input" value={value.updated_at_basis} onChange={(e) => set({ updated_at_basis: e.target.value as ListingForm["updated_at_basis"] })}>{BASIS_OPTIONS}</select>}</Field>
          </div>
        </fieldset>
        <label className="ws-check"><input type="checkbox" checked={value.closed_signal} onChange={(e) => set({ closed_signal: e.target.checked })} /> The source explicitly says this listing is closed</label>
        {problems.length > 0 && <ul className="ws-issues" aria-live="polite">{problems.map((p) => <li key={p}>{p}</li>)}</ul>}
        <Btn variant="danger" onClick={onRemove}>Remove listing {index + 1}</Btn>
      </div>
    </li>
  )
}

const freshRun = (): RunForm => ({ run_key: newRunKey(), outcome: "succeeded", complete_snapshot: false, error_code: "", listings: [emptyListing()] })

function ImportView() {
  const sources = useResource<Rec[]>(`${DISCOVERY}/sources`)
  const [sourceId, setSourceId] = useState("")
  const [run, setRun] = useState<RunForm>(freshRun)
  const [result, setResult] = useState<Obj | null>(null)
  const [error, setError] = useState<WsError | null>(null)
  const [busy, setBusy] = useState(false)
  useUnsaved(run.listings.some((l) => l.raw || l.title || l.employer) || !!run.error_code)

  const usable = (sources.data ?? []).filter((s) => str(s.data.capability) === "manual_import" && s.data.enabled === true)
  const others = (sources.data ?? []).length - usable.length
  const problems = runProblems(run)
  const canSend = !!sourceId && problems.length === 0

  async function submit() {
    setBusy(true)
    setError(null)
    try {
      setResult(await ws.post<Obj>(`${DISCOVERY}/sources/${encodeURIComponent(sourceId)}/runs`, runBody(run)))
      // A retry after a lost response reuses run.run_key and is deduplicated; only a recorded check rotates the key.
      setRun(freshRun())
    } catch (err) {
      setError(toErr(err))
    } finally {
      setBusy(false)
    }
  }

  const setListing = (i: number, v: ListingForm) => setRun({ ...run, listings: run.listings.map((l, j) => (j === i ? v : l)) })
  const rd = obj(result?.data)
  const counts = obj(rd.counts)

  return (
    <section className="ws-section" aria-labelledby="di-h">
      <h2 id="di-h" className="ws-h2">Record a manual check</h2>
      <p className="ws-sub">Paste what you saw on one source. Every listing here is yours; the app does not visit the source.</p>
      {sources.error && <ErrorNotice error={sources.error} what="sources" onRetry={() => void sources.reload()} />}
      {sources.data && usable.length === 0 && (
        <Notice tone="blocked" title="No enabled manual source">
          Register and enable a manual-paste source first in <a href={href("opportunities", "discovery", "sources")}>Sources</a>.{others > 0 && ` ${others} other source(s) are disabled or are network connectors, which cannot record checks.`}
        </Notice>
      )}
      <form className="ws-form" onSubmit={(e) => { e.preventDefault(); void submit() }}>
        <Field label="Source" required>
          {(i) => (
            <select id={i} className="ws-input" value={sourceId} onChange={(e) => setSourceId(e.target.value)}>
              <option value="">Choose a source…</option>
              {usable.map((s) => <option key={s.id} value={s.id}>{str(s.data.name)}{str(s.data.employer) && ` — ${str(s.data.employer)}`}</option>)}
            </select>
          )}
        </Field>
        <fieldset className="ws-fieldset">
          <legend>Check outcome</legend>
          <label className="ws-check"><input type="radio" name="outcome" checked={run.outcome === "succeeded"} onChange={() => setRun({ ...run, outcome: "succeeded" })} /> I checked the source and recorded what I saw</label>
          <label className="ws-check"><input type="radio" name="outcome" checked={run.outcome === "failed"} onChange={() => setRun({ ...run, outcome: "failed", listings: run.listings.some((l) => l.raw || l.title) ? run.listings : [] })} /> I could not check it (records a coverage gap)</label>
        </fieldset>
        {run.outcome === "failed" ? (
          <>
            <Field label="What went wrong" required hint="Short code, e.g. site_unavailable or login_required.">{(i, d) => <input id={i} aria-describedby={d} className="ws-input" value={run.error_code} onChange={(e) => setRun({ ...run, error_code: e.target.value })} />}</Field>
            {run.listings.length > 0 && (
              <Notice tone="warn" title="A failed check cannot carry listings">
                <Btn variant="quiet" onClick={() => window.confirm("Discard the listings you entered?") && setRun({ ...run, listings: [] })}>Discard entered listings</Btn>
              </Notice>
            )}
          </>
        ) : (
          <>
            <label className="ws-check">
              <input type="checkbox" checked={run.complete_snapshot} onChange={(e) => setRun({ ...run, complete_snapshot: e.target.checked })} />
              <span>These are <strong>all</strong> the open listings on this source right now. Previously seen listings missing from this check count as missed; three missed complete checks in a row mark one closed.</span>
            </label>
            <ol className="ws-req-list">
              {run.listings.map((l, i) => (
                <ListingEditor key={i} index={i} value={l} onChange={(v) => setListing(i, v)} onRemove={() => (!(l.raw || l.title) || window.confirm(`Remove listing ${i + 1}?`)) && setRun({ ...run, listings: run.listings.filter((_, j) => j !== i) })} />
              ))}
            </ol>
            <Btn variant="quiet" disabled={run.listings.length >= 500} onClick={() => setRun({ ...run, listings: [...run.listings, emptyListing()] })}>Add another listing</Btn>
            {run.listings.length === 0 && <p className="ws-hint">A check with no listings is recorded as “nothing seen”. With the complete box ticked, every open listing from this source counts as missed.</p>}
          </>
        )}
        <p className="ws-meta">Check key <span className="ws-mono">{run.run_key}</span> — retrying with the same key cannot record this check twice.</p>
        {problems.length > 0 && run.outcome === "failed" && <ul className="ws-issues">{problems.map((p) => <li key={p}>{p}</li>)}</ul>}
        {error && <Notice tone={error.status === 409 ? "warn" : "error"} title="Check not recorded — your entries are kept">{error.message}</Notice>}
        <div className="ws-row">
          <Btn type="submit" disabled={busy || !canSend}>{busy ? "Recording…" : run.outcome === "failed" ? "Record failed check" : `Record check with ${run.listings.length} listing${run.listings.length === 1 ? "" : "s"}`}</Btn>
          {!canSend && !busy && <span className="ws-hint">{!sourceId ? "Choose a source." : "Fix the issues listed above."}</span>}
        </div>
      </form>
      {result && (
        <Notice tone={str(rd.status) === "failed" ? "warn" : "good"} title={result.replayed === true ? "Already recorded — this check key was used before" : "Check recorded"} role="status">
          <p>
            {str(rd.status) === "failed"
              ? `Recorded as a failed check (${str(rd.error_code)}). The source now shows as a coverage gap.`
              : `${String(counts.imported ?? 0)} pasted · ${String(counts.new ?? 0)} new · ${String(counts.new_version ?? 0)} changed · ${String(counts.unchanged ?? 0)} unchanged · ${String(counts.missed ?? 0)} missed · ${String(counts.closed_count ?? 0)} closed.`}{" "}
            Network requests: {String(rd.network_requests ?? 0)}.
          </p>
          <a href={href("opportunities", "discovery", "listings")}>Review listings and duplicates</a>
        </Notice>
      )}
    </section>
  )
}

function SearchesView() {
  const list = useResource<Rec[]>(`${DISCOVERY}/intents`)
  const [selected, setSelected] = useState<string | null>(null)
  const [creating, setCreating] = useState(false)
  const current = list.data?.find((r) => r.id === selected) ?? null
  return (
    <div className="ws-split">
      <section className="ws-split-list" aria-labelledby="dq-list">
        <div className="ws-row">
          <h2 id="dq-list" className="ws-h3">Saved searches</h2>
          <Btn variant="quiet" onClick={() => { setCreating(true); setSelected(null) }}>New search</Btn>
        </div>
        {list.loading && !list.data && <Loading what="searches" />}
        {list.error && <ErrorNotice error={list.error} what="searches" onRetry={() => void list.reload()} />}
        {list.data?.length === 0 && <p className="ws-hint">No saved searches.</p>}
        <ul className="ws-index">
          {list.data?.map((r) => (
            <li key={r.id}>
              <button type="button" className="ws-index-item ws-index-btn" aria-current={r.id === selected ? "true" : undefined} onClick={() => { setSelected(r.id); setCreating(false) }}>
                <span className="ws-index-title">{str(r.data.name, "Untitled search")}</span>
                <span className="ws-index-meta">{r.data.include_unknowns === true ? "shows unknowns" : "excludes unknowns"} · revision {r.revision}</span>
              </button>
            </li>
          ))}
        </ul>
      </section>
      <div className="ws-split-detail">
        {creating && <IntentEditor key="new" onSaved={(r) => { setCreating(false); setSelected(r.id); void list.reload() }} onCancel={() => setCreating(false)} />}
        {current && !creating && <IntentDetail key={current.id} intent={current} onSaved={() => void list.reload()} />}
        {!current && !creating && list.data && list.data.length > 0 && <p className="ws-hint">Choose a search to see its results.</p>}
      </div>
    </div>
  )
}

function IntentEditor({ intent, onSaved, onCancel }: { intent?: Rec; onSaved: (r: Rec) => void; onCancel: () => void }) {
  const [f, setF] = useState<IntentForm>(() => (intent ? intentFormFrom(intent.data) : emptyIntent()))
  const [error, setError] = useState<WsError | null>(null)
  const [busy, setBusy] = useState(false)
  const markSaved = useUnsaved(!busy && JSON.stringify(f) !== JSON.stringify(intent ? intentFormFrom(intent.data) : emptyIntent()))
  const problems = intentProblems(f)
  const set = (patch: Partial<IntentForm>) => setF({ ...f, ...patch })

  async function save() {
    setBusy(true)
    setError(null)
    try {
      const r = intent
        ? await ws.put<Rec>(`${DISCOVERY}/intents/${encodeURIComponent(intent.id)}`, intentBody(f), intent.revision)
        : await ws.post<Rec>(`${DISCOVERY}/intents`, intentBody(f))
      markSaved()
      onSaved(r)
    } catch (err) {
      setError(toErr(err))
      setBusy(false)
    }
  }

  const text = (key: keyof IntentForm, name: string, hint?: string) => (
    <Field label={name} hint={hint}>{(i, d) => <input id={i} aria-describedby={d} className="ws-input" value={String(f[key] ?? "")} onChange={(e) => set({ [key]: e.target.value } as Partial<IntentForm>)} />}</Field>
  )

  return (
    <form className="ws-form" onSubmit={(e) => { e.preventDefault(); void save() }} aria-labelledby="dq-edit">
      <h2 id="dq-edit" className="ws-h2">{intent ? "Edit search" : "New search"}</h2>
      {text("name", "Name")}
      <fieldset className="ws-fieldset">
        <legend>Must-haves (hard filters)</legend>
        <p className="ws-hint">A listing that clearly fails one is excluded with the reason shown. A listing that does not state a field is “unknown”, never a pass.</p>
        <div className="ws-grid-2">
          {text("eligible_countries", "Eligible countries", "Two-letter codes, comma-separated; * for anywhere.")}
          {text("excluded_employers", "Excluded employers", "Comma-separated.")}
        </div>
        <div className="ws-row" role="group" aria-label="Employment types">
          <span className="ws-label">Employment types</span>
          {EMPLOYMENT_TYPES.map((t) => (
            <label key={t} className="ws-check"><input type="checkbox" checked={f.employment_types.includes(t)} onChange={(e) => set({ employment_types: e.target.checked ? [...f.employment_types, t] : f.employment_types.filter((x) => x !== t) })} /> {label(t)}</label>
          ))}
        </div>
        <label className="ws-check"><input type="checkbox" checked={f.requires_sponsorship} onChange={(e) => set({ requires_sponsorship: e.target.checked })} /> I need visa sponsorship</label>
        <div className="ws-grid-2">
          {text("min_amount", "Minimum pay amount")}
          {text("min_currency", "Minimum pay currency", "Three-letter code. Other currencies or periods count as unknown; nothing is converted.")}
          <Field label="Minimum pay period">{(i) => <select id={i} className="ws-input" value={f.min_period} onChange={(e) => set({ min_period: e.target.value as IntentForm["min_period"] })}><option value="">none</option>{PAY_PERIODS.map((p) => <option key={p} value={p}>{p}</option>)}</select>}</Field>
        </div>
      </fieldset>
      <fieldset className="ws-fieldset">
        <legend>When a must-have is not stated <span className="ws-req">required</span></legend>
        <label className="ws-check"><input type="radio" name="unknowns" checked={f.include_unknowns === true} onChange={() => set({ include_unknowns: true })} /> Show it, marked with what is unknown</label>
        <label className="ws-check"><input type="radio" name="unknowns" checked={f.include_unknowns === false} onChange={() => set({ include_unknowns: false })} /> Exclude it, with the reason shown</label>
      </fieldset>
      <fieldset className="ws-fieldset">
        <legend>Preferences (ordering only)</legend>
        <div className="ws-grid-2">
          {text("title_synonyms", "Title words", "Comma-separated role names you would accept.")}
          {text("seniority", "Seniority")}
          {text("industries", "Industries")}
          {text("preferred_employers", "Preferred employers")}
          {text("keywords", "Keywords")}
        </div>
        <details className="ws-details">
          <summary>Ordering weights (optional)</summary>
          <p className="ws-hint">Blank uses the server default. 0–100. Weights change order only; they never override a must-have.</p>
          <div className="ws-grid-2">
            {WEIGHT_KEYS.map((k) => (
              <Field key={k} label={label(k)}>{(i) => <input id={i} className="ws-input" inputMode="decimal" value={f.weights[k] ?? ""} onChange={(e) => set({ weights: { ...f.weights, [k]: e.target.value } })} />}</Field>
            ))}
          </div>
        </details>
      </fieldset>
      {problems.length > 0 && <ul className="ws-issues">{problems.map((p) => <li key={p}>{p}</li>)}</ul>}
      {error && <Notice tone={error.isConflict ? "warn" : "error"} title={error.isConflict ? "Search changed elsewhere — your edits are kept" : "Search not saved — your edits are kept"}>{error.message}</Notice>}
      <div className="ws-row">
        <Btn type="submit" disabled={busy || problems.length > 0}>{intent ? "Save changes" : "Save search"}</Btn>
        <Btn variant="ghost" onClick={() => { if (window.confirm("Discard this search draft?")) { markSaved(); onCancel() } }}>Cancel</Btn>
      </div>
    </form>
  )
}

function IntentDetail({ intent, onSaved }: { intent: Rec; onSaved: () => void }) {
  const [editing, setEditing] = useState(false)
  const results = useResource<Obj>(editing ? null : `${DISCOVERY}/intents/${encodeURIComponent(intent.id)}/results`)
  if (editing) return <IntentEditor intent={intent} onSaved={() => { setEditing(false); onSaved() }} onCancel={() => setEditing(false)} />
  const r = obj(results.data)
  const ranked = arr(r.ranked).map(obj)
  const excluded = arr(r.excluded).map(obj)
  const gaps = arr(obj(r.coverage).gaps).length
  const modelRank = obj(r.model_rank)
  return (
    <article className="ws-detail" aria-labelledby="dq-title">
      <div className="ws-row">
        <h2 id="dq-title" className="ws-h2">{str(intent.data.name)}</h2>
        <Btn variant="quiet" onClick={() => setEditing(true)}>Edit search</Btn>
        <Btn variant="ghost" onClick={() => void results.reload()}>Re-run</Btn>
      </div>
      <RecordMeta record={intent} />
      {results.loading && !results.data && <Loading what="results" />}
      {results.error && <ErrorNotice error={results.error} what="results" onRetry={() => void results.reload()} />}
      {results.data && (
        <>
          <p className="ws-meta">
            Ordering {label(str(r.ranking_mode))} · version <span className="ws-mono">{str(r.ranking_version)}</span> · model ranking {str(modelRank.state, "not reported")} ({label(str(modelRank.reason))}) · model calls {String(r.model_calls ?? 0)} · source requests {String(obj(r.cost).source_requests ?? 0)}
          </p>
          <Notice tone={gaps > 0 ? "warn" : "info"} title={gaps > 0 ? `Results cover your registered sources, with ${gaps} gap${gaps === 1 ? "" : "s"}` : "Results cover your registered sources only"}>
            The order score reflects your stated preferences, freshness and how complete each listing is. It is not a fit assessment — fit against your evidence is not assessed offline. <a href={href("opportunities", "discovery")}>See coverage</a>
          </Notice>
          <h3 className="ws-h3">Matches ({ranked.length})</h3>
          {ranked.length === 0 && <Empty title="No listing passed the must-haves">This reflects only listings you pasted from registered sources.</Empty>}
          <ol className="ws-cands">{ranked.map((x) => <RankedItem key={str(x.group_id)} item={x} />)}</ol>
          {excluded.length > 0 && (
            <details className="ws-details">
              <summary>Excluded ({excluded.length})</summary>
              <ul className="ws-plain">
                {excluded.map((x) => (
                  <li key={str(x.group_id)}>
                    <span className="ws-mono">{shortId(str(x.group_id))}</span> — {arr(x.reasons).map(String).map(exclusionText).join("; ") || "no reason reported"}
                  </li>
                ))}
              </ul>
            </details>
          )}
        </>
      )}
    </article>
  )
}

export function RankedItem({ item }: { item: Obj }) {
  const reasons = arr(item.reasons).map(obj)
  const unknown = arr(item.unknown_fields).map(String)
  const links = arr(item.apply_links).map(String)
  const matched = reasons.filter((x) => arr(x.matched).length > 0)
  const freshness = reasons.find((x) => str(x.kind) === "freshness")
  const confidence = reasons.find((x) => str(x.kind) === "field_confidence")
  return (
    <li className="ws-cand">
      <div className="ws-cand-head">
        <p className="ws-h3">{str(item.title)} <span className="ws-min">· {str(item.employer)}</span></p>
        <span className="ws-row">
          <span className="ws-tag ws-tag--muted">order score {String(item.score)}</span>
          {item.recheck_required === true && <StatusTag status="stale" label="recheck needed" />}
          {unknown.length > 0 && <StatusTag status="needs_clarification" label={`${unknown.length} unknown must-have${unknown.length === 1 ? "" : "s"}`} />}
        </span>
      </div>
      <p className="ws-meta">
        Posted {item.posted_at ? `${str(item.posted_at)} (${label(str(item.posted_at_basis)) || "basis not stated"})` : "date not stated"} · first seen {when(str(item.first_seen_at))} · last checked {when(str(item.last_checked_at))}
      </p>
      {unknown.length > 0 && <p className="ws-hint">Not stated by the listing: {unknown.map(label).join(", ")}.</p>}
      <ul className="ws-checks">
        {matched.map((x, i) => <li key={i}><span aria-hidden="true">✓</span> {label(str(x.kind))}: {arr(x.matched).map(String).join(", ")}</li>)}
        {matched.length === 0 && <li><span aria-hidden="true">·</span> No preference terms matched.</li>}
        {freshness && <li><span aria-hidden="true">·</span> Freshness {String(freshness.value)} (from last check)</li>}
        {confidence && <li><span aria-hidden="true">·</span> Field completeness {Math.round(Number(confidence.value) * 100)}%</li>}
        <li><span aria-hidden="true">·</span> {item.evidenced_fit && typeof item.evidenced_fit === "object"
          ? `Shares ${Number(obj(item.evidenced_fit).matched_count ?? arr(obj(item.evidenced_fit).matched_terms).length)} terms with your facts${arr(obj(item.evidenced_fit).matched_terms).length ? ` (${arr(obj(item.evidenced_fit).matched_terms).map(String).join(", ")})` : ""}. Not an assessment.`
          : `Evidence fit: ${item.evidenced_fit == null ? `not assessed (${label(str(item.evidenced_fit_reason, "not reported"))})` : String(item.evidenced_fit)}`}</li>
      </ul>
      <div className="ws-row">
        {links.map((u) => <a key={u} href={u} target="_blank" rel="noopener noreferrer nofollow">Open listing on employer site ↗</a>)}
        {links.length === 0 && <span className="ws-hint">No apply link recorded.</span>}
        {str(item.evaluable_variant_id) && <a className="ws-btn ws-btn--ghost" href={href("opportunities", "evaluate", str(item.evaluable_variant_id))}>{str(item.evaluable_variant_id) === str(item.best_variant_id) ? "Evaluate pasted listing" : "Evaluate current matching copy"}</a>}
        {!str(item.evaluable_variant_id) && <span className="ws-hint">No current matching copy to evaluate; recheck the source.</span>}
      </div>
      {links.length > 0 && <p className="ws-hint">Links open in your browser. The app never applies for you.</p>}
    </li>
  )
}

function ListingsView() {
  const groups = useResource<Obj[]>(`${DISCOVERY}/groups`)
  const [selected, setSelected] = useState<string | null>(null)
  return (
    <div className="ws-split">
      <section className="ws-split-list" aria-labelledby="dl-list">
        <h2 id="dl-list" className="ws-h3">Listings you pasted</h2>
        <p className="ws-hint">Copies of the same role from different checks or sources are grouped. Grouping is deterministic and can be split.</p>
        {groups.loading && !groups.data && <Loading what="listings" />}
        {groups.error && <ErrorNotice error={groups.error} what="listings" onRetry={() => void groups.reload()} />}
        {groups.data?.length === 0 && <Empty title="No listings yet">Paste listings from a source to see them here.</Empty>}
        <ul className="ws-index">
          {groups.data?.map((g) => {
            const v = obj(arr(g.variants)[0])
            const n = arr(g.variants).length
            return (
              <li key={str(g.id)}>
                <button type="button" className="ws-index-item ws-index-btn" aria-current={str(g.id) === selected ? "true" : undefined} onClick={() => setSelected(str(g.id))}>
                  <span className="ws-index-title">{str(v.title, "Untitled")}</span>
                  <span className="ws-index-meta">
                    {str(v.employer)} · <StatusTag status={str(g.status) === "closed" ? "disabled" : "enabled"} label={str(g.status)} /> · {n} cop{n === 1 ? "y" : "ies"}
                    {g.recheck_required === true && <StatusTag status="stale" label="recheck" />}
                    {arr(g.possible_duplicate_of).length > 0 && <StatusTag status="needs_clarification" label="possible duplicate" />}
                  </span>
                </button>
              </li>
            )
          })}
        </ul>
      </section>
      <div className="ws-split-detail">{selected && <GroupDetail key={selected} id={selected} onChanged={() => void groups.reload()} />}</div>
    </div>
  )
}

function closureText(closure: unknown): string {
  const items = (Array.isArray(closure) ? closure : [closure]).map(obj).filter((c) => Object.keys(c).length)
  if (items.length === 0) return "Closure basis not reported."
  return items
    .map((c) => {
      const basis = str(c.basis)
      const at = c.at ? ` on ${when(str(c.at))}` : ""
      if (basis === "user_marked_closed") return `You marked it closed${at}${str(c.note) ? ` — “${str(c.note)}”` : ""}.`
      if (basis === "source_explicit_signal") return `The source said it was closed${at}.`
      if (basis === "repeated_successful_checks_absent") return `Absent from ${String(c.successful_checks_absent ?? "several")} complete checks in a row${at}.`
      return `${label(basis) || "closed"}${at}.`
    })
    .join(" ")
}

function GroupDetail({ id, onChanged }: { id: string; onChanged: () => void }) {
  const group = useResource<Obj>(`${DISCOVERY}/groups/${encodeURIComponent(id)}`)
  const [split, setSplit] = useState<string[]>([])
  const [note, setNote] = useState("")
  const [error, setError] = useState<WsError | null>(null)
  const [busy, setBusy] = useState(false)
  const markGroupSaved = useUnsaved(split.length > 0 || !!note)

  if (group.loading && !group.data) return <Loading what="the listing" />
  if (group.error && !group.data) return <ErrorNotice error={group.error} what="this listing" onRetry={() => void group.reload()} />
  if (!group.data) return null
  const g = group.data
  const revision = Number(g.revision)
  const variants = arr(g.variants).map(obj)
  const closed = str(g.status) === "closed"

  async function act(path: string, body: Obj) {
    setBusy(true)
    setError(null)
    try {
      await ws.post(path, body, revision)
      markGroupSaved()
      setSplit([])
      setNote("")
      void group.reload()
      onChanged()
    } catch (err) {
      setError(toErr(err))
    } finally {
      setBusy(false)
    }
  }

  return (
    <article className="ws-detail" aria-labelledby="dg-title">
      <h2 id="dg-title" className="ws-h2">{str(variants[0]?.title, "Listing")} <span className="ws-min">· {str(variants[0]?.employer)}</span></h2>
      <p className="ws-meta"><span className="ws-mono">{str(g.id)}</span> · revision {revision} · first seen {when(str(g.first_seen_at))} · last checked {when(str(g.last_checked_at))}</p>
      <p className="ws-eyebrow">
        <StatusTag status={closed ? "disabled" : "enabled"} label={str(g.status)} /> {g.recheck_required === true && <StatusTag status="stale" label="not checked in 72 h — recheck before relying on it" />}
      </p>
      {closed && <Notice tone="info" title="Closed">{closureText(g.closure_basis)}</Notice>}
      {arr(g.possible_duplicate_of).length > 0 && (
        <Notice tone="warn" title="Possible duplicate kept separate">
          This listing matched more than one existing group, so it was not merged automatically: {arr(g.possible_duplicate_of).map((x) => shortId(String(x))).join(", ")}.
        </Notice>
      )}
      <h3 className="ws-h3">Copies ({variants.length})</h3>
      <ol className="ws-cands">
        {variants.map((v) => {
          const vid = str(v.raw_listing_id)
          const sal = obj(v.salary)
          const locs = arr(v.locations).map(obj)
          const remote = obj(v.remote)
          const notStated = <span className="ws-unknown">not stated</span>
          const copyStale = v.recheck_required === true
          return (
            <li key={vid} className="ws-cand">
              <div className="ws-cand-head">
                <p className="ws-h3">{str(v.title)}</p>
                <span className="ws-row">
                  <StatusTag status={str(v.state) === "closed" ? "disabled" : "enabled"} label={str(v.state)} />
                  <span className="ws-tag ws-tag--muted">joined by {label(str(v.merge_basis))}</span>
                  {!closed && variants.length > 1 && (
                    <label className="ws-check"><input type="checkbox" checked={split.includes(vid)} onChange={(e) => setSplit(e.target.checked ? [...split, vid] : split.filter((x) => x !== vid))} /> split out</label>
                  )}
                </span>
              </div>
              <dl className="ws-facts">
                <dt>Employer</dt><dd>{str(v.employer)}</dd>
                <dt>Requisition</dt><dd>{str(v.requisition_id) || notStated}</dd>
                <dt>Location</dt>
                <dd>{locs.length ? locs.map((l) => `${str(l.label)}${str(l.country) ? ` (${str(l.country)})` : ""}`).join("; ") : notStated} · {label(str(remote.mode, "unknown"))}{arr(remote.countries).length ? ` · remote in ${arr(remote.countries).join(", ")}` : ""}</dd>
                <dt>Type</dt><dd>{str(v.employment_type) ? label(str(v.employment_type)) : notStated}</dd>
                <dt>Sponsorship</dt><dd>{label(str(v.sponsorship, "unknown"))}</dd>
                <dt>Pay</dt><dd>{Object.keys(sal).length ? `${String(sal.min ?? "?")}–${String(sal.max ?? "?")} ${str(sal.currency) || "(currency not stated)"} per ${str(sal.pay_period) || "(period not stated)"}` : notStated}</dd>
                <dt>Posted</dt><dd>{str(v.posted_at) ? `${str(v.posted_at)} (${label(str(v.posted_at_basis))})` : notStated}</dd>
                <dt>Seen</dt><dd>version {String(v.version)} · first {when(str(v.first_seen_at))} · last {when(str(v.last_seen_at))} · missed complete checks {String(v.missed_successful_checks ?? 0)}</dd>
                <dt>Source</dt><dd className="ws-mono">{shortId(str(v.source_id))}</dd>
                <dt>Apply link</dt><dd>{str(v.apply_url) ? <a href={str(v.apply_url)} target="_blank" rel="noopener noreferrer nofollow">{str(v.apply_url)}</a> : <span className="ws-unknown">none recorded</span>}</dd>
              </dl>
              {str(v.state) === "closed" && <p className="ws-hint">{closureText(v.closure)}</p>}
              {!closed && str(v.state) === "open" && !copyStale && <a className="ws-btn ws-btn--ghost" href={href("opportunities", "evaluate", vid)}>Evaluate this pasted copy</a>}
              {!closed && str(v.state) === "open" && copyStale && <p className="ws-hint">This copy needs a source recheck before evaluation.</p>}
            </li>
          )
        })}
      </ol>
      {error && <Notice tone={error.isConflict ? "warn" : "error"} title={error.isConflict ? "Listing changed elsewhere — reload and retry" : "Not saved"}>{error.message} {error.isConflict && <Btn variant="quiet" onClick={() => void group.reload()}>Reload</Btn>}</Notice>}
      {!closed && variants.length > 1 && (
        <div className="ws-row">
          <Btn variant="quiet" disabled={busy || split.length === 0 || split.length >= variants.length} onClick={() => window.confirm(`Split ${split.length} cop${split.length === 1 ? "y" : "ies"} into separate listings? They will not be re-merged automatically.`) && void act(`${DISCOVERY}/groups/${encodeURIComponent(id)}/unmerge`, { raw_listing_ids: split })}>
            Split selected
          </Btn>
          {split.length >= variants.length && <span className="ws-hint">Leave at least one copy in this group.</span>}
        </div>
      )}
      {!closed && (
        <section className="ws-section" aria-labelledby="dg-close">
          <h3 id="dg-close" className="ws-h3">Mark closed</h3>
          <Field label="Note" hint="Optional — e.g. where you saw it closed.">{(i, d) => <input id={i} aria-describedby={d} className="ws-input" value={note} onChange={(e) => setNote(e.target.value)} />}</Field>
          <Btn variant="danger" disabled={busy} onClick={() => window.confirm("Mark this listing closed? It will be excluded from search results.") && void act(`${DISCOVERY}/groups/${encodeURIComponent(id)}/close`, note.trim() ? { note: note.trim() } : {})}>Mark closed</Btn>
        </section>
      )}
    </article>
  )
}
