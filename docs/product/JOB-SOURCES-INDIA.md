# Job sources for India: tested 2026-11-30

Live, read-only requests from this machine with an honest user-agent; no personal data sent. Results are a
snapshot: counts change daily. Board IDs for Greenhouse, Lever and Ashby were guesses, so a 404 means "not on that
system under that ID", not "no jobs".

## Results

| Source | How it works | Test result | Verdict |
|---|---|---|---|
| **freehire** (`freehire.me/api/v1/jobs/search`, `countries=in`) | Public JSON API, no key; aggregates ~50 ATS systems; MIT client in community-portals | "program manager", India, last 30 days: **~12,385**; TPM ~43,964; PM ~60,813 (API estimates). Real Indian employers: Biocon, BorgWarner, Tata Electronics, GIVA, GSPANN | **Best broad source.** Totals are loose full-text estimates; apply links route via freehire. Read its terms before enabling |
| **Greenhouse** (official Job Board API) | Public, documented, per employer | Razorpay 18 India / 5 PM-type; Rubrik 45 / 5; Databricks 59; Stripe 44; Airbnb 11. Postman, PhonePe, BrowserStack: not found under the guessed ID | **Use** for named employers |
| **Lever** (official Postings API) | Public, documented, per employer | Paytm 160 India / 30 PM-type; Meesho 59 / 15; Zeta 34 / 3; CRED 11 / 1. Jupiter, Dream11: not found | **Use** for named employers; strong for Indian startups |
| **Ashby** (official Posting API) | Public, documented, per employer | Sarvam 37 India / 5; OpenAI 11; Atlan 4; Notion 2 | **Use** for named employers |
| **Workday** (`*.myworkdayjobs.com/wday/cxs/...`) | Employer career-site JSON, undocumented | NVIDIA: **HTTP 429** (rate-limited at once) | Fragile; per-company career-page fetch only, after terms review |
| **Adzuna** (official API, has India) | Needs a free `app_id`/`app_key` | Without a key: HTTP 400 | **Use**, once you register a key |
| **JSearch** (RapidAPI; Google for Jobs data) / **SerpApi Google Jobs** | Paid API key | Not tested (no key) | Option for Naukri/LinkedIn-posted roles via Google's index |
| **Darwinbox, Keka, SuccessFactors** | Per-company career sites | Not tested: needs a company you name | Check per employer |
| **Naukri** | No public job-seeker API | robots.txt disallows `/alljobs/job/` and recruiter job paths | Don't scrape. Use **job-alert emails** |
| **iimjobs** | No public API | robots.txt has no job-specific rule, but terms still apply | Don't scrape. Use **job-alert emails** |
| **LinkedIn** | No public jobs API | robots.txt: `Disallow: /` for all bots; "crawling … without the express permission of LinkedIn is strictly prohibited" | Don't scrape. Use **job-alert emails** |

## "Scraper for job search": the names
- **Apify** (marketplace of ready scrapers, including Naukri and LinkedIn jobs), **Bright Data**, **ScraperAPI**,
  **Octoparse**, **Browse AI**: services that scrape the sites for you. The site's terms still apply. They
  typically use proxies to avoid blocks, which is what PRD OD-10 rules out.
- **Firecrawl** (AGPL; hosted version sends pages to their servers) and **Crawl4AI** (Apache-2.0, self-hosted):
  page readers. Fine for a single page you choose (a pasted JD link, an employer's careers page); not a way
  around a board's terms.
- **JobSpy** (MIT): Python scrapers for Indeed, Naukri, LinkedIn and others; impersonates app headers and suggests
  proxies.
- **Legitimate alternatives:** SerpApi Google Jobs or JSearch (paid APIs over Google's job index, which shows
  postings from Naukri, LinkedIn and company sites with source links), plus Adzuna.

## Recommended setup for India
1. **freehire** (broad, free) + **Adzuna** (free key) as the search layer.
2. **Greenhouse/Lever/Ashby** for named target employers (Paytm, Meesho, Razorpay, Sarvam and others tested above).
3. **Job-alert email import** for Naukri, iimjobs and LinkedIn (PRD OD-11 "imported alerts").
4. Optional, paid: **SerpApi or JSearch** if alerts miss too much.
5. **Crawl4AI** only for single pages you add. No board scraping.
