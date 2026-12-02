import { useState } from "react"
import { useResource } from "@/hooks/useResource"
import { useUnsaved } from "@/hooks/useUnsaved"
import { href, navigate } from "@/hooks/useHashRoute"
import { arr, evidenceTitle, obj, reasonText, recordStatus, str, when, ws, WsError, type WsRecord } from "@/lib/workspace"
import { lensesFrom, lensLabel } from "@/lib/capabilities"
import { cleanRequirements, RequirementsEditor, type Requirement } from "@/components/workspace/RequirementsEditor"
import { asKind } from "@/lib/requirements"
import { FitPanel, type Proposal } from "@/components/workspace/FitPanel"
import { SourceView } from "@/components/workspace/SourceView"
import { Btn, Drawer, Empty, ErrorNotice, Field, Loading, Notice, PageHeader, RecordMeta, Segmented, StatusTag } from "@/components/workspace/ui"

type Opp = WsRecord<Record<string, unknown>>

export function OpportunitiesPage({ id, sub }: { id?: string; sub?: string }) {
  const list = useResource<Opp[]>("/opportunities")
  const [creating, setCreating] = useState(false)
  const evaluating = id === "evaluate" && !!sub
  const selected = !evaluating && id !== "evaluate" ? id : undefined
  return (
    <>
      <PageHeader
        eyebrow="Opportunities"
        title="Roles worth evaluating"
        lede="Paste a job link (or the job text), let AI pull out the requirements, confirm them, then start a tailored résumé."
        actions={!creating && !evaluating && (<><a className="ws-btn ws-btn--quiet" href={href("opportunities", "discovery")}>Discovery</a><Btn onClick={() => setCreating(true)}>Add a role</Btn></>)}
      />
      {creating && !evaluating && (
        <OpportunityForm
          onCancel={() => setCreating(false)}
          onCreated={(r) => {
            setCreating(false)
            void list.reload()
            navigate(href("opportunities", r.id))
          }}
        />
      )}
      {evaluating && (
        <EvaluateListing key={sub} rawId={sub!} onCreated={(r) => { void list.reload(); navigate(href("opportunities", r.id)) }} />
      )}
      {id === "evaluate" && !sub && <ErrorNotice error={new WsError("No pasted listing selected", 400, null)} what="listing" />}
      <div className="ws-split">
        <section className="ws-split-list" aria-labelledby="op-list">
          <h2 id="op-list" className="ws-h3">Shortlist</h2>
          {list.loading && !list.data && <Loading what="opportunities" />}
          {list.error && <ErrorNotice error={list.error} what="opportunities" onRetry={() => void list.reload()} />}
          {list.data?.length === 0 && <Empty title="No roles yet">Add a role by pasting its job description.</Empty>}
          <ul className="ws-index">
            {list.data?.map((r) => (
              <li key={r.id}>
                <a href={href("opportunities", r.id)} className="ws-index-item" aria-current={r.id === selected ? "true" : undefined}>
                  <span className="ws-index-title">{str(r.data.title, "Untitled role")}</span>
                  <span className="ws-index-meta">
                    {str(r.data.company)} · <StatusTag status={recordStatus(r.data)} />
                  </span>
                </a>
              </li>
            ))}
          </ul>
        </section>
        <div className="ws-split-detail">{selected && <OpportunityDetail key={selected} id={selected} onChanged={() => void list.reload()} />}</div>
      </div>
    </>
  )
}

interface ListingSnapshot {
  raw_listing_id: string
  source_id: string
  version: number
  sha256: string
  title: string
  employer: string
  apply_url: string | null
  raw: string
  last_checked_at: string
  status: string
  recheck_required: boolean
  evaluation_block: string | null
}

