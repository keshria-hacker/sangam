# FIX2-SCREENS — whole-app black-box defect hunt + fix (fix-and-perfect round 2, batch B)

Branch `fix2-screens` from `58997da3` (Phase 51 COMPLETE, phases
STOPPED). No new features, counts unchanged **729/4/0**, no new
route/table/tool/step/tab/setting, no Alembic migration, language
held, flagged untouched, no push/packaging. RESUME/CODEX heads are
the coordinator's — not edited here.

## Method (black-box, real backend + Chromium, text-only)

Every destination (Overview, Work, Create, Knowledge, Library,
Settings) and all 30 feature sections opened in one session each:
fresh DB desktop 1280×900 + mobile 390×844, filled DB (project +
artifact seeded; several seed shapes rejected by validation, so
"filled" is partial — recorded honestly) desktop + mobile, and a
simulated-500 mode (every non-auth API returns 500 with a marker
detail) desktop. Per screen: document overflow, page errors,
failed requests, visible text, loading/fake-empty/error wording,
raw-detail leakage, small targets, sliver fields, CLS
(layout-shift observer), focus after open. Targeted follow-ups:
typed-word survival across tab switches, double-click submit,
slow (3 s-delayed) Library load, error wording.

Clean before fixes: zero document overflow on all 36 screens in
every mode; no page errors except the Design sandboxed-preview
console error (`localStorage` in the sandboxed iframe, pre-existing,
recorded below); error mode mostly plain with retry — no
fake-empty list found except the wording defects below; slow
Library shows Loading + `aria-busy`; typed project name survives
tab switches; project save double-click posts once.

## Defects found and fixed (`ab793dfc`)

1. **44px coarse floor still missed most of the app (P1 mobile).**
   The floor had been applied screen by screen (P39–P51); measured
   at 390px, tool-body form controls sat at **40px on nearly every
   screen** (Agents 11, Security 15, Engineering 12, Calendar 31,
   Skills 11 small targets…), plain `.btn` buttons at **36px**
   (Security tool toggles) / **34px** (Saved-outputs actions), and
   Poster colour swatches at **32×32**. One floor for the whole
   tool body now (button/summary/select/input, `!important` per
   the P40 functional-floor precedent — specificity losses had
   left inputs at 40px). Retest filled-mobile sweep: **small = 0
   on all 36 screens** except one inline paragraph link
   ("Project repository", 17px, WCAG inline-link exception).
   Desktop unchanged.
2. **Phone sliver fields (P1 mobile).** Flex form rows squeezed
   fields instead of wrapping: Voice select **22px** wide, Studio
   pipeline fields **30–36px**, Home sync fields **24–69px**,
   Workflow name **52px**, Agents/Studio selects **42px**, Code
   lookup select **25px**, Calendar colour input **6px**. Rows now
   wrap fields to a usable width; bare selects get a 7rem floor;
   colour inputs keep 44px. Probe: no sliver fields on any screen.
3. **Layout shift on first open (P2).** Measured CLS before:
   Home **0.39 desktop / 0.71 mobile**, Library Skills 0.56/0.58,
   Night 0.24/0.33, Calendar 0.25/0.20, Files 0.15/0.29,
   Reference mobile 0.24. Causes: async sections inserting above
   settled content and the 200px Home loading block collapsing to
   a one-line empty state. Async containers now reserve close to
   their settled fresh height (Home everyday/starts, Library
   recommendations/discovery, Night caps/suggestions/queue/report,
   Calendar body); Home loading block is one calm line. After
   (probe, same order): Home **0.16 / 0.28**, Calendar
   **0.04 / 0.02**, Night **0.09 / 0.12**. Library Skills reads 0
   in probe order (already loaded via the Library destination);
   the reserve is in place for first-open. Remaining shift is
   mostly the Home setup banner (only when no model is connected;
   reserving it would leave a permanent gap for connected users)
   and Files/Reference catalogue growth — recorded, not claimed
   solved.
4. **Textarea auto-focus popped the phone keyboard (P2 mobile).**
   Opening Image, Code or Design focused its textarea on coarse
   pointers, covering the just-opened tab with the keyboard.
   Auto-focus is fine-pointer only now; desktop behaviour
   unchanged (probe-verified both).
5. **Error states named the wrong screen / raw detail only (P2
   honesty).** With the shared Library load failing, the Skills
   and Tool-servers tabs said "Could not load extensions:
   <raw detail>" with a "Retry loading extensions" button.
   Projects showed only the raw server detail as its status.
   Both now say plainly what failed ("Could not load Skills just
   now. Your saved work is safe — try again."), detail kept in the
   title, retry unchanged. Tabs-suite pins updated to the new
   wording (the old pins asserted the raw detail verbatim).

## Verification

- `tests/e2e/probe_fix2_screens.py` (new, standalone): **23/23
  PASS** — all 36 screens fresh desktop+mobile (overflow, page
  errors, 44px floor, slivers), CLS thresholds on the worst
  screens, autofocus on/off, typed survival, double-submit once,
  error honesty, slow state.
- `tests/test_fix2_screens.py` (new static pins, 6) +
  `test_p51_ui44_chat.py` + `test_p12_perf.py` via isolated
  runner: **23 passed**.
- Tabs suite subset (`verify_library_recovery`,
  `verify_projects_recovery`, `verify_library_empty_and_no_results`):
  **4 PASS** lines, exit 0. Full tabs 406 + smoke 155 not re-run
  in this batch — coordinator seam should re-run them.
- Retest sweeps after fixes: filled-mobile (small=0, overflow=0,
  no page errors beyond the Design sandbox console) and
  error-desktop (plain error + retry on every screen; Library
  sections now name themselves).

## Remaining / honest leftovers

- Design preview sandboxed iframe still logs a `localStorage`
  console error on open (pre-existing; preview itself works).
- CLS not zero: Home setup banner insertion (no-model first run),
  Files sections, Reference tool-catalogue growth.
- Library Skills/Tool-servers still share the extensions load —
  one failure blocks all three sections (now named honestly with
  retry); decoupling MCP's own endpoints is a bigger change.
- "Filled" seeding was partial (project + artifact landed; other
  seed shapes need their real payloads) — filled-state coverage
  beyond that is the existing suites' job.
- Owner laptop/phone retest still pending for everything; nothing
  here is claimed fixed for Abhishek until he retests.
