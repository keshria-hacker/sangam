# FIX13 reference specs — what premium composers actually do

Owner, 2026-12-18: "I don't think you take reference from other. If
you take reference then you cannot build like chatbox that much
ugly." He is right about the result. This file is the study that
should have driven the box: patterns from Claude / ChatGPT / Muse
(public product behaviour, summarised as ranges — no branding, code,
fonts or assets copied), the repo's own requirement extraction
(`docs/planning/requirements/REQ-B-BIG-APPS.md` §B: "One clean box.
Type, attach, mic, send — everything else behind one +/More"), the
getdesign mechanism adapted in Phase 15 (one semantic DESIGN.md,
roles + reasons, no brand files), and Sangam's `DESIGN.md`
(paper/chalk, plain language first, calm motion).

## Reference patterns (observed public UI, approximate)

| Aspect | ChatGPT | Claude | Muse | Lesson |
|---|---|---|---|---|
| Column | ~768px centred; composer and message text share the same left/right edge | ~672–768px; same shared edge | centred column, composer aligned to it | **One edge.** Nothing floats on its own grid. |
| Composer shape | pill/rounded ~24–28px radius, grows from one row | rounded rect ~16–20px, two rows (text, then controls) | rounded rect, controls row below text | Radius matches height: two-row box = ~20px, not pill, not square. |
| Visible controls | `+` left; mic + send right; model picker outside/above the box | `+` left; model + effort right; send circle far right | few, grouped | **2–3 groups.** Everything else behind one menu. No status text inside the box. |
| Send | 32–36px circle, alone in the corner; quiet grey when empty, solid when typed; becomes stop while generating | same | same | Send is the one primary action; nothing sits between it and the corner. |
| Text | 16px/1.5 input, placeholder one quiet phrase | ~16px, generous line-height | similar | Input text ≥ message text; placeholder is a label, not instructions. |
| Menus | anchored to their button, ~280–360px, single column, 36–40px rows, 12–16px radius, soft shadow, Esc/outside-click closes, focus returns | same | same | A menu is a list, not a ragged two-column grid. It never clips off-screen; it scrolls inside itself. |
| Model picker | compact list, name + one-line description, check on current, search only when long | name + effort in one control | — | Long model names ellipsise; the row never stretches the composer. |
| Messages | user = right bubble (~18–24px radius, max ~70–75%); assistant = plain text, no bubble/avatar/name line; actions = quiet icon row under the reply | user bubble right; assistant plain; thinking = one quiet collapsible line | similar | The reply is a document. Chrome (name, time, tokens) does not repeat per message. |
| Code/table | code block ~12–16px radius, slim header (language left, copy right, ~32–36px), horizontal scroll inside | same | same | Header is a label strip, not a toolbar band. |
| Welcome | greeting + composer read as one centred group; few suggestion chips/cards | serif greeting, suggestion chips under composer | greeting + starters | No keyboard-hint wall, no status clutter on first paint. |
| Motion/states | 120–200ms ease, hover = soft background, focus = visible ring, no layout jump on send | same | same | Calm, no bounce, states never move other controls. |
| Borders/shadow | hairline border + very soft shadow; focus deepens slightly | hairline + soft shadow | hairline | Premium = quiet boundary, not a heavy frame. (Sangam keeps its AA field border — see below.) |

DeepSeek is the proof in REQ-B: one box, two switches, nothing else.

## Where Sangam stood (measured, fix13 probe, 1280×900)

- Message text edge x381–1169 (788px) but composer x370–1190
  (820px): **two different grids**, 11px/21px out of alignment.
  Compare bar buttons ended x1268 — a third grid.
- Five left controls (model, attach, sources, More, Format) plus
  "Sends to Mock" text plus Send: the model named twice in one row.
- Long model name stretched its button to 339px and crowded the row.
- Model menu 380×440 clipped off the top at 1024×480 (y=-25, search
  cut off). More menu was a ragged two-column grid (Chat|Tools,
  Tune alone, Voice|checkbox, Background|Temporary, Activity alone).
- Sources panel ignored Escape, grew the composer to 415px, and its
  own hint text overlapped the note-search input.
- Follow-up chips 21px tall; code header 49px; welcome keyboard
  hints were unstyled plain text (`.kbd` class never applied);
  compare-bar buttons 23px at 75% opacity floating under the tabs.

## Sangam target (this round, paper/chalk identity kept)

1. One grid ≥641px: composer outer edge = message content edge
   (788px at desktop), compare bar on the same edge. Phone ≤640px
   layout untouched (owner: mobile okay).
2. Right side of the control row: token estimate only while typing,
   then Send alone in the corner. Plain "Sends to X" (duplicate of
   the model button) hidden at every width; mode/warning text stays.
3. Model name capped (190px, ellipsis) so no provider name can
   stretch the row.
4. Menus: single-column list on desktop (More 320px, 38px rows,
   aligned icon column), model menu height capped to the viewport
   (`min(440px, 100dvh-120px)`) and scrolling inside itself, one
   menu radius (14px), Esc closes + focus returns (Sources too).
5. Sources panel scrolls inside itself (max ~46dvh) instead of
   growing the composer; its text never overlaps its inputs.
6. Chips/actions/code header at reference sizes: follow-up chips
   32px, message actions 32px, code header ~36px, code/table
   radius 12–14px.
7. Welcome hints become quiet key pills, not a plain-text wall.
8. Kept deliberately, honestly: two-row composer (~90px, model +
   sources + More are Sangam's breadth — Claude's two rows, not
   ChatGPT's one); AA `--border-control` composer border (fix11-UI
   boundary guarantee, heavier than a hairline); assistant
   name/time line and user avatar (owner settings), quieter not
   removed. No claim of pixel-parity with any reference app.
