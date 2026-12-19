# FIX37-A — chat/composer: stale menus, trigger nav, sources focus

Base `5d25be32`, branch `fix37-a`, worktree
`~/workspace/sangam-fix37-a`. Phases stopped, no new features,
no push/ZIP. Reference: Claude/ChatGPT composer manners (a menu
belongs to the token under the caret; moving away dismisses it,
Enter never corrupts the draft; every popover is keyboard
reachable) + `DESIGN.md`.

Probes: `tests/e2e/probe_fix37_chat.py` + `37b` + `37c` before,
`probe_fix37d_chat.py` after — real backend + Chromium,
internal screenshots only, no page errors, overflow 0. Owner
guards: desktop composer **788x100 before and after**, phone
390 composer **374x134 before and after**. Clean as measured
(no change): slash/model/More/message-More keyboard
(arrows/Home/End/Escape/focus return), edit whitespace-save
disabled + Enter-save lands in composer, long unbroken word
bubble (scrollWidth == clientWidth), scroll-to-latest button,
attachment chip preview/Escape focus return, chip remove
keyboard focus, phone long draft, normal trigger select +
Ctrl+Z undo, slash typing filter/backspace.

## Defect groups fixed (3, measured before -> after)

1. **Stale slash/trigger menu corrupted the draft or ate
   Enter.** Both menus stayed open when the caret/selection
   left the token. ArrowLeft then Enter: `keep /chat` became
   `keep t` and ran the command; `hello :smile` became
   `hello 😊e` (Shift+ArrowLeft selection same). Clicking to
   the start of the draft or Ctrl+A then Enter was swallowed
   silently — menu closed, message unsent, no word said. Both
   menus now track the exact token end and close on
   `selectionchange` the moment the caret/selection is not
   exactly there; the run/replace guards also require a
   collapsed caret at the token end. After: ArrowLeft/Ctrl+A/
   click closes the menu, draft untouched, Enter sends as
   written; typing, filtering, select and undo unchanged.
2. **Trigger menu Home/End/PageUp/PageDown broken.** End and
   PageDown were no-ops (highlight stayed on the first emoji);
   Home/PageUp moved the caret out from under the open menu.
   Slash/model/More/message-More all navigate with these keys.
   Trigger menu now has the same handler: End -> last
   (`:sparkles:` measured), Home -> first, PageDown/PageUp by
   a page, caret never moves.
3. **Sources picker unreachable by keyboard.** Opening it left
   focus on the Sources button; Tab went More -> Send -> body
   -> skip link -> sidebar (8 Tabs measured, panel controls
   never reached) because the panel sits before the textarea
   in the DOM. Opening now lands focus on the notebook select
   (fine pointer only, no phone picker summon), Tab flows
   Clear -> Done -> note search -> composer, Escape still
   returns focus to Sources.

## Tests

- `tests/test_fix37_chatui.py` (4 pins). Neighbouring
  chat/composer suites isolated (`/dev/shm/fix37a`):
  **75 passed** (fix26–37 chat/chatui), exit 0.
- Probe after-run: every state above verified live at
  1440x900 and 390x844, composer 788x100 / 374x134,
  overflow 0, no page errors. Changed-file gzip delta
  ~+878 B.

## Honest remaining

- Large-paste-as-file chip took ~12s to settle from
  "Uploading…" for a 9,000-char paste in this VM (it does
  complete; send queues meanwhile). Not fixed or claimed
  fast here — upload processing cost is a speed-lane item.
- Paste of image+text together was only synthetic-event
  tested; the accompanying text path relies on the browser's
  native paste insertion and was not claimed either way.
- Composer still two-row, cold local first reply unchanged.
- Owner's laptop/phone retest is the real proof; not claimed
  perfect.
