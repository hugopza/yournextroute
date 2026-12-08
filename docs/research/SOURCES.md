# SOURCES.md - Job and company source research (T-002)

Research date: 2026-12-08. All "Verified" examples were fetched live on this date from a
Windows machine with a plain `User-Agent: Mozilla/5.0 (compatible; yourNextRoute-research)`
and no credentials. "Not fetched" means I did not (or could not) confirm it; treat as unknown.
Job counts change daily; they only demonstrate that the endpoint answered.

Legend for access: API = official/documented API; ATS = public ATS job-board JSON/XML/RSS;
HTML = public pages (only where robots/ToS allow); ALERT = email alerts; MANUAL = links/manual only.

## 1. Summary table

| Source | Status | Access | Ireland tech coverage | Cost | Verdict |
|---|---|---|---|---|---|
| Greenhouse boards API | VERIFIED | ATS (JSON, no auth) | High (Stripe, Intercom, Datadog, MongoDB, Tines, Flipdish) | Free | MVP #1 |
| Ashby posting API | VERIFIED | ATS (JSON, no auth) | High (OpenAI, Notion, Wayflyer, Workhuman) | Free | MVP #1 |
| Lever postings API | VERIFIED (works; no IE hit found) | ATS (JSON) | Medium | Free | MVP #2 |
| Hacker News Who is Hiring | VERIFIED | API (Algolia + Firebase) | Low (few Dublin posts) | Free | MVP #3 (optional) |
| Personio XML | VERIFIED | ATS (XML) | Medium (DACH-origin, Dublin offices exist) | Free | Phase 2 |
| Recruitee `/api/offers/` | VERIFIED (per-company subdomain) | ATS JSON | Low/medium | Free | Phase 2 |
| Teamtailor `/jobs.rss` | VERIFIED | ATS RSS | Low/medium | Free | Phase 2 |
| Workable v3 jobs (POST) | VERIFIED (undocumented-ish) | ATS JSON | Medium | Free | Phase 2, fragile |
| SmartRecruiters Posting API | VERIFIED | ATS JSON | Medium (large corporates) | Free | Phase 2 |
| Remotive API | VERIFIED | API | Remote only, not IE specific | Free, attribution | Optional |
| Arbeitnow API | VERIFIED | API | Mostly DE/EU | Free, attribution | Optional |
| Adzuna API | PARTIAL (endpoint exists, needs key; IE support not confirmed) | API | Aggregator, potentially good for IE | Free tier w/ key (terms not read) | Investigate (T-follow-up) |
| LinkedIn Jobs | VERIFIED robots/ToS | MANUAL + ALERT | Very high | n/a | Manual only |
| Indeed IE | robots VERIFIED | MANUAL + ALERT | Very high | n/a | Manual only |
| IrishJobs.ie / Jobs.ie | robots VERIFIED | MANUAL + ALERT | High | n/a | Manual/alerts |
| Wellfound | robots VERIFIED | MANUAL | Medium (startups) | n/a | Manual only |
| Welcome to the Jungle | robots VERIFIED | MANUAL | Low for IE | n/a | Manual only |
| gradireland.com | robots VERIFIED (allow all) | HTML (unverified ToS) / MANUAL | High for grad programmes | n/a | Manual links; HTML needs ToS check |
| Silicon Republic jobs | robots VERIFIED (Crawl-delay 5) | MANUAL | Medium | n/a | Manual |

## 2. ATS public job-board APIs (best signal, legitimate, per-company)

These are intentionally public endpoints used by companies' own careers pages. They are
per-company: the connector needs a company -> (ats, board_id) mapping. No auth, no documented
hard rate limits for reads; use polite polling (every 6h as in spec, ETag/If-Modified-Since where
supported, jittered requests, backoff on 429/5xx). Maintainability is good (stable, versioned).
Risk: a company may migrate ATS (board disappears -> 404; must not mark jobs expired on 404/5xx
alone, per spec 6.2), and payloads can be large (OpenAI Ashby board = 14.7 MB).

