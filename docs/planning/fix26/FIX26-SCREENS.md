# FIX26-C — non-chat screens measured fixes

Base `de57532c`, branch `fix26-c`. Phases stopped, no new
features, no push/ZIP. Scope: welcome/login/sidebar/tabs/
documents/automation/media/settings and neighbouring non-chat
surfaces. Premium, nothing random, plain content, 44px touch,
AA contrast, keyboard/focus, mobile protected.

Probes (real backend + Chromium, internal shots only):
`probe_fix26_screens.py` — welcome/login/login-error, sidebar+
tabs, tab picker, 12 tools, profile/settings at 1440x900;
phone 390x844 + 320x640 (documents/automations/media/files/
agents). Extra audit vs round 25: 44px targets, truncation
without title, aria state/targets, placeholder contrast,
autocomplete, positive tabindex, duplicate button names,
headings/landmarks, jargon; keyboard focus walks on welcome/
login/tab-picker/settings.
`probe_fix26b_screens.py` — settled states (+3.5s), panel
heights, summaries, phone calendar/documents.
`probe_fix26c_screens.py` — after-geometry + seeded media job.
`probe_fix26d_screens.py` — filter dialog toggle, Files load
timing, Design open.

## Defect groups fixed (7)

1. **Sidebar filter told screen readers nothing.** 32x32px,
   `aria-haspopup="dialog"` with no `aria-expanded`. Now 40x40
   desktop (44 coarse), `aria-expanded` false→true→false across
   the dialog, Escape returns focus to the button (measured).
   Search input 34→40 tall, empty-state link 36→40.
2. **Desktop sub-40 outliers.** Profile menu items, media
   One job/Multi-step segments, settings subnav chips,
   Show-details toggles and disclosure summaries (Advanced/
   crew/team/design guide) were 36px against the 40px control
   system — later CSS had shrunk profile 40→36 and the filter
   36→32. All 40 desktop / 44 coarse now; phone calendar
   Previous/Next were 36x44, now 44x44 (phone audit under-44
   count 2→0).
3. **Two Automations screens.** Work strip and Agents sub-strip
   both carried "Automations" rendering the same screen; the
   Agents description even promised scheduling. One home now
   (Work › Automations); the Agents subview is gone, its
   description no longer claims automations, and the
   notifications briefings link lands in Work › Automations
   directly. After: buttons read Agents / Automations / Agents
   (strip / strip / sub-strip), one Automations.
4. **Activity panels kept loading reserves as blank space.**
   Settled-empty Live runs was 272px tall for one line (9rem
   reserve), Needs you 129, Crew 182. Reserves now apply only
   while the `role=status` loading line (or empty crew div)
   shows: settled 159 / 104 / 166.
5. **Files disclosures looked like headings.** "Upload files"
   and "How files are prepared for search" summaries had no
   marker or weight — nothing said they open. Chevron (rotates
   when open), semibold, 44px row, focus ring; file-row
   summaries unchanged. The Previous/Next pager also showed
   disabled during the first load; it stays hidden until the
   load settles (and stays hidden for an empty list).
6. **Saved outputs Refresh was an orphan row** alone under the
   filter form. It sits in the filter row now (same y185 as
   Search/Clear, right end).
7. **Plain words + truthful gallery code.** Automations intro
   repeated the strip description ("Briefings, messages and
   backups work without AI…") — now one new sentence. Media
   said "Paste its ID from the gallery below" / "an audio
   media id", but gallery cards never showed any ID: wording
   is "the code shown under it in the gallery", and the card
   foot now shows `Code: mj-…` (seeded job measured).

## Clean as measured (no change)

Welcome/login/login-error: all targets ≥44, visible focus,
error is `role=alert` with `aria-invalid` + `aria-describedby`
on both fields, autocomplete username/current-password, focus
lands on password. Tab picker: Escape restores focus to the
+ button. Settings: Most used / All settings groups are
labelled; per-row Reset is hover/focus/changed-only by design
(D-POL-2) and reveals on keyboard focus. Documents template
wall reads deliberate. Phone 390/320: overflow 0 everywhere,
targets 44, no unnamed/unlabelled controls, no placeholder
contrast failures, no duplicate ids. Desktop 40px controls
are the design system (44 is the coarse-pointer floor, held).
The Design-open `localStorage` pageerror is the probe harness
itself: its init script runs inside the sandboxed preview
frame; the app frame is empty and scriptless. Files first
load took ~5s in the cold probe backend (responses 200 at
6.7s incl. picker) and settled to "No uploaded files." —
backend cold-start, noted for the speed worker, not hidden.

## Tests

`tests/test_fix26_screens.py` (8 pins) + neighbours — see the
commit message for the isolated run. First-load grows by the
CSS/JS above (~1KB raw); seam re-pins the exact gz figure.

## Honest remaining

Agents still reads Agents (Work strip) over Agents (sub-strip)
— hierarchy, kept. Knowledge header (search + Export + Tool
servers banner) sits above every Knowledge section including
Files; moving it is a bigger IA call. Documents' Saved
documents is still a signpost to Saved outputs. Seeded long
lists (real mail/files/agents) were only lightly exercised
(one media job). The 4 Partials stay Partial; wake word not
shipped. Owner's laptop retest after a push he instructs is
the real proof; nothing here is claimed perfect.
