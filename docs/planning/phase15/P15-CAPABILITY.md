# P15-CAPABILITY — older things stay findable

Branch `p15-capability`, base `d799a663` (Phase 14 complete).
Counts stay **729/4/0**; the 4 Partials stay Partial. Language held,
flagged decisions untouched, email never auto-sends, local only,
coordinator merges. No new routes (shape stays 1,303); existing
list endpoints gain search/paging parameters only. All no-AI:
every fix works on a weak laptop with no provider.

## Recorded P14 leftovers closed

1. **Saved-diagram picker** listed only the 50 most recent diagrams.
   The backend already had `q`/`offset`/pagination; the Diagrams tab
   now has a search box (name + words inside the diagram,
   `search_content=true`), Load more, and an honest status line
   ("Showing X of Y", "No saved diagrams match that search.",
   load-error state). Saving/copying clears the search so the new
   diagram is visible and selected.
2. **Moving a memory into a chosen chat from Settings** was not
   offered (backend already accepted a visible `chat_id`, 404 for
   invisible). Settings memory edit now always offers "One chat"
   with a chat picker plus server-side chat search (`GET /chats?q=`)
   so an older chat is findable; saving without a chat is refused
   in plain words ("Pick a chat first") before any request.

## Audit: notes/calendar/email/files/research/memory/projects/goals/tasks

Checked and **not** gaps (already search + paginate, not repeated):
email messages/drafts, files. The same capped-list pattern was
verified in five more places and closed as one coherent set:

3. **Research history** stopped at 50 jobs. `GET /research/jobs`
   gains `limit` (1–50) / `offset` with exact `total`/`has_more`;
   search composes with paging. UI: "Load older research" + count.
4. **Notes attach picker** stopped at the 100 most recent notes and
   `GET /notes?q=` treated `%`/`_` as wildcards (searching `%`
   matched every note). Wildcards are literal now; `offset` +
   `total`/`has_more` added. Picker gains search + Load more;
   ticked notes stay ticked across searches/pages.
5. **Projects** had no search at all. `GET /projects?q=` matches
   name + instructions (case-insensitive, wildcards literal),
   composing with archived/shared scoping. Search box in the
   Projects workspace; a search never silently deselects the open
   project, and save/import clears the search.
6. **Goals/tasks** had no search at all. `GET /goals?q=` and
   `GET /tasks?q=` match title + description, composing with
   open-only/goal/project scoping (never widening it). One search
   box in the Tasks view filters both lists; a matching task still
   names its goal even when the goal does not match.
7. **Calendar search** showed 50 matches and its total capped at
   the 200 fetched rows. `limit`/`offset` page the ordered
   (upcoming-then-past) matches, `total` is an exact count,
   `has_more` added. UI: "Load more matches (showing X of Y)".

All owner-scoped exactly as before; unknown/out-of-range paging is
an honest 422. Agent-drivable already through the same list
endpoints; no new tool, catalogue unchanged (62).

## Evidence

Failing-first `tests/test_p15_capability.py` (6 tests): research
pagination, notes literal-wildcard + offset, projects search,
goals/tasks search, calendar offset + exact total, frontend
surface pins. (First run was interrupted by `/tmp` filling under
parallel Phase 15 batches — 1 genuine frontend-pin failure, 5
disk-full errors; re-run after implementation is the evidence.)

- New: **6 passed**.
- Neighbours: P14+P13 capability + calendar + docs-routes-drift
  **20 passed**; batch9-memory-research **15 passed**. (One combined
  neighbour run timed out at 540 s under parallel-batch load with
  31 dots and no failures; discarded and re-run in halves, green.
  Later runs used a workspace scratch dir because parallel batches
  filled the 512 MiB `/tmp` tmpfs.)
- Frontend modules **155/155** parse + link.
- Design-slop **0 FAIL / 1 WARN** (SLOP-07 deliberate).
- Ruff clean on the new test file (backend backlog pre-existing).

## Leftovers

- Calendar search resolves occurrences from at most 1,000 fetched
  matching series; beyond that `total` stays exact but the tail is
  not pageable. A single person searching one word past 1,000
  matching series is the accepted bound.
- Settings memory list still shows the first 30 (search narrows
  server-side); memory storage is Chroma-backed with post-filtered
  scope/status, so honest paging needs a store-level change, not a
  route parameter — recorded, not faked.
- Live legs unexercised (no keys/device/mailbox); white-box/
  black-box and push still gated.
