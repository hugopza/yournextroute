# Startups in Ireland - research notes (T-104)

Date of research: 2026-12-08. Dataset (local only, gitignored): `private/startups_ie.json`.
This file contains no person names or personal emails by design; those live only in the private dataset.

## 1. Goal

Curated list of Irish tech startups/scaleups (HQ or significant engineering team in Ireland) with short info and
verified contact routes, for a junior/graduate software engineer (Python/React; full stack, backend, frontend, AI, cloud).
Feeds the "Companies" feature (PRODUCT_SPEC 5.3), including speculative applications without a `job_id`.

## 2. Discovery sources (all consulted 2026-12-08)

| Source | Use |
|---|---|
| ThinkBusiness "Ireland's 100 hottest start-ups" (2026) and "Irish enterprise software and SaaS start-ups to watch in 2026" | Candidate names, city, one-line descriptions |
| Enterprise Ireland news / Start-Up Day 2026 directory (via search) | Confirmed Wrksense; HPSU context |
| Nucamp "Top 10 tech startups hiring junior developers in Ireland" (promotional) | Names only; not used as evidence |
| ATS boards already verified in SOURCES.md (Tines, Flipdish, Wayflyer, Workhuman, Intercom) | Seed set |
| Author's own knowledge of Irish scaleups (Fenergo, Poppulo, CarTrawler, Teamwork, Kneat, Keelvar...) | Candidate names only; every entry was then checked against the company's own site |

Not reached: TechIreland directory and Silicon Republic lists (not fetched in this pass; see gaps). LinkedIn was not browsed.

## 3. Methodology

1. ~80 candidate domains fetched once each (homepage, plain GET, identifying user agent, no CAPTCHA/bot-block bypass). Sites returning 403/429/DNS errors were dropped and recorded, not worked around.
   Candidates that were clearly not startups/scaleups or not Irish-relevant were removed (49 kept).
2. ATS detection: links to known ATS hosts found on homepage/careers pages, plus slug probes against the public endpoints
   (Greenhouse, Ashby, Lever incl. EU host, Personio XML, Workable v3, Recruitee). A slug hit alone was not accepted unless
   the board name or the careers page confirmed it (e.g. Pilot's `pilothq` board belongs to a US firm and was dropped).
3. Open roles in Ireland: count of postings whose location/office matches Ireland/Dublin/Cork/Galway/Limerick/Waterford,
   only when the board endpoint answered HTTP 200 and the board is linked from, or named after, the company.
4. Tech hints: keyword scan of job descriptions of Ireland-located (or, for Roadie/Evervault, all) engineering postings only.
5. Contacts: only emails literally published on the company's contact/about pages and only generic role addresses
   (info@, hello@, contact@, careers@, jobs@, engage@, an Irish office address). Sales/support/press addresses, placeholder
   addresses and per-employee addresses were excluded. Leaders (CEO/CTO/founder) come only from the company's own about/team/leadership
   page, with the page URL stored per contact. No email was guessed or inferred; `email` is null for every person.
6. `founded`, `size_hint`, `stage_or_funding` are null everywhere: no source was read that states them reliably. Fill via a cited source only.

## 4. Counts (2026-12-08)

| Metric | Count |
|---|---|
| Companies in dataset | 49 |
| With ATS detected (any type) | 26 (Greenhouse 7, Ashby 5, Lever 3, Personio 3, Workable 2, Teamtailor 2, other 4) |
| ATS public endpoint verified (Greenhouse/Ashby/Lever/Personio, answered 200 with a linked board) | 17 |
| With a verified Ireland-open-roles figure | 17 (11 of them with at least one opening; 99 Ireland-located postings in total, 46 of them Intercom) |
| With a published generic contact email | 20 |
| With at least one named leader (from official page) | 29 |
| With LinkedIn company URL found on own site | 43 |
| ATS unknown / not detectable by plain fetch | 23 (mostly JS-rendered careers pages or unlinked ATS) |

Explicit junior signal found: 1 engineering role (Wayflyer, "Graduate Software Engineer"). Most boards listed no junior/graduate
titles on the check date, so the list is better used for speculative/targeted outreach than as a junior-job feed.

## 5. How to refresh

- Re-run the ATS probes monthly (weekly for companies the user follows): endpoints in SOURCES.md section 2. Back off on HTTP 429 (Workable rate-limits quickly).
- Re-fetch about/contact pages quarterly; compare emails and leader titles; keep `verified_at` per contact and downgrade confidence after 6 months.
- Discovery: monthly pass over ThinkBusiness/Enterprise Ireland/TechIreland/Silicon Republic funding news; add companies with new rounds.
- Deduplicate by website domain; treat renames (Intercom's board is now titled "Fin") and acquisitions (Glofox, Workvivo) as attributes, not new companies.

## 6. Data-quality caveats

- City is HQ/main engineering site as stated by press lists or the company's own site; some companies are multi-site (Workhuman, Intercom).
- Cloudsmith is in Belfast (Northern Ireland); flagged in `city`. Decide whether "Ireland" in the product includes NI.
- Some companies are acquired (Glofox -> ABC Fitness, Workvivo -> Zoom, per their own sites); ownership of the others was not checked. Add an `acquired_by` note when known.
- Keyword "tech hints" reflect only the postings open on the check date, not the company's full stack.
- Protex AI: careers page links an Ashby board that returned 404 on the public API; Fenergo: Workable returned 429, openings not counted; Manna: Workable short links only.
- Teamwork has a Personio board with the same name but it is not linked from the official careers page (which references Comeet), so it was not counted.
- Not startups in a strict sense: Intercom, Workhuman, Fenergo, CarTrawler, Workvivo are scaleups/large; kept as hiring targets.
- Named leaders can be out of date; always show `source_url` and `verified_at`.
- Several sites block automated fetches (Cubic Telecom 403, Sonrai Analytics 403, Truata 403, Nuitee 429): excluded, not bypassed. robots.txt was not parsed programmatically; only one or a few public pages were fetched per site.

## 7. Product modelling recommendation

- Reuse the Companies entity (PRODUCT_SPEC 5.3) with `is_startup` (bool), `startup_stage` (nullable, cited), `hq_city`, `country`,
  `sectors[]`, `tech_hints[]` (with `source_url`), `junior_friendly_signal` (text + evidence URL) and `last_verified_at`.
  Filters: city, sector, tech, "has open roles in Ireland", "has ATS", "junior signal".
- Store the ATS identity as `company_sources(company_id, connector, token, verified_at, status)`; this directly feeds the Greenhouse/Ashby/Lever/Personio
  connectors (SOURCES.md section 7). Unverified tokens are saved as `pending_approval` (spec 6.3), never auto-enabled.
- Contacts as a separate table with `kind` (generic_email | person), `role`, `email` nullable, `source_url`, `verified_at`, `confidence`; inferred
  emails, if ever offered, must be a distinct `inferred` kind, labelled and requiring user review (spec 5.3).
- Spontaneous application flow: company page -> choose contact (generic first, named leader second) -> draft message; no `job_id` required.
- Seed the table from the private dataset through an import job rather than committing person data to the repo.
