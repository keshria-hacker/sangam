# FIX3-SCREENS-SMOOTH — screen smoothness hunt + fix (fix-and-perfect round 3)

Branch `fix3-ui` from `6317492b` (round 2 seam, phases STOPPED).
No new features, counts unchanged **729/4/0**, no new
route/table/tool/step/tab/setting, no migration, language held,
flagged untouched, no merge, no push. RESUME/CODEX heads are the
coordinator's — not edited here.

## Method (black-box, real backend + Chromium, text-only)

Every destination (Overview, Work, Create, Knowledge, Library,
Settings) and all 30 feature sections: fresh DB desktop 1280×900 +
mobile 390×844, filled (project + artifact seeded with long names;
other seed shapes rejected by validation, recorded honestly),
simulated-500 (every non-auth API 500 with a marker detail) desktop
+ mobile, slow (2.5 s-delayed API) mobile. Per screen: document
overflow, page errors, whole-document touch targets (round 2
measured the tool body only), CLS with shift sources on the worst
screens, running animations (layout-property / double / infinite),
unnamed/unlabelled controls, duplicate ids, raw wording. Targeted
follow-ups: typed-word survival on every screen, tab-switch timing
+ long tasks, scroll restore, scroll frame gaps, focus steal from
the composer, keyboard Tab walk + tab-strip arrows + Escape,
resize 1280→390→640→320→1280.

Clean before fixes: zero document overflow on all 36 screens in
every mode and at every resize; no page errors beyond the known
Design sandboxed-preview console error; no layout-property or
double animations running; typed words survived on 35/36 screens;
scroll frame gaps 17 ms median/max on the longest screens; error
mode plain with retry almost everywhere; slow mode mostly Loading
+ `aria-busy`.

## Defects found and fixed (`f8e7d5a7`)

1. **Layout shift remained on first open (P1 smoothness).**
   Measured CLS before (fresh page per screen): Library
   **0.53 desktop / 0.52 mobile**, Tool servers **0.65 mobile**,
   Reference **0.37**, Workflows **0.39 mobile**, Files
   **0.33 mobile**, DevQA **0.27 mobile**, Home **0.16 / 0.32**,
   Activity 0.14–0.16, Night 0.15 mobile. Shift sources showed
   four causes: (a) async lists (skills, catalogue, templates,
   starters) growing from a one-line loading note and pushing
   settled sections through the viewport; (b) the Home setup
   banner inserting 133 px / 303 px above settled content;
   (c) on phones, opening the first tool tab grew the tab strip
   3 px and shifted the whole app (CLS 0.13–0.17 alone);
   (d) scrollers changing width by the scrollbar when async
   content made them scrollable. Fixes: loading-state-only
   reserves (`:has` the lone loading line, past one viewport
   where the settled list is taller than the screen, so filtered
   lists keep no blank tail), Home banner rendered immediately
   from the last known answer (reserve only on a first-ever
   visit), coarse tabs exactly 44 px tall close-or-not,
   `scrollbar-gutter: stable` on the main scrollers. After
   (probe, same order): desktop Home **0.067**, Library
   **0.004**, Tool servers **0.011**, Reference **0.006**,
   Workflows **0.036**, DevQA **0.079**; mobile Home **0.011**,
   Library **0.011**, Tool servers **0.007**, Reference
   **0.020**, Files **0.062–0.085** (Knowledge lazy-mount reserve; first probe read 0.079, repeat reads exposed 0.30–0.37 before that reserve), Security **0.021**. Remaining
   ≥0.1: Workflows/Activity/Night mobile (0.11–0.13, panels
   settling at different heights) and Security/Night
   desktop (0.11–0.16) — recorded, not claimed zero.
2. **Tab switches to card walls janked (P1 smoothness).**
   Skills switch **499 ms** (469 ms long task), Library
   destination 360 ms, Extensions 304 ms: 48k–60k chars of card
   text (8k–26k px tall) laid out in full on every switch.
   `.lib-card`/`.sg-card` now use `content-visibility: auto`.
   After: Skills **13 ms**, Extensions **96 ms**, Reference
   30 ms, no long tasks.