### 2.1 Greenhouse - VERIFIED
- Endpoint: `GET https://boards-api.greenhouse.io/v1/boards/{board_token}/jobs` (add `?content=true`
  for HTML description; single job: `/jobs/{id}`).
- Fetched 2026-12-08: `.../boards/tines/jobs` HTTP 200 -> "Account Executive - French Speaking",
  Tines, "Dublin, Ireland (Hybrid)", updated 2026-11-27. Also `stripe` (738 jobs, 87 in Dublin; e.g.
  "Account Executive, Commercial Scaled Grower", Dublin), `intercom` (46 Dublin),
  `datadog` (22 Dublin/Amsterdam), `mongodb` (77 Dublin; "2027 - Software Engineer Intern, Dublin - 6
  Month Internship", 2026-12-03), `flipdish` ("AI Performance Marketing & Automation Manager",
  "Ireland - Dublin Hub (Hybrid)", 2026-12-08). `cloudflare` answered with 541 jobs, 0 Dublin.
- Fields: `id`, `internal_job_id`, `title`, `location.name` (free text), `absolute_url`, `updated_at`,
  `first_published`, `requisition_id`, `company_name`, `metadata`, `language`; `departments`/`offices`
  via `?content=true`. No pagination (full list in one response). No cursor; incremental =
  diff on `updated_at`/ids.
- Board id discovery: from careers page links `boards.greenhouse.io/{token}`, `job-boards.greenhouse.io/{token}`,
  or `?gh_jid=` query on the company's own domain (token still must be found in embed script
  `boards.greenhouse.io/embed/job_board?for={token}`). Verify by GET; 404 = wrong token.
- ToS/robots: public API intended for job-board embedding; I did not read ToS text (not fetched).

### 2.2 Ashby - VERIFIED
- Endpoint: `GET https://api.ashbyhq.com/posting-api/job-board/{board_name}` (`?includeCompensation=true` optional).
- Fetched 2026-12-08: `wayflyer` (11 jobs; "Manager, Business Development", Dublin, 2026-11-19),
  `workhuman` (12; "Senior Compensation Analyst - Maternity Leave Coverage", "Dublin, Ireland (HQ)",
  2026-11-19), `notion` (173; 34 Dublin, e.g. "Outcomes Architect Manager", 2026-10-23), `openai`
  (885; 25 Dublin, e.g. "Forward Deployed Engineer - Dublin", 2026-11-23).
- Fields: `id` (uuid), `title`, `department`, `team`, `employmentType`, `location`, `secondaryLocations`,
  `address.postalAddress`, `isRemote`, `workplaceType`, `publishedAt`, `jobUrl`, `applyUrl`, `isListed`,
  description HTML/plain. Single response, no pagination.
- Board id discovery: `https://jobs.ashbyhq.com/{board_name}` in careers page links/iframes.

### 2.3 Lever - VERIFIED (API works; no Ireland-based company confirmed)
- Endpoint: `GET https://api.lever.co/v0/postings/{company}?mode=json` (supports `skip`, `limit`,
  `location=`, `team=`, `commitment=` filters). EU-hosted tenants use `api.eu.lever.co`
  (my test of spotify there returned 404, so a company is on exactly one region).
