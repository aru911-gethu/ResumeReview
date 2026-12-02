import { useState } from "react"
import { useResource } from "@/hooks/useResource"
import { useUnsaved } from "@/hooks/useUnsaved"
import { href } from "@/hooks/useHashRoute"
import {
  APPLICATION_STAGES,
  applicationCreateBody,
  applicationPatchBody,
  applicationResumeId,
  arr,
  candidatePdfUrl,
  obj,
  reasonText,
  releasedDownloadUrl,
  str,
  when,
  ws,
  WsError,
  type ApplicationStage,
  type WsRecord,
} from "@/lib/workspace"
import { rendererFrom } from "@/lib/capabilities"
import { Btn, Empty, ErrorNotice, Field, Loading, Notice, PageHeader, RecordMeta, StatusTag } from "@/components/workspace/ui"

type Rec = WsRecord<Record<string, unknown>>

function checkDetail(value: unknown): string {
  if (Array.isArray(value)) return value.map((item) => str(item)).filter(Boolean).join(", ")
  return str(value).replace(/_/g, " ")
}

const CHECK_LABELS: Record<string, string> = {
  max_pages: "Page limit:",
  font_licence: "Font licence:",
  min_font_px: "Smallest font in print layout (px):",
  overflow: "Horizontal overflow in print layout",
  hidden: "Hidden text in print layout",
}

function checkLabel(name: string) {
  return CHECK_LABELS[name] ?? name.replace(/_/g, " ")
}

function blockedText(e: WsError) {
  if (e.status === 503 && e.message.includes("renderer_unavailable")) return "Renderer unavailable. No candidate PDF was created."
  return `${e.message}${e.status ? ` (HTTP ${e.status})` : ""}`
}

