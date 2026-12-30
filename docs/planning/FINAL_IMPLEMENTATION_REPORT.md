# Final implementation report — 298-partials programme (SG-0619)

Generated 2026-12-06 from the repo records (generator `test-results/close-report-gen.py`). Branch `integration/full-program`, HEAD `d0dfbee` (`d0dfbee898c15a4057654130dabebdd29db44e7c`). Every number below is derived from `git log`, `docs/planning/FEATURE_TRACEABILITY.json`, `docs/planning/RESUME.md`, `docs/planning/CODEX_PROGRESS.md`, or a named test log — never asserted from memory.

## 1. Outcome

- **Final counts: 729 Implemented / 4 Partially implemented / 0 Not implemented out of 733.**
- Programme baseline (2026-12-03, `b5c7e0a`): 435 Implemented / 298 Partially implemented / 0 Not implemented out of 733.
- **Flipped during the programme: 294 of 298** Partially implemented rows; **4 remain Partial** (listed in §5).
- Not implemented reached 0 before the programme started (435/294/4 on 2026-11-29 → 435/298/0 on 2026-12-03) and stayed 0 throughout.
- The programme ran 44 batches (43 checkpointed + this close-out batch) over 2026-12-04 → 2026-12-06, 170 commits from the baseline to HEAD, all local except the two snapshot pushes recorded in RESUME.md (2026-12-03, 2026-12-05 to the new branch `integration/full-program-2026-12-05` at 637/96/0 — later batches are local-only).
- Five-state identification at the final counts (`FEATURE_INVENTORY.json`): {'Implemented': 726, 'Partial': 4, 'Not Verified': 3}. Acceptance-test coverage (`ACCEPTANCE_TEST_COVERAGE.json`): 729 implemented, 726 with a named acceptance test, 3 with a recorded reason, 0 unresolved; 261 name an error state (see §6 — the keyword count is a lower bound, not a claim).

## 2. Method and honesty rules

- The 2026-12-05 directive was to make all 298 Partially implemented rows fully done, P0 first, one verified batch at a time; the 2026-12-04 delegation let Muse decide open product questions on the merits and record the reasoning, without stopping to ask.
- A row flipped to Implemented ONLY when its acceptance was genuinely met and verified by executed tests — never from code inspection alone. A correct Partial beats a false Implemented. Each batch recorded its decisions in RESUME.md / CODEX_PROGRESS.md BEFORE implementing, verified with focused tests plus neighbours, proved new tests non-vacuous on the stashed baseline, and reconciled the full isolated suite in quarters (the /dev/shm tmpfs fills on a single run — no single green run is ever claimed).
- Slices that need something this environment does not have — a live hosted-provider account, physical hardware, a live real-time voice engine — are recorded BLOCKED in the row's decision text, never claimed from fixtures.
- Work stayed local unless Abhishek gave a fresh explicit push instruction; the two snapshot pushes used the sync-record chunked path (≤1.5 MB per push-files chunk) because large pushes fail HTTP 413 and the snapshot route squashes history.

## 3. Counts progression (from git history)

Counts at every traceability-changing checkpoint commit, derived by `git show <commit>:docs/planning/FEATURE_TRACEABILITY.json` (generator input `test-results/close-git-series.json`). The series is monotonic: Implemented never decreases.

