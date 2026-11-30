"""Exercise the mounted workspace routers through real login and same-origin middleware."""
import pytest
from fastapi.testclient import TestClient

from forge_resume import auth
from forge_resume.main import app


@pytest.mark.no_auth_override
def test_authenticated_integrated_workspace_and_revision_boundaries():
    client = TestClient(app)
    assert client.get('/api/workspace/summary').status_code == 401
    auth.bootstrap_owner('owner', 'integration-strong-pass')
    assert client.post('/api/auth/login', json={'username': 'owner', 'password': 'integration-strong-pass'}).status_code == 200
    caps = client.get('/api/workspace/capabilities')
    assert caps.status_code == 200
    assert caps.json()['egress_enabled'] is False
    evidence = client.post('/api/workspace/evidence', json={'title': 'API rollout', 'text': 'Built a truthful rollout plan'} )
    assert evidence.status_code == 201, evidence.text
    fact = evidence.json()
    assert client.post(f"/api/workspace/evidence/{fact['id']}/decision", json={'decision': 'approve'}).status_code == 428
    assert client.post(f"/api/workspace/evidence/{fact['id']}/decision", json={'decision': 'approve'}, headers={'If-Match': '"1"'}).status_code == 200
    assert client.post(f"/api/workspace/evidence/{fact['id']}/decision", json={'decision': 'dispute'}, headers={'If-Match': '"1"'}).status_code == 412
    opportunity = client.post('/api/workspace/opportunities', json={
        'title': 'Technical Program Manager', 'company': 'Example', 'jd': 'Own API rollout',
        'lens': 'technical-program-manager', 'requirements': [{'text': 'Own API rollout', 'quote': 'Own API rollout'}]})
    assert opportunity.status_code == 201, opportunity.text
    session = client.post('/api/workspace/sessions', json={
        'title': 'Retries', 'text': '[00:01] Teacher: Idempotency prevents duplicate side effects.'})
    assert session.status_code == 200, session.text
    assert client.get(f"/api/workspace/sessions/{session.json()['id']}").status_code == 200
    assert client.get('/api/workspace/tasks').status_code == 200
    assert client.get('/api/workspace/operations').status_code == 200
    summary = client.get('/api/workspace/summary')
    assert summary.status_code == 200
    assert summary.json()['counts']['opportunities'] == 1
    assert summary.json()['counts']['sessions'] == 1
    assert client.post('/api/workspace/opportunities', json={'title': 'x'}, headers={'Origin': 'https://evil.example'}).status_code == 403


@pytest.mark.no_auth_override
def test_real_login_owner_isolation_and_candidate_fails_closed_without_renderer(monkeypatch):
    from forge_resume import workspace_store
    from forge_resume.config import settings

    monkeypatch.setattr(settings, 'renderer_url', '')
    auth.bootstrap_owner('primary', 'integration-strong-pass')
    auth.create_user('second', 'integration-strong-pass')
    primary, secondary = TestClient(app), TestClient(app)
    for client, name in ((primary, 'primary'), (secondary, 'second')):
        login = client.post('/api/auth/login', json={'username': name, 'password': 'integration-strong-pass'})
        assert login.status_code == 200, login.text

    fact_resp = primary.post('/api/workspace/evidence', json={
        'title': 'Release evidence', 'text': 'Shipped a reviewed migration.', 'publication': 'public'})
    assert fact_resp.status_code == 201, fact_resp.text
    fact = fact_resp.json()
    approve = primary.post(f"/api/workspace/evidence/{fact['id']}/decision",
                           json={'decision': 'approve', 'public_wording': 'Shipped a reviewed migration.'},
                           headers={'If-Match': '"1"'})
    assert approve.status_code == 200, approve.text
    opportunity = primary.post('/api/workspace/opportunities', json={
        'title': 'TPM', 'company': 'Example', 'jd': 'Review migrations',
        'lens': 'technical-program-manager'})
    assert opportunity.status_code == 201, opportunity.text
    opp = opportunity.json()
    confirm = primary.post(f"/api/workspace/opportunities/{opp['id']}/confirm",
                           json={'requirements': [{'text': 'Review migrations', 'quote': 'Review migrations'}]},
                           headers={'If-Match': '"1"'})
    assert confirm.status_code == 200, confirm.text
    draft_resp = primary.post('/api/workspace/resumes', json={
        'opportunity_id': opp['id'], 'title': 'Resume',
        'sections': [{'id': 'experience', 'heading': 'Experience',
                      'original_text': 'Shipped a reviewed migration.', 'fact_ids': [fact['id']]}]})
    assert draft_resp.status_code == 201, draft_resp.text
    draft = draft_resp.json()
    patch = primary.patch(f"/api/workspace/resumes/{draft['id']}", json={
        'sections': [{'id': 'experience', 'heading': 'Experience',
                      'original_text': 'Shipped a reviewed migration.',
                      'selected_text': 'Shipped a reviewed migration.',
                      'fact_ids': [fact['id']], 'decision': 'keep'}]},
        headers={'If-Match': f'"{draft["revision"]}"'})
    assert patch.status_code == 200, patch.text
    ready = patch.json()
    assert ready['data']['gate']['ready'] is True
    for kind, record_id in (('evidence', fact['id']), ('opportunities', opp['id']), ('resumes', draft['id'])):
        assert secondary.get(f'/api/workspace/{kind}/{record_id}').status_code == 404
        assert secondary.get(f'/api/workspace/{kind}').json() == []
    response = primary.post(f"/api/workspace/resumes/{draft['id']}/candidate", json={},
                            headers={'If-Match': f'"{ready["revision"]}"'})
    assert response.status_code == 503 and 'renderer_unavailable' in response.text
    assert workspace_store.list_records(1, 'resume_candidate') == []
    assert primary.get(f"/api/workspace/resumes/{draft['id']}/download").status_code == 409


