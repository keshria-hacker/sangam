# FIX15-CHATBOX — chat box / composer premium reference perfection

Branch `fix15-chatbox` from `ae152e80` (FIX14 seam, phases STOPPED,
no new features, no push/ZIP). Owner: mobile okay (protected),
speed fast (protected), chat box ugly, nothing random, premium
like Claude/ChatGPT, references actually studied. Counts unchanged
**729/4/0**. RESUME/CODEX heads are the coordinator's — not edited.

## Reference composer specs (studied, measured ranges)

Patterns from Claude / ChatGPT / Muse public UI (summarised as
ranges; no branding, code, fonts or assets copied), the FIX13 study
(`docs/planning/fix13/REFERENCE-SPECS.md`), REQ-B ("One clean box.
Type, attach, mic, send — everything else behind one +/More") and
Sangam's `DESIGN.md` (paper/chalk, plain language, calm motion,
AA field boundary kept over the reference hairline).

| Aspect | Reference range | Sangam target |
|---|---|---|
| Shape | two-row rounded rect, radius ~16–24px | 20px radius, two rows (kept) |
| Inner insets | text 16–20px, controls 8–14px, even rhythm | text axis 21px, controls/Send 13px, bottom 11px |
| Input type | 16px / ~1.5, placeholder one quiet phrase | ≥15px (font-scale honoured above), 1.5 |
| Controls | one height 32–36px, one icon scale, 4–8px gaps | 36px row, glyphs 13px, chevrons 10px, gaps 6px |
| Send | 32–36px circle alone in corner, glyph largest in row, quiet empty / solid typed | 36px, 15px arrow, quiet-empty kept |
| Mic | right cluster beside Send | mic + dictation timer/cancel beside Send |
| Menus | anchored, single column, Esc closes (FIX13) | unchanged, verified |
| States | chips/banners on the text axis, nothing moves other controls | one 21px axis; token pill row-height |
| Focus | hairline + soft ring, no heavy frame | AA boundary stays, soft ring names focus |
| Motion | 120–200ms, no layout jump | unchanged; typing moves nothing |

## Measured before (real backend + Chromium, internal shots only)

Probe: `tests/e2e/probe_fix15_chatbox.py` (1440/1280/1024/900/760/
700/641 empty, typed+token, slash menu, Format bar, chips+banners+
follow-ups+offline forced states, dark, mic forced visible,
workspace-template composer, 390 phone). FIX13's grid still held
(composer = message edge 788px at 1280, menus single-column and
unclipped, phone 374×134) — the remaining ugliness was inside:

- **Cramped, asymmetric insets**: composer padding 8px; control,
  Send and bottom insets 9px against a 13px top text inset.
- **Three left axes inside one box**: controls/chips at 9px, typed
  text/model label at 17px, banner/follow-up text at 21px;
  Format-bar first button at 15px.
- **Typed words smallest on screen**: input 14px (default font
  scale) under 16px assistant prose; textarea 32px tall.
- **Three icon sizes in one row**: model chevron 9px, More/Format
  glyphs 11px, attach/sources/Send 13px.
- **Mic in the random middle**: dictation sat left of More; the
  right side was a 319px dead gap to Send (1280px).
- **Token pill off-rhythm**: 24px tall in the 36px row, floating
  6px off-axis, 4px from Send.
- **Heavy focus frame**: full-accent border + 3px ring + shadow.
- **Invisible attachment chips**: chip ground = composer ground,
  softest border.
- **Workspace (split) composer off-standard**: attach/Send 40/34px
  in the text row, control row mixing button/select/pills at
  unmatched heights.

## Fix (4 groups, CSS + one DOM move)

1. Breathing room + one axis (≥641px): padding 12px sides/10px
   top-bottom (density choices keep theirs), input ≥15px/1.5,
   36px textarea, 6px control gaps, banners/follow-ups/queue/
   offline/chips/Format bar on the 21px text axis, token pill
   36px with a deliberate gap before Send, chips on a named
   raised surface.
2. One icon scale: leading glyphs 13px, chevrons 10px, Send/Stop
   arrow 15px; focus = AA boundary + soft ring only.
3. Mic beside Send: mic/dictation timer/cancel moved in the DOM
   to the right cluster (tab order = visual order); phone visual
   order restored exactly by flex order ≤640px.
4. Workspace composer joins the standard: 36px attach/Send
   circles, 36px/13px control row.

Phone ≤640px layout untouched; speed untouched (CSS + DOM order,
no new requests or per-keystroke work).

## Measured after

| Check (1280×900 unless noted) | Before | After |
|---|---|---|
| Composer | 788×90, padding 8px | 788×100, padding 10/12px |
| Insets text / controls / Send / bottom | 17 / 9 / 9 / 9px | **21 / 13 / 13 / 11px** |
| Left axes (text, model label, banner, follow-up chip, file chip, Format btn) | 17/17/21/21/9/15px | **all 21px** |
| Input type | 14px, textarea 32px | 15px/1.5, textarea 36px |
| Icon sizes (chevron / pill glyph / attach / Send) | 9 / 11 / 13 / 13px | 10 / 13 / 13 / **15px** |
| Mic position | left of More | x1079, 6px gap to Send x1121 |
| Token pill | 86×24, 4px from Send | 97×36 on the row axis, 10px from Send |
| Focus border | accent rgb(138,75,18) + ring | AA boundary rgb(125,110,82) + soft ring |
| File chip | composer ground, softest border | raised surface, organising hairline |
| Workspace composer | 40/34px row buttons, mixed heights | 788×100 = main composer, all controls 36px |
| 641×700 | 601×90, one row | 601×100, one row, overflow 0 |
| Phone 390×844 | 374×134, controls as before | **374×134, identical** (mic back between Sources and More when visible) |

Overflow 0 and no page errors at every width; typing moves no
control (only the token pill appears, on-axis); dark theme same
geometry. Screenshots internal only, never sent to the owner.

## Verification

- Probe before/after (above).
- `tests/test_fix15_chatbox.py` pins plus fix13/fix12/fix11
  chatbox and fix14-ui suites — see commit message for counts.

## Remaining / honest leftovers

- Two-row composer with visible model/attach/sources/More/Format
  stays busier than ChatGPT's single row — Sangam's breadth in
  Claude's two-row shape, not claimed away. The 301px dead gap
  between Format and the mic/Send cluster is the reference shape
  (left options, right send cluster), now with mic anchoring it.
- Composer border stays the AA field boundary, heavier than the
  reference hairline (FIX11-UI decision, carried).
- Input is 15px at the default font scale, not a flat 16px: the
  owner's font-size setting still governs above the floor.
- Welcome composer stays pinned to the bottom, not floating with
  the greeting (carried from FIX13).
- Owner laptop retest still pending; nothing here is claimed
  fixed on his devices until he retests after a push he instructs.