| # | Date | Checkpoint | Implemented / Partial / Not impl. | Flipped |
| --- | --- | --- | --- | --- |
| 0 | 2026-12-03 | `b5c7e0a` (baseline) | 435/298/0 | — |
| 1 | 2026-12-04 | `d481262` | 442/291/0 | +7 |
| 2 | 2026-12-04 | `8eb4a9a` | 444/289/0 | +2 |
| 3 | 2026-12-04 | `a1f423b` | 449/284/0 | +5 |
| 4 | 2026-12-04 | `11815bf` | 461/272/0 | +12 |
| 5 | 2026-12-04 | `5867f8d` | 475/258/0 | +14 |
| 6 | 2026-12-05 | `ef3b0ce` | 480/253/0 | +5 |
| 7 | 2026-12-05 | `87b8668` | 500/233/0 | +20 |
| 8 | 2026-12-05 | `4674e7c` | 514/219/0 | +14 |
| 9 | 2026-12-05 | `bdb159c` | 523/210/0 | +9 |
| 10 | 2026-12-05 | `45f7cf0` | 538/195/0 | +15 |
| 11 | 2026-12-05 | `3871d0f` | 548/185/0 | +10 |
| 12 | 2026-12-05 | `69d38dc` | 553/180/0 | +5 |
| 13 | 2026-12-05 | `2148846` | 565/168/0 | +12 |
| 14 | 2026-12-05 | `3e89479` | 578/155/0 | +13 |
| 15 | 2026-12-05 | `f47ee23` | 589/144/0 | +11 |
| 16 | 2026-12-05 | `e731f17` | 598/135/0 | +9 |
| 17 | 2026-12-05 | `2072f67` | 605/128/0 | +7 |
| 18 | 2026-12-05 | `a6f37dc` | 612/121/0 | +7 |
| 19 | 2026-12-05 | `b77fa9a` | 618/115/0 | +6 |
| 20 | 2026-12-05 | `0f62ed6` | 623/110/0 | +5 |
| 21 | 2026-12-05 | `e1e1399` | 627/106/0 | +4 |
| 22 | 2026-12-05 | `155df01` | 631/102/0 | +4 |
| 23 | 2026-12-05 | `b928be7` | 637/96/0 | +6 |
| 24 | 2026-12-05 | `00f81bd` | 641/92/0 | +4 |
| 25 | 2026-12-05 | `4171b2e` | 651/82/0 | +10 |
| 26 | 2026-12-05 | `56173bd` | 656/77/0 | +5 |
| 27 | 2026-12-05 | `5052c56` | 658/75/0 | +2 |
| 28 | 2026-12-05 | `816a2ff` | 661/72/0 | +3 |
| 29 | 2026-12-05 | `c8f899f` | 664/69/0 | +3 |
| 30 | 2026-12-05 | `7cb7c4c` | 666/67/0 | +2 |
| 31 | 2026-12-05 | `689ae72` | 669/64/0 | +3 |
| 32 | 2026-12-05 | `76dfc47` | 674/59/0 | +5 |
| 33 | 2026-12-06 | `55f1ebd` | 676/57/0 | +2 |
| 34 | 2026-12-06 | `93ea1b9` | 678/55/0 | +2 |
| 35 | 2026-12-06 | `01a3352` | 683/50/0 | +5 |
| 36 | 2026-12-06 | `261c703` | 686/47/0 | +3 |
| 37 | 2026-12-06 | `bbf944c` | 688/45/0 | +2 |
| 38 | 2026-12-06 | `01240cf` | 699/34/0 | +11 |
| 39 | 2026-12-06 | `8d0f9d4` | 703/30/0 | +4 |
| 40 | 2026-12-06 | `e7fcb17` | 711/22/0 | +8 |
| 41 | 2026-12-06 | `50a50fa` | 716/17/0 | +5 |
| 42 | 2026-12-06 | `c032f17` | 718/15/0 | +2 |
| 43 | 2026-12-06 | `b50f0a8` | 724/9/0 | +6 |
| 44 | 2026-12-06 | close-out (this batch, impl `d0dfbee`) | 729/4/0 | +5 |

## 4. Per-batch table

Batch subjects are the checkpoint commit subjects (verifiable with `git log`). Implementation commits are the batch's non-checkpoint commit(s) in the range between checkpoints (`test-results/close-batch-pairs.json`). Suite evidence is the reconciled full-isolated-suite figure stated in the matching RESUME.md VERIFIED section where the section states one; otherwise the section is cited and no figure is invented.