- Fetched: `spotify` 104 postings, e.g. an intern posting ("summer internships ... last day to apply
  February 4th, 2027"), `palantir` 303. Neither had Dublin in `categories` at fetch time. I probed
  hotjar, glofox, workhuman, tines, fenergo, flipdish, kargo, intercom, netflix on Lever: all 404
  (not on Lever under that slug). I did NOT find a verified Dublin-hiring Lever company; the
  connector is verified generically only.
- Fields: `id`, `text` (title), `categories{location,team,commitment,department}`, `country`,
  `workplaceType`, `createdAt` (ms epoch), `hostedUrl`, `applyUrl`, `descriptionPlain`, `lists`.
- Board id discovery: `jobs.lever.co/{company}` links on careers page.

### 2.4 Personio - VERIFIED (XML)
- Endpoint: `GET https://{company}.jobs.personio.de/xml` (also `.personio.com`, `?language=en`).
- Fetched: `personio.jobs.personio.de/xml` HTTP 200 text/xml; a Personio position lists offices
  Munich/Dublin/Berlin (`<office>`, `<additionalOffices>`, `<name>`, `<department>`, `<createdAt>`).
- Fields: `id`, `subcompany`, `office`, `additionalOffices`, `department`, `recruitingCategory`,
  `name`, `jobDescriptions`, `employmentType`, `seniority`, `schedule`, `yearsOfExperience`, `createdAt`.
- Discovery: careers page uses `{company}.jobs.personio.de/job/{id}`.

### 2.5 Recruitee - VERIFIED
- Endpoint: `GET https://{company}.recruitee.com/api/offers/` (JSON `offers[]`). The generic
  `api.recruitee.com/c/{id}/offers` returned 401 (needs auth; do not use).
- Fetched: `bunq.recruitee.com` -> "Product Owner - Reporting", Amsterdam, published 2026-12-03.
  Fields: `title`, `location`, `published_at`, `careers_url`, `department`, `description`. Not verified for an IE company.

### 2.6 Teamtailor - VERIFIED (RSS on company's own careers domain)
- Endpoint: `GET https://{careers-domain}/jobs.rss`. Fetched `career.teamtailor.com/jobs.rss` (HTTP 200,
  application/rss+xml) -> "Web Content Lead, SEO and AEO", pubDate 2026-12-07. Items carry `tt:` location
  extension. Official Teamtailor API requires a company-issued token (not usable for third parties).
  No IE company verified. The slug host `{x}.teamtailor.com` 404s unless the company enabled it.

### 2.7 Workable - VERIFIED but not a documented public contract
- Endpoint seen working: `POST https://apply.workable.com/api/v3/accounts/{account}/jobs` with JSON body
  `{"query":"","location":[],"department":[],"worktype":[],"remote":[]}`; response `{total, results[], nextPage}`.
- Fetched `huggingface` -> total 9; "Senior Software Engineer, Bot Detection (Client-Side & Signals) -
  EMEA Remote", France, 2026-11-20. Official Workable API needs an account token. Risk: this is the
  endpoint Workable's own widget uses; could change without notice. Mark "use with caution; fallback = manual".

### 2.8 SmartRecruiters - VERIFIED
- Endpoint: `GET https://api.smartrecruiters.com/v1/companies/{companyId}/postings?limit=100&offset=0&country=ie`
  (documented public Posting API; paginated with `offset`/`limit`, `totalFound`).
- Fetched `smartrecruiters` company -> "Senior Engineering Operations Specialist (Delivery Coaching)",
  Poland remote, released 2026-12-02. `Visa` with `country=ie` returned 0 (so filter works but IE
  coverage depends on the company). Fields: `id`, `name`, `releasedDate`, `location{city,country,remote}`, `refNumber`.

### 2.9 How to discover a company's ATS/board id (legit, manual-assisted)
1. Open the company's careers page; look at the apply-button/iframe/outbound URLs:
   `boards.greenhouse.io/{t}`, `job-boards.greenhouse.io/{t}`, `jobs.lever.co/{t}`, `jobs.ashbyhq.com/{t}`,
   `{t}.jobs.personio.de`, `{t}.recruitee.com`, `apply.workable.com/{t}`, `careers.smartrecruiters.com/{t}`,
   `{t}.teamtailor.com`.
2. Programmatic: fetch the careers page (only if its robots.txt allows), regex the above patterns.
3. Guess-and-verify slug candidates (company name, lowercased) against each ATS endpoint; accept only on HTTP 200
   with a JSON shape match AND matching company name (e.g. Greenhouse `company_name`); show to user for approval
   (spec 6.3). My probes show wrong guesses simply 404 (wayflyer slug on Greenhouse = 404, correct on Ashby).
4. Store `{company_id, ats, board_id, verified_at, last_http_status}`.

## 3. Aggregators / APIs (non-ATS)

### 3.1 Hacker News "Ask HN: Who is hiring?" - VERIFIED
- Monthly thread by user `whoishiring` (Firebase `https://hacker-news.firebaseio.com/v0/user/whoishiring.json`
  lists story ids; "posted at 11 AM Eastern on the first weekday of every month").
- Algolia: `GET https://hn.algolia.com/api/v1/search_by_date?query="Ask HN: Who is hiring"&tags=story,author_whoishiring`
  -> fetched 2026-12-08: "Ask HN: Who is hiring? (December 2026)", created 2026-12-01, id 50716606 (Nov id 50338728).
  Comments: Firebase `/v0/item/{id}.json` (`kids`; Dec thread = 242 top-level comments) or
  `search?tags=comment,story_{id}&query=Dublin` -> 1 Dublin-related hit ("VENNE | Multiple senior roles ... London (UK)"),
  i.e. Irish/junior coverage is thin. Free text only: parsing title/company needs heuristics ("Company | Role | Location | ...").
  Cost free; Algolia rate limit documented as ~10,000 req/h/IP (from memory, not re-verified); Firebase unmetered.
  Incremental by `created_at_i`/new item ids. Low coverage for IE juniors, useful for startups.

### 3.2 Remotive - VERIFIED (remote only)
- `GET https://remotive.com/api/remote-jobs?category=software-dev&limit=N`. Fetched: "Tier III Service Desk Engineer",
  Unio Digital, 2026-12-07. Quoted constraint (response field `0-legal-notice`): "Please do not submit
  Remotive jobs to third Party websites, including ... LinkedIn Jobs. Please link back to the URL found on
  Remotive AND mention Remotive as a source ... Jobs displayed are delayed by 24 hours". Keep attribution; respect frequency (their docs ask
  max a few calls/day - not re-fetched). Useful only for remote roles; EU residency filters must be applied by us.

