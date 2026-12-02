"""Resume preview UI vs the workspace_career application contract. Offline, reads the TS sources as text."""
import re
import typing
from pathlib import Path

from forge_resume import workspace_career as career

FRONTEND = Path(__file__).parents[1] / "frontend" / "src"
WORKSPACE_TS = FRONTEND / "lib" / "workspace.ts"
PREVIEW_TSX = FRONTEND / "pages" / "workspace" / "ResumePreview.tsx"
OPPORTUNITIES_TSX = FRONTEND / "pages" / "workspace" / "OpportunitiesPage.tsx"
LEARNING_TSX = FRONTEND / "pages" / "workspace" / "LearningStudioPage.tsx"
SOURCE_TSX = FRONTEND / "components" / "workspace" / "SourceView.tsx"
PRACTICE_TSX = FRONTEND / "pages" / "workspace" / "PracticePage.tsx"


def _function(text: str, name: str) -> str:
    start = text.index(f"export function {name}(")
    end = text.find("\nexport ", start + 1)
    return text[start:] if end == -1 else text[start:end]


def _sent_keys(block: str) -> set[str]:
    keys = set(re.findall(r"^\s+(\w+)[:,]", block, re.M))
    keys |= set(re.findall(r"body\.(\w+) =", block))
    keys |= set(re.findall(r"\{ (\w+), \.\.\.", block))
    return keys


def test_stage_list_matches_backend_literal():
    text = WORKSPACE_TS.read_text(encoding="utf-8")
    declared = re.search(r"APPLICATION_STAGES = \[([^\]]*)\]", text).group(1)
    assert tuple(re.findall(r'"(\w+)"', declared)) == typing.get_args(career.Stage)


def test_application_bodies_only_send_backend_fields_and_confirm_applied():
    text = WORKSPACE_TS.read_text(encoding="utf-8")
    create = _sent_keys(_function(text, "applicationCreateBody"))
    patch = _sent_keys(_function(text, "applicationPatchBody"))
    assert {"opportunity_id", "resume_id", "stage", "notes"} <= create
    assert create <= set(career.ApplicationIn.model_fields)
    assert patch == {"stage"} and patch <= set(career.ApplicationPatch.model_fields)
    assert 'stage === "prepared" || stage === "withdrawn" ? {} : { confirm_applied: confirmed }' in text
    assert "confirm_applied: true" not in text
    assert "confirm_applied" in career.ApplicationIn.model_fields
    assert "confirm_applied" in career.ApplicationPatch.model_fields
    assert "...appliedConfirmation(stage, confirmed)" in _function(text, "applicationCreateBody")
    assert "if (releaseId) body.release_id = releaseId" in _function(text, "applicationCreateBody")
    assert "...appliedConfirmation(stage, confirmed)" in _function(text, "applicationPatchBody")


def test_application_resume_link_is_read_from_package():
    assert "obj(app.data.package).resume_id" in _function(WORKSPACE_TS.read_text(encoding="utf-8"), "applicationResumeId")


