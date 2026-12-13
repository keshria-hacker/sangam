# P14-CAPABILITY — recorded capability leftovers + next daily-driver gap

Branch `p14-capability`, base `0f97c889` (Phase 13 complete).
Counts stay **729/4/0**; the 4 Partials stay Partial. Language held,
flagged decisions untouched, email never auto-sends, local only,
coordinator merges. Routes 1,302 -> **1,303** (+1; ARCHITECTURE
§13.2 row + drift pin updated in-batch, coordinator reconciles
across Phase 14 branches).

## Decision: diagram save-as-new needs no new persisted entity

Recorded leftover since Phase 12: "diagram save-as-new (no persisted
entity)". Verified on the tree: a saved diagram already **is** a
persisted, versioned artifact (`POST /artifacts`, type `diagram`,
owner-scoped, version history, listable by type). A separate diagram
table would duplicate artifacts (ownership, versions, export,
search) for no user gain. **Decided on the merits (standing
delegation): no new entity.** The real gaps were in behaviour:

- every Save created another indistinguishable "My diagram";
- no name field, no reopen inside the Diagrams tab, no copy.

Closed instead with save-as-new semantics on the existing entity:

1. `POST /artifacts/{id}/duplicate` (201): copies the **latest**
   version as the copy's own version 1, keeps type/language, title
   `"<title> copy"` or a given name (blank name 422). Version
   history, reproduce manifest, render-check verdict and share
   links do **not** carry over — the copy is a new document.
   Another account's artifact is the same 404 as missing. This
   also gives documents/sheets/slides/posters save-as-new.
2. Diagrams tab: name field; **Save** updates the opened diagram
   (new version, `expected_version` guard) or creates the first
   save; **Save as new** always creates a fresh saved diagram
   (`"<name> copy"` when the name is unchanged); **Open a saved
   diagram** picker + Open (unsaved-source confirm) + Copy
   (duplicates the saved diagram, editor untouched). Loading a
   template/import clears the opened link so Save cannot silently
   overwrite the previously opened diagram; brand-apply keeps it.

Agent-drivable already: `create_artifact` / `list_artifacts` /
`get_artifact` / update tools cover save-as-new for any model; no
new tool, catalogue unchanged (62).

## Other recorded leftovers closed

3. **Research search beyond the question** — `GET /research/jobs?q=`
   now also matches report text, learnings and sources
   (case-insensitive, wildcards literal, owner-scoped, before the
   50 cap). UI placeholder says so.
4. **Files name-descending sort** — `sort=name_desc` (Z to A,
   case-insensitive, offset paging; cursors stay newest-only) +
   "Name (Z to A)" option.
5. **Memory edit kind/scope** — `PUT /memory/{id}` accepts `kind`
   and `scope` (+ `project_id`/`chat_id`), Literal-typed so unknown
   values 422 instead of silently coercing. Scope is a privacy
   boundary, so create rules apply unchanged: project scope needs
   an owned project (else 404, same as missing), chat scope needs
   a visible chat (no chat_id 422, invisible chat 404), moving to
   personal clears the project link, re-pointing a project memory
   obeys the same ownership rule. Settings edit box gains plain
   Kind (Fact/Event/How-to) and Used-in (Everywhere/One project/
   One chat when already chat-scoped) pickers; the project picker
   appears only for project scope. Choosing a *different* chat is
   deliberately not offered in Settings.

## Next verified gap (outside office/automation)

6. **Email draft search** — drafts had no search at all (unbounded
   list, scroll to find). `GET /email/drafts?q=` matches subject,
   body and recipients (case-insensitive, wildcards literal,
   >200 chars 422) + search box in the Drafts panel with an honest
   no-match state. Searching never sends anything.

Checked and **not** gaps (already exist, not repeated): file
rename/move, quick-note copy/pin/search, calendar duplicate/search,
email message search syntax, note/artifact version history.

## Evidence

Failing-first `tests/test_p14_capability.py` (6 tests, all failed
before): artifact duplicate/save-as-new, research report/learnings/
source search, files `name_desc`, memory kind/scope (incl. foreign
project 404, chat-scope rules, unknown kind/scope 422), email draft
search, frontend surface pins.

- New + P13-CAPABILITY + docs-routes-drift: **14 passed**.
- Neighbours **77 passed** (batch9-memory-research + opt7-files +
  p7-9-email 29; batch7-diagrams + phase1-artifacts + memory 48).
  One earlier combined neighbour run timed out at 540 s under
  parallel-batch load with 36 dots and no failures; discarded and
  re-run in two halves, both green.
- First-load wire unchanged at 447,656 B gz (feature modules are
  lazy; budget <455,000 B). Ruff clean on the new test file.
- Frontend modules **155/155** parse + link
  (`node --experimental-vm-modules scripts/check_frontend_modules.mjs`).
- Design-slop **0 FAIL / 1 WARN** (SLOP-07 deliberate).

## Leftovers

- Saved-diagram picker lists the 50 most recent diagrams (artifact
  list cap); older ones remain reachable in Create → Documents.
- Memory scope: moving a memory *into* a chosen chat from Settings
  is not offered (chat choice belongs in that chat); backend
  accepts a visible `chat_id`.
- Research search matches stored JSON text for learnings/sources,
  so a term inside a source URL also matches — acceptable, it is
  the user's own source.
- Live legs unexercised (no keys/device/mailbox); white-box/
  black-box and push still gated.
