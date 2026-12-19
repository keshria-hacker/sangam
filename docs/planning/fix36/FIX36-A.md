# FIX36-A — chat/composer: undoable edits, version/branch focus

Base `40f2b9fd`, branch `fix36-a`, worktree
`~/workspace/sangam-fix36-a`. Phases stopped, no new features,
no push/ZIP. Reference: Claude/ChatGPT composer manners (every
edit the app makes for you is one Ctrl+Z away from undone;
focus never falls to the page) + `DESIGN.md`.

Probes: `tests/e2e/probe_fix36_chat.py` + `36b` + `36c` before,
`probe_fix36d_chat.py` after — real backend + Chromium,
internal screenshots only, no page errors, overflow 0. Owner
guards: desktop composer **788x100 before and after**, phone
390 composer **374x134 before and after**. Clean as measured
(no change): trigger false-opens (`a@b.com`, `1:2`, `$ 5`,
`#1`, URL colon), whitespace-only send (button names the
state, draft kept), copy message + clipboard + toast, thumbs
feedback (pressed state, focus returns to More), edit-reply
Escape focus, Stop keyboard focus, double-click Send (one
turn), draft per chat restored on reopen after reload,
landscape 844x390 / 320 / 720x450 / phone-short geometry and
More-menu caps.

## Defect groups fixed (3, measured before -> after)

1. **Composer edits killed Ctrl+Z.** Every programmatic edit
   assigned `.value`, which wipes the native undo stack:
   Ctrl+Z after an emoji insert (`hello 😊`), Ctrl+B bold, a
   `/figure` slash insert (1,156 chars) or Quote-in-draft did
   nothing at all — and typing from before the edit was no
   longer undoable either. `setRangeText` (Alt+Enter newline)
   records no undo either (measured); `execCommand
   ('insertText')` does. New shared `replaceTextareaRange`
   (utils.js) makes the edit for real, falling back to
   setRangeText only if it does not take. Applied to @/#/$/:
   triggers, slash insert + action-token removal, format
   toolbar/Ctrl+B/I/E (changed middle only), ghost Tab accept,
   Quote-in-draft append, Alt+Enter. After: each undoes (and
   redoes) as one step, restoring the exact prior text and
   selection (`hello :smile`, `draw /figure`, draft without
   the quote).
2. **Version pager/restore dropped focus to `<body>`.**
   Reaching either end disabled the focused prev/next button;
   Use-this-version disabled the focused restore and the
   pager, then the reload rebuilt the node. Pager now hands
   focus to the sibling that can still move; restore hands it
   to the message's More during the restore, then to the
   composer after the reload (fine pointer only).
3. **Branch-from-here left focus on `<body>` in the new
   chat.** The focused button was disabled, the transcript
   rebuilt on opening the branch, and nothing took focus.
   Success now lands in the new chat's composer (fine pointer
   only, no phone keyboard summon); failure returns focus to
   the Branch button. Verified: sidebar gains
   `Branch · …`, activeElement `messageInput`.

## Tests

- `tests/test_fix36_chatui.py` (4 pins); FIX28 Alt+Enter pin
  updated to the undoable route. Neighbouring chat/composer
  suites isolated (`/dev/shm/fix36a`): **71 passed**
  (fix26–36 chat/chatui), exit 0.
- Probe after-run: every state above verified live at
  1440x900 and 390x844, composer 788x100 / 374x134,
  overflow 0, no page errors. Changed-file gzip delta
  ~+1,021 B.
- `scripts/check_frontend_modules.mjs` fails in this VM for
  all 193 modules (`vm.SourceTextModule is not a
  constructor`, node flag) — pre-existing environment issue,
  not this change; the live probe loaded every changed
  module.

## Honest remaining

- Draft/programmatic whole-value restores (chat switch,
  reload, suggestion prefill, history-conflict restore) still
  assign `.value` by design — those replace the whole box
  context, not an edit within a draft.
- Reload still lands on a fresh chat; the draft and history
  return when the chat is reopened (measured, pre-existing).
- Composer still two-row, mic behind More when no STT engine
  is installed, cold local first reply unchanged.
- Owner's laptop/phone retest is the real proof; not claimed
  perfect.
