# FIX6-SPEED — startup deferral, /models cache, earlier local-model warm

Branch `fix6-speed`, base `1b8391d9` (FIX5 seam). Phases stopped,
no new features/tools/settings/routes/tables, counts unchanged
729/4/0, no budget raised, no push. Parallel fix6 batches
contended the shared VM (load 1.4–13.6 during this batch), so
wall figures are labelled noisy and CPU (child rusage) +
interleaved A/B pairs are the evidence. Owner-laptop numbers are
not claimed from these. Local model: own Ollama on :11439,
`qwen2.5:0.5b` from `~/workspace/local-models`.

## Budget table (before → after)

| Measure | Before | After | Notes |
| --- | --- | --- | --- |
| Startup import `import backend.main` CPU | interleaved old median **3.011 s** (2.862/3.011/3.116) | interleaved new median **2.735 s** (2.670/2.735/2.866), **−0.28 s (−9%)**, every pair faster (−0.19/−0.28/−0.25) | wall medians 16.7 s → 11.1 s same pairs, contention-inflated, not claimed as laptop time. Earlier quieter baseline median was 2.627 s CPU — CPU drifts with VM throttling, hence paired A/B |
| Modules imported at startup | 972 new modules | **938 (−34)** | `backend.tools.builtin`, `tools.executor`, `hooks`, `vision`, `skills.registry`, `skills.router`, `security_guardrails` all absent after `import backend.main` (test-pinned in a subprocess) |
| `GET /models` | live probe of every linked provider per boot + picker open; slowest cloud catalogue/timeout gated the list; 304/0 B only saved bytes, not the probe | **30 s fresh cache → 0.1 ms hit** (stubbed 300 ms probe: cold 302 ms, fresh 0.1 ms); **120 s stale-while-revalidate** labelled `X-Sangam-Models-Stale: 1`, picker says "Showing the last loaded catalog while it refreshes."; **single-flight** (5 concurrent cold callers = 1 probe, 307 ms total) | per-user fingerprint = hashed own+env provider keys, Ollama/gateway endpoints, inaccessible set, mock state, combos/aliases settings — a key change is a new fingerprint and probes live at once. Unreadable fingerprint inputs fall back to live probe. Internal `list_models` untouched |
| `GET /providers` reachability | one live HTTP probe per linked provider + Ollama per boot/routing read | 30 s per-user cache, same hashed-key fingerprint, single-flight | key change re-probes immediately |
| Cold local-model TTFT, qwen2.5:0.5b "hi", ctx4096 | cold **14.51 s** (load 10.47 s + prompt eval 3.99 s, 30 prompt tokens, load avg ~2–6 contended); warm 0.22/1.00/0.30 s | preload moves the cold load off the first message: preload itself 15.54 s contended, after-preload TTFT 3.68 s contended (prompt eval under load; load_s 0.001 — model resident), warm TTFT unchanged | quiet record stands (P51: raw cold 4.68 s / warm 0.09 s; Sangam warm "hi" 0.11–0.48 s). Absolute numbers here are contention-inflated and not comparable to the quiet record or the owner laptop |
| Warm-up trigger | frontend app-open (saved default, parallel with catalogue) + model select | **backend startup** preloads the saved default local model (only that model, only when installed) before the browser opens; picker-open re-warms selected; same model re-warms after 10 min idle (keep-alive 30 m — previously never re-warmed in a session); failed preload clears its 60 s cooldown so the next trigger retries when Ollama comes up | plain elapsed progress during a slow first reply already existed and is unchanged |
| Idle polling | telling strip fetched every 60 s even in a hidden tab | hidden polls skipped; visibilitychange already refreshes on return | settings sync already conditional + 304; approvals pill already hidden-gated |
| First load | 441,750 B gz source / 314,746 B served wire (FIX5 milestone) | +~0.5 KB JS (stale label, re-warm, picker warm, hidden poll); FIX5 budget test still green (source ≤455,000, wire ≤316,000) | exact re-measure is the coordinator milestone's job |

## Fixes

