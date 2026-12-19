# FIX21-CHAT — chat box / composer premium perfection (round 21 worker)

Base `5efb76b0` (729/4/0), branch `fix21-chat`, worktree
`~/workspace/sangam-fix21-chat`. Phases stopped, no new features,
no push/ZIP. Reference: `docs/planning/fix13/REFERENCE-SPECS.md`
(one edge, menus anchored and scrolling inside themselves, 2–3
control groups, Send alone in the corner, quiet states) +
`DESIGN.md` (paper/chalk, plain language first).

Probe: `tests/e2e/probe_fix21_chat.py` — real backend + Chromium,
empty/focused/typed/multiline (3 and 12 lines)/attach/More +
Mode/Tools/Tune/model/Format/sources/slash/file-chip/generating/
messages/dark at 1440/1024/768/641/390; internal screenshots only,
no page errors at any width. Owner guards: phone 390 composer
**374x134 before and after**, overflow 0 everywhere; desktop
composer 788x100 at 1440, speed untouched (CSS + one Back row).

## Defect groups fixed (6, measured before → after at 1440px)

1. **Composer off the message grid.** Box x462–1250 vs
   message/welcome/compare edge x461–1249; at 1024px the box was
   704 wide against the 702 content edge. The wrap's scrollbar
   compensation shifts 1px and the box caps 2px inside the wrap
   (≥901px): **461–1249 at 1440, 296–998 at 1024**, exactly the
   message edge; 768/641 already exact and unchanged.
2. **Mode/Tools/Tune expanded inside More like an accordion.**
   Opening one jumped the menu 393→520px tall (top 389→262),
   pushed the other rows out of view, clipped the last options
   mid-row with no fade, and drew a card inside a card. They now
   drill in as a sheet over the menu (306x391 inside the unchanged
   320x393 menu), scrolling inside itself with a bottom fade
   (Mode/Tune), a sticky Back row (new, `popovers.js`; Escape
   already returned) and no inner border/shadow. Verified at
   1440 and 768. Phones keep the in-flow expansion, Back hidden.
3. **Sheet rows in browser-default type.** Options were 13.33px
   beside the menu's 14px rows, Tune selects 12px/31px, the Tools
   search-depth fieldset a square UA border. One chosen type now:
   14px row names, 12px descriptions, 13px/34px selects, tokened
   fieldset.
4. **Menus wider than the reference.** Model menu 380→**360px**
   (status dot given a deliberate inset, group labels tighter);
   slash menu 560→**440px** with descriptions ellipsising instead
   of stretching it.
5. **Format bar was a 45px band** growing the box 100→145px.
   Slim strip now: 37px bar, 32px keys on fine pointers (44px
   coarse floor kept), composer 137px with Format open.
6. **Focus double frame + jitter.** AA border + 3px ring + shadow
   read as two frames; ring is 2px at lower alpha (border stays).
   Token estimate uses tabular digits; attachment-chip name takes
   chosen type in a full-height lane (was 13.33px, 16px tall).

First-load **449,616 B gz** (baseline pin 448,434; +1,182, under
the 450,000 target and 455,000 budget — seam re-pins the exact
figure in `test_fix20_speed.py`).

## Tests

- `tests/test_fix21_chat.py` (5 pins) + neighbours fix20/19/18/
  17/15/13 UI/chatbox and fix11/12 chatbox, isolated
  (`--cached-embeddings`; /dev/shm was full from parallel workers,
  so the scratch dir was /tmp/sangam-fix21-chat-scratch):
  **66 passed**. First-load pin test left for the seam re-pin.
- Probe after-runs (1440/1024/768/390): composer on the message
  edge at every desktop width, drill-in sheets 306x391 with Back
  row, model 360px, slash 440px, Format bar 37px, phone 374x134;
  no page errors.

## Honest remaining

- Composer stays two-row with model/attach/sources/More/Format
  breadth (Sangam's deliberate choice, Claude-class two rows, not
  ChatGPT's single row); follow-up chips and the Format bar still
  grow the box in flow (seam decisions); sources panel keeps its
  explanatory hint text (content call, as in fix18–20) at
  786x300; cold local first reply still seconds-scale. Not
  claimed perfect; owner's laptop retest after a push he
  instructs is the real proof.
- Mode sheet scrolls (10 modes + Plan first cannot fit 391px);
  the bottom fade and sticky Back say so. At 768px the message
  send in the probe stayed queued behind the file upload, so the
  768 message geometry is from the 1440 run.
- The 4 Partials (SG-0095, SG-0184, SG-0189, SG-0676) stay
  Partial; wake word not shipped/faked.
