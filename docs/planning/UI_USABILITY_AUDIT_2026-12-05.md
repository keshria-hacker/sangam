# UI usability audit — 2026-12-05 (SG-0161, SG-0233, SG-0258)

> **Refresh (2026-12-14, Phase 18 P18-DOCS):** tab count is now **29**, Settings 12 × **33** custom sections / 135 schema settings, Knowledge **12** sections. (Earlier refresh 2026-12-11, Phase 6 P6-E: 25 tabs, Settings 12 × 24.) The Dec-5 record and Dec-8 notes stay as written.

> **Status note (2026-12-08, Phase 2D batch FIN-9, Pass 1):** this is the Dec-5 record; its findings are marked below, not rewritten. Tab count is now **24** (REF-10 promoted Data analysis to `create.data`; the §1 list of 23 was true on Dec 5). "Runs centre" / "Activity Tray" labels are now **Runs** (D-REF-1, Phase 2C REF-1/REF-2); the underlying surfaces are unchanged. Closed since Dec 5: `devices.js` `window.confirm` (Revoke all / cert regeneration), the palette focus trap + mousemove re-render, and the workflows-canvas mobile handling — all fixed Oct-29 (`FIX_LOG.md` rows 17–18); native `prompt()`/`confirm()` calls are now **0** in frontend JS (REF-9 canonical confirm overlay; only a comment in `shared/confirm.js` mentions `window.confirm`). Settings is now **12 categories × 19 custom sections** (was 9 categories) and Knowledge is an **11-section tablist** (was one scrolling page). Still true, re-checked 2026-12-08: §2 "Save as Markdown file" accessible name is in `message_view.js`, and `verify_response_action_parity` still pins the 18-button action set. §3's progress displays were not re-probed in FIN-9 — the cited surfaces still exist under their new (Runs) labels.

> **Status note, final pass (2026-12-08, Phase 2D batch FIN-9):** closed since the Pass 1 note above — the Dec-5 leftovers this audit fed: M-P31 (template click preview/confirm), M-P41 (chat export one entry + format choice), M-P43 (Filters gated on a zero-chat account), M-P51 (model picker display name only), M-P53 (inbox → briefings cross-link), M-P55 (error wording unified on "Could not …"), M-P56 bell (badge hidden at 0) — all FIN-5, verified in `docs/planning/RESUME.md` (FIN-5 entry); the app-smoke Tune failure is fixed and the full smoke is green (154 PASS, FIN-6), and the chat-history-ordering abort was already closed at REF-15 (FIN-6 re-proved 9/9 + workspace-tabs `main()` 349 PASS). M-P56's hero clip stays carried as verified not-a-bug. Nothing else in this record was re-probed; the record itself is unchanged.

Recorded audit for the remaining UI-polish batch (D-UIP2-2, D-UIP2-3,
D-UIP2-5). Method: the real message renderer + the real tab registry
in headless Chromium (temporary probe check, deleted after the probe),
the existing browser checks `verify_all_registered_tabs_open` and
`verify_no_duplicate_nav_destinations` re-run fresh, and the automated
image-comparison baseline (`verify_app_smoke.py --visual-only`).

## 1. Navigation destinations (SG-0161)

23 registered feature tabs, all unique, all opening with functional
content (`verify_all_registered_tabs_open`, fresh PASS 2026-12-05):

`work.agents`, `work.code`, `work.workflows`, `work.activity`,
`work.artifacts`, `work.security`, `work.engineering`, `work.devqa`,
`create.documents`, `create.diagrams`, `create.image`, `create.voice`,
`create.design`, `create.media`, `create.studio`, `knowledge.files`,
`knowledge.research`, `knowledge.projects`, `settings.models`,
`library.skills`, `library.mcp`, `library.extensions`,
`library.templates`.

No duplicated nav destinations (`verify_no_duplicate_nav_destinations`,
fresh PASS 2026-12-05 — reopening a feature yields one tab). The
same check also proves each form has exactly one primary action.

## 2. Duplicated-actions survey (SG-0161)

The same 18-button action set renders on all six persisted response
types (plain, doc artifact, code, citation, tool-call, media) —
`verify_response_action_parity` pins this. Survey findings:

