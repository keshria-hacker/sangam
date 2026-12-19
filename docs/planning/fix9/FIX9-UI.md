# FIX9-UI — screens / UI / UX / visual / usability / accessibility

Branch `fix9-ui` from `8f867a1d` (FIX8 final, phases STOPPED, no new
features, no push). Counts unchanged **729/4/0**.
RESUME/CODEX heads are the coordinator's — not edited here.

## Method (real backend + Chromium, text-only, no screenshots)

New angles vs fix2–8 (contrast both themes, overflow ≥320, targets,
CLS, menus, error states, forced-colors): **280px fold** and
**landscape phones 844×390 / 667×375**, all 36 screens touch;
focus-obscured Tab walks (elementFromPoint at the focused centre);
tables / new-tab links / icon-only titles / infinite animations /
horizontal-strip scroll cues / nested interactives; auth validation
journey (empty, wrong password); toast announcement + overlap;
print-media emulation; RTL; IME-composition Enter in the composer;
**every shipped theme value** (light/dark/oled/contrast);
`prefers-contrast` emulation; compact density + smallest font on
touch. Probe: `tests/e2e/probe_fix9_ui.py`.

Clean before and after: **zero overflow and zero sub-44px targets on
all 36 screens at 280px and both landscape sizes**; no clipped
buttons, no table without header scope, no nested interactives in
the empty state, strip scrollers all carry a mask/thin-scrollbar
cue; Tab walks (45 home / 63 settings / 24 calendar / 18 skills
stops) never obscured or off-view; wrong password announced
(role=alert, aria-invalid + describedby on both fields, focus
returned); IME Enter does not send or clear the draft; error toast
role=alert with 44px dismiss, no composer overlap; RTL subset zero
overflow; viewport allows pinch zoom. False positives chased out:
the focusable tool-body scroller (centre below the fold, top
visible), the switch input under its track, and `innerText` empty
on offscreen `content-visibility` cards (Extensions/Templates
buttons do carry visible words).

## Defects found and fixed (8 groups)

1. **OLED black theme was black-on-black (P1, every screen).**
   `data-theme="oled"` set only black grounds; `--text-primary`,
   accent, borders etc. exist only in the light/dark token blocks,
   so text tokens were undefined on true black. OLED now shares
   the ink token set (its black grounds still override), accent
   blue/teal variants included, and the browser chrome colour is
   true black. Measured after: body chalk `rgb(239,231,216)` on
   `rgb(0,0,0)`.
2. **`prefers-contrast` block never matched (P2).** It used the
   invalid value `high` (spec: `more`), so high-contrast users got
   nothing. Now `more`, plus strengthened secondary/tertiary text
   in both themes (light `#3D362A`, dark `#E4DAC6`).
3. **Light syntax + semantic colours below AA on their grounds
   (P2, carried from FIX7/8).** On the code ground: variable
   **2.91:1**, keyword 3.81, comment 4.02. Semantic colours on
   sunken `--bg-elevated-2`: 4.02–4.65. Darkened within their
   hues; now every syntax token ≥4.5:1 on the code ground and
   every semantic token ≥4.5:1 on elevated-2 (most also on the
   deepest elevated-3), pinned by contrast maths in the test.
4. **Printing printed the app, clipped (P2).** No print CSS:
   sidebar + tab strip + composer on paper-coloured ground, body
   `overflow:hidden`, content cut to one screenful. Print is now
   content only, black on white, scrollers expanded (measured
   main height 4,892px home / 6,273px settings in print media,
   chrome `display:none`).
5. **Icon-only buttons without `title` (P3, DESIGN law).** Skills
   measured 16 title-less icon buttons (switches), plus the mobile
   Open-menu button and toast dismiss everywhere. A surface pass
   mirrors the accessible name into `title`, tracking it so a
   Disable→Enable toggle never keeps a stale title; the two
   chrome buttons carry static titles. Re-sweep: **0** on
   home/settings/skills/extensions/templates at all three sizes.
6. **New-tab links did not say so (P3, SR).** "Project repository"
   and every markdown/citation/source link opened a new tab
   silently. They now carry sr-only "(opens in new tab)" (surface
   pass for tool screens, renderer for markdown, static for
   citations/inspector).
7. **Auth autocomplete gaps (P3).** Forgot-password username,
   reset token (also autocapitalise/spellcheck off — exact value)
   and reset confirm-password had no autocomplete; password
   managers could not fill/save them properly.
8. **Skip link 37px under compact density + smallest font (P3).**
   The only sub-44 target in that combination; now `min-height:
   44px`. Re-sweep compact+small-font: zero small, zero overflow
   on home/settings/email/skills.

## Verification

- `tests/e2e/probe_fix9_ui.py`: baseline 36×3 sweep (280/844/667)
  zero overflow/small, NEW-TAB flag on Settings; final runs
  **14/14** (focus/misc/themes/print/contrast) and subset sweeps
  3/3 with iconNoTitle 0 and no flags.
- `tests/test_fix9_ui.py` (8 pins incl. token contrast maths) +
  fix8/fix7 uiux + surface + saved-themes + theme-token
  derivation: **95 passed** (isolated, `/dev/shm/sangam-fix9ui`).
  Design-slop gate 0 FAIL / 1 WARN (pre-existing). JS syntax
  checked on every edited file.
- Full tabs 406 + smoke 155 not re-run in this batch — coordinator
  seam should re-run them.

## Remaining / honest leftovers

- No show-password toggle on the auth screen (measured absent);
  adding one is a small feature-shaped change — owner's call.
- Chat rows are still `role=button` containing a menu button
  (nested interactive, carried from FIX8; keyboard model is
  deliberate and every action is named).
- Desktop (mouse) density unchanged (32–40px controls, above the
  WCAG AA 24px floor, below the 44px touch floor) — owner's
  design call, carried.
- Owner laptop/phone retest still pending for everything; nothing
  here is claimed fixed on his devices until he retests after a
  push he instructs.
