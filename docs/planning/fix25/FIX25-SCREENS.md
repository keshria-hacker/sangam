# FIX25-SCREENS — voice/code/email/poster/strip measured fixes

Base `4f8299dc`, branch `fix25-screens`. Phases stopped, no new
features, no push/ZIP. `DESIGN.md` (plain language first, one
primary action, honest empty states, comfortable targets) +
reference specs (nothing random, every control in its deliberate
place).

Probes (real backend + Chromium, internal shots only):
`probe_fix25_screens.py` — welcome/login/forgot, tab picker, all
30 tools, profile, all 19 settings categories, palette at
1440x900; phone welcome + 14 tools at 390x844. Overflow 0
everywhere, no unnamed/unlabelled controls, no duplicate ids.
`probe_fix25b_screens.py` — section tabs + create forms; stopped
part-way (its `.library-tab` enumeration also matched hidden tabs
of other groups and ground on scroll timeouts; Work/Create
sections audited clean apart from the strip defect below).
`probe_fix25c_screens.py` — after-geometry at 1440/390, no page
errors. Screenshots were read for every tool screen; the defects
below are the ones that survived measurement.

## Defect groups fixed (7)

1. **Voice selects were towers.** `#vsVoice{flex:1 1 14rem}` sat
   inside a column label, so 14rem became its height: a 122x222px
   "Default voice" box; on phones the 10rem phone basis made
   Speed 87x160px. The label now takes the flex width and every
   vs-controls select fills it at control height: voice 576x40
   desktop / 272x44 phone, Speed 78x40 / 87x44, Read aloud on
   the same row edge.
2. **Checkbox labels stacked box-over-words.** Column-label
   forms (`.hub-form`, `.lib-form`, `.vs-controls`) outranked
   the checkbox-row rule: Night "Night work on" and Voice "Save
   as a voice note" rendered as centred stacks. Box beside
   words everywhere now (computed `flex-direction: row`).
3. **Code editor was a 192px column.** `#caHumanCode` had no
   width rule at all under a full-width filename row. Full
   width (1080px desktop, 310px phone), mono, focus ring.
4. **Email clipped its own words and lied in the reader.**
   Account select fixed at 11rem showed "No account connecte";
   now 13rem (208px, whole) with the full address in `title`.
   With no account the reader said "Select a message to read
   it" when nothing could be selected; it now says connect /
   drafts work without one (also after account switch).
5. **Poster actions wrapped one orphan.** "Download SVG" sat
   alone on a second row; the Download-size label floated over
   its select. Desktop actions are one nowrap row (all y275,
   right edge 1395, label on the select's left edge); phone
   wrapping is unchanged.
6. **Scrolling section strips hid where you are.** Opening
   Calendar on a phone left the active tab at x454 and More at
   x607 in a 390px strip; expanding More on desktop put
   "Quality & checks" at x1404/1440. `section_tabs.js` now
   reveals the active tab (and More when it names the active
   grouped section, and the first grouped tab on expand) by
   scrolling only the strip sideways, never the page. Phone
   Calendar active tab now x134, visible.
7. **Muted preview text + env-var jargon.** Theme-studio
   "muted text" used the disabled token, measured 4.03:1; it
   uses the tertiary muted-text role. Night work's scheduler
   line named `SANGAM_RUN_TRIGGERS`; plain words now.

## Clean as measured (no change)

Welcome/login/forgot; every tool empty state; settings
categories; palette; profile. Poster-swatch "low contrast" is
aria-label text on colour discs, not visible text. Sidebar
search input (28px) sits inside its 40px row; tab-close 28px
is deliberate tab chrome. Calendar "UTC" in the probe is the
probe browser's timezone, not the app's.

## Tests

`tests/test_fix25_screens.py` (9 pins) + neighbours — see the
commit message for the isolated run. First-load grows by the
CSS/JS above (~1KB raw); seam re-pins the exact gz figure.

## Honest remaining

Empty-state screens are clean by these measures, but several
still read busy/duplicated at a glance (Agents duplicate
Automations tab in both strips, Design duplicate empty-state
copy, Activity tall near-empty cards, Artifacts orphan Refresh
row, Files "Upload files" heading with no control in view) —
left for a later round rather than half-redesigned here.
Seeded-data states (long lists, real mail/agents) were not
exercised this round. The 4 Partials stay Partial; wake word
not shipped. Owner's laptop retest after a push he instructs
is the real proof; nothing here is claimed perfect.