| Finding | Verdict |
|---|---|
| "Save answer as a file" (bookmark icon, saves the reply as `.md` via `/files`) vs "Save as document" (saves as a document artifact) — two save actions with near-identical names on one message. | **Fixed in this batch:** the first button's accessible name is now "Save as Markdown file" (`message_view.js` + `tests/e2e/ux-refine.spec.ts`). The visible "Save" text stays — the bookmark icon and the post-save toast ("Saved as a file — find it in Create → Documents") distinguish it. |
| "Copy message" (primary) vs "Copy selection" — both copy, but the second is hidden until text is selected and copies only the selection. | Accepted: different scope, not a duplicate. |
| Code-block controls share the `copy-code-btn` class (Copy, Wrap, Line numbers, Expand, Download code) plus "Open code in Documents". | Accepted: the class is a shared control style; each button has a distinct accessible name. The parity check asserts Copy code by `aria-label="Copy code"`. |
| Knowledge tab: "Export knowledge" (whole bundle) vs "Export JSON" (memories list). | Accepted: different scope, labelled by section. |
| Code tab: Run/Stop, Find code, Terminal (Copy visible / Clear). | No duplication. |
| Topbar: model selector + connection state only (D-UI-4). | No duplication. |

## 3. Progress audit (SG-0233)

Every tool surface, its concise visible progress, and the gap (if any):

| Surface | Progress display | Gap fixed / cited |
|---|---|---|
| Chat | Streaming phases via `response_controller` (rAF-coalesced) | Cited (D-UI-6 / performance batch) |
| Code Agent | **New:** `role="status"` phase line (`data-ca-phase`, per-SSE-step "Step N/M · …" / Done / Failed) + Activity Tray job progress | Fixed this batch (`verify_code_agent_phase_line`) |
| Workflows | Run rows with status + 2 s poll; Runs centre live updates | Cited (workflow-tasks batch) |
| Runs centre | Live progress bar + `Step N/M: action` + live badge | Cited (SG-0654) |
| Research | `role="status"` ("Searching and reading sources…", job status) | Cited |
| Media | `watchJob` status text naming job id + status; terminal states announced | Cited (`verify_media_job_*`) |
| Media Studio | Pipeline status + awaiting-approval announcement | Cited (SG-0010 cluster A) |
| Teams | Live specialist cards (`working…` → done) + job progress `N/M specialists done` | Cited |
| Knowledge crawl | Runs-centre mirror (backend `run_store`) + caller status line | Cited; caller added this batch (SG-0010) |
| Engineering | **New:** per-card `role="status"` "Advancing to {stage}…" while the advance POST runs | Fixed this batch (`verify_engineering_advance_close`) |
| Design Studio | Job status in the studio list | Cited |
| Learn | Study/import `role="status"` lines | Cited; no long-running tool beyond those |

## 4. Command/code separation audit (SG-0258)

| View | Regions | Verified by |
|---|---|---|
| Code tab | Task input (`#caTask`) / run log (`#caLog`) / terminal (`.ca-terminal`, own "Terminal" heading + search/copy) — distinct siblings under `.code-agent` | `verify_command_code_separation` |
| Chat message | Code block (`.code-block` + Copy code) / tool call (`.tool-call` + status) / prose (`.assistant-response`) — distinct elements, none containing another | `verify_command_code_separation` |
| Runs centre | Run rows / live screenshot / progress — separate regions | Cited (`verify_live_activity`) |
| Research report | Question / sources / cited report — separate sections | Cited (`verify_research_workspace`) |

Transitions keep state: switching Code subviews retains the task draft
and the terminal content (same mount); switching chat messages does not
reset another message's actions (per-message nodes).

## 5. Automated image-comparison baseline (SG-0161)

`verify_app_smoke.py --visual-only`, linux baselines, 2026-12-05:
**9/9 PASS at 0.00% changed** (desktop/tablet/mobile × light/dark/
high-contrast) after a reviewed regeneration. The pre-regeneration run
was 8/9: `chat-light-desktop.png` differed by 1.02% — the diff image
showed only the intentional D-UI-11 light-accent change (amber
`#B8651B` → `#96501A` on New chat / send button / Archive summary),
which postdates the 2026-11-29 baselines; re-running without this
batch's files still differed by 1.03%, proving the drift predates this
batch. Baselines regenerated with `--update-visual-baselines` after
that review (`test-results/dec05-uip2-visual-update.log`), then the
verify run passed 9/9 (`test-results/dec05-uip2-visual2.log`).
