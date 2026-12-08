# COMPETITORS.md — Competitor and reuse research (T-001)

Access date for every source: **2026-12-08**. Method: page fetched via WebFetch (a summarizing fetcher, not raw HTML) or GitHub/npm public APIs. "Marketing claim" = said by the vendor's own page and not independently tested. No product was signed up for or used, so **nothing below is a hands-on verification of behaviour**; "verified" means "the page exists and states it".

## 1. Competitors

Legend: V = stated on official page fetched today. C = marketing claim / unverifiable (statistics, "AI-powered").

| Product | Reachable | What it is (per own page) | Notes |
|---|---|---|---|
| Teal — https://www.tealhq.com | **NO (HTTP 403 on /, /pricing)** | Tracker + resume builder + match scoring (third-party descriptions only) | Not verified from the official site. Third-party pricing conflicts (older $13/wk, $29/mo, $79/qtr; one aggregator says Nov 2026 change to annual only). Do not rely on prices. Sources: toolradar.com/tools/teal-hq, tealhq.com/post/teal-vs-ramped (search snippets) |
| Huntr — https://huntr.co/pricing | Yes (pricing page only) | Tracker, resume builder, AI tailoring, contacts, Chrome clipper | V: Free = 100 jobs, unlimited contacts, 2 tailored resumes; Pro $40/mo, $30/mo quarterly, ~$26.7/mo biannual |
| Simplify — https://simplify.jobs | Yes | Job board (indexed from career pages) + autofill extension (Copilot) + tracker + resume tailoring + "Autopilot" apply-on-your-behalf (paid credits) + networking; employer side | V: free tier has search, matches, autofill, tracker. Autopilot is auto-apply, opposite to our philosophy |
| LoopCV — https://loopcv.pro | Yes | Auto-apply (extension, ATS forms, **emails to recruiters**), job aggregation, email finder, tracker, CV tools | V: lists email finder + dynamic emails. C: "3x more interviews". Prices not on landing page (not verified) |
| ApplyHarbor — https://applyharbor.com | Yes | Job save + AI resume tailoring + tracker with resume version per application | No pricing shown on page. Thin page; features are generic |
| Applylane — https://applylane.co | Yes (by Safad Studio) | Tracker auto-filled by extension and **forwarded email** (Gmail filter); reply-rate insights by title/site/resume; ghost-job warnings; follow-up drafts; imports Huntr/Teal exports; does NOT auto-apply | V: Free forever (3 tailorings/mo etc.), Pro $12/mo or $59/yr. Closest in spirit to our email-tracking goal |
| Rolebound — https://rolebound.app | Yes (UK focus) | UK job board + CV/cover letter builder + **auto-apply** with credits + interview practice | V: free plan; Premium price not listed. Pilot stats on page are single-candidate (C) |
| JobWeave — https://jobweave.ai | Yes | "Job-search memory": Gmail scanner → per-job timeline, browser capture (Relay), resume tailoring from stored career facts, interview prep; prepares, user approves; does not submit | V: Free; Pro $29/mo (14-day trial, card). Very close to our "semi-automatic" stance |
| Offboard — https://www.offboard.co (found via search/Product Hunt listing; domain confirmed by fetch) | Yes | Aimed at laid-off workers: benefits tracker, career context, AI guide, "Application Packet" from a job link (tailored resume + cover letter + **a contact person** + ghost check + company notes), Chrome ext, Claude/ChatGPT/MCP | V: Free (1 packet), Pro $20/mo, 10 packets $25. Packet-with-contact is the closest feature to our differentiator |
| NextMove — https://nextmovefinder.com | Yes (landing, login-gated app) | CRM with **curated company catalog + watchlist**, daily scans of Greenhouse/Lever/Ashby/SmartRecruiters boards, lifecycle badges (New/Updated/Possibly Closed/Closed), pipeline | No pricing found. Validates the company-first + ATS-scan design. Page also seems Hebrew/English oriented |
| Linear — https://linear.app (UX only) | Yes | Product-dev tool; "purpose-built, designed for speed" | The page contained an instruction aimed at AI agents; ignored as irrelevant |

### Other competitors found (search-based, vendor claims unverified)

