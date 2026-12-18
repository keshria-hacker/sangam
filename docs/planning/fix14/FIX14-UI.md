# FIX14-UI — premium reference-based placement, round 14

Branch `fix14-ui` from `0fc7bf11` (FIX13 seam; phases STOPPED, no
push/ZIP, no new features/tools/settings). Owner: speed fast on his
laptop, mobile okay (protected), chat box/UI must feel premium like
Claude/ChatGPT, every button/box in a deliberate place, references
actually studied with measured sizes. Counts unchanged **729/4/0**.
RESUME/CODEX heads are the coordinator's — not edited here.

## Reference specs studied (patterns, no branding/code copied)

From `docs/planning/fix13/REFERENCE-SPECS.md`, `DESIGN.md`, and the
public Claude/ChatGPT/Muse patterns summarised there:

| Aspect | Reference pattern | Sangam target |
|---|---|---|
| Column | ~672–768px, composer and message text share one edge | 788px, one edge at every width ≥641px |
| Composer | two-row rounded rect ~20px radius; 2–3 control groups; Send 32–36px circle alone in the corner | 788×90, radius 20, Send 36 alone |
| Control row type | one size across the row | 13px for model/More/Format |
| Menus | anchored, 12–16px radius, 36–44px rows, scroll inside, never clip | radius 14, rows ≥36 (44 coarse), viewport-capped |
| Auth | one centred card, 8/10/16 radii, 44–48px fields, one primary | 440px card, 48px fields, radius 10/20 |
| Settings | 14px labels, 13–14px controls, one control column | label 14, controls 13, 264px column (FIX13) |
| Toasts | corner card on the page inset grid, readable type | 16px inset, radius 12, 13/12px type |
| Tabs/chrome | one centre line, one tab height | 36px tabs ≥641px, 44 touch |
| Motion/states | 120–200ms, hover/focus never move other controls | verified: hover moved nothing |

## Headline defect: FIX13 never reached the desktop

The FIX13 seam left an **unclosed `@media` block in each sheet**:

- `style.css`: `@media (max-width:900px)` (phone drawer) was never
  closed before the FIX13-UIWELCOME block, so the whole
  welcome/login/account rebuild only applied at ≤900px. Desktop
  kept pre-FIX13 geometry; phones got the new one — the opposite
  of the owner's complaint (desktop bad, mobile okay).
- `surfaces.css`: `@media (max-width:640px)` (automation narrow)
  was never closed before FIX13-UIMEDIA, so media/design placement
  only applied on phones.

Both sheets were brace-unbalanced by exactly one. Closing the two
braces restores the measured FIX13 intent on desktop; phone
geometry is byte-for-byte the same rules as before (verified
identical at 390px). A regression pin now asserts both sheets are
brace-balanced and the FIX13/FIX14 blocks start at depth 0.

## Defect groups fixed (10)

1. **Welcome/login desktop restored** (brace above): login card
   460→440px, fields/submit 44→48px, submit type 13.33px browser
   default→15px/600, Begin 44→48px radius 8→10, language select
   beside its label (344px, offset edge)→full-width sharing Begin's
   edges (x677, w413), artwork frame radius 2+6px outline→14px
   mat, hint 11→12px. Welcome card 547→520px tall, login 547→517.
2. **Media/design desktop restored** (surfaces brace): FIX13-UIMEDIA
   panel/prompt/control placement now applies above 640px too.
3. **Profile popup conflict reconciled**: FIX13-UITABS (260px,
   36px rows) vs FIX13-UIWELCOME (248px, 40px rows) — the brace
   accident silently picked UITABS on desktop, UIWELCOME on phones.
   One rhythm: 260px column width, 36px rows, 44px coarse;
   UIWELCOME header/avatar/padding kept.