def test_preview_uses_contract_helpers_and_user_confirmation():
    text = PREVIEW_TSX.read_text(encoding="utf-8")
    assert "applicationCreateBody(resume, stage, notes, confirmApplied, selectedReleaseId)" in text
    assert 'value={selectedRelease ? selectedReleaseId : ""}' in text
    assert "Previously selected release unavailable" in text
    assert "releasedDownloadUrl(resume.id, selectedReleaseId)" in text
    assert "olderReleaseSelected && <Notice" in text
    assert "Use latest release" in text
    assert 'stage === "prepared" && preparedBlocked' in text
    assert "disabled={busy || !selectedRelease" in text
    assert "releasedDownloadUrl(str(boundPackage.resume_id), str(boundPackage.release_id))" in text
    assert "current_package_issues" in text
    assert "str(boundPackage.release_id) !== latestReleaseId" in text
    assert "package_issues_at_recording" in text
    assert "applicationPatchBody(stage, confirmApplied)" in text
    assert "applicationResumeId(a) === resume.id" in text
    assert "a.data.resume_id" not in text
    assert "d.released" not in text
    assert 'stage !== "prepared" && stage !== "withdrawn" && !confirmApplied' in text
    assert 'stage !== "prepared" && stage !== "withdrawn" && !hasConfirmedApplication && !confirmApplied' in text
    assert text.count("checked={confirmApplied} onChange={(e) => setConfirmApplied(e.target.checked)}") == 2
    assert "confirm_applied: true" not in text
    assert "const canRender = gate.ready === true && renderer.available" in text
    assert "disabled={!canRender || busy}" in text
    assert 'const canApprove = gate.ready === true && releaseBlockers.length === 0 && !rec.loading && !rec.error' in text
    assert 'status === "validated" && m.validated === true && canApprove && showingPdf && inspected && !!pdfSha' in text
    assert '!rec.loading && !rec.error && !caps.loading && !caps.error' in text
    assert 'inspecting?.id === cid && inspecting.sha === pdfSha && inspecting.revision === r.revision' in text
    assert 'showingPdf && canView && (' in text and 'className="ws-pdf" title=' in text
    assert 'href={`${pdfUrl}?download=true`}' in text
    assert 'I reviewed this candidate PDF.' in text and 'checked={inspected}' in text
    assert 'k.passed === true ? "Pass" : k.passed === false ? "Fail" : "Info"' in text
    assert 'Candidate, not approved' in text and 'SHA-256 <code>{pdfSha}</code>' in text
    assert "disabled={!canRelease || busy}" in text
    assert "&& !releasedId" not in text


def test_discovery_handoff_shows_immutable_fields_as_snapshot_not_live_listing():
    text = OPPORTUNITIES_TSX.read_text(encoding="utf-8")
    assert "obj(discoveryOrigin.fields_snapshot)" in text
    assert 'Saved Discovery listing snapshot' in text
    assert 'not a live employer check' in text
    for field in ("locations", "remote", "salary", "sponsorship", "requisition_id", "seniority", "industry", "posted_at", "posted_at_basis", "updated_at", "updated_at_basis"):
        assert f"listingFields.{field}" in text


def test_learning_intake_records_supplied_code_version_and_never_claims_generated_lesson():
    text = LEARNING_TSX.read_text(encoding="utf-8")
    assert 'if (f.code && f.code_version.trim()) body.code_version = f.code_version.trim()' in text
    assert 'if (version.code && version.code_version.trim()) body.code_version = version.code_version.trim()' in text
    assert 'str(analysis.status) === "withheld_source_revoked"' in text
    assert 'export blocked by revocation' in text
    assert "revokedSourceIds.has(str(obj(v.transcript).source_id))" in text
    assert "revokedSourceIds.has(str(obj(v.code).source_id))" in text
    assert 'Code version or commit' in text
    assert 'Source intake summary' in text
    assert 'sources[role]' in text
    assert 'not a generated lesson' in text
    assert 'External model processing stays off' in text


def test_learning_export_preview_is_revision_bound_and_revocation_safe():
    text = LEARNING_TSX.read_text(encoding="utf-8")
    assert "const requestId = exportRequest.current" in text
    assert "headers: { \"If-Match\": `\"${r.revision}\"` }" in text
    assert "Possible code locations, not verified matches" in text
    assert "possible match, inferred" in text
    assert "if (exportRequest.current === requestId) { setExported({ revision: r.revision, text: body }); setPreviewCleared(false) }" in text
    assert "exported.revision === r.revision && isPublic && !anyRevoked && !rec.loading && !rec.error" in text
    assert "exportRequest.current += 1" in text
    assert "onRevoked={() => { exportRequest.current += 1; setExported(null)" in text
    assert "document.addEventListener(\"visibilitychange\", refreshOnReturn)" in text
    assert "window.addEventListener(\"focus\", refreshOnReturn)" in text
    assert "if (!document.hidden) {" in text and "void rec.reload()" in text
    assert "document.removeEventListener(\"visibilitychange\", refreshOnReturn)" in text
    assert "window.removeEventListener(\"focus\", refreshOnReturn)" in text
    assert "disabled={busy || !isPublic || anyRevoked || rec.loading || !!rec.error}" in text
    assert "if (rec.loading && !rec.data) return <Loading" in text
    assert "if (rec.error && !rec.data) return <ErrorNotice" in text
    assert "rec.error && <ErrorNotice error={rec.error}" in text
    assert "ref={previewStatus} className=\"ws-hint\" role=\"status\" tabIndex={-1}" in text
    assert "if (document.activeElement === exportPreview.current) restorePreviewFocus.current = true" in text
    assert "previewStatus.current?.focus()" in text


