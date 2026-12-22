# Live hosted-provider acceptance — SG-0040–SG-0054 audit

Recorded 2026-12-03, Asia/Calcutta. Audit + harness batch; no live provider
account exists in this environment, so **nothing in this document claims a
live provider behaviour**. Every live claim below is marked BLOCKED until a
run of `tests/test_live_provider_acceptance.py` (or the documented manual
step) records an `accepted` / `rejected` outcome in
`test-results/live-provider-acceptance-<YYYY-MM-DD>.jsonl`.

## Method

1. Read the SG-0040–SG-0054 rows in `FEATURE_TRACEABILITY.json` (statuses:
   SG-0040/0041/0042/0043/0045/0054 Implemented; SG-0044 and
   SG-0046–SG-0053 Implemented — all fourteen rows are Implemented as of
   2026-12-06 (SG-0045 flipped in the Dec-6 P0-leftovers batch; the per-row
   table below already said so — this line was the stale one). The live
   runs themselves stay BLOCKED (no live provider account exists here).
2. For each row, identified what a live check would have to observe that
   fixtures cannot: a real provider answering, and accepting or rejecting
   a real parameter value.
3. Verified the provider registry (`mainfiles/backend/providers/__init__.py`
   + `registry.py`, 11 providers at audit time; 12 since the Phase 8
   `azure` provider joined the registry and the live matrix) and the
   canonical env-key names, and
   checked — names only, values never read, stored, or logged — which keys
   are present in this environment.
4. Grounded every probe model in the codebase (curated catalog
   `providers/compat.py`, fixture ids in `tests/test_models.py`, or the
   provider's own slug/profile functions). No model id in this document
   or in the harness is invented.

## Environment state at audit time (2026-12-03)

- **No hosted provider key is set.** Names-only presence check for
  `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `NVIDIA_NIM_API_KEY`,
  `NVIDIA_API_KEY`, `TOGETHER_API_KEY`, `GROQ_API_KEY`,
  `OPENROUTER_API_KEY`, `DEEPSEEK_API_KEY`, `MISTRAL_API_KEY`,
  `GEMINI_API_KEY`, `GATEWAY_API_KEY`: all absent.
- **No local provider server is running.** `http://localhost:11434/api/tags`
  (Ollama) and `http://localhost:20128/v1/models` (Smart Gateway) do not
  answer in this environment.
- No live credential was requested, collected, or fabricated. When an
  account becomes available, the operator sets the key in their own
  environment and runs the harness; the harness never stores it.

## Providers

Canonical env-key names are the registry's (`registry.get_config(id).env_key_name`);
`providers/key_resolver.py` additionally honours `NVIDIA_API_KEY` as a
fallback for NVIDIA. The harness self-test
(`test_matrix_env_keys_match_registry`) fails if the matrix drifts from
the registry.

| Provider | Hosted / local | Env key | Live status |
| --- | --- | --- | --- |
| openai | hosted | `OPENAI_API_KEY` | BLOCKED — no key |
| anthropic | hosted | `ANTHROPIC_API_KEY` | BLOCKED — no key |
| nvidia | hosted | `NVIDIA_NIM_API_KEY` | BLOCKED — no key |
| together | hosted | `TOGETHER_API_KEY` | BLOCKED — no key |
| groq | hosted | `GROQ_API_KEY` | BLOCKED — no key |
| openrouter | hosted | `OPENROUTER_API_KEY` | BLOCKED — no key |
| deepseek | hosted | `DEEPSEEK_API_KEY` | BLOCKED — no key |
| mistral | hosted | `MISTRAL_API_KEY` | BLOCKED — no key |
| gemini | hosted | `GEMINI_API_KEY` | BLOCKED — no key |
| azure | hosted | `AZURE_OPENAI_API_KEY` | BLOCKED — no key/endpoint; deployments are operator-named, so catalog/tool probes need a `SANGAM_LIVE_MODEL_AZURE` override |
| ollama | local | none | BLOCKED — no local server |
| gateway (Smart Gateway) | local | `GATEWAY_API_KEY` | BLOCKED — no local server |

## Audit verdicts per requirement

`PROVEN` = proven locally (fixtures / mock transports / Chromium);
`BLOCKED` = needs a live account or local server; `OPEN` = a locally
testable gap that this batch closes or names. No status moves on the
strength of this audit alone.

| Req | Status | Live check required | Locally proven | Verdict |
| --- | --- | --- | --- | --- |
| SG-0040 Model/provider selector, connection status, capability indicators | Partial | Real catalog probe per provider returns the model list, connection status, and capability flags the selector shows | Catalog fixtures, Chromium selector checks, mocked hosted HTTP checks (OpenRouter image / OpenAI WAV) | BLOCKED (all 9 hosted + gateway + ollama); harness catalog probe now exists |
| SG-0041 Temperature only where supported | Partial | Real chat call with `temperature=0.0` (and omission) per provider/model: accepted or cleanly rejected | Adapter fixtures (OpenAI zero/omission, DeepSeek Off/thinking, Mistral zero/omitted, Gemini 3-series omission, Groq GPT-OSS) | BLOCKED (hosted); harness temperature probe now exists |
| SG-0042 top-p / top-k / max tokens / penalties only where supported | Partial | Real chat call per provider/model exercising each sampling parameter: accepted or cleanly rejected; reply-cap enforcement observed | Catalog/API fixtures (Auto reservation, Gemini 3.8 budgets, DeepSeek Flash/Pro top-p + penalties, Mistral top-p/top-k/penalties, Groq GPT-OSS top-p + cap) | BLOCKED (hosted); harness sampling probe now exists (2026-12-05, see below) |
| SG-0043 Reasoning effort / thinking modes only for capable models | Partial | Real chat call per provider/model with one mapped effort: accepted or cleanly rejected | 2026-12-03 guard batch (frontend stops inventing efforts; Chat API clears unmapped efforts); adapter fixtures per provider | BLOCKED (hosted); harness reasoning probe now exists |
| SG-0044 Response length/tone presets | Implemented | None stated by the row — presets are prompt guidance, provider-agnostic | Browser smoke (concise/formal guidance reaches test provider) | PROVEN (local); no live acceptance required |
| SG-0045 Task mode presets with truthful availability | Partial | Agent/Council run against a hosted tool-capable model actually emits tool calls; Research live web search returns results | 2026-12-03 truthfulness batch: 422 gate, frontend disable + fallback, Tune disclosure, wired max steps | BLOCKED (hosted tool calling); harness adapter-level tool-call probe now exists (2026-12-05, see below); full-app manual step remains |
| SG-0046 Per-message tool / web-search toggles | Implemented | None stated by the row; a hosted tool call executing end-to-end is a desirable spot-check, not a gap | Chromium + backend fixtures (declarations, out-of-selection calls, retries, draft recovery) | PROVEN (local); live spot-check desirable, not blocking |
| SG-0047 Per-chat system-instruction overrides | Implemented | None — server-side ownership/policy behaviour | API + browser checks (stale edits, branch inheritance, delivery) | PROVEN (local) |
| SG-0048 Custom tuning presets | Implemented | None — storage/application behaviour | Smoke (save/apply/reload/remove, split-Chat isolation) | PROVEN (local) |
| SG-0049 Reset to provider defaults + explain unsupported options | Implemented | None stated; the defaults themselves are covered by the SG-0054 live spot-check | Smoke (both Tune panels reset; omission fixtures incl. explicit zero) | PROVEN (local) |
| SG-0050 Context-budget / cost estimate | Implemented | None stated; comparing an estimate with a real billed cost is a desirable spot-check, not a gap | Smoke + Python (published metadata, reservation, separate Gemini budgets) | PROVEN (local) |
| SG-0051 Attachment preview / removal | Implemented | None — client-side behaviour | Browser component checks | PROVEN (local) |
| SG-0052 Per-tab drafts | Implemented | None — client-side behaviour | Browser checks (recovery, tab isolation, sign-out clearing) | PROVEN (local) |
| SG-0053 Composer autosize | Implemented | None — client-side behaviour | Smoke (390×360 viewport) | PROVEN (local) |
| SG-0054 Parameter descriptions + sensible defaults | Partial | Provider defaults disclosed in Tune match the provider's live defaults (temperature, reply limit) per provider | Chromium (descriptions, keyboard help, 16,384-token limit); 2026-12-03 Agent/Council Tune disclosure | BLOCKED (hosted defaults); **OPEN — no harness probe yet** (manual spot-check below) |

## 2026-12-05 addendum (P0 cluster C): SG-0042 + SG-0045 harness probes

The two OPEN harness gaps from the Dec 3 audit are now closed; nothing
live was claimed — both new probes skip with no keys, exactly like the
Dec 3 probes (5 live checks skipped in the default run).

- **SG-0042 sampling probe** (`TestLiveSampling`): mirrors the
  temperature probe. Per provider it sends only the sampling fields
  that provider's adapter actually forwards — OpenAI `gpt-4.1-mini`
  top-p/frequency/presence (its profile's sampling; `gpt-4o-mini` has
  no profile, so the adapter forwards nothing for it), Groq top-p,
  Mistral all four profile fields, DeepSeek v4-pro top-p/penalties
  with reasoning off (the only effort for which `deepseek_sampling`
  forwards them), OpenRouter top-p/top-k/penalties via the
  `SANGAM_LIVE_MODEL_OPENROUTER` override, Ollama top-p/top-k/
  repeat_penalty/seed (seed added P8-MISC-1) via
  `SANGAM_LIVE_MODEL_OLLAMA`. Anthropic, Gemini, NVIDIA, Together,
  Azure and Gateway advertise no sampling fields, so the
  probe records `not-applicable` for them and continues to the next
  provider (it does not abort the loop the way a `skipTest` would).
  The probe map is grounded by self-tests against the capability
  functions (`openai_chat_profile`, `GROQ_GPT_OSS_SAMPLING`,
  `MISTRAL_SAMPLING_PARAMETERS`, `deepseek_chat_capabilities`,
  `OLLAMA_SAMPLING_PARAMETERS`); a drifted map fails the suite.
- **SG-0045 Agent tool-call probe** (`TestLiveAgentToolCall`):
  adapter-level, not the full app. It asks a tool-capable probe model
  to call a calculator tool and records `tool-call` (a tool call was
  emitted), `no-tool-call` (plain-text reply without a call — silent
  degradation, recorded evidence, not a failure), or `rejected`
  (the provider refused the tools parameter). It passes
  `include_metadata=True`: Anthropic/Gemini only yield typed chunks
  carrying tool calls under that flag. Probe models are the chat probe
  models the app itself maps as tool-capable (grounded by self-test
  against `_infer_capabilities`); Mistral is excluded with the
  recorded reason that the app maps Mistral chat `tools=False`
  (`mistral_chat_capabilities`) and the Agent gate rejects it.
  OpenRouter/Ollama/Gateway run via their `SANGAM_LIVE_MODEL_*`
  override. The full-app Agent run (POST `/api/agent/run` against a
  hosted model) stays a manual step below.
- Outcome vocabulary is now: `accepted` | `rejected` | `empty` |
  `error` | `unreachable` | `not-applicable` | `tool-call` |
  `no-tool-call`.
- SG-0054 (provider-default disclosure) still has no harness probe:
  it needs a comparison of Tune's disclosed defaults with live
  behaviour, so its exact live steps stay manual below.

## Blocked list (verified and extended)

The SG-0043 decision listed as live-blocked: Together, Smart Gateway,
NVIDIA, OpenAI non-profile, Claude, DeepSeek non-slug, Mistral
non-profile, Gemini-unlisted, OpenRouter-cold. Verified against the
traceability rows and the provider modules, and extended by one entry:

- **Groq (added by this audit).** Groq GPT-OSS 20B/120B Low/Medium/High
  efforts, Auto delegation, temperature and top-p are fixture-mapped only
  (`groq_models.py`, adapter fixtures). The SG-0043 decision does not
  list Groq, but its live acceptance is equally unproven.
- **OpenAI non-profile** means any OpenAI model with no
  `openai_chat_profile` entry (e.g. the curated `o3-mini`, which resolves
  only through the `_infer_capabilities` heuristic) — the probe model for
  the profiled path is `gpt-5-mini` (efforts minimal/low/medium/high).
- **Claude** means the adaptive family (`claude-sonnet-5-5` /
  `claude-opus-5-5` / `claude-haiku-5-5`); the curated `claude-sonnet-4`
  has no adaptive effort map (`anthropic_chat_efforts` returns `{}`).
- **DeepSeek non-slug** means any DeepSeek model outside
  `deepseek-flash` / `deepseek-v4-pro` (`deepseek_chat_slug` returns
  `None`); the probe model is `deepseek-v4-pro`.
- **Mistral non-profile** means any Mistral model outside the
  `_PROFILES` map in `mistral_models.py`; the probe model is
  `mistral-large` (efforts low/medium/high).
- **Gemini-unlisted** means any Gemini model outside
  `gemini_reasoning_options` (only Gemini 4 chat models and 3.8-flash
  have maps; `gemini-2-5-pro` returns `{}`); the probe model is
  `gemini-4-hydrogen` (low/medium/high/extra_high).
- **NVIDIA**: `nvidia_reasoning_options` has a wire map only for
  `nvidia/nemotron-3.5-super-vl-120b-a12b`; the curated `nim-deepseek-r1`
  is marked `reasoning=True` with no wire map, so its probe records
  whether the provider accepts an effort at all.
- **OpenRouter-cold**: the cold-catalog path fetches a fixed model's
  public catalog fields; the harness is catalog-only for OpenRouter by
  default because no fixed probe model exists in the codebase — set
  `SANGAM_LIVE_MODEL_OPENROUTER` to a full slug to enable chat probes.
- **Smart Gateway** is blocked on a local server, not an account: it
  needs a reachable gateway endpoint plus `GATEWAY_API_KEY`.
- **Ollama** is blocked on a local server, not an account: it needs a
  running Ollama with at least one installed model.

## Harness runs (automated: SG-0040, SG-0041, SG-0042, SG-0043, SG-0045)

    SANGAM_LIVE_PROVIDERS=openai,anthropic \
        pytest tests/test_live_provider_acceptance.py -k Live -v

Rules: a provider runs only when named in `SANGAM_LIVE_PROVIDERS` **and**
its key is present; Ollama needs no key. Each live check records one JSON
line in `test-results/live-provider-acceptance-<YYYY-MM-DD>.jsonl` with
provider, check, model, outcome (`accepted` | `rejected` | `empty` |
`unreachable` | `not-applicable` | `tool-call` | `no-tool-call`) and a
≤200-character detail — never key material, never full prompts. A 401/403
fails the test (bad key/setup); a provider 400/unsupported is recorded as
`rejected`, which is evidence, not a failure. A `not-applicable` outcome
means the provider offers no such control (no sampling fields advertised;
no tool-capable probe model) — also evidence, not a failure. Without
`SANGAM_LIVE_PROVIDERS` every live test skips, so the default and
isolated suites are unaffected.

Per-provider probe models (grounded; enforced by
`test_probe_models_are_grounded`, `test_sampling_probe_map_matches_adapters`
and `test_tool_probe_map_matches_app_tool_mapping`):

| Provider | Chat probe (SG-0041) | Reasoning probe (SG-0043, effort) | Sampling probe (SG-0042) | Tool probe (SG-0045) |
| --- | --- | --- | --- | --- |
| openai | `gpt-4o-mini` | `gpt-5-mini` (medium) | `gpt-4.1-mini` (top-p, frequency, presence) | `gpt-4o-mini` |
| anthropic | `claude-sonnet-4` | `claude-sonnet-5-5` (medium) | — (no sampling fields) | `claude-sonnet-4` |
| nvidia | `nim-llama-3-1-8b` | `nim-deepseek-r1` (medium) | — (no sampling fields) | `nim-llama-3-1-8b` |
| together | `together::together_ai/qwq-32b` | same (medium) | — (no sampling fields) | `together::together_ai/qwq-32b` |
| groq | `groq::groq/openai/gpt-oss-20b` | same (medium) | same (top-p) | same |
| openrouter | catalog-only (`SANGAM_LIVE_MODEL_OPENROUTER` override) | same override | same override (top-p, top-k, penalties) | same override |
| deepseek | `deepseek-chat` | `deepseek-v4-pro` (high) | `deepseek-v4-pro` (top-p, penalties; effort off) | `deepseek-chat` |
| mistral | `mistral-large` | `mistral-large` (medium) | `mistral-large` (all four fields) | — (app maps Mistral chat `tools=False`) |
| gemini | `gemini-2-5-flash` | `gemini-4-hydrogen` (medium) | — (no sampling fields) | `gemini-2-5-flash` |
| azure | catalog-only (`SANGAM_LIVE_MODEL_AZURE` override; deployment names are operator-chosen) | — | — (no sampling fields) | same override |
| ollama | catalog-only (`SANGAM_LIVE_MODEL_OLLAMA` override) | — | same override (top-p, top-k, repeat_penalty, seed) | same override |
| gateway | catalog-only (`SANGAM_LIVE_MODEL_GATEWAY` override) | — | — (no sampling fields) | same override |

## Manual live checks (SG-0054 only; SG-0042/SG-0045 app-path steps below)

Run these in the running app with a live key configured, one provider at
a time, and append the observed outcome (accepted/rejected + the exact
parameter value and model) to the same results file or to this document's
next update. Do not record them as proven from fixtures.

- **SG-0042 (sampling, app path):** the harness probe covers the
  adapter boundary. In Chat, select the probe model above, set
  top-p, top-k (where offered), max output tokens, and frequency /
  presence penalties in Tune, send a short prompt, and record per
  parameter whether the reply succeeded or the provider rejected the
  call (and which value the provider objected to). Repeat for the
  provider's reasoning model with reasoning on and off, since several
  adapters gate sampling on the effort (DeepSeek, Mistral).
- **SG-0045 (Agent tool calling, app path):** the harness probe covers
  the provider boundary. In Chat, select a hosted model the catalog
  marks `tools=True`, switch to Agent mode, and ask a question
  that requires the calculator / web search tool. Record whether a tool
  call was actually emitted and executed (not silently degraded to plain
  chat) and whether Council mode produced a multi-lens answer. Then
  repeat with a model the catalog marks tool-less and confirm Agent mode
  stays unavailable / the backend still returns 422.
- **SG-0054 (provider defaults):** for each provider, open Tune, read
  the disclosed provider-default temperature and reply limit, and compare
  them with the provider's live behaviour on a default-settings chat call
  (reply length cap actually applied; temperature actually defaulted).
  Record any mismatch per model.

## What this batch did and did not do

- Did: read-only audit of all 15 SG-0040–SG-0054 rows; verified the
  blocked-provider list and extended it with Groq; added the opt-in live
  harness (`tests/test_live_provider_acceptance.py`, 11 always-run
  self-tests + 3 live checks) and this document. All harness self-tests
  pass locally with no keys and no network.
- Did not: claim any live provider behaviour; move any traceability
  status; store, use, request, or fabricate any credential; change any
  provider, catalog, or Chat code. The SG-0040–SG-0054 traceability
  evidence is unchanged except for the pointer to this document added
  by this batch (see `FEATURE_TRACEABILITY.json` SG-0040–SG-0043 rows).

## 2026-12-05 addendum (P0 cluster C)

- Did: added the SG-0042 sampling probe and the SG-0045 adapter-level
  Agent tool-call probe to the harness (5 live checks now; 17
  always-run self-tests, all passing locally with no keys and no
  network), and recorded the probe maps + outcome vocabulary above.
  No live provider behaviour is claimed; both new probes skip with no
  keys. SG-0054 remains the only SG-0040–SG-0054 row with no harness
  probe (manual provider-defaults spot-check).
- Did not: change any provider, catalog, or Chat code; claim any live
  behaviour; store, use, request, or fabricate any credential.

## 2026-12-05 addendum (P1 provider adapters + capability routing): SG-0439/SG-0442 local-server probes

LM Studio and vLLM have no registry providers and no `LIVE_MATRIX` entries by design (decision D-P1E-4 in RESUME.md): the generic Smart Gateway provider is the product path for OpenAI-style servers, and `test_matrix_covers_registry` requires the matrix to equal the registry exactly. The harness gains a separate `LOCAL_SERVERS` map + `TestLiveLocalServer` probes instead:

- **Servers.** `lmstudio` — LM Studio, default base URL `http://localhost:1234/v1` (confirmed against lmstudio.ai docs: `GET /v1/models`, `POST /v1/chat/completions`, no key by default); `vllm` — vLLM OpenAI server, default `http://localhost:8000/v1`. Both overridable via `SANGAM_LIVE_BASE_URL_LMSTUDIO` / `SANGAM_LIVE_BASE_URL_VLLM`. Both servers ignore API keys by default, but the provider layer needs a non-empty key string, so the harness passes the placeholder `"not-needed"` — no real credential is involved.
- **Probes.** Per server: catalog (`list_models` against the server's `/v1/models`, records `accepted` when at least one chat model is listed, `empty` when the server answers but lists none) and chat + streaming (a one-turn chat through `SmartGatewayProvider`, LiteLLM fallthrough, records `accepted` / `empty` / `rejected` / `unreachable` to the same JSONL as the hosted probes). Run with `SANGAM_LIVE_PROVIDERS=lmstudio,vllm ... -k LiveLocalServer`; the probes skip when no server answers, exactly like the hosted probes skip with no keys.
- **Self-tests.** 5 always-run self-tests pin the map: disabled by default, unknown ids ignored, defaults are the documented endpoints, the per-server provider is a Smart Gateway provider with the server's base URL, and the map covers the batch requirements (SG-0439/SG-0442).
- Did not: add registry providers or matrix entries for either server; claim any live behaviour (no LM Studio or vLLM server answers in this environment, so the probes skip); store, use, request, or fabricate any credential.

## Next

When a live account becomes available, run the harness for that provider
and the manual checks above, then update the per-requirement rows with
the recorded outcomes. Until then the remaining SG-0040–SG-0054 work
stays BLOCKED, and the next implementation batch is the highest-value
locally verifiable work: P1 resilience (SG-0402/0403/0425/0426/0429),
then the security theme.
