# UI Finish Gate

A UI change in Sangam counts as done only when it passes all thirteen items
below. The gate was introduced in stabilisation batch 10 (decisions
D-STAB10-6, D-STAB10-10, D-STAB10-11 in `docs/planning/RESUME.md`) and is
enforced where it can be checked mechanically by
`tests/test_stab10_ui_finish_gate.py`. The remaining items are checklist
items: a human (or a reviewing agent reading the rendered page) verifies
them — a test that pretended to judge focus order or empty states would be
fixture theatre. Item 8 was added in Phase 2D batch FIN-2 (D-FIN-2-3):
the Theme Studio's contrast probe. Items 11–13 were added in Phase 3
batch P3-44 (D-P344-5/D-P344-6): impeccable's `harden` / `clarify` /
`onboard` as named, repeatable passes (`scripts/review_passes.py`).

## The thirteen items

1. **Design-slop checker clean.** `scripts/design-slop-check.py` exits 0 on
   the changed files (0 FAIL; the one documented SLOP-07 WARN for the
   deliberate 10px/12px card-radius split is allowed). New hardcoded
   colours, spacing, or px values must be tokens, data-driven values, or
   covered by a waiver in `scripts/design-slop-waivers.json` with a reason.
2. **Rendered consistency checker passes.**
   `tests/e2e/verify_responsive.py` exits 0: every touched surface renders
   at 1280 / 768 / 390 with no page-level horizontal overflow, no element
   sticking out of the viewport, no tap target under 24px at 390px, no
   below-AA contrast, and no content missing at the narrow width; dialogs
   fit the viewport.
3. **Tokens used.** No new hardcoded colour, spacing, or px except a waived
   or data-driven value. Where the token set has no step, add the token
   (2px-grid steps, same philosophy as `--space-N`) rather than inventing
   a one-off value. Do not change the visual result except where the change
   proves the current result is wrong (e.g. a contrast failure).
4. **Reduced motion respected.** No new animation or transition without a
   `prefers-reduced-motion` path (the single merged reduced-motion block —
   one block + one `body[data-reduce-motion]` attribute rule, `.001ms`) and
   no new `body[data-reduce-motion]` bypass.
5. **Focus order sane.** New interactive elements are keyboard-reachable,
   focus is visible, and dialogs trap focus and return it to the trigger on
   close. Verified by reading the rendered page, not by assertion.
6. **Empty / error / loading states present.** Every new async surface
   renders something sensible while loading, when empty, and when the fetch
   fails — not a blank panel. Verified by reading the rendered page.
7. **Recorded with browser evidence.** The change is recorded in the
   batch's decision record (`docs/planning/RESUME.md` /
   `CODEX_PROGRESS.md`) with its before/after evidence from a real browser
   — rendered values, checker output, or a probe — not a test count alone.
9. **Rendered polish check (D-POL-0c, playbook P-06/P-07/P-12/P-13).** In the
   finish-gate renders (1280/768/390): every surface's content column has
   equal left and right edges; every visual renders (no empty image frame,
   blank chart area, or placeholder block — a failed asset shows a designed
   fallback); each section has one unambiguous main action; every
   interactive element has a visible hover + focus + pressed state. Scroll
   cues (fade / visible scrollbar / scroll buttons) count as rendered
   where a strip or list can hide content.
10. **Tinted-surface contrast (D-POL-0b, playbook P-03).** Every text-on-tint
    pair — badges, pills, banners, selected states, accent surfaces — clears
    WCAG AA (4.5:1 normal text, 3:1 large text), measured in a real browser
    on the rendered surface, not just in the Theme Studio probe. Grey text
    on a coloured background is a FAIL. Enforced by the targeted
    `TINTED-CONTRAST` pass in `tests/e2e/verify_responsive.py` (D-P344-2):
    every visible text element whose effective background differs from the
    page background is measured with no sample cap.
11. **Named pass `harden` (D-P344-5, impeccable `harden`).** Error / overflow /
    i18n sweep, run by `scripts/review_passes.py --pass harden` over the
    rendered surface: no console or page errors, no horizontal overflow,
    no clipped text, no unbroken token over 40 characters overflowing at
    390px.
12. **Named pass `clarify` (D-P344-5, impeccable `clarify`).** Copy rewrite
    pass, run by `scripts/review_passes.py --pass clarify`: no placeholder
    or invented copy (lorem, placeholder, "coming soon", dummy, TBD/TODO)
    in visible text; every interactive control has an accessible name;
    every heading carries text.
13. **Named pass `onboard` (D-P344-5, impeccable `onboard`).** Empty-state
    design pass, run by `scripts/review_passes.py --pass onboard` on every
    surface that renders an empty state: the empty state has an
    explanatory sentence (≥ 20 characters of prose), at least one enabled
    primary action, and no disabled control without an explaining
    `title` / `aria-describedby`. Non-empty surfaces skip this pass.

## Round cap and waivers (D-POL-0c, taste-skill `gate.mjs` as adapted)

A finish-gate round runs at most **3 rounds**: if a fixable FAIL remains
after the third round, the batch stops and the remaining FAIL is recorded
in the batch record with its reason instead of being waved through or
fixed by a fourth unreviewed pass. Every waiver (slop or gate) carries a
written reason and an expiry or a re-check date; a waiver that matches
nothing is stale and fails the run (the slop checker's stale-waiver rule).

8. **Theme contrast check.** Every saved theme's derived pairs clear
   WCAG AA. The probe is `checkThemeContrastPairs()` in
   `mainfiles/frontend/js/shared/saved_themes.js`: given a theme's
   effective values it measures the accent/text-on-accent pair and the
   main-text/page-background pair against the 4.5:1 AA minimum. The
   Theme Studio runs it live on every render (so applying a saved theme
   re-probes it) and warns in the UI when an explicit pair falls below
   AA instead of rejecting the value (D-FIN-2-3). Enforced by
   `tests/test_saved_themes.py` (derived pairs always pass; explicit
   low-contrast pairs are caught) and by the `verify_theme_tokens`
   browser check (a low-contrast explicit pair shows the live warning).

## How the checkable parts are enforced

`tests/test_stab10_ui_finish_gate.py` asserts: the slop checker runs clean
as a subprocess; this doc exists and names all thirteen items; exactly one
reduced-motion block + attribute rule with `.001ms` exists in
`mainfiles/frontend/css/style.css`; no `.style.display` assignment remains
in `chat.js` / `message_view.js` (the `.hidden`-class convention); and
`tests/e2e/verify_responsive.py` exists and lists all twelve surface
groups (Chat, Library, Work, Agents, Code Agent, Create, Runs, Settings,
Design Studio, Knowledge, Research, Analytics).

## Related

- `scripts/design-slop-check.py` + `scripts/design-slop-waivers.json`
  (deterministic slop rules SLOP-01…SLOP-09; adapted from the rule-catalogue
  shape of pbakaus/impeccable — see `docs/planning/ADAPTED_CODE_REGISTER.md`
  row A7; reimplemented natively, no code copied).
- `scripts/review_passes.py` (named `harden` / `clarify` / `onboard` passes,
  P3-44; same impeccable source, ideas only).
- `tests/e2e/verify_responsive.py` (rendered multi-viewport consistency
  checker; checker pattern adapted from Leonxlnx/taste-skill — register
  row A8; reimplemented in Sangam's Python Playwright stack).
- `mainfiles/backend/skills/packs/taste-quality/skills/review-checklist/SKILL.md`
  ("Design-slop gate" section) — the skill-text form of this gate.
