# FIX30-A — chat/composer premium placement

Base `cdb3ad0f`, branch `fix30-a`, worktree
`~/workspace/sangam-fix30-a`. Phases stopped, no new features,
no push/ZIP. Reference: `docs/planning/fix13/REFERENCE-SPECS.md`
(every control in its deliberate place, states never move other
controls) + `DESIGN.md`.

Probes: `tests/e2e/probe_fix30_chat.py` (width sweep 1920-420,
long-token message, rich content, attachments, paste),
`probe_fix30b_chat.py` (send states, overflow hunt, follow strip,
scroll button, chip upload/remove), `probe_fix30c_chat.py`
(phones 430/412/390/360, chip focus during upload, short window)
before, `probe_fix30d_chat.py` after — real backend + Chromium,
internal screenshots only, no page errors, overflow 0. Owner
guards: phone 390 composer **374x134 before and after**; desktop
composer 788x100 at 1440. Clean as measured (no change): send
empty/spaces/typed states, follow-up strip scroll+fade bounded
to the composer, scroll-to-latest focus returns to the composer,
failed uploads toast and remove their chip, remove-chip focus
lands on the next remove, code/table horizontal scroll inside
the column, autogrow cap.

## Defect groups fixed (5, measured before → after)

1. **Assistant replies clipped long unbroken tokens.** A reply
   containing a 180-char token measured scrollWidth 1620 in the
   788px message column (headings, inline code, links, bold the
   same); the tail was clipped unreadable. The user bubble wraps
   via `.msg-content`; `.assistant-response` now has
   `overflow-wrap:break-word` — after: 788/788.
2. **Format sat right of Send at 401-480px.** Large phones
   (412/430px coarse) and narrow windows (420-480px fine) fit one
   control row, so Format (order 6) landed after Send (order 5)
   and Send left its corner. The 481px+ ending order (Format,
   meta, Send) now covers 401-480px; <=400px phone layout
   untouched (Format keeps its own row at 390px).
3. **Mismatched smallest controls at 401-640px fine pointer.**
   Split-screen/zoomed desktop got model/attach/sources/More
   32px, Format 28px, Send 34px, tops off by 1-3px, while 641px+
   is one aligned 36px row and coarse pointers get 44px. Now one
   aligned 36px row (composer 92→94px tall there); coarse
   pointers untouched.
4. **Chip focus dropped to `<body>` on upload state change.**
   Every upload transition re-renders the file chips, destroying
   the focused chip button (measured: Remove focused during
   upload, focus gone when it finished). `renderFileChips` now
   restores focus to the same chip/button after rebuild, or to
   the message box if that chip vanished (failed upload).
5. **File-chip strip ignored arrows.** ArrowRight/Left/Home/End
   now walk the visible chip buttons with wrap, like message
   actions and follow-up chips (FIX29-A); Tab order unchanged.

First-load budget: initial version measured 455,126 gz against
the 455,000 pin; comments trimmed until the pin passed again.

## Honest remaining

- Composer is still two-row (textarea over controls), busier
  than ChatGPT's single row; cold local first reply unchanged.
- Short windows (1440x500) with chips + follow-ups + 12 lines
  leave ~98px of conversation; textarea cap is 40dvh already.
- Message time reveals on hover by expanding from max-width 0,
  shifting the meta line (deliberate earlier choice, kept).
- Transcribe chip button focus restores to that chip's Remove
  (its classes carry no `file-chip-*` name).
- Owner's laptop/phone retest is the real proof; not claimed
  perfect.
