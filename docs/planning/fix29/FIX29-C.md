# FIX29-C — screens/content/buttons/a11y measured fixes

Base `9b8b5629`, branch `fix29-c`. Phases stopped, no new
features, no push/ZIP, mobile protected. Scope: all screens,
premium nothing-random.

Probes (real backend + Chromium, internal only):
`tests/e2e/probe_fix29_screens.py` — all 30 tab tools at
1440x900 with new angles (computed contrast, duplicate ids,
broken aria-labelledby/describedby/controls and label-for,
placeholder-only labels, tabindex>0, heading order, truncated
text without title, tiny text, tight line-height, overlapping
interactive elements, form buttons without type, image alt,
aria-expanded without controls), 212 sub-view/disclosure
states, 720px + 1024px narrow desktop (200% zoom), seeded
long-name prompt/agent lists, and a card-height census
(scroll-render every card) at 1440/720/390. Scratch
`/dev/shm/s29c`. After-probe verified every fix in the live app.

## Defect groups fixed (7)

1. **Giant cards.** Full unclamped card text (fix28) had no
   bound: one 20,925-char tool description made a 12,951px
   Reference card (Extensions 12,127px) and stretched its row
   mates into empty cards the same height; Skills pack cards
   hit 957px on member lists. Long card text (>420 chars) now
   rests at 6 lines with a real Show more/less button (40px,
   aria-expanded + aria-controls, `fixLongCardText` in
   surface.js); short cards keep full text, screen readers and
   search always get the full text, nothing hover-only.
   Measured after: Reference max card 508px, page scroll
   25,607 -> 11,391px; Extensions max 385px, 22,861 -> 9,241px;
   Skills max 648px; Show more 121 -> 806 -> 121px on click.
2. **Settings overlapped itself when narrow.** At <=760px the
   stacked category column (945px at 720px wide) overflowed the
   `height:100%` page box and painted over the content below
   (measured overlap 53-138px wide against the group chips).
   Narrow settings now scroll as one page in the tool body:
   nav, then content. Overlap 0 and overflow 0 at 720 and 390;
   desktop two-column unchanged (250 + 850 at 1440).
3. **Poster artwork labels cut to one line.** "Sri Krishna
   teaching the Bhagavad Gita" measured 221px of text in a
   103px box. Labels now take two calm lines.
4. **Status pills shouted at 11px.** Doctor WARNING / NOT
   CHECKED and provider cooldown/recovering/quota badges were
   11px ALL-CAPS. Sentence case at --text-xs, plain words
   (Cooling down / Checking again / Hourly limit used; title
   was "Circuit open").
5. **Diagnostics dialog unnamed by its trigger.** Review
   diagnostics had aria-expanded + haspopup but no
   aria-controls and the dialog had no id. Both wired.
6. **Plain words.** Schedule-code validation (was "Write the
   cron expression"), "On this computer" (was "Local
   runtime"), "secret webhook code" (was "webhook token",
   two places).
7. **Card-wall placeholder under-reserved.** Intrinsic size
   11rem (176px) vs measured card medians 179-478px jumped on
   scroll and measured off-screen controls past the next
   section at 390px. Now 15rem, 20rem in the one-column
   narrow layout; phone Skills overlap gone. The fix3 pin
   was updated with the measurement.

## Clean as measured (no change)

Contrast on every screen (only poster kicker text over its
accent band — a probe false positive, the band is a sibling
shape), duplicate ids, broken ARIA refs, placeholder-only
labels, tabindex>0, heading order/skips, form button types,
image alt, title-only names, 200%-zoom (720px) and 1024px
overflow 0 on all 30 tools, seeded long-name lists, welcome/
login/chat shell. Required-field marks and icon titles are
already handled by surface.js. Theme stays light under
prefers-color-scheme: dark (default light is deliberate);
dark-theme contrast was not re-measured this round.

## Tests

`tests/test_fix29_screens.py` (7 pins) + neighbours,
TMPDIR-isolated under `/dev/shm/s29c`: fix29 + fix28 + fix27
+ fix3 screens 38 passed; poster + surface-settings + ui2
surface + fix26 screens 37 passed. First-load grows by the
surface.js/CSS above; seam re-pins the exact gz figure.

## Honest remaining

Activity/Documents open CLS (0.03-0.058, fix28) still needs
shift-source attribution. Calendar's everyday tools under the
calendar (92 Tab stops, fix27) and the h3-first heading
system remain seam/IA calls. The 4 Partials stay Partial;
wake word not shipped. Owner's laptop retest after a push he
instructs is the real proof; nothing claimed perfect.