### 3.3 Arbeitnow - VERIFIED
- `GET https://www.arbeitnow.com/api/job-board-api?page=N` (300 per page, `links.next`, hourly refresh).
  Fetched: "Senior Software Engineer, C++", Ninjaone, Berlin, created_at 1796723721 (epoch). Terms in `meta`: "free public API ...
  please do not abuse. I would appreciate linking back to the site." Mostly DE/EU; weak for IE.

### 3.4 Adzuna - PARTIAL
- `https://api.adzuna.com/v1/api/jobs/{country}/search/{page}` needs `app_id`/`app_key` (unauthenticated call returns HTTP 400).
  Developer portal reachable (`developer.adzuna.com`). I did not register or read ToS; whether `ie` is supported and
  attribution/caching limits are UNVERIFIED. Candidate generic aggregator for Irish coverage; follow-up task.

### 3.5 Other free boards (not tested)
Jooble API (key), The Muse, Himalayas, RemoteOK (ToS requires attribution) - not fetched; do not rely.

## 4. Job portals (no legitimate bulk automation: MANUAL/ALERT)

For every portal below, store the saved-search URL as a "manual source" and parse email alerts the user
subscribes to with their own account (section 8). Do not scrape, no headless browser, no fake accounts.

- LinkedIn Jobs - robots.txt fetched; quote: "The use of robots or other automated means to access LinkedIn without
  the express permission of LinkedIn is strictly prohibited. See https://www.linkedin.com/legal/user-agreement."
  No public job API for third parties (Job Posting API is for ATS partners). MANUAL + email alerts only.
  No profile/contact scraping (spec 5.3).
- Indeed Ireland (`ie.indeed.com`) - robots.txt fetched (200); it Disallows paths such as `/jobs/*?q=*&`-style query pages for
  generic crawlers and various API paths (`/api/getrecjobs`); Indeed's former Publisher API is not
  available to new users (from knowledge, NOT verified in this session). ToS prohibits scraping (not fetched). MANUAL + alerts.
