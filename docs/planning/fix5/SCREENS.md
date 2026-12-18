# FIX5-SCREENS — CLS worst screens toward <0.05 + place-keeping (fix-and-perfect round 5)

Branch `fix5-screens` from `9dd53e38` (fix round 4 seam, phases
STOPPED). No new features, counts unchanged **729/4/0**, no new
route/table/tool/step/tab/setting, no migration, language held,
flagged untouched, no merge, no push. RESUME/CODEX heads are the
coordinator's — not edited here.

## Method (black-box, real backend + Chromium, text-only)

Fresh page per screen, desktop 1280×900 + mobile 390×844, CLS with
shift sources on the 13 worst screens, both normal API and a
700 ms-delayed API (slow backend forces the loading state to paint
before legs land — the owner-laptop case). All 36 screens sweep:
overflow, page errors, mobile 44px targets whole-document. Extra:
per-section scroll save/restore, document title naming the section,
tool-input and composer caret restore, plain empty states, API-500
error states (no leaked server detail), malformed rows
(null/non-array/wrong-type payloads) on Workflows/Night/Security/
Activity/Files. Geometry timelines (90 ms sampling) traced each
shift to its element before fixing.

Baseline (before, worst of two runs; CLS varies with async timing):
Files desktop 0.086–0.096, Workflows mobile 0.080, Image mobile
0.072, Email desktop 0.072, Automations desktop 0.072, Night
0.058/0.071, Knowledge mobile 0.066, Templates 0.050/0.059,
Diagrams desktop 0.053; slow-API: Files desktop 0.082, Image
mobile 0.084, Diagrams mobile 0.051, Knowledge/Files mobile
0.043/0.044, Activity mobile 0.038, Security 0.028/0.033.

## Root cause found (the big one)

**The surface enhancer ran 60 ms after each render, after paint.**
`observeSurface` debounced mutations by 60 ms, so the browser first
painted the raw render — duplicate destination title visible, long
prose uncollapsed, "Loading…" as one 19px text line — then the
enhancer restructured it under the reader: title hidden (Email nav
jumped 539px left, CLS 0.068; Night/Automations hint jumped
148px), prose collapsed (Workflows sections up 77px), loading text
became a 62px skeleton (every screen). Fix: enhance synchronously
in the MutationObserver microtask, before paint; `takeRecords()`
drains the pass's own mutations so it cannot re-trigger itself.
Composition is part of rendering, not a later fix-up.

## Defects found and fixed

1. **Surface enhance after paint (P1, above).** Email 0.072→0.001,
   Night 0.058/0.071→0/0.002, Workflows 0.038/0.080→0/0.002,
   Automations 0.072→0.007, Activity 0.034/0.047→0.013/0.018,
   Security 0.028/0.033→0.005/0.006 (normal API).
2. **Skeleton overshoot (P2).** Inline skeleton was 3 lines/62px
   collapsing to a 19px one-line empty state (Home notes, Activity
   ops strip, Templates). Now 2 lines. Dedicated status lines
   (role=status / aria-live, e.g. Files "Loading projects…") keep
   their plain words instead of skeletonising 19→62→0px.
3. **Files mount reserve overshoot (P1).** Generic 110dvh reserve
   (672px) vs settled empty Files panel ~343px desktop, so Ask/Add
   sections bounced into view (0.048–0.082). Mounts now carry
   their section id; Files reserves its settled height
   (21.5rem desktop / 35.5rem mobile). Files desktop 0.006–0.018,
   mobile 0.003. Project-status line reserves one plain line.
4. **Knowledge header wrap (mobile, P2).** Stats chips arrived with
   width and wrapped to a new row, pushing tabs+panel down 58px
   (slow-API 0.041). Stats get their own row from first paint;
   the existing height reserve then holds the header.
   Knowledge mobile 0.066→0.002.
5. **Image availability row (mobile, P2).** "Check again" appearing
   wrapped the row, gallery down 45px (slow-API 0.069). Text and
   button stay on one row; settled height reserved. Image mobile
   0.072/0.084 slow → 0.008.
