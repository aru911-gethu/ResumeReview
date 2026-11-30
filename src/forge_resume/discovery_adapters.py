"""UC-07: official job-board APIs and job-alert email parsing -> discovery listings.

Read-only public APIs only (Greenhouse, Lever, Ashby, freehire, Adzuna); no scraping, no proxies, no spoofed
headers. Alert emails are the user's own mail, pasted in; nothing is fetched from the boards they mention.
Field mappings: docs/product/usecases/UC-07-india-discovery.md.
"""

from __future__ import annotations

import email
import email.policy
import hashlib
import html
import json
import re
from datetime import datetime, timezone
from urllib.parse import unquote

from .config import settings
from .discovery_fetch import FetchError, safe_get

MAX_RAW_CHARS = 20_000
BOARD_MAX_BYTES = 12_000_000   # below the run body cap (16 MiB)
SEARCH_MAX_BYTES = 2_000_000
INDIA = re.compile(r"\b(india|bengaluru|bangalore|hyderabad|mumbai|pune|chennai|gurgaon|gurugram|noida|delhi|"
                   r"new delhi|kolkata|ahmedabad|jaipur|kochi|coimbatore|indore|chandigarh|trivandrum|"
                   r"thiruvananthapuram|mysuru|mysore|nagpur|vadodara|lucknow|bhubaneswar)\b", re.I)
CURRENCY = {"in": "INR", "gb": "GBP", "us": "USD", "de": "EUR", "fr": "EUR", "au": "AUD", "ca": "CAD", "sg": "SGD"}

HOSTS = {"greenhouse": "boards-api.greenhouse.io", "lever": "api.lever.co", "ashby": "api.ashbyhq.com",
         "freehire": "freehire.me", "adzuna": "api.adzuna.com"}
TERMS = {"greenhouse": "https://developers.greenhouse.io/job-board.html",
         "lever": "https://github.com/lever/postings-api",
         "ashby": "https://developers.ashbyhq.com/docs/public-job-posting-api",
         "freehire": "https://freehire.me",
         "adzuna": "https://developer.adzuna.com/docs/terms_of_service"}


def _text(value) -> str:
    """HTML (possibly entity-escaped) -> plain text."""
    if not isinstance(value, str):
        return ""
    raw = html.unescape(html.unescape(value)) if "&lt;" in value else html.unescape(value)
    raw = re.sub(r"<(br|/p|/li|/div|/h\d)[^>]*>", "\n", raw, flags=re.I)
    raw = re.sub(r"<[^>]+>", "", raw)
    return re.sub(r"[ \t]+", " ", re.sub(r"\n\s*\n+", "\n", raw)).strip()


def _location(label: str | None) -> list[dict]:
    label = (label or "").strip()
    if not label:
        return []
    return [{"label": label[:200], "country": "IN" if INDIA.search(label) else None}]


def _listing(*, title, employer, req, url, location, description, posted=None, updated=None, salary=None) -> dict:
    title = (title or "").strip()[:300] or "Untitled role"
    employer = (employer or "").strip()[:200] or "Unknown employer"
    raw = "\n".join(p for p in (title, employer, (location or "").strip(), _text(description)) if p)[:MAX_RAW_CHARS]
    item = {"raw": raw, "employer": employer, "title": title, "requisition_id": str(req)[:120] if req else None,
            "apply_url": url or None, "locations": _location(location),
            "posted_at": posted, "posted_at_basis": "source_field" if posted else None,
            "updated_at": updated, "updated_at_basis": "source_field" if updated else None}
    if salary:
        item["salary"] = salary
    return item


def _ms_date(value) -> str | None:
    if isinstance(value, (int, float)) and value > 0:
        return datetime.fromtimestamp(value / 1000, tz=timezone.utc).isoformat()
    return None


