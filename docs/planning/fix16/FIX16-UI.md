# FIX16-UI — desktop premium placement, nothing random

Branch `fix16-ui` from `3f3d8060` (FIX15 seam; phases STOPPED, no
push/ZIP, no new features). Scope: desktop chat box/UI premium like
Claude/ChatGPT (reference patterns in
`docs/planning/fix13/REFERENCE-SPECS.md` — one shared edge, menus
anchored to their trigger, quiet message chrome, one control
rhythm), paper+chalk identity kept. Mobile (owner: okay) and speed
protected. Counts unchanged **729/4/0**. RESUME/CODEX heads are the
coordinator's — not edited.

## Audit method

`tests/e2e/probe_fix16_ui.py` (real backend + Chromium, internal
shots only): empty chat + seeded mock conversation (message list,
actions, meta), composer More/model/sources/attach menus, command
palette (Ctrl+P) and search-everything (Ctrl+Shift+F), sidebar
history, and the 20 tool surfaces fix15 did not open (agents, code,
activity, artifacts, calendar, email, night, image, voice, design,
media, data, diagrams, knowledge files/research/projects, library
skills/templates/reference, security) at 1440/1024, phone 390 as
the protected guard. Per surface: sibling-row variance, overlaps,
clipped/small controls, tiny text, AA contrast, font/height/radius
histograms, content left edges.

Clean before and after: overflow 0, no page errors (one sandboxed
iframe localStorage notice from a preview frame, pre-existing), no
AA contrast failures, phone composer identical 374x134.

## Defect groups fixed (7)

1. **Content left edge jumped between subtabs** (headline). At
   1440px the panel edge was 315px (Calendar/Email/Security),
   320px (Knowledge), 335px (Create/Voice/Media/Data/Library),
   355px (Agents) — page containers padded 20px inside the tool
   body's own 20px, the agent hub centred a second 1000px measure
   inside the shared 1080px one, Knowledge ran its own 1200px
   measure. Switching tabs visibly shifted the whole page sideways:
   four grids, the opposite of the reference one-edge rule. Now
   every measured surface sits on the one 315px edge / 1080px
   measure at 1440 (300px at 1024). Desktop/tablet only (≥641px);
   phone geometry untouched.
2. **Browser-default field type outside provider fields.** Fix15
   chose 13px for `.provider-key-input` only; Calendar alone still
   had 48 controls at 13.3333px beside 13px buttons, Email 4,
   Design 3, Security 2, Code 1, Artifacts 1. A zero-specificity
   `:where()` rule gives every tool-body input/select/textarea/
   button the 13px control size while deliberate class sizes
   (editor title, prompt boxes) still win; coarse pointers keep
   the 16px no-zoom size.
3. **Plain buttons 34px beside 40px fields.** `.btn`/
   `.btn-secondary`/`.btn-primary` had no height floor: Artifacts
   Refresh/Delete and Security Enable/Disable (x11) + Create
   security run rendered 34px in 40px rows. One 40px row height in
   tool surfaces, 44px coarse, `:where()` so deliberate toolbar
   sizes keep theirs.
4. **Hints overlapped the control above.** `.settings-hint`'s -6px
   top margin (tucks it under a heading) made standalone hints
   overlap the previous control by 6px — Security "No allowlist
   targets yet" under Add target, Media field labels under their
   inputs (probe overlap 79x6). Inside tool tabs hints keep their
   own lane; probe overlaps now zero on every surface.
5. **Fields mid-sentence.** Media "Which media? Paste its ID …
   to join them [input]" and Email "Search drafts [input]" (with
   truncated placeholder) ran the field inline in the label text.
   Label above, field on the panel edge at a readable 28rem width,
   like every other field.
6. **More menu detached from its trigger.** It opened against the
   chat box's right edge (menu x917 at 1440) while the More button
   sat at x~753 — ~290px from the control it belongs to; reference
   menus anchor to their button. On desktop the menu's left edge
   now sits on the trigger (x743), clamped inside the box; resize
   re-anchors; phones keep the right-edge two-column sheet exactly.
7. **Chat chrome quieting.** Palette empty-search list left a 12px
   blank band above an 11px hint (band gone, hint 12px); assistant
   response time floated alone at the far right edge away from the
   author (now grouped beside the author, 12px like the time); the
   chat tools row ran 32px/12px under 36px tabs (now 36px/13px);
   suggestion cards get a chosen 1.45 line-height.

## Measured before → after (1440px unless noted)

| Check | Before | After |
|---|---|---|
| Panel left edge by subtab | 315 / 320 / 335 / 355px | 315px everywhere (300 at 1024) |
| Calendar 13.3333px controls | 48 of 138 | 0 (85x13px, rest deliberate) |
| Email/Design/Security default type | 4 / 3 / 2 | 0 / 0 / 0 |
| Artifacts + Security button height | 34px beside 40px fields | 40px |
| Control overlaps (all surfaces) | Media 79x6, Security hint | 0 |
| More menu vs trigger | menu x917, trigger x~753 | menu x743 = trigger edge |
| Palette empty list / hint | 12px blank band, 11px hint | no band, 12px hint |
| Response time position | far right edge, 11px | beside author, 12px |
| Chat tools row | 32px, 12px | 36px, 13px |
| Phone 390 composer | 374x134 | identical 374x134 |
| Overflow / page errors / AA | 0 / 0 / pass | 0 / 0 / pass |
| First-load source | 452,471 B gz (FIX15 pin) | 453,080 B gz (budget 455,000) |

Tool-surface CSS lives in the async `surfaces.css`, so the
first-load cost is only the small chat-chrome block + menu anchor.

## Verification

- Probe before/after (above), exit 0; screenshots internal only.
- `tests/test_fix16_ui.py` (8 pins incl. first-load budget) +
  FIX15 ui/chatbox + FIX14 ui + FIX13 chatbox/uitabs/uimedia/
  uidocs/uiauto/uiwelcome/uiset + FIX11/10/9 ui: **107 passed**
  isolated (`--cached-embeddings --scratch-dir
  /dev/shm/sangam-fix16-ui`). Two FIX13-chat telling tests fail at
  this hour on quiet-hours wording (03:38 IST) — pre-existing
  time-of-day behaviour, untouched by this batch.
- `node --check` on edited chat.js.

## Honest remaining

- Composer is still two-row and busier than ChatGPT's single row
  (model + attach + sources + More + Format); that breadth is
  Sangam's recorded choice, not silently redesigned here.
- Assistant name/time line and user avatar remain (owner
  settings), quieter not removed; message actions stay 32px
  labelled buttons (reference icon rows are quieter still).
- Email reader pane is a thin strip beside a tall empty list and
  Artifacts search leaves a wide void — layout choices left for a
  dedicated surface pass, not papered over with spacing.
- Suggestion-card grid (620px) is narrower than the composer
  (788px) by design (compact chips); greeting/cards/composer do
  not share one edge.
- Owner laptop/phone retest is the real proof; nothing claimed
  fixed on his devices until he retests after a push he instructs.
  No zero-defect claim.