3. **Scroll position leaked between tabs (P2).** All tool tabs
   share one scroller: scroll deep in Extensions, switch away
   and back, land wherever the shorter page clamped it; opening
   Calendar from deep in Agents landed mid-page. Per-tab scroll
   save/restore now; a section change starts at its top, the
   same section re-open keeps the person's place
   (probe: 1500 → 1500 restored, section change → 0).
4. **Stale labels (P2).** `document.title` named the chat (or
   nothing) while a tool tab was open. Tool tabs name
   themselves (`Library — Sangam`); returning to Chat restores
   the chat's own title.
5. **Focus stolen from typed words (P2).** `showTool` (the
   assistant opening a surface) moved focus out of a half-typed
   composer draft and dropped it to `<body>` when the chat view
   hid. Focus now lands on the tool title and the exact composer
   caret is restored on return to Chat (probe-verified).
   Re-opening Settings → Models also wiped a typed settings
   search and re-rendered the whole list every time; the
   activator is a no-op when that section is already shown.
6. **Server-error detail reached the screen (P2 honesty).**
   With every API returning 500, Work screens printed the raw
   detail verbatim ("Could not load agents: <detail>") on
   Agents, Activity, Calendar, Night, Security, Engineering,
   Artifacts, Email, Automations, Files, Models, Prompts.
   Central fix in `http.js`: 5xx always speaks plainly, detail
   stays on `error.detail`; authored 4xx messages still win.
7. **Phone chrome targets under 44 px (P2 mobile).** Round 2
   floored the tool body; outside it: tab close **40 px** (its
   hit halo clipped by the strip), composer Format pill
   squeezed to **14 px wide**, token counter **24 px**, composer
   textarea **32 px**. All 44 px now (token counter via negative
   margins so the composer does not grow; strip height measured
   51 px). Send-button keyboard focus was invisible while empty;
   it has a visible ring now. Dismissing a focused toast dropped
   focus to `<body>`; it returns to where focus was.
8. **Whole conversation shimmered (P3 double animation).**
   Every history message ran `fadeUp` on chat open and again as
   `content-visibility` rendered it during scroll-up. Only the
   newest message animates now. Workflow list also said nothing
   while loading (blank box); it says "Loading workflows…".

## Verification

- `tests/e2e/probe_fix3_screens.py` (new, standalone): **42/42
  PASS** — CLS thresholds on the ten worst screens both
  viewports, all 36 screens open with no overflow and no page
  errors, mobile composer/tab targets, scroll restore, section
  top, document titles, focus/caret, typed settings search,
  switch timing, error plainness.
- `tests/test_fix3_screens.py` (new static pins, 12) +
  `test_fix2_screens.py` + `test_p5_a_interface.py` (tab-close
  pin updated with reasoning) + P18/P20/P23/P38 neighbours via
  isolated runner (`/dev/shm/f3u` scratch): **51 passed**.
- All P10–P51 UI/mobile/chat static suites + design-slop gates:
  **367 passed**, then the 3 slop failures (hardcoded negative
  margin) fixed to a spacing token and re-run green (**30
  passed** in the fix subset). Full tabs 406 + smoke 155 not
  re-run in this batch — coordinator seam should re-run them.

## Remaining / honest leftovers

- CLS not zero: Workflows/Activity/Night mobile 0.11–0.13 and
  Security/Night desktop 0.11–0.16 (panels settling at
  different heights; reserves would need per-panel skeletons).
- Mobile composer is tall (~226 px fresh at 390×844, controls
  wrap to several rows) — pre-existing layout, not redesigned
  here; the 44 px floors did not grow it further.
- Design preview sandboxed iframe still logs a `localStorage`
  console error on open (pre-existing; preview itself works).
- "Filled" seeding was partial (project + artifact landed;
  calendar/workflow/automation/chat seed shapes need their real
  payloads) — filled-state coverage beyond that is the existing
  suites' job. Slow-mode fake-empty was not proven (empty states
  are post-load in code); blank-Work reading was a probe
  artifact, mount placeholder exists.
- Owner laptop/phone retest still pending for everything;
  nothing here is claimed fixed for Abhishek until he retests.
