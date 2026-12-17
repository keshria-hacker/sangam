# P40-LOCAL-MODEL — live tiny-model A-to-Z test (2026-12-17 night order)

Abhishek's order (2026-12-17 00:12 IST): download a very mini local
model, run it for real, test Sangam A-to-Z using this model live.
Base `a3f86896` (729/4/0), branch `p40-localmodel`, worktree
`~/workspace/sangam-p40lm`. No push, no packaging, flagged untouched,
language held, text-only. No API keys asked for or recorded (the only
online key used was an obviously fake dead Groq key to prove Auto
fallback; its value is not recorded here).

## Runner + model (exact)

- **Runner: Ollama 0.40.22**, official release tarball
  `ollama-linux-amd64.tar.zst` from ollama.com/GitHub releases
  (1,681,162,041 B, sha256
  `6145ff43ff5238ad5ff4ddec271f45ab87e6f068dd6be8c288b95417e78c4bc2`),
  extracted CPU-only (CUDA/ROCm/Vulkan/MLX libs excluded, 81 MB on
  disk) under `~/workspace/local-models/ollama` — outside git.
  Chosen over llama.cpp on merit: Sangam's chat picker, Auto routing
  (`LOCAL_PROVIDERS = {ollama, mock}`) and budget local rules are
  built on the Ollama provider; llama.cpp is detected as an engine
  but is not a routable chat provider, so testing through it would
  not prove the path a no-money user actually uses.
- **Model: `qwen2.5:0.5b`** — Qwen2.5-0.5B-Instruct GGUF
  `qwen2.5-0.5b-instruct-q4_k_m.gguf` from Hugging Face
  `Qwen/Qwen2.5-0.5B-Instruct-GGUF`, 491,400,032 B, sha256
  `74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db`,
  **Q4_K_M**, 630.17M params (Ollama `/api/tags`), context 32768
  native, served at `num_ctx 2048`, capabilities `tools, completion`
  (no vision). Imported with `ollama create qwen2.5:0.5b` because
  `ollama pull` hung at "pulling manifest" for 280 s through this
  machine's egress proxy (registry reachable by curl; the Go client
  fetch timed out) — same model name/quant a pull would install.
  Model files live in `~/workspace/local-models/` — never staged.
- Sangam: real uvicorn server from this worktree, fresh scratch DB
  (`/dev/shm/s40lm`), all provider keys blank, `OLLAMA_BASE_URL`
  default. Machine: 4 CPU, 7.8 GiB RAM shared with other Phase 40
  batches (available RAM seen as low as ~100–700 MiB during runs —
  latency numbers below are contended, not clean-room).

## Raw model proof (curl, before Sangam)

| Check | Result |
|---|---|
| `/api/tags` lists model | PASS, 491,400,167 B, Q4_K_M |
| `/api/show` capabilities | `tools, completion` |
| Raw generate (cold) | "Sangam local works", load 3.64 s, 10.6 tok/s |
| Raw streaming chat | 10 chunks, TTFT 0.22 s, 0.7 s total |
| Warm generate, 128 tokens | **18.6 tok/s**, 7.59 s |
| Resident size (`/api/ps`) | 552,400,321 B at ctx 2048; llama-server RSS ~600 MB; Sangam backend RSS ~437 MB |

## Sangam A-to-Z matrix (live, through Sangam's own HTTP paths)

54 recorded checks total across runs: 49 pass, 5 fail — of the fails,
2 were the pre-fix automation defect (below, fixed and re-passed
live), 1 was a test-script bug (RAG upload returns `file_id`, script
read `id`; re-passed), 1 was a 90 s provider idle-timeout under RAM
contention (document generation; re-passed in 7.79 s), 1 is the
by-design draft behaviour (below). Final state: every row passes or
is honestly explained.