def fetch_listings(source: dict, *, get=None) -> dict:
    """Fetch one source's current listings through the safe fetcher (or `get` in tests)."""
    get = get or safe_get
    capability = source["capability"]
    host = HOSTS.get(capability)
    if host is None:
        raise FetchError("capability_not_fetchable")
    allowed = {host}
    board, query = source.get("board_id"), source.get("query")
    country = (source.get("country") or "in").lower()
    owner_employer = source.get("employer")

    # A complete employer board can be several MB (e.g. 200 postings with descriptions); searches stay small.
    limit = BOARD_MAX_BYTES if capability in ("greenhouse", "lever", "ashby") else SEARCH_MAX_BYTES

    def load(url, params=None):
        body = get(url, allowed_hosts=allowed, params=params, max_bytes=limit)
        try:
            return json.loads(body)
        except (ValueError, UnicodeDecodeError):
            raise FetchError("bad_json") from None

    if capability == "greenhouse":
        data = load(f"https://{host}/v1/boards/{board}/jobs", {"content": "true"})
        listings = [_listing(title=j.get("title"), employer=owner_employer or board, req=j.get("id"),
                             url=j.get("absolute_url"), location=(j.get("location") or {}).get("name"),
                             description=j.get("content"), updated=j.get("updated_at"))
                    for j in data.get("jobs", []) if isinstance(j, dict)]
        return {"listings": listings, "complete_snapshot": True}
    if capability == "lever":
        data = load(f"https://{host}/v0/postings/{board}", {"mode": "json"})
        listings = [_listing(title=j.get("text"), employer=owner_employer or board, req=j.get("id"),
                             url=j.get("hostedUrl"), location=(j.get("categories") or {}).get("location"),
                             description=j.get("descriptionPlain"), posted=_ms_date(j.get("createdAt")))
                    for j in (data if isinstance(data, list) else []) if isinstance(j, dict)]
        return {"listings": listings, "complete_snapshot": True}
    if capability == "ashby":
        data = load(f"https://{host}/posting-api/job-board/{board}")
        listings = [_listing(title=j.get("title"), employer=owner_employer or board, req=j.get("id"),
                             url=j.get("jobUrl"), location=j.get("location"),
                             description=j.get("descriptionPlain"), posted=j.get("publishedAt"))
                    for j in data.get("jobs", []) if isinstance(j, dict)]
        return {"listings": listings, "complete_snapshot": True}
    if capability == "freehire":
        data = load(f"https://{host}/api/v1/jobs/search",
                    {"q": query, "countries": country, "limit": 50, "posted_within_days": 30})
        listings = []
        for j in data.get("data", []):
            if not isinstance(j, dict):
                continue
            company = j.get("company")
            name = company.get("name") if isinstance(company, dict) else company
            listings.append(_listing(title=j.get("title"), employer=owner_employer or name or j.get("company_slug"),
                                     req=j.get("external_id") or j.get("slug"), url=j.get("apply_url"),
                                     location=j.get("location"), description=j.get("description"),
                                     posted=j.get("posted_at")))
        return {"listings": listings, "complete_snapshot": False}
    # adzuna
    if not settings.adzuna_app_id or not settings.adzuna_app_key:
        raise FetchError("adzuna_key_missing")
    data = load(f"https://{host}/v1/api/jobs/{country}/search/1",
                {"app_id": settings.adzuna_app_id, "app_key": settings.adzuna_app_key, "what": query,
                 "results_per_page": 50, "content-type": "application/json"})
    listings = []
    for j in data.get("results", []):
        if not isinstance(j, dict):
            continue
        salary = None
        if str(j.get("salary_is_predicted")) != "1" and (j.get("salary_min") or j.get("salary_max")):
            # Adzuna reports annual salaries in the country's currency; predicted figures are never copied.
            salary = {"min": j.get("salary_min"), "max": j.get("salary_max"),
                      "currency": CURRENCY.get(country), "pay_period": "year"}
        listings.append(_listing(title=j.get("title"), employer=owner_employer or (j.get("company") or {}).get("display_name"),
                                 req=j.get("id"), url=j.get("redirect_url"),
                                 location=(j.get("location") or {}).get("display_name"),
                                 description=j.get("description"), posted=j.get("created"), salary=salary))
    return {"listings": listings, "complete_snapshot": False}


# --- job-alert emails ------------------------------------------------------------------------

