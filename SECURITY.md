# Sangam — Security Policy

**Updated 2026-12-26** (state re-checked; first written 2026-12-25). This document describes how Sangam
protects the owner's data and authority today, on the
`development` branch, and — just as plainly — what it does not
yet prove. Architecture background: [ARCHITECTURE.md](ARCHITECTURE.md).
Programme state: [docs/planning/CURRENT_STATE.md](docs/planning/CURRENT_STATE.md).

Sangam is a **local-first workspace for one person**. It is not
claimed perfect, and no security claim here extends beyond the
legs actually exercised (§12).

## Contents

1. [Supported version](#1-supported-version)
2. [Reporting a vulnerability](#2-reporting-a-vulnerability)
3. [Threat model and trust boundaries](#3-threat-model-and-trust-boundaries)
4. [Accounts, sessions and CSRF](#4-accounts-sessions-and-csrf)
5. [Paired devices](#5-paired-devices)
6. [Agent authority: approvals and the never-Always floor](#6-agent-authority-approvals-and-the-never-always-floor)
7. [Automations and email](#7-automations-and-email)
8. [Secrets](#8-secrets)
9. [Network exposure](#9-network-exposure)
10. [Data home, backup and restore](#10-data-home-backup-and-restore)
11. [Code, browser and content boundaries](#11-code-browser-and-content-boundaries)
12. [Audit, known limits and unproven legs](#12-audit-known-limits-and-unproven-legs)
13. [Deployment checklist](#13-deployment-checklist)
14. [Parked by owner decision](#14-parked-by-owner-decision)
15. [Defensive-only security tooling](#15-defensive-only-security-tooling)

---

## 1. Supported version

Only the latest `1.x` release receives security fixes. Sangam
has owner-scoped local accounts — no multi-tenant RBAC,
OAuth/SCIM, or admin role — by design (ARCHITECTURE.md §1).

## 2. Reporting a vulnerability

Do **not** open a public issue for a security concern.

Report it privately via a GitHub Security Advisory on
`keshria-hacker/sangam`
(github.com/keshria-hacker/sangam/security/advisories), with
reproduction steps and impact details. Until a fix ships, do not
include the vulnerability details in any public issue,
discussion, or commit message.

Never include a real provider key, password, token or personal
data in a report. If a secret was exposed while reproducing,
rotate it first and say that you did.

## 3. Threat model and trust boundaries

Sangam assumes:

- **The owner's computer and owner session are trusted.** Anyone
  with the unlocked owner session, or with read access to the
  data home and `.env`, effectively has the owner's Sangam.
  Protect the machine account and the data folder accordingly.
- **The model is not trusted.** Model output — local or cloud —
  is untrusted input. It can propose actions; it cannot grant
  itself authority. Every effect passes the approval kernel (§6).
- **Content is not trusted.** Web pages, documents, emails,
  tool-server/connector/skill definitions and imported files can
  carry instructions or payloads. They are data, never authority:
  instructions inside content do not become owner instructions.
- **The network is not trusted.** LAN and internet callers are
  refused by default (§9). A paired phone is a scoped device,
  not the owner (§5).
- **A copied database is not trusted.** Restored, imported or
  adopted data keeps its content and loses its authority until
  the owner re-arms it (§10).

What Sangam defends, in order: the owner's authority (nothing
deletes, publishes, spends or sends without the required
approval), the owner's secrets (keys and tokens, §8), the
owner's data (owner scoping, backup integrity, §10), and the
owner's machine (code/browser boundaries, §11).

Out of scope: a compromised owner machine or browser, a provider
the owner chose to send data to, and physical access to an
unlocked device. Sangam cannot defend those, and does not claim
to.

## 4. Accounts, sessions and CSRF

- **Passwords** are hashed with **scrypt** (N=16384, r=8, p=1,
  per-password salt), computed off the event loop. Plaintext
  passwords are never stored or logged.
- **Sessions** are server-side records with a 30-day lifetime,
  presented as a Bearer token or an **HTTP-only cookie**
  (`sangam_session`). When both are present, both are checked.
  Logout and password change revoke sessions; restore deletes
  them (§10).
- **CSRF** uses the double-submit cookie pattern: state-changing
  cookie-authenticated requests must present the `sangam_csrf`
  cookie value in the `X-CSRF-Token` header. The check runs in
  middleware before routing. Narrow exceptions exist only where
  the endpoint itself is the credential (login/registration,
  pairing claim, share-link redemption — exact paths only), and
  a stray API-key header next to a real session cookie does not
  skip the check.
- **Rate limiting** covers auth and API routes (in-memory by
  default, Redis-backed when `REDIS_URL` is set), and login
  failures do not reveal whether an account exists.
- **Recovery codes / one-time codes** are shown once, stored
  SHA-256-hashed, and single-use (§8).
- **Delete account** (Settings → Profile & password, linked from
  Privacy & Data) is owner-session only — a paired phone or API
  token cannot do it — and requires the password plus typing the
  username, under CSRF and the login rate-limit tier. It deletes
  the account and the data it owns (chats, settings, provider keys,
  tokens, sessions, paired devices, uploads, saved memories) in one
  transaction, signs the device out, and leaves other accounts and
  legacy ownerless rows untouched. Backups/exports the owner made
  and server logs are not deleted; the deletion is recorded in the
  server log with row/file counts.

## 5. Paired devices

Phone linking is owner-initiated: **Settings → Devices → Link
your phone**, scan the QR code, approve the device. Pairing
claims are single-use — two simultaneous claims cannot both mint
a device token.

A paired device session is **scoped, and the scope cannot grow
from the device side**:

- It is not the owner session and does not inherit owner
  authority.
- **It cannot mint credentials** — no new API tokens, no new
  pairings, no password or recovery changes.
- It cannot widen its own scope, approve its own escalation, or
  turn LAN access on.
- The owner can revoke a paired device at any time; restore
  revokes all of them (§10).

Shown-once secrets copied on the phone go through the LAN-safe
clipboard helper, never a raw clipboard bypass.

## 6. Agent authority: approvals and the never-Always floor

This is the centre of Sangam's security design. It is
**effect-based and fail-closed**, and it applies on every path —
agent loop, chat, workflows, automations, and the sneaky paths:
restore, undo, resume, replay, version-restore, enable-arming.

### 6.1 The floor

**Delete, publish, spend and send** are the never-Always kinds.
No blanket policy — `allow_always`, `automatic`, a standing
grant, a restored setting — can ever cover them. Each such
action needs the owner's explicit approval for that action.

Classification is by effect, not by tool name alone:

- Built-in tools whose effect is on the floor whatever the
  arguments say (delete note/artifact/automation, publish,
  generate media, delegate spending work, run a workflow, …).
- Arming tools (`set_automation_enabled`,
  `set_workflow_enabled`) are on the floor when they switch
  something **on**; switching off is always safe; an unreadable
  argument fails closed.
- Creating or editing an automation/workflow is a floor action,
  because it can plant send/spend steps the owner then arms.
- Model-chosen web egress (search query, page URL) is a send:
  the exact query/URL is shown for approval, because it can
  carry private text read earlier in the run. The owner's own
  manual search toggle is separate consent.
- Shell commands are classified by what they do: a delete or
  publish spelled through the shell is still a delete or
  publish.
- Dynamic tools (external tool servers, connectors, OpenAPI
  tools) are judged by the effect their name and arguments
  declare; a name that says delete/publish/send/pay is on the
  floor even with no matrix row.
- An unknown tool or unreadable effect classifies as **ask**,
  never blanket-allow.

### 6.2 Denial beats automatic

The permission policy layers as **blacklist > whitelist > tool
default**. A blacklisted call — destructive targets such as
filesystem roots, the home directory, credential files — is
**denied even under the `automatic` approval policy**.
`automatic` may skip asking; it may never skip a denial. Every
denial cites the rule that fired and, for destructive shell
commands, a recovery hint toward a safer command.

### 6.3 Hash-bound, exactly-once approvals

- An approval shows a server-computed, redacted summary of
  exactly what will happen, and carries a **hash binding it to
  that exact effect**. An approval presented for a different
  effect — edited recipient, amount, destination — does not
  verify. Fail closed.
- The intent is **claimed before the effect runs**
  (claim-before-effect), so a retry or replay of the same
  intent cannot apply it twice. The same claim key with a
  different effect is a conflict, never a pass.
- Pending approvals expire; restore expires them rather than
  deciding them for the owner (§10).
- Concurrent runs cannot double-spend or double-run tools in
  the same chat; budget reservations are taken before model
  calls that count against a cap.

## 7. Automations and email

- **AI-drafted automations are never auto-activated.** A draft
  is inert until the owner reviews and arms it — and arming is
  a floor action (§6.1). The same holds for workflows.
- **Default-off, and no reactivation by edit:** new
  automations/workflows start disabled; updating one through
  the API cannot silently re-enable it; a disabled automation
  does not fire on any path, including its public webhook.
  Version-restore, undo, resume and replay go through the same
  checks — an old enabled version does not come back armed.
- **Scheduler truth:** if the scheduler is off, the UI shows it
  off. Sangam never displays "enabled" for something that
  cannot run.
- **Email never auto-sends.** Agents and automations create
  **drafts**; sending mailbox email is always the owner's
  explicit, confirmed action. There is no send tool for the
  agent to call.
- **Reconciling notifications:** the one deliberate exception is
  a **notification channel the owner personally configured**
  (chat/webhook/email/push) with per-event toggles that are
  **off by default**. That channel may deliver the owner's own
  notifications — reminders, run finished, budget blocked —
  because the owner set it up and opted each event in. It is
  not agent-composed mail, it cannot be created or re-pointed
  by an agent or automation, its secret is encrypted and never
  returned, delivery failures never leak the channel URL (a
  webhook URL is itself a credential), and repeated failures
  auto-disable the channel. Draft-only email and owner-opted-in
  notifications are different authorities, kept separate.

## 8. Secrets

- **Provider keys at rest** are encrypted with **Fernet
  (AES-128-CBC with HMAC-SHA256)** under `MASTER_KEY` from the
  environment. Keys are write-only from the UI: saved keys are
  masked on read and never returned. A missing/invalid
  `MASTER_KEY` is a named 503, not a silent failure. Whoever
  holds both the database and `MASTER_KEY` holds the keys —
  back them up together, protect them together, and rotate
  `MASTER_KEY` if either may have leaked (rotation means
  re-entering provider keys).
- **Tokens are hashed at rest** (SHA-256): personal API tokens,
  share links, recovery/one-time codes, pairing secrets. The
  raw value is **shown once** at creation and never stored;
  losing it means minting a new one. Share links expire and can
  be revoked; turning sharing off revokes them.
- **Redaction:** secrets are scrubbed from logs, error messages,
  stored replies, approval summaries, audit exports and
  validation errors (which report location/type only, never the
  submitted value). Webhook URLs and channel secrets are
  stripped from delivery errors.
- **Keys in chat:** never send a provider key in a chat message
  to anyone, including support. Paste keys only into
  **Settings → Provider API Keys** on your own Sangam.
- **Secret-shaped fixtures** are scrubbed from the repository
  and rescanned before any delivery archive, so fake test keys
  cannot trip — or mask — real secret scanning.

## 9. Network exposure

Sangam is built to be safe on loopback by default and explicit
about everything beyond it.

- **Host validation (outermost middleware):** a DNS-rebinding
  hostname is refused before CSRF, the LAN gate, static serving
  or routing. Loopback, LAN-IP, local hostname and private-
  network hosts pass with no configuration; a custom public
  hostname passes only when the operator named it
  (`SANGAM_ALLOWED_HOSTS`, `SANGAM_EXTRA_ORIGINS`, or
  `ALLOWED_ORIGINS`). Wildcard or malformed origins are dropped,
  never interpolated into policy.
- **LAN gate (fail-closed):** non-loopback requests are refused
  unless the owner has turned LAN/phone access on, and TLS is
  required when `LAN_REQUIRE_TLS` is on. Loopback — the owner's
  own machine — is always exempt. API docs (`/docs`) are
  loopback-only.
- **TLS:** browser/LAN modes can serve HTTPS directly; with TLS
  the backend is the entry point and serves the frontend
  same-origin, so the page never calls a plain-HTTP API from an
  HTTPS page. For public exposure use a reverse proxy with TLS
  (§13).
- **Desktop HTTP caveat, stated plainly:** the desktop window
  talks to its own backend over **plain HTTP on loopback**
  (127.0.0.1). That traffic never leaves the machine, which is
  why it is acceptable — but it is not encrypted, and any local
  process could in principle talk to the same port. The session
  and CSRF checks still apply; the trust assumption is the
  owner's machine (§3). Do not port-forward the desktop backend
  to a network.
- **CORS** allows only the configured origins (the loopback
  5500 frontend by default), with credentials; no `null` origin.
- **Security headers** on every response: a Content-Security-
  Policy with `default-src 'self'`, no `unsafe-eval`, no CDN
  allowances (libraries are vendored), `object-src 'none'`,
  `frame-ancestors 'none'`; plus `nosniff`, a Permissions-Policy
  (microphone/geolocation for the app itself, camera/payment/
  USB off), and HSTS in production.
  - **The one honest CSP exception:** `script-src`/`style-src`
    keep `'unsafe-inline'`. Sandboxed design/HTML/React
    previews inherit the app policy and their inline
    scripts/styles *are* the feature; the shell also carries
    inline boot scripts and style attributes. Removing it needs
    previews served from a dedicated endpoint with their own
    policy — recorded as the honest remainder, not faked.
    Preview frames themselves are sandboxed with their own
    restrictive policy where served as documents.
- **Body limits and rate limits** bound request size and rate
  before routing (§4, ARCHITECTURE.md §3.3).

## 10. Data home, backup and restore

- **One data home, no split-brain.** Source mode
  (`mainfiles/history/`) and desktop mode (`SangamData/history/`)
  are reconciled by a single resolver: an empty chosen home
  adopts the populated sibling by copy (original untouched), two
  populated homes produce a plain warning naming both folders
  and are never auto-merged, and a swapped/restored database is
  detected by identity marker. Detail: ARCHITECTURE.md §5.3.
- **Backup format:** a folder with the database copy, its file
  stores, and a `manifest.json` (Sangam marker, per-file hashes,
  table row counts), renamed into place only when complete.
  Verification hash-checks every manifest file and compares row
  counts; a tampered manifest cannot point verification outside
  the backup folder.
- **Restore quarantine — content kept, authority removed.**
  Before a restored/copied/imported/adopted database serves
  anything, in place at the SQLite level:
  - workflows and automations switched **off**, next run
    cleared, workflow webhook token/secret cleared;
  - personal API tokens and paired devices **revoked**;
  - pending pairings, auth sessions and phone-approval tokens
    **deleted**;
  - password-reset tokens marked used;
  - pending agent/hook approvals **expired**, never decided;
  - tool permissions `allow_always` reset to `ask`;
  - custom agents `automatic` reset to `default`, tool-server
    exposure and share links off;
  - external tool servers (MCP/OpenAPI) **disabled** until
    re-approved;
  - integration rows holding a stored credential that can act
    outward by themselves — result-posting connections, email/
    CalDAV accounts, private calendar subscriptions, watched
    folder/repo syncs, telemetry export, provider connections,
    public embed widgets — switched **off**, notification
    channels auto-disabled with a plain reason, published-page
    links revoked. Rows and encrypted credentials are kept, so
    the owner reviews and turns back on only what they still
    want; nothing posts, sends, syncs, exports or spends just
    because a backup file was copied in.
  A pre-quarantine snapshot is taken first, counts are recorded
  in a plain notice, and no secret values are read. Tables or
  columns missing from an old backup are skipped, not fatal.

## 11. Code, browser and content boundaries

- **Agent code/shell** runs under the permission policy (§6.2):
  destructive targets denied, config-file tampering denied,
  floor effects approval-gated. Sandbox claims are honest:
  where execution is not truly isolated, Sangam says so instead
  of labelling it sandboxed.
- **Browser tasks** (headless Chromium) treat pages as
  untrusted: page content cannot grant authority, downloads and
  navigation stay inside the task's approved scope, and egress
  to model-chosen URLs is confirmed (§6.1). Known
  tracker/analytics subresources are blocked by default (the
  page asked for is never blocked; count reported). Batch page
  reads are bounded (≤8, ≤4 in flight, one per host) and honour
  robots Crawl-delay and Retry-After. Sangam does **not** do
  anti-detect/fingerprint spoofing, stealth evasion or proxy
  abuse (given #125 boundary, credit A140): it identifies
  itself honestly and respects site terms.
- **Markdown and rendered content** cannot smuggle authority:
  phishing forms and hidden links in model/markdown output are
  neutralised, raw HTML is sanitised before render, and share
  pages carry their own restrictive CSP.
- **Memory scope:** what the agent remembers is owner-scoped;
  one account's memory, chats and files never surface in
  another's context or retrieval.
- **Egress ledger:** external sends are recorded, so the owner
  can audit what left the machine, when, and under which
  approval.

## 12. Audit, known limits and unproven legs

- **Audit:** tool calls are journalled with their approval
  context; security events, egress and approval decisions are
  recorded owner-scoped and exportable. Audit records carry
  redacted summaries, never secret values.
- **Known limits (2026-12-26):**
  - Not perfect and not gate-passed; programme position is in
    [docs/planning/CURRENT_STATE.md](docs/planning/CURRENT_STATE.md).
  - **Windows legs unproven here:** native GUI/WebView2,
    installer, Search/taskbar, microphone. Linux frozen-bundle
    proof does not cover them; the owner's laptop retest does.
  - **Live legs unproven without keys/devices:** real provider
    runs, a real mailbox, real-time voice, phone quality beyond
    pairing. Fixtures do not earn these claims.
  - The CSP `'unsafe-inline'` remainder (§9) and the desktop
    loopback-HTTP caveat (§9) stand until their fixes land.
  - Single-owner design: no multi-tenant isolation to lean on
    if you expose an instance to other people. Don't.

## 13. Deployment checklist

Sangam's default posture is loopback-only. **Do not expose an
instance to the public internet without all of:**

- [ ] `ENV=production`
- [ ] Strong `ALLOWED_ORIGINS` (exact origins, no `null`, no
      wildcard)
- [ ] Your public hostname in `SANGAM_ALLOWED_HOSTS`
- [ ] A reverse proxy with TLS in front; LAN gate and
      `LAN_REQUIRE_TLS` reviewed for your network
- [ ] `MASTER_KEY` generated for this instance, stored with the
      data it protects, rotation plan noted (§8)
- [ ] Rate limits reviewed for your threat model; `REDIS_URL`
      set if more than one process serves traffic
- [ ] Backups running and a restore rehearsed (§10) — an
      untested backup is a hope, not a backup
- [ ] Paired devices and personal API tokens reviewed; anything
      unrecognised revoked
- [ ] The understanding that this is still one person's
      workspace (§3, §12), not a multi-user service

## 14. Parked by owner decision

The following stay **flagged and unbuilt** until the owner
explicitly decides otherwise. Their absence is deliberate, not
an oversight:

- voice cloning,
- face-swap,
- analytics / telemetry beyond owner-opted-in local export,
- OS tweaking,
- computer control (driving the owner's desktop outside Sangam).

## 15. Defensive-only security tooling

Sangam's security features exist to protect the owner's own
Sangam and machine: guardrail probes red-team **Sangam's own**
approval and permission layers, writing tools are for writing
and paraphrase (not detector evasion), and security analysis is
defensive — auditing the owner's configuration, dependencies
and exposure. Sangam does not ship tools for harming others,
stripping model safety, or ignoring licences, and a locally
installed model the owner chose remains the owner's
responsibility under §3.

The boundary is plain: Sangam will not build or run exploit,
command-and-control, lateral-movement, privilege-escalation or
credential-theft tooling, and it will not attack another person's
system, account or data — whoever asks. What it does instead is
engagement discipline for checking the owner's own setup: before
any security check stage runs, the owner confirms the rules in
plain words (my own Sangam/code or a system I am allowed to test;
nobody else's; only to find and fix problems), sees the plan,
and approves that exact plan. A plan starts unapproved, changing
it voids the approval, and a paired phone or an API key can
never give that approval — nor create or change a campaign,
plant findings, run a stage, execute a cleanup plan, or run
the guardrail probes; the whole self-test is owner-session
only, reads aside. A restored plan returns unapproved in any
spelling. Checks run only over code the owner
pastes in, and fixing is verified with an honest before/after
record. Given reference #124 was adapted on exactly this
defensive basis (credit A139).

---

*See also: [ARCHITECTURE.md](ARCHITECTURE.md) for how the pieces
fit, [docs/OPERATOR_RUNBOOK.md](docs/OPERATOR_RUNBOOK.md) for
operating Sangam, and
[docs/planning/CURRENT_STATE.md](docs/planning/CURRENT_STATE.md)
for what is proved, what is owed, and what is not claimed.*