4. **Model name type**: 12px beside 13px More/Format → 13px, one
   control-row size. (Composer text verified correct: it tracks
   the user's font-size setting at the reading size, 14px at the
   14px default, same as the user's bubble.)
5. **Slash/trigger menu**: radius 10→14 (with More/model menus),
   rows browser-default 13.33px→13px/1.45, min-height 40px,
   height capped `min(320px, 100dvh-180px)` so short windows keep
   the composer visible; scrolls inside itself.
6. **Attachment chips**: sat 4px inside the composer's inner edge
   (x395 vs textarea x391), radius 8, 12px name. Now on the inner
   edge (x391), radius 12, 13px name, remove target 32→36px
   (44 coarse).
7. **Toast**: 14px inset + off-token 11px radius + 11px body →
   16px grid inset, radius 12, title 13px/body 12px, width 320px.
8. **Tabs at 641–760px**: 32px tall (36px rhythm started at 761px)
   floating off the 41px strip axis at split-screen/200% zoom →
   36px, 13px, "+" 36px, one centre line.
9. **Reading edge vs composer edge at 641–900px**: welcome/message
   left edge 2px left of the composer (x14 vs x16 at 800/720/641)
   while right edges matched. Logical asymmetric column padding
   (16 start/14 end) puts both edges on the composer grid; RTL
   mirrors by construction.
10. **Settings control type**: every select/input rendered at 12px
    (no chosen size) under 14px labels/13px descriptions → 13px
    control size; per-row Reset 12→13px; coarse pointers keep
    16px no-zoom inputs. Settings subnav chips 36→44px coarse.

## Measured before → after (probe_fix14_ui.py, real backend)

Widths 1440/1280/1024/800/720/641/640/390/320, welcome/login,
chat empty/typed/multiline/slash/attachments, hover stability,
Tab walk, dark, RTL, settings + settings.models, many tabs.
Overflow 0 and no page errors at every width, before and after.

| Check | Before | After |
|---|---|---|
| Welcome 1280 card / Begin / language | 980×547 / 44px / 344px offset | 980×520 / 48px / 413px = Begin edge |
| Login 1280 card / fields / submit | 460×547 / 44px / 44px 13.33px | 440×517 / 48px / 48px 15px |
| Welcome+login 390 | 350×688 / 350×523 | identical (protected) |
| Composer 1280 | 788×90, Send 36 alone | unchanged |
| Model button type | 12px | 13px |
| Slash menu | 560×320 r10, rows 45px/13.33px | r14, rows 48px/13px, viewport-capped |
| Attachment chip | x395, r8, 12px | x391 (inner edge), r12, 13px |
| Toast | x956 y60 310×56 r11 | x944 y16 320×58 r12 (16px inset) |
| Settings inputs | 12px ×6 | 13px ×6 |
| Tab 720/641 | 64×32 | 66×36 |
| Welcome edge 800/720/641 | x14 vs composer x16 | x16 = x16, right edges equal |
| Phone 390 composer | 374×134 | 374×134 (protected) |
| Hover (attach/More/Send/New chat/"+") | nothing moved | nothing moved |
| RTL 1280 | sidebar right, Send in corner | unchanged |

Screenshots internal only, never sent to the owner.

## Verification

- Probe before/after (above), exit 0 both runs.
- `tests/test_fix14_ui.py` (7 pins incl. brace-balance/depth) plus
  FIX13 chatbox/uitabs/uiwelcome/uiset/uimedia/uidocs/uiauto,
  FIX12 chatbox, design-token, FIN4 hardcoded-value and FIX7/FIX8
  UIUX pins: **107 passed** isolated
  (`scripts/run_isolated_tests.py --cached-embeddings`), including
  the first-load budget pin (455,000 B gz, unchanged). Four of
  those pins were already failing at HEAD from seam drift
  (line-number/micro-count/spacing-literal); re-based to shipped
  truth in this round, values unchanged.

## Honest remaining

- Two-row composer with visible model/sources/More/Format stays
  busier than ChatGPT's single row (FIX13 leftover, unchanged);
  Format's phone pill is 28px visual with a 44px halo by earlier
  deliberate decision — kept, not hidden.
- Settings still has 12px small buttons outside the setting rows
  (the shared `.btn-sm` token); changing that token is a wider
  decision than this round.
- Composer/message edges at ≥901px agree within 1px rounding
  (scrollbar gutter); not claimed pixel-perfect.
- Welcome greeting + composer still not one floating group
  (composer pinned bottom; FIX13 leftover).
- Owner laptop/phone retest is the real proof; nothing here is
  claimed fixed on his devices until he retests after a push he
  instructs. No zero-defect claim.
