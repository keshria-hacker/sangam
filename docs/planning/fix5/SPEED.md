# FIX5 SPEED — served whitespace + earlier/cheaper local-model warm-up

Branch `fix5-speed`, base `9dd53e38` (FIX4 seam). Phases stopped,
no new features/tools/settings, counts unchanged 729/4/0, no
route/table/Alembic change, no budget raised, no push. Parallel
fix5 batches contended the shared VM heavily (load up to 14.6),
so byte counts are exact and wall figures are labelled noisy;
owner-laptop numbers are not claimed from these. Local model:
own Ollama on :11437, `qwen2.5:0.5b` from `~/workspace/local-models`.

## Budget table (before → after)

| Measure | Before | After | Notes |
| --- | --- | --- | --- |
| First load source-graph | 436,313 B gz / 52 files / 1,641,550 B raw | 436,626 B gz (+313 B early-warm code) | budget 455,000 unchanged, 18,374 B headroom |
| **First load served wire** | **325,270 B gz** / 1,398,731 B raw | **313,229 B gz (-12,041, -3.7%)** / 1,303,693 B raw (-95,038) | served JS/CSS whitespace-compacted, below |
| Eager JS (46 files incl. vendor) | 248,428 B gz served | **239,122 B gz (-9,306)** | indentation/alignment gone, line numbers kept |
| style.css served | 60,399 B gz / 369,196 B raw | **57,675 B gz / 357,553 B raw** | full newline removal would reach ~55.8 KB gz; keeping line numbers costs ~1.9 KB and is worth it |
| All frontend JS (187 files) | 2,169,804 B gz / 8,008,412 B raw served | **2,125,162 B gz (-44,642)** / 7,582,904 B raw (-425,508) | lazy tabs shrink likewise (tab-open parse cost down) |
| Mobile load | 52 first-load files, 325,270 B gz wire + boot APIs | 52 files, **313,229 B gz**; warm request no longer probes cloud providers | request count unchanged; graph depth 2, waterfall 3 rounds |
| Boot warm-up start | after `GET /models` returned + selectModel + a warm request that itself re-probed **every** linked provider before scheduling the preload | **in parallel with the catalogue probe** (saved `defaultModel` parsed client-side), and the warm endpoint answers from Ollama `/api/tags` alone (~2–5 ms local) | preload overlap = whole catalogue latency; no-default case still warms on select |
| `GET /models/ollama` (setup + warm) | full live probe of every linked provider, all but Ollama rows discarded | Ollama-only `fetch_ollama_models` (same function the catalogue uses, identical rows) | slowest-cloud-catalogue wait removed from this path |
| Tiny plain chat first token | uncached `/api/show` details fetch serial before streaming (first message after boot; measured 780 ms first call contended, 3–8 ms after, 4,226 B) | fetch skipped when plain chat disables tools and neither reasoning nor images need capabilities | reasoning/image turns unchanged |
| Chat TTFT, qwen2.5:0.5b raw Ollama "hi" (30 prompt tokens, load 8–14, **not comparable** to quiet records) | cold ctx4096 TTFT 48.2 s (load 35.6 s + prompt eval 12.5 s), warm 1.09 s | same model path; preload cold 18.9 s contended, after-preload load_s 0.087 s (model resident, keep-alive 30 m holds) | quiet record stands: raw cold 4.68 s / warm 0.09 s, Sangam warm "hi" 0.11–0.48 s (P51) |
| Tiny context tier | floor 4096 | **unchanged, measured**: warm TTFT ctx2048 1.18 s vs ctx4096 1.09 s, prompt eval ~1.0 s both (contended) — no benefit, and shrinking risks a reload when system+history grows past the tier | tiers still only grow within a process |
| Cold startup import | CPU ~2.3–2.9 s, diffuse (FIX2–FIX4 conclusion) | unchanged code path; the one new import (`model_discovery` in models_routes) was already loaded via `llm`, zero new modules | no single safe cut found again |
| `GET /models` live probe | probes every provider live per call (REF-11 contract), 304/0 B unchanged | unchanged | only the Ollama-only endpoint stopped over-probing |
| Search / tab open / idle polling | FIX4 measured (palette 18,003 B/2q, knowledge 1,742 B/4q, ~5.3 req/min idle mostly 304) | code paths untouched; lazy tab JS ~2% smaller gz / ~5% raw from whitespace compaction | no regression surface added |

## Fixes (5)