| # | Date | Batch (checkpoint subject) | Impl commit | Counts after | Suite evidence (reconciled full suite) |
| --- | --- | --- | --- | --- | --- |
| 1 | 2026-12-04 | docs(sangam): record P0 cluster A batch (7 rows Implemented, SG-0010/SG-0031 stay Partial) | `b5b3dc7` | 442/291/0 | see RESUME.md |
| 2 | 2026-12-04 | docs(sangam): record P0 cluster B batch (SG-0033/SG-0086 Implemented, AT pass blocked) | `2ddcf89` | 444/289/0 | see RESUME.md |
| 3 | 2026-12-04 | Sangam: docs checkpoint for P0 cluster C batch (SG-0040/0041/0042/0043/0054) | `48f65b6` | 449/284/0 | see RESUME.md §December 5 P0 cluster C batch (VERIFIED 2026-12-05, SG-0040/… |
| 4 | 2026-12-04 | Sangam: docs checkpoint for P0 cluster D batch (SG-0113-0119/SG-0122/SG-0129/SG-0130/SG-0132/SG-0134/SG-0137) | `a046c8a` | 461/272/0 | see RESUME.md |
| 5 | 2026-12-04 | Sangam: docs checkpoint for P1 provider adapters + capability routing | `48d9233` | 475/258/0 | see RESUME.md §December 5 P1 provider adapters + capability routing accepta… |
| 6 | 2026-12-05 | Sangam: docs checkpoint for P1 resilience contracts SG-0402/0403/0425/0426/0429 | `3f23161` | 480/253/0 | 2,234 passed / 108 skipped / 0 failed |
| 7 | 2026-12-05 | Sangam: docs checkpoint for P1 security theme SG-0110/0139/0142-0152/0239/0498/0276/0285/0365/0499/0543/0582/0… | `fa13f45` | 500/233/0 | 2,285 passed / 108 skipped / 0 failed |
| 8 | 2026-12-05 | Sangam: docs checkpoint for P1 model-output-quality eval harness SG-0206/0231/0232/0242/0243/0244/0245/0250/02… | `8105e9f` | 514/219/0 | 2,353 passed / 108 skipped / 0 failed |
| 9 | 2026-12-05 | Sangam: docs checkpoint for P1 data-analysis workspace SG-0701/0702/0703/0704/0706/0707/0708/0709/0710 | `08f5767` | 523/210/0 | 2,370 passed / 108 skipped / 0 failed |
| 10 | 2026-12-05 | Sangam: docs checkpoint for P1 document/artifact capability SG-0316-SG-0328/SG-0335-SG-0345/SG-0376 | `3cb73ad` | 538/195/0 | 2,393 passed / 108 skipped / 0 failed |
| 11 | 2026-12-05 | Sangam: docs checkpoint P1 workflow-tasks SG-0634-SG-0645 (10 rows flipped) | `86af7da` | 548/185/0 | 2,451 passed / 108 skipped / 0 failed |
| 12 | 2026-12-05 | Sangam: docs checkpoint P1 browser-behaviour SG-0650-SG-0658 (5 rows flipped) | `cb9b4b8` | 553/180/0 | see RESUME.md §December 5 P1 browser-behaviour acceptance checklists (VERIF… |
| 13 | 2026-12-05 | Sangam: docs checkpoint P1 response-quality SG-0488-SG-0505 (12 rows flipped) | `53242cc` | 565/168/0 | 2,519 passed / 108 skipped / 0 failed |
| 14 | 2026-12-05 | Sangam: docs checkpoint P1 UI-polish / streaming / performance SG-0507-SG-0529 (13 rows flipped) | `878312c` | 578/155/0 | see RESUME.md |
| 15 | 2026-12-05 | Sangam: docs checkpoint — P1 performance cluster verified (11/11 flipped) | `b4abfd4` | 589/144/0 | 2,690 passed / 108 skipped / 0 failed |
| 16 | 2026-12-05 | Sangam: docs checkpoint — P1 agent-behaviour batch verified (9/9 flipped) | `374d4b1` | 598/135/0 | see RESUME.md §December 5 P1 agent-behaviour acceptance checklists (DEFINED… |
| 17 | 2026-12-05 | Docs checkpoint: P1 research-behaviour (SG-0286/0287/0291-0295) verified | `b1da657` | 605/128/0 | see RESUME.md §December 5 P1 research-behaviour acceptance checklists (DEFI… |
| 18 | 2026-12-05 | Docs checkpoint: P1 chat-behaviour (SG-0351/0352/0353/0356/0363/0477/0502) verified | `a2ee6fc` | 612/121/0 | see RESUME.md |
| 19 | 2026-12-05 | P1 skills cluster (SG-0101/0102/0103/0107/0108/0111): docs checkpoint + verification fixes | `1d4370b` | 618/115/0 | see RESUME.md |
| 20 | 2026-12-05 | P1 code-behaviour cluster (SG-0246/0248/0249/0260/0262): docs checkpoint + verification fixes | `89eefc6` | 623/110/0 | 2,726 passed / 108 skipped / 0 failed |
| 21 | 2026-12-05 | P1 research-verification cluster (SG-0300/0301/0302/0303): docs checkpoint + verification fixes | `f9fbdb1` | 627/106/0 | 2,749 passed / 108 skipped / 0 failed |
| 22 | 2026-12-05 | Docs: P1 continue-retry batch (SG-0369/0378/0379/0388) verified — 631/102/0 | `0b1eeb5` | 631/102/0 | 2,763 passed / 108 skipped / 0 failed |
| 23 | 2026-12-05 | Docs: P1 multi-model-eval + routing-cost-eval batch (SG-0712/0713/0714/0715/0716/0718) verified — 637/96/0 | `0e775a7` | 637/96/0 | 2,789 passed / 108 skipped / 0 failed |
| 24 | 2026-12-05 | Docs: P1 export/import batch (SG-0097/0168/0169/0171) verified — 641/92/0 | `6813178` | 641/92/0 | 2,813 passed / 108 skipped / 0 failed |
| 25 | 2026-12-05 | Docs: P1 remaining UI-polish batch (SG-0010/0161/0233/0255/0258/0259/0372/0373/0382/0385) verified — 651/82/0 | `d2c3f0d` | 651/82/0 | see RESUME.md §December 5 P1 remaining UI-polish acceptance checklists (DEF… |
| 26 | 2026-12-05 | Docs: P1 workspace-features batch (SG-0720/0722/0724/0732/0733) verified — 656/77/0 | `67d5b10` | 656/77/0 | 2,840 passed / 108 skipped / 3 failed |
| 27 | 2026-12-05 | Docs: P1 response-quality closable stragglers batch (SG-0178/0183) verified — 658/75/0 | `7918252` | 658/75/0 | 2,851 passed / 108 skipped / 12 failed |
| 28 | 2026-12-05 | Docs: docs/process + backward-compat batch (SG-0173/0174/0602) verified — 661/72/0 | `125c43c` | 661/72/0 | 2,889 passed / 108 skipped / 2 failed |
| 29 | 2026-12-05 | Docs: workspace-completeness batch (SG-0088/0092/0093) verified — 664/69/0 | `d60f31c` | 664/69/0 | 2,901 passed / 108 skipped / 2 failed |
| 30 | 2026-12-05 | Docs: ownership-residual batch (SG-0094/SG-0095/SG-0147) verified — 666/67/0 | `a2b11fc` | 666/67/0 | 2,901 passed / 108 skipped / 2 failed |
| 31 | 2026-12-05 | Docs: code-quality batch (SG-0590/SG-0591/SG-0592) verified — 669/64/0 | `ffd9b61` | 669/64/0 | 2,913 passed / 108 skipped / 2 failed |
| 32 | 2026-12-05 | Docs: browser-behaviour residuals batch (SG-0648/SG-0649/SG-0652/SG-0655/SG-0656) verified — 674/59/0 | `0e879b2` | 674/59/0 | 2,938 passed / 108 skipped / 1 failed |
| 33 | 2026-12-06 | Docs: P2 extensibility batch (SG-0172/SG-0175) verified — 676/57/0 | `5ec44ac` | 676/57/0 | 3,027 passed / 108 skipped / 1 failed |
| 34 | 2026-12-06 | Docs checkpoint: P0 leftovers batch (SG-0031/SG-0045) — both rows Implemented | `489217a` | 678/55/0 | 3,031 passed / 108 skipped / 3 failed |
| 35 | 2026-12-06 | Docs: validation + compute cluster checkpoint (SG-0227/0230/0348/0393/0475) | `d9b3e6f` | 683/50/0 | 3,082 passed / 108 skipped / 3 failed |
| 36 | 2026-12-06 | Docs: safety + notifications audit checkpoint (SG-0384/SG-0647/SG-0139) | `5e43989` | 686/47/0 | 3,106 passed / 108 skipped / 3 failed |
| 37 | 2026-12-06 | Docs: skills discovery + provenance checkpoint (SG-0099/SG-0109) — both rows Implemented | `096a480` | 688/45/0 | 3,127 passed / 108 skipped / 0 failed |
| 38 | 2026-12-06 | Docs: connector programme checkpoint (SG-0660/0661/0662/0664/0665/0667/0669/0670/0671/0672/0673) — all 11 rows… | `82bec51` | 699/34/0 | 3,126 passed / 108 skipped / 13 failed |
| 39 | 2026-12-06 | Docs: voice cluster checkpoint (SG-0678/SG-0683/SG-0684/SG-0685) — 4 rows Implemented, SG-0676 stays Partial | `5392cee` | 703/30/0 | 3,149 passed / 108 skipped / 12 failed |
| 40 | 2026-12-06 | Docs: vision + multimodal cluster checkpoint (SG-0688/SG-0689/SG-0692/SG-0694/SG-0695/SG-0696/SG-0697/SG-0699)… | `6efdd50` | 711/22/0 | 3,177 passed / 108 skipped / 12 failed |
| 41 | 2026-12-06 | Docs: provider-capability stragglers checkpoint (SG-0223/SG-0236/SG-0397/SG-0441/SG-0541) — all 5 rows Impleme… | `8146f70` | 716/17/0 | 3,227 passed / 108 skipped / 13 failed |
| 42 | 2026-12-06 | Docs: accessibility audit checkpoint (SG-0579/SG-0728) — both rows Implemented | `00f5bd3` | 718/15/0 | 3,229 passed / 108 skipped / 11 failed |
| 43 | 2026-12-06 | Docs: live-model response-quality stragglers checkpoint (SG-0185/0186/0187/0192/0305/0362) — 6 rows Implemente… | `28919c6` | 724/9/0 | 3,275 passed / 108 skipped / 1 failed |
| 44 | 2026-12-06 | Programme close-out (SG-0134/0605/0606/0619 + SG-0159 re-audit) | `d0dfbee` | 729/4/0 | 3280 passed / 108 skipped / 0 failed (quarters + integration; see §4.1) |

### 4.1 Close-out batch suite evidence

- Q0: 622 passed / 39 skipped / 0 failed (`test-results/isolated-pytest-20261206-103759.log`).
- Q1: 829 passed / 68 skipped / 0 failed (`test-results/isolated-pytest-20261206-104217.log`).
- Q2: 814 passed / 1 skipped / 0 failed (`test-results/isolated-pytest-20261206-104928.log`).
- Q3: 973 passed / 0 skipped / 0 failed (`test-results/isolated-pytest-20261206-110341.log`).
- Integration (4 files): 42 passed / 0 skipped / 0 failed (`test-results/isolated-pytest-20261206-111303.log`).
- Reconciled: **3280 passed / 108 skipped / 0 failed**; passed+failed = 3280 = previous batch total 3276 + 4 new tests. Skips unchanged at 108. No single green run is claimed.
- Failures: none in the reconciled run.
- Note: No test failures. The first Q3 attempt hit the runner's 540 s default timeout (exit 124) and was re-run with --timeout 1500, completing 973 passed / 0 skipped / 0 failed.

## 5. Remaining work — the 4 Partially implemented rows

- **SG-0095 — Keep tab permissions and data boundaries consistent with project ownership.** (priority P1). Chat History, streaming, export, project membership and saved sources enforce project ownership. Newly created, streamed, branched and restored conversations record their account owner. Conversations retained after project deletion stay private to the former project owner. New file, image and audio uploads, Image Studio and image edits, media-job audio and images, graph images, Chat image tool output and saved memories have account-level checks. Design projects follow the same rule: generated designs are owner-scoped, legacy designs stay installation-readable until claimed, and a Code Agent write or read of another account's design is denied before any file is touched. Legacy installation data and remaining deployment-level isolation are re-decided as deliberate non-goals (see the 2026-12-06 D-OWN2-4 entry at the end of this decision); the row stays Partially implemented on that basis. Ownership-residual batch (2026-12-06, D-OWN2-4, by delegation): the two remaining items are re-decided as deliberate non-goals, not unimplemented checks — (a) legacy installation data: ownerless legacy rows stay legacy-readable indefinitely under the legacy-allowance, already decided 2026-12-04 (single-owner as target direction, no deadline; closing it would mean forcibly claiming or deleting data other accounts can still read, or inventing owners); (b) remaining deployment-level isolation: defined here as isolation between separate Sangam deployments (each has its own database; nothing is shared across deployments to isolate) and DB-level enforcement (per-account databases / row-level security) as opposed to the application-layer checks — a re-architecture, not a requirement fix. SG-0095 stays Partially implemented: the acceptance, read strictly, is not fully met while legacy data remains deliberately cross-readable — a correct Partial beats a false Implemented.

- **SG-0184 — Automatic response format selection.** (priority P1). Intent emits layout guidance for steps, examples and citations. The explicit-format half is Implemented under SG-0348/SG-0505 (production requested-shape validation) and the inferred-layout half under SG-0206 (comparison-table guidance + layout checker). 2026-12-06 (D-RQ3-7, audit by execution): what remains is the model choosing a format for an unmarked request, which has no deterministic ground truth — a legitimate 2-step how-to FAILS the layout checker's >=3-step threshold and a comparison answered in good prose FAILS the table check, so any local threshold would mislabel correct replies. BLOCKED: closes only on a live provider run showing automatically-selected formats match content type across providers (no live provider account in this environment).

- **SG-0189 — Automatic adjustment of explanation depth for difficult questions.** (priority P1). Classifier selects more detailed guidance from complex intent. Detail-trigger and proficiency depth guidance are Implemented under SG-0178 (beginner → low + ELI5 line, expert → high + technical line, 'in depth' → detailed + comprehensive line). 2026-12-06 (D-RQ3-7, audit by execution): what remains is depth adapting to question difficulty itself, which has no non-arbitrary local definition — term density cannot separate 'What is a function?' (simple, 1 term) from 'Explain monads' (hard, 1 term), and a wrong depth call is user-visible (over-long answers). BLOCKED: closes only on a live provider run showing explanation depth tracks question difficulty across providers (no live provider account in this environment).

- **SG-0676 — Real-time two-way voice conversation where supported.** (priority P1). Voice Studio and Chat support staged transcription and speech. Real-time two-way voice conversation stays BLOCKED (2026-12-06, D-VOICE2-5): it needs a live real-time voice engine (a streaming duplex audio model / realtime WebSocket API with an API key) — none is installed, none is reachable, and no key exists in this environment. The staged/local portions (transcription, speech, VAD, summarization, language detection, voice-to-tool) are Implemented under SG-0678/SG-0683/SG-0684/SG-0685; nothing further is locally closable for this row.

## 6. Deliberate residuals and known limits

- **SG-0095 stays Partial by re-decision (D-OWN2-4):** legacy installation data stays legacy-readable indefinitely under the 2026-12-04 single-owner decision (closing it would mean forcibly claiming or deleting data other accounts can still read, or inventing owners), and deployment-level isolation (inter-deployment isolation plus DB-level enforcement) is a re-architecture, not a requirement fix. Both are deliberate non-goals, not unimplemented checks.
- **Acceptance-test error-state keyword coverage is a lower bound, not a claim:** 261 of 729 Implemented rows name an error state in their recorded tests and 348 name neither an interaction nor an error state. The classifier counts words in the row's one-line tests summary; a check may exercise a state without the words appearing. SG-0134 flipped on the criterion that every Implemented row names an executed acceptance test (726) or carries an explicit recorded reason (3), with 0 unresolved.
- **Known pre-existing split-run artifacts** (proven on the stashed baseline / standalone, never batch-caused): `test_api.py` provider-key deletion tests fail in split runs (pass 54/54 standalone); `test_provider_keys_scoping.py` fails in combined runs (passes 15/15 standalone); `test_voice.py`/`test_teams.py` fail disk-full on tmpfs but pass in smaller runs; `test_ttft_and_stage_timings_on_real_stream_route` is a timing flake (passes standalone); `test_db_hot_paths_query_profile` wall-clock threshold is flaky (fails identically on the stashed baseline; its statement-count assertion passes); `test_skill_discovery.py::test_discover_endpoint_returns_real_tree_inventory` is a split-ordering artifact (passes 9/9 standalone).
- **SG-0159 measured limits:** the buffered 25,000-message case exceeds a 512 MiB address-space cap (MemoryError, re-confirmed at HEAD); the buffered 10,000-message case passed on re-run after one flaky MemoryError at the cap, so buffered-path headroom is thin and run-to-run variable. The production history route streams in 64 KiB chunks server-side.
- **SG-0654 (no frontend trigger for the browser POST)** remains an open product item (needs an action-composer product decision, not a button) — recorded, not coded.
- **Live slices recorded BLOCKED in their rows, not claimed:** live hosted-provider acceptance (SG-0040–SG-0054 family, SG-0184/0189, connector live-service acceptance, research live web-search/model synthesis), physical screen-reader validation (SG-0579/SG-0728), live real-time voice engine (SG-0676), physical low-memory hardware and larger browser cases (SG-0159).

## 7. Follow-ups

- **Push:** the 729/4/0 state is local-only. Push only on a fresh explicit instruction from Abhishek, following the snapshot/sync-record path (the 2026-12-05 new branch `integration/full-program-2026-12-05` holds 637/96/0; the local branch is 194 commits ahead of old origin `5594bb9` with diverged history — do NOT pull/merge blindly).
- **Milestone ping:** Abhishek asked to be pinged ONLY when Sangam hits all 733 done. The programme ends at 729/4/0 with 4 blocked/by-decision partials, so the honest final state is reported to him instead of the 733 ping; the `sangam-733-milestone` hook stays enabled and will fire only if a later change reaches 733/0.
- **Closing the last 4 rows needs what this environment lacks:** a live provider account per provider (SG-0184/0189), a live real-time voice engine (SG-0676); SG-0095 closes only if the deliberate non-goals are revisited by Abhishek.
- **Verification hygiene:** the drift tests (`tests/test_cluster_d_records.py`, `tests/test_closeout_records.py`) enforce that the inventory, coverage map and traceability stay in agreement; any future row flip must name its executed check or record its reason, or the drift test fails.

## 8. Sources and how to verify every number

- Counts at any point: `python3 -c` over `git show <commit>:docs/planning/FEATURE_TRACEABILITY.json` (series in `test-results/close-git-series.json`); final counts: `docs/planning/FEATURE_TRACEABILITY.json` (729/4/0).
- Batch rows/commits: `git log --format='%h %ad %s' -- docs/planning/FEATURE_TRACEABILITY.json` and the checkpoint subjects in §3.
- Suite evidence: the RESUME.md VERIFIED section per batch; the close-out quarters in `test-results/close-full-q*.log` and the isolated logs they name; the close-out agreement check in `test-results/close-agreement.log`.
- Remaining partials: the `observed_status` field in `docs/planning/FEATURE_TRACEABILITY.json`; dispositions in each row's `decision` field (quoted in §5).
- Inventory/coverage agreement: `python3 test-results/close-agreement.py` (23 checks, all PASS).
