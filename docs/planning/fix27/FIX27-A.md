# FIX27-A — chat/composer premium placement

Base `e18e511b` (729/4/0), branch `fix27-a`, worktree
`~/workspace/sangam-fix27-a`. Phases stopped, no new features,
no push/ZIP. Reference: `docs/planning/fix13/REFERENCE-SPECS.md`
(menus close like menus, states never move other controls, plain
words) + `DESIGN.md` (paper/chalk, plain language first).

Probes: `tests/e2e/probe_fix27_chat.py` (whitespace, 120k paste,
slash/@ no-results, rich echo, copy, scroll button, draft across
chats/reload, drag/paste/attach, voice, resize-with-menu,
1280x480 menus, 641/768/900, phone), `probe_fix27b_chat.py`
(closed-menu tabbability, tab sequence, focus-within, message
menus, regenerate, edit, drag, draft reload, chips, sidebar
collapse), `probe_fix27c_chat.py` (exact candidate numbers)
before, `probe_fix27d_chat.py` after — real backend + Chromium,
internal screenshots only, no page errors, overflow 0. Owner
guards: phone 390 composer **374x134 before and after**;
desktop composer 788x100 at 1440. Clean as measured (no
change): one composer/message edge, send alone in the corner,
120k paste capped (composer 264px, token pill 130px, Send
unmoved), draft per chat + restored after reload on reopen,
closed menus untabbable, focus-within reveals message actions,
copy toast, duplicate/unsupported attach toasts, short-viewport
menus capped (model y2 360px, More 336px, slash 440x300,
sources 221px at 1280x480), resize-with-menu re-anchors,
tablet 641/768/900 one row, sidebar collapse keeps the grid,
table/code render in the column (786px).

## Defect groups fixed (7, measured before → after at 1440px)

1. **Slash/@/emoji no-results sent the raw token.** `/zzzzqq`,
   `@zzzzqq`, `:zzzzqq` closed their menus silently (the `$`
   menu already showed a hint row) and the next Enter sent the
   token as a message. Now a disabled hint row ("No matching
   command/model/emoji — Esc closes, Enter then sends your
   message as written", 440x87/91px): Enter is swallowed while
   it shows, Esc closes, then Enter sends as written.
2. **Whitespace read "~1 token".** Three spaces showed a 89px
   token pill beside a Send saying "type something first". A
   whitespace-only draft now estimates 0 and the pill hides
   (attachment text still counts).
3. **A missed file drop left Sangam.** Only the composer box
   prevented dragover/drop (`defaultPrevented=false` on body
   and #chatScroll), so dropping a file on the messages opened
   it in the browser. The window is now guarded; a drop
   anywhere on the chat surface attaches (chip 212x67), other
   surfaces keep their own drop zones, composer drops are not
   double-attached, and the composer highlight tracks the drag.
4. **Message edit was a fixed 80px slot.** A 20-line edit
   (scrollH 440px) edited through a 3-line window. The box now
   grows with the text like the composer: 1 line 80px, 6 lines
   146px, 20 lines capped 220px, still in the 558px bubble lane.
5. **Message More menu slid behind the composer.** Placement
   was bounded by the viewport, not the composer top: user menu
   bottom 753px vs composer top 748px (worse when the trigger
   sat lower — last rows covered). Now bounded by the composer
   top, flips up when below is too small, height capped to the
   side it opens on: user menu 280x252 fully visible above its
   trigger (bottom 512px), assistant menu 280x360 unchanged.
6. **Menu fade masked the last row.** The bottom fade was
   unconditional: it faded "Save as prompt" in a user menu that
   fit whole (scroll 250/250), "Thumbs down" with the assistant
   menu scrolled to its end, and the `$` hint row. The fade
   now shows only while more sits below (JS `menu-more-below`
   on slash/trigger/message menus, updated on open/scroll).
7. **Focus fell to `<body>`.** Scroll-to-latest hid the focused
   jump button and Regenerate replaced the reply node; both
   dropped keyboard focus. Both now land in the composer
   (Regenerate only after every refusal has passed, so a
   refused regenerate never moves focus).

CSS change is the fade class only (geometry-neutral on phones;
phone slash hint 372x103 inside the column); JS fixes are
geometry-neutral on phones.

## Tests

- `tests/test_fix27_chat.py` (10 pins) + fix26 chat, fix25/24/
  23/22 UI, fix21 chat/UI, fix20/19/18/17 UI, fix19 content,
  fix13 chatbox, fix6 chat: **129 passed** isolated
  (`run_isolated_tests.py --cached-embeddings`; scratch on
  `/tmp/sangam-fix27a` because `/dev/shm` was 88% full from
  parallel workers and the embeddings archive would not fit —
  same isolation). First-load 454,530 B gz (budget 455,000;
  merged FIX26 seam pin 453,623 — seam must watch the sum).
  `test_fix13_chat.py` telling/instant-reminder failures (2)
  reproduce on the untouched base — backend territory, not
  this branch.
- Probe after-run: whitespace pill hidden, typed pill back;
  three hint rows with Enter swallowed and Esc closing; drag
  prevented on body/chat/composer, body drop attaches nothing,
  chat-surface drop attaches; edit 80/146/220px; user menu
  fully above composer, assistant fade on at top and off at
  bottom; scroll-to-latest and Regenerate focus in composer;
  phone composer 374x134, no page errors.

## Honest remaining

- Composer stays two-row with model/attach/sources/More/Format
  breadth (Sangam's deliberate choice, Claude-class two rows,
  not ChatGPT's single row); follow-up chips still grow the
  box in flow when they land; sources panel keeps its
  explanatory text; cold local first reply still seconds-scale.
  Not claimed perfect; owner's laptop retest after a push he
  instructs is the real proof.
- Assistant More menu is 19 rows scrolling in 360px (Sangam's
  breadth); placement/fade fixed, item count untouched.
- Model-list and Mode/Tune popover fades are still
  unconditional (same pattern, not measured this round).
- The 4 Partials (SG-0095, SG-0184, SG-0189, SG-0676) stay
  Partial; wake word not shipped/faked.
