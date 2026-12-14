# P13-STRESS — stress/edge/recovery hunt (Phase 13)

Branch `p13-stress`, base `0e00e50c`. Counts unchanged: 729/4/0.
No push, language held, flagged decisions untouched.
RESUME untouched (coordinator consolidates).

## Method

Re-probed the surfaces Phases 10–12 built or last touched —
spreadsheet/slides/poster normalisation, email MIME sync, calendar
recurrence/import, automation extract/template/history/file steps,
workflow-bundle credential scrubbing, the SSRF guard, backup
verify/prune, and skill-package archive install — with timed abuse
probes first, then failing-first tests
(`tests/test_p13_stress.py`, 22 tests). Pre-fix evidence: duplicate
31-char sheet name hung past a 5 s timeout; nested-multipart mail
RecursionError'd at depth 1000 (~2 s), 5,000-part mail took ~7.9 s,
a 20,000-recipient header ~10 s; bundle export leaked
client_secret/Cookie/URL-userinfo/bare-key/private-key shapes.

## Findings fixed

### P1 — hang / credential leak / silent data loss

- **Spreadsheet duplicate long sheet name hung forever**:
  dedupe appended a suffix then truncated to Excel's 31-char cap,
  reproducing the same name. The base is now shortened so the
  suffix survives. Column-width floods are scan-bounded and
  `int(inf)` widths degrade instead of OverflowError.
- **Email MIME abuse**: nested multipart (>32 declarations) and
  part floods (>500 delimiter lines) now raise an honest
  `ValueError` before parsing; sync/search count them in a new
  additive `skipped_malformed` field instead of silently dropping
  (and re-grinding) them every run. Header fields read raw header
  strings capped at 8,192 chars — `str()` on a policy.default
  address header was quadratic (20k recipients: ~10 s → ~0.02 s).
  Attachments past the stored 20 are no longer decoded.
- **User regex could hang the event loop**: automation extract
  step and check `extract_regex` ran stdlib `re` inline, where
  asyncio timeouts/pause/cancel cannot interrupt a catastrophic
  pattern. Both now go through a bounded helper
  (`resource_limits.user_regex_*`): pattern ≤1,000 chars, text
  ≤2M chars, ≤10,000 matches, 2 s budget — via the `regex`
  engine's real timeout when installed, else a daemon thread
  abandoned at the budget. Extract patterns are also validated
  (length + compiles) at save time.
- **Bundle/history credential scrub leaks**: prefixed names
  (`client_secret=`, `my_token=` — the old `\b` never matched
  after `_`), `Cookie:` headers, URL userinfo passwords,
  private-key blocks, and bare provider-key shapes (canonical
  `redact_secrets` set) all rode along in exported bundles and
  run-history snapshots. All scrubbed now; `{{template}}`
  references still survive, including mixed
  `Cookie: {{c}}; session=…` (scrubbed) vs
  `Authorization: Bearer {{key}}` (kept).
- **Template amplification + loop output + history snapshot**:
  repeated placeholders over one large output rendered without
  bound (placeholder expansion now capped at 8M chars, refused
  before building it; literal template text is definition-bounded);
  a loop's total rendered output is capped at 16M chars (200k-item loops
  unchanged); the history input snapshot claimed `truncated`
  while keeping the full megabyte input in every node's row —
  it now keeps keys + a 2,000-char preview.
- **Workspace file steps**: `file_read` loaded the whole file
  before slicing to 256 KB (now reads cap+1 and reports
  `truncated`); `file_write` truncated the previous file before
  writing (disk-full = data loss) — now atomic tmp+replace with
  cleanup, so a failed write preserves the original and
  concurrent writes never interleave.

### P2 — 500s, SSRF gaps, corrupt-data crashes

- **SSRF guard**: CGNAT shared space 100.64.0.0/10 passed as
  "public" (now `is_global` IANA test); invalid ports
  (`:99999`, `:0`), control characters/backslashes (parser
  ambiguity), and >8,192-char URLs are refused up front.
  Literal/resolved private, mapped-IPv6, decimal/octal/hex IP
  forms and DNS failure were already honest (re-verified).
