# FIX46-L — Full customization, one design home (fix round 46)

Base `c7de7e72`, branch `fix46-l`. No redesign: paper+chalk identity,
transparent assistant output and composer geometry untouched; this
completes/refines customization inside the existing design.
Sequence noted (owner 23:27 IST): deep testing/fixing through FIX
round 50 first, then Phase 51+ new requirements — this work is
fixing/completing existing customization within rounds 46–50 scope;
bigger new-requirement implementation waits for Phase 51 planning.
For the RESUME seam.

Reference mechanism only (no branding, no code copied): measured
token/preset/segmented-control patterns from the given design kits
register (`REFERENCES-DESIGN-SKILLS-08.md` + ADAPTED_CODE_REGISTER) —
calm presets, one config applied live, focus/pressed states,
reduced-motion respected. No glow/gradient/glass (DESIGN.md law).

## Customization inventory (audited, all persist per user, live)
- Mode: Paper / Ink / System / High contrast / OLED; accent presets
  + free colour picker with AA derivation/warnings; 49/50 fine-tune
  colour+corner tokens (developer depth, collapsed).
- Text: font family (preset + any installed body/heading/code font),
  size, interface scale, line + letter spacing.
- Space: density, corner style, message spacing, chat width exact px.
- Message box: size, corners, see-through, tint, spacing, own words,
  9 button show/hide toggles, send key.
- Bars & panels: tab bar look+strength, sidebar edge/width/starts-open,
  artifact side panel side/width/open-mode, inspector width, + menu.
- Background: chalk scenes/devotional/none/gradient/dots/grid/own
  image, strength, blur, scope; welcome greeting/art/shloka.
- Motion & comfort: reduce motion, accessibility hit areas, haptics,
  own CSS (sanitized, opt-in), own button words.
- Saved themes: save/apply/duplicate/rename/delete/import/export/DTCG.

## Gaps/defects fixed
1. Scattered: studio was colours-only ("Colours and corners"); text,
   spacing, message box, panels, motion lived in other categories.
   Now "Design your Sangam" groups Mode / Text (+size slider) /
   Space & corners / Message box / Bars & panels / Motion & comfort
   (+background strength) in one deliberate place, plain words,
   segmented controls, live + persisted via the same settings.
   Duplicate Quick-mix removed (its corner tokens fought cornerStyle).
2. "Reset everything" reset only 10 keys. Now "Reset design to
   Sangam default" truly resets mode/accent/own colours, text, scale,
   spacing/corners, tab bar, sidebar, panels, background, welcome,
   message box + its buttons, motion/comfort, own-CSS switch.
   Saved themes/chats kept.
3. Saved themes captured only colours+tab bar. Now optional validated
   `look` (21 allowlisted design choices) captured/applied/duplicated/
   exported/imported, JS + backend mirrored; old themes unchanged
   (absent look = leave current choices). Export-current now also
   carries tab bar + look (was silently dropped).
4. OLED bug: saving a theme in OLED mode failed validation
   (THEME_MODES/_SAVED_THEME_MODES lacked `oled`); fixed both sides,
   label shown. Preset "OLED" now uses the real OLED mode.
5. Presets: Paper default first (was Sangam Dark first); calm full
   looks (Paper, Ink evening, Reading room, Focus compact, OLED,
   High contrast) set mode+accent+text+spacing together; "Current"
   now checks accent+look too (was colours only, could lie);
   replacing the user's own colours asks first (was silent destroy).
6. Accents: only Marigold/Blue/Teal presets. Added calm Leaf, Plum,
   Clay — light/dark/OLED values AA-checked (≥4.5:1 on paper/ink and
   for text-on-accent, pinned by test); schema+backend+core regen.
7. Preview lied: showed an assistant "Chat bubble" card. Now your
   message pill + reply transparent on the background + message-box
   mock, matching the owner's transparent-output order.

## Verification
- New `tests/test_fix46_l_customization.py` (groups, presets, reset
  completeness, accent AA computed, saved-look JS+backend, OLED).
- Passed: fix46_l + saved_themes + theme_tokens_derivation +
  p38_tabbar 62; settings_api + extensibility + p47 125;
  p38_customize/p39_ui32/p38_composer/fix13_uiset 36 passed.
- Pre-existing at base (untouched files, not claimed): 
  `test_p38_customize::test_token_count_is_49` (catalogue has 50),
  `test_fix34_screens::test_inputmode_semantics`.
- First load untouched (studio is Settings-lazy); mobile: design
  groups wrap, label full-width ≤640px; no new assets/requests.
- Not claimed: owner's laptop look/feel — his retest is the proof.
