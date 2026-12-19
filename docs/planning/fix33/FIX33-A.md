# FIX33-A — chat/composer/UI premium: welcome + focus hand-offs

Base `61975a91`, branch `fix33-a`, worktree
`~/workspace/sangam-fix33-a`. Phases stopped, no new features,
no push/ZIP. Reference: `docs/planning/fix13/REFERENCE-SPECS.md`
(states never move other controls; suggestions belong under the
reply; one deliberate place per control) + `DESIGN.md`.

Probes: `tests/e2e/probe_fix33_chat.py` + `probe_fix33b_chat.py`
+ `probe_fix33c_chat.py` before, `probe_fix33d_chat.py` after —
real backend + Chromium, internal screenshots only, no page
errors, overflow 0. Owner guards: desktop composer **788x100
before and after**, phone 390 composer **374x134 before and
after**. Clean as measured (no change): welcome/login at
1440/390/320/800x400 (tab trap, wrong-password error + focus,
44px actions), model/More/sources/format menus (arrows, End/
Home, Escape + focus return), slash/@ menus, sidebar search
arrows/Escape, chat-item menu, profile menu, filters dialog,
token dialog, draft kept across chat switch, scroll-to-latest,
message More, copy toast, tab arrows/End/Home, phone drawer
Escape, Format pill's 44px coarse hit halo.

## Defect groups fixed (5, measured before -> after)

1. **Instant commands left the welcome on screen.** "What is
   2+2?" (and "what time is it") appended the exchange but the
   788x387 greeting + 4 suggestion cards + shortcut hints stayed
   above the messages, shrinking as more instant turns landed;
   only a model send hid it. The instant path now hides the
   welcome like a model send. After: welcome gone after the
   first instant turn at 1440 and 390, composer unchanged.
2. **Chip/card sends dropped focus to `<body>`.** Clicking a
   follow-up chip disabled + hid the focused chip; clicking a
   suggestion card hid the welcome (and the card). Focus now
   lands in the composer on fine pointers only, so a phone tap
   does not summon the keyboard. After: `activeElement` is
   `#messageInput` immediately and after the reply, both paths.
3. **Inline rename: keys leaked to the row, focus lost, no
   name.** Space/Enter typed in the rename box bubbled to the
   chat row's open handler — Space never landed in the title
   and Enter reopened the chat; Enter/Escape also dropped focus
   to `<body>`, and the input had no accessible name. Rename
   keys are now the input's own, it is labelled
   "Rename chat: <title>", and focus returns to the row (a blur
   finish keeps the focus the user chose). After: "Gravity
   chat" (with its space) saves, focus on the row after both
   Enter and Escape.
4. **Tab picker mouse pick dropped focus.** Only keyboard picks
   (`detail === 0`) landed focus on the new tab; a mouse pick
   removed the focused picker row and left focus on `<body>`.
   After: mouse pick lands on `tab-chat-workspace-1`.
5. **Opening a chat stranded focus + search filter.** Clicking
   (or Enter on) a sidebar row left focus on the row — typing
   went nowhere — and an active search ("gravity", 1 row) kept
   hiding every other chat after the chat opened. After load
   the filter clears (both chats back) and, desktop only
   (>900px, no phone keyboard summon) and only if focus has not
   moved on, focus lands in the composer.

## Tests

- `tests/test_fix33_chatui.py` (6 pins) + fix32/31/30/29/28/
  27/26 chat, fix13 chatbox/tabs/welcome, sidebar cleanup,
  tabs refine: **100 passed** isolated
  (`run_isolated_tests.py --cached-embeddings --scratch-dir
  /dev/shm/s33a`).
- Probe after-run: every state above verified live at 1440x900
  and 390x844, composer 788x100 / 374x134, overflow 0, no page
  errors.

## Honest remaining

- Composer is still two-row, busier than ChatGPT's single row;
  mic still behind More; cold local first reply unchanged.
- Empty state is bottom-anchored: at 1440x900 the greeting
  group sits low with ~380px of quiet paper above it (welcome
  788x387 at y383, composer y790) rather than greeting+composer
  centred as one group. Moving it would make the composer jump
  on first send; left deliberate, not claimed premium-perfect.
- Collapsed desktop sidebar is fully gone (no icon rail; only
  the toggle beside the Chat tab). New chat/search/profile need
  reopening or shortcuts.
- Message More is a 19-item scrolling list with almost no
  icons, unlike the iconed profile/composer menus.
- Sources panel is a 788x331 wall of explanation with three
  "Loading…" lines; chat-history filters dialog is 540x743 of
  developer fields (Model ID, Source URL or ID, UTC dates).
- Owner's laptop/phone retest is the real proof; not claimed
  perfect.
