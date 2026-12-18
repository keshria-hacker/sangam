# FIX15-UI — screens / buttons / content premium, nothing random

Branch `fix15-ui` from `ae152e80` (FIX14 seam; phases STOPPED, no
push/ZIP, no new features/tools/settings). Worker B scope:
sidebar/tabs/welcome/login/settings/documents/automation. Composer
untouched (worker A). Mobile + speed protected. Counts unchanged
**729/4/0**. RESUME/CODEX heads are the coordinator's — not edited.

## Audit method

`tests/e2e/probe_fix15_ui.py` (real backend + Chromium, internal
shots only): welcome/login incl. wrong-password error at
1440/800/390; logged-in chrome (sidebar, tabs, profile menu) and
settings/settings.models/documents/automations/workflows/home at
1440/1024/800/390 touch; dark at 1440. Per surface: sibling-row
height/radius/font variance, overlaps, clipped controls, small
targets, tiny text, computed AA contrast, radii/font/height
histograms, block edges; settings Tab focus walk. Second targeted
probe: fresh settings.models (no prior scroll), seeded sidebar
history, 8 open tabs, New-automation form, New-blank menu,
forgot-password screen, 800px top bar.

Clean before and after: overflow 0 and no page errors at every
width; no tiny (<12px) text except the automation helper below; no
AA contrast failures light or dark; focus outlines visible on every
Tab stop sampled; welcome/login geometry unchanged (440px card,
48px fields/submit at 15px, phone identical); profile menu one
rhythm (260px, 36px rows, 44 coarse); tabs one centre line.

## Defect groups fixed (8)