def test_practice_drawer_uses_exact_cited_source_and_withholds_identity_mismatch():
    text = PRACTICE_TSX.read_text(encoding="utf-8")
    assert "sourceOpen && <CitedSource sessionId={sessionId} sourceId={citedSourceId}" in text
    assert "/sources/${encodeURIComponent(sourceId)}" in text
    assert "source.id === sourceId" in text
    assert "str(source.data.sha256) === str(span.sha256)" in text
    assert "Number(source.session_version) === Number(span.session_version)" in text
    assert "const verified = identityMatches && !cited.error" in text
    assert "const showSource = verified && !cited.loading" in text
    assert "visibility: \"hidden\"" in text and "inert={!showSource || undefined}" in text
    assert "aria-hidden={!showSource || undefined}" in text
    assert "{cited.error && <ErrorNotice" in text
    assert "document.addEventListener(\"visibilitychange\", onReturn)" in text
    assert "window.addEventListener(\"focus\", onReturn)" in text
    assert "Cited source identity mismatch" in text
    assert "Historical source version" in text
    assert "disabled={revoked || !sessionId || !citedSourceId" in text
    assert "Showing the current version" not in text


def test_source_spans_have_keyboard_range_path_without_nested_form():
    source = SOURCE_TSX.read_text(encoding="utf-8")
    assert "Start line <input" in source and "End line <input" in source
    assert "validatedLineRange(manualStart, manualEnd, lines.length)" in source
    assert "onSelectRange?.({ start: range[0], end: range[1] })" in source
    assert "digest?.text === text" in source and "const canPick = !!onSelectRange && verified" in source
    assert "<form" not in source and "<Btn type=\"button\" variant=\"quiet\" onClick={chooseRange}" in source
    assert "if (e.key !== \"Enter\") return" in source
    assert "e.preventDefault()" in source and "onKeyDown={enterRange}" in source


def test_learning_typed_annotations_send_exact_citation_and_current_revision():
    text = LEARNING_TSX.read_text(encoding="utf-8")
    assert 'useState<"private" | "public">("private")' in text
    assert "noteBody(note, noteType, noteTitle, notePublication, noteCitation)" in text
    assert "ws.post(`/sessions/${encodeURIComponent(id)}/notes`, body, r.revision)" in text
    assert "selection.source_id === active?.source_id" in text
    assert "selection.sha256 === active?.sha256 && selection.session_version === Number(d.current_version)" in text
    assert "if (selectionIsCurrent && selection)" in text
    assert "source_id: selection.source_id, sha256: selection.sha256" in text
    assert 'state.needs_review === true' in text and 'state.invalidated === true' in text
    assert 'user-authored, not verified' in text
    assert 'setNotePublication("private")' in text
    assert 'noteType === "bookmark" && !noteCitation' in text
    assert 'noteCitation.session_version === Number(d.current_version)' in text
    assert '!noteCitationCurrent && <Notice' in text
    assert 'if (nextError.isConflict || (nextError.status === 409' in text
    assert 'source_sha256: selection.sha256, session_version: selection.session_version' in text


REVIEW_TSX = FRONTEND / "pages" / "workspace" / "ResumeReview.tsx"


def _inner(text: str, name: str) -> str:
    """The body of a function declared inside a component (`async function name(` or `const name = (`)."""
    match = re.search(rf"(?:async function {name}\(|const {name} = )", text)
    assert match, name
    rest = text[match.start():]
    end = re.search(r"\n  (?:async function |const |function |return \()", rest[1:])
    return rest if end is None else rest[: end.start() + 1]


def test_review_save_defers_untouched_lines():
    save = _inner(REVIEW_TSX.read_text(encoding="utf-8"), "save")
    assert '?? "defer"' in save
    assert ': "keep")' not in save


