# FIX49-C — screens/a11y/plain words (FIX round 49, no push)

Probe: `tests/e2e/probe_fix49_screens.py` (real backend + Chromium).
Fresh angles: disabled-without-reason, duplicate accessible names,
label-in-name (voice control), truncated control text, title-only
labels, clickable non-controls, required-marker vs attribute, input
type/spellcheck mismatches, status areas without live regions,
heading-order skips, jargon in visible labels, tiny text, target
overlap, 200% text zoom. Coverage: all 30 tools at 320px, every
Settings category at 320, sub-tabs of Documents/Media/Automations/
Workflows (83 rows at 320), zoom on 5 screens at 390. Overflow 0
everywhere; clipped hits are the scrolling section strips.

## Fixed (7 groups, measured before -> after)
1. Calendar day buttons 44px wide inside 37px cells at 320,
   overlapping both neighbours — a tap near an edge opened the
   wrong day. Now whole-cell: 36x44 at 320 (cell-bound, honest),
   46x44 at 390, overlap 0 at 320/390/1440; weekday strip gap
   aligned with the grid.
2. Connection-check fix buttons ran off-screen at 320 ("Open
   Settings" right edge 335, "Copy start command" 384) because
   `.doc-check` never wrapped. Rows wrap; button on its own line;
   nothing clipped.
3. Design "Comfortable" segments truncated at 320 (80px box, 91px
   text) in four rows (Line spacing, Spacing, Between messages,
   Size). Segments size to their word and wrap as a group.
4. Plain words: Studio "pipeline job" family -> "Make voice, image
   or audiobook" / "Start creating" / "Your creations"; provider
   base URL/model/key fields -> service address / model name / your
   API key; podcast "extractive fallback" -> "Sangam writes a
   simple script itself". Tabs verifier + p41 pin updated to the
   new visible words.
5. Password maker showed the new password in plain text, no way to
   hide it. Hidden by default, Show/Hide toggle (aria-pressed), a
   fresh password starts hidden again, copy unchanged (verified
   live: make -> hidden 16 chars -> Show -> Hide).
6. Subtitle download buttons disabled with the reason only in a
   title (invisible on touch). Visible hint + aria-describedby;
   hint updates when built and when the words change.
7. Label-in-name: saved-diagram picker ("Open a saved diagram"),
   saved-poster picker (wrapping label now names it), Email
   account/folder selects carry the visible value ("Folder:
   INBOX", "Account: No account connected"), kept in sync on
   change.

## Verified not defects
"No name" inputs all have wrapping labels; "no cap" limit inputs
are labelled; On/Off segments sit in labelled groups; status
hits are static empty states; 200% text zoom overflow 0; select
label-in-name hits elsewhere are the option list, not the label.

Tests: `tests/test_fix49_c.py` (5) + fix48/fix47/fix46 screens +
p21/p41 pins (34 passed total), isolated TMPDIR=/dev/shm/s49c,
main venv python. CSS went in lazy `surfaces.css` (first-load
budget untouched). No merge/push. Owner retest remains the real
proof; no perfect/zero-defect claim. Honest remaining: calendar
day width at 320 is cell-bound at 36px (height 44); seeded
long-name cards in automation/project/calendar still unproven
(fix48 note); home/composer chrome is batch A's.