export function ResumePreview({ id }: { id: string }) {
  const rec = useResource<Rec>(`/resumes/${encodeURIComponent(id)}`)
  const caps = useResource<Record<string, unknown>>("/capabilities")
  const facts = useResource<Rec[]>("/evidence")
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<WsError | null>(null)
  const [inspecting, setInspecting] = useState<{ id: string; sha: string; revision: number } | null>(null)
  const [inspected, setInspected] = useState(false)

  if (rec.loading && !rec.data) return <Loading what="the draft" />
  if (rec.error && !rec.data) return <ErrorNotice error={rec.error} what="this draft" onRetry={() => void rec.reload()} />
  if (!rec.data) return null
  const r = rec.data
  const d = r.data
  const renderer = rendererFrom(caps.data)
  const candidates = arr(d.candidates).map(obj)
  const release = obj(d.release)
  const releasedId = str(release.candidate_id)
  const releases = arr(d.releases).map(obj)
  const gate = obj(d.gate)
  const gateReasons = arr(gate.reasons).map(reasonText)
  // The server mirrors gate reasons into issues; show any extra issue only once.
  const issues = arr(d.issues).map(reasonText).filter((x) => !gateReasons.includes(x))
  const canRender = gate.ready === true && renderer.available && !rec.loading && !rec.error && !caps.loading && !caps.error
  const releaseBlockers = arr(d.release_blockers).map(obj)
  const unconfirmedIds = arr(gate.unconfirmed_fact_ids).map((x) => str(x)).filter(Boolean)
  const canApprove = gate.ready === true && releaseBlockers.length === 0 && !rec.loading && !rec.error

  async function act(path: string, body: unknown, confirmText?: string) {
    if (confirmText && !window.confirm(confirmText)) return
    setBusy(true)
    setError(null)
    setInspected(false)
    try {
      await ws.post(path, body, r.revision)
      await Promise.all([rec.reload(), caps.reload()])
    } catch (err) {
      setError(err instanceof WsError ? err : new WsError(String(err), 0, null))
      await Promise.all([rec.reload(), caps.reload()])
    } finally {
      setBusy(false)
    }
  }

  return (
    <>
      <PageHeader
        eyebrow="Resume Studio · preview and release"
        title={str(d.title, "Untitled draft")}
        lede="Approving freezes the exact inspected candidate. Editing afterwards creates new work; the released document never changes."
        actions={<>
          <a className="ws-btn ws-btn--ghost" href={href("opportunities", str(obj(d.opportunity).id))}>Back to the job</a>
          <a className="ws-btn ws-btn--ghost" href={href("resumes", r.id)}>Back to compare</a>
        </>}
      />
      <RecordMeta record={r} />

      <section className="ws-section" aria-labelledby="rd-check">
        <h2 id="rd-check" className="ws-h2">Readiness</h2>
        <ul className="ws-health">
          <li>
            <StatusTag status={gate.ready === true ? "validated" : gate.ready === false ? "blocked" : "not reported"} label={gate.ready === true ? "ready" : gate.ready === false ? "blocked" : "not reported"} />
            Release gate
          </li>
          <li>
            <StatusTag status={caps.loading ? "checking" : renderer.available && !caps.error ? "validated" : "unavailable"}
              label={caps.loading ? "checking" : renderer.available && !caps.error ? "available" : "unavailable"} />
            PDF renderer{caps.error ? ": status check failed" : !caps.loading && !renderer.available ? `: ${renderer.reason}` : ""}
          </li>
        </ul>
        <Btn variant="ghost" disabled={caps.loading || rec.loading || busy} onClick={() => void Promise.all([caps.reload(), rec.reload()])}>Refresh readiness</Btn>
        {gateReasons.length > 0 && <ul className="ws-plain ws-issues">{gateReasons.map((x, i) => <li key={i}>{x}</li>)}</ul>}
        {unconfirmedIds.length > 0 && (
          <UnconfirmedFacts ids={unconfirmedIds} facts={facts.data ?? []} blocking={releaseBlockers.length > 0}
            onConfirmed={() => void Promise.all([facts.reload(), rec.reload()])} />
        )}
        {issues.length > 0 && (
          <Notice tone="warn" title="Open issues">
            <ul className="ws-plain">{issues.map((x, i) => <li key={i}>{x}</li>)}</ul>
          </Notice>
        )}
        <div className="ws-row">
          <Btn
            disabled={!canRender || busy}
            title={canRender ? undefined : "Rendering needs a ready release gate and an available PDF renderer"}
            onClick={() => void act(`/resumes/${encodeURIComponent(id)}/candidate`, {})}
          >
            {busy ? "Working…" : "Render candidate from revision " + r.revision}
          </Btn>
        </div>
        {error && (
          <Notice tone={error.status === 503 ? "blocked" : "error"} title={error.status === 503 ? "PDF operation blocked" : error.isConflict ? "Draft changed — reloaded latest" : "Request failed"}>
            {blockedText(error)}
          </Notice>
        )}
      </section>

      <section className="ws-section" aria-labelledby="rd-cands">
        <h2 id="rd-cands" className="ws-h2">Candidates</h2>
        {candidates.length === 0 && <Empty title="No candidates">A candidate exists only after the renderer produces and validates a PDF. Nothing is faked when it is unavailable.</Empty>}
        <ol className="ws-cands">
          {candidates.map((c) => {
            const cid = str(c.id)
            const m = obj(c.manifest)
            const checks = arr(m.checks).map(obj)
            const status = str(c.status, "not reported")
            const canView = (status === "validated" || status === "released") && !rec.loading && !rec.error
            const pdfSha = str(m.pdf_sha256)
            const showingPdf = inspecting?.id === cid && inspecting.sha === pdfSha && inspecting.revision === r.revision
            const canRelease = status === "validated" && m.validated === true && canApprove && showingPdf && inspected && !!pdfSha
            const pdfUrl = candidatePdfUrl(id, cid)
            return (
              <li key={cid} className="ws-cand">
                <div className="ws-cand-head">
                  <StatusTag status={status} label={status === "validated" ? "Candidate, not approved" : undefined} />
                  <span className="ws-mono">{cid}</span>
                  <span className="ws-meta">
                    Revision {str(c.resume_revision, "unknown")} · pages {str(m.page_count) || str(c.page_count) || "not reported"} · {when(str(c.created_at))}
                  </span>
                </div>
                {pdfSha && <p className="ws-meta ws-pdf-hash">SHA-256 <code>{pdfSha}</code></p>}
                {str(c.blocked_reason) && <p className="ws-issues">{str(c.blocked_reason)}</p>}
                {checks.length > 0 && (
                  <ul className="ws-checks">
                    {checks.map((k) => {
                      const name = str(k.name)
                      const result = k.passed === true ? "Pass" : k.passed === false ? "Fail" : "Info"
                      return (
                        <li key={name}>
                          <StatusTag status={result === "Pass" ? "validated" : result === "Fail" ? "failed" : "info"} label={result} />
                          <span>{checkLabel(name)} {checkDetail(k.detail)}</span>
                        </li>
                      )
                    })}
                  </ul>
                )}
                {canView && <Btn variant="quiet" aria-expanded={showingPdf} disabled={busy} onClick={() => {
                  setInspecting(showingPdf ? null : { id: cid, sha: pdfSha, revision: r.revision })
                  setInspected(false)
                }}>{showingPdf ? "Hide PDF" : "Inspect PDF"}</Btn>}
                {showingPdf && canView && (
                  <div>
                    <p className="ws-hint">{status === "released" ? "Released PDF" : "Candidate, not approved"}</p>
                    <iframe className="ws-pdf" title={`Revision ${str(c.resume_revision)} PDF`} src={pdfUrl} />
                    <p><a href={`${pdfUrl}?download=true`}>Save a copy to inspect in a PDF reader</a></p>
                    {status === "validated" && (
                      <div className="ws-row">
                        <label className="ws-check">
                          <input type="checkbox" checked={inspected} disabled={busy} onChange={(e) => setInspected(e.target.checked)} />
                          I reviewed this candidate PDF.
                        </label>
                        <Btn disabled={!canRelease || busy}
                          onClick={() => void act(`/resumes/${encodeURIComponent(id)}/release`, { candidate_id: cid }, "Approve and release this exact candidate? The released document becomes immutable.")}>
                          Approve and release PDF
                        </Btn>
                      </div>
                    )}
                  </div>
                )}
              </li>
            )
          })}
        </ol>
      </section>

      <section className="ws-section" aria-labelledby="rd-rel">
        <h2 id="rd-rel" className="ws-h2">Release</h2>
        {releasedId ? (
          <>
            <p>
              Released candidate <span className="ws-mono">{releasedId}</span> on {when(str(release.released_at))}.
            </p>
            <a className="ws-btn ws-btn--primary" href={releasedDownloadUrl(id)}>Download PDF</a>
            <p className="ws-hint">Downloading does not record an application.</p>
          </>
        ) : (
          <p className="ws-hint">Nothing released. Download stays unavailable until you approve a validated candidate.</p>
        )}
        {releases.length > 0 && (
          <ol className="ws-timeline">
            {releases.map((x, i) => {
              const stale = arr(x.stale_reasons).map(reasonText)
              return (
                <li key={i}>
                  <span className="ws-mono">{str(x.release_id) || str(x.candidate_id)}</span> {when(str(x.released_at))}
                  {stale.length > 0 && <span className="ws-issues"> stale: {stale.join("; ")}</span>}
                </li>
              )
            })}
          </ol>
        )}
      </section>

      <Applications resume={r} released={!!releasedId} />
    </>
  )
}

