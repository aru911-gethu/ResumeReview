import { useState } from "react"
import { useResource } from "@/hooks/useResource"
import { useUnsaved } from "@/hooks/useUnsaved"
import { filterEvidence } from "@/lib/evidence-search"
import { href, navigate } from "@/hooks/useHashRoute"
import { arr, evidenceTitle, obj, recordStatus, str, when, ws, WsError, type WsRecord } from "@/lib/workspace"
import { SkillPicker, skillName } from "@/components/workspace/SkillPicker"
import { SourceView } from "@/components/workspace/SourceView"
import { Btn, Drawer, Empty, ErrorNotice, Field, Loading, Notice, PageHeader, RecordMeta, Segmented, StatusTag } from "@/components/workspace/ui"

type Evidence = WsRecord<Record<string, unknown>>

export function sourceHash(data: Record<string, unknown>): string | undefined {
  return str(obj(data.source).sha256) || str(data.source_sha256) || str(data.sha256) || undefined
}

export function CareerEvidencePage({ id }: { id?: string }) {
  const list = useResource<Evidence[]>("/evidence")
  const skills = useResource<WsRecord[]>("/skills")
  const [creating, setCreating] = useState(false)
  const [query, setQuery] = useState("")
  const [statusFilter, setStatusFilter] = useState("")
  const filtered = filterEvidence(list.data ?? [], query, statusFilter, skills.data ?? [])

  return (
    <>
      <PageHeader
        eyebrow="Career Evidence"
        title="What you actually did"
        lede="Each entry keeps your original text as an immutable source. Facts stay private and unapproved until you decide; approval records your assertion, not independent verification."
        actions={!creating && <Btn onClick={() => setCreating(true)}>Add evidence</Btn>}
      />
      {creating && (
        <EvidenceForm
          onCancel={() => setCreating(false)}
          onCreated={(r) => {
            setCreating(false)
            void list.reload()
            navigate(href("evidence", r.id))
          }}
        />
      )}
      <div className="ws-split">
        <section aria-labelledby="ev-list" className="ws-split-list">
          <h2 id="ev-list" className="ws-h3">Entries</h2>
          {list.loading && !list.data && <Loading what="evidence" />}
          {list.error && <ErrorNotice error={list.error} what="evidence" onRetry={() => void list.reload()} />}
          {list.data && list.data.length === 0 && (
            <Empty title="No evidence yet">Add a work note, project summary or résumé excerpt in your own words.</Empty>
          )}
          {list.data && list.data.length > 0 && <div className="ws-form">
            <Field label="Search evidence">{(fid) => <input id={fid} className="ws-input" type="search" value={query} onChange={(e) => setQuery(e.target.value)} />}</Field>
            <Field label="Status">{(fid) => <select id={fid} className="ws-input" value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}><option value="">All statuses</option>{["staged", "needs_clarification", "disputed", "approved", "rejected", "revoked"].map((status) => <option key={status} value={status}>{status.replace(/_/g, " ")}</option>)}</select>}</Field>
            <p className="ws-hint" role="status">{filtered.length} of {list.data.length} entries</p>
          </div>}
          <ul className="ws-index">
            {filtered.map((r) => (
              <li key={r.id}>
                <a href={href("evidence", r.id)} className="ws-index-item" aria-current={r.id === id ? "true" : undefined}>
                  <span className="ws-index-title">{evidenceTitle(r)}</span>
                  {(() => {
                    // Several facts can share one work title (e.g. eight bullets from the same employer), so show the start of each.
                    const text = str(obj(r.data.source).text).replace(/\s+/g, " ").trim()
                    return text ? <span className="ws-hint">{text.length > 90 ? `${text.slice(0, 87)}…` : text}</span> : null
                  })()}
                  <span className="ws-index-meta">
                    <StatusTag status={recordStatus(r.data)} /> {str(r.data.publication, "private")}
                    {r.data.legacy ? " · from earlier profile" : ""}
                  </span>
                </a>
              </li>
            ))}
          </ul>
          {list.data && list.data.length > 0 && filtered.length === 0 && <p className="ws-hint">No entries match these filters.</p>}
        </section>
        <div className="ws-split-detail">
          {id ? <EvidenceDetail key={id} id={id} onChanged={() => void list.reload()} /> : list.data && list.data.length > 0 && <p className="ws-hint">Choose an entry to review its source and decide on it.</p>}
        </div>
      </div>
    </>
  )
}