def test_ask_more_selects_nothing():
    ask_more = _inner(REVIEW_TSX.read_text(encoding="utf-8"), "askMore")
    assert "setChoices(" not in ask_more and "Nothing is selected for you" in ask_more


APP_TSX = FRONTEND / "App.tsx"
JOB_TSX = FRONTEND / "pages" / "workspace" / "JobWorkspacePage.tsx"


def test_job_page_routing_keeps_reserved_ids():
    app = APP_TSX.read_text(encoding="utf-8")
    assert "JobWorkspacePage" in app
    route = app[app.index('route.section === "opportunities"'):]
    route = route[: route.index("\n          {route.section ===", 1)]
    assert route.index('"discovery"') < route.index("JobWorkspacePage")
    assert route.index('"evaluate"') < route.index("JobWorkspacePage")
    assert "key={route.id}" in route


def test_employer_link_opens_a_new_tab_and_calls_nothing():
    text = JOB_TSX.read_text(encoding="utf-8")
    block = text[text.index("function EmployerLink("):text.index("function Apply(")]
    assert 'target="_blank"' in block and 'rel="noopener noreferrer"' in block
    assert "ws.post" not in block and "ws.put" not in block and "ws.patch" not in block and "fetch(" not in block


SETTINGS_TSX = FRONTEND / "pages" / "workspace" / "SettingsOpsPage.tsx"


def _connections(text: str) -> str:
    return text[text.index("function Connections("):text.index("function AiUse(")]


def test_connection_buttons_are_disabled_while_a_request_runs():
    block = _connections(SETTINGS_TSX.read_text(encoding="utf-8"))
    assert "const [busy, setBusy] = useState(false)" in block
    run = block[block.index("const run = "):block.index("const rows = ")]
    assert "setBusy(true)" in run and "finally { setBusy(false) }" in run
    assert '<Btn variant="quiet" disabled={busy || !keys[c.id]} onClick=' in block
    assert '<Btn variant="danger" disabled={busy} onClick={() => window.confirm(' in block
    assert '<Btn variant="ghost" disabled={busy} onClick={() => void run(async () => {' in block
    assert "<Btn disabled={busy} onClick={() => void run(async () => {" in block


def test_connection_row_shows_the_data_classes_it_may_receive():
    block = _connections(SETTINGS_TSX.read_text(encoding="utf-8"))
    row = block[block.index('<li key={c.id} className="ws-row">'):block.index("</li>")]
    line = next(x for x in row.splitlines() if "{arr(d.models).map(String).join" in x)
    assert line.endswith('{arr(d.models).map(String).join(", ")} · {arr(d.allowed_data_classes).map(String).join(", ") || "no data classes"}')


def test_used_today_per_area_shows_calls_and_tokens():
    text = SETTINGS_TSX.read_text(encoding="utf-8")
    assert "<td>{String(obj(byArea[a.id]).requests ?? 0)} calls · {Number(obj(byArea[a.id]).tokens ?? 0).toLocaleString()} tokens</td>" in text


def test_older_jd_confirmation_label_follows_the_draft_confirmation_not_the_next_step_draft():
    text = JOB_TSX.read_text(encoding="utf-8")
    draft_row = text[text.index("interface DraftRow {"):text.index("interface ReleaseRow {")]
    assert "confirmation_current?: boolean" in draft_row
    assert '{d.confirmation_current === false && " · from an older JD confirmation"}' in text
    assert '!d.current && " · from an older JD confirmation"' not in text


def test_next_step_link_is_only_an_in_app_hash_link():
    text = JOB_TSX.read_text(encoding="utf-8")
    overview = text[text.index("function Overview("):text.index("function TracePanel(")]
    assert overview.count("href={step.href}") == 1
    assert ': str(step.href).startsWith("#/") ? <a className="ws-btn ws-btn--primary" href={step.href}>{label}</a> : <button type="button" className="ws-btn ws-btn--primary" disabled>{label}</button>)}' in overview


CAREER_TSX = FRONTEND / "pages" / "workspace" / "CareerEvidencePage.tsx"


