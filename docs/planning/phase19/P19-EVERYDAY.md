# P19-EVERYDAY — everyday lists you can find + get back (2026-12-14)

Branch `phase19/everyday`, base `cf2ca44a`. Counts 729/4/0 unchanged;
language held; flagged (voice cloning/FaceSwap/analytics/OS tweaking)
untouched; local only, no push, coordinator merges. No-AI first:
everything here is plain lists, search and files — no model, no live
data, nothing invented. Email still never auto-sends (drafts paging
only reads).

## Audit (checked in code before claiming a gap)

Already present, therefore NOT rebuilt: calendar search/paging with
exact totals, email message paging, files paging/sort/cursor, memory
paging, research-job paging, notebook-note paging (P12–P16), the
P17/P18 everyday tools, quick-note search/edit/pin/share/undo-delete,
life summary/export, goals/tasks search. Verified gaps:

- Life entries (reminders/money/shopping/places/health): no search,
  no sort choice, UI stopped at the newest 100 with no way past it,
  the `note` field could be neither written nor seen in the UI, the
  summary silently stopped counting at 2,000 rows and capped its
  lists (20/20/50) without totals, and the export silently truncated
  at 5,000 with **no import back** — a recovery dead end.
- Quick notes: silent 200 cap, no total/page, no export/import at all.
- Goals/tasks/project-tasks/email-drafts: unbounded lists, no total;
  the tasks view filtered status/goal client-side over the whole
  list; goals ran one task-count query per goal.

## Landed

1. **Life lists findable** (`GET /life/entries`): `q` searches
   title/note/category in SQL before the cap (wildcards literal),
   `sort` = newest/oldest/due (no-due-date last)/title, limit/offset
   paging with exact `total`/`has_more`, id tie-breaks. UI: "Search
   your lists", sort select, "Showing X of Y entries" + "Show more
   entries", and the note field is now writable and shown.
2. **Life recovery**: summary counts/month-money exact (2,000-row
   stop removed; shown lists still capped but with
   `overdue_total`/`due_soon_total`/`open_shopping_total` beside
   them, and the UI reads the totals). Export complete with `total`
   (5,000 truncation removed). New `POST /life/import`: additive
   only, confirm-first in the UI, original dates/done/due preserved,
   duplicates (same kind/title/note/category/amount/currency/due/
   done) skipped so re-import never piles up, unusable rows skipped
   and counted, wrong file refused in plain words, 5,000-entry file
   cap stated.
3. **Quick notes findable + recoverable**: limit/offset/total/
   has_more (pinned first, stable ties), UI "Showing X of Y notes" +
   "Show more notes". New `GET /quick-notes/export` (complete, total
   stated, **share links never included** — a share token is a
   secret) and `POST /quick-notes/import` (additive, confirm-first,
   dedupe on title/body/pinned, invalid skipped+counted, imported
   notes start unshared, 500-note file cap stated).
4. **Goals/tasks/drafts paged honestly**: `GET /goals`, `/tasks`,
   `/goals/{id}/tasks`, `/projects/{id}/tasks`, `/email/drafts` all
   take limit/offset and return exact `total`/`has_more`. Tasks gain
   a server-side `status` filter composing with open-only/goal/
   project/search (one SQL path; open-task search no longer filters
   in Python after fetching everything). Goal task counts come from
   one grouped query per page instead of one query per goal. UI:
   "Show more goals/tasks/drafts/project tasks" with "Showing X of
   Y"; the tasks view now filters on the server, so a page is never
   filtered after the fact.

Shape: routes 1,323 → 1,326 (+3, §13.2 rows added, drift pin
re-based with reason), route modules 111 unchanged, tables 182
unchanged, Alembic 64 unchanged, frontend JS 155 unchanged (all
touched modules lazy-loaded; first-load untouched), test files 462
on this branch. No new tools (still 65), no agent surface change —
imports are user file actions with a confirm, like other recovery
paths.

## Evidence

- Failing-first: `tests/test_p19_everyday.py` failed on life search
  (query ignored) → **6 passed** (life literal-% search/note/category,
  due sort with no-date last, paging exactly-once, 422s; summary
  20-shown/25-total, export total, cross-account import round-trip
  preserving done/amount, re-import dedupe, invalid counted, wrong
  format + 5,001 cap refused, unauth refused; notes paging pinned-
  first, export carries no share data, import dedupe/unshared/
  invalid; goals paging + grouped counts, task status filter,
  goal/project task paging; drafts paging + search; frontend plain
  labels).
- Neighbours: P8 life + P8 gap2 + P7 email + drift + new together
  22 passed with 2 failures, both resolved — drift pin re-based
  1,323 → 1,326 (then drift + P15 capability **8 passed**), and the
  email triage failure was a `/dev/shm` disk-full artifact from
  parallel workers (P12 capability + deep-knowledge goals/tasks +
  that email test rerun **7 passed**).
- Gates: frontend **155/155 parse+link**, design-slop **0 FAIL /
  1 deliberate WARN**, `count_docs_numbers.py --check-arch` exit 0
  (endpoint rows 1,326), ruff clean on new tests + `life_data.py`,
  `life_routes.py` back to its 12-finding baseline (house TID252
  class), goals 18 vs 19 at base, other touched backend files at
  their baseline counts.

## Honest leftovers

- Import dedupe is content-based: two genuinely identical shopping
  entries ("Milk" twice, same everything) import as one. Deliberate
  — the alternative duplicates everything on every re-import.
- Life summary now reads all of the owner's entries (exactness over
  the old silent cap); single-person scale, shown lists still capped.
- Goals/tasks/drafts default pages are 100/100/50 — a caller that
  ignores `has_more` sees a page, not everything; every Sangam UI
  surface now shows the total and a Show-more path.
- Projects list itself remains unbounded (name-sorted, searchable);
  paging it would change the project picker contract — left for a
  batch that owns that surface.
- No bulk actions (multi-select done/delete) yet for life/notes/
  tasks; imports are whole-file, not per-row selectable.