1. **Settings label column crushed at 1024/800px** (headline). The
   page is 714px wide at 1024 (280 sidebar + 250 categories), so the
   fixed 264px control column + Reset left the label/description
   column ~40px — descriptions rendered one word per line ("the /
   image / studio / default."). Rows never stacked until the 760px
   viewport breakpoint, which sidebar+categories make far too late.
   The settings page is now its own container
   (`container-type:inline-size`); below 820px of *page* width rows
   stack label-over-control, sub-nav chips wrap instead of clipping
   mid-chip off the right edge (Local models/Connection check were
   cut at 1024/800), and the wrapped Reset-all button drops its
   16px separation margin so it aligns to the row edge instead of
   sitting indented. Container (not viewport) means closing the
   sidebar widens the page and restores the two-column row.
2. **One control rhythm in tool surfaces.** Settings ran 80 of 115
   controls at 12px (the `.btn-sm` token FIX14 left) beside 13px
   inputs; every field on `.provider-key-input` was 12px under 13px
   labels (automation form 18 of 33 controls, workflows describe
   box, home note title/search). `.btn-sm` was 36px tall beside 40px
   inputs/primaries in the same row (settings Reset vs its select,
   home Add note vs title, New automation/New blank primaries), and
   setting-row selects kept a 36px floor. Now tool-body btn-sm and
   provider fields are 13px, btn-sm/select/input share the 40px row
   height, coarse pointers keep 44px (specificity-matched override)
   and 16px no-zoom inputs. Composer popovers keep their own size.
3. **Browser-default type in the chrome.** Home cards (26 controls),
   the profile row, sidebar filter/toggle/drawer-close and mobile
   top-bar icons rendered at 13.3333px — no chosen size, off the
   token scale beside 13/14px neighbours. Now `--text-sm` /
   `--text-body` tokens.
4. **Tablet top bar spread random.** At 641–900px the five top-bar
   items were `space-between` across the full width (800px: brand
   x190, new-chat x407, theme x578, bell x748 — nothing grouped).
   Brand now sits after the menu button and the three actions group
   at the right edge (x660/704/748, 4px gaps). Phone ≤640px keeps
   its balanced spread untouched (protected).
5. **"Show details" mid-sentence.** The prose disclosure toggle was
   inline, so it landed wherever the line wrapped — alone after
   "Sangam to." in both automation cards. It now sits on its own
   line under the lead sentence, same 36px target (44 coarse).
6. **Automation form placement.** The 640px hub form hugged the left
   edge with 465px of void on its right at 1440; its time field sat
   inline beside its label while every other field stacked. Form
   column is centred in the surface, time/date fields stack at
   12rem on the label edge. Checkbox helper text was 11px
   ("Run on schedule") → 12px; the fieldset legend acting as a
   section heading was 12px grey → 13px semibold.
7. **Home quick-notes row.** Note textarea used the prompt-box look
   (14px radius, 16px type) directly under the 8px-radius title
   input; rows touched with no gap. Textarea now shares the input
   radius/type (16px coarse kept), rows take the 8px rhythm.
8. **Forgot-password copy was untruthful jargon.** "Send reset
   token" — nothing is sent; the code is shown on screen, and
   "token" is developer depth. Now plain and truthful: "Enter your
   username. Sangam will show a one-time reset code here — save it,
   then use it to set a new password." / "Show my reset code" /
   "Making your code…" / "Copy code" / "Reset code" label. Flow and
   endpoints unchanged.

## Measured before → after

| Check | Before | After |
|---|---|---|
| Settings 1024 description column | ~40px, one word/line | full 420px, control below |
| Settings 1440 control fonts | 12px ×80, 13px ×35 | 13px ×115 |
| Settings row heights 1440 | select 36 / Reset 36, inputs 40 | 40 across (36 = sub-nav chips only) |
| Settings.models 1024 fonts | 12px ×5 | 13px ×38, 14px ×7, no 12px |
| Sub-nav chips 1024/800 | 2 clipped mid-chip off-edge | wrap, all visible |
| Reset-all wrapped 1024 | indented 16px from edge | on the row edge |
| Top bar 800 actions | x407 / 578 / 748 spread | x660 / 704 / 748 grouped |
| Home cards font | 13.3333px ×26 | 14px token |
| Profile/filter/toggle font | 13.3333px | 13px token |
| Automation form | left edge, 18×12px, 11px helper | centred (field x354→514), 13px, helper 12px |
| Workflows describe row | input 12px vs button 13px | 13px both, 40px both |
| Welcome/login 1440/800/390 | 440/440/350 card, 48px fields | identical |
| Phone 390 settings/home/docs | 44px targets, ovf 0 | identical heights, ovf 0 |
| Overflow / page errors / AA | 0 / 0 / pass | 0 / 0 / pass |

Overlap reports at settings.models are scroll-clipped list content
under the header/categories (list opens scrolled to the models
section, scrollTop ~450 at 1024) — visually clean in screenshots,
not painted overlap. Documents/automations sub-tab rows at 390
scroll horizontally by design (More menu carries the rest).

## Verification

- Probes before/after (above), exit 0; screenshots internal only.
- `tests/test_fix15_ui.py` (7 pins) + FIX14 ui/content + FIX13
  uiset/uitabs/uiwelcome/uidocs/uiauto/uimedia: **74 passed**
  isolated (`scripts/run_isolated_tests.py --scratch-dir
  /dev/shm/s15b`; cached-embeddings copy did not fit the shared
  scratch, static pins do not need it).
- Older pins FIX11/FIX10/FIX9 UI + design tokens + FIX7/FIX8 UIUX
  + auth: **140 passed** isolated, same scratch.
- `node --check` on edited auth.js.

## Honest remaining

- Settings "Most used" shortcuts duplicate All-settings categories
  (Usage twice) — deliberate shortcut design, left alone.
- Login error grows the card 517→581px and pushes Sign in down;
  reserving dead space for an error that may never come was judged
  worse. Error is announced (`role=alert`), focus stays in password.
- Documents template cards are tall with quiet bottom space and the
  New-blank menu carries a 3-line hint; both read deliberate, kept.
- Sidebar history rows are 52px with hover-only menu button
  (opacity 0 until hover/focus) — earlier deliberate pattern, kept.
- Owner laptop/phone retest is the real proof; nothing claimed
  fixed on his devices until he retests after a push he instructs.
  No zero-defect claim.