| Product | Source | What it claims |
|---|---|---|
| Fearless Job Search | producthunt.com/products/fearless-job-search-ai-job-outreach | Finds roles, surfaces decision-makers, drafts outreach in user's voice |
| DearHiringManager.io | producthunt.com/products/dearhiringmanager-io | Paste a job URL, get hiring manager name/email/LinkedIn; claims outreach doubles interviews (vendor stat, C) |
| Frontrunners.io | producthunt.com/products/frontrunners-io | AI agent to reach hiring managers directly |
| dm-the-boss | index.dodopayments.com/dm-the-boss | Finds hiring contacts, drafts emails, sends from user's Gmail after approval |
| Pathrise extension | chrome web store listing | Tracker + recruiter email lookup from employer DB |
| Sales-data tools (Apollo, Hunter, ZoomInfo) | apollo.io/insights, hunter.io | Contact/email finders; Apollo warns data goes stale in 30–90 days. Paid, built for sales, GDPR sensitive |

Only landing/Product Hunt snippets were read for these; none were opened or tested.

## 2. Feature matrix

Y = stated on official page; ~ = partial/indirect; - = not stated; ? = could not verify.

| Feature | Teal | Huntr | Simplify | LoopCV | ApplyHarbor | Applylane | Rolebound | JobWeave | Offboard | NextMove |
|---|---|---|---|---|---|---|---|---|---|---|
| Tracking / kanban | ? (known tracker) | Y | Y | Y | Y | Y | ~ | Y (timeline) | Y | Y pipeline |
| Contacts CRM | ? | Y (unlimited, free) | ~ networking | - | ~ recruiter notes | - | - | ~ recruiter msgs | ~ one contact/packet | - |
| Job discovery / aggregation | ? | - (clipper) | Y | Y | ~ save roles | - (clipper) | Y (UK) | - (capture) | - (paste URL) | Y (ATS scans) |
| Company discovery w/o openings | - | - | ~ company pages | - | - | - | - | - | ~ company notes | Y catalog/watchlist |
| Direct outreach messages | - | - | - | Y (emails to recruiters) | - | ~ intro/follow-up drafts | - | - | ~ contact in packet | - |
| CV tailoring + PDF | ? | Y (free PDF export) | Y | Y | Y | Y | Y | Y | Y | - |
| Email / Gmail tracking | ? | - | - | - | - | Y (forwarding) | - | Y (Gmail scanner) | - | - |
| Matching / scoring | ? | Y | Y | Y | - | ~ resume match | Y | - | ~ ghost check | - |
| Auto-apply | - | - | Y (paid) | Y | - | No | Y | No | - | - |
| Pricing | ? | Free; $40/mo | Free + paid | Free + paid | ? | Free; $12/mo | Free; Premium ? | Free; $29/mo | Free; $20/mo | ? |

Reading: the cells "company discovery without openings" and "direct personalized outreach" are sparsely populated among the ten reference products, but several smaller tools (section 1, other competitors) target exactly outreach. **We cannot claim the combination is unique**; the combination (jobs + company discovery + verified contacts + drafts + CRM + email tracking in one semi-automatic tool) is a hypothesis to test, not a proven gap.

## 3. Open-source reuse

Licenses and activity read from GitHub/npm APIs on 2026-12-08 (SPDX field). "Pushed" = last push date.

### 3.1 Application trackers (borrow ideas only)

| Project | License | Pushed | Decision |
|---|---|---|---|
| Gsync/jobsync https://github.com/Gsync/jobsync (tracker + AI, self-hosted, ~1.6k stars) | MIT | 2026-12-08 | Borrow ideas (schema, analytics). Do not fork: different stack/goals |
| FloChab/reqcore https://github.com/FloChab/reqcore | **AGPL-3.0** | 2026-06-22 | **Avoid** (copyleft; employer-side ATS) |
| OpenApply, JobTrac, others | MIT per search snippets, repos not opened | ? | Unverified; ignore for MVP |

### 3.2 Resume / CV and PDF

