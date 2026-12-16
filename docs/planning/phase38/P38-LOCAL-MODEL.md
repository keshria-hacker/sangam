# P38-LOCAL-MODEL — "local model unable to use give error" (real-user defect)

Abhishek, 2026-12-16 19:45 IST: *"in till phase 36 local model unable
to use give error"* — his laptop copy (up to Phase 36) could not use
his local model. His Phase 22 QA had chat working on Ollama
`smollm2:360m`. No output/photos were asked of him; everything below
was reproduced here against a fake Ollama HTTP server (no real engine
exists in this VM) through the real user journey: register with no
API keys anywhere → `GET /api/models` → `POST /api/chat/stream`.

## What was checked end-to-end

- Happy path (engine up, model pulled, no keys, no budget): works —
  model listed as `ollama::ollama/smollm2:360m`, chat streams. Legacy
  id `ollama:smollm2:360m` also chats. `localhost` hostname against an
  IPv4-only engine works. So the core path was not broken here; the
  failure needs a laptop condition. Four were found, each reproduced
  or code-proven:

## Root causes found and fixed

1. **Proxy environment hid every local engine (reproduced).**
   httpx honours `HTTP_PROXY`/`ALL_PROXY` for loopback too unless
   `NO_PROXY` names it. With any proxy in the environment (VPN,
   corporate network, dev tooling) the fake Ollama was never even
   contacted: model list came back empty, chat failed with a raw
   connection error — while cloud providers keep working through the
   proxy, matching "local model unable" specifically. The newer
   local-engine probes already used `trust_env=False`; the Ollama
   paths never got that treatment, and a P3-51 probe had recorded
   this exact failure in this VM without a product fix.
   Fix (`backend/http_client.py`): `ensure_loopback_proxy_bypass()`
   makes `NO_PROXY`/`no_proxy` name `localhost` and `127.0.0.1`
   whenever a proxy is configured (existing entries preserved;
   nothing touched when no proxy). Fixing the environment covers
   clients Sangam does not construct (LiteLLM, raw `httpx.get`
   model-management calls) as well as every local engine (Ollama,
   LM Studio, smart gateway). It also repairs the common bracketed
   `[::1]` NO_PROXY entry, which crashes httpx 0.27.2 client
   construction outright (every provider call, not just local).
2. **Raw error text when the engine/model is absent (reproduced).**
   Engine down surfaced `Ollama request failed: All connection
   attempts failed`; model not downloaded surfaced httpx boilerplate
   (`Client error '404 Not Found' for url ...` + an MDN link) and
   threw away Ollama's own reason. Now plain words with the one next
   step: start the Ollama app / `ollama serve`, or download the model
   in Settings → Model Fit / `ollama pull <model>`, then send again
   (typed prompt is preserved by the chat layer). Categories stay
   `network_error` (retryable) / `model_not_found`. Timeout also
   plain ("model may still be loading…"). One trap found while
   fixing: the phrase "no API key is needed" tripped the upstream
   auth-error normaliser and replaced the message with "check the
   API key" — removed, and the tests pin the real text end-to-end.
3. **Auto-start could silently never happen on Windows
   (code-proven).** `_try_start_ollama` only looked on PATH. Ollama
   for Windows installs under `%LOCALAPPDATA%\Programs\Ollama` and
   edits the user PATH; a Sangam process launched from a terminal
   opened before that edit inherits a PATH without it. Also, one
   failed attempt disabled auto-start for the life of the process.
   Fix: `_find_ollama_exe()` checks PATH, then the standard Windows
   install dirs and `/usr/local/bin`, `/opt/homebrew/bin`,
   `/usr/bin`; a failed attempt retries after 60s instead of never.
4. **Budget hard cap refused the free fallback (reproduced).**
   A known-free local call was refused when earlier paid calls had
   already crossed a hard cap (`spent >= hard`), so the no-money
   user could not fall back to their local model exactly when the
   money ran out. Fix (`backend/budgets.py`): a $0-worst-case call
   to a local provider (ollama/mock/gateway/lmstudio/llamacpp/local)
   is never cap-refused. Zero-priced *cloud* estimates keep the
   pinned P7-3 semantics (existing test unchanged and green).

Checked and cleared: budget pricing for ollama is a known $0 (no
unknown-price refusal), no API key is demanded for local chat,
inlet privacy filters are opt-in only and fail closed with a plain
message, lazy routes keep models/providers/chat eager, SSRF guards
do not block the engine calls, exactly-once claims do not touch the
chat send path.

## Evidence

- New `tests/test_p38_local_model.py` (9 tests): no-key journey,
  proxy-environment journey, bracketed-IPv6 NO_PROXY, engine-absent
  plain error, model-not-downloaded plain error, legacy id,
  crossed-budget free-local (with paid-refusal control), Windows exe
  discovery, auto-start retry.
- Failing-first on base `68649ffe`: 7 failed / 2 passed (the 2
  passes are the happy path and legacy id — never broken here).
  With the fix: **9 passed**.
- Neighbours: providers + models + mock-server acceptance + budgets
  (144 passed, 1 failure = the pinned P7-3 zero-cost cloud semantics
  that scoped fix #4 then preserved); budgets + local engines + fit
  + websearch + new file **101 passed / 1 skipped**; llm + provider
  resilience + opt6 proxy + p9 perf **148 passed**.
- Ruff on changed files: 20 findings vs 21 on base (all pre-existing
  classes; none added).
- Counts unchanged **729/4/0**. No push, no packaging, language held.

## Honest leftovers

- Which of the four causes bit Abhishek's laptop is unproven — the
  proxy and auto-start causes depend on his machine's environment,
  which was not asked for. All four are fixed regardless; if his
  Ollama was simply not running, he now gets plain words telling him
  to start it instead of a raw error.
- Real Windows + real Ollama retest is pending his pull of this fix
  (no real engine in this VM; the fake-server journey is the local
  evidence). Pairing/phone claims unchanged.
