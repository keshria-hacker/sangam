# P15-OFFICE — Track-changes-lite: review changes between saved versions

Base `d799a663` (Phase 14 complete), branch `p15-office`. Counts stay
729 / 4 / 0. No AI needed; language held; flagged decisions untouched;
local only, no push. Closes the P14-OFFICE deferred leftover
(track-changes-lite) plus one verified daily gap (document word count).

## Decision (delegated, on the merits)

Inspected the model first: artifacts are immutable whole-content
version snapshots (`Artifact` + `ArtifactVersion`), with a raw unified
`/diff`, History view, restore-as-draft with undo, and Markdown-source
documents (`doc`/`spec`). There is no live suggestion markup in the
editor and no co-editing, so building Word-style in-editor tracked
typing would mean a new persisted suggestion model inside content —
sprawl that risks corrupting documents for a single-person app.

The honest, daily-usable lite version is therefore **review between
saved versions**, which is also how the work actually happens here
(you or an agent save a new version; you review what changed):

- **Compare** an older saved version with the version on screen:
  readable Added / Removed / Changed cards (not raw diff), with
  word-level green/red segments inside a changed line.
- **Keep or undo each change** individually, or Keep all / Undo all.
  Plain words first; no fake controls — every button changes the
  reviewed text deterministically. Hunks partition both texts, so
  keep-all reproduces the newer version and undo-all the older one
  byte for byte (tested, including no-trailing-newline).
- **Use reviewed text as draft**: applying decisions saves nothing.
  The result lands in the editor draft with an Undo banner (the
  restore-as-draft mechanism, generalised); Save creates a new
  version. History is never rewritten. A dirty draft asks before
  being replaced.
- **Word export with real tracked changes**: `w:ins` / `w:del` +
  `w:delText`, paragraph-mark insertion/deletion for whole lines,
  `w:trackRevisions`, author "Sangam" — Word's own Accept/Reject
  works on the file. Honest limits stated in the export note: this
  review copy is line-based, tables/code appear as plain lines,
  footnote markers stay as written. Tracked marking is Word-only
  (other formats refuse plainly, 422).
- Documents/specs only: line-hunk undo on sheet/slides JSON could
  produce an invalid workbook/deck, so other types refuse plainly
  instead of offering a control that can break the file. Bounds
  mirror the existing diff endpoint (128,000 chars / 1,500 lines per
  version) with a plain refusal pointing at History.
- Extra gap closed: the document editor had no word count (Writing
  Studio did). Live "N words" in the document toolbar, updates as
  you type.

## What landed

- `backend/track_changes.py` (new, pure stdlib difflib): line hunks,
  word segments (punctuation-aware tokens; huge blocks fall back to
  whole-block removed/added), `apply_decisions` with unknown-id /
  bad-value refusal.
- `api_routes/artifacts_routes.py`: `GET /artifacts/{id}/changes`,
  `POST /artifacts/{id}/changes/apply` (draft only, owner 404,
  doc/spec 422) — routes 1,303 -> 1,305, ARCHITECTURE §13.2 rows +
  drift pin in-batch. Export gains `tracked_from_revision_id` /
  `tracked_to_revision_id` (exact reviewed pair; without the latter
  the draft/latest text is the newer side).
- `backend/document_export.py`: `export_tracked_docx` (real
  w:ins/w:del, heading/list styles per line, honest note; ASCII note
  because it rides an HTTP header).
- Frontend: `revision_diff.js` gains `wireChangeReview` (cards,
  keep/undo toggles with aria-pressed, counts, Word download);
  `hub.js` Review changes button + panel + word count + reviewed-
  draft undo banner; calm paper CSS (success/danger soft tints,
  ins/del semantics). No new JS file (155 stays).

## Evidence

- `tests/test_p15_office.py`: 9 tests, failing-first 9/9 failed
  before implementation, then 9/9 passed — kinds/word segments and
  segment reconstruction, identical/empty, individual + all
  decisions byte-exact, limits, API review/apply with no history
  rewrite + other-account 404, documents-only 422, tracked Word
  export (w:ins/w:del/w:delText/trackRevisions, Word-only 422,
  bogus revision 404), frontend surface + word count.
- Neighbours: P14 office + docs-routes drift 12 passed; phase-1
  artifacts + document capability + P13 office 56 passed. (One
  combined run died on shared /tmp disk-full from parallel batches
  before collecting; re-run in groups green.)
- Frontend modules 155/155 parse + link; design-slop 0 FAIL /
  1 WARN (SLOP-07 deliberate); `--check-arch` exit 0 (1,305
  endpoint rows); ruff clean on new module/tests, no new findings
  in touched ranges of export/routes (pre-existing backlog stands).
- Browser visual check not run (no live browser in subagent); UI
  verified by surface tests and module link check.

## Honest leftovers / deferred

- No live in-editor suggestion mode (typing as tracked changes) and
  no comments on changes — deliberate, see decision. Review is
  between saved versions; unsaved typing is reviewed after a save.
- Change granularity is the source line: a re-wrapped paragraph is
  one Changed card (word segments inside it stay readable).
- Tracked Word copy: tables/code as plain lines, footnote markers
  literal, formatting beyond heading/list style not carried (the
  normal Word export remains the formatted one).
- Review panel compares against the version on screen; comparing two
  arbitrary older versions still uses History + raw Compare
  revisions in the saved-revision tab.