| Project | License | Pushed | Decision |
|---|---|---|---|
| JSON Resume schema https://github.com/jsonresume/resume-schema | MIT | 2026-06-12, **archived** | Use the schema as the data model basis (stable, widely tooled); extend with our own fields. Org repo https://github.com/jsonresume/jsonresume.org is MIT and active; `resumed` npm 7.1.0 MIT is a CLI renderer, optional |
| Reactive Resume https://github.com/Reactive-Resume/Reactive-Resume (moved from AmruthPillai) | MIT | 2026-12-07 | Borrow ideas: templates, editor UX. Full app is too heavy to embed; check template code licences individually if copying |
| RenderCV https://github.com/rendercv/rendercv | MIT | 2026-12-07 | Python/YAML -> Typst PDF. Optional sidecar for polished PDFs, but adds Python+Typst runtime. Borrow ideas |
| Typst https://github.com/typst/typst | Apache-2.0 | 2026-12-08 | Good PDF engine candidate (binary CLI, fast, deterministic). npm `typst` wrapper is 0.10.0-8 pre-release: prefer calling the CLI |
| WeasyPrint https://github.com/Kozea/WeasyPrint | BSD-3-Clause | 2026-12-08 | HTML/CSS -> PDF, Python. Good if templates are HTML; needs Python + native libs (painful on Windows) |
| Puppeteer https://github.com/puppeteer/puppeteer | Apache-2.0 | 2026-12-07 | **Recommended for MVP**: HTML/CSS template -> PDF in a Node stack, same template used for live preview; heavy (Chromium) but simplest |
| @react-pdf/renderer (npm 4.9.2) | MIT | n/a | Alternative: PDF from React without a browser; layout limits, preview differs from browser HTML |
| pdf-parse (Apache-2.0), mammoth (BSD-2-Clause) | permissive | n/a | Use as dependencies for importing PDF/DOCX CVs (extraction then LLM structuring; user must review) |

### 3.3 ATS job-board clients (public endpoints, no library needed)

Tested today with unauthenticated GET, HTTP 200 each:

| Source | Endpoint tested | Decision |
|---|---|---|
| Greenhouse Job Board API | `https://boards-api.greenhouse.io/v1/boards/{token}/jobs` | Own thin connector. Public, read-only |
| Lever Postings API | `https://api.lever.co/v0/postings/{company}?mode=json` (docs repo github.com/lever/postings-api, no licence declared) | Own connector |
| Ashby posting API | `https://api.ashbyhq.com/posting-api/job-board/{name}` | Own connector |
| SmartRecruiters | `https://api.smartrecruiters.com/v1/companies/{id}/postings` | Own connector (later) |

These are public documented job-board feeds; still check each vendor's terms and rate limits before heavy polling. Recruitee endpoint guessed returned 404 (not verified, skip). Scrapers like speedyapply/JobSpy (MIT, pushed 2026-11-20) scrape LinkedIn/Indeed etc.: **avoid** for the product (ToS risk, spec forbids bypassing LinkedIn controls); fine for ideas only.

### 3.4 Email, dedup, classification

- Parsing: `mailparser` MIT (npm 3.15.2) usable for eml/Gmail payloads. Gmail via official Google API client with a restricted-scope review needed for SaaS (see risks).
- Classification: no mature maintained open-source job-email classifier was found in this pass (not exhaustively searched). Recommendation: rules first (sender domain, ATS no-reply patterns, keywords) + LLM fallback with a "needs review" state; Applylane/JobWeave both keep interview/rejection under user approval, which matches the spec.
- Dedup: no dependency needed. Key = (normalized company, normalized title, location, canonical apply URL, ATS job id); fuzzy fallback with a small library (e.g. string similarity) if needed. Borrow nothing.

### 3.5 UI

| Project | License | Pushed | Decision |
|---|---|---|---|
| shadcn/ui https://github.com/shadcn-ui/ui | MIT | 2026-12-08 | **Use** (copy-in components, Tailwind; fits Linear-like minimalism, dark/light) |
| TanStack Table https://github.com/TanStack/table | MIT | 2026-12-07 | **Use** for Jobs/Companies tables |
| dnd-kit https://github.com/clauderic/dnd-kit | MIT (`@dnd-kit/core` 6.3.1; new `@dnd-kit/react` 0.5.3 is pre-1.0) | 2026-12-01 | **Use** `@dnd-kit/core`+sortable for kanban; keep keyboard sensors for accessibility |
| Atlassian pragmatic-drag-and-drop | Apache-2.0 (GitHub API returned NOASSERTION; LICENSE file exists, text not read here: confirm before use) | 2026-12-03 | Alternative, not needed |
| @hello-pangea/dnd (npm 18.0.1) | Apache-2.0 | n/a | Fallback if dnd-kit feels fragile |

### 3.6 Copyleft flags for a future SaaS
- AGPL: Reqcore (avoid). Mautic is flagged NOASSERTION (GPL-3.0 in practice, not verified): do not embed for outreach.
- GPL/AGPL code would force source disclosure for network use (AGPL) or distribution (GPL). Everything recommended above is MIT/Apache/BSD.
- Check transitive licences with a tool (e.g. `license-checker`) before the beta; Typst/Puppeteer are invoked as separate processes anyway.

## 4. Patterns worth adopting

