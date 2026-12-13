# P12-STRESS — stress/edge + everything-functional hunt (Phase 12)

Branch `p12/stress`, base `92bd8167`. Counts unchanged: 729/4/0.
No push, language held, flagged decisions untouched.
RESUME/CODEX/CHANGELOG/ARCHITECTURE untouched (coordinator
consolidates — behaviour changes listed at the end).

## Method

Probed the surfaces previous stress passes (P6/P9/P10/P11) could not
see: diagram import/export at scale, document extraction of
zip-based Office files, every import type's malformed/huge shapes
(chat/foreign already capped in P7/P9; agent, workflow bundle,
distribution package, eval corpus, calendar, settings data-import
were not), deep-nesting corrupt JSON in the shared guards, backup
verify/prune on corrupt manifests, long-history data export, and the
calendar import/export controls. Failing-first:
`tests/test_p12_stress.py` (25 tests). Pre-fix evidence: timed probes
(mermaid 2,000-node chain 9.5 s and quadratic beyond; excalidraw /
plantuml 5,000 nodes >20 s timeout; the full new test file could not
finish pre-fix under the diagram cases) plus a subset run with
6 failures (deep-nesting guards, eval corpus, agent bundle, calendar
cap, backup verify/prune). All 25 pass after.

## Findings fixed

### P1 — hang / OOM / silent data loss

- **Diagram import was uncapped and quadratic**: layout +
  `verify_layout` pairwise overlap and per-pair findings meant a
  20k-node mermaid/excalidraw/plantuml import hung for minutes and
  could return millions of findings; a 20k-line junk file returned
  20k error rows. Import now refuses honestly past 2,000,000 source
  chars / 1,000 nodes / 2,000 connections, caps reported
  errors/warnings/findings at 100 + a summary line, caps labels at
  1,000 chars, and `verify_layout` skips the pairwise overlap check
  past 200 nodes with an explicit `overlap-skipped` finding (the
  60-node budget finding already fails verification there).
- **Diagram export canvas bomb**: supplied node geometry could
  declare a multi-billion-pixel canvas; PNG export would try to
  allocate it. Export now refuses past 1,000 nodes / 2,000 edges /
  64 MP canvas with an honest 422 (both SVG and PNG routes).
- **Draw.io entity expansion**: `<!ENTITY` declarations expanded
  inside the XML parser (billion-laughs). Refused before parsing.
  Extreme geometry (`x="1e999"`, excalidraw `1e999` / `10**400`)
  OverflowError'd out as a 500; now non-finite geometry degrades to
  grid placement with the existing warning. Excalidraw deep-nesting
  JSON RecursionError'd; now an honest import error.
- **Document extraction zip bombs + unbounded text**: a <1 MB .docx
  declaring 70 MB of XML was inflated whole; extracted text (stored
  in the DB, chunked and embedded for RAG) had no cap for any format,
  plain text was read whole from disk, PDFs extracted every page,
  XLSX rows joined every column, image OCR decoded before any pixel
  check. Now: zip-based formats (docx/pptx/xlsx) are refused from
  the central directory past 64 MB uncompressed / 2,000 members
  before inflation; extracted text caps at 2,000,000 chars with an
  honest truncation note in the text; plain text reads bounded;
  PDF caps at 1,000 pages with a note; XLSX caps at 50 sheets /
  256 columns with notes; image OCR refuses past 64 MP declared
  pixels (including Pillow's decompression-bomb refusal, reworded
  honestly).
- **Calendar import silently truncated at 2,000 events** — and a
  subscription sync then deleted every local event past the cap as
  "stale". `parse_ics` now raises an honest `CalendarError` past
  2,000 events (sync records the error and keeps existing events;
  import refuses whole). The import route also streams the body
  with a cap (413) instead of reading it unbounded before the 5 MB
  check, and malformed JSON is a 422, not a 500.

### P2 — 500s, fake state, silent drops, long-history cost

- **Deep-nesting corrupt JSON** RecursionError'd through the shared
  guards that exist precisely to degrade corrupt data:
  `jsonutil.loads_or`, `settings_blob.parse_settings_blob` (read
  degrades, write still fails closed), `json_store.read_json`,
  eval-corpus parsing (+ `_history_text` recursion depth cap),
  distribution package checksum, workflow-bundle checksum.
