# FIX22-SPEED — speed / performance / memory (worker)

Base `90cf86ae` (fix21 seam), branch `fix22-speed`, worktree
`sangam-fix22-speed`. Phases stopped, no new features, no push/ZIP.
Owner-confirmed speed + mobile protected: no composer/chat-path
change, no CSS/JS change. First-load pin unchanged 449,803 B gz,
budget 455,000 unchanged.

## Defect groups (6)

Interleaved old-vs-new seeded probes on the throttled VM (median
of 6; parallel workers, so timings are relative — query/byte
counts exact), payloads pinned by `tests/test_fix22_speed.py`.

1. **Blind preferences hydrated every vote whole.** Summary and
   decayed weights loaded all votes (prompt + models_compared
   included) on every routing selection: 20,000 votes
   **~519/~557 → ~22/~40 ms** with two grouped counts and one
   SQL decay aggregate (`power(0.5, age/30)`, future/NULL dates
   clamp to age 0, self-votes count win+loss). Prompt never
   selected (query-count pinned).
2. **Provider-key selection hydrated every pool row whole.**
   `get_db_keys`/`list_linked_providers` (plan-pill poll) loaded
   every row incl. encrypted blob + label to pick one key per
   provider: 2,000 keys **~32 → ~19 ms** with light-column
   chosen selection + chosen-only ciphertext fetch, decrypting
   only chosen keys (healthy-first, all-benched primary, corrupt/
   empty omission pinned). Catalogue + provider-status
   fingerprints now hash chosen ciphertext instead of decrypting
   a key per provider (~0.19 ms/Fernet decrypt) to earn a cache
   hit; status decrypts only on a miss. A corrupt/empty chosen
   key may enter a fingerprint where keys would omit it — that
   only costs one reprobe, never a wrong catalogue.
3. **Weekly recap hauled the whole week into dicts.** Every run
   + approval row became a Python dict for the pure fold:
   20,000 runs **~427 → ~71 ms** with one grouped aggregate
   (status/kind/model/day), a longest-run limit-1 query, and
   grouped approval counts. Payload pinned field-by-field
   against the pure `weekly_recap` fold (empty status/kind =
   "unknown", negative tokens/cost clamp, corrupt steps = 0,
   first-seen tie breaks).
4. **kb_status materialised every file as a dict, walked 5x.**
   20,000 files **~175 → ~130 ms** single-pass fold (counts +
   first-50 lists only); the 503 index check now runs before
   the file query. Streaming rows measured slower (~368 ms)
   and was rejected.
5. **Settings poll parsed+migrated+serialised to earn its 304.**
   Every 30 s the whole blob (100 KB cap, custom CSS included)
   was parsed, migrated, and canonical-serialised for the ETag:
   0.45 ms at cap. The payload is a pure function of the raw
   blob, so a raw-blob hash (0.10 ms) is the validator and an
   unchanged poll answers 304 before any of that work; light
   column select instead of the full preference entity. A
   migration response keeps the pre-migration validator, so the
   next poll still gets one full `migrated=False` body.
6. **Quota snapshots accumulated unbounded.** `_store` keyed by
   (account, provider) from routing attempts grew for the
   process lifetime; now a 512-entry LRU (eviction only loses a
   stale quota hint, routing reads it as unknown).

Prototyped and rejected, honestly: analytics SQL aggregation
(chat usage / model performance / stream health). SQLite
re-parses the properties blob per `json_*` call, so both the
grouped aggregate and extract-once streaming measured slower
than the Python `json.loads` fold interleaved (chat ~4,420 old
vs ~4,609 SQL under load; extract-fold ~1,789 vs ~1,973). That
fold stays; the P17 note stands.

## Tests

- `tests/test_fix22_speed.py` 7 passed — isolated
  `--cached-embeddings --scratch-dir /dev/shm/sangam-f22sp`.
- Neighbours isolated: fix22 + fix21-speed + ambient (P3-72) +
  blind compare (P3-35) + settings API + quota routing (P3-26)
  59 passed; providers + provider-key scoping + fix18/fix20
  speed 99 passed, 2 failed — one was ours (status-cache test
  seam, fixed by patching `chosen_key_ciphertexts` + cache reset
  in `test_providers.py`/`test_fix6_speed.py`, then 17 passed),
  one pre-existing at base `90cf86ae` (OAuth callback scoping,
  verified failing on the untouched base worktree).
- Ruff: touched files 217 = base, test file clean.

## Honest remaining

- Owner laptop/phone retest pending after a push he instructs;
  rounds 9-22 local only. No zero-defect claim.
- Cold local-model first reply still seconds-scale; composer
  two-row breadth unchanged (UI workers).
- Analytics folds still stream + parse every event row in the
  window (SQL aggregation measured slower, see above); a
  covering index or pre-aggregation would be a schema change
  for the seam to weigh.
- 4 Partials stay Partial; wake word not shipped.
