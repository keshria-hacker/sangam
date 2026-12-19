# FIX44-C — screens/content/buttons/a11y (FIX round 44, no push)

Probe: `tests/e2e/probe_fix44_screens.py` (real backend + Chromium).
New angles vs fix43: heading order/landmarks/skip-link,
placeholder-only + visible required cues, vague button verbs,
color-only status, svg/canvas/img naming, range/progress/meter
semantics, infinite animation, title-only info, target
spacing/overlap (clip-aware), same-row button height variance,
full text contrast AA, tiny text/line-height, truncation without
full text, implicit-submit buttons. Modes: all 30 tools
1440+390 touch, tablet 1024+768, dark full, WCAG text-spacing
override, pseudo-localisation +40%, RTL, forced-colors subset,
reduced-motion subset, focus tab-walk, 12 Settings categories.
Overflow 0 in every mode. Chat/composer is batch A's — noted only.

## Fixed (5 groups)
1. Required fields with only an aria-label had no visible required
   cue (Files web address; Calendar/Life subscription, title,
   value, from/to unit, QR text, people, habit, amount,
   start date; Settings search test): screen readers heard
   "(required)", sighted users learned only on submit.
   `fixRequiredMarks` now appends "(required)" to the placeholder,
   or a visible star when there is no placeholder (date fields).
   Zero layout shift for placeholder fields; mobile unchanged.
2. Plain `.btn` target floor: Security Enable/Disable measured
   83x36 at 768 (40 at 1440, 44 coarse at 390) — a Phase-1
   `@media(max-width:900px) .library ul li .btn{min-height:36px}`
   rule outranked the floors. That rule is now 40px and `.btn`
   joins the 40px/coarse-44px floors (covers chat-dialog and
   other non-tool-body plain buttons too). After: 83x40 @768,
   83x44 @390.
3. Vague verbs with no context in a button list: Studio
   "Generate", Saved outputs "Search", Life "Convert", Settings
   "Search", search-overlay "Search" — each now carries an
   aria-label naming the job, visible word first (label-in-name).
4. Image ops jargon in plain words: Vary/Upscale/Inpaint/
   Outpaint/Image prompt/Describe now say what they do to the
   photo ("Inpaint — repaint the masked area", etc.).
5. Disabled without a reason: Image engine select while checking
   availability (now aria-describedby the availability note +
   title clearing on enable), Image Style select while loading
   styles (title, cleared on enable), Settings web-search test
   button initial checking title (sync overwrites).

## Verified not defects
Heading order, landmarks (one main, named navs), skip-link
target, placeholder-only labels (none), color-only status
(lib-status carries On/Off text), svg/canvas/img naming, widget
semantics, infinite animation under reduced-motion, title-only
info, target overlap/cramped, row button height variance, text
contrast AA light+dark, truncation, implicit-submit buttons —
all clean. First-pass hits that were probe artifacts, now
handled in the probe: content-visibility skipped cards report
empty innerText/estimated rects (skills pin vs "New skill",
lib-status) — probe forces content-visibility visible; poster
canvas overlap at 768/1024 and Settings segmented cramped at
390 were scroll-clip rects — probe is clip-aware. Poster "YOU
ARE INVITED" contrast is canvas artwork text. 11px uppercase
Settings group labels are the deliberate --text-label token.
Form inputs without `name`: SPA forms are JS-handled, name only
matters for native submission, and adding names would change
FormData payloads — left alone. Wake-word disabled reason sits
in the hint directly below (fix43). Chat notes for batch A:
36px composer/tab rows desktop, composer + search-chats +
resize-handle focus indicator not detected, toast dismiss
overlapping the header, focus order starts in the composer
(autofocus) then wraps through skip link/sidebar.

Tests: `tests/test_fix44_screens.py` (5) + fix40–43 screens
(29 passed together), fix13 media pin updated for the new
aria-label. Pre-existing stale pins at HEAD (not touched):
test_p10_ui_round3 calendar-daynum 32 vs 36 in CSS,
test_p14_ui_round7 studio/extensions strings. No push/ZIP.
