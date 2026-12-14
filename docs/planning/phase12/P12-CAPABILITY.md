# Phase 12 P12-CAPABILITY — daily-driver gaps outside office/automation/poster

Base `92bd8167`, branch `p12/capability`. Counts unchanged **729/4/0**;
no new routes (still 1,300 — every gap closed through existing routes
with new query parameters or frontend wiring); language work held;
flagged decisions untouched; email still never auto-sends; nothing
pushed. All five gaps are no-AI paths a single person hits daily.

## Gaps found by inspection (and closed)

1. **Quick notes could not be read, edited, searched or recovered.**
   The Home card showed 160 characters, no edit (PATCH existed, unused),
   no search box (backend `q` existed, unused), delete had no confirm
   and no undo — and backend search filtered in Python *after*
   `LIMIT 200`, so it silently missed every note older than the 200
   most recent. Also the pin PATCH sent no `Content-Type`, so the API
   rejected it (found by the browser probe, below).
   Now: search box, full body with line breaks, edit-in-place,
   delete confirm + inline Undo (restores title/body/pin; a share
   link deliberately stays dead), SQL filter before the cap with
   LIKE wildcards escaped, `apiPatch` for pin/edit.
2. **Calendar: no search, dead "+N more", no duplicate.** Month view
   hid events past the third behind non-clickable text; week view hid
   past the eighth with no indicator at all; "when was the dentist?"
   meant paging months. Now: `GET /calendar/events?q=` searches
   title/location/description across all time (upcoming first, then
   past; recurring series match once at series start and say so;
   >200 chars is an honest 422), "+N more" opens that day in agenda,
   Duplicate in the editor copies the saved event and opens the copy
   for editing.
3. **Email: list stopped at 50, search syntax lied.** The placeholder
   promised `from:`/`subject:`/`unseen` but local search matched the
   whole string literally; the API's `total`/`offset`/`unread` were
   unused by the UI. Now: local search parses the same syntax as
   server search (`from:`, `subject:`, `text:`, `unseen`/`seen`,
   `flagged`, `since:`/`before:` — malformed dates are 422, not an
   empty list), "Showing X of Y" + Load more, Unread-only toggle,
   per-message checkboxes with bulk Mark read/unread (partial
   failures counted honestly). Sending unchanged: confirm-only.
4. **Files: one-at-a-time upload, no kind filter.** Choosing several
   files uploaded only the first and silently ignored the rest.
   Now: multi-file upload, sequential with "Uploading 2 of 5: name…"
   and a plain per-file success/failure summary (failed files stay
   chosen for retry); Kind filter (Documents / Images / Code / Data)
   via `GET /files?kind=` (unknown kind 422), composing with search,
   project scope and cursor paging.
5. **Human coding lost work quietly.** Opening a file discarded
   unsaved edits; saving a large file that had opened truncated
   (60k-char preview cap) overwrote it with only its first part;
   Tab jumped out of the editor; the "click a file in Workspace to
   open it here" hint only previewed. Now: Unsaved-changes indicator,
   discard confirm on open, truncated-file save blocked with a plain
   explanation (rename to save a copy), Ctrl/Cmd+S save,
   Ctrl/Cmd+Enter run, Tab/Shift+Tab indent/outdent, and an
   "Edit this file above" button on the workspace preview with the
   same guards.

## Evidence

- Failing-first `tests/test_p12_capability.py` (5 tests): notes search
  beyond the 200 cap + wildcard literalness; calendar search order /
  location / wildcard / 422 / window unchanged; email syntax matrix
  incl. malformed-date 422; files kind matrix + 422; frontend pins.
  First run failed on the notes-cap assertion as designed; final
  **5 passed**. (One intermediate run failed with `/dev/shm`
  disk-full from parallel batches — discarded, re-run green.)
- Neighbours: `test_p7_8_calendar`, `test_p7_9_email`,
  `test_p8_gap2_deferred`, `test_opt7_files_surfaces`,
  `test_p9_exist` — **33 passed**.
- Frontend: `node --experimental-vm-modules
  scripts/check_frontend_modules.mjs` — **155/155 parse + link**;
  design-slop **0 FAIL / 1 WARN** (pre-existing SLOP-07);
  ruff clean on the new test file.
- Headless Chromium probe (scratch DB, seeded events/note, internal
  screenshots only): **14/14** — calendar search finds a 300-day-old
  event, "+N more" opens the full day, note full-body/edit/search,
  email unread/bulk present, files kind/multi, code unsaved
  indicator + Tab indent, 0 page errors. The probe caught the
  missing-Content-Type PATCH bug in gap 1 before it shipped.

## Honest leftovers

- Calendar search matches a recurring series once (series start);
  it does not expand future occurrences into results.
- Email bulk mark loops the per-message flags endpoint (no new
  route by design); fine at single-user scale, counted honestly.
- Files still sort newest-first only; a name/size sort would need
  cursor redesign, recorded here rather than half-done.
- Research jobs still cannot be deleted/searched from the UI and
  diagrams always save as a new "My diagram" artifact — next
  capability candidates, not touched here.
- Live legs unexercised (real mailbox/providers/devices, no keys).
