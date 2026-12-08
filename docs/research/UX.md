# YourNextRoute - UX Spec (T-004)

Date: 2026-12-08. Audience: frontend implementers (React + Tailwind + shadcn/ui). Language of UI: English. Source: PRODUCT_SPEC.md sections 2, 4, 5, 8.
Note: Linear was studied from knowledge of its public product (sidebar, dense lists, status icons, Cmd+K, keyboard-first). Nothing here copies its brand, logo, colors or icon set.

## 1. Design principles and tokens

### 1.1 Principles
1. Under one minute: Overview answers "what's new, what's pending, who replied" without scrolling on a 1080p screen.
2. Dense but calm: compact rows (32-36px), few borders, no shadows except overlays, no decorative charts.
3. Keyboard first, mouse friendly: every action reachable via Cmd/Ctrl+K and a visible shortcut hint in tooltips.
4. Status = color + text (+ icon). Never color alone.
5. Human in control: AI proposes (dashed/"suggested" styling), user confirms. Every automatic change shows its origin (manual / Gmail / AI) and has Undo.
6. Context over modules: CV and message actions live inside Job / Company / Application, never in a separate "CV" area.
7. Honest data: unverified or inferred values are labelled, never styled like verified ones. Demo data carries a visible "Fictional demo data" banner/badge.
8. Minimal motion: 120-150ms fades/slides only; respect `prefers-reduced-motion`.

