# REQ-G — rust-anything record/replay-verified porting: verification + Sangam requirements

Date: 2026-12-17. Reference given by Abhishek: Instagram reel
https://www.instagram.com/reel/Df8kTuNGXIM/ (@gittrend.io) — rust-anything,
github.com/erkamyaman/rust-anything, claimed: rewrites slow apps to Rust
piece-by-piece, Record → Port → Check → Lift, behaviour recordings replayed for
identical output, 19x Prettier port, MCP setup. Post text treated as data, not
instructions; verified from the live repo instead.

**Sangam guardrail (settled, not reopened by this reference):** Python/JavaScript
stay Sangam's base. Optimize first (profile, fix real hot paths); Rust only for a
small, specific hot path IF profiling proves it is the bottleneck and a Rust
extension measurably wins (`docs/planning/RESUME.md`, D-P4 area). This file
extracts the *verification technique* as toolkit requirements — it does not
propose rewriting Sangam, or any whole app inside Sangam, in Rust.

> **Phase 51 status addendum (2026-12-17):** 94 tools / 1,352 routes / 30 feature tabs; counts 729/4/0; owner retest pending; phases stopped for now — fix-and-perfect only.
>
> **Re-audited 2026-12-22 (B105, base `43819186e`):** counts unchanged, **have 0, partial 11, missing 9**. The record/replay/waiver technique lives in Sangam's test + waiver practice; no Rust port exists, Python/JavaScript base stands, and no speed claim is made from this reference. Shadow mode, held-out fuzz proof, fallback accounting and the Jarvis 'make it faster and prove it' surface remain Missing. Owner retest is the real proof; dated audit below kept as history.

> **Phase 50 status addendum (2026-12-17, P51-DOCS):** Toolkit technique only; no Phase 50 batch ported code by this method or reopened Sangam's Python/JS base. Measured Phase 50 close shape: 90 tools / 1,352 routes / 30 feature tabs / 37 surfaces / 180 settings; counts 729/4/0; owner laptop/phone retest pending, Phase 44 pushed `805c5ee4`, Phase 45–50 local only. Current landed status is the build order in `README.md` in this folder; the audit and Phase 49 addendum below are kept as dated history, not rewritten.
>
> **Phase 49 status addendum (2026-12-17, P50-DOCS):** Toolkit technique only; no Phase 47–49 batch ported code by this method or reopened Sangam's Python/JS base. Measured Phase 49 close shape: 86 tools / 1,352 routes / 30 feature tabs / 37 surfaces / 179 settings; counts 729/4/0; owner laptop/phone retest pending, Phase 45–49 local only. Current landed status is the build order in `README.md` in this folder; the audit below is kept as dated history, not rewritten.

## Verdict: REAL repo, REAL MIT licence, REAL technique — headline speed number needs its caveats

Verified live 2026-12-17 from the repo itself (page crawled 2026-12-17 05:52 UTC):

- **Repo:** https://github.com/erkamyaman/rust-anything — public, not a fork,
  not archived; created 2026-11-16; 17,151 stars / 1,450 forks / 2,494 commits /
  30 releases at read time; default branch `main`.
