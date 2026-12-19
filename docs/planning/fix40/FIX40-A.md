# FIX40-A — chat/composer: menu hover, disabled hints, modifier keys, format fences

Base `cae11b98`, branch `fix40-a`, worktree
`~/workspace/sangam-fix40-a`. Phases stopped, no new features,
no push/ZIP. Reference: Claude/ChatGPT composer manners (one
highlight that follows the pointer, hints never look ready,
modifier keys keep their jobs, formatting toggles and never
breaks the markdown it writes) +
`docs/planning/fix13/REFERENCE-SPECS.md`.

Probe: `tests/e2e/probe_fix40_chat.py` before/after — real
backend + Chromium, internal screenshots only
(`/dev/shm/fix40a-before*`, `/dev/shm/fix40a-after`), no page
errors, overflow 0. Owner guards: desktop composer
**788x100 before and after**, phone 390 composer **374x134
before and after**. Clean as measured (no change): hold-Enter
on slash/trigger/message-edit (the send repeat guard covers
it), link multiline/bracket labels (valid markdown), plain
Ctrl+B, code toggle-off.

## Defect groups fixed (4, measured before -> after)

1. **Slash/@#:$ menus had no hover highlight.** Hovering
   /research left it transparent while /chat stayed lit — no
   `:hover` rule existed at all, unlike every sibling menu —
   and Enter ran the lit row, not the pointed one. Hover now
   moves the one highlight (class + aria-selected +
   activedescendant synced in place, no re-render under the
   cursor) in both menus; emoji hover verified too.
2. **Disabled hint rows rendered as the active option.** The
   lone "#https://…" hint (and "No matching emoji") was
   highlighted with `aria-activedescendant` naming it, yet
   Enter did nothing. Hints are never active now (`active`
   -1, no activedescendant, transparent), and Arrow/Home/End/
   Page skip disabled rows when real rows exist. Enter on a
   hint-only menu still does not send (FIX27-A design: Esc
   closes, Enter then sends as written).
3. **Modifier keys still eaten outside the menus (FIX39-A
   leftovers).** Ctrl+Shift+B/I bolded/italicised the draft
   instead of keeping the browser's bookmarks/devtools keys;
   Shift+Tab with a ghost completion spliced the ghost into
   the draft and kept focus instead of moving focus back.
   Only plain Ctrl/Cmd+B/I/E formats and only plain Tab
   accepts the ghost (Shift+Tab now lands on the previous
   control, draft untouched).
4. **Format fences broke/toggled wrong.** Code on "a ` b"
   produced the broken span "`a ` b`"; Code block on a fenced
   block nested a second fence ("```\n```\ncode here\n```\n```");
   Heading on "#title" gave "## #title". Code now uses a fence
   one longer than the longest inner backtick run (padded at
   the edges, any fence length toggles off, two separate spans
   are not read as one); Code block unwraps whole/inner/caret
   selections and out-lengths an inner fence when wrapping;
   "#title" heads to "## title" while a real "# Title" still
   toggles off.

## Tests

- `tests/test_fix40_chat.py` (6 pins). One FIX37 pin updated
  to the selectable-row Home/End form it supersedes.
  Isolated (`/dev/shm/s40a`) with fix32–39 chatui neighbours:
  **44 passed**, exit 0.
- Probe after-run verified live at 1440x900 and 390x844,
  composer 788x100 / 374x134, overflow 0, no page errors.

## Honest remaining

- Enter on a hint-only menu is still swallowed by design
  (FIX27-A); the hint says Esc first. It no longer looks
  ready, but it is still a dead keypress.
- Ghost text in the probe came from the smoke model and read
  as prompt echo — that is the probe model, not claimed as
  ghost quality.
- Composer still two-row, cold local first reply unchanged.
- Owner's laptop/phone retest is the real proof; not claimed
  perfect, no zero-defect claim.