def test_fact_policy_read_failure_shows_the_error_not_may_be_sent_to_ai():
    text = CAREER_TSX.read_text(encoding="utf-8")
    assert text.count('label={excluded ? "never sent to AI" : "may be sent to AI"}') == 1
    assert '{policy.error ? <ErrorNotice error={policy.error} what="whether this fact may be sent to AI" /> : policy.loading && !policy.data ? <StatusTag status="unknown" label="checking…" /> : <StatusTag status={excluded ? "blocked" : "validated"} label={excluded ? "never sent to AI" : "may be sent to AI"} />}' in text
    assert "<input type=\"checkbox\" checked={excluded} disabled={busy || policy.loading || Boolean(policy.error)}" in text


def test_fact_ai_tag_waits_for_the_policy():
    text = CAREER_TSX.read_text(encoding="utf-8")
    line = next(x for x in text.splitlines() if 'label={excluded ? "never sent to AI" : "may be sent to AI"}' in x)
    assert ' : policy.loading && !policy.data ? <StatusTag status="unknown" label="checking…" /> : <StatusTag status={excluded ? "blocked" : "validated"}' in line
    assert line.index("policy.error ?") < line.index("policy.loading && !policy.data ?")
    assert "<input type=\"checkbox\" checked={excluded} disabled={busy || policy.loading || Boolean(policy.error)}" in text


DISCOVERY_TSX = FRONTEND / "pages" / "workspace" / "DiscoveryPage.tsx"


def test_shares_n_terms_counts_every_match_not_only_the_example_terms():
    text = DISCOVERY_TSX.read_text(encoding="utf-8")
    line = next(x for x in text.splitlines() if "terms with your facts" in x)
    assert line.strip().startswith("? `Shares ${Number(obj(item.evidenced_fit).matched_count ?? arr(obj(item.evidenced_fit).matched_terms).length)} terms with your facts")
    assert '` (${arr(obj(item.evidenced_fit).matched_terms).map(String).join(", ")})`' in line
    assert line.endswith(". Not an assessment.`")


INBOX_TSX = FRONTEND / "pages" / "workspace" / "JobInboxPage.tsx"


def test_prepare_names_the_search_the_rows_came_from():
    text = INBOX_TSX.read_text(encoding="utf-8")
    assert 'ws.post<{ results: Obj[] }>("/discovery/prepare", { group_ids: ids, lens: lens || lenses[0]?.id, master_id: master || null, intent_id: intentId || null })' in text


def test_prepared_result_is_cleared_when_the_search_or_tab_changes():
    text = INBOX_TSX.read_text(encoding="utf-8")
    assert "value={intentId} onChange={(e) => { setPicked(e.target.value); setPrepared(null) }}>" in text
    assert 'aria-current={t === tab ? "page" : undefined} onClick={() => setPrepared(null)}>' in text
    assert "useEffect" not in text


def test_prepared_result_belongs_to_its_search():
    text = INBOX_TSX.read_text(encoding="utf-8")
    assert "useState<{ intentId: string; rows: Obj[] } | null>(null)" in text
    assert "const intentRef = useRef(intentId)\n  intentRef.current = intentId\n" in text
    prepare = _inner(text, "prepare")
    assert "if (intentRef.current === intentId) setPrepared({ intentId, rows: out.results })" in prepare
    assert "{prepared && prepared.intentId === intentId && prepared.rows.length > 0 && (" in text
    assert "{prepared.rows.map((r) => (" in text
    assert "setPrepared(out.results)" not in text and "prepared.map(" not in text


def test_inbox_pay_line_names_the_basis_of_the_pay_figure():
    text = INBOX_TSX.read_text(encoding="utf-8")
    assert 'Pay: {SALARY[str(pay.state)] ?? str(pay.state)}{pay.reason ? ` (${str(pay.reason)})` : ""}{str(pay.basis) ? ` (${str(pay.basis).replace(/_/g, " ")})` : ""}' in text


def test_inbox_says_when_no_opinion_was_requested():
    opinion = _inner(INBOX_TSX.read_text(encoding="utf-8"), "opinion")
    assert 'setNote(str(out.state) === "not_requested" ? "No AI opinion: this search has no listings."' in opinion
    added = opinion.index('"AI opinion added to each row. The order is unchanged."')
    assert opinion.index('"not_requested"') < opinion.index('"degraded"') < added


WORKSPACE_CSS = FRONTEND / "workspace.css"


