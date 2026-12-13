# P16-REF — "30 Claude skills" post audit (Phase 16)

Branch `phase16/ref-skills`, base `52b43d73`. Counts unchanged
729/4/0; 4 Partials stay Partial; i18n held; flagged untouched; no
push/packaging/merge; no screenshots sent. Source: Instagram post by
@leadgenman (2026-12-10). Only the 9 named projects were audited —
the post's other teams (UI/office/growth/safety) were not extracted
and their contents are not invented here.

## Verified table (GitHub API, 2026-12-14)

Post star claims were close but all slightly stale (under by
1–3k); corrected values below. No claim was inflated.

| Project | Canonical repo | Post stars | Verified stars | Licence | Verdict |
|---|---|---:|---:|---|---|
| Superpowers | obra/superpowers | 335k | 337,258 | MIT | WEAKER (small) |
| Addy Osmani Skills | addyosmani/agent-skills | 123k | 124,546 | MIT | WEAKER (small) |
| CLI-Anything | HKUDS/CLI-Anything | 71k | 73,197 | Apache-2.0 | WEAKER |
| Chrome DevTools | ChromeDevTools/chrome-devtools-mcp | 62k | 63,562 | Apache-2.0 | ALREADY HAS (mostly) |
| Agent Browser | vercel-labs/agent-browser | 55k | 56,224 | Apache-2.0 | ALREADY HAS |
| Plannotator | backnotprop/plannotator | 17k | 17,328 | Apache-2.0 | LACKS (deferred) |
| Firecrawl | firecrawl/firecrawl | — | 220,032 | AGPL-3.0 | ALREADY HAS (mostly) |
| Hallmark | Nutlope/hallmark | — | 69,988 | MIT | WEAKER |
| Last 30 Days | mvanhorn/last30days-skill | — | 84,090 | MIT | WEAKER |

## Per-project evidence + what was taken

- **Superpowers / Addy Osmani (MIT, ideas in Sangam's own words).**
  Sangam's engineering pack already had grill/spec/tickets/TDD/
  review/handoff/retro. Missing mechanisms: verification-before-
  completion with anti-rationalisation, doubt-driven development,
  source-driven development. **Taken:** three new engineering skills
  `verify-before-done`, `doubt-check`, `source-check` (original text,
  pack + index regenerated; 43 → 46 indexed skills).
- **CLI-Anything (Apache-2.0, idea only).** Sangam had OpenAPI→tools,
  MCP catalogue and programmatic tools, but no path from a program
  already on the machine to an agent-usable skill. **Taken:**
  `backend/skills/cli_draft.py` parses pasted `--help` text (never
  runs the unknown program) into a draft skill body via the existing
  creator route (`cli_help`/`program` fields); publish still needs
  the evaluate gate, and the draft instructs ask-before-changing.
  Their generated per-app CLI harnesses were NOT taken.
- **Chrome DevTools MCP (Apache-2.0).** ALREADY HAS the core:
  contained browser agent (allowlist, per-mode approval, secret
  redaction), a11y snapshots, screenshots, console/page-error capture
  in the render checker. **Deferred:** live network/perf-trace
  inspection of the user's own app — a bigger driver surface; record
  for a future browser batch, not faked here.
- **Agent Browser (Apache-2.0).** ALREADY HAS: accessibility-tree
  refs (`a11y` ultrafast mode + `a11y_snapshot`), contained profile,
  consequential-action review. Its covered/hidden click-failure
  honesty is noted for the same future browser batch.
- **Plannotator (Apache-2.0).** LACKS inline plan annotation
  (comment on a plan line, send feedback back). Sangam has plan/
  approval flows but no per-line markup. **Deferred with reason:**
  needs UI + storage + agent feedback loop designed together; a
  backend-only stub would be dead code. Next candidate batch.
- **Firecrawl (AGPL-3.0 — ideas only, nothing copied).** ALREADY HAS
  pinned fetch, clean-text extraction, crawl jobs with robots/
  filters/resume, URL seeding. **Deferred:** schema-shaped structured
  extraction and site-map endpoint — real but separable; not squeezed
  into this batch unverified.
- **Hallmark (MIT, idea only).** Sangam's slop checks judged tokens/
  gradients/contrast/placeholder/invented stats, but not the
  machine-made tells: eyebrow label above every heading, one coloured
  word per headline, a form that swallows input. **Taken:** three
  WARN-only reflex rules in `render_check.py`
  (EYEBROW-OVERUSE / ACCENT-WORD / FAKE-FORM) + heading/form
  collection in `render_snapshot.js`. WARN never gates the finish —
  a build with a reason may overrule, on the record. Their 50 themes
  and photo library were NOT taken (Sangam has its own DESIGN.md).
- **Last 30 Days (MIT, idea only).** "Discussions" focus only biased
  web-search queries; no engagement signal, no recency window.
  **Taken:** `backend/research/discussion_rank.py` — keyless Hacker
  News (Algolia) + Reddit public search, log-engagement × 10-day
  half-life decay inside a stated 30-day window, cross-source merge,
  plain-language momentum; wired into discussions-focus research
  ahead of web results. No keys, no logged-in sessions, no cookies;
  a dead source contributes nothing. Their 15+ walled sources
  (X/TikTok/etc. via user sessions) were NOT taken — Sangam does not
  borrow the user's logged-in accounts.

Credits: THIRD_PARTY_NOTICES.md row + register A126. No upstream
code copied anywhere in this batch; no names/branding in UI. No new
routes/tables/settings/tools (route pin stays 1307); email still has
no send tool.

## Evidence

New `tests/test_p16_ref_skills.py` 6 passed (5 failing-first).
Neighbours: render-check + route + skill packs (count pins updated
6→9 rules in-batch). See commit message for the full run list.