export function Applications({ resume, released, onRecorded }: { resume: Rec; released: boolean; onRecorded?: () => void }) {
  const list = useResource<Rec[]>("/applications")
  const [stage, setStage] = useState<ApplicationStage>("prepared")
  const [notes, setNotes] = useState("")
  const [confirmApplied, setConfirmApplied] = useState(false)
  const [releaseId, setReleaseId] = useState("")
  const [error, setError] = useState<WsError | null>(null)
  const [busy, setBusy] = useState(false)
  useUnsaved(!!notes)
  const mine = (list.data ?? []).filter((a) => applicationResumeId(a) === resume.id)
  const latestReleaseId = str(obj(resume.data.release).release_id)
  const selectedReleaseId = releaseId || str(obj(resume.data.release).release_id)
  const selectedRelease = arr(resume.data.releases).map(obj).find((r) => str(r.release_id) === selectedReleaseId)
  const packageProblems = arr(selectedRelease?.stale_reasons).map(reasonText)
  const olderReleaseSelected = !!selectedRelease && selectedReleaseId !== latestReleaseId
  const preparedBlocked = !selectedRelease || olderReleaseSelected || packageProblems.length > 0

  async function record(e: React.FormEvent) {
    e.preventDefault()
    setBusy(true)
    setError(null)
    try {
      await ws.post("/applications", applicationCreateBody(resume, stage, notes, confirmApplied, selectedReleaseId))
      setNotes("")
      setConfirmApplied(false)
      await list.reload()
      onRecorded?.()
    } catch (err) {
      setError(err instanceof WsError ? err : new WsError(String(err), 0, null))
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className="ws-section" aria-labelledby="rd-apps">
      <h2 id="rd-apps" className="ws-h2">Applications</h2>
      {list.error && <ErrorNotice error={list.error} what="applications" />}
      {mine.length === 0 && list.data && <p className="ws-hint">No applications recorded for this draft.</p>}
      <ul className="ws-index">
        {mine.map((a) => <ApplicationRow key={a.id} app={a} latestReleaseId={latestReleaseId} onChanged={() => { void list.reload(); onRecorded?.() }} />)}
      </ul>
      {released && packageProblems.length > 0 && <Notice tone="warn" title="Released package has changed dependencies">
        Preparation is blocked until a current package is released. You may still record a stage that happened, with the stale-package issues attached. {packageProblems.join("; ")}
      </Notice>}
      {!released ? (
        <Notice tone="info" title="Record an application after release">An application binds the released document, so release a candidate first.</Notice>
      ) : (
        <form className="ws-form" onSubmit={record}>
          <Field label="Released document">
            {(i) => <select id={i} className="ws-input" value={selectedRelease ? selectedReleaseId : ""} onChange={(e) => { setReleaseId(e.target.value); setError(null) }}>
              {!selectedRelease && <option value="" disabled>Previously selected release unavailable</option>}
              {arr(resume.data.releases).map(obj).slice().reverse().map((r) => <option key={str(r.release_id)} value={str(r.release_id)}>{when(str(r.released_at))} · {str(r.pdf_sha256).slice(0, 12)} · {str(r.release_id).slice(0, 8)}</option>)}
            </select>}
          </Field>
          {selectedRelease && <a className="ws-btn ws-btn--ghost" href={releasedDownloadUrl(resume.id, selectedReleaseId)}>Download selected released PDF for verification</a>}
          {olderReleaseSelected && <Notice tone="warn" title="An older document is selected">
            A new prepared application needs the latest current release. This older PDF can only be linked to a historical stage that actually happened. <Btn variant="quiet" onClick={() => { setReleaseId(latestReleaseId); setError(null) }}>Use latest release</Btn>
          </Notice>}
          {!selectedRelease && <Notice tone="error" title="Released document unavailable">Reload this draft and select an available release before recording an application.</Notice>}
          <Field label="Stage">
            {(i) => (
              <select id={i} className="ws-input" value={stage} onChange={(e) => { setStage(e.target.value as ApplicationStage); setConfirmApplied(false); setError(null) }}>
                {APPLICATION_STAGES.map((s) => <option key={s} value={s}>{s}</option>)}
              </select>
            )}
          </Field>
          {stage !== "prepared" && stage !== "withdrawn" && (
            <label className="ws-check">
              <input type="checkbox" checked={confirmApplied} onChange={(e) => setConfirmApplied(e.target.checked)} />
              I submitted this application to the employer myself.
            </label>
          )}
          <Field label="Notes">{(i) => <textarea id={i} className="ws-input" rows={2} value={notes} onChange={(e) => setNotes(e.target.value)} />}</Field>
          {error && <Notice tone="error" title="Not recorded">{error.message}</Notice>}
          <Btn type="submit" disabled={busy || !selectedRelease || (stage !== "prepared" && stage !== "withdrawn" && !confirmApplied) || (stage === "prepared" && preparedBlocked)}>Record application</Btn>
        </form>
      )}
    </section>
  )
}

export function ApplicationRow({ app, latestReleaseId, onChanged }: { app: Rec; latestReleaseId: string; onChanged: () => void }) {
  const [stage, setStage] = useState(str(app.data.stage) as ApplicationStage)
  const [confirmApplied, setConfirmApplied] = useState(false)
  const [error, setError] = useState<WsError | null>(null)
  const history = arr(app.data.history).map(obj)
  const boundPackage = obj(app.data.package)
  const packageIssues = arr(app.data.package_issues_at_recording).map(reasonText)
  const currentPackageIssues = arr(app.data.current_package_issues).map(reasonText)
  const hasConfirmedApplication = history.some((h) => h.applied_confirmed_by_user === true)
  const changed = stage !== str(app.data.stage)

  async function save() {
    setError(null)
    try {
      await ws.patch(`/applications/${encodeURIComponent(app.id)}`, applicationPatchBody(stage, confirmApplied), app.revision)
      setConfirmApplied(false)
      onChanged()
    } catch (err) {
      setError(err instanceof WsError ? err : new WsError(String(err), 0, null))
    }
  }

  return (
    <li className="ws-index-item">
      <span className="ws-index-title"><StatusTag status={str(app.data.stage)} /> {str(app.data.notes)}</span>
      <RecordMeta record={app} />
      <p className="ws-meta">Bound released document <span className="ws-mono">{str(boundPackage.release_id)}</span> · PDF SHA-256 <span className="ws-mono">{str(boundPackage.pdf_sha256)}</span>. <a href={releasedDownloadUrl(str(boundPackage.resume_id), str(boundPackage.release_id))}>Inspect that PDF</a>.</p>
      {packageIssues.length > 0 && <p className="ws-issues">Released package was stale when this application was recorded: {packageIssues.join("; ")}. This is a historical record, not a ready-to-send package.</p>}
      {currentPackageIssues.length > 0 && <p className="ws-issues">Current package dependencies are stale: {currentPackageIssues.join("; ")}</p>}
      {history.length > 0 && <ol className="ws-timeline">{history.map((h, i) => <li key={i}>{str(h.stage)} · {when(str(h.at))}</li>)}</ol>}
      <div className="ws-row">
        <label className="ws-sr" htmlFor={`st-${app.id}`}>Change stage</label>
        <select id={`st-${app.id}`} className="ws-input ws-input--inline" value={stage} onChange={(e) => { setStage(e.target.value as ApplicationStage); setConfirmApplied(false) }}>
          {APPLICATION_STAGES.map((s) => <option key={s} value={s}>{s}</option>)}
        </select>
        {changed && stage !== "prepared" && stage !== "withdrawn" && !hasConfirmedApplication && (
          <label className="ws-check">
            <input type="checkbox" checked={confirmApplied} onChange={(e) => setConfirmApplied(e.target.checked)} /> I applied myself
          </label>
        )}
        <Btn variant="quiet" disabled={!changed || (stage !== "prepared" && stage !== "withdrawn" && !hasConfirmedApplication && !confirmApplied) || (stage === "prepared" && (currentPackageIssues.length > 0 || hasConfirmedApplication || str(boundPackage.release_id) !== latestReleaseId))} onClick={() => void save()}>Update stage</Btn>
      </div>
      {error && <Notice tone="error" title={error.isConflict ? "Changed elsewhere — reload to continue" : "Not updated"}>{error.message}</Notice>}
    </li>
  )
}

function UnconfirmedFacts({ ids, facts, blocking, onConfirmed }: {
  ids: string[]; facts: Rec[]; blocking: boolean; onConfirmed: () => void
}) {
  const [ticked, setTicked] = useState<Record<string, boolean>>({})
  const [busy, setBusy] = useState<string | null>(null)
  const [error, setError] = useState<WsError | null>(null)
  const byId = new Map(facts.map((f) => [f.id, f]))

  async function confirm(fact: Rec) {
    setBusy(fact.id)
    setError(null)
    try {
      await ws.post(`/evidence/${encodeURIComponent(fact.id)}/decision`, { decision: "approve" }, fact.revision)
      onConfirmed()
    } catch (err) {
      setError(err instanceof WsError ? err : new WsError(String(err), 0, null))
    } finally {
      setBusy(null)
    }
  }

  return (
    <Notice tone={blocking ? "error" : "warn"} title="Facts this PDF relies on that you have not confirmed">
      {blocking && <p>Release is blocked until each of these is confirmed.</p>}
      {error && <p role="alert">{error.message}</p>}
      <ul className="ws-plain">
        {ids.map((factId) => {
          const fact = byId.get(factId)
          const data = obj(fact?.data)
          const firstLine = str(obj(data.source).text).split("\n")[0]
          return (
            <li key={factId}>
              <a href={href("evidence", factId)}>{str(obj(data.fact).title, factId)}</a>
              {firstLine && <span>: {firstLine}</span>}
              {fact && (
                <span className="ws-row">
                  <label>
                    <input type="checkbox" checked={!!ticked[factId]}
                      onChange={(e) => setTicked((t) => ({ ...t, [factId]: e.target.checked }))} />
                    {" "}I have read this and it is true
                  </label>
                  <Btn variant="ghost" disabled={!ticked[factId] || busy !== null} onClick={() => void confirm(fact)}>
                    {busy === factId ? "Confirming..." : "Confirm fact"}
                  </Btn>
                </span>
              )}
            </li>
          )
        })}
      </ul>
    </Notice>
  )
}
