# FIX12-CHATBOX — deep chat-box + UI perfection

Branch `fix12-chatbox` from `8efc36a0` (FIX11 seam, phases STOPPED,
no new features, no push/ZIP). Owner: speed fast, mobile okay
(protected), desktop chat box/UI too bad. Counts unchanged
**729/4/0**. RESUME/CODEX heads are the coordinator's — not edited
here.

## Benchmark (honest)

Fix11 gave one calm composer surface with Send in the corner at
1280px and on phones. Round 12 probed the widths and states fix11
did not: narrow desktop / split-screen / 200% zoom (481–760px),
short windows, the welcome void, message typography, menus, chips
and the scroll-to-latest button. ChatGPT/Claude/Muse keep greeting
+ composer as one centred group, one message reading size on both
sides, document-scale headings, compact anchored menus, and show
nothing beside Send until it matters. Sangam still carries more in
the row (model, sources, More, Format) and a two-row composer
(~90px vs ChatGPT's ~56px single row) — that deliberate trade from
fix11 stands, not claimed away. The composer border stays
`--border-control` (fix11-UI non-text AA); it reads heavier than
ChatGPT's hairline, kept for the boundary guarantee.

## Measured before (real backend + Chromium, internal shots only)

Probe: `tests/e2e/probe_fix12_chatbox.py` (1920/1440/1280/1024/900/
768/700/640/560/480, short 1280×520 + 1024×480, tab order, slash,
attachment chip, real mock send, rich markdown, scroll-up, long
paste, dark/oled, 390 phone).

- **Scroll-to-latest sat ON the composer**: `bottom:14px` of the
  whole chat view measured y850–886 over a composer at y773–890,
  covering Format. Worse as the composer grows (chips/follow-ups).
- **Narrow desktop composer broken**: 700px composer 144px tall
  with controls done ~50px above its bottom edge (reserved two-row
  height that never settles); 481–640px Send stranded mid-row
  (x435 of 640, Format + meta to its right), model pill stretched
  to a 292px empty bar, Format bordered while siblings are ghost.
- **Welcome void**: at 1280×900 the greeting block ended y527,
  composer started y800. Suggestions stacked one-across from
  900px down (four 620px cards; two below the fold at 900×700).
  H1 line-height 46px on a 30px font; suggestion icons squeezed
  into tall pills; "Explain simply" carried the Tune sliders glyph.
- **Owner's words smallest in the chat**: user bubble 13.1px vs
  assistant prose 16px vs composer 14px. Assistant h2 measured
  32px over a 16px body; table header a heavy tan block, 41px
  rows at 13px; inline code on the darkest tan; italic quote.
- **Permanent meta clutter**: bordered "~0 tokens" pill + info icon
  beside Send at all times, and a Tab stop before Send. Slash menu
  stretched the full 818px composer width. Attachment chip
  truncated the name at ~15 chars inside a 220px chip.
- Clean before and after: overflow 0 everywhere, no page errors,
  tab order = visual order, phone 390 composer 374×134.

## Fix (7 groups, CSS + two small JS behaviours)

1. Scroll-to-latest floats 12px above the composer; autoscroll.js
   tracks composer-wrap height (ResizeObserver) as chips,
   follow-ups and multiline drafts grow it.
2. 481–760px: reserved dead height removed where controls settle in
   one row, Send last in the corner at 481–640, model pill sized to
   its name (292→155px), Format ghost like its siblings, plain
   "Sends to X" duplicate of the model button steps aside —
   mode/memory/charge warnings (`.has-warning`) stay at every width.
3. Welcome centred in the scroll area ≥641px, tighter rhythm
   (logo 76→64, h1 lh 1.2), suggestions two-across until 640px,
   square icon tiles, lightbulb for "Explain simply".
4. One reading size: user bubble 14px/1.55, symmetric 18px radius,
   max 75%/40rem desktop. Assistant headings document scale
   (h1 26 / h2 22 / h3 18), author line quieter, table 14px with
   softer header and 8/12 cell padding, inline code one tan step
   lighter, quote upright on a half-strength ground.
5. Token estimate is plain text and the lone "~0 tokens" state
   hides (starts hidden in HTML, so no layout shift); context,
   cost and warning states still show. One fewer Tab stop.
6. Slash/trigger menus compact anchored 560px, tighter rows.
7. Attachment chip 280px, name uses the full chip width.

Phone ≤480px layout untouched (390 composer still 374×134, Send
44px row one); only the shared message-type/menu/chip rules reach
it. Speed untouched: no new requests, no per-keystroke work (the
ResizeObserver fires on composer height change only).

## Measured after

| Width | Composer | Send | Notes |
|---|---|---|---|
| 1280×900 | 820×90 | corner right=1177 | welcome y237–598 centred, meta "Sends to Mock" only |
| 900×700 | 820×90 | corner | suggestions 2-across 305px, all above fold |
| 700×800 | 680×**90** (was 144) | corner right=677 | no dead space, no meta duplicate |
| 640×800 | 624×**92** (was 134) | corner right=621 (was mid-row) | model pill 155px |
| 560×800 | 544×**92** (was 134) | corner right=541 | |
| 480×800 | 464×134 (unchanged) | phone layout kept | CLS 0.004 |
| 390×844 | 374×134 (unchanged) | 44px row one | protected |

Scroll button bottom=761, composer top=773 (12px clear, with
follow-ups grown). Slash menu 818→560px. Chip 220→280px. User
bubble 13.1→14px; h2 32→22px; table rows 41→39px at 14px.
Overflow 0, no page errors; CLS 0–0.005 except one 640px run at
0.025 (0.002 in the prior run; model/toast populate variance, not
a composer shift — composer height identical).

## Verification

- Probe before/after (above, three after runs); screenshots
  internal only, never sent to the owner.
- `tests/test_fix12_chatbox.py` (6 pins incl. first-load budget)
  + fix11 chatbox/ui, p46 chat experience, p38 composer, p39
  chatfix, fix3 wb-composer/screens, p49/p50 chat: **88 passed**
  isolated (`scripts/run_isolated_tests.py`); second slice
  (fix11 chat, fix10/9 ui, fix8/7 uiux, fix4 chat-voice, p23
  compact): **89 passed** isolated.
- JS syntax checked (`node --check`) on both edited files.

## Remaining / honest leftovers

- Two-row composer and visible model/sources stay taller/busier
  than ChatGPT's single row (fix11 trade, carried).
- Composer border stays the AA field boundary, heavier than
  ChatGPT's hairline (fix11-UI decision, carried).
- Assistant meta line (model name + time + Done strip) and the
  user avatar (owner's show-avatars setting) stay; quieter, not
  removed. Message actions still reserve their row height.
- Welcome is centred in the scroll area; with the composer pinned
  to the bottom a calm gap remains below the key hints at tall
  windows — grouping, not void, but not ChatGPT's floating box.
- OLED composer ground still measures the ink tone in the probe
  (dataset-only theme flip keeps inline tokens, as in fix11).
- Owner laptop retest still pending; nothing here is claimed
  fixed on his devices until he retests after a push he instructs.