- **Calendar extremes**: end-of-time starts OverflowError'd
  (payload, all-day, ICS duration — ICS now skips that event
  honestly and imports the rest); `interval`/`count` = inf
  OverflowError'd; EXDATE floods (50k in one event, ~1.3 s and a
  huge `recurrence_json`) are capped at 1,000 like COUNT;
  reminder/by-weekday floods are bounded before conversion.
- **Backup verify**: corrupt `table_counts` (int/str/list/null)
  crashed verify; a table named `a"b` false-failed; disk-full
  copying the snapshot to scratch raised instead of reporting
  `(False, detail)`; manifest size/file-list/problem list are
  bounded. Prune skips oversized manifests.
- **Slides**: duplicate slide/block ids (agent/import decks)
  made editor edits hit the wrong block — ids are now
  disambiguated deterministically, content preserved, decks
  that opened before still open.
- **Skill package archive**: zip bombs extracted before any
  check — member count (5,000) and total uncompressed size
  (128 MB) are refused from the central directory; backslash
  member names refused (Windows traversal shape).

Verified already-good (spot sweep, not changed): poster
starter/SVG export, multi-series chart + saved filter/print
area + CSV export, markdown deck round-trip, agent artifact
validation for poster/sheet/slides, poster/slide deep-JSON and
NaN/inf rejection, remote slide images never fetched server-side.

## Decisions (delegated, recorded here + CODEX + CHANGELOG)

- Abusive MIME is skipped-and-counted, not partially imported:
  a >500-part or >32-deep message loses its body rather than
  grinding every sync; `skipped_malformed` makes it visible.
- Regex budget is 2 s with an optional-engine design; no new
  dependency is required (`regex` is used only if present).
- Render/loop caps (8M expanded / 16M loop chars) refuse honestly instead of
  truncating silently; established 200k-item loops are inside.
- Duplicate slide/block ids are renamed, never refused.
- CGNAT is not public for SSRF purposes.

## Evidence

- `tests/test_p13_stress.py`: **22 passed** (isolated runner,
  cached embeddings, `/dev/shm/sangam-p13-stress`).
- Neighbours isolated, all passing: prior stress p10+p11+p12
  **76**; email+calendar **12**; automation p10+p11+p12+batch3
  **43** (one genuine batch-caused failure first — render cap
  broke the 2M-item loop pause test — fixed by capping only
  placeholder expansion, delta re-run 65 passed incl. new);
  sheet/slides/poster/office **50**; backups/package/performance/
  redaction/programmable-automations **96**; p9-stress +
  url-ingest + opt6 workflows **58 passed + 1 timing artifact**
  (`test_double_pause_posts_are_idempotent` event-order race
  under parallel-batch load; standalone re-run **1 passed**).
  Neighbour total **336 passed**.
- Spot sweep (function-level): poster starter+SVG, multi-series
  chart/saved filter/print area/CSV, markdown deck round-trip,
  agent artifact validation poster/sheet/slides — all clean.
- Ruff clean on the new test file; no new ruff findings in touched
  backend files (pre-existing counts untouched). Counts verified
  729/4/0 from FEATURE_TRACEABILITY.json.

## Honest leftovers

- DNS-rebinding TOCTOU remains: `validate_url` resolves, then
  httpx resolves again; pinning the validated address (with TLS
  SNI/hostname verification) is a larger change, not done here.
- Global request-body cap still absent for ordinary JSON routes
  (carried from P12); the surfaces found unbounded are capped.
- Abandoned-thread regex fallback burns one core until the
  pattern finishes when the `regex` engine is absent; the
  server stays responsive and the step fails honestly.
- No browser probe (subagent has no live browser); spot sweep
  was function/API-level. Milestone sweep should click poster/
  sheet/slides/automation controls once.
- Email caps refuse legitimately huge part counts (>500) and
  deep nesting (>32); both far above real mail, and the skip
  is counted in the sync result.
