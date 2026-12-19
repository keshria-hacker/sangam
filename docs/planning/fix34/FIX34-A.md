# FIX34-A — chat/composer premium: leaving, stopping, queueing

Base `7519dd45`, branch `fix34-a`, worktree
`~/workspace/sangam-fix34-a`. Phases stopped, no new features,
no push/ZIP. Reference: Claude/ChatGPT composer states (Stop
means stop; a queued follow-up is a visible, tappable choice;
leaving never silently eats a reply) + `DESIGN.md`.

Probes: `tests/e2e/probe_fix34_chat.py` + `34b` + `34c` + `34d`
before, `probe_fix34e_chat.py` after — real backend + Chromium,
stream slowed by a fetch-delay wrapper, internal screenshots
only, no page errors, overflow 0. Owner guards: desktop
composer **788x100 before and after**, phone 390 composer
**374x134 before and after**. Clean as measured (no change):
whitespace-only Enter, slash/@ menus + Escape, More→Mode
Escape layering, model menu arrows/search/Escape, Sources
Escape, chip remove focus (keyboard + mouse), duplicate/
unsupported attach toasts, edit Escape focus, message More
arrows/End/Escape, copy toast + focus, scroll-to-latest focus,
draft restored on reopen, token counter (no control shift),
multiline cap 200px/composer 264px, attachment-only send,
Find/Instructions/Branches dialog focus + Escape, phone
More/model menus.

## Defect groups fixed (4, measured before -> after)

1. **Leaving mid-reply silently lost the conversation.** New
   chat during a first reply aborted it with no word: no
   sidebar row (the chat is only created when the first reply
   lands), no reply after waiting, and the sent prompt
   resurfaced as a draft in the new chat; a second send then
   merged both prompts into one bubble. Opening another chat
   did the same (`beginChatHistoryLoad` aborts), as did
   deleting the streaming chat and branch-dialog rows. Now
   leaving is refused plainly — "Wait for this reply to
   finish… Press Stop first if you want to leave" — the reply,
   search filter, focus and phone drawer stay untouched, the
   same pattern Temporary/Regenerate already used. After:
   New chat and open-other both refused with the stream
   running (stop button still up, 2 messages intact).
2. **Stop sent the queue.** With follow-ups queued, pressing
   Stop (or Escape) unwound the reply and the queue drained
   instantly — a new generation started that the user had just
   cancelled (Connecting 1s→5s after Escape). Stop now returns
   queued words to the message box (merged under any draft,
   snapshot saved, no focus steal for voice interrupts).
   After: stopped with 2 queued → box holds both, queue gone,
   4s later still nothing sent; manual Enter sends them once.
3. **No tappable way to queue a follow-up.** While streaming,
   Send vanished and only Stop remained: queueing needed
   Enter on desktop and Shift+Enter on phone (where Enter is
   a new line). Once words exist, Send now sits beside Stop
   as "Queue message — sends after this reply"; clicking/
   tapping queues, focus returns to the box. Desktop: send
   x1158 beside stop x1200, model/attach/sources/More/Format
   unmoved, composer 788x100. Phone: model pill shrinks
   160→112px, stop keeps its corner (x327, 44px), composer
   374x134 held.
4. **Attachment preview dropped focus.** Opening a chip
   preview while its upload was still running, then Escape
   after the upload finished, landed focus in the composer:
   the chip rebuild had disconnected the trigger and the
   replacement lookup was transcript-editing-only. After:
   Escape returns to "Preview <file>" on the rebuilt chip.

## Tests

- `tests/test_fix34_chatui.py` (5 pins) + neighbouring chat/
  composer/sidebar suites isolated (see commit message).
- Probe after-run: every state above verified live at
  1440x900 and 390x844, composer 788x100 / 374x134,
  overflow 0, no page errors.

## Honest remaining

- Leaving is refused, not backgrounded: a reply cannot keep
  generating in a chat you have left (ChatGPT-style). Stop
  first is the deliberate, lossless choice for now.
- A stopped first turn still leaves the user message with no
  assistant trace and no Regenerate on that turn; resending
  the put-back words is the path.
- Instant-command exchanges remain local-only by design
  (documented in code): they vanish on reload/reopen and a
  later model turn does not see them.
- Tiny-file uploads still show "Uploading…" for ~3–4s
  (backend extraction path; not this worker's surface).
- Composer still two-row, mic behind More when no STT engine
  is installed, cold local first reply unchanged.
- Owner's laptop/phone retest is the real proof; not claimed
  perfect.
