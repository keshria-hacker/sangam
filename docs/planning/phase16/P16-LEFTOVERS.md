# P16-LEFTOVERS — Phase 15 recorded leftovers closed

Branch `phase16/leftovers`, base `1f35f0e8` (Phase 15 COMPLETE).
Counts stay **729/4/0**; the 4 Partials stay Partial. Language held,
flagged decisions untouched, email never auto-sends (still NO send
tool), local only, no push, no merge (coordinator merges).
Shape: routes 1,305 -> 1,306, schema settings 133 -> 135, agent
tools 62 -> 63, test files 440 -> 441. Tables/Alembic/JS unchanged.

## Decisions (delegated, on merits)

1. **Files/email FTS Settings toggle.** Per surface, as P15 shipped
   it: "Faster file search" / "Faster email search" in Settings →
   Privacy & Data (`filesFastSearch` / `emailFastSearch`, default
   off). Plain language first with the honest measured disk cost
   (~16 MB for 500 files, ~36 MB for 5,000 emails, roughly as much
   again as the indexed text); the env var is named at the end of
   the description (developer depth one click deeper). The index is
   installation-wide, so any account opting in turns it on and it
   drops only when no account wants it (LAN-toggle precedent).
   Saving applies immediately — build/drop before the save answers,
   response carries `fast_search` {enabled, ready, source} per
   surface — so the switch never lies. Startup
   (`ensure_perf_indexes`) re-reads saved toggles. An explicitly set
   env var (on OR off) is the operator override and wins over
   Settings; unset/unrecognised defers to the toggle, so
   `SANGAM_FILES_FTS=1` keeps working exactly as before and `=0`
   is now a real kill switch over a saved opt-in.
2. **Calendar search tail.** Ordering is by resolved occurrence, so
   every match must resolve before paging: the 1,000-row fetch cap
   is gone, lightweight columns only (no description bodies).
   `total` now counts pageable (resolved) matches — a series with
   every date excepted no longer inflates it — and id breaks ties
   so pages never repeat or skip. UI Load-more already existed.
3. **Settings memory paging.** Store-level, not faked:
   `list_memories_page` scans matching metadata in batches of 500
   (documents fetched only for the page), post-filters
   scope/project/status, sorts last-accessed desc with id tiebreak,
   returns exact total. `GET /memory` gains `offset`; the list
   response shape is unchanged for existing callers, paging truth
   rides in `X-Sangam-Total` / `X-Sangam-Has-More` headers (ranked
   search has no honest total, so only has-more there; search pages
   by over-fetching one past the page, widening when a status
   post-filter starves it, bounded at 1,000). Settings UI: "Load
   more memories" + "Showing X of Y"; edit-cancel restores the row
   in place instead of collapsing opened pages.
4. **Agent tool for local photo edits.** `edit_photo` (63rd tool):
   same deterministic Pillow vocabulary as `POST /image/edit`
   (brighter/contrast/vivid/sharpen/blur/±N%, rotate/flip, black
   and white, square/aspect crop, resize, convert jpg/png/webp,
   pixel art), no provider, no spend. Source is exactly one of
   `media_id` (own media, owner-required) or `file_id` (own/legacy
   uploaded file, reads never claim); another account's photo is
   "Photo not found". The edit saves as a NEW owned media copy with
   recipe; the original is never changed. Ask-tier
   (`PERMISSION_MATRIX` + `DEFAULT_APPROVAL_TOOLS` +
   `requires_confirmation`), ordinary-create chat behaviour (runs
   live with visible "Editing your photo" activity + result card,
   edited image attaches to the reply like generate_image; not
   delete/publish/spend, so no chat approval tray). Real undo:
   new owner-only `DELETE /media/{media_id}` (routes +1, §13.2 row
   + drift pin in-batch) deletes the copy; legacy ownerless media
   is 404 until claimed. Registered everywhere a tool must be:
   permission matrix, result schema, undo spec, capability
   vocabulary + explicit keywords + knowledge_search id companion,
   chat-agent list, tool audit (keep). Tool-count pins updated
   honestly 62 -> 63 (keep 59 -> 60). Email still has NO send tool.

## Evidence

- Failing-first `tests/test_p16_leftovers.py` (10 tests): first run
  failed on the missing toggle status (pre-implementation); final
  **10 passed** (toggle build/drop + persistence, env wins both
  ways, startup reads toggle, calendar 1,005-series page walk
  exactly-once + tail page, memory list paging exact total with
  scope post-filter, memory search offset, edit_photo registration/
  ask-tier/undo descriptor/no-email-send, handler owner scope +
  original kept + media delete undo, file_id source, frontend
  wiring pins). Intermediate runs hit parallel-batch `/dev/shm`
  exhaustion and a corrupted cached-embedding model; re-runs green.
- Neighbours: P15 perf/capability/creative + result schemas +
  permission matrix + docs-routes drift **32 passed**; P9/P10
  agent-live + settings API + export/import (settings drift)
  **51 passed**; P8 memory + memory-plus + P3-21/P3-59 layering
  **94 passed**.
- Frontend modules **155/155** parse + link;
  `count_docs_numbers.py --check-arch` exit 0 (endpoint rows 1,306,
  test files 441); ruff clean on the new test file, no new findings
  on touched backend files vs base.

## Honest leftovers

- Toggling fast search on a large library blocks that one Settings
  save for the one-time index build (measured ~7-11 s at the P15
  large scale); deliberate — the switch answers truthfully. Turning
  off frees pages for reuse; the DB file shrinks only after VACUUM.
- Calendar search resolves every match per request (lightweight
  columns); a person with tens of thousands of matching series pays
  that scan — correct paging was chosen over a bounded wrong tail.
- Memory ranked-search paging re-runs recall per page (scores can
  shift if memories change between pages); list paging is exact.
- `edit_photo` edits one instruction per call (same as the route);
  chained edits re-run on the edited copy. Legacy ownerless media
  must be claimed before the agent can edit/delete it.
- Live legs unexercised (no keys/device/mailbox); white-box/
  black-box and push still gated on Abhishek's approval.
- Pre-existing at base, untouched here: `test_p12_perf.py` icon
  subset pins fail (`fa-spinner` unused after the Phase 15 design
  batch removed generic spinners; subset manifest stale). The
  first-load budget test in the same file passes.