JOB_LINKS = [
    ("naukri", re.compile(r"https?://(?:www\.)?naukri\.com/(job-listings-[A-Za-z0-9-]*?-(\d{6,}))(?=[?&#\"'<>\s]|$)")),
    ("iimjobs", re.compile(r"https?://(?:www\.)?iimjobs\.com/(j/[A-Za-z0-9-]*?-(\d{4,}))(?=[?&#\"'<>\s/]|$)")),
    ("linkedin", re.compile(r"https?://(?:www\.)?linkedin\.com/(?:comm/)?(jobs/view/(\d{6,}))")),
]
CLEAN = {"naukri": "https://www.naukri.com/{}", "iimjobs": "https://www.iimjobs.com/{}",
         "linkedin": "https://www.linkedin.com/{}"}
_ANCHOR = re.compile(r"<a\b[^>]*?href\s*=\s*[\"']([^\"']+)[\"'][^>]*>(.*?)</a>", re.I | re.S)


def _job_link(url: str):
    decoded = unquote(unquote(html.unescape(url)))
    for board, pattern in JOB_LINKS:
        match = pattern.search(decoded)
        if match:
            return board, match.group(2), CLEAN[board].format(match.group(1))
    return None


def _email_body(text: str) -> tuple[str, bool]:
    """Return (body, is_html). Raw .eml (headers, blank line, body) is decoded; HTML parts are preferred."""
    head = text.lstrip()[:2000]
    if re.match(r"^[A-Za-z-]+: .+", head) and re.search(r"^(Content-Type|MIME-Version|Subject|From):", head, re.M | re.I) \
            and re.search(r"\r?\n\r?\n", head):
        msg = email.message_from_string(text.lstrip(), policy=email.policy.default)
        part = msg.get_body(preferencelist=("html", "plain"))
        if part is not None:
            content = part.get_content()
            return content, part.get_content_type() == "text/html"
    return text, bool(re.search(r"<a\b[^>]*href", text, re.I))


def parse_alert(text: str) -> dict:
    """Pull job postings out of a Naukri, iimjobs or LinkedIn job-alert email (pasted text or raw .eml)."""
    body, is_html = _email_body(text)
    found: dict[str, dict] = {}
    links_seen = 0
    unparsed = 0
    if is_html:
        marked = _ANCHOR.sub(lambda m: f"\n@@LINK@@{m.group(1)}@@{_text(m.group(2))}\n", body)
        lines = [l.strip() for l in _text(marked.replace("@@LINK@@", "\n@@LINK@@")).split("\n")]
        lines = [l for l in lines if l]
        for i, line in enumerate(lines):
            if not line.startswith("@@LINK@@"):
                continue
            url, _, anchor = line[len("@@LINK@@"):].partition("@@")
            job = _job_link(url)
            if job is None:
                continue
            links_seen += 1
            board, number, clean = job
            key = f"{board}:{number}"
            if key in found:
                continue
            nxt = next((l for l in lines[i + 1:i + 3] if not l.startswith("@@LINK@@")), "")
            title = anchor.strip()
            if not title:
                unparsed += 1
                continue
            found[key] = _listing(title=title, employer=nxt, req=key, url=clean, location=None,
                                  description=f"{title}\n{nxt}")
    else:
        lines = [l.rstrip() for l in body.splitlines()]
        for i, line in enumerate(lines):
            for url in re.findall(r"https?://\S+", line):
                job = _job_link(url)
                if job is None:
                    continue
                links_seen += 1
                board, number, clean = job
                key = f"{board}:{number}"
                if key in found:
                    continue
                block = []
                for prev in reversed(lines[:i]):
                    if not prev.strip():
                        break
                    if re.search(r"https?://", prev):
                        break
                    block.insert(0, prev.strip())
                if not block:
                    unparsed += 1
                    continue
                title = block[0]
                employer = block[1] if len(block) > 1 else ""
                location = block[2] if len(block) > 2 else None
                found[key] = _listing(title=title, employer=employer, req=key, url=clean, location=location,
                                      description="\n".join(block))
    return {"listings": list(found.values()), "links_seen": links_seen, "unparsed": unparsed}


def alert_run_key(text: str) -> str:
    return "alert:" + hashlib.sha256(text.encode("utf-8")).hexdigest()[:48]