def test_classes_used_by_the_new_screens_have_a_css_rule():
    css = WORKSPACE_CSS.read_text(encoding="utf-8")
    for name in ("ws-inbox-row", "rv-runs", "rv-why-line", "ws-employer-link"):
        assert re.search(rf"^\.{name} \{{[^}}]+\}}$", css, re.M), name


FIT_PANEL_TSX = FRONTEND / "components" / "workspace" / "FitPanel.tsx"


def test_suggest_fit_note_survives_the_remount_its_own_proposal_causes():
    panel = FIT_PANEL_TSX.read_text(encoding="utf-8")
    assert "useState(\"\")\n" not in panel[panel.index("const [error, setError]"):panel.index("const [pay, setPay]")]
    assert "onOpportunity: (next: Opp) => void; note: string; onNote: (next: string) => void }" in panel
    propose = panel[panel.index("const propose = "):panel.index("const savePay = ")]
    assert propose.index("onNote(out.replayed ?") < propose.index("onOpportunity(out.opportunity)")
    assert "setNote(" not in panel
    page = OPPORTUNITIES_TSX.read_text(encoding="utf-8")
    detail = page[page.index("export function OpportunityDetail("):]
    assert detail.index('const [fitNote, setFitNote] = useState("")') < detail.index('if (rec.loading && !rec.data) return <Loading what="the role" />')
    assert "<FitPanel key={r.revision} id={id} opportunity={r} " in detail and "note={fitNote} onNote={setFitNote} />" in detail


def test_suggest_fit_note_is_cleared_by_a_later_saved_change_on_the_role():
    page = OPPORTUNITIES_TSX.read_text(encoding="utf-8")
    detail = page[page.index("export function OpportunityDetail("):]
    send = detail[detail.index("async function send("):detail.index("const draftFor = ")]
    saved = send[send.index("const next = await ws.post<Opp>(path, body, r.revision)"):send.index("} catch (err) {")]
    assert 'setFitNote("")' in saved                       # only after the write succeeded
    assert 'setFitNote("")' not in send[:send.index("const next = await ws.post<Opp>(path, body, r.revision)")]
    assert "void send(\n                  `/opportunities/${encodeURIComponent(id)}/matches`," in detail


def test_interview_tab_retries_ai_with_force_after_a_fallback():
    text = JOB_TSX.read_text(encoding="utf-8")
    block = text[text.index("function Interview("):]
    build = block[block.index("const build = "):block.index("const saveNotes = ")]
    assert 'const build = (producer: "template" | "model", force = false) => run(producer, async () => {' in build
    assert "pack.replace(await ws.post<PackView>(path, force ? { producer, force: true } : { producer }))" in build
    assert "const retryAi = aiOn && !!p?.data.fallback_reason\n" in block
    assert ('{aiOn && <Btn variant="quiet" disabled={!!busy} onClick={() => void build("model", retryAi)}>'
            '{busy === "model" ? "AI is writing…" : retryAi ? "Try AI again" : "Build with AI"}</Btn>}') in block
    assert ': aiOn && p.data.producer !== "model" && buildButton}' in block


def test_interview_tab_contract():
    text = JOB_TSX.read_text(encoding="utf-8")
    lines = [line.strip() for line in text[text.index("// UC-12 S3.2"):].splitlines()]
    heading = '<h4 className="ws-h3">AI feedback, not a score</h4>'
    clock = 'return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`'  # minutes, not a percentage
    allowed = {heading, clock, "// verdict works with AI off, and AI feedback is advice on one answer, never a score."}
    assert lines.count(heading) == 1
    for line in lines:
        if line not in allowed:
            assert not any(word in line.lower() for word in ("score", "probability", "readiness", "%")), line
    assert 'const aiOn = str(obj(summary.data).ai) === "enabled"' in lines
    assert 'const aiOn = str(obj(summary.data).ai) === "enabled"' in INBOX_TSX.read_text(encoding="utf-8")
    labels = ("Get AI feedback", "Build with AI", "Try AI again")
    ai_buttons = [line for line in lines if any(label in line for label in labels)]
    assert len(ai_buttons) == 2 and all(line.startswith("{aiOn && ") for line in ai_buttons)
