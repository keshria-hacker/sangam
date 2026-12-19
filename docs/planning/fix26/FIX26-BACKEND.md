# FIX26-B — backend speed/performance/memory (worker B)

Base `de57532c` (fix25 seam), branch `fix26-b`, worktree
`sangam-fix26-b`. Phases stopped, no new features, no push.
6 defect groups fixed, regression tests in
`tests/test_fix26_backend.py` (9 tests). Timings on the throttled
VM under parallel workers — relative only; counts/bytes exact.

## Groups

1. **RAG retrieval ran inline on the event loop**
   (`chat_stream_routes.py`, `knowledge_routes.py`,
   `notebooks_routes.py`, `workflows.py`, `learn/classroom.py`):
   embedding + Chroma query + BM25 tokenize/rerank is synchronous
   CPU/IO; in chat it froze every other chat/phone poll for the
   whole retrieval, twice on a weak-grade corrective retry.
   Knowledge search did it in all three modes plus its retry,
   notebook source text per file source, workflow
   retrieve/knowledge_search nodes, and scoped lessons before the
   lesson even started. All now `asyncio.to_thread` with the same
   callables/arguments (module-global patch points preserved);
   knowledge routes 710/814 already had this precedent.
2. **Persona registry re-parsed YAML per call**
   (`persona_registry.py`): `load_personas()` re-read and
   YAML-parsed every persona file on personas list/suggest and
   debate create + runner, sync on the loop — ~83 ms median for
   the bundled 13 here. Now a bounded (4-root) cache keyed by a
   (path, mtime_ns, size) fingerprint: any edit/add/remove
   reloads on the next call, callers get copies so mutation
   cannot poison the cache, warm median ~0.4 ms.
   `validate_roster` still parses fresh.
3. **Workspace tree scans enumerated vendored trees**
   (`agent_runtime/ponytail.py`, `skills/minimalism.py`,
   `code_lsp.py`): `sorted(root.rglob("*"))` materialised every
   path including .venv/node_modules/.git (skipped only after
   enumeration) and candidates were read whole; minimalism's
   skip set missed `.venv-linux` entirely, so site-packages was
   grepped and third-party `shortcut:` markers reported as user
   debt. Now skip-dirs prune during `os.walk`, only candidates
   are collected+sorted (identical set/order), lines stream with
   a substring gate before each regex. code_lsp definitions also
   kept AST-parsing every file after the 200-result cap
   (break-inner only) and completion/definitions parsed files
   that cannot contain the word/prefix. Line numbering now
   follows universal newlines (editor lines), not `splitlines`
   exotic separators. Harvest on this repo was ~744 ms median
   before (no venv in this worktree; owner's workspace with a
   venv pays the enumeration this removes).
4. **`docs_symbol_links` was docs x symbols regex searches**
   (`code_depth.py`): `sorted(names)` rebuilt per doc, one regex
   search per symbol over up to 200k chars, whole file read then
   sliced. Now names sort once, word-shaped names resolve
   against the doc word set (small sets keep substring gate +
   exact regex; non-word names keep the exact regex), prefix
   read is bounded. Output order/limit identical, fuzz-pinned
   against the old semantics in tests. Honest limit: 100 docs x
   5,000 symbols still tokenises ~2 MB of doc text (~1.2 s of
   findall under throttle here); the old shape was millions of
   regex searches over the same text.
5. **Skill registry races + unbounded retention**
   (`skills/registry.py`, `skills/discovery.py`,
   `agents_routes.py`): singleton construction raced across
   threads (two registries built, one silently won) and
   concurrent reloads interleaved; now double-checked under a
   lock, reload serialised. `_parse_skill_file` retained an
   unbounded SKILL.md body as `prompt_template` for the process
   life; capped at the importer's 5 MiB, and discovery's
   failure-reason read is prefix-bounded with a plain too-large
   reason. Registry refresh, first registry load and pack
   listing in agents routes moved off the event loop.
   `agent_knowledge_context` project parts assembly was
   projects x files; now one pass, order preserved (composite
   PK means no duplicate links to dedupe).
6. **First-load trim** (`frontend/js/app.js`): 454,054 B gz of
   the 455,000 budget. The LAN http-banner module (1,277 B gz)
   was eager though it can only show on a non-loopback `http:`
   origin. Now dynamic-imported behind a superset guard (exact
   loopback shapes skip the fetch; `localhost.evil.com` still
   loads it and the module's own check decides). Behaviour on
   loopback/https identical, banner still shows on LAN http.
   First load **453,020 B gz**, headroom 1,980 B.

## Verification

- `tests/test_fix26_backend.py`: 9 passed (isolated,
  `--cached-embeddings --scratch-dir /dev/shm/s26b`).
- Neighbours isolated: fix26 + p3-56 ponytail + batch10 agent
  skills + p3-61 classroom + fix25 backend **92 passed**;
  deep_skills + p8-misc1 + p8-code2 + fix24-speed **54 passed,
  1 failed** — the failure is `test_fix24_speed`'s exact
  first-load pin (452,834), already stale at base `de57532c`
  (actual 454,054 before this round); seam owns pin updates.
  fix9-speed **13 passed**. deep_knowledge 7 passed before the
  combined run timed out under throttle in phase3-workflows
  (not claimed).
- Ruff: new test file clean. `node --check` on app.js clean.

## Honest remaining

- Owner laptop/phone retest pending after a push he instructs;
  rounds 9–26 local only. No zero-defect claim.
- Cold local-model first reply still seconds-scale; composer
  breadth unchanged (UI workers).
- Retrieval still costs what it costs in the worker thread;
  this round stops it freezing unrelated requests, it does not
  make embedding/Chroma itself faster.
- 4 Partials stay Partial; wake word not shipped.