1. **Served JS whitespace compaction** (`frontend_static.strip_js_comments`
   + `serve_frontend._strip_js_comments` twin, byte-identical,
   corpus-test-pinned). Inside the existing lexer: a whitespace run
   containing line terminators becomes just those terminators as
   newlines (line numbers, ASI and restricted productions survive —
   `return\nx` stays two lines); any other run becomes one space, so
   tokens never merge. Strings, template bodies and regex literals
   are content and never reach the whitespace branch. Separators
   never stack with adjacent comment separators, so stripping the
   served form is a no-op (idempotent). The ident token also stops
   swallowing JS whitespace (U+2028/U+2029 are line terminators,
   NBSP & friends separators — previously `[^\x00-\x7f]` ate them
   into identifiers).
2. **Served CSS whitespace compaction** (same twin pattern,
   string-aware): indentation/alignment runs become their newlines
   or a single separator space; a space survives only where removing
   it could merge tokens or change a selector — descendant
   combinators (`a .b`, `a :hover`, `.x/**/.y`) and `calc()` `+`/`-`
   keep theirs, space around `{ } ; , : > ( )` goes. Comments become
   a space only where they were the separator.
3. **Warm-up overlap**: `loadProvidersAndModels` parses the saved
   `defaultModel` setting and starts warming that local model
   before the catalogue probe, instead of after it returns.
   Backend still validates installed + single-flights; cloud/empty/
   stale defaults warm nothing; selectModel path unchanged.
4. **`GET /models/ollama` Ollama-only**: was `llm.list_models`
   (every linked provider live) filtered down to Ollama rows; now
   `fetch_ollama_models` directly — identical rows, and the
   `?warm=` preload no longer waits for the slowest cloud catalogue.
5. **Tiny plain chat skips `/api/show`**: the plain-chat decision
   is made before the details fetch; when it disables tools and
   neither reasoning nor images need capabilities, the fetch
   (uncached exactly on the cold first message) is skipped.

FIX3/FIX4 served-form pins updated to the compacted form (padding
spaces gone; semantics identical).

## Tests

New `tests/test_fix5_speed.py` (**7 tests**): JS whitespace cases
(indent/ASI/template/string/regex/U+2028/idempotent); CSS cases
(descendant/pseudo/calc/media/string/comment-separator); whole
JS+CSS corpus twin identity + line-count + idempotence; first-load
source ≤455,000 and wire ≤316,000; Ollama endpoint answers and
warms without the full provider probe (exploding stub) and never
preloads an uninstalled model; boot warm order pin; tiny-plain
details-skip pin. Isolated (`run_isolated_tests.py`, scratch
/dev/shm/f5spd): fix5 + fix4 + fix3 **15 passed**; neighbours
p51 + p9 + p11 + opt8 **41 passed**. Ruff: touched files at their
pre-existing counts, new test file clean. `node --check` clean on
models.js.

## For the coordinator (not edited here, per batch rule)

- Shape: **+1 test file** (703 → 704 top-level). First-load
  source-graph re-measured **436,626 B gz** wherever 436,313 is
  cited (+313 B early-warm code); budget 455,000 unchanged.
  Served wire is now **313,229 B gz** (was 325,270).
- Served JS/CSS bytes intentionally differ from source (comments +
  whitespace only; line numbers preserved, so stack traces still
  map). Identity responses serve source, as before.

## Honest remaining slow spots

- **Cold local-model TTFT** remains model load + prompt eval
  (select-warm + keep-alive + now earlier overlap); this run's
  absolute numbers were contention-inflated (load 8–14) and are
  not claimed against the owner laptop. Warm TTFT here 1.09 s
  contended vs 0.09–0.48 s quiet record.
- **Startup import is diffuse** (~2.3–2.9 s CPU): declarative
  tables + pydantic + FastAPI. No single safe cut.
- **`GET /models` still probes every provider live** per call
  (parallel; REF-11 live contract). A short-TTL cache would change
  that contract — coordinator/owner decision, not taken here.
- **Chat detail/list 304s still serialise server-side to hash**
  (FIX4 record stands).
- **HTML whitespace still ships** (only comments stripped):
  collapsing it risks inline-layout spacing and `<pre>` content
  for ~1–2 KB gz — not guessed here.
- **Modulepreload not added** (FIX4 record stands: ~430 B gz in
  no-store index.html + hand-synced list to save ~2 waterfall
  rounds at graph depth 2).
- **Web search offline** waits out the provider timeout before
  the honest 502 (FIX3 record).