const EMPTY_FORM = {
  title: "",
  text: "",
  official_title: "",
  period: "",
  contribution: "",
  mechanism: "",
  outcome: "",
  metric_context: "",
  public_wording: "",
  publication: "private" as "private" | "public",
}

function EvidenceForm({ onCancel, onCreated }: { onCancel: () => void; onCreated: (r: Evidence) => void }) {
  const [f, setF] = useState(EMPTY_FORM)
  const [skillIds, setSkillIds] = useState<string[]>([])
  const skills = useResource<WsRecord[]>("/skills")
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<WsError | null>(null)
  const dirty = JSON.stringify(f) !== JSON.stringify(EMPTY_FORM) || skillIds.length > 0
  useUnsaved(dirty)
  const set = (k: keyof typeof EMPTY_FORM) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value })

  async function submit(e: React.FormEvent) {
    e.preventDefault()
    setBusy(true)
    setError(null)
    const body: Record<string, unknown> = {
      title: f.title.trim(),
      text: f.text,
      publication: f.publication,
      skill_ids: skillIds,
    }
    for (const k of ["official_title", "period", "contribution", "mechanism", "outcome", "metric_context", "public_wording"] as const) {
      if (f[k].trim()) body[k] = f[k].trim()
    }
    try {
      const r = await ws.post<Evidence>("/evidence", body)
      setF(EMPTY_FORM)
      setSkillIds([])
      onCreated(r)
    } catch (err) {
      setError(err instanceof WsError ? err : new WsError(String(err), 0, null))
    } finally {
      setBusy(false)
    }
  }

  return (
    <form className="ws-form ws-section" onSubmit={submit} aria-labelledby="ev-new">
      <h2 id="ev-new" className="ws-h2">New evidence</h2>
      <p className="ws-hint">Write only what is true. Nothing here is suggested or generated.</p>
      <Field label="Title" required>{(id) => <input id={id} className="ws-input" value={f.title} onChange={set("title")} required />}</Field>
      <Field label="Source text" required hint="Kept exactly as entered and stored as an immutable source.">
        {(id, d) => <textarea id={id} aria-describedby={d} className="ws-input ws-textarea" rows={8} value={f.text} onChange={set("text")} required />}
      </Field>
      <div className="ws-grid-2">
        <Field label="Official title" hint="Your employer title, unchanged by any target lens.">{(id, d) => <input id={id} aria-describedby={d} className="ws-input" value={f.official_title} onChange={set("official_title")} />}</Field>
        <Field label="Period">{(id) => <input id={id} className="ws-input" value={f.period} onChange={set("period")} />}</Field>
      </div>
      <Field label="Your contribution" hint="Led, built, co-led, supported — and with whom.">{(id, d) => <textarea id={id} aria-describedby={d} className="ws-input" rows={2} value={f.contribution} onChange={set("contribution")} />}</Field>
      <Field label="Technical mechanism">{(id) => <textarea id={id} className="ws-input" rows={2} value={f.mechanism} onChange={set("mechanism")} />}</Field>
      <div className="ws-grid-2">
        <Field label="Outcome">{(id) => <textarea id={id} className="ws-input" rows={2} value={f.outcome} onChange={set("outcome")} />}</Field>
        <Field label="Metric context" hint="Baseline, period, denominator and your share.">{(id, d) => <textarea id={id} aria-describedby={d} className="ws-input" rows={2} value={f.metric_context} onChange={set("metric_context")} />}</Field>
      </div>
      <Field label="Proposed public wording" hint="Released only after you explicitly approve it.">{(id, d) => <textarea id={id} aria-describedby={d} className="ws-input" rows={2} value={f.public_wording} onChange={set("public_wording")} />}</Field>
      <Field label="Skills">{(id, d) => <SkillPicker id={id} describedBy={d} skills={skills.data ?? []} value={skillIds} onChange={setSkillIds} onAdded={() => void skills.reload()} />}</Field>
      <fieldset className="ws-fieldset">
        <legend className="ws-label">Publication</legend>
        <Segmented
          label="Publication"
          value={f.publication}
          onChange={(v) => setF({ ...f, publication: v })}
          options={[
            { value: "private", label: "Private" },
            { value: "public", label: "Public" },
          ]}
        />
      </fieldset>
      {error && (
        <Notice tone="error" title="Not saved — your text is still here">
          {error.message}
          {error.status ? ` (HTTP ${error.status})` : ""}
        </Notice>
      )}
      <div className="ws-row">
        <Btn type="submit" disabled={busy || !f.title.trim() || !f.text.trim()}>{busy ? "Saving…" : "Save as staged evidence"}</Btn>
        <Btn variant="ghost" onClick={() => (!dirty || window.confirm("Discard this draft?")) && onCancel()}>Cancel</Btn>
      </div>
    </form>
  )
}