function EvaluateListing({ rawId, onCreated }: { rawId: string; onCreated: (r: Opp) => void }) {
  const listing = useResource<ListingSnapshot>(`/discovery/listings/${encodeURIComponent(rawId)}/evaluate`)
  if (listing.loading && !listing.data) return <Loading what="the selected listing" />
  if (listing.error && !listing.data) return <ErrorNotice error={listing.error} what="the selected listing" onRetry={() => void listing.reload()} />
  if (!listing.data) return null
  return <>
    {listing.error && <Notice tone="warn" title="Listing refresh failed">{listing.error.message} <Btn variant="quiet" onClick={() => void listing.reload()}>Retry</Btn></Notice>}
    <OpportunityForm key={`${listing.data.raw_listing_id}:${listing.data.version}:${listing.data.sha256}`} listing={listing.data} onCancel={() => navigate(href("opportunities", "discovery", "listings"))} onCreated={onCreated} />
  </>
}

function OpportunityForm({ onCancel, onCreated, listing }: { onCancel: () => void; onCreated: (r: Opp) => void; listing?: ListingSnapshot }) {
  const caps = useResource<Record<string, unknown>>("/capabilities")
  const lenses = lensesFrom(caps.data)
  const [title, setTitle] = useState(listing?.title ?? "")
  const [company, setCompany] = useState(listing?.employer ?? "")
  const [url, setUrl] = useState(listing?.apply_url ?? "")
  const [jd, setJd] = useState(listing?.raw ?? "")
  const [lens, setLens] = useState("")
  const [reqs, setReqs] = useState<Requirement[]>([])
  const [busy, setBusy] = useState(false)
  const [saved, setSaved] = useState(false)
  const [error, setError] = useState<WsError | null>(null)
  const dirty = !saved && (listing ? !!(lens || reqs.length) : !!(title || company || url || jd || reqs.length || lens))
  const markSaved = useUnsaved(dirty)
  const [reading, setReading] = useState<"" | "link" | "reqs">("")
  const [readNote, setReadNote] = useState<string | null>(null)

  async function readLink() {
    setReading("link"); setError(null); setReadNote(null)
    try {
      const out = await ws.post<Record<string, unknown>>("/opportunities/read-link", { url: url.trim() })
      setJd(str(out.jd)); if (!title.trim()) setTitle(str(out.title)); if (!company.trim()) setCompany(str(out.company))
      setReadNote(`Read ${str(out.jd).length.toLocaleString()} characters${out.truncated ? " (trimmed)" : ""}. Check the text below, then extract the requirements.`)
    } catch (err) { setError(err instanceof WsError ? err : new WsError(String(err), 0, null)) } finally { setReading("") }
  }

  async function extract() {
    setReading("reqs"); setError(null)
    try {
      const out = await ws.post<{ requirements: { text: string; kind?: string; quote: string | null }[] }>("/opportunities/extract-requirements", { jd })
      setReqs(out.requirements.map((r) => (r.quote ? { text: r.text, kind: asKind(r.kind), quote: r.quote } : { text: r.text, kind: asKind(r.kind) })))
    } catch (err) { setError(err instanceof WsError ? err : new WsError(String(err), 0, null)) } finally { setReading("") }
  }

  async function submit(e: React.FormEvent) {
    e.preventDefault()
    setBusy(true)
    setError(null)
    const body: Record<string, unknown> = { title: listing ? listing.title : title.trim(), company: listing ? listing.employer : company.trim(), jd, lens, requirements: cleanRequirements(reqs) }
    if (listing) {
      body.url = listing.apply_url
      body.discovery_raw_listing_id = listing.raw_listing_id
      body.discovery_version = listing.version
      body.discovery_sha256 = listing.sha256
    } else if (url.trim()) body.url = url.trim()
    try {
      const created = await ws.post<Opp>("/opportunities", body)
      markSaved()
      setSaved(true)
      onCreated(created)
    } catch (err) {
      setError(err instanceof WsError ? err : new WsError(String(err), 0, null))
    } finally {
      setBusy(false)
    }
  }

  return (
    <form className="ws-form ws-section" onSubmit={submit} aria-labelledby="op-new">
      <h2 id="op-new" className="ws-h2">{listing ? "Review pasted listing" : "New role"}</h2>
      {listing && <Notice tone={listing.evaluation_block ? "warn" : "info"} title="Supplied listing, not a confirmed JD">
        Version {listing.version} · last checked {when(listing.last_checked_at)}. The exact pasted text is shown below. Review it and choose a lens; saving creates an unconfirmed role only. If this is a snippet, stale, closed or needs edits, return to Discovery and paste a complete/current listing or add a role manually.
      </Notice>}
      {listing?.evaluation_block && <Notice tone="warn" title="Cannot save this pasted copy">{listing.evaluation_block}</Notice>}
      <div className="ws-grid-2">
        <Field label="Role title" required>{(i) => <input id={i} className="ws-input" value={title} onChange={(e) => setTitle(e.target.value)} readOnly={!!listing} required />}</Field>
        <Field label="Company" required>{(i) => <input id={i} className="ws-input" value={company} onChange={(e) => setCompany(e.target.value)} readOnly={!!listing} required />}</Field>
      </div>
      <Field label="Job link" hint="LinkedIn, Naukri, iimjobs or a careers page. Read once when you click; the text stays untrusted data.">
        {(i, d) => (
          <div className="ws-row">
            <input id={i} aria-describedby={d} className="ws-input" type="url" placeholder="https://…" value={url} onChange={(e) => setUrl(e.target.value)} readOnly={!!listing} />
            {!listing && <Btn variant="quiet" disabled={!url.trim().startsWith("https://") || !!reading} onClick={() => void readLink()}>{reading === "link" ? "Reading…" : "Read job"}</Btn>}
          </div>
        )}
      </Field>
      {readNote && <Notice tone="good" title="Job text loaded">{readNote}</Notice>}
      <Field label="Full job description" required hint="Paste the complete text; a snippet is not a full JD.">
        {(i, d) => <textarea id={i} aria-describedby={d} className="ws-input ws-textarea" rows={10} value={jd} onChange={(e) => setJd(e.target.value)} readOnly={!!listing} required />}
      </Field>
      <fieldset className="ws-fieldset">
        <legend className="ws-label">Role lens <span className="ws-req">required</span></legend>
        <Segmented label="Role lens" value={lens} onChange={setLens} options={lenses.map((l) => ({ value: l.id, label: l.label, disabled: !l.selectable, note: l.note }))} />
        <p className="ws-hint">The lens changes emphasis and questions, never your official title, dates or ownership.</p>
      </fieldset>
      <fieldset className="ws-fieldset">
        <legend className="ws-label">Requirements</legend>
        <Btn variant="quiet" disabled={!jd.trim() || !!reading} onClick={() => void extract()}>{reading === "reqs" ? "AI is reading…" : "✦ Extract requirements with AI"}</Btn>
        <RequirementsEditor jd={jd} value={reqs} onChange={setReqs} />
      </fieldset>
      {error && <Notice tone="error" title="Not saved — your entries are still here">{error.status === 403 ? `AI is off: ${error.message}. Switch it on in Settings → AI use.` : error.message}</Notice>}
      <div className="ws-row">
        <Btn type="submit" disabled={busy || !!listing?.evaluation_block || !title.trim() || !company.trim() || !jd.trim() || !lenses.some((l) => l.id === lens && l.selectable)}>
          {busy ? "Saving…" : "Save role (unconfirmed)"}
        </Btn>
        <Btn variant="ghost" onClick={() => { if (!dirty || window.confirm("Discard this role?")) { markSaved(); onCancel() } }}>Cancel</Btn>
      </div>
    </form>
  )
}