- IrishJobs.ie and Jobs.ie - same operator (identical robots.txt, "last updated 25 03 26"). robots has per-agent
  blocks (`Disallow: /` for named crawlers, `Disallow: /jobs/permanent` etc. for `*`). No public API found. MANUAL + alerts (both
  offer email job alerts; not verified in-session).
- Wellfound - robots: `Disallow: /_jobs/`, `/*?role=*`, `/*?jobId=*` etc. Requires login for most; ToS not fetched. MANUAL.
- Welcome to the Jungle - robots: `disallow: */jobs?query=*`, `Disallow: /*?`. Search results are off-limits; company
  pages with allowed paths exist but WTTJ coverage in Ireland is small. MANUAL.
- gradireland.com - robots.txt `User-agent: * Allow: /` (fetched). Important for graduate programmes and employer
  directory; no API found; ToS not read -> treat as MANUAL links and a "check ToS then maybe low-frequency HTML"
  follow-up. Sitemap: `gradireland.com/sitemap/sitemap-index.xml` exists per robots.
- Silicon Republic jobs - robots: `Crawl-delay: 5`, some bots blocked; ToS not read. MANUAL.
- Other candidates (NOT fetched, unverified): Irish Tech Jobs lists, IDA Ireland client lists, university career portals, Dogpatch Labs
  / NDRC / Enterprise Ireland portfolio pages, company "graduate programme" pages (each = company careers page connector).

## 5. Company discovery (no openings required)

| Source | Status | Access | Notes |
|---|---|---|---|
| TechIreland (`techireland.org`) | robots fetched (allows `*`, blocks only preview/prefs paths); directory content not fetched | HTML (check ToS) / MANUAL | Best Irish startup directory (sector, stage, size). No API confirmed. |
| Enterprise Ireland | robots fetched (`Allow: /`) | HTML (ToS not read) | Client/innovation-showcase listings; manual curation first. |
| CRO open data (`opendata.cro.ie`) | portal reachable (CKAN 2.9.16) | Official open data (CKAN API) | Registered-company records (name, number, status, address). No size/sector/contacts; `www.cro.ie` is behind a Cloudflare challenge (403), so do NOT automate the website; use the open-data portal only. Licence not read. |
| Wikidata SPARQL | PARTIAL: endpoint answered a trivial query; Dublin-HQ company query timed out (502/timeout seen) | API (CC0) | Good for website/HQ/industry on notable companies; unreliable for startups; cache results, 60s query limit. |
| Crunchbase | NOT fetched | API paid (Enterprise; basic tier limited) | Avoid for MVP due to cost. Alternatives: Dealroom (paid), Wikidata, TechIreland, manual list. |
| Company sites / careers pages | n/a | HTML (robots per site) | Source of ATS id (2.9), team/about pages, `mailto:` and `contact` addresses. |
| Dogpatch Labs, NDRC, Silicon Docks lists | NOT fetched | MANUAL | Portfolio pages; user-curated import (CSV). |

### Legitimate contacts
- Allowed: names/titles from the company's own "team/about/leadership" page; email addresses the company publishes
  (`mailto:`, careers@, jobs@, contact pages); press releases; the user's own LinkedIn tab (manual, user copies URL).
- Each contact record stores `source_url`, `retrieved_at`, `confidence` (published | inferred | user-entered).
- Not allowed: LinkedIn scraping/enrichment, fake accounts, bypassing walls. Inferred emails (first.last@) must be labelled
  "inferred, unverified" and requires manual review; never SMTP-probe or send test emails (spec 5.3).
- Third-party enrichment (Hunter, Apollo, etc.) was NOT evaluated; legality (GDPR) and cost unknown.

## 6. Recommended MVP connectors (ranked)

1. **ATS connector family: Greenhouse + Ashby (one framework, two adapters)** - verified live for several Dublin-hiring
   companies (Stripe, Intercom, MongoDB, Tines, Flipdish via GH; Wayflyer, Workhuman, Notion, OpenAI via Ashby), free, no
   auth, stable JSON, official/public by design, includes graduate/intern roles (MongoDB "Software Engineer Intern, Dublin").
   Also covers the "companies" screen (company -> board id). Needs a seed list of companies (user-approved).
