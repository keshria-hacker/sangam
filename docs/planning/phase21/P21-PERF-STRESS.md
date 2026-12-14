# P21-PERF-STRESS — cold start measured + stress/edge (Phase 21)

Branch `phase21/perf`, base `fd52bdd6`. Counts unchanged: 729 / 4 / 0.
Language held, flagged decisions untouched, no push/packaging/merge.
No route/table/Alembic change. Shared machine, so CPU times are
quoted, not wall times. (Note: the worktree was removed externally
mid-batch and recreated from the branch; all edits reapplied and
re-verified, measurements below are from the original runs.)

## Profiled first (before)

- **Cold start**: `import backend.main` ~4.0 s CPU median, RSS
  ~148 MB, breadth-bound as recorded in P20. Inside route
  registration, FastAPI `analyze_param` ran 4,312 times (0.53 s
  CPU) for 3,011 distinct (name, annotation, default, is-path)
  definitions — 1,301 repeats (auth header, `limit: int = 50`
  shapes), each re-running `create_model_field`. P20 cached shared
  dependants; the params themselves were the remaining repeat.
- **Everyday JSON→CSV quadratic**: output fields collected with
  `key not in fields` list scans. 8,000 distinct keys in a 95 KB
  paste (cap is 2M chars) cost **0.60 s CPU**, quadratic — near
  the cap it hangs for minutes on a weak laptop.
- **Feed extraction quadratic + discarded work**: category/
  attachment dedupe used list scans (one RSS item, 8,000
  categories, 223 KB: **0.46 s CPU**; Atom same shape), and
  entries past the 100 cap were fully built then discarded
  (20,000-item feed at the 2 MB body cap: 0.72 s CPU). JSON Feed
  tags/attachments likewise built fully before slicing.
- **Deep-nesting crash**: everyday format tools parsed (or
  refused) deeply nested JSON/XML, but pretty-printing raised
  `RecursionError` out of the `{ok, error}` contract (JSON depth
  1,500 indent dump; XML depth 1,500 `ET.indent`).
- **LAN cert pair not atomic**: regeneration wrote key then cert
  in place; disk-full/crash between them left a mismatched pair
  (TLS dead on restart), and the private key sat at default
  permissions until a chmod after both writes. OpenSSL fallback
  wrote directly over the live pair too.

## Findings fixed (failing-first)

1. **Parameter-analysis cache** in `field_adapter_cache` (same
   guarded surface; kill switches `SANGAM_ANALYZE_CACHE=0` for
   this cache, `SANGAM_FIELD_CACHE=0` master): keyed by (name,
   annotation, default, is-path); scalar defaults by (type,
   value) — float by repr so `-0.0` ≠ `0.0`, `True` ≠ `1` — all
   other defaults (`FieldInfo`/`Depends`/mutable) by identity
   with a strong reference held, so no recycled-id collision and
   a `FieldInfo` under a different name misses as stock re-derives
   its alias. Hits return a shallow `ParamDetails` copy sharing
   the `ModelField` (same sharing P20 gave dependency params;
   FastAPI mutates fields only inside `analyze_param` itself).
   Failures never cached. Interleaved A/B, 9 pairs order
   alternated: import CPU median **3.97 s → 3.86 s**, mean
   4.02 → 3.93 s, RSS unchanged, 3,011 param entries, OpenAPI
   byte-identical (sha256 prefix `5ce5354c`, 2,330 paths).
2. **Set-backed field collection** in JSON→CSV, first-seen order
   exact: 8,000 keys 0.60 s → **0.007 s CPU**.
3. **Feed dedupe set-backed and cap-aware** (RSS/Atom categories
   + attachments, JSON Feed tags/attachments; first-20/first-10
   distinct semantics exact) and **entries built only to the
   100 cap** with the true total passed for the honest warning
   (RSS/Atom/sitemap/OPML/JSON Feed): 8,000 categories
   0.46 s → **0.025 s CPU**; 20,000 items 0.72 s → **0.077 s**.
4. **Honest deep-nesting refusal** in `format_data`:
   `RecursionError` from pretty-printing returns the same
   `{ok: False}` shape as the parse-time guard.
5. **Atomic LAN cert pair**: both halves written + fsynced as
   tmp files beside the pair (key created `0o600` from the first
   byte), renamed over the old pair only when both are complete;
   OpenSSL fallback generates into tmp files likewise. Any
   failure before the renames leaves the old pair byte-identical
   with no tmp litter.

## Evidence

- New `tests/test_p21_perf_stress.py` 12 tests (failing-first:
  7 failed / 5 guards passed pre-fix — param-cache sharing +
  identity, to_csv timing, feed timing, deep-nesting, cert-pair
  failure; exact-semantics pins for field order, dedupe/caps,
  honest feed total, bool/int and path/query non-collision,
  errors-not-cached, kill-switch subprocess).
- Neighbours isolated (`--scratch-dir /dev/shm/p21perf`): new +
  P20 perf + P10 field-cache **34 passed**; everyday P18/P19/P20
  + extract P17/P18/P20 + LAN batch6 **88 passed**.
- Ruff: new test file, `field_adapter_cache.py`, `web_extract.py`
  clean; `everyday.py`/`lan_pairing.py` carry only pre-existing
  backlog findings.

## Honest leftovers

- Cold start remains breadth-bound ~3.9 s CPU; the remaining
  repeats are distinct definitions (3,011 params, 269 dependants,
  848 adapters) — further wins need lazy-route architecture,
  not attempted.
- Cert pair swap is two renames: a crash in the microseconds
  between them can still mismatch the pair (no failure point
  remains between them; both files are complete on disk first).
- Spreadsheet varied-2-D-range aggregates (P20 leftover) stand:
  exact float/error order forbids prefix subtraction.
- No browser probe (subagent has no live browser); no frontend
  change in this batch.
