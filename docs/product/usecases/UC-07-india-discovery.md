# UC-07 India job discovery: safe fetcher, official APIs and job-alert import

PRD refs: OD-01, OD-03, OD-04, OD-06, OD-10, OD-11 (imported alerts), JD-02 (safe fetch rules), OP-08.
Acceptance: DELIVERY-PLAN A11.2 (outage never closes jobs), A11.3 (read-only adapters, sources shown),
A11.4 (no proxies or spoofing; crawler off). Research: `docs/product/JOB-SOURCES-INDIA.md`.
Oracle: `tests/test_discovery_connectors.py`. Existing discovery tests stay unchanged.

## Safe fetcher (`src/forge_resume/discovery_fetch.py`)
`safe_get(url, *, allowed_hosts, params=None, timeout=15, max_bytes=2_000_000) -> bytes`, raising
`FetchError(code)`:
- `https` only (`scheme_not_allowed`); host must be in `allowed_hosts` exactly (`host_not_allowed`).
- Every address from `_resolve(host)` must be global (`ipaddress ... .is_global`), else `private_address`.
- Redirects: at most 3, each re-checked for scheme, host and address (`too_many_redirects` and the codes above).
- Responses over `max_bytes` → `too_large`; HTTP errors → `http_<status>`; timeouts → `timeout`; other
  network failures → `network_error`.
- Honest `User-Agent: forge-resume/0.1 (personal job search; local)`, no cookies, and **no proxies**: the
  opener ignores proxy environment variables. `_resolve` and `_open` are module functions so tests patch them.

## Adapters (`src/forge_resume/discovery_adapters.py`)
`fetch_listings(source_data, *, get=safe_get) -> {"listings": [ListingIn dicts], "complete_snapshot": bool}`.
| capability | Host | Request | Snapshot |
|---|---|---|---|
| `greenhouse` | boards-api.greenhouse.io | `/v1/boards/{board_id}/jobs?content=true` | complete |
| `lever` | api.lever.co | `/v0/postings/{board_id}?mode=json` | complete |
| `ashby` | api.ashbyhq.com | `/posting-api/job-board/{board_id}` | complete |
| `freehire` | freehire.me | `/api/v1/jobs/search?q={query}&countries={country}&limit=50&posted_within_days=30` | partial |
| `adzuna` | api.adzuna.com | `/v1/api/jobs/{country}/search/1?app_id&app_key&what={query}&results_per_page=50` | partial |
Each listing: `raw` (title, employer, location and plain-text description, HTML stripped, ≤ 20,000 chars),
`employer` (the source's `employer`, else the posting's company), `title`, `requisition_id` (the posting id),
`apply_url`, `locations` (`country: "IN"` when the label names India or an Indian metro, else none),
`posted_at` with `posted_at_basis: "source_field"` when the API gives a date. Adzuna salaries are copied only
when `salary_is_predicted` is not `"1"`. Adzuna keys come from `settings.adzuna_app_id` and
`settings.adzuna_app_key` (env `FORGE_ADZUNA_APP_ID`, `FORGE_ADZUNA_APP_KEY`); without them, `adzuna_key_missing`
is raised before any request.

## Sources (`workspace_discovery.py`)
- Capabilities gain `freehire` and `adzuna`. Fetchable: greenhouse, lever, ashby, freehire, adzuna.
  `career_page`, `crawler` and `other_board` can never be enabled (`CONNECTOR_BLOCK`).
- `SourceIn` gains `query`, `country` (ISO-2, default `in` for freehire/adzuna) and `acknowledge_terms`.
  `SourcePatch` gains `acknowledge_terms`. Board sources need `board_id`; search sources need `query` (422).
- Enabling a fetchable source needs `acknowledge_terms: true` (at create or before or with the patch), which
  records `terms_review: "acknowledged"` and `terms_acknowledged_at`. Without it: 409 `CONNECTOR_BLOCK`.
- `POST /api/workspace/discovery/sources/{id}/fetch` (no body): enabled and acknowledged fetchable sources only
  (`source_disabled` or `CONNECTOR_BLOCK` → 409). The fetch runs outside any store transaction. Success → a run
  with method `network_fetch`, `network_requests: 1` and the adapter's `complete_snapshot`; `FetchError` → a failed
  run with `error_code` = the code (listings untouched, nothing closed). Returns the run.
- Coverage state: a network source not acknowledged → `disabled_pending_terms_review`; acknowledged but off →
  `disabled`; otherwise as today.
- `capabilities()` keeps its existing keys and adds `fetchable_sources` (the five), `alert_email_import: true`
  and `terms_acknowledgment_required: true`.

## Job-alert email import
`POST /api/workspace/discovery/sources/{id}/alerts` on an enabled `manual_import` source, body
`{"text": <pasted email or raw .eml, ≤ 1 MB>}`. `discovery_adapters.parse_alert(text)` →
`{"listings", "links_seen", "unparsed"}`:
- Raw `.eml` (headers then a blank line) is decoded with the `email` package (multipart, quoted-printable,
  base64); HTML parts are preferred.
- Job links are found in the text after URL-decoding (tracking redirects often carry the real link as an
  encoded parameter): `naukri.com/job-listings-…-<digits>`, `iimjobs.com/j/…-<digits>`, `linkedin.com/(comm/)?jobs/view/<digits>`.
  `apply_url` is the clean job URL; `requisition_id` = `<board>:<digits>`.
- Title = the link's anchor text in HTML; in plain text, the nearest non-empty line above the link. Employer =
  the next line after the title when present, else `"Unknown employer"`. Duplicate job ids are kept once.
- The run uses method `alert_email`, `complete_snapshot: false`, and a run key derived from the text hash, so the
  same email imported twice is a replay.

## Screens
Discovery: new capabilities in the source form with query/country, a terms checkbox that links to each provider's
terms, a "Fetch now" button on enabled network sources, and an "Import job-alert email" box on manual sources.