interface MatchDraft {
  fact_ids: string[]
  classification: string
  reason: string
  gap_type: string
}

const CLASSIFICATIONS = ["unknown", "direct", "partial", "adjacent", "none"]
const GAP_TYPES = [
  { value: "unknown", label: "unknown" },
  { value: "none", label: "no gap" },
  { value: "missing-evidence", label: "missing evidence" },
  { value: "wording", label: "wording" },
  { value: "conceptual-knowledge", label: "conceptual knowledge" },
  { value: "real-experience", label: "real experience" },
  { value: "constraint", label: "constraint" },
]

function OpportunityDetail({ id, onChanged }: { id: string; onChanged: () => void }) {
  const rec = useResource<Opp>(`/opportunities/${encodeURIComponent(id)}`)
  const evidence = useResource<WsRecord<Record<string, unknown>>[]>("/evidence")
  const summary = useResource<Record<string, unknown>>("/summary")
  const caps = useResource<Record<string, unknown>>("/capabilities")
  const [jdOpen, setJdOpen] = useState(false)
  const [reqDraft, setReqDraft] = useState<Requirement[] | null>(null)
  const [matchDraft, setMatchDraft] = useState<Record<number, MatchDraft> | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<WsError | null>(null)
  useUnsaved(reqDraft !== null || matchDraft !== null)

  if (rec.loading && !rec.data) return <Loading what="the role" />
  if (rec.error && !rec.data) return <ErrorNotice error={rec.error} what="this role" onRetry={() => void rec.reload()} />
  if (!rec.data) return null
  const r = rec.data
  const d = r.data
  const status = recordStatus(d)
  const jdObj = obj(d.jd)
  const jd = typeof d.jd === "string" ? d.jd : str(jdObj.text)
  const toReq = (q: Record<string, unknown>): Requirement => ({ text: str(q.text), kind: asKind(q.kind), quote: typeof q.quote === "string" ? q.quote : undefined })
  const confirmed = status === "confirmed" || status === "stale"
  const reqs = arr(confirmed ? d.requirements : d.proposed_requirements).map(obj).map(toReq)
  const matches = arr(d.matches).map(obj)
  // Owner decision O2 (UC-09 S1.3): unconfirmed facts may support a match only when the setting is on.
  const allowUnconfirmed = obj(caps.data?.features).unconfirmed_facts_in_fit === true
  const supportable = (evidence.data ?? []).filter((e) => allowUnconfirmed
    ? !["rejected", "revoked", "disputed"].includes(recordStatus(e.data)) : recordStatus(e.data) === "approved")
  const staleReasons = arr(d.issues).map(reasonText)
  const discoveryStale = arr(d.issues).some((issue) => str(obj(issue).code) === "discovery_listing_stale")
  const discoveryOrigin = obj(d.discovery_origin)
  const listingFields = obj(discoveryOrigin.fields_snapshot)
  const listedLocations = arr(listingFields.locations).map(obj)
  const listedRemote = obj(listingFields.remote)
  const listedSalary = obj(listingFields.salary)
  const proposalSet = obj(d.match_proposals)
  const proposals = str(proposalSet.confirmation_id) && str(proposalSet.confirmation_id) === str(obj(d.confirmation).confirmation_id)
    ? arr(proposalSet.items).map((p) => obj(p) as unknown as Proposal) : []
  const factName = (fid: string) => {
    const e = (evidence.data ?? []).find((x) => x.id === fid)
    return e ? `${evidenceTitle(e)}${recordStatus(e.data) === "approved" ? "" : " (not confirmed)"}` : fid
  }

  async function send(path: string, body: unknown, after: () => void) {
    setBusy(true)
    setError(null)
    try {
      const next = await ws.post<Opp>(path, body, r.revision)
      if (next && typeof next === "object" && "revision" in next) rec.replace(next)
      else await rec.reload()
      after()
      onChanged()
    } catch (err) {
      setError(err instanceof WsError ? err : new WsError(String(err), 0, null))
    } finally {
      setBusy(false)
    }
  }

  const draftFor = (i: number): MatchDraft => {
    if (matchDraft?.[i]) return matchDraft[i]
    const m = matches.find((x) => Number(x.requirement_index) === i)
    return m
      ? { fact_ids: arr(m.fact_ids).map(String), classification: str(m.classification, "unknown"), reason: str(m.reason), gap_type: str(m.gap_type) }
      : { fact_ids: [], classification: "unknown", reason: "", gap_type: "unknown" }
  }
  const setDraft = (i: number, patch: Partial<MatchDraft>) => setMatchDraft({ ...(matchDraft ?? {}), [i]: { ...draftFor(i), ...patch } })

  return (
    <article className="ws-detail" aria-labelledby="op-title">
      <p className="ws-eyebrow">
        <StatusTag status={status} /> {lensLabel(str(d.lens))}
      </p>
      <h2 id="op-title" className="ws-h2">{str(d.title, "Untitled role")}</h2>
      <p className="ws-sub">{str(d.company)}{str(d.url) && <> · <span className="ws-mono">{str(d.url)}</span> (not fetched)</>}</p>
      <RecordMeta record={r} />
      {(() => {
        // UC-01/UC-04: roles brought over from an earlier review or the proofcv tracker.
        const legacy = d.legacy && typeof d.legacy === "object" ? obj(d.legacy) : null
        if (!legacy) return null
        const history = arr(legacy.history).map(obj)
        return (
          <Notice tone="info" title={history.length ? "From your earlier tracker" : "Brought over from your earlier review"}>
            {history.length > 0 && (
              <ol className="ws-plain">
                {history.map((h, k) => <li key={k}>{when(str(h.ts))}: {str(h.status).replace(/_/g, " ")}{str(h.source) && <span className="ws-meta"> · {str(h.source)}</span>}</li>)}
              </ol>
            )}
            {str(legacy.applied_at) && <p>Marked applied on {str(legacy.applied_at)} in the earlier tracker. No application record exists here yet because no released résumé is linked.</p>}
            {!str(obj(d.jd).text).trim() && <p>No job description was saved. Paste it before confirming the requirements.</p>}
            {!str(d.lens) && <p>No role lens could be read from the title; choose one when you confirm.</p>}
          </Notice>
        )
      })()}
      {Object.keys(discoveryOrigin).length > 0 && <section className="ws-section" aria-labelledby="op-listing-snapshot">
        <h3 id="op-listing-snapshot" className="ws-h3">Saved Discovery listing snapshot</h3>
        <p className="ws-hint">These are the structured fields saved when you created this role from a pasted listing. They are not a live employer check; confirm current details before a new package.</p>
        <p className="ws-meta">Pasted copy <span className="ws-mono">{str(discoveryOrigin.raw_listing_id)}</span> · version {String(discoveryOrigin.version ?? "unknown")} · stored JD hash <span className="ws-mono">{str(discoveryOrigin.sha256)}</span>.</p>
        {Object.keys(listingFields).length > 0 && <dl className="ws-listing-snapshot">
          <dt>Locations</dt><dd>{listedLocations.length ? listedLocations.map((loc) => [str(loc.label), str(loc.country)].filter(Boolean).join(" · ")).join("; ") : "not stated"}</dd>
          <dt>Work arrangement</dt><dd>{str(listedRemote.mode, "unknown")}{arr(listedRemote.countries).length ? ` · remote scope: ${arr(listedRemote.countries).join(", ")}` : ""}</dd>
          <dt>Employment and sponsorship</dt><dd>{str(listingFields.employment_type, "not stated")} · sponsorship {str(listingFields.sponsorship, "unknown")}</dd>
          <dt>Requisition, level and industry</dt><dd>{str(listingFields.requisition_id, "not stated")} · {str(listingFields.seniority, "not stated")} · {str(listingFields.industry, "not stated")}</dd>
          <dt>Pay</dt><dd>{Object.keys(listedSalary).length ? `${str(listedSalary.currency, "currency unknown")} ${str(listedSalary.min, "?")}–${str(listedSalary.max, "?")} per ${str(listedSalary.pay_period, "period unknown")}` : "not stated"}</dd>
          <dt>Posted</dt><dd>{str(listingFields.posted_at, "not stated")}{str(listingFields.posted_at_basis) && ` · ${str(listingFields.posted_at_basis) === "source_field" ? "shown on the listing" : "my own note"}`}</dd>
          <dt>Updated</dt><dd>{str(listingFields.updated_at, "not stated")}{str(listingFields.updated_at_basis) && ` · ${str(listingFields.updated_at_basis) === "source_field" ? "shown on the listing" : "my own note"}`}</dd>
        </dl>}
        {Object.keys(listingFields).length === 0 && <p className="ws-hint">This older role has no structured-field snapshot. Review its pasted listing before using it.</p>}
      </section>}
      <div className="ws-row">
        <Btn variant="quiet" onClick={() => setJdOpen(true)} disabled={!jd}>Open job description</Btn>
        {status === "confirmed" && <a className="ws-btn ws-btn--primary" href={href("resumes", "new", r.id)}>Create résumé draft</a>}
      </div>
      {staleReasons.length > 0 && (
        <Notice tone="warn" title="Role dependencies are stale">
          {staleReasons.length ? staleReasons.join("; ") : "A linked listing or evidence source changed. Review the role and its sources again."}
        </Notice>
      )}
      {error && (
        <Notice tone="error" title={error.isConflict ? "This role changed elsewhere — your edits are kept" : "Not saved"}>
          {error.message} {error.isConflict && <Btn variant="quiet" onClick={() => void rec.reload()}>Load latest revision</Btn>}
        </Notice>
      )}

      {!confirmed && (
        <section aria-labelledby="op-confirm" className="ws-section">
          <h3 id="op-confirm" className="ws-h3">Confirm requirements</h3>
          <p className="ws-hint">These were entered by you and are not yet confirmed. Edit, reorder or remove them, then confirm to create the matchable snapshot.</p>
          <Btn variant="quiet" disabled={busy || !jd} onClick={async () => {
            setBusy(true); setError(null)
            try {
              const out = await ws.post<{ requirements: { text: string; kind?: string; quote: string | null }[] }>("/opportunities/extract-requirements", { jd })
              setReqDraft(out.requirements.map((x) => (x.quote ? { text: x.text, kind: asKind(x.kind), quote: x.quote } : { text: x.text, kind: asKind(x.kind) })))
            } catch (err) { setError(err instanceof WsError ? err : new WsError(String(err), 0, null)) } finally { setBusy(false) }
          }}>✦ Extract requirements with AI</Btn>
          <RequirementsEditor jd={jd} value={reqDraft ?? reqs} onChange={setReqDraft} />
          <div className="ws-row">
            <Btn disabled={busy || staleReasons.length > 0 || cleanRequirements(reqDraft ?? reqs).length === 0} onClick={() => void send(`/opportunities/${encodeURIComponent(id)}/confirm`, { requirements: cleanRequirements(reqDraft ?? reqs) }, () => setReqDraft(null))}>
              Confirm {cleanRequirements(reqDraft ?? reqs).length} requirements
            </Btn>
            {reqDraft && <Btn variant="ghost" onClick={() => setReqDraft(null)}>Discard edits</Btn>}
          </div>
        </section>
      )}

      {confirmed && (
        <FitPanel key={r.revision} id={id} opportunity={r} aiEnabled={str(summary.data?.ai) === "enabled"} onOpportunity={(next) => { rec.replace(next); onChanged() }} />
      )}

      {confirmed && (
        <section aria-labelledby="op-matrix" className="ws-section">
          <h3 id="op-matrix" className="ws-h3">Requirement and evidence matrix</h3>
          {evidence.error && <ErrorNotice error={evidence.error} what="evidence" />}
          {evidence.data && supportable.length === 0 && (
            <Notice tone="info" title={allowUnconfirmed ? "No usable evidence" : "No approved evidence"}>
              {allowUnconfirmed
                ? "Any fact you have not rejected, revoked or disputed can support a requirement; unconfirmed ones are labelled. "
                : "Only evidence you have approved can support a requirement (the setting for unconfirmed facts is off). "}
              <a href={href("evidence")}>Review evidence</a>. You can still record gaps below.
            </Notice>
          )}
          <ol className="ws-matrix">
            {reqs.map((q, i) => {
              const m = draftFor(i)
              return (
                <li key={i} className="ws-matrix-row">
                  <div className="ws-matrix-req">
                    <p className="ws-req-text">{q.text}</p>
                    {q.quote && <blockquote className="ws-quote">{q.quote}</blockquote>}
                    {(() => {
                      const p = proposals.find((x) => Number(x.requirement_index) === i)
                      if (!p) return null
                      const candidates = arr(p.candidate_fact_ids).map(String)
                      return (
                        <div className="ws-fit-proposal">
                          <p className="ws-meta">Suggested: {str(p.classification)} — {str(p.reason)}</p>
                          {candidates.length > 0 && <fieldset className="ws-fieldset">
                            <legend className="ws-label">Facts that may support it</legend>
                            {candidates.map((fid) => {
                              const usable = supportable.some((e) => e.id === fid)
                              return (
                                <label key={fid} className="ws-check">
                                  <input type="checkbox" disabled={!usable} checked={m.fact_ids.includes(fid)}
                                    onChange={(ev) => setDraft(i, { fact_ids: ev.target.checked ? [...m.fact_ids, fid] : m.fact_ids.filter((x) => x !== fid) })} />
                                  {factName(fid)}{!usable && " — confirm it first to use it here"}
                                </label>
                              )
                            })}
                          </fieldset>}
                        </div>
                      )
                    })()}
                  </div>
                  <div className="ws-matrix-ev">
                    <fieldset className="ws-fieldset">
                      <legend className="ws-label">Supporting evidence</legend>
                      {supportable.length === 0 && <p className="ws-unknown">none available</p>}
                      {supportable.map((e) => (
                        <label key={e.id} className="ws-check">
                          <input
                            type="checkbox"
                            checked={m.fact_ids.includes(e.id)}
                            onChange={(ev) => setDraft(i, { fact_ids: ev.target.checked ? [...m.fact_ids, e.id] : m.fact_ids.filter((x) => x !== e.id) })}
                          />
                          {evidenceTitle(e)} <span className="ws-mono">r{e.revision}</span>
                        </label>
                      ))}
                    </fieldset>
                    <div className="ws-grid-2">
                      <Field label="Classification">
                        {(fid) => (
                          <select id={fid} className="ws-input" value={m.classification} onChange={(ev) => setDraft(i, { classification: ev.target.value })}>
                            {CLASSIFICATIONS.map((c) => <option key={c} value={c}>{c}</option>)}
                          </select>
                        )}
                      </Field>
                      <Field label="Gap type">
                        {(fid) => (
                          <select id={fid} className="ws-input" value={m.gap_type} onChange={(ev) => setDraft(i, { gap_type: ev.target.value })}>
                            {GAP_TYPES.map((g) => <option key={g.value} value={g.value}>{g.label}</option>)}
                          </select>
                        )}
                      </Field>
                    </div>
                    <Field label="Reason" hint="Required to save this row; rows without a reason are left out.">{(fid, dsc) => <textarea id={fid} aria-describedby={dsc} className="ws-input" rows={2} value={m.reason} onChange={(ev) => setDraft(i, { reason: ev.target.value })} />}</Field>
                  </div>
                </li>
              )
            })}
          </ol>
          <div className="ws-row">
            <Btn
              disabled={busy || matchDraft === null || discoveryStale}
              onClick={() =>
                void send(
                  `/opportunities/${encodeURIComponent(id)}/matches`,
                  { matches: reqs.map((_, i) => ({ requirement_index: i, ...draftFor(i), reason: draftFor(i).reason.trim() })).filter((m) => m.reason) },
                  () => setMatchDraft(null),
                )
              }
            >
              Save matches
            </Btn>
            {matchDraft && <Btn variant="ghost" onClick={() => setMatchDraft(null)}>Discard changes</Btn>}
            <span className="ws-hint">{matchDraft ? "Unsaved changes" : matches.length ? `${matches.length} saved` : "No matches saved"}</span>
          </div>
        </section>
      )}
      <Drawer open={jdOpen} title="Job description" onClose={() => setJdOpen(false)}>
        <SourceView text={jd} expectedHash={str(jdObj.sha256) || undefined} label={`${str(d.title)} — ${str(d.company)}`} />
      </Drawer>
    </article>
  )
}