const DECISIONS = [
  { value: "approve", label: "Approve as my assertion" },
  { value: "reject", label: "Reject" },
  { value: "dispute", label: "Dispute" },
  { value: "revoke", label: "Revoke approval" },
] as const

// Mirrors the server's allowed transitions so only meaningful actions are offered.
const ALLOWED: Record<string, string[]> = {
  staged: ["approve", "reject", "dispute"],
  needs_clarification: ["approve", "reject", "dispute"],
  disputed: ["approve", "reject", "revoke"],
  approved: ["revoke", "dispute"],
  rejected: [],
  revoked: [],
}

// UC-09 S1.8: where a fact is used, read from GET /evidence/{id}/uses (read-only). Shown before the decision buttons.
function FactUses({ id, revision }: { id: string; revision: number }) {
  const uses = useResource<Record<string, unknown>>(`/evidence/${encodeURIComponent(id)}/uses?r=${revision}`)
  if (!uses.data) return uses.error ? <ErrorNotice error={uses.error} what="where this fact is used" /> : null
  const u = uses.data
  const matches = arr(u.matches).map(obj)
  const lines = arr(u.lines).map(obj)
  const releases = arr(u.releases).map(obj)
  const apps = arr(u.applications).map(obj)
  const sent = arr(u.sent_to_ai).map(obj)
  const nothing = !matches.length && !lines.length && !releases.length && !apps.length && !sent.length
  return (
    <section className="ws-section" aria-labelledby="ev-uses">
      <h3 id="ev-uses" className="ws-h3">Where this is used</h3>
      {nothing && <p className="ws-hint">Not used by any role, draft or PDF yet.</p>}
      {releases.length > 0 && <Notice tone="warn" title="Approved PDFs rely on this">Rejecting this marks {releases.length} approved PDF{releases.length === 1 ? "" : "s"} as needing review.</Notice>}
      <ul className="ws-plain">
        {matches.map((m, i) => <li key={`m${i}`}>Fit for <a href={href("opportunities", str(m.opportunity_id), "fit")}>{str(m.title, "a role")}</a>, requirement {Number(m.requirement_index) + 1}{str(m.problem) && ` — ${str(m.problem)}`}</li>)}
        {lines.map((l, i) => <li key={`l${i}`}>{l.changed ? "Changed line" : "Line"} in <a href={href("resumes", str(l.resume_id))}>{str(l.title, "a draft")}</a></li>)}
        {releases.map((r, i) => <li key={`r${i}`}>Approved PDF of {when(str(r.released_at))}{str(r.status_at_release) !== "approved" && ` (was ${str(r.status_at_release)} then)`}</li>)}
        {apps.map((a, i) => <li key={`a${i}`}>Application, {str(a.stage)}</li>)}
        {sent.length > 0 && <li>Sent to AI in {sent.length} run{sent.length === 1 ? "" : "s"}</li>}
      </ul>
    </section>
  )
}

