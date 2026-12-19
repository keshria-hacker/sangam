# FIX47-A — chat/output/customization premium UI (fix round 47)

Base `f9cb3a04`, branch `fix47-a`, worktree `~/workspace/sangam-fix47-a`.
No redesign, no new features/settings, no push/ZIP. Paper+chalk identity,
transparent assistant output, composer geometry held. Probe:
`tests/e2e/probe_fix47_a.py` (real backend + Chromium, rich reply +
Design your Sangam at 1440/390/320, coarse touch on phones).

## Defects fixed (3 groups, measured before → after)

1. **Segmented controls wrapped into a giant oval blob on phones.**
   `.sg-segmented` used `border-radius:var(--radius-pill)` (999px) with
   `flex-wrap:wrap`, so Design groups with 4–5 options (Mode, Line
   spacing) at 390px became a huge oval with "OLED"/"Extra" orphaned
   in empty space — exactly the AI-slop look the owner rejects.
   Now `border-radius:var(--radius-lg)` (20px): identical pill curve on
   one row (desktop segmented 356×46, radius 20px, unchanged height),
   a deliberate rounded panel when wrapped. Phone design controls stack
   label-above-grid and segments fill evenly (`flex:1 1 28%`): Mode is
   now 320×96 with segments 103×44 / 156×44 in two even rows, all
   coarse targets 44px. Applies to every `.sg-segmented` surface.
2. **Phone composer truncated the model name to "Mock (sm…".** The model
   button spent ~38px on padding/gaps/status dot at 390px; visible name
   was 72px of 107px. More/Format words are deliberate (FIX3-WB), so
   the button itself tightened ≤560px (padding/gap, status dot dropped
   — state stays in dropdown/title, chevron kept): name 72px → 87px,
   "Mock (smok…". Composer held 374×102 phone / 788×100 desktop,
   overflow 0 at 1440/390/320. Format/More also gained explicit
   `aria-label`s ("Format message" / "More message options", both
   composer instances) so the name never depends on the visible word.
3. **Auto chat titles were raw markdown.** First-message titles were
   `content.slice(0, 60)`, so the sidebar showed
   "## Plan Text with `inlin…"`. Plain-title cleaning at both creation
   paths (JS `plainChatTitle` in chat.js + backend `plain_chat_title`
   in chat_stream_routes.py, mirrored rules: headings/quotes/lists/
   links/images/code fences/inline marks/table pipes stripped,
   whitespace collapsed, 60-char cap, "New chat" fallback). Probe title
   now "Plan Text with inline code() and a link plus…". User renames
   untouched; existing titles unchanged.

## Verified held / not defects

- Assistant output transparent: `.msg.assistant`/`.msg-body` computed
  `rgba(0,0,0,0)`, 0px border, no shadow, all widths. No white/black box.
- Overflow 0, no unnamed buttons, no small coarse targets (msg actions
  44×44 phone; desktop 32px hover actions reveal on hover/focus-within,
  deliberate), inputs labelled, 16px phone input font (no iOS zoom).
- Probe flagged `.settings-hint` at 2.76:1 — artifact: the probe's
  background walk hit a translucent scrim ancestor. Token check:
  `--text-tertiary #5C5344` on paper `#F3EDE0` is ~6.5:1 (AA). Not changed.

## Tests

`tests/test_fix47_a.py` (5). Isolated run (scratch on /tmp; /dev/shm was
full from parallel batches): fix47_a + fix46_l_customization +
fix46_a_chat **17 passed**. JS `node --check` clean.

## Honest remaining

- Very long model names still ellipsize on phones (deliberate Q2 rule);
  87px now vs 72px, full name in dropdown/title.
- Desktop msg-action buttons remain 32px hover-revealed (coarse 44px);
  kept as the reference-standard density, not claimed perfect.
- Owner's laptop/phone retest is the real proof; no zero-defect claim.
