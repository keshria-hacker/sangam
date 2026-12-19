# FIX46-K — reference toolkit (Agentic Dev tools Part 13)

Phases stopped, no new features, no push/ZIP. Base `c7de7e72`,
branch `fix46-k`, worktree `~/workspace/sangam-fix46-k`.
Source: Instagram @craftwork.design, given by Abhishek
2026-12-19 23:24 IST. Same-priority builder toolkit; verified live
by public web search 2026-12-19, only search-returned evidence
recorded. Sangam stays Python + vanilla JS; **no code copied, no
names/branding in UI** (pinned). Credit: register row A132 +
`THIRD_PARTY_NOTICES.md` §5 FIX46-K row.

## Verification table

| # | Tool | Verified | What it is (live evidence) | Licence (as evidenced) | Sangam ruling |
| --- | --- | --- | --- | --- | --- |
| 1 | dithercn | VERIFIED | Open-source dither engine for shadcn/ui: tone 0–1 → ordered dots (WebGL/SVG/CSS masks), agent skill; dither-sdk.vercel.app/about | MIT (engine + examples; repo opencoredev/dithercn per registry mirrors) | RECORD-ONLY: decorative dither fights the chalk/paper soul and DESIGN.md no-decoration law; Sangam image tools already exist. |
| 2 | Ulika | VERIFIED | Visual copy/image editor over AI-built sites: click live text/image, edit, publish; design/code locked; free beta, team/agency unpriced (ulika.co via reviews) | Proprietary hosted service; no OSS licence evidenced | ADAPT mechanism: words plain and editable-feeling, design locked — approval copy now states the consequence in plain words. Ideas only. |
| 3 | Alloy CSS | VERIFIED | One-file MIT stylesheet for server-rendered HTML: fixed spacing/radius scales, semantic colour tokens (bg-base/raised, text-primary…), theme builder with contrast checks, agent llms.txt + class checker (alloyhtml.com) | MIT (free, per author + guides; repo alloyhtml/css) | ADAPT pattern: one semantic token vocabulary, one selected-state look — tab-bar look buttons now show the accent-swatch ring. No stylesheet taken. |
| 4 | signoff-ui | VERIFIED | React components to review agent edits hunk-by-hunk across files + approve tool calls (once/session/always, risk, reason); keyboard-first (signoff-ui.vercel.app, dgesteves/signoff-ui) | MIT (site + author post) | ADAPT pattern: plain review summary (file, lines added/removed) before the raw diff; added/removed token tints; approval consequence copy + Deny separation. Per-hunk accept = feature work, not now. |
| 5 | Velork | VERIFIED | AI-native desktop IDE on VS Code: design canvas + code + built-in browser, agents edit layers/code; Hobby free, Pro paid (velork.com/docs) | Proprietary freemium; no OSS licence evidenced | RECORD-ONLY: IDE/canvas product = new-feature territory while phases stopped; Sangam code/design surfaces already exist. |
| 6 | HyprMac | VERIFIED | Hyprland-style tiling window manager for macOS: BSP/dwindle layout, 10 workspaces, keyboard-first, Swift (github.com/zacharytgray/HyprMac) | MIT | RECORD-ONLY: OS window management is outside Sangam; nothing to adapt inside a single-window app. |
| 7 | tweakcn | VERIFIED | Visual theme editor for shadcn/ui: colours/radius/fonts on live components, contrast checker, CSS-variable export; free + Pro tier (tweakcn.com via reviews) | App Apache-2.0 (jnsahaj/tweakcn); **community preset reuse terms not stated** — presets never used | ADAPT pattern: live preview + contrast discipline already native in Theme Studio; fixed its missing selected state (see Alloy row). No presets/code taken. |
| 8 | Superset / Paradev | VERIFIED | One product: Superset renamed Paradev (Oct 2026) — parallel coding-agent workspace, git worktree + branch per task, diff viewer, CLI/MCP (paradev.com, github.com/ParadevAI/Paradev) | MIT now (moved from Elastic License 2.0 on 2026-11-04 per Paradev; older ELv2 records superseded) | RECORD-ONLY: worktree-per-agent orchestration = feature work; Sangam agents/approvals already exist. Counted once. |
| 9 | MiroMiro | VERIFIED | Browser extension + API/MCP: live site → HTML/Tailwind/React section, design tokens (colours/type/spacing/radii) as CSS/JSON/DESIGN.md; free inspect, Pro export (miromiro.app) | Proprietary freemium; no OSS licence evidenced | RECORD-ONLY: site-scraping/token extraction already covered by Sangam design-guide import (A130); copying other sites' design is not a fix-round need. Token-export idea already native (DTCG export). |

UNVERIFIED: none of the nine. Prices/counts are as read in dated
reviews, not re-measured; re-check licences before any future
code-level reuse (none happened here).

## Adaptations (mechanism only, Sangam tokens, lazy surfaces)

All CSS in lazy `mainfiles/frontend/css/surfaces.css`; JS in
dynamically-imported `code-agent.js` / `approvals/strip.js`.
First load measured **453,226 / 455,000 B gz, unchanged by this
batch** (the FIX46-F pin 454,874 had gone stale in later FIX46
merges — re-measured at base `c7de7e72` and both pins updated;
also removed a reference-kit name from a surfaces.css comment
that the FIX46-F branding pin caught after merge).

1. **Agent-edit review, plain first** (signoff-ui pattern):
   code-agent file-edit block summary was `Diff: <path>`; now
   `Changed file: <path> · N lines added, M removed — open to
   review`, and diff lines carry soft `--success-soft` /
   `--danger-soft` token tints (both themes) with the `+`/`-`
   sign still in the text — never colour alone. Hunk headers
   quiet (`--text-tertiary`).
2. **Approval consequence in plain words** (signoff-ui + Ulika
   copy pattern): approval strip now says "Nothing runs until
   you allow it. Deny stops this step."; Deny is visually
   separated from Allow/Always.
3. **Theme-token selected state consistency** (Alloy/tweakcn
   pattern): Theme Studio tab-bar look buttons set
   `aria-pressed` but showed no selected state; they now use the
   same accent ring as the accent swatches — one selected look
   across the token editor. No hardcoded colour added (pinned).

Record-only with reasons: dithercn, Velork, HyprMac,
Superset/Paradev, MiroMiro (table above). Per-hunk accept/reject,
canvas IDE, worktree orchestration, site extraction = feature
work for when phases resume, not smuggled into a fix round.

## Pins

`tests/test_fix46k_reference_toolkit.py` (5): plain diff summary +
token tints + no hardcoded colour, approval copy + Deny
separation, tab-bar selected ring, no tool branding anywhere in
frontend, first-load exact pin. FIX46-F pins (6) re-measured and
green again.