1. **Startup deferral** (`3be35e9a`): `backend.tools` and
   `backend.skills` are lazy PEP 562 packages. Providers/chats
   import light tool submodules (`schemas`/`registry`/`charts`)
   and load builtin-registry population + executor at tool-use
   time (provider stream tool path, chats tool-retry); the
   first-chat background warm also warms tools so the first
   tool-capable turn does not pay inline, and the background
   lazy-route preload loads them anyway after startup.
   `api_skills` loads registry/router/conformance on first
   `/skills` request. `notifications` loads
   `security_guardrails` when recording, not when the eager bell
   routes import. Unused `arithmetic_tool` import dropped from
   providers. Total registration CPU is not claimed saved —
   startup-to-ready is.
2. **`/models` cache** (`2b399407`): as table above. Cached
   entries are deep-copied out (route enrichment mutates), the
   background refresh runs on its own DB session, cache bounded
   (8 fingerprints, clear-on-overflow), incomplete-providers
   header preserved, ETag/304 path unchanged. Stale header is
   CORS-exposed for the desktop cross-origin case.
3. **Local-model warm** (`005d3192`): as table above.
   `warm_saved_default_local_model` reads saved `defaultModel`
   preferences, validates installed via the same Ollama tags
   fetch, single-flights through the existing preload. Gated by
   the same TEST_MODE / `SANGAM_FIRST_CHAT_WARM=0` switch as the
   first-chat warm.
4. **Deeper hunt** (`852edb70`): provider-status cache +
   hidden telling poll, as table above. Hot-endpoint check:
   chat list/detail and settings already conditional-304;
   approvals/settings/telling polls are 30–60 s and now all
   hidden-gated; no N+1 found on the boot path beyond the two
   live-probe endpoints fixed here (`/models`, `/providers`).

## Tests

New `tests/test_fix6_speed.py` (**8 tests**): startup subprocess
asserts heavy modules absent + lazy surfaces resolve; catalogue
cache fresh/stale/single-flight/fingerprint-fallback/copy
isolation; stale header + frontend wording + CORS pin; provider
status cache single-flight + key-change re-probe; saved-default
parsing; failed-preload cooldown clear vs success keep;
warm-trigger/re-warm/hidden-poll pins; first-chat tool warm pin.
Isolated (`run_isolated_tests.py`, scratch `/dev/shm/f6spd`):
fix6 + fix5 **15 passed**; neighbours `test_models` +
`test_providers` + `test_batch5_skills` **138 passed** (57
subtests). `node --check` clean on both touched JS files; ruff
clean on new files (touched legacy files at pre-existing counts).

## For the coordinator (not edited here, per batch rule)

- Shape: **+1 test file** (710 → 711 top-level). No route/table/
  Alembic/tool/setting change. First-load source/wire need the
  milestone re-measure (+~0.5 KB JS).
- `GET /models` contract note: within 30 s the catalogue is the
  cached probe; 30–150 s it is labelled stale while refreshing.
  A provider-key change, endpoint change, inaccessible-model
  change or combos/aliases change bypasses the cache via the
  fingerprint. A model pulled into Ollama mid-window appears at
  most 30 s late (or on the stale refresh) — the picker labels
  that window instead of pretending freshness.
- Startup: tool/skills/guardrail machinery now loads at use time
  or in the existing background warms; first tool-capable chat
  before those warms finish pays the import inline (same total
  CPU, moved off startup).

## Honest remaining slow spots

- **Startup import still ~2.7 s CPU here**: SQLAlchemy
  declarative mapping for 188 tables, FastAPI/pydantic route
  construction for eager routes, and httpx (whose own `__init__`
  imports its CLI → rich/pygments, ~50 ms) are the diffuse
  remainder. No further safe cut found this round; eager
  chat/chats/settings/notifications routes are first-paint.
- **Cold local-model first reply is still seconds-scale** when
  no warm trigger preceded it (first ever run, model just
  pulled, Ollama restarted): load + prompt eval on the owner's
  laptop is physics; warm/keep-alive/plain progress are the
  mitigations, and his retest is the proof.
- **Chat detail/list 304s still serialise server-side to hash**
  (FIX4 record stands).
- **HTML whitespace / modulepreload** records from FIX5 stand.
