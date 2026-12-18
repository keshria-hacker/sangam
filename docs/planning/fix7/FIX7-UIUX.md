# FIX7-UIUX — design, UX, usability, accessibility audit + fixes

Branch `fix7-uiux` from `556d5e1c` (fix7 merged, phases STOPPED,
Abhishek 2026-12-18 14:50 IST: fix UI/UX/design/usability/
accessibility — everything; keep fixing, no push). No new
features/tools/settings, counts unchanged **729/4/0**, no push.
RESUME/CODEX heads are the coordinator's — not edited here.

## Method (real backend + Chromium, text-only)

New angles vs fix2–7 screens (which covered overflow/targets/
requests at 360/390/430/landscape/zoom): **measured WCAG contrast
of every visible text leaf** on all 36 screens in light AND dark
(effective background composited through ancestors, AA 4.5/3.0),
placeholder contrast, heading order, landmarks, form-label
association, positive tabindex, aria-hidden focusables, nested
interactives, img/canvas/svg/iframe naming, label-in-name, a real
45-stop Tab walk checking the focus indicator, command-palette
focus trap + Escape focus return, skip link, reduced-motion
emulation, WCAG 1.4.12 text-spacing injection at 360px, welcome +
login at 360/1280, chat at 390/430/landscape, 640px (200% zoom)
subset. Probe: `tests/e2e/probe_fix7_uiux.py`.

Clean before and after: body-text contrast AA on **all 36 screens
both themes** (worst measured leaf 4.65:1 light Settings, 5.02:1
dark Settings; typical min 5.72–7.13:1), zero overflow at
360/390/430/landscape/640/1280, no heading skips, no
placeholder-only labels, no positive tabindex, no aria-hidden
focusables, no nested interactives, no unnamed img/canvas/iframe,
Tab walk every stop visibly indicated and never hidden, palette
traps Tab and Escape returns focus to New chat, reduced motion
zero long animations/transitions, text-spacing no overflow/clipping.
Two false positives chased out: poster canvas text (colour pair is
sibling layers, user-chosen) and the app behind the login overlay
(correctly `inert`).

## Defects found and fixed

1. **Every placeholder below AA (P2, a11y, all screens).** No global
   `::placeholder` rule, so fields used browser-default #757575:
   measured **4.38:1** light, **3.48:1** on sunken fields, **3.26 /
   2.84:1** dark — on 30 of 36 screens. Now `--text-tertiary`
   (5.72:1 light sunken, 5.38:1 dark sunken), `opacity:1`. Final
   sweep: zero placeholder flags, both themes.
2. **Field boundaries invisible to low vision (P2).** Input borders
   were hairline `--border`, **1.27–1.41:1** against the paper —
   the box to type in could not be found (WCAG non-text needs 3:1).
   Text fields/selects/textareas now use a warm pencil mix
   (`color-mix` 60% tertiary): ≈3.1:1 light, ≈3.5:1 dark. Panel
   hairlines untouched (design law).
3. **First-screen targets under 44px (P3).** Sign in and Forgot
   password measured **40px** at 360px. Both now 44px.
4. **Composer Format pill 28px hit height on phones (P3).** The
   28px visual height is deliberate (owner-approved collapsed
   composer row), so it gained a ±8px hit halo = **44px hit
   height** without growing the row (same pattern as tab close).
   Format-bar buttons 36→44px on coarse pointers. Touch composer +
   topbar at 390px now all 44px hit height (measured list in probe).
5. **Skip link travelled a page-height (P3).** `top:-100%` slid it
   from ~900px above; it now rests just above the viewport and
   settles at y=10px on focus.
6. **Unnamed landmarks + heading-less welcome (P3, SR).** Sidebar,
   details panel and Settings list asides had no names (two
   identical "complementary" landmarks on Settings); the welcome
   greeting was a `<p>`, so the first screen had no heading. All
   named; greeting is the h1 with unchanged visuals.
7. **Diagram preview svg unnamed (P3, SR).** Preview region is now
   `role="img"` with a plain label pointing at the words beside it
   that list every box and arrow.
8. **Label-in-name failures (P3, voice control).** Shortcut rebind
   buttons showed "Ctrl K" but were named "Rebind New chat" —
   saying the visible words could not activate them. Name now
   starts with the visible binding ("Ctrl K — rebind New chat").
9. **Browser chrome near-black over paper theme (P3, visual).**
   `theme-color` was static #121315 while the default theme is
   paper #F3EDE0; it now follows the theme (paper/ink).
10. **Plain words (P3).** Voice: "Enter text to synthesize…" →
    "Type the words to hear them spoken…"; "Transcription appears
    here…" → "The words you speak appear here — you can fix them
    before copying…".

## Verification

- `tests/e2e/probe_fix7_uiux.py`: baseline sweep found the defects
  above; final full run **9/9 checks PASS**, 72 screen-theme
  contrast sweeps with zero flags, zero overflow at every width.
- `tests/test_fix7_uiux.py` (10 static pins incl. token contrast
  maths) + fix7 screens: **17 passed** (isolated, `/dev/shm/f7u`).
- JS syntax checked on every edited file. Full tabs 406 + smoke
  155 not re-run in this batch — coordinator seam should re-run.

## Remaining / honest leftovers

- Desktop (mouse) controls are 32–40px tall by design density —
  above WCAG AA's 24px floor, below the 44px touch floor; coarse
  pointers get 44px. Raising desktop density is a design call for
  the owner, not silently changed.
- Tool screens start at h2 (the tab names the page; no duplicate
  title bar is design law), so heading navigation has no h1 there.
- Semantic colours (success/warning/info) on the deepest sunken
  ground measure 3.5–4.4:1 in light; no live screen puts that text
  there (sweep min was 4.65:1), but a future chip on `--bg-elevated-3`
  would need care.
- Syntax-highlight comment/keyword colours on code ground are
  ~4.1–4.4:1 (github-light palette); code is developer depth and
  was left as the recognised palette — named here honestly.
- Owner laptop/phone retest still pending for everything; nothing
  here is claimed fixed on his devices until he retests after a
  push he instructs.