function EvidenceDetail({ id, onChanged }: { id: string; onChanged: () => void }) {
  const rec = useResource<Evidence>(`/evidence/${encodeURIComponent(id)}`)
  const policy = useResource<{ excluded_fact_ids: string[] }>("/ai/fact-policy")
  const skills = useResource<WsRecord[]>("/skills")
  const [sourceOpen, setSourceOpen] = useState(false)
  const [wording, setWording] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<WsError | null>(null)
  const fact = obj(rec.data?.data.fact)
  useUnsaved(wording !== null && wording !== str(fact.proposed_public_wording))

  if (rec.loading && !rec.data) return <Loading what="evidence" />
  if (rec.error && !rec.data) return <ErrorNotice error={rec.error} what="this evidence" onRetry={() => void rec.reload()} />
  if (!rec.data) return null
  const r = rec.data
  const d = r.data
  const status = recordStatus(d)
  const text = str(obj(d.source).text) || str(d.text)
  const history = arr(d.decisions).map(obj)
  const publicWording = wording ?? str(fact.proposed_public_wording)
  const allowed = ALLOWED[status] ?? DECISIONS.map((x) => x.value)
  const conflicts = arr(d.conflicts_at_import).map(String)

  const excluded = arr(policy.data?.excluded_fact_ids).map(String).includes(id)

  async function setExcluded(next: boolean) {
    setBusy(true)
    setError(null)
    try {
      // An idempotent set of one ID: no revision needed, and the fact itself is not changed.
      await ws.put(`/ai/fact-policy/${encodeURIComponent(id)}`, { excluded: next })
      await policy.reload()
    } catch (err) {
      setError(err instanceof WsError ? err : new WsError(String(err), 0, null))
    } finally {
      setBusy(false)
    }
  }

  async function decide(decision: string) {
    if (decision === "approve" && !window.confirm("Approve this entry as your own assertion? It is not independently verified.")) return
    setBusy(true)
    setError(null)
    try {
      const body: Record<string, unknown> = { decision }
      if (decision === "approve" && publicWording.trim()) body.public_wording = publicWording.trim()
      const next = await ws.post<Evidence>(`/evidence/${encodeURIComponent(id)}/decision`, body, r.revision)
      if (next && typeof next === "object" && "revision" in next) rec.replace(next)
      else await rec.reload()
      setWording(null)
      onChanged()
    } catch (err) {
      setError(err instanceof WsError ? err : new WsError(String(err), 0, null))
    } finally {
      setBusy(false)
    }
  }

  const rows: [string, string][] = [
    ["Official title", str(fact.official_title)],
    ["Period", str(fact.period)],
    ["Contribution", str(fact.contribution)],
    ["Technical mechanism", str(fact.mechanism)],
    ["Outcome", str(fact.outcome)],
    ["Metric context", str(fact.metric_context)],
    ["Skills", arr(fact.skill_ids).map((v) => skillName(skills.data, String(v))).join(", ")],
    ["Approved public wording", d.public_wording_approved === true ? str(d.approved_public_wording) : ""],
  ]

  return (
    <article className="ws-detail" aria-labelledby="ev-title">
      <p className="ws-eyebrow">
        <StatusTag status={status} /> <StatusTag status={str(d.publication, "private")} />
      </p>
      <h2 id="ev-title" className="ws-h2">{evidenceTitle(r)}</h2>
      <RecordMeta record={r} />
      {status === "staged" && <Notice tone="info" title="Staged">Not confirmed yet. It can already support a line you change, and is listed on the release screen as unconfirmed. It can be sent to AI unless you exclude it below.</Notice>}
      {status === "approved" && <Notice tone="good" title="Approved by you">This is your assertion. It has not been independently verified.</Notice>}
      {(status === "revoked" || status === "disputed") && <Notice tone="warn" title={`Evidence ${status}`}>Outputs that relied on it should be treated as stale.</Notice>}
      <div className="ws-row">
        {policy.error ? <ErrorNotice error={policy.error} what="whether this fact may be sent to AI" /> : policy.loading && !policy.data ? <StatusTag status="unknown" label="checking…" /> : <StatusTag status={excluded ? "blocked" : "validated"} label={excluded ? "never sent to AI" : "may be sent to AI"} />}
        <label className="ws-check">
          <input type="checkbox" checked={excluded} disabled={busy || policy.loading || Boolean(policy.error)}
            onChange={(e) => void setExcluded(e.target.checked)} /> Never send this fact to AI
        </label>
      </div>
      <dl className="ws-facts">
        {rows.map(([k, v]) => (
          <div key={k}>
            <dt>{k}</dt>
            <dd>{v || <span className="ws-unknown">not provided</span>}</dd>
          </div>
        ))}
      </dl>
      {conflicts.length > 0 && (
        <Notice tone="warn" title="Possible conflicts with other evidence at import">
          <ul className="ws-plain">{conflicts.map((c, i) => <li key={i}>{c}</li>)}</ul>
        </Notice>
      )}
      <div className="ws-row">
        <Btn variant="quiet" onClick={() => setSourceOpen(true)} disabled={!text}>
          Open source
        </Btn>
      </div>
      <FactUses id={id} revision={r.revision} />
      <section className="ws-decide" aria-labelledby="ev-decide">
        <h3 id="ev-decide" className="ws-h3">Decision</h3>
        {allowed.length === 0 && <p className="ws-hint">No further decisions are possible on {status} evidence. Add a new entry if the facts changed.</p>}
        {allowed.includes("approve") && (
          <Field label="Public wording to approve" hint="Leave blank to approve without releasing public wording.">
            {(fid, dsc) => <textarea id={fid} aria-describedby={dsc} className="ws-input" rows={3} value={publicWording} onChange={(e) => setWording(e.target.value)} />}
          </Field>
        )}
        <div className="ws-row">
          {DECISIONS.filter((dc) => allowed.includes(dc.value)).map((dc) => (
            <Btn key={dc.value} variant={dc.value === "approve" ? "primary" : dc.value === "revoke" ? "danger" : "quiet"} disabled={busy} onClick={() => void decide(dc.value)}>
              {dc.label}
            </Btn>
          ))}
        </div>
        {error && (
          <Notice tone="error" title={error.isConflict ? "This entry changed elsewhere" : "Decision not recorded"}>
            {error.message}
            {error.isConflict && (
              <p>
                Your wording is kept. <Btn variant="quiet" onClick={() => void rec.reload()}>Load latest revision</Btn>
              </p>
            )}
          </Notice>
        )}
      </section>
      {history.length > 0 && (
        <section aria-labelledby="ev-hist">
          <h3 id="ev-hist" className="ws-h3">Decision history</h3>
          <ol className="ws-timeline">
            {history.map((h, i) => (
              <li key={i}>
                <StatusTag status={str(h.decision, "event")} /> {when(str(h.at) || str(h.created_at))}{str(h.public_wording) && ` — public wording: “${str(h.public_wording)}”`}
              </li>
            ))}
          </ol>
        </section>
      )}
      <Drawer open={sourceOpen} title="Evidence source" onClose={() => setSourceOpen(false)}>
        <SourceView text={text} expectedHash={sourceHash(d)} label={evidenceTitle(r)} />
      </Drawer>
    </article>
  )
}
