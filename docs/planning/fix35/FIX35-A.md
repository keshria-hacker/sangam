# FIX35-A — chat/composer premium: send-start, focus, queue

Base `8c328da2`, branch `fix35-a`, worktree
`~/workspace/sangam-fix35-a`. Phases stopped, no new features,
no push/ZIP. Reference: Claude/ChatGPT composer states (Enter
registers instantly; typed words are never glued or lost; focus
never falls to the page; queued follow-ups stay a quiet strip)
+ `DESIGN.md`.

Probes: `tests/e2e/probe_fix35_chat.py` + `35b` + `35c` before,
`probe_fix35d_chat.py` after — real backend + Chromium, stream
slowed by a fetch-delay wrapper, lazy chunk slowed by route
delay, internal screenshots only, no page errors, overflow 0.
Owner guards: desktop composer **788x100 before and after**,
phone 390 composer **374x134 before and after**. Clean as
measured (no change): Tab order matches visual order
(model/attach/sources/More/Format/Send), slash no-match state,
model no-match + Escape focus, More keyboard arrows/Tab/Escape,
draft per chat (text + attachment chip) across switches,
attach-while-generating refusal keeps words+chip, queue Put
back focus, edit Escape focus, regenerate focus, resize
1440->390 with More open, 720px composer 680x100, phone
tap-outside closes More/model.

## Defect groups fixed (4, measured before -> after)

1. **Typing during send-start glued onto the prompt.** With the
   lazy instant-command chunk delayed 2.2s (cold-laptop first
   send), Enter showed no bubble, no Stop, idle Send for ~1.6s;
   words typed then merged into one bubble ("slow start
   question plus typed more"), and other orderings silently
   cancelled the send when the box no longer matched the draft.
   Now appended words are the next draft: the original sends
   once, the suffix stays in the box (verified sent separately
   after), editing the sent words still cancels via the existing
   checks, upload-wait/routing accept appends, and Send says
   "Sending…" with the composer `aria-busy` during send-start.
2. **Retry and Edit-Save dropped focus to `<body>`.** Stream
   failure -> Retry (keyboard) hid/disabled the focused button;
   focus stayed on body through the reply. Edit-Save disabled
   the focused Save for the whole branch/reply (and its later
   focus used the pinned global `#messageInput`, wrong in a
   workspace tab). Both now hand focus to this chat's composer
   first (Retry fine-pointer only, no phone keyboard summon).
   After: activeElement `messageInput` at every sampled point.
3. **Queue strip grew the composer without bound.** Cap is 10
   follow-ups; phone composer was 374x252 with only 2 queued
   (5 would be ~424px, 10 past half the screen). Queue list now
   caps at ~3 rows (168px desktop / 196px coarse) and scrolls
   with overscroll containment. After: 5 queued phone composer
   374x330, queue 196px visible / 292px scroll height, controls
   unmoved; 1-2 queued unchanged.
4. **Queue button promised what it refused.** Generating + chip
   attached + words: Send read "Queue message — sends after
   this reply", click/Enter only toasted "Wait for this reply
   to send attachments". The button now names that wait when a
   chip or project source is attached; text-only queueing keeps
   the Queue promise.

## Tests

- `tests/test_fix35_chatui.py` (5 pins); FIX29 edit-focus pin
  updated to the scoped hand-off. Neighbouring chat/composer
  suites isolated: 67 passed (fix26-35 chat/chatui). Wider run
  157 passed / 4 failed — 3 pre-existing at base `8c328da2`
  (fix12 narrow-composer pin, 2x fix13 telling), verified on
  clean HEAD, not this worker's; the 4th was the FIX29 pin.
- Probe after-run: every state above verified live at
  1440x900 and 390x844, composer 788x100 / 374x134, overflow 0,
  no page errors. Changed-file gzip delta ~+1,011 B.

## Honest remaining

- Send-start still waits on lazy chunks/routing before the
  bubble appears; it now says Sending… and isolates typing,
  but instant bubble-on-Enter is a bigger reorder.
- Stopped turns are still local-recovery only (backend saves
  user+assistant together after a reply): a stopped turn
  reappears on reopen, but editing a later message reloads
  from saved history and the stopped prompt vanishes from the
  transcript. Deliberate orphan avoidance; not changed here.
- Queue drain still waits while a new draft sits in the box
  (never clobbers it) with no extra explanation beyond the
  visible queue strip.
- Composer still two-row, mic behind More when no STT engine
  is installed, cold local first reply unchanged.
- Owner's laptop/phone retest is the real proof; not claimed
  perfect.
