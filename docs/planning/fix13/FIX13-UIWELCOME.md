# FIX13-UIWELCOME — welcome / login / account perfection

Owner order (2026-12-18 night): every button/box/control in its
perfect deliberate place, nothing random; premium feel like
Claude/ChatGPT; references actually studied with measured specs,
rebuilt to that standard in Sangam's identity (paper + chalk kept),
before/after measurements. No new features, no push, mobile
protected.

## Reference standard studied (no branding copied)

- Claude sign-in: split composition — headline + supporting line one
  side, tall image pane as the visual anchor; warm paper family in
  the workspace; spacing 16/24/32 dominant; radii 16 shell / 8
  controls; serif-scale headline carries the emotion, sans controls.
- ChatGPT auth: one centred card, flat surfaces, barely-there
  shadow, spacing 4/8/12/16/20/24, radii 8/10/16, one primary
  action, secondary routes visibly secondary, loading reuses the
  submit area, context kept above the keyboard on phones.
- Sangam translation: chalk Krishna pane = the anchor (locked),
  Namaste headline at hero size, marigold primary, paper ground,
  6/8/12/16/20/24 rhythm on the existing 2px token grid, controls
  radius 10, card radius 20 with the softer shadow-2.

## Measured before (probe_fix13_uiwelcome.py, real backend+Chromium)

Widths 1440/1280/1024/800/640, phones 390/360/320, returning,
greeting-off, Urdu RTL, Hindi, mismatch/weak/wrong-password,
forgot→token→reset, account popup. Overflow 0 everywhere; CLS
first-open 0.009–0.057. Defects:

1. Card width jumped 980 (welcome) → 460 (sign-in) → 420
   (forgot/reset); content edge moved 443→463px between steps.
2. Label→input gap 16px = input→next-label 16px: labels floated
   between fields. Confirm field used a third rhythm (6px).
3. Type flattened: shloka Devanagari, ॐ and kicker all rendered
   13px (`.auth-card p` specificity beat their own rules); submit
   text at browser-default 13.33px; Begin 44px despite its 52px
   rule (later min-height won); greeting "Namaste · Hello" said
   the same thing twice in English.
4. Placement random: back link 8px left of the content edge on
   sign-in, centred and 18px tall on forgot/reset; Forgot centred,
   session note left, pair centred; logo alone in a 54px box, then
   kicker, then title — ~180px of header before the first field;
   sign-in card 631px tall, register 705px.
5. Token row: Copy 74×33 beside Continue 183×44, 2px y-offset,
   74px dead space at the right edge; focus fell to `<body>` when
   the token appeared (focused submit hid itself).
6. Account popup rows 31px tall / 12px text; popup left edge from
   a centre-minus-130 formula, right edges misaligned with the
   profile row (242 vs 270), no right-side viewport clamp.
7. Tab escaped the `aria-modal` dialog to `<body>`
   (Begin → BODY → Language), despite the inert shell.
8. Errors: sign-in submit showed raw server detail ("Failed to
   fetch", bare status text, `[object Object]` for validation
   arrays, parser message for non-JSON 502); weak-password and
   wrong-password errors focused Username, not Password;
   `aria-describedby` replaced the password-rules description.
9. TOTP field `inputmode="numeric"` blocked recovery-code letters
   on phone keyboards; usernames auto-capitalised/corrected;
   language select named twice (label + aria-label).
10. Loading stacked two brand marks (chalk spinner + logo).

## Rebuild

- One card: sign-in/forgot/reset/plain/pair all 440px, padding 32,
  radius 20, shadow-2. Header row on every step: back at the start
  edge, 40px logo at the end edge, same 44px row. Duplicate kicker
  removed; description one plain line.
- Field groups: label 13px/600, 6px above its 48px input
  (radius 10, 15px text); 20px between fields, 24px to the 48px
  primary (15px/600). Footer stack centred under the primary:
  Forgot / pair / session note, one rhythm. Errors and success
  are calm tinted surfaces, not loose red text.
- Welcome: artwork pane + greeting pane on one grid (gap 40);
  frame mat 12px, radius 14, soft shadow; caption 12px; shloka
  Devanagari 20px, transliteration 12px, meaning 13px; ॐ 20px;
  Namaste 32px; tagline 15px/1.6; language label above a
  full-width 48px select sharing Begin's edges; Begin 48px;
  hint centred under Begin. English no longer greets twice.
- Token actions one row, both 48px, ending at the content edge;
  focus moves to Continue. Account popup 248px, rows 40px
  (44px coarse pointers) / 13px, aligned to the profile row's
  start edge and clamped both sides.
- Tab cycles inside the auth overlay; plain auth errors (authored
  4xx wins, 5xx/network plain, safe JSON); error focus lands on
  the field that must change; describedby keeps the rules;
  aria-busy on submit; TOTP/username input semantics fixed;
  loading keeps one chalk mark.
- Phone (protected): same stack and edges, language stays one
  row so Begin stays in the first viewport at 320×640.

## Measured after (same probe, exit 0, 0 page errors)

- Card 440px on sign-in/forgot/reset/plain; content edge x=453 at
  1280 on every step. Sign-in card 631→526px tall, register
  705→617px, welcome 547→520px. Description one line.
- Rhythm everywhere: header row 44px, title 24/30, description
  14px, label 13px → 6px → input 48px/15px/radius 10, 20px
  between fields, 24px to primary 48px/15px/600, footer gaps
  8/4px centred. Welcome: Namaste 32px, ॐ/shloka 20px, tagline
  15/24, language label → 6px → select 48px sharing Begin's
  edges (x=677, right=1089 at 1280), Begin 48px, hint 10px below.
- Token row: Copy 87×48 + Continue 243×48, same y, ending at the
  content edge; focus on Continue. Account rows 40px/13px,
  popup x=10 aligned with the profile row.
- Tab cycles Language ↔ Begin, never `<body>`. Weak/wrong
  password focus Password; mismatch Confirm; bad token Token.
- Phones: overflow 0; Begin full-width in first viewport at
  390×844 (bottom 717) and 360×740 (655); 320×640 bottom 641
  before a final phone tagline/spacing trim (~11px saved).
- First-load source gzip measured in-branch under the 455,000
  budget (seam re-measures merged).

## Honest remaining

- No show/hide-password toggle (would be a new control; owner
  said no new features this round).
- Language switch still flips the whole grid for RTL and CLS on
  switch is large (user-initiated; layout mirrors deliberately).
- First-open CLS 0.01–0.05 remains (artwork/font settle), not zero.
- Owner laptop/phone retest is the real proof; nothing claimed
  perfect for him from these numbers.