1. **Packet per job/company** (Offboard): one entity that holds tailored CV, message draft, contact and notes. Matches spec "actions live inside job/company/application".
2. **Email forwarding / Gmail scan with approval** (Applylane, JobWeave): auto-create entries, hold interview/rejection for confirmation. Matches spec §9.
3. **CV version used per application** (ApplyHarbor, Huntr, Applylane insights by CV version): store which file/version was sent; later compute reply rate per version.
4. **Lifecycle badges for postings** (NextMove: New / Updated / Possibly Closed / Closed): cheap, useful.
5. **Ghost-job / stale-posting hints** (Applylane, Offboard): use posting age and repost detection, not crowd data.
6. **Company-first watchlist with ATS scanning** (NextMove) supports spec §5.3.
7. **Prepare, don't submit** (JobWeave, Applylane): positions us against Simplify/LoopCV/Rolebound auto-apply.
8. **Linear-like UX**: dense tables, keyboard shortcuts, command palette, minimal colour, status as text+colour.
9. Free-tier generosity is the norm (unlimited contacts at Huntr, unlimited tracking at Applylane): pricing power is in AI usage, not in tracking.

## 5. Risks

- **Contact data**: guessed emails are unverified (spec); sales databases (Apollo/Hunter) cost money and go stale in 30–90 days. MVP: official pages only, label confidence, no verification emails sent.
- **Privacy/GDPR (Ireland/EU)**: storing named business contacts is personal data; need lawful basis note, source+date per contact, deletion. Cold outreach to individuals: low volume, personalized, one-to-one, easy opt-out wording; not mass mailing (also avoids spam-reputation issues).
- **LinkedIn**: no scraping or automation (ToS); links and copy-to-clipboard only.
- **Gmail**: read scopes are "restricted"; a public SaaS requires Google OAuth verification and possibly a security assessment. Fine for personal/test-user beta (up to 100 test users, unverified app warning). Not verified in this pass; confirm against Google docs before beta.
- **Scraping job boards** (Indeed/LinkedIn): legal/ToS risk; prefer ATS public feeds, official APIs, RSS, user-added URLs.
- **LLM costs/hallucination**: CV tailoring must not invent facts: constrain to profile data, show diff, require review.
- **Market is crowded** for tracker+CV (many free tiers); the tracker alone is not a differentiator. Teal's current state unverified.

## 6. Cost notes (rough, not verified quotes)

- Hosting: local-first at zero cost for MVP. SQLite/Postgres local, no paid services.
- AI: per-application cost depends on model; budget by caching job-description extractions and using small models for classification. Add a usage counter in Settings (spec §5.7).
- PDF: Puppeteer/Typst local = free.
- Contact enrichment APIs: avoid in MVP.
- Competitor price anchors for a future paid plan: $12–$40/month (Applylane $12, Offboard $20, JobWeave $29, Huntr $30–40).

## 7. Conclusions and MVP decisions

1. Build our own tracker; reuse only UI libs (shadcn/ui, TanStack Table, dnd-kit). No open-source tracker is a good base.
2. Data model: JSON Resume as basis for profile/CV (MIT), HTML template -> PDF via Puppeteer for MVP (Typst as later option).
3. Job sources for MVP: Greenhouse, Lever, Ashby (and later SmartRecruiters) public feeds + manual URL/paste + RSS. No LinkedIn/Indeed scraping.
4. Company discovery without openings is the least served area among the ten references (NextMove partially). Start with: user-curated watchlist + ATS detection for company careers pages + official contact pages; contacts stored with source/confidence.
5. Differentiator hypothesis (to validate with the first user, not claimed unique): one flow "posted job OR company -> why it fits -> sourced contact -> personalized draft + tailored CV -> tracked in CRM with Gmail updates". Competing partial offerings exist (Offboard packets, LoopCV recruiter emails, Fearless/DearHiringManager/dm-the-boss).
6. Stay semi-automatic; it is also a safer positioning than Simplify/LoopCV/Rolebound auto-apply.
7. Avoid AGPL/GPL dependencies; re-run licence check before any beta.

## 8. Could not verify
- Teal (403 on official site; all info third-party).
- Pricing: ApplyHarbor, LoopCV, Rolebound Premium, NextMove (not on fetched pages).
- Hands-on behaviour of every product (no accounts created; page text only).
- Pragmatic-drag-and-drop license text; Reqcore/OpenApply/JobTrac details; the "other competitors" beyond Product Hunt/search snippets.
- Whether an open-source email classifier or company-contact dataset worth reusing exists (limited search).
- Google OAuth verification requirements for Gmail (from background knowledge, not fetched).
