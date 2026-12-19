# FIX24 — backend/content correctness

Worker branch `fix24-backend` from `68d456d0`. No new features,
no push. Probes: document export round-trips across formats
(checkboxes, snake_case, parenthesised links, footnote-token
collisions, empty table cells), data-analysis ops and
expressions, everyday format/money/date tools, spreadsheet CSV
export, iCal import shapes (cancelled events, Windows timezone
names, RDATE). 6 defect groups fixed, each with regression
tests in `tests/test_fix24_backend.py` (15 tests).

## Groups

1. **Dates** (`everyday.date_tool`): age borrow arithmetic gave
   negative days (2026-01-31 → 2026-03-01 was 0y 1m −2d) —
   now anchored on whole clamped months plus remaining days
   (pinned P18 age unchanged). A span ending 9999-12-31
   overflowed the working-day loop (500 shape). Trailing
   garbage after a date was truncated and accepted
   (`2026-12-14garbage`); a full ISO datetime still works.
   Fractional/bool/NaN day counts truncated or raised bare
   `ValueError`; now plain refusals.
2. **Format + money tools**: JSON validate blessed
   `NaN`/`Infinity` and tidy/minify emitted them back as
   invalid JSON; `1e999` became Infinity; repeated keys
   silently dropped a value (same loss CSV→JSON refuses).
   Excel's CSV BOM became part of the first heading. XML
   tidy/minify dropped processing instructions (comments were
   fixed in FIX23). Money: sub-paise amounts rounded to a
   0.00 base/tax/total while saying ok; bool amounts and
   fractional months truncated silently; a foreign-currency
   amount displayed paise-rounded to 0.0 beside a non-zero
   converted total.
3. **Data analysis**: BOM became part of the first column
   name; an all-empty row (`,,`) vanished from the row count;
   `007` and 20-digit IDs typed numeric and collapsed to one
   float in stats/export; `1_000` parsed as a number
   (Python-literal underscores); ₹ amounts never normalised
   while $/€/£/¥ did; `normalize_numbers` mutated the
   caller's dataset (shared `ColumnInfo` objects) so the
   original claimed numeric over `"$5"` text; fill constants
   of the wrong type stored verbatim (`['x']`, `True` in the
   CSV) and NaN crashed statistics with a bare
   `AttributeError` — constants are now type-checked and
   matched to the column kind. Expressions: `min(a)` /
   `abs(a, 2)` passed the shape check then raised bare
   `TypeError`; `0 and 1/0` / `1 or 1/0` evaluated the dead
   side; 5,000-digit and several-hundred-digit literals
   escaped as `ValueError`/`OverflowError`; the result range
   cap lived only on `BinOp`, so bare-column/unary/`abs()`
   derived values of 1e308 were stored.
4. **Document export**: emphasis stripping mangled
   `my_file_name` → `myfilename` and `2 * 3 * 4` lost its
   multiplication signs (plain and rich paths). Checkbox
   done/open state was lost in every format but Markdown —
   bullets now keep `[x]` / `[ ]`, including slide decks
   (deck → Markdown round-trips the checkbox syntax). The
   footnote token was the literal text `[[FN1]]`, so a
   document mentioning it exported with a phantom footnote;
   the token is now private-use markers. Rich-path link
   hrefs truncated at parenthesised URLs with a stray `)`
   (plain path fixed in FIX23). Empty first/last table cells
   (`|| hi |`) were stripped, shifting the row's columns
   (document export and slide-deck table parsing).
5. **Spreadsheet CSV export**: the formula-injection guard ran
   on formatted text, so every negative amount exported as
   `'-500` text that Excel sums skip — FIX23's XLSX defect,
   still live in CSV. The guard is now type-aware: numeric
   values export plain, text formula shapes (`-2+2`,
   `@handle`, `-007` codes, text under a numeric format)
   stay guarded.
6. **iCal import**: unescape used chained replaces and
   corrupted literal backslash sequences (`C:\new` gained a
   newline on round-trip) — now one left-to-right pass.
   `STATUS:CANCELLED` events imported as live; they are
   skipped and reported in `unsupported`. `RDATE` /
   `RECURRENCE-ID` were silently dropped; now reported
   unsupported. Windows timezone names (`India Standard
   Time`, Outlook exports) skipped every event; common names
   map to IANA zones and the stored zone is canonicalised.
   Reminder minutes truncated bool/float/str inputs
   (`True` → 1 minute); now real integers only (FIX16
   interval lesson).

## Tests

Isolated runner (`scripts/run_isolated_tests.py
--cached-embeddings --scratch-dir /dev/shm/sangam-fix24be`):

- `tests/test_fix24_backend.py`: **15 passed**.
- Neighbouring suites (fix24 + fix23 + fix22 backend,
  data_analysis, p18/p23/p27 everyday, document, p10 sheet,
  p23 office, p7_8 calendar, fix10 security, fix14 backend):
  **248 passed**.
- Office/export batch (p14/p19/p20/p21 office, p11 stress
  docs, export/import cluster, calculator, chat export,
  fix21 backend): **126 passed, 2 failed**, both pre-existing
  and unrelated to this branch's diff (no frontend/poster
  files touched):
  - `test_p14_office::test_frontend_table_and_crop_surface` —
    `.slide-table` absent from `style.css` at base
    `68d456d0` (verified in the base tree).
  - `test_p11_stress_docs::test_poster_long_word_narrow_box_renders_fast`
    — timing assertion (18 s vs 10 s budget) under parallel
    worker load.

## Remaining / honest limits

- Re-importing a cancelled iCal event does not delete an
  already-imported copy; it is skipped and reported
  (`STATUS:CANCELLED` in `unsupported`), not silent.
- `RDATE` occurrences and `RECURRENCE-ID` overrides are
  reported unsupported, not imported (series imports without
  them).
- XML processing instructions before the root element are
  still dropped by ElementTree serialisation; in-root PIs
  and comments survive.
- Strikethrough (`~~text~~`) still exports literally in rich
  formats; nested-list indentation is still flattened.
- A loan/SIP amount of exactly one paisa over 600 months
  still shows a 0.01 EMI × months total (P27 design: totals
  are EMI × months); only sub-paise vanishing was fixed.
- Full suite not run; neighbouring suites above are the
  evidence. User retest on their laptop remains the proof.