### 1.2 Color tokens (CSS variables, mapped to shadcn tokens)
Accent is a muted teal (differs from Linear's indigo). Contrast ratios computed with WCAG 2.x formula (script run 2026-12-08).

| Token | Light | Dark | Notes |
|---|---|---|---|
| --background | #FFFFFF | #0E0F11 | app canvas |
| --surface (sidebar, cards) | #FAFAFA | #16171A | |
| --surface-hover | #F4F4F5 | #1D1E22 | row hover |
| --border | #E5E5E5 | #2A2B30 | decorative; inputs use --border-strong |
| --border-strong (inputs, focus-less controls) | #8A8A8A | #6B6B73 | >= 3:1 non-text (3.45 on white) |
| --foreground | #171717 | #ECECEC | 17.9:1 / 16.2:1 |
| --muted-foreground | #525252 | #A1A1AA | 7.8:1 / 7.5:1 (7.0 on dark surface) |
| --subtle-foreground (placeholders, meta) | #6B6B6B | #8B8B94 | 5.3:1 / 5.3:1 (AA) |
| --accent | #0F766E | #2DD4BF | links, primary button, active nav marker |
| --accent-foreground (text on accent) | #FFFFFF | #0E0F11 | 5.5:1 / 10.3:1 |
| --ring (focus) | #0F766E | #2DD4BF | 2px ring + 2px offset, always visible |

Tailwind: define as CSS variables in `:root` and `.dark`; theme switch = class `dark` on `<html>`, default "system", persisted in settings.

### 1.3 Status pills (text label always shown)
Pill = 20px tall, radius 9999, 12px/500 text, leading 8px dot or lucide icon. All pairs pass AA (>= 4.5:1).

| Status (domain) | Light fg on bg | Ratio | Dark fg on bg | Ratio |
|---|---|---|---|---|
| Neutral: Saved, Closed, Withdrawn, New | #404040 on #F4F4F5 | 9.4 | #D4D4D8 on #232428 | 10.5 |
| Info: Preparing, Sent | #1D4ED8 on #EFF6FF | 6.2 | #93C5FD on #12203A | 9.0 |
| Positive: Replied, Interview, Offer, Verified | #15803D on #F0FDF4 | 4.8 | #4ADE80 on #11261A | 9.2 |
| Warning: Needs review, Inferred, Follow-up due | #92400E on #FEF3C7 | 6.4 | #FCD34D on #2A2008 | 11.1 |
| Negative: Rejected, Error, Expired | #B91C1C on #FEF2F2 | 5.9 | #F87171 on #2D1214 | 6.3 |
| AI / suggested | #6D28D9 on #F5F3FF | 6.5 | #C4B5FD on #20183A | 9.1 |

Application statuses map: Saved(neutral), Preparing(info), Sent(info), Replied(positive), Interview(positive), Offer(positive, bold), Rejected(negative), Withdrawn(neutral), Closed(neutral). Pair each with a distinct lucide icon (Bookmark, PenLine, Send, MessageSquare, CalendarClock, BadgeCheck, XCircle, Undo2, Archive) so color-blind users can distinguish.

Match score: number 0-100 plus a 3-level label (Strong >= 75, Possible 50-74, Weak < 50; thresholds configurable). Use the info/positive/neutral pill styles; never red for "weak" (it is not an error).

### 1.4 Typography, spacing, radius
- Font: Inter (variable, self-hosted via `@fontsource-variable/inter`, OFL license), fallback system-ui. Mono: ui-monospace for ids/log text.
- Scale (px/line-height): 11/16 micro labels (uppercase only in table headers, 0.04em), 12/16 meta and pills, 13/20 table body (default dense), 14/20 body, 16/24 section titles, 20/28 page titles, 28/32 metric numbers (tabular-nums). Weights 400/500/600 only.
- Spacing: 4px base (Tailwind default). Page padding 24px desktop, 16px mobile. Row height 36px (compact toggle 28px, comfortable 44px).
- Radius: 6px controls and pills-in-tables other than pill; 8px cards/popovers; 12px dialogs; 9999 pills/avatars.
- Elevation: none for cards (1px border); popover/dialog get one subtle shadow `0 8px 24px rgb(0 0 0 / .12)` (dark: border + `/ .5`).
- Icons: lucide, 16px in tables, 18px in nav, stroke 1.75.

## 2. App shell

```
+----------------------------------------------------------------------------+
| [=] YourNextRoute            [ Search or run a command...   Ctrl K ]  [+ New v] [Sync] [?] [theme] |
+--------+-------------------------------------------------------------------+
| Overview|  Page header: Title            [filters / view toggle]  [primary] |
| Jobs  12|  ---------------------------------------------------------------- |
| Companies|                                                                   |
| Applic. 3|                  page content                                     |
| Sources |                                                                    |
|  ----   |                                                                    |
| My Profile|                                                                  |
| Settings|                                                                    |
|         |                                                                    |
| (o) Local mode: syncs only while this app is open. Last sync 12 min ago      |
+--------+--------------------------------------------------------------------+
```

- Sidebar: 208px expanded, 56px icon-only (toggle `[`). Items: Overview, Jobs, Companies, Applications, Sources | My Profile, Settings (bottom group). Count badges only for actionable counts (new jobs, follow-ups due, sources needing approval). Active item: accent 2px left marker + surface-hover background + `aria-current="page"`.
- Go-to shortcuts (sequence, Linear-like): `g o` Overview, `g j` Jobs, `g c` Companies, `g a` Applications, `g s` Sources, `g p` Profile, `g ,` Settings.
- Top bar (48px): sidebar toggle, breadcrumb/page title, command-palette trigger (looks like a search field), "+ New" menu, Sync button, help (`?` opens shortcut cheat sheet), theme toggle.
- Global quick actions (also in palette and "+ New" menu): Add job (`n j`), Add company (`n c`), Log application (`n a`), Sync now (`s`). `c` is not used for creation to avoid collisions; `Esc` closes any overlay.
- Command palette (cmdk, `Cmd/Ctrl+K`): groups = Navigate, Create, Actions (context-aware: on a job: Save, Discard, Prepare application, Log sent), Recent items (jobs/companies/applications), Search results (debounced server search across jobs, companies, contacts, applications, 5 per group). Shows shortcut hints right-aligned. Empty query shows Recent + top actions.
- Local mode indicator (sidebar footer, always visible): state dot + text.
  - "Local mode - sync runs only while this app is open" (neutral).
  - "Syncing 3 of 7 sources..." (info, spinner, `aria-live=polite`).
  - "Last sync 12 min ago" / "Sync failed for 2 sources - View" (warning/negative, links to Sources).
  - Info popover explains: closing the app pauses discovery; missed runs catch up on next open (confirm behavior with the backend task).
- Toasts (sonner): bottom-right; every reversible change shows "Undo" for 8s. Errors persist until dismissed.
- Global banners (below top bar, dismissible only when non-blocking): "Fictional demo data" when seeded demo mode is on; "Gmail disconnected"; "AI provider key missing".

## 3. Screens

Common table behaviors (TanStack Table): sticky header, column visibility menu, sortable columns with `aria-sort`, saved views (tabs above table: All, Saved, Discarded, Expired + user views), multi-select via checkbox column with bulk bar, row focus with `j/k` or arrows, `Enter` opens detail, `x` toggles select, `/` focuses search, `f` opens filter menu, `e` edits, `Esc` back. Filter bar = chips (field, operator, value) with "Clear all"; filters persisted in URL query string so views are linkable.
Common states: Loading = skeleton rows (same row height, no spinner-only pages); Error = inline panel "Couldn't load X" + Retry + technical detail collapsed; Empty = one sentence, one primary action, one secondary link (never illustration-heavy).

### 3.1 Overview

```
Good morning. Last sync 12 min ago - 1 source needs attention          [Add job][Add company][Log application][Sync now]
+----------------+----------------+----------------+----------------+
| New matches    | Applications   | Human replies  | Interviews     |   period selector: 7d | 30d | All   (default 7d)
| 14  (+5 vs prev)| sent 6        | 2              | 1              |
+----------------+----------------+----------------+----------------+
| Needs your attention (7)                          | Recommended for you            |
| [!] 2 new emails to classify          Review >    | Junior Backend Eng - Acme*  82 |
| [>] Follow-up due: Foo Ltd (sent 7d ago) Draft >  | Graduate SWE - Bar*         78 |
| [CV] 1 tailored CV waiting for review    Open >   | ...                  View all >|
| [+] 3 companies suggested   [S] 1 source to approve|                                |
+---------------------------------------------------+--------------------------------+
| Pipeline: Saved 8 > Preparing 3 > Sent 6 > Replied 2 > Interview 1 > Offer 0  (click segment = filtered Applications) |
| Sync & errors: Source A ok 12m | Source B FAILED 2h (HTTP 403) [Retry]                                         |
+--------------------------------------------------------------------------------------------------------------------+
* fictional demo data
```
- Metric tiles: number (28px tabular), label, delta vs previous period (text "+5 vs previous 7d", not color-only), click navigates to filtered list. Definitions in section 5.
- Action list: ordered by priority (reply to human email > interview prep > follow-up due > CV review > source/company approvals). Each row: icon, text, entity link, one inline primary action; `Enter` runs it, `d` dismisses/snoozes (snooze menu: tomorrow, 3 days, 1 week).
- Recommended: top 5 by match score not yet saved/discarded, with `s` save, `d` discard inline.
- Data needed: `GET /overview?period=` -> metrics{newMatches,applicationsSent,humanReplies,interviews,companiesContacted, previous{...}}; actions[] {type, entityRef, dueAt, priority}; recommendedJobs[]; pipelineCounts{status:n}; sync{lastRunAt, sources[{id,name,status,error}]}.
- Empty (new user): replaces tiles with onboarding checklist: 1 Import CV, 2 Confirm profile, 3 Add or approve sources, 4 Run first sync.

### 3.2 Jobs

```
Jobs   [All 128] [Saved 12] [Discarded 40] [Expired 9]      [Import URL] [Add job]
[/ Search] [+ Filter: Location v] [Work mode v] [Seniority v] [Source v] [Match >= 60] [Posted: 14d]   Sort: Match v   [cols]
| [] Title                  Company       Location     Mode   Level   Posted  Source    Match  Status  |
| [] Junior Backend Eng.    Acme* (link)  Dublin, IE   Hybrid Junior  2d      Source A  [82 Strong] [New] |
| [] Graduate SWE           Bar*          Cork, IE     On-site Grad.   5d      Source B  [78 Strong] [Saved] |
```
- Columns: Title (links to detail; external-link icon opens original URL in new tab with `rel=noopener`), Company (links to company), Location, Work mode, Seniority, Posted/Discovered (relative, tooltip absolute; label "Discovered" if no posted date), Source, Match, Status (New, Saved, Discarded, Expired, Applied).
- Filters: text search, location (country/city), work mode, seniority, source, match min, status, posted within, has contacts, "company already contacted". Row actions on hover/focus: Save (`s`), Discard (`d`), Prepare application (`p`), Open original (`o`). Bulk: save, discard.
- Row warning chip: "2 concerns" when problematic requirements exist (e.g., "5+ years", "visa not offered") - tooltip lists them.
- Empty: "No jobs yet. Add a source or paste a job URL." [Add source] [Import URL]. Filtered-empty: "No jobs match these filters." [Clear filters].
- Data: `GET /jobs?filters&sort&cursor` -> {id,title,company{id,name},location,mode,seniority,postedAt,discoveredAt,source{id,name},matchScore,matchLabel,status,concernsCount,url}.

Job detail (route `/jobs/:id`, full page; side drawer when opened from Overview):
```
< Jobs   Junior Backend Engineer - Acme*   [82 Strong] [Saved]      [Save][Discard][Open original]  [Prepare application] [Log sent]
+-----------------------------------------------+-------------------------------+
| Tabs: Description | Extracted data | Activity |  Why it matches                |
| (original text, sanitized, collapsible)       |  + Python, React (profile)     |
|                                               |  + Junior level                |
| Requirements (extracted)                      |  ! 3+ yrs Kubernetes (gap)     |
|  [ok] Python  [ok] React  [!] Kubernetes      |  Score breakdown (rules/AI)    |
|                                               +-------------------------------+
|                                               | Company card: Acme*, size, site|
|                                               | Contacts (3) -> Company page   |
|                                               | Existing applications (0)      |
+-----------------------------------------------+-------------------------------+
```
- Match explanation lists positives, gaps, and "problematic requirements", each with the evidence phrase from the posting. Label "Rules" vs "AI" per reason. A "Not accurate?" link lets the user adjust (feeds later tuning).
- "Prepare application" opens the preparation workspace (section 4). If a draft exists, it reads "Continue preparing".
- Manual entry/import: dialog with URL field -> "Fetch" -> editable form prefilled; fields marked "extracted" can be corrected; if the source is unsupported show "We couldn't read this page. Fill details manually." (non-blocking).
- Data: `GET /jobs/:id` {...job, descriptionRaw, extracted{requirements[], salary?, ...}, matchExplanation{score, reasons[{kind,text,evidence,origin}]}, company, contacts[], applications[]}.

### 3.3 Companies

```
Companies   [All] [Targets] [Contacted] [Hidden]                        [Discover companies] [Add company]
[/ Search] [Country] [City] [Sector] [Size] [Tech] [Stage] [Has open jobs] [Contacted: never | >30d]
| Company        Sector     Size   Location   Fit (why)                       Open jobs  Contacts  Last contact |
| Acme*          DevTools   11-50  Dublin     Python+React stack, early stage  2          3 (1 verif.) never       |
```
- Columns: Name, Sector, Size (with "unverified" suffix when not verified), Location, Fit reason (one line, tooltip full), Open jobs, Contacts (count + verified count), Last contacted, Status chip (Target, Contacted, Replied, Hidden).
- "Discover companies" opens a panel using the user's saved criteria (country, city, sector, size, tech, stage, interests) with editable chips and a results list with "Add to targets" / "Hide". Results are suggestions (AI/suggested pill) until added.
- Row actions: Add to targets (`t`), Hide (`h`), Start application (`p`, creates spontaneous application), Open site (`o`).
- Data: `GET /companies?...` -> {id,name,sector,sizeRange,sizeVerified,locations[],fitReason,openJobsCount,contactsCount,verifiedContactsCount,lastContactedAt,status}.

Company detail (`/companies/:id`):
```
< Companies   Acme*  [Target]   website | careers | LinkedIn      [Start application] [Add contact] [Hide]
+------------------------------------------+-----------------------------------+
| About (desc, sector, size[verified?])    | Why it fits you                   |
| Tabs: Overview | Jobs (2) | Contacts (3) | History                           |
| Contacts                                 | Applications at Acme (1 + 0)      |
| +--------------------------------------+ |  Sent 12 Nov - Replied            |
| | Jane Doe*  CTO  [Public profile]     | |                                   |
| | linkedin.com/in/...  [LinkedIn]      | |                                   |
| | jane@acme.example [Published on site]| |                                   |
| | Source: Acme team page - verified 3 Dec 2026 - Confidence: High  |         |
| | [Use for email] [Use for LinkedIn] [Edit] [Remove]               |         |
| +--------------------------------------+ |                                   |
| | John Roe*  Recruiter [Inferred email]|                                     |
| | j.roe@acme.example  ! Inferred - review required [Mark verified][Dismiss]  |
+------------------------------------------+-----------------------------------+
```
Contact badges (always text + icon; each is its own small pill, all three present on every contact):
- Source: "Company website", "LinkedIn (public)", "Job posting", "Manual", "AI-suggested" (link to the source URL, opens new tab).
- Verification: Verified (positive; shows date "verified 3 Dec 2026"), Unverified (neutral), Inferred (warning; email pattern guess, with explicit text "Inferred - not confirmed. Review before use").
- Confidence: High / Medium / Low (text; tooltip explains basis). Low confidence or inferred contacts cannot be pre-selected in the log-sent flow and show a confirm step.
- Rules: never display an inferred email without the Inferred badge; no "send test email" affordance anywhere; role label comes from source, not invented. Editing a contact sets source "Manual".
- Data: `GET /companies/:id` {...company, jobs[], contacts[{id,name,role,publicUrl,email,emailKind:'published'|'inferred'|'manual',source{type,url},verificationStatus,verifiedAt,confidence}], applications[], fitReason, history[]}. Mutations: `POST/PATCH /contacts`, `POST /contacts/:id/verify`.
- Empty contacts: "No contacts yet. Add one from a public source." [Add contact] [Find contacts] (find = suggestions with sources).

### 3.4 Applications

Views: Board (default) | Table, toggle top-right (`v` switches). Shared filters: company, type (Published/Spontaneous), channel, CV version, follow-up due, date range.

```
Applications  [Board|Table]  [Company v][Type v][Channel v][Follow-up due]            [Log application]
Saved 8      Preparing 3    Sent 6          Replied 2     Interview 1   Offer 0   | Closed (collapsed): Rejected 4, Withdrawn 1, Closed 2
+--------+  +--------+     +--------+      +--------+    +--------+
|Acme*   |  |Foo*    |     |Bar*    |      |Baz*    |    |Qux*    |
|Jr BE   |  |Spont.  |     |Grad SWE|      |Jr FS   |    |Jr BE   |
|Saved 2d|  |email   |     |Email,LI|      |Human 1d|    |Tue 10:00|
|        |  |        |     |[Follow-up due]|        |    |        |
+--------+  +--------+     +--------+      +--------+    +--------+
```
- Columns = Saved, Preparing, Sent, Replied, Interview, Offer; terminal states (Rejected, Withdrawn, Closed) in a collapsible group on the right (spec allows grouping). Card: company, job title or "Spontaneous", channel icons, last event relative time, badges: "Follow-up due" (warning, an action not a status), "Auto-detected - review" (warning) when a status was set by Gmail/AI with low certainty.
- No reply after N days never moves a card to Rejected; it only adds "Follow-up due" (default 7d, configurable in Settings).
- Drag and drop (dnd-kit): drop on a column changes status and writes an event with origin "manual"; toast with Undo. Moving to Sent opens the log-sent dialog if no sent record exists (can skip). Keyboard alternative: focus card, `Space` to pick up, arrows to move between columns/cards, `Space` to drop, `Esc` to cancel; plus a "Status" dropdown on every card menu (`m`) and in the table. Live-region announcements ("Moved Acme to Sent, position 2 of 6").
- Table view columns: Company, Role/Type, Status (inline editable select), Channels, Contacts, CV version, Sent date, Last event, Follow-up (date or "Due"), Origin (Manual/Gmail/AI). Sortable and filterable like Jobs.
- Empty: "No applications yet. Save a job or start one from a company." [Browse jobs] [Log application].

Application detail drawer (right side, 560px, `Enter` on card/row; also full page `/applications/:id`):
```
Acme* - Junior Backend Engineer     [Sent v]   [Log event v] [...]
Tabs: Overview | Messages | Documents | Timeline
Overview: Company, job link, type, channels (Email, LinkedIn), contacts (Jane CTO [Verified]), notes (inline editable), follow-up: due 19 Dec [Draft follow-up] [Snooze] [Cancel]
Documents: CV v2 (sent 12 Dec, locked) [Preview PDF][Download]   Cover letter (optional)
Timeline (newest first):
 14 Dec 09:10  Status Sent -> Replied    by Gmail (human reply)   [Review] [Undo]
 13 Dec 08:02  Auto-acknowledgement received (not counted as reply)   Gmail   [Open email]
 12 Dec 18:30  Sent via Email to Jane Doe (CV v2)                      manual
 12 Dec 18:20  CV v2 generated (7 changes accepted, 1 rejected)        AI + user
```
- Timeline events: type icon, summary, origin badge (Manual / Gmail / AI), timestamp (tooltip absolute), link to source email/message, Undo on reversible events (status changes, contact link, follow-up created). Undo adds a new event "Undone: ..." rather than deleting history.
- Multiple contacts and messages per application are listed; "Add another contact/message" never creates a second application. Starting a different application at the same company is allowed and shows a gentle note "You already have 1 application at Acme (Sent)".
- Sent CV versions are read-only (lock icon); "Create new version" forks.
- Data: `GET /applications?...`, `PATCH /applications/:id {status}` (returns event id for undo), `POST /applications/:id/events`, `POST /events/:id/undo`, `GET /applications/:id` -> {company, job?, type, channels[], contacts[], status, notes, documents[{id,version,sentAt,locked}], messages[], events[{id,type,origin,at,payload,reversible}], followUp{dueAt,state}}.

### 3.5 Sources

```
Sources   [Active 5] [Pending approval 2] [Paused 1] [Unsupported 1] [Errors 1]       [Add source] [Sync all]
| Name        Type        Connector   URL                  Frequency  Last run   Jobs  Issues              |
| Source A    ATS board   greenhouse  https://...          6h         12m ok     34    -                   |
| Source B    Careers pg  generic     https://...          12h        2h FAILED  0     HTTP 403 [Details]  |
| Suggested: Source C  (found via Acme*)   [Approve] [Reject]  <- "Pending approval" rows have suggested pill |
```
- Row actions: Sync now, Pause/Resume, Edit, Delete. Delete dialog: "Jobs and applications from this source are kept; the source link is retained as history." Checkbox "Also hide its not-yet-saved jobs".
- Add source dialog: paste URL -> auto-detect connector ("Detected: Greenhouse board") or "Unsupported - save as manual reference" -> frequency -> save. Automatic discoveries always land in "Pending approval" and never run before approval.
- Error detail drawer: last 5 runs, redacted error message, suggestion text. Unsupported: reason + "Add jobs from this site manually via Import URL".
- Data: `GET /sources` {id,name,type,connector,url,frequency,status,lastRunAt,lastRunStatus,jobsCount,issues[],discoveredVia?}; `POST /sources`, `POST /sources/:id/sync`, `POST /sources/:id/approve`.

### 3.6 My Profile and onboarding

Onboarding wizard (first run, resumable, skippable steps; progress "Step 2 of 5"):
1. Import CV: drop PDF/DOCX or paste text (or "Enter manually"). Original file is stored immutably ("Original CV - cannot be changed").
2. Review extraction (see below).
3. Preferences: countries/cities, mobility, work mode, roles, seniority, sectors, company types, conditions, work authorization (optional, "Prefer not to say" default; never pre-assumed).
4. Sources: suggested starter sources to approve.
5. Connections (optional, skippable): AI provider key, Gmail (read-only).

CV import review screen (the critical trust moment):
```
Review what we extracted from "cv.pdf"          Confirm all 42 facts  |  3 need attention
+----------------------------+-------------------------------------------+
| Original (PDF viewer)      | Extracted facts (grouped: Experience, Education, Projects, Skills, Languages) |
| [highlight on hover]       | Experience                               |
|                            |  [x] Role: ERP developer  Company: ACME-ERP  | <- source-highlight link
|                            |      2025-01 -> present   Python, React      |
|                            |  ! Dates unclear: "2024" [Edit]  [Confirm]   |
|                            |  Languages: English B2  [x] Confirmed        |
+----------------------------+-------------------------------------------+
```
- Each fact has states: Extracted (needs confirmation), Confirmed, Edited, Rejected. Only Confirmed facts feed AI generation (state this in a helper line). Low-confidence extractions are flagged with the warning pill. Add-missing-fact button per group. `Enter` confirms focused fact, `e` edits, `x` rejects.
- Example data in help text and demo use fictional people; real user values are never hardcoded.

Profile page: tabs = Facts (Experience, Education, Projects, Skills, Languages), Preferences, CVs (list of base CVs with "Original" locked, editable template, set default, version history, restore), Tone and messaging (language, tone sliders/choices, phrases to avoid), Matching (criteria and weights; also reachable from Settings). Every fact shows "Confirmed on <date>".
- Data: `GET/PUT /profile`, `POST /cv/import` (-> parse job id, poll), `GET /cv/import/:id` {facts[{id,group,value,confidence,sourceSpan,status}]}, `POST /facts/:id/confirm|reject`, `GET /cvs`.

### 3.7 Settings
Left sub-nav, single scroll column: Integrations (Gmail: read-only connect/disconnect, last check; AI provider: provider, model, key status, "Test connection"), Sync (frequency, catch-up on open, follow-up default days = 7), Filters and weights (sliders with live example score), Appearance (theme Light/Dark/System, density), Data (export JSON/ZIP, delete all data with typed confirmation), AI usage (tokens/cost this month, optional monthly cap), Logs (redacted technical log viewer, filter by level, copy), About (version, language "English").
- States: connected / needs action / error shown as pills; destructive actions are in a separated "Danger zone" with typed confirmation.
- Data: `GET/PATCH /settings`, `GET /usage`, `GET /logs?level=`, `POST /export`, `DELETE /account-data`.

## 4. The end-to-end application flow

```
Discover (Jobs/Companies/Overview)
   -> Save (s)             job or company becomes Saved / Target
   -> Prepare (p)          preparation workspace
        1 Match      why it fits, gaps, company info, chosen contact(s)
        2 CV         tailored CV: diff, accept/reject per change, PDF preview
        3 Messages   drafts per channel (email, LinkedIn, follow-up)
   -> Send manually        user copies/opens mail or LinkedIn outside the app
   -> Log sent (<= 3 clicks)
   -> Reply detected or registered -> status update with Undo
   -> Follow-up / Interview / Offer / Closed
```
Preparation workspace is a full page `/applications/:id/prepare` (created as a Preparing application when "Prepare" is pressed; leaving keeps the draft). Stepper at top, state autosaved, "Mark ready" at the end. AI output uses the AI/suggested pill and "Generated - review before use" label.

Step 1 Match: summary of match explanation (3.2), pick primary contact (list with badges; only Verified/High pre-selectable), warning if no verified contact: "No verified contact. You can apply through the company site or add a contact."
Step 2 CV (tailored):
```
Tailored CV for Acme*                    [Regenerate] [Restore original] [Download PDF]
+-----------------------------------+--------------------------------+
| Changes (7)   Accept all | Reject all | PDF preview (selectable text) |
| 1 Experience > ACME-ERP            |  [page 1 of 1, zoom, ATS-safe] |
|   - Built ERP modules              |                                |
|   + Built Python ERP modules and   |                                |
|     React front ends               |                                |
|   Why: matches "Python, React"     |                                |
|   [Accept] [Reject] [Edit]         |                                |
| 2 Skills: reordered ...  [Accept][Reject] |                         |
+-----------------------------------+--------------------------------+
```
- One row per change: before/after inline diff (insertions underlined + "+", deletions struck + "-", not color alone), reason, evidence link to the confirmed fact. Any change that introduces content with no confirmed fact is blocked and shown as "Unsupported claim - removed" (cannot be accepted). `a` accept, `r` reject, `e` edit, `j/k` next/previous change.
- Preview reflects only accepted changes; export disabled while there are undecided changes unless user chooses "Treat undecided as rejected". Warnings: page break issues, missing links.
- Versions: v1, v2... each export creates an immutable version with a clear file name `FirstnameLastname_CV_Company_2026-12-12.pdf`.
Step 3 Messages: tabs per channel:
- Email: To (contact + badge), Subject, Body, "CV attached" checkbox (the attachment sentence appears only when checked), Copy, "Open in mail app" (`mailto:` with subject and body; no send permission).
- LinkedIn: two sub-tabs, "Invitation note" (live counter, hard limit 300 chars, over-limit blocks Copy and shows "312/300") and "Full message".
- Follow-up: draft scheduled for the follow-up date (default +7d); editable.
- Optional cover letter.
Each draft: editor (plain textarea with undo), Regenerate with instruction ("shorter", "more direct"), tone chips, word count, "Missing info" notice when the company data is thin ("Add a verified detail about Acme to personalize") instead of invented claims. Copy shows toast "Copied". "Open LinkedIn profile" opens the contact URL in a new tab.

Log sent in <= 3 clicks (from Prepare "Mark as sent", application card menu, job page, or global Log application `n a`):
```
Log application sent                                 [x]
 CV version   [ v2 - Acme tailored (selected) v ]     click 1 (pre-filled; only change if needed)
 Channel      (o) Email  ( ) LinkedIn  ( ) Company site  ( ) Other   click 2 (pre-filled with last used for this draft)
 Contact      [ Jane Doe* - CTO  Verified v ] [+ more]            click 3 (pre-filled with primary contact)
 Sent on      Today 18:30 [edit]    Notes (optional)
                                               [Cancel] [Log as sent  Enter]
```
- Defaults prefilled from the prepared draft, so best case = open dialog (1) + `Enter` (2). Worst case: change CV, channel, contact + confirm. Multiple channels/contacts via "+". Result: status -> Sent, event "Sent via Email to Jane Doe (CV v2)", CV version locked, follow-up scheduled (7d), toast "Logged. Undo". Works without a job (company picker or free-text company), covering spontaneous applications.

Reply handling:
- Gmail detection (hybrid): classification card in Overview actions and on the application: "Acme replied - looks like a human reply (confidence High) [Confirm] [Not a reply]". Auto-acknowledgements are logged as events "Auto-acknowledgement" and do not change status or count as replies. High-confidence human reply may auto-update status to Replied with "Auto-detected" badge; low confidence waits in "Needs review".
- Manual: "Log event" menu on application: Reply received, Interview scheduled (date/time, type), Offer, Rejection, Withdrawn, Note. Status updates immediately with toast "Status changed to Replied. Undo" (8s) and persistent Undo in the timeline.
- Corrections: any status editable; no-response never auto-rejects; follow-up cancels automatically when status becomes Replied or later (timeline says "Follow-up cancelled: reply received").

Spontaneous application (no job): entry points = Company page "Start application", Company list row `p`, global Log application with "No job" toggle. Creates application type "Spontaneous", skips job match (Step 1 shows "Why this company fits" instead), CV tailored to company/role family, emails drafted with "[verified aspect]" placeholder highlighted until the user supplies a verified detail; warns if none is available.

## 5. Overview metric definitions

All metrics are scoped to the selected period (7d default; 30d; All) ending now, in the user's timezone, compared to the preceding period of equal length. A tooltip on each tile states the definition.

| Metric | Counts | Does not count |
|---|---|---|
| New matches | Jobs first discovered in period with match label Strong or Possible, not discarded, not duplicates | Jobs seen before, expired, discarded, below threshold |
| Applications sent | Applications whose first "Sent" event is in period (one per application, regardless of contacts/channels/messages) | Drafts (Preparing), Saved, additional follow-ups or extra contacts on an existing application |
| Companies contacted | Distinct companies with at least one Sent event in period (shown in tile footnote or pipeline panel, separate from Applications sent) | Companies only saved or targeted |
| Human replies | Applications with a first human reply event in period (classified human, or manually logged "Reply received"), including rejections written by a person | Automatic acknowledgements, out-of-office, no-reply system mail, newsletters, unconfirmed low-confidence classifications (shown as "N pending review") |
| Interviews | Applications that reached Interview (an interview event with date) in period; footnote counts upcoming interviews | Interview mentions without scheduling, rejected-before-interview |
- Each application is counted once per metric per period (first qualifying event), so replies in a later period to an earlier send count in the later period for Human replies.
- Tile shows "n pending review" link when Gmail classifications could change the number.
- Pipeline panel counts current status (snapshot, not period-based); label it "Current".
- Data from backend must be event-derived (not from current status) to keep metrics consistent after Undo.

## 6. Accessibility and responsive rules

Accessibility checklist (target WCAG 2.2 AA):
- [ ] Contrast: tokens in 1.2/1.3 pass AA; check any new color before use; non-text UI (borders of inputs, icons conveying state) >= 3:1.
- [ ] Focus: visible 2px ring on every interactive element, never `outline: none` without replacement; focus order follows visual order; focus returns to the trigger when dialogs/drawers/popovers close; trap focus in modals (Radix does this).
- [ ] Keyboard: everything operable without a mouse; shortcuts are single keys only when no input is focused, can be disabled in Settings (WCAG 2.1.4); `?` lists them.
- [ ] Kanban: dnd-kit KeyboardSensor with custom announcements (live region); alternative non-drag control (status menu on card and table inline select); drag handle is the card itself with `aria-roledescription="draggable card"`; columns are labelled regions with counts.
- [ ] Tables: real `<table>` semantics (or `role=grid` only if cell navigation is implemented), `aria-sort` on sorted header, row selection announced, sticky header does not obscure focused rows (`scroll-margin-top`).
- [ ] Status never by color alone: always text label (plus icon); diffs use +/- markers and underline/strike.
- [ ] Forms: visible labels, `aria-describedby` for hints/errors, error summary with focus on first error, no placeholder-only labels; LinkedIn counter exposed with `aria-live=polite` at thresholds (250, 300).
- [ ] Live updates: sync status, toasts and Undo use `role=status` (errors `role=alert`); toasts last >= 8s with Undo reachable by keyboard (`Ctrl/Cmd+Z` also triggers last Undo).
- [ ] Command palette: combobox/listbox pattern (cmdk provides), announces result counts.
- [ ] Motion: honor `prefers-reduced-motion`; no auto-playing animation; skeletons not pulsing under reduced motion.
- [ ] Zoom: usable at 200% zoom and 320px width without horizontal scroll (except tables inside a scroll container with a visible focusable region).
- [ ] Targets: minimum 24x24px (WCAG 2.2), 44px on touch layouts.
- [ ] Language: `<html lang="en">`; all strings in a message catalog (i18n-ready keys, English only now); dates via `Intl` with user locale.
- [ ] Automated checks: axe in Playwright for every screen in light and dark; manual keyboard pass per screen before done.

Responsive (desktop-first; breakpoints Tailwind `sm 640 / md 768 / lg 1024 / xl 1280`):
- >= xl: sidebar expanded, detail drawers 560px, two-column details.
- lg: sidebar collapses to icon rail; drawers overlay content.
- md (tablet): sidebar becomes an overlay opened from the top bar; Job/Company detail side panels stack below main content; tables hide low-priority columns (Source, Seniority, Posted) behind the column menu.
- sm (mobile): bottom bar not used; hamburger sidebar overlay; tables render as stacked cards (title, company, match pill, status pill); Kanban becomes a single-column view with a status tab strip (swipe or tabs) and the status menu as the move mechanism; drawers become full-screen sheets; CV diff and PDF preview are separate tabs (not side by side); command palette full-width. Prepare and Log sent remain fully usable; CV/import review is allowed to say "Best on a larger screen" but must not be blocked.
- Local mode implies the app is a desktop-run app first; do not build mobile-only features (no push notifications now).

## 7. Recommended libraries (versions to be pinned at install; licenses as known from each project repo, confirm with `npm view <pkg> license` when adding)

| Need | Library | License | Notes |
|---|---|---|---|
| Components | shadcn/ui (copy-in components, CLI) | MIT | Base of Button, Dialog, Sheet, Tabs, Select, Badge, Tooltip, DropdownMenu |
| Primitives | Radix UI (`@radix-ui/*`) | MIT | focus management, a11y; used under shadcn |
| Table | TanStack Table v8 (`@tanstack/react-table`) | MIT | headless; add `@tanstack/react-virtual` (MIT) if > 500 rows |
| Data fetching | TanStack Query (`@tanstack/react-query`) | MIT | cache, optimistic updates for status + Undo |
| Drag and drop | dnd-kit (`@dnd-kit/core`, `sortable`) | MIT | keyboard sensor + announcements; alternative `@hello-pangea/dnd` (Apache-2.0, maintained fork of react-beautiful-dnd) if dnd-kit proves heavy; keep status menu fallback either way |
| Command palette | cmdk (used by shadcn `Command`) | MIT | |
| Toasts | sonner (shadcn `Sonner`) | MIT | Undo action buttons |
| Icons | lucide-react | ISC | consistent 1.75 stroke |
| Forms | react-hook-form + zod | MIT | validation schemas shared with the API |
| Dates | date-fns | MIT | relative times |
| Shortcuts | `react-hotkeys-hook` | MIT | sequences (`g j`) need custom handling or `tinykeys` (MIT) |
| PDF preview | `react-pdf` / pdf.js | MIT / Apache-2.0 | selectable-text preview; export engine is a separate backend task |
| Diff | `diff` (jsdiff) | BSD-3-Clause | word-level diff for CV changes |
| Font | `@fontsource-variable/inter` | OFL-1.1 | self-hosted (no CDN, privacy) |
| A11y testing | `@axe-core/playwright` | MPL-2.0 | CI use only |

Demo/fixture data: all seeded names, companies (e.g. "Acme", "Foo", "Bar" -> mark with trailing "*" in this doc; in the app a "Fictional demo data" badge), emails on `.example` domains, no real people or real company contacts. Demo mode is a toggle in Settings > Data and shows the global banner; "Remove demo data" is one click.

## 8. Suggested build order (first screens)
1. App shell: tokens, theme, sidebar, top bar, command palette skeleton, local-mode indicator, toasts.
2. Jobs list + Job detail (table patterns reused everywhere), with manual add/import.
3. Applications (table first, then Kanban with keyboard alternative), detail drawer with timeline and Undo, Log sent dialog.
4. Companies list + detail with contact badges.
5. My Profile onboarding + CV import review; then Preparation workspace (CV diff, messages).
6. Overview (needs metrics from events), Sources, Settings.