| Area | Result | Evidence |
|---|---|---|
| Model picker lists local | PASS | `GET /api/models` 6 models incl. `ollama::ollama/qwen2.5:0.5b`, tools=true, context_window null (honest unknown) |
| Chat streaming reply | PASS | "2 + 2 equals 4.", TTFT 11.6 s contended (first run 16.0 s), SSE text_delta/usage/message_end |
| Auto routing, dead online key | PASS | `auto/fast` + fake dead Groq key → local answered "Hello! From Auto." in 22.1 s (discovery timeout + fallback) |
| Agent tool call | PASS | calculator tool_start/tool_result, "17*24 is 408" — tiny model really called the tool |
| Automation AI step | **FAIL → FIXED → PASS** | was "No API key configured for provider 'ollama'" + run-now 500; after fix run completed, 4 steps, model_invoked=true |
| Compare | PASS | `/compare/stream` local leg streamed chunks |
| Research job | PASS (honest scope) | job created → run → status done; research pipeline is extractive/search-based, not a local-model proof |
| Summarize | PASS | compact 6 messages, summary_source=model, facts kept (teal/Pune/Sangam; tiny-model hallucination "Pune is the capital of India" is a model limit, not a Sangam bug) |
| Document generation | PASS on retest | 3-line Water doc, 7.79 s; one 90.49 s idle-timeout empty under contention |
| Code generation | PASS | `def add(a, b): return a + b` |
| Vision honesty | PASS | image part to text-only model → plain "I don't have any images…" reply, no fake description (first attempt used wrong part shape in the test script; Sangam 422 named the valid types) |
| Embeddings / RAG | PASS | txt upload indexed (Chroma + local all-MiniLM-L6-v2 ONNX, pre-existing 167 MB cache), chat with file answered "marigold-42" with citation chunk |
| Budget cap vs free local | **FAIL → FIXED → PASS** | preflight warned "price unknown, cap cannot be checked"; after fix estimate $0.0, cost_known=true, no warning, allowed under a $0.000001 hard cap; local chat also answered under that cap. (Cap 0 = no cap is the documented convention, verified in code, not a defect.) |
| Model stopped: picker | PASS | 0 models, `X-Sangam-Incomplete-Providers: ollama` |
| Model stopped: chat error | PASS | plain network_error SSE after 11.61 s of retries, no fake reply |
| Model stopped: prompt preserved | BY DESIGN, frontend-owned | failed first turn deletes the empty new chat server-side (`finish_failed_attempt`); prompt preservation is the frontend draft/pending recovery (`draft_recovery.js`, existing tests) — not live-browser-verified in this batch |
| Recovery after Ollama restart | PASS | same Sangam process, local chat answered again (9.31 s) without Sangam restart |

## Defects found live and fixed (this branch)

1. **`2ec80a7e` — agent/automation runs demanded an API key from
   Ollama.** `agent_runtime/provider.py` LiteLLMAdapter raised
   "No API key configured for provider 'ollama'" for a no-auth local
   provider, so a no-money local-only user could chat but never run
   an agent or AI automation. Fix: local no-auth providers skip the
   key, get their configured `api_base`, and use litellm's
   `ollama_chat/` chat+tools route. Same commit: registry Ollama
   `api_base` now follows `OLLAMA_BASE_URL` instead of hardcoding
   localhost:11434; automation run-now returns the recorded failure
   (`ok:false, status:failed, detail, run_id`) instead of re-raising
   into a generic 500 "Internal server error" toast.
2. **`30040181` — local model price was "unknown" in budgets.**
   `prices_for_model` returned None for Ollama models, so preflight
   warned the cap could not be checked for a free model and the P38
   "known-free local is never refused by a crossed cap" rule could
   not fire (estimate was None, never 0). Fix: local providers price
   at known-zero (0.0, 0.0).

Tests: `tests/test_p40_local_model_live.py` (5 tests: local adapter
no-key + route/base, online still needs key, registry base follows
settings, run-now recorded failure not 500, local price known-zero).
Isolated runs: new file + `test_p38_local_model` + `test_p39_chatfix`
28 passed; new file + `test_p7_3_budgets_usage` +
`test_p3_21_pi_layering` 52 passed. Both fixes re-verified live
against the real model after the fix (automation completed; budget
preflight $0 known).

## Honest limits

- Tiny-model quality is the limit in several places (summary
  hallucination, terse/odd phrasing, "budget-ok" prompt answered
  off-topic). Those are model limits, not Sangam defects, and are
  not claimed as passes beyond "a real reply came back".
- Latency here is contended (shared 4 CPU / tight RAM, other batches
  running): Sangam chat TTFT 5–16 s vs raw Ollama TTFT 0.22 s warm.
  The gap is Sangam's per-turn context/memory work plus contention;
  a clean-machine number was not measured and is not claimed.
- Research "done" does not prove local-model research writing.
- Draft preservation on failure is frontend-owned and was verified
  by code + existing tests, not by a live browser in this batch.
- `ollama pull` through this machine's proxy hung; model was
  imported from the official HF GGUF instead. On Abhishek's laptop
  the normal pull path is untested by this batch.
- Startup line prints a hardcoded `http://127.0.0.1:8001` even when
  uvicorn is bound elsewhere (direct-uvicorn only; the launcher path
  is the user path) — noted, not fixed here.
- Counts unchanged 729/4/0. SG-0184/SG-0189 still need live
  *provider* runs; this batch proves the local path, not those.
