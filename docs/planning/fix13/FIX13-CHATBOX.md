# FIX13-CHATBOX — reference-standard chat box + UI perfection

Branch `fix13-chatbox` from `d51b414f` (FIX12 seam, phases STOPPED,
no new features, no push/ZIP). Owner: speed fast, mobile okay
(protected), desktop chat box/UI too bad; nothing random, every
control in its deliberate place; premium like Claude/ChatGPT;
references actually studied. Reference study:
`REFERENCE-SPECS.md` in this folder. Counts unchanged **729/4/0**.
RESUME/CODEX heads are the coordinator's — not edited here.

## Measured before (real backend + Chromium, internal shots only)

Probe: `tests/e2e/probe_fix13_chatbox.py` (open model/More/nested
mode-tools-tune/sources/tab-add menus, sidebar open/closed, compare
bar, thinking/code/table/long-URL rendering, follow-ups, temporary
banner, long model name, multiline, short windows, 390 phone).

- **Three alignment grids**: message text x381–1169 (788px),
  composer x370–1190 (820px), compare-bar buttons ending x1268.
  Nothing shared an edge — the "random placement" the owner named.
- **Model named twice**: five left controls plus "Sends to Mock"
  text beside Send. A long model name stretched its button to
  339px and crowded the row.
- **Model menu clipped**: 380×440 at 1024×480 sat at y=-25 with the
  search box cut off the top of the screen.
- **More menu ragged**: two-column grid — Chat|Tools, Tune alone,
  Voice|checkbox, Background|Temporary, Activity alone; plus a
  blank gap lane from a hidden row and a 14px settings-hint margin.
- **Sources panel**: ignored Escape, grew the composer to 415px,
  and its hint text overlapped the note-search input.
- **Small chrome undersized**: follow-up chips 21px, message
  actions 27px, code header a 49px band, compare buttons 23px at
  75% opacity, welcome keyboard hints unstyled plain text (the
  `.kbd` class was never applied to the `<kbd>` elements).
- Clean before and after: overflow 0, no page errors, phone 390
  composer 374×134.

## Fix (8 groups, CSS + one JS behaviour)

1. One grid ≥641px: composer outer edge = message content edge
   (scrollbar gutter reserved beside the composer so both centre
   on one axis); compare bar on the same edge, 32px buttons at
   full opacity. Inner text/control edges share one inset.
2. Send alone in the corner: plain "Sends to X" hidden at every
   width (mode/warning text still shows); token estimate only
   while typing.
3. Model name capped at 190px with ellipsis; no provider name can
   stretch the row.
4. Model menu capped to the viewport (`min(440px, 100dvh-120px)`),
   scrolls inside itself, one 14px menu radius.
5. More is a single-column list on desktop (320px, 38px rows,
   aligned icon column, hidden rows take no lane); phones keep
   two columns (fix4).
6. Sources panel scrolls inside itself (max ~46dvh), its text
   never overlaps its inputs, and Escape closes it with focus
   back on the Sources button (chat.js, capture phase).
7. Reference sizes: follow-up chips 32px, message actions 32px,
   code header 49→41px, code/table radius 12px.
8. Welcome keyboard hints are quiet key pills.

Phone ≤640px layout untouched (390 composer still 374×134); only
shared menu/chip/code rules reach it. Speed untouched: no new
requests, no per-keystroke work.

## Measured after

| Check | Before | After |
|---|---|---|
| Message edge vs composer edge (1280×900) | 381–1169 vs 370–1190 | **381–1169 = 381–1169** |
| Sidebar closed alignment | offset grids | **241–1029 = 241–1029** |
| Composer | 820×90, "Sends to Mock" beside Send | 788×90, Send alone in corner |
| Long model name button | 339px | 248px (name ellipsised) |
| Model menu 1024×480 | y=-25, search clipped | y=55, 360px, scrolls inside |
| More menu | 400px ragged two-column | 320px single column, 38px rows |
| Sources panel | Escape ignored, composer 415px, text overlap | Escape closes + focus returns to Sources, panel 293px scrolling inside itself (composer 415→393px while open) |
| Follow-up chips / actions / code header | 21 / 27 / 49px | 32 / 32 / 41px |
| Phone 390×844 | 374×134 | 374×134 (protected) |

Overflow 0, no page errors in probe runs.

## Verification

- Probe before/after (above); screenshots internal only, never
  sent to the owner.
- `tests/test_fix13_chatbox.py` (6 pins incl. first-load budget)
  plus fix12/fix11 chatbox+ui, fix4 chat-voice, p46 chat
  experience: **65 passed** isolated
  (`scripts/run_isolated_tests.py --cached-embeddings`).
- JS syntax checked (`node --check`) on the edited file.

## Remaining / honest leftovers

- Two-row composer (~90px) with visible model/sources/More/Format
  stays busier than ChatGPT's single row — Sangam's breadth in
  Claude's two-row shape, not claimed away. Format still sits in
  the row; moving it into More is a placement decision for a
  later round (it is a formatting toolbar toggle, used while
  typing).
- Composer border stays the AA field boundary, heavier than the
  reference hairline (fix11-UI decision, carried).
- Assistant name/time line, response-time and user avatar stay
  (owner settings); reference apps show none of them. Quieter,
  not removed.
- Welcome greeting + composer are centred as a group (fix12) but
  the composer stays pinned to the bottom, not floating with the
  greeting like ChatGPT's empty state.
- Compare bar carries a -5px scrollbar-axis correction; on
  overlay-scrollbar systems it sits 5px left of the grid.
- Owner laptop retest still pending; nothing here is claimed
  fixed on his devices until he retests after a push he instructs.