@pytest.mark.no_auth_override
def test_mounted_discovery_to_role_requires_exact_current_copy_and_separate_confirmation(monkeypatch):
    """The handoff never confers approval, assumes a full JD, or trusts another owner's IDs."""
    from datetime import datetime, timedelta, timezone
    from forge_resume import workspace_discovery as discovery, workspace_store as store

    clock = datetime(2026, 11, 30, 9, tzinfo=timezone.utc)
    monkeypatch.setattr(discovery, 'now', lambda: clock)
    monkeypatch.setattr(store, 'now', lambda: clock.isoformat())
    auth.bootstrap_owner('owner', 'integration-strong-pass')
    auth.create_user('other', 'integration-strong-pass')
    primary, secondary = TestClient(app), TestClient(app)
    for client, name in ((primary, 'owner'), (secondary, 'other')):
        assert client.post('/api/auth/login', json={
            'username': name, 'password': 'integration-strong-pass'}).status_code == 200
    base = '/api/workspace'
    source = primary.post(f'{base}/discovery/sources', json={
        'name': 'Typed listings', 'capability': 'manual_import', 'enabled': True}).json()
    raw_text = 'FIXTURE ONLY: Own cross-team API rollout.\nRemote in India.'
    listing = {'raw': raw_text, 'title': 'Technical Program Manager', 'employer': 'Example',
               'requisition_id': 'FIXTURE-1', 'apply_url': 'https://example.test/job/1'}

    def run(key, value=listing):
        response = primary.post(f'{base}/discovery/sources/{source["id"]}/runs', json={
            'run_key': key, 'outcome': 'succeeded', 'listings': [value]})
        assert response.status_code == 201, response.text

    run('synthetic-run-001')
    group = primary.get(f'{base}/discovery/groups').json()[0]
    raw_id = group['variants'][0]['raw_listing_id']
    selected = primary.get(f'{base}/discovery/listings/{raw_id}/evaluate').json()
    body = {'title': selected['title'], 'company': selected['employer'], 'jd': selected['raw'],
            'url': selected['apply_url'], 'lens': 'technical-program-manager',
            'requirements': [{'text': 'Own API rollout', 'quote': 'Own cross-team API rollout'}],
            'discovery_raw_listing_id': raw_id, 'discovery_version': selected['version'],
            'discovery_sha256': selected['sha256']}
    assert primary.get(f'{base}/opportunities').json() == []
    assert secondary.get(f'{base}/discovery/listings/{raw_id}/evaluate').status_code == 404
    assert secondary.post(f'{base}/opportunities', json=body).status_code == 404
    assert primary.post(f'{base}/opportunities', json={**body, 'discovery_sha256': None}).status_code == 422
    assert primary.post(f'{base}/opportunities', json={**body, 'jd': raw_text + 'edited'}).status_code == 422
    assert primary.post(f'{base}/opportunities', json={**body, 'lens': 'forward-deployed-engineer'}).status_code == 422
    assert primary.get(f'{base}/opportunities').json() == []

    created = primary.post(f'{base}/opportunities', json=body)
    assert created.status_code == 201, created.text
    role = created.json()
    assert role['data']['status'] == 'unconfirmed' and role['data']['requirements'] == []
    assert role['data']['jd']['text'] == raw_text
    assert role['data']['discovery_origin']['raw_listing_id'] == raw_id
    assert role['data']['discovery_origin']['version'] == selected['version']
    assert role['data']['discovery_origin']['sha256'] == selected['sha256']
    assert role['data']['url_fetched'] is False
    assert secondary.get(f'{base}/opportunities/{role["id"]}').status_code == 404
    assert primary.post(f'{base}/opportunities/{role["id"]}/confirm', json={
        'requirements': body['requirements']}).status_code == 428
    confirmed = primary.post(f'{base}/opportunities/{role["id"]}/confirm', json={
        'requirements': body['requirements']}, headers={'If-Match': '"1"'})
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()['data']['status'] == 'confirmed'
    assert confirmed.json()['data']['requirements'][0]['quote'] == 'Own cross-team API rollout'

    run('synthetic-run-002', {**listing, 'raw': raw_text + '\nEdited in source.'})
    assert primary.post(f'{base}/opportunities', json=body).status_code == 409
    fresh = primary.get(f'{base}/discovery/listings/{raw_id}/evaluate').json()
    assert fresh['version'] == selected['version'] + 1 and fresh['evaluation_block'] is None
    current = {**body, 'jd': fresh['raw'], 'discovery_version': fresh['version'],
               'discovery_sha256': fresh['sha256']}
    clock += timedelta(days=4)
    assert primary.get(f'{base}/discovery/listings/{raw_id}/evaluate').json()['evaluation_block']
    assert primary.post(f'{base}/opportunities', json=current).status_code == 409
    run('synthetic-run-003', {**listing, 'raw': fresh['raw']})
    assert primary.post(f'{base}/opportunities', json=current).status_code == 201
    closed = primary.post(f'{base}/discovery/groups/{group["id"]}/close', json={
        'note': 'No longer considering'}, headers={'If-Match': f'"{group["revision"]}"'})
    assert closed.status_code == 200, closed.text
    assert 'closed' in primary.get(f'{base}/discovery/listings/{raw_id}/evaluate').json()['evaluation_block']
    assert primary.post(f'{base}/opportunities', json=current).status_code == 409