6. **Diagrams stage bounce (P2).** Catalogue picker settled ~328px
   from a 62px skeleton (editor down 266px desktop); preview
   re-render grew the panel 119px and the async Tweaks panel
   inserted 62px, bouncing Save/Open on open and while typing
   (mobile 0.051). Picker loading reserve; fixed-height preview
   (18rem, scrolls inside); Tweaks and saved-status reserves.
   Diagrams 0.017/0.051 → 0.002/0.002 slow-API.
7. **Auth slow-start card stretch (P2).** "Sangam is still
   starting…" stretched the loading card 226→644px (CLS 0.032 on a
   slow backend). Fixed card width, reserved wrapped-message
   height.
8. **Per-section scroll place lost (P2).** Sections share one
   scroller: in-page section switches kept the previous section's
   scrollTop (clamped, mid-page landing), and returning lost your
   place. `wireSectionTabs` now saves each section's place —
   first visit top, return restores (probe: Security 700→700,
   Workflows top=0 then back=300, both viewports). Re-opening the
   active tab no longer resets the scroller before the outgoing
   section's place is saved.
9. **Document title named destination, not section (P3).** Files
   read "Knowledge — Sangam" in the browser tab/task switcher.
   Feature open and in-page section clicks now name the section
   (nested strips, e.g. Agents inside Work, must not rename it);
   returning to the tab restores the section title.
10. **Caret place lost on tab switch (P2).** Typing in a tool
    search field, switching tabs and returning dropped focus to
    `<body>`. Caret/focus is now saved per tab (composer behaviour
    kept) and handed back on return; leaving from a button clears
    it so return never steals focus uninvited.
11. **Security error leaked raw server detail (P1).** `errText`
    preferred string `err.detail` over the plain `err.message`
    http.js chose, so a 500's raw detail reached the screen
    (probe payload "boom secret stack" rendered verbatim). Now
    message-first; structured report-refused detail unchanged.

Clean before and after: zero document overflow on all 36 screens
both viewports, no page errors, mobile 44px targets clean
whole-document, mobile composer height stable 150→150, malformed
rows on the five target screens render plainly with no crash and
no undefined/[object/NaN, API-500 states read plainly with retry
and no leaked detail (after fix 11), plain empty states present.

## Verification

- `tests/e2e/probe_fix5_screens.py` (new, standalone): **70/70
  PASS** normal API — CLS < 0.05 on all 13 worst screens both
  viewports (worst Files desktop 0.023, Activity mobile 0.020;
  Files 0.023/0.003, Workflows 0/0.002, Activity 0.012/0.020,
  Night 0/0.002, Security 0.005/0.006), all 36 screens open with
  no overflow and no page errors, mobile 44px targets,
  scroll/title/caret, empty/error/malformed. Slow-API
  (700 ms delay) CLS-only run: **32/32 PASS**, worst 0.018.
- `tests/test_fix5_screens.py` (new static pins, 11) + fix2/fix3/
  fix4 screens, surface, tabbar/composer, night, email neighbours:
  **71 passed** (isolated, `/dev/shm/f5scr` scratch). Two fix3
  pins re-based to the fix5 mechanisms they supersede (section
  scroll, section title).
- Design-slop gate 0 FAIL / 1 WARN (pre-existing); frontend
  modules 186/186 parse+link.
- Full tabs 406 + smoke 155 not re-run in this batch — coordinator
  seam should re-run them.

## Remaining / honest leftovers

- CLS is not zero: worst remaining 0.023 (Files desktop) normal,
  0.018 slow-API. Values vary run to run with
  backend timing; a filled account (many files/workflows) settles
  taller than the empty-state reserves and will shift more.
- Section-switch caret: switching sections inside a destination
  still drops a field's caret (value kept, focus lands on the
  section tab); only top-level tab switches restore it.
- Diagrams preview is now fixed-height and scrolls inside for
  tall diagrams — stable, but a very tall diagram needs inner
  scrolling to see whole.
- Skeleton/empty height mismatch is reduced (2 lines), not
  eliminated; loading legs that settle empty still move content
  below by about a line.
- Owner laptop/phone retest still pending for everything; nothing
  here is claimed fixed for Abhishek until he retests.