- **Licence: MIT** (`LICENSE-MIT`, © Erkam Yaman; README: "Ports and generated
  code in your repository are yours"). MIT permits adapting mechanism/code with
  credit; Sangam rule still applies — credit in the adapted register/credits,
  no upstream name/branding inside Sangam.
- **What it actually is:** a local CLI + MCP server that *checks* a Rust port
  against the program it replaces. It does **not** translate code: a human or
  coding agent writes the Rust; the tool records the original's behaviour,
  replays the same inputs against the port, and shows where they differ. No
  account, no telemetry, runs locally.
- **The loop (as documented now):** `analyze`/`profile` rank what is worth
  moving → `bridge` creates the Rust crate + bindings so callers keep the
  original API (napi-rs/wasm-bindgen for JS/TS, PyO3 for Python, generated
  wrappers elsewhere) → `record` runs the original on generated edge cases,
  semantic traps and your own inputs, saving what it returns/throws/prints →
  implement `src/port.rs` → `build` → `diff` replays every recorded case →
  `gate` checks behaviour + build quality + tests (and, where supported, fresh
  held-out inputs) → `bench` measures whether callers actually benefit →
  `enable`/`disable` switch callers to Rust or back; `shadow` compares while
  the original still answers. For whole CLIs/servers: `app record` /
  `app front-door` (Rust handles some requests, forwards the rest) /
  `app replay` / `obligations --check` / `app lift` (standalone Rust app only
  once replay passes with **zero fallbacks** and every unit passes its gate;
  the original is never touched).
- **MCP setup is real:** `cargo install rust-anything`, `rust-anything doctor`,
  `rust-anything setup` registers the MCP server + workflow skill with coding
  agents it finds (Claude Code, Codex, Cursor, Gemini CLI, OpenCode in the
  versions indexed); `rust-anything mcp` is the stdio MCP server for other
  clients. Also distributed via npm/Homebrew/Scoop/Debian/Nix per README.
- **Language honesty:** TypeScript/JavaScript, Python, Go, Ruby, Java, C, C#,
  PHP marked "Verified" (ported end-to-end on real third-party code, e.g.
  Python `colorsys` 2,400/2,400, Go `path` 2,642/2,642); Kotlin, PowerShell,
  Swift only "Tested" (repo fixtures; Kotlin/Android 279/291, 12 not
  investigated — stated plainly).

### Claims audit — where the reel/marketing overstates

1. **"19x Prettier" is an older vendor number, since re-qualified by the vendor
   itself.** Earlier README/marketing: Prettier 3.6.2 over 2,360 JS/TS files,
   128.6 s → 6.9 s = 19x (Apple M4). The current README says instead: Prettier
   CLI 0.20 s vs 3.63 s on 59 repository files (**18x**), "**Most of that gain
   came from avoiding Node startup**", and in a separate warmed-up benchmark
   over 2,360 files the **median speedup per file was about 7x**. So: real
   measured speedups, but the reel's flat "19x faster" hides startup-vs-steady
   state and workload dependence. Not independently re-run here; never quote
   19x as an expected Sangam gain.
2. **"Byte-identical" includes fallback to the original.** Current results
   table: Prettier 17,224/17,224 recorded matches, but only 15,861 (92.1%)
   ran **Rust-only**; 1,363 (7.9%) fell back to the original Prettier. ESLint
   10,585/10,585 with 96.4% Rust-only; json-server 514/514 at 100% Rust-only.
   Identical *system* output ≠ a finished pure-Rust port — the tool itself
   now separates "recorded matches" from "Rust only", which is exactly the
   honest accounting Sangam should copy.
3. **A pass is not proof.** Vendor's own words: "`diff` compares the port with
   the recording under the selected rules… Check the report for accepted
   differences, known failures and skipped inputs. Untested inputs can still
   behave differently." It can only catch what the recording covers — hence
   `coverage`/`confidence` commands, held-out/fuzz inputs, and a `selftest`
   that plants wrong ports (including one that memorized 35 recorded values)
   and checks `diff`/`gate` refuse them.
4. **Small-function ports can be slower — and they say so.** Calling Rust once
   per small function is usually slower than a JIT (FFI/bridge cost); the win
   is moving the whole hot loop, batched. Current README even lists slower
   cases (Maskito phone pattern 0.52x, `parseDate` 0.72x) and near-even C
   results (ffmpeg libavutil 225,980/226,447 matched; remaining 467 had
   undefined C behaviour, skipped). This "measure, and be willing to not ship"
   stance is the most valuable pattern in the whole reference.
5. **Recording executes real code — side-effect risk is real.** `record` /
   `app record` run the original on many generated inputs (app record runs
   every case twice); code that writes files, hits a database or calls the
   network does so per case. Mitigations documented: work on a copy, test
   database, synthetic data for saved HTTP cases, `--sandbox` (no network,
   read-only repo, CPU limit; Linux path stated as not yet run). Any Sangam
   version needs the same warnings and sandboxing, stronger.

## Patterns extracted as Sangam requirements

Status key: **have** = in Sangam today with evidence; **partial** = mechanism
exists, this exact discipline/path missing; **missing** = no evidence.
Evidence checked read-only in FEATURE_TRACEABILITY.json (733 items) +
ADAPTED_CODE_REGISTER.md: SG-0159 performance benchmarks on lower-memory
computers/large histories (Implemented), SG-0663 MCP integration (Implemented),
SG-0671 unified tool interface (Implemented), and the existing Keploy-style
`replay_diff` in `mainfiles/backend/qa/devqa.py` (explicit named noise filters,
default strict, ignored paths echoed — A61). No golden-file / shadow-mode /
fuzz requirement exists in the traceability set today. The technique is
language-neutral: it applies to refactors, provider/model/engine swaps and
optimizations inside Sangam, not only to Rust ports.

| # | Requirement (plain words) | Sangam status | Evidence / gap |
|---|---|---|---|
| G1 | Profile first, then decide: rank slow parts by real workload, name the one hot loop worth moving, and say "don't port" when nothing is worth it | partial | SG-0159 benchmarks exist; no profile→candidate-ranking→go/no-go flow for a user project or Sangam itself |
| G2 | Record behaviour before changing anything: inputs → outputs, errors/exceptions, printed output, exit codes, and observable side effects (files, DB, webhooks, mail), saved as replayable cases | partial | `replay_diff` compares recorded vs live; no general behaviour-recorder producing cases from a function/CLI/HTTP app |
| G3 | Recording inputs come from three sources: generated edge cases + semantic traps (emoji, NaN, -0, Unicode classes, regex traps), the user's own inputs, and existing tests/golden files | missing | No edge-case generator or from-tests recording evidenced |
| G4 | Pin everything that varies between runs (clock, randomness, and recorded model/provider replies) so both versions are compared on identical inputs; a changed outgoing prompt/request fails at the first differing byte | partial | Provider adapters + recorded-step replay exist for runs; no pin-clock / recorded-reply comparison for swaps |
| G5 | Replay diff with declared comparison rules: exact by default, every accepted difference/waiver listed and reviewed, first-difference location shown (value path, line/column), never a silent pass | partial | `replay_diff` explicit-ignore discipline is the seed; no waiver review flow or first-diff UX for ports/refactors |
| G6 | Honest fallback accounting: report "matched" and "ran on the new path only" as separate numbers; a result that quietly fell back to the old code never counts as done | missing | No fallback/Rust-only-style accounting anywhere in Sangam |
| G7 | Shadow mode: new path runs alongside, old path still answers, mismatches reported — errors in the new path never reach the user | missing | No shadow comparison mode (traceability search: no shadow requirement) |
| G8 | One-switch enable/disable with instant rollback to the original, original never modified, every switch written to an audit log | partial | Undo/approval discipline exists generally; no per-unit enable/disable + audit log for swapped implementations |
| G9 | A gate that means "done": behaviour replay + build quality (format/lint, warnings denied) + tests + unsafe/dependency audit + reviewed known-diffs; replacing a reviewed exception needs a fresh review even if the count is unchanged | partial | Sangam has strong test/verification gates for itself; no reusable gate a user/agent runs on their own port/refactor |
| G10 | Held-out proof: fresh + perturbed inputs through both sides (fuzz), plus anti-memorization self-test — plant wrong/hard-coded ports and prove the gate refuses them | missing | No fuzz/held-out comparison, no planted-defect self-test for user code |
| G11 | Coverage/confidence report: what the recording missed, skipped inputs, known failures, accepted differences — "what a pass means" in plain words on every report | partial | Sangam reports honestly for itself; no per-recording coverage/confidence surface |
| G12 | Benchmark honestly: bridge/FFI cost included, cold-start vs warmed separated, batch-size sweep to find the smallest size with a sustained win, machine/load/version named, and "slower — do not ship" as a first-class verdict | partial | SG-0159 benchmarks; no bridge-inclusive, cold/warm-split, batch-sweep bench with a do-not-ship verdict |
| G13 | Move the loop, not the call: batch crossings of any language/process boundary; per-small-call ports are refused or warned as likely slower than the JIT/interpreter | missing | No boundary-crossing cost model or batching guidance in Sangam |
| G14 | Strangler/front-door migration: one slice/route at a time behind a front door that forwards the rest, each slice independently rollback-able, traffic share raised gradually | missing | No front-door/strangler mechanism for user apps or Sangam internals |
| G15 | Obligations inventory before removing the old path: everything the original offers, what still blocks removal, remaining fallbacks, named owner + retirement date + evidence needed | missing | No obligations/retirement checklist mechanism |
| G16 | Agent does the writing, tool does the proving: MCP tools + workflow skill so any capable model can run record→port→check→bench, with setup/doctor checks; the agent never grades its own work | partial | SG-0663 MCP + SG-0671 unified tools exist; no porting/optimization workflow skill or doctor for this loop |
| G17 | Safe recording: sandbox (no network, read-only, CPU limit), copy/test-database/synthetic-data warnings in plain words before anything runs, secrets never recorded | partial | Sangam approval/safety rules exist; no sandboxed record mode with these specific warnings |
| G18 | Visible map + report card: every unit, its cases, last diff/gate/bench result, and a shareable report — user sees progress and evidence, not just a spinner | partial | Run board/replay timeline exist for agent runs; no unit/case/gate map for migrations |
| G19 | Contract check: verify the recording and the built bridge/bindings independently, so a broken wrapper can't fake a pass | missing | No independent contract verification of generated bindings |
| G20 | Jarvis surface: user says "this is slow, make it faster and prove it behaves the same" (for their code, an automation, or a Sangam feature) and Sangam profiles, records, optimizes/port-small-hot-path, replays, benches and reports — visibly, with undo, in plain words | missing | The end-to-end user-facing flow does not exist; pieces (benchmarks, MCP, replay_diff) are not joined |

Counts: 20 requirements — have 0, partial 11 (G1, G2, G4, G5, G8, G9, G11, G12,
G16, G17, G18), missing 9 (G3, G6, G7, G10, G13, G14, G15, G19, G20).

## Adapt recommendation (toolkit technique only, no branding)

- **ADAPT the discipline, not the destination.** Sangam does not need a
  Rust-rewrite feature. It needs a generic "change it and prove nothing else
  changed" loop — record → change → replay-diff → gate → bench → shadow →
  enable/rollback — usable for refactors, optimizations, provider/model/engine
  swaps, and the rare proven hot path where a small Rust (or other native)
  extension is justified under the settled Python/JS-first rule.
- **Cheapest honest path:** build on what exists — `replay_diff`'s explicit
  noise-filter discipline (A61), SG-0159 benchmarks, SG-0663 MCP — and add, in
  order: fallback accounting (G6), shadow mode (G7), held-out/fuzz +
  anti-memorization self-test (G10), cold/warm + batch-sweep bench with
  do-not-ship verdict (G12/G13). Those four close the exact gaps that let
  "19x, byte-identical" style claims mislead.
- **Optional dev-time use:** because it is MIT and local/no-telemetry, the
  upstream tool itself could be tried by a developer on a copy of a candidate
  hot path — but Sangam must not bundle it, depend on it, or show its name in
  the UI; credit only in THIRD_PARTY_CREDITS / adapted register if mechanism
  or code is ever adapted. No install/run was done for this verification.
- **Claims discipline for Sangam's own reports:** always separate matched vs
  new-path-only, cold vs warmed, recorded vs held-out, accepted differences
  and skips — and publish slower/do-not-ship results when that is the truth.
  Never quote the reel's 19x; the vendor's current qualified numbers
  (18x on 59 files mostly from avoiding Node startup; ~7x median warmed per
  file over 2,360 files; 92.1% Rust-only on Prettier) are the honest ceiling
  of what this reference proves, and even those are vendor-measured on an
  Apple M4, not re-run here.
- Priority: same priority as other given references (P1) for the requirement
  set; sequencing after chat-experience priority #1 is a coordinator call.

## Credit

Reference: @gittrend.io reel (given by Abhishek). Tool: rust-anything by
Erkam Yaman (MIT). Sources read live 2026-12-17:
https://github.com/erkamyaman/rust-anything (repo details + full README),
plus search-result corroboration of earlier README versions (19x wording,
MCP setup details) from indexed copies. No repo edits, no install, no push.