2. **Lever + SmartRecruiters (+ Personio XML/Recruitee/Teamtailor RSS as small adapters)** - same contract, cheap to add;
   Lever verified generically, no IE company confirmed yet.
3. **Hacker News Who is Hiring (Algolia/Firebase)** - zero auth, verified, startup flavour; thin for Ireland juniors but
   good to prove the "aggregator + text parsing" path. Alternative #3: Adzuna if a key is obtained and ToS allow IE usage.
Always available in parallel: manual URL import and email-alert parsing for LinkedIn/Indeed/IrishJobs/Jobs.ie/gradireland.

## 7. Connector contract sketch

```ts
interface Connector {
  id: string;                       // "greenhouse", "ashby", ...
  validateConfig(cfg): Result;      // e.g. {board_id}, live GET returns 200 + shape match
  capabilities: { incremental: boolean; paginated: boolean; cursorType?: "offset"|"page"|"timestamp"|"none" };
  fetch(cfg, cursor?): Promise<{ raw: unknown[]; nextCursor?: string; complete: boolean; etag?: string }>;
  normalize(raw, ctx): NormalizedJob;
}
// NormalizedJob (absent fields stay null; never invented)
{ source, source_job_id, canonical_url, apply_url, title, company_name, company_ref{ats,board_id},
  location_raw, country?, city?, workplace_mode?, employment_type?, seniority?, department?,
  description_html, description_text, posted_at?, updated_at?, first_seen_at, last_seen_at,
  tech_tags[], status: "open"|"unknown"|"closed", provenance{endpoint, fetched_at, http_status, payload_hash} }
```
- Incremental: none of the ATS endpoints support server-side "since"; do full fetch and diff on `id` + `updated_at` /
  `publishedAt` / `createdAt` (payload hash). HN: cursor = max `created_at_i`/item id. Arbeitnow: `page`. SmartRecruiters: `offset`.
- Close detection: job absent in N consecutive successful full fetches of a 200 response -> `closed`; any non-2xx/timeout = no state change.
- Country/city filtering is done by the platform after normalization (location strings are free text, e.g. "Dublin or Germany (Berlin or Remote)"); keep
  geography in user profile config so other countries work without code changes.
- Operational: per-source rate limit (min 1 req/s/host, global concurrency 2), timeouts 30s, exponential backoff with jitter,
  User-Agent identifying the app, metrics (fetched/new/updated/closed/errors/duration), per-source lock, error isolation.
- Dedup keys in order: (source, source_job_id) -> canonical_url -> company+title+location -> similarity. Same job on two sources keeps both provenances.

## 8. Fallback plan

1. **URL import**: user pastes a job URL; app fetches that single public page (if robots allows) and extracts JSON-LD `JobPosting`
   (schema.org) / Open Graph; LinkedIn/Indeed URLs are stored as bookmarks with user-entered fields only (no fetch).
2. **Manual entry**: form with the normalized fields; `source = manual`.
3. **Email alerts parsing** (Gmail, spec section 9): user subscribes to LinkedIn/Indeed/IrishJobs/Jobs.ie/gradireland alerts with own account;
   parse alert emails by sender into candidate jobs (title, company, link). Needs per-sender parser tests and resilience to template changes;
   parsing the user's own mailbox is permitted by user consent. Not tested in this research.
4. **Manual sources**: saved search URLs with a "review reminder" and last-checked date; CSV import for company lists.

## 9. Open items / not verified
- ToS text of Greenhouse, Ashby, Lever, Personio, SmartRecruiters, Workable, Adzuna, TechIreland, gradireland, Wellfound not read.
- Lever and Recruitee/Teamtailor: no Ireland-hiring company confirmed.
- Wikidata Dublin-HQ query and CRO CKAN dataset schema not confirmed.
- Algolia HN rate limit and Remotive call-frequency guidance quoted from memory/partial reads.
- Crunchbase pricing and Adzuna IE support not checked.