- **Import numeric extremes**: agent bundle `max_steps: inf`
  OverflowError'd, `cost_budget: NaN` stored a fake budget, and
  `system_prompt` was unbounded (now capped at 100k with a reported
  warning; `clean_str_list` scan bounded and scalar-only).
  Distribution package agent items had the same inf/NaN holes.
  Workflow bundle definitions over 2,000,000 chars are refused
  honestly (node count was capped, config size was not).
- **Distribution notebook import silently dropped** notes/sources
  past the 200 caps and invalid ones; drops are now reported in
  `skipped` with counts and reasons.
- **Settings data-import** let allowlisted non-schema keys
  (`accountSystemPrompt`, `userVariables`, …) park megabytes in the
  settings blob every read carries, and echoed unbounded skipped-key
  lists. Now capped: 200 keys, 100k chars per value, 500k total,
  honest 422.
- **Backup verify/prune on corrupt manifests**: non-dict / deeply
  nested manifests crashed verify and — worse — retention prune,
  turning a verified backup into a recorded failure. Manifest
  `files`/`database` paths could also point verify outside the
  backup folder (hash/copy of arbitrary paths). All guarded;
  escaping paths are reported as problems, never followed.
- **Long-history data export** loaded every message into memory
  with one query per chat. Now chat metadata once + one joined
  streaming query, JSON emitted in 64 KiB chunks, identical shape
  (empty chats preserved, owner scope pinned by test with
  31 chats / 600 messages).
- **Calendar import/export controls** threw uncaught on failure: no
  toast, and the file input kept the refused file so re-picking it
  did nothing. Both now report errors honestly; the input resets in
  `finally`. (Click-sweep slice: calendar import/export; no browser
  in this subagent — pinned statically + `node --check`.)

Verified already-good (pinned, not changed): `json_store`
disk-full during `atomic_update` preserves the original file and
leaves no tmp; foreign-chat/chat import caps (P7/P9); offline
provider behaviour (covered by existing ollama-unreachable tests);
memory recall at 10k (P6); chat list/history paging.

Credential scrub: no new surface echoes credentials; new error
messages carry counts/sizes only, never file contents or keys.

## Evidence

- `tests/test_p12_stress.py`: **25 passed** (isolated runner,
  cached embeddings, `/dev/shm/sangam-p12-stress`).
- Neighbours isolated: p3_10 diagram + stab12 + document + p7_8
  calendar + p7_14 distribution + p8_pref1 + opt9 json_store +
  stab11 jsonutil + p3_74 backups — first run 230 passed / 6 failed
  (all six the OCR pixel check vs mocked PIL), delta re-run of
  p12 + document **154 passed**, so all 236 pass. Prior stress
  files p9 + p10 + p11: **77 passed**.
- `node --check` clean on calendar.js; ruff clean on the new test
  file (backend files carry pre-existing ruff counts, untouched).

## Honest leftovers

- Diagram import cap (1,000 nodes) refuses legitimately huge
  diagrams that previously imported with invalid verification;
  the message says to split. Export cap likewise.
- Extracted-text cap (2M chars) truncates very large documents'
  RAG indexing with an in-text note; the original file is untouched
  and downloadable. Zip guard refuses Office files expanding past
  64 MB even when benign (media-heavy decks) — message says split.
- Calendar feeds/imports over 2,000 events now fail honestly
  instead of partially importing; a >2,000-event subscription will
  keep its previously synced events and report the error until the
  feed is split. Behaviour change worth a changelog line.
- No browser probe (subagent has no live browser); calendar
  control fix is statically pinned. Milestone sweep should click
  calendar import with a malformed file once.
- Global request-body cap still absent for ordinary JSON routes;
  the import surfaces found unbounded are now individually capped.

## Coordinator updates needed (RESUME / CODEX / CHANGELOG)

- RESUME: P12-STRESS landed on `p12/stress`; bounds above
  (diagram 1k nodes/2M chars/64 MP export, extraction 2M chars /
  64 MB zip / 64 MP OCR, calendar 2,000-event honest refusal,
  data-import caps, streaming data export). Counts 729/4/0.
- CODEX_PROGRESS: batch entry with P1/P2 list and evidence
  (25 new tests; 236 neighbour set; 77 prior-stress).
- CHANGELOG: behaviour changes — calendar import/subscription
  over 2,000 events refuses instead of truncating (and no longer
  deletes past-cap synced events); diagram import/export caps;
  document extraction truncation note + zip-bomb refusal;
  settings data-import size caps; calendar import/export error
  toasts.
