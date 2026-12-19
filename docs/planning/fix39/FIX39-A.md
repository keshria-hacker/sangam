# FIX39-A — chat/composer: modifier keys in menus, format inserts

Base `d07d94d6`, branch `fix39-a`, worktree
`~/workspace/sangam-fix39-a`. Phases stopped, no new features,
no push/ZIP. Reference: Claude/ChatGPT composer manners
(Shift+Enter is the user's newline/send key, menus never eat
modifier keys, formatting never deletes typed words) +
`docs/planning/fix13/REFERENCE-SPECS.md`.

Probe: `tests/e2e/probe_fix39_chat.py` before/after — real
backend + Chromium, internal screenshots only (`/dev/shm/fix39a`),
no page errors, overflow 0. Owner guards: desktop composer
**788x100 before and after**, phone 390 composer **374x134
before and after**. Clean as measured (no change):
Shift+ArrowLeft selection in the slash menu, Ctrl+Home,
message More Tab-through closing on leaving, quote blank-line
continuity (`> one / > / > two`).

## Defect groups fixed (3, measured before -> after)

1. **Slash/@#$: menus ate modifier keys.** Shift+Enter with the
   slash menu open ran the command instead of making a new line
   ("keep /chat" -> "keep ", token deleted, no newline);
   Shift+Tab ran it instead of moving focus back; the `:smile`
   menu inserted the emoji on Shift+Enter and on Ctrl+Enter
   instead of sending. Only plain keys drive these menus now:
   Shift+Enter -> "keep /chat\n" menu closed, Shift+Tab ->
   focus back with draft kept (blur closes the menu — it hung
   open after focus left until that was added), Ctrl+Enter ->
   message sent as written.
2. **Table deleted the selected words; inserts opened with a
   blank line.** Selecting "this text" and clicking Table gave
   "keep \n| Column…" — words gone. Table now keeps the
   selection and inserts after it, first Column cell selected.
   Table/code-block in an empty draft no longer start with a
   blank first line ("\n```\ncode…" -> "```\ncode…").
3. **Line prefixes hit blank and unselected lines.** List over
   "apple\n\nbanana" gave "- apple / - / - banana"; numbered
   gave "1. apple / 2. / 3. banana" (blank consumed a number).
   Blank lines stay blank, numbering counts real lines only
   ("1. apple / / 2. banana"), toggle-off unchanged, quote
   keeps ">" for block continuity. A selection ending exactly
   at the next line's start no longer prefixes that line
   (select "title\n", Heading headed the body line too).

## Tests

- `tests/test_fix39_chat.py` (3 pins). Isolated
  (`/dev/shm/fix39a`) with fix36–38 chatui neighbours:
  **14 passed**, exit 0.
- Probe after-runs verified live at 1440x900 and 390x844,
  composer 788x100 / 374x134, overflow 0, no page errors.

## Honest remaining

- Ctrl+Enter with a no-match hint row open sends the token as
  written — that is the explicit send key, by design.
- Composer still two-row, cold local first reply unchanged.
- Owner's laptop/phone retest is the real proof; not claimed
  perfect, no zero-defect claim.
