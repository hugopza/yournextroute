# Gmail read-only integration — requirements and design

Task T-003 · All Google pages accessed **2026-12-08**. Pages were read through an automated fetch-and-summarise tool, so quotes are short excerpts; anything that drives a decision should be re-read in the browser before implementation (Phase 5). Statements are tagged **[verified]** (found on the cited official page), **[interpretation]** (our reading of how it applies to us) or **[not verified]** (believed true, not confirmed in this pass).

## 1. Bottom line

- Reading mail through the Gmail API needs a **restricted** scope whichever way we do it: both `gmail.readonly` and `gmail.metadata` are classified Restricted. [verified, S1]
- **Personal use (now):** feasible without Google verification. Best option appears to be a Google Cloud project in **Personal mode** (creator's account only, no verification, no unverified-app screen, no 7-day token expiry). Fallback: an External app in Testing status, which works but forces re-consent every 7 days. [verified, S2, S3]
- **Private beta (5–10 users):** feasible without verification as a limited-audience External app, with the unverified-app warning and a lifetime cap of 100 users — but the 7-day expiry in Testing status makes it unpleasant, and each beta user's mailbox data on our server raises the privacy bar. [verified S2, S3; interpretation]
- **Public SaaS:** requires restricted-scope verification **and** a security assessment (CASA) by a Google-approved third-party assessor, repeated at least every 12 months, because our server would store/transmit restricted data. This is a cost and lead-time item to decide much later, and must not be assumed to work because the test setup works. [verified, S1, S4]

## 2. Scopes

| Scope | Classification | Gives | Limits relevant to us |
|---|---|---|---|
| `gmail.readonly` | Restricted | "View your email messages and settings" — headers, bodies, attachments, search | Broadest read access |
| `gmail.metadata` | Restricted | "View your email message metadata such as labels and headers, but not the email body" | No bodies; **`q` search cannot be used** with `messages.list` under this scope |
| `gmail.labels` | Non-sensitive | See and edit labels | Cannot read messages |
| `gmail.send`, `gmail.compose`, `gmail.modify`, `mail.google.com` | Sensitive / Restricted | Sending, modifying, full access | **Not requested** — sending is manual by product decision |

Sources: scope table [verified, S1]; `q` restriction — "Parameter cannot be used when accessing the api using the gmail.metadata scope" [verified, S7].

**Decision: request `gmail.readonly`** (plus `openid email` to identify the connected account).

- `gmail.metadata` is equally Restricted, so it buys **no** verification advantage, while losing server-side search (we could not limit the sync with a query, only by label) and bodies (we could not tell an interview invitation from a rejection). [interpretation of S1, S7]
- Data minimisation is therefore done in our code (what we fetch, send to AI, and store), not by the scope. This must be stated plainly in the consent/explanation screen.
- Google's policy requires requesting only what current features need and not "future-proofing" scopes. [verified, S5]

## 3. Verification, CASA and audience modes

### 3.1 What Google requires for restricted scopes

- Apps requesting restricted scopes must complete restricted-scope verification unless an exception applies, must be a permitted application type, and must comply with the Google API Services User Data Policy including **Limited Use**. [verified, S4, S5]
- If the app "has the ability to access data from or through a third-party server", it must pass a security assessment by a Google-empanelled independent assessor, under the CASA framework (App Defense Alliance). Reassessment "at least every 12 months" after the Letter of Assessment. [verified, S4] The scopes page says the same in short form: "If you store restricted scope data on servers (or transmit), then you must go through a security assessment." [verified, S1]
- Google says restricted-scope verification "can potentially take several weeks". [verified, S4]
- The official pages read here give **no price** for the assessment. Any figure must come from an assessor's quote. [verified absence, S4]
- Permitted Gmail application types include "productivity enhancers" (CRM is named as an example) and reporting/monitoring apps that use email content to benefit the user. A job-application tracker plausibly fits; Google decides during review. [list verified, S5; fit is interpretation]

### 3.2 Exceptions (verification not needed)

From "When is verification not needed" [verified, S3] and the restricted-scope page [verified, S4]:

| Case | What Google says | Applies to us |
|---|---|---|
| **Personal mode** | If you are the only user, the project and OAuth client can be created in Personal mode: restricted to the creator's Google Account, no verification, no unverified-app warning; not subject to the user cap or the 7-day test-user token expiry. One-time choice: a Personal project cannot be changed to External/Internal, nor the reverse. Other accounts get a `client_user_mismatch` error. [S2, S3] | Phase 5 personal use. Needs a **separate** project for any later beta |
| **Limited audience** | Apps for fewer than 100 users can skip verification; users click through the unverified-app warning; verification is required to grow beyond 100 | Private beta |
| **Development/testing/staging** | Not subject to verification; unverified warning shown; 100-user cap in effect | Development |
| **Internal** | Only users of one Google Workspace / Cloud Identity organisation; no warning, no cap | Not applicable (personal Gmail accounts) |

Personal mode was found on two official Help pages in this pass but not located through a general web search, so it may be recent: **confirm it is offered in the Cloud console for the account before relying on it.** [caution]

### 3.3 Testing status limits

- Testing status: "limited to up to 100 test users listed in the OAuth consent screen". [verified, S2]
- "Authorizations by a test user will expire seven days from the time of consent"; an offline refresh token expires too. Exception only when the scopes are a subset of name, email address and user profile (`userinfo.email`, `userinfo.profile`, `openid`) — Gmail scopes do not qualify. [verified, S2, S6]
- Unverified apps requesting sensitive/restricted scopes: cap of "100 new users in total", which "applies over the entire lifetime of the project" and cannot be reset. [verified, S2]
- An External app set to "In production" without verification shows the unverified-app warning and is subject to that user cap. The 7-day expiry is documented under Testing status only; the page does not explicitly state the behaviour for unverified In-production apps. [verified as stated, S2] Treating "In production, unverified" as a way around the 7-day expiry is therefore **[not verified]** — test it before depending on it.

### 3.4 Other reasons a refresh token stops working [verified, S6]

User revokes access; token unused for six months; **user changes password and the token contains Gmail scopes**; more than 100 live refresh tokens per Google Account per OAuth client (oldest silently invalidated); time-based access expired; Workspace admin restrictions or session-length policy. The integration must treat `invalid_grant` as a normal state ("reconnect Gmail"), never as a crash.

### 3.5 Limited Use (applies even to unverified/personal apps)

All apps must follow the User Data Policy whether or not verified. [verified, S3] Limited Use for restricted scopes: use data only to provide/improve user-facing features; no transfers except those needed for those features (with consent), security or legal reasons; no advertising use; no human reading without explicit consent (or security/legal/aggregated cases). Using the data to "create, train, or improve" a machine-learning or AI model is prohibited beyond a model personalised for that specific user. [verified, S5]

Implication [interpretation — needs review before any beta]: sending email text to an external AI provider is a transfer of restricted data. It must be necessary for a visible feature, disclosed and consented, minimal, and the provider must not train on it. For personal use the user is consenting for his own data; for other users this needs a privacy policy and explicit consent screen, and is something Google would examine in verification.

### 3.6 What this means per phase

| Phase | Setup | User experience | Blockers |
|---|---|---|---|
| Personal | Own Cloud project, Personal mode (or External + Testing as fallback); OAuth client secret in local `.env` | Personal mode: connect once. Testing fallback: reconnect weekly | None beyond creating the project; PO must do the console steps |
| Private beta ≤ 10 | New External project; limited audience | Unverified-app warning; weekly re-consent if left in Testing | Privacy policy, consent, server security; counts against the 100-user lifetime cap |
| Public | Verified External app, restricted-scope verification + CASA yearly | Normal consent | Weeks of lead time, assessment cost (unknown), policy compliance, public domain and privacy policy |

Design consequence: Gmail stays **optional**, every Gmail-derived feature has a manual equivalent, and a self-hosted/"bring your own Google project" mode stays possible. Whether a purely self-hosted instance avoids the security-assessment trigger is **[interpretation]**, not confirmed.

## 4. OAuth flow and token handling

- Authorisation Code flow with PKCE and `state`, `access_type=offline`, redirect to the local API callback. Loopback redirect rules for the chosen client type are **[not verified]** here — confirm when creating the client.
- Request the scope **in context**, when the user clicks "Connect Gmail" in Settings, with a plain explanation of what is read and stored (incremental authorisation is what the policy asks for). [verified principle, S5]
- Store: encrypted refresh token, granted scopes, Google account id and address, status. Access tokens stay in memory.
- States: `active` → `expired` (any `invalid_grant`) / `revoked` / `error`. Expired shows a "Reconnect" action and a pending item on Overview; sync for that user stops quietly.
- Disconnect: revoke the token at Google (token revocation endpoint — **[not verified]** in this pass), delete the connection and all imported `email_message` rows; application events already confirmed stay, with the email link removed. Offer "delete imported email data" separately as well.

## 5. Sync design

### 5.1 Initial (bounded) sync

- `users.messages.list` with a query limited in time and topic (for example a 60–90 day window; sent mail plus inbox messages matching known contact addresses, company domains, ATS sender domains and job-related keywords), configurable per user. `q` uses Gmail search syntax; `maxResults` defaults to 100, maximum 500. [verified, S7]
- For each id, `users.messages.get` with `format=metadata` and a `metadataHeaders` list (From, To, Subject, Date, Message-ID, In-Reply-To, References, Auto-Submitted, Precedence, List-Unsubscribe) for cheap triage [parameter verified, S8]; fetch the full message only for messages that pass triage.
- Store the mailbox `historyId` for the next incremental run. [verified, S9]
- Never import the whole mailbox.

### 5.2 Incremental sync

- `users.history.list` with `startHistoryId` and `historyTypes=messageAdded`; returned messages typically carry only `id` and `threadId`, so follow with `messages.get`. Response includes the current `historyId`. [verified, S10]
- "A `historyId` is typically valid for at least a week, but in some rare circumstances may be valid for only a few hours"; an out-of-date id "typically returns an HTTP 404", after which the app "should perform a full sync". [verified, S10; same guidance S9]
- For us, 404 is an ordinary path (a local app is often off for more than a week): fall back to the bounded query sync from `last_sync_at` minus a margin. Upserts keyed on `(connection_id, gmail_message_id)` make this idempotent.
- Polling every ~15 minutes while the app runs. Push notifications (Pub/Sub) are recommended by Google to avoid polling [verified, S9] but need cloud infrastructure and are out of scope for a local app.
- Rate limits: the quota page read on the access date lists per-project and per-user per-minute quota-unit limits and per-method costs (it showed 1,200,000 units/min per project, 6,000 units/min per user; `messages.list` 5, `messages.get` 20, `history.list` 2). These numbers differ from older documentation and were read through a summariser — **re-check S11 before sizing batches**. Our volumes (hundreds of messages) are far below any of them; still implement backoff on 429/403 rate errors.

## 6. Classification and correlation

### 6.1 Classification (rules first, AI second)

Classes: `sent_by_user`, `auto_ack`, `human_reply`, `interview_invite`, `rejection`, `offer`, `bounce`, `unrelated`, `other`.

1. **Deterministic rules on headers/metadata:** direction from the SENT label; bounces from mailer-daemon/postmaster senders and delivery-status reports; automatic messages from `Auto-Submitted`, `Precedence`, `List-Unsubscribe`, no-reply senders. A message flagged automatic can never count as a human reply.
2. **AI only for candidates** (already linked or plausibly linked to an application, and not settled by rules): one message at a time, quoted history stripped, length-capped, treated as untrusted text. Output is a schema with class, confidence and a short quoted evidence span.
3. Without AI (disabled or over budget): rules plus keyword heuristics, with everything uncertain sent to the review queue.

### 6.2 Correlation to applications

Signals, strongest first:

| Signal | Strength | Action |
|---|---|---|
| Same Gmail thread as a message already linked to an application | Strong | Auto-link |
| `In-Reply-To`/`References` matches a stored Message-ID of a linked message | Strong | Auto-link |
| Sender address equals a contact on exactly one open application | Strong | Auto-link; if several applications → review |
| Sender domain equals the company's own domain and exactly one open application at that company | Medium-high | Auto-link if classification is confident; several applications → review |
| Shared ATS / mail-service domain (Greenhouse, Lever, Ashby, Workday, etc.) | **None on its own** | Use company name in display name/subject/body **and** job title or a single open application; otherwise review |
| Free-mail sender domain (gmail.com, outlook.com…) | None on its own | Only contact-address or thread match counts |
| Sent mail to a known contact/company domain with no application | Evidence of an unlogged application | **Suggest** a new application (never auto-create); dedupe by thread and recipient + date window |

Rules of application:

- A status changes automatically only if the link is strong, classification confidence is above the threshold, and the transition is in the allowed automatic table (`docs/ARCHITECTURE.md` §4.4). Everything else becomes a review item with the explanation shown.
- Each applied change is an `application_event` with `origin = gmail`, the explanation, a link to the message, and undo. The idempotency key `gmail:{message_id}:{type}` prevents duplicates on re-sync.
- Auto-acknowledgements and bounces are recorded but do not count as replies; no reply is never turned into a rejection.
- A maintained list of ATS and free-mail domains lives in configuration, not code.

## 7. What we store

| Stored | Not stored |
|---|---|
| Gmail message id, thread id, RFC Message-ID / In-Reply-To | Full bodies (processed in memory, then dropped) |
| From address and domain, To addresses, subject, date, direction | Attachments |
| A short snippet (≤ 200 characters) for the review queue | Messages classified `unrelated` beyond id + classification (kept only so they are not reprocessed) |
| Classification, confidence, classifier version, link status, explanation | Anything from messages outside the configured window/query |
| Encrypted refresh token, scopes, account id, `historyId` | Access tokens, Google password, other Google data |

- The UI links to the original message in Gmail by thread/message id rather than copying content. The exact deep-link URL format is **[not verified]** as a supported interface.
- Retention is configurable; disconnecting deletes imported email rows.
- Even the stored subset (subjects, addresses, snippets) is restricted-scope data on our server, so the CASA requirement for a public service is not avoided by storing less. [interpretation of S1, S4]

## 8. Alternatives if Gmail API access is not viable

- **Manual logging** (always available; the baseline).
- **User-forwarded emails / paste an email** into an application: no Google scope, user-driven.
- **IMAP with an app password:** possibly workable for personal use only; not investigated or verified here.
- **Other mail providers:** out of scope; `email_connection.provider` leaves room.

## 9. Open items for Phase 5

1. PO creates the Google Cloud project (Personal mode if offered), enables the Gmail API and supplies client id/secret locally.
2. Re-read S1–S6 in the browser and confirm Personal mode, the redirect URI rules and the revocation endpoint.
3. Decide whether email text may be sent to the chosen AI provider (depends on T-005 and that provider's data-use terms).
4. Tune the initial query and confidence thresholds on the PO's real mailbox, with consent.

## Sources (official Google pages, accessed 2026-12-08)

- **S1** Choose Gmail API scopes — https://developers.google.com/workspace/gmail/api/auth/scopes
- **S2** Manage App Audience (Cloud Console Help) — https://support.google.com/cloud/answer/15549945
- **S3** When is verification not needed — https://support.google.com/cloud/answer/13464323
- **S4** Restricted scope verification — https://developers.google.com/identity/protocols/oauth2/production-readiness/restricted-scope-verification
- **S5** Google Workspace API user data and developer policy — https://developers.google.com/workspace/workspace-api-user-data-developer-policy
- **S6** Using OAuth 2.0 to Access Google APIs (refresh token expiration) — https://developers.google.com/identity/protocols/oauth2
- **S7** `users.messages.list` — https://developers.google.com/workspace/gmail/api/reference/rest/v1/users.messages/list
- **S8** `users.messages.get` — https://developers.google.com/workspace/gmail/api/reference/rest/v1/users.messages/get
- **S9** Synchronize clients with Gmail — https://developers.google.com/workspace/gmail/api/guides/sync
- **S10** `users.history.list` — https://developers.google.com/workspace/gmail/api/reference/rest/v1/users.history/list
- **S11** Gmail API usage limits — https://developers.google.com/workspace/gmail/api/reference/quota
- Also consulted: Restricted scopes list (Help) — https://support.google.com/cloud/answer/13464325 (page truncated on fetch; nothing taken from it).
