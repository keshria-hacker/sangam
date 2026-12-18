# FIX10-UI — screens / UI / UX / visual / usability / accessibility

Branch `fix10-ui` from `c4c26455` (FIX9 final, phases STOPPED, no new
features, no push). Counts unchanged **729/4/0**.
RESUME/CODEX heads are the coordinator's — not edited here.

## Method (real backend + Chromium, text-only, no screenshots)

New angles vs fix2–9 (empty-state contrast/overflow/targets/CLS,
280px/landscape, print, themes): **ARIA integrity** on all 36 screens
(duplicate ids, dangling aria refs, invalid roles, form-button types,
placeholder links, visible undefined/NaN/[object, required-field
marking, aria-expanded naming its target); **every accent preset**
(amber/blue/teal) × light/dark/oled leaf contrast; **code-theme
mismatch** (explicit GitHub light in dark app and reverse); **largest
font (20px) + roomy density** all 36 screens at 320/360/1280;
**filled long-content chat** (wide table, long code, unbroken URL/word
through the real markdown path); **14 open tabs** at 360; command
palette dialog at 320 (fit/trap/Escape); composer long draft +
keyboard-short viewport; 4-toast stack at 320; offline telling;
attachment chip; welcome/login at largest font. Probe:
`tests/e2e/probe_fix10_ui.py`.

Clean before and after: zero duplicate visible ids, zero dangling
ARIA refs, zero invalid roles/placeholder links/junk text on all 36;
accent × theme leaf contrast clean on home/settings (18 combos);
largest-font+roomy zero overflow and zero sub-44px touch targets at
320/360 (1280 desktop density unchanged, carried); filled rich chat
zero page overflow, table in a named focusable scroll region with
scoped headers, long URL wraps; 14 tabs active tab in view, no page
overflow; palette fits 320, traps Tab, Escape closes; composer +
send stay in view at 360×380 (keyboard up), long draft caps and
scrolls; toast stack no overlap/overflow, errors role=alert; offline
banner tells plainly; attachment chip buttons 44px; welcome/login
big-font zero overflow/small. False positives chased out: disabled
buttons report tabIndex 0 but are not in the tab order; a
`color(srgb …)` sidebar background mis-parsed as near-black by the
first contrast pass (parser fixed, all combos clean); the word
"null" in legitimate config text on Extensions.

## Defects found and fixed (6 groups)

1. **Filled-message controls 32px on touch (P2).** Empty-screen
   sweeps measured zero sub-44px controls, but controls that only
   exist inside a filled message — Copy table, Download CSV, Copy
   code, Wrap, Line numbers, Download code — measured **32px tall**
   at 360px touch, as did slide move buttons and range sliders.
   Coarse-pointer floor is now 44px for all of them (measured after:
   Copy table 75×44, filled sweep small=0). Desktop density
   unchanged.
2. **Explicit code-theme choice ignored (P2, control lied).**
   Choosing "GitHub light" in the dark app still painted a dark code
   block (measured `rgb(23,21,18)`), and "GitHub dark" in the light
   app a light one — Sangam's token overrides always followed the
   app theme. The chosen palette now wins (measured flipped grounds
   `rgb(241,234,217)` / `rgb(23,21,18)`, plain-code colour follows
   too), header/button text re-pointed to stay AA on the flipped
   ground, syntax tokens pinned ≥4.5:1 on both grounds. Auto
   resolves to the same values as before.
3. **aria-expanded named nothing it controlled (P3, SR).** 32
   measured on the empty sweep alone: "More Work/Create/Knowledge
   sections", Skills Preview, Knowledge sources, Format. Filled
   states had more: message More menu, editor History/Contents/
   Review changes, sheet Highlight/Checking/Named-range panels,
   tab-picker All features, runs browser-downloads and security
   downloads. All now carry `aria-controls` to a real id (the
   notebook picker panel exists hidden in the page so its reference
   never dangles before first open). Re-sweep: **expNoCtl 0**,
   dangling 0.
4. **Required fields unmarked before submit (P3).** 22 required
   fields across tool screens had no visible required mark — only
   the browser bubble after submitting. The surface pass now marks
   the label with an aria-hidden asterisk (the `required` attribute
   already speaks to screen readers), or appends "(required)" to
   the name on label-less one-field forms (Subscribe URL, web-page
   address). Disabled placeholder fields are skipped. Re-sweep:
   **reqNoMark 0** on tool screens. Auth labels are i18n-replaced
   single-purpose forms and keep native required announcement.
5. **Notebook source picker on foreign tokens (P3, visual).** Its
   inline style used a foreign widget token with a hardcoded #444
   fallback, 8px radius and 10px padding. Now a `.nb-source-picker`
   class on Sangam tokens; a pin keeps foreign tokens out of the
   shipped frontend.
6. **Search-files button relied on implicit submit (P3).** The one
   form button in 36 screens without a `type`; now explicit
   `type="submit"`. Re-sweep formBtns 0.

## Verification

- `tests/e2e/probe_fix10_ui.py` full run: **12/12 checks pass**;
  ARIA totals all zero; bigfont-roomy overflow 0 at 320/360/1280;
  filled-rich small 6→0.
- `tests/test_fix10_ui.py` (8 pins incl. flipped-ground contrast
  maths) + fix9/fix8/fix7 uiux + files-surfaces + sheet: **61 passed** (isolated,
  `/dev/shm/sangam-fix10b`). JS syntax checked on every edited file.
- First load: **454,320 B gz** source-graph (baseline 453,363;
  budget 455,000 — 680 B headroom; the 453,500 pin in
  test_fix9_speed needs the coordinator seam re-base/trim across
  round-10 workers, as in round 9).
- Full tabs/smoke not re-run in this batch — coordinator seam.

## Remaining / honest leftovers

- Desktop (mouse) density unchanged (32–40px controls, above the
  WCAG AA 24px floor, below the 44px touch floor) — owner's design
  call, carried from fix9.
- Chat rows are still `role=button` containing a menu button
  (nested interactive, carried; keyboard model deliberate).
- No show-password toggle on auth (carried, owner's call).
- Seeding chats through the API in the probe returned 401 with the
  register token shape, so filled-sidebar long-title state was not
  re-measured this round (fix8 measured it); filled message state
  was measured through the real markdown renderer.
- Owner laptop/phone retest still pending; nothing here is claimed
  fixed on his devices until he retests after a push he instructs.
