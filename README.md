<div align="center">

<p align="center">
  <img src="docs/header.webp" alt="Sangam — All-in-one AI workspace" width="100%" />
</p>

**One app. Every model. Every task. Your tabs.**

Sangam is a local-first, self-hosted AI workspace for one person: chat,
agents, code, research, documents, design, voice, images, diagrams and
automations in one calm interface. It runs on your own computer, with a
local model, your own provider keys, or no model at all.

[![Python](https://img.shields.io/badge/Python-3.11+-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![License](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Version](https://img.shields.io/badge/Version-v1.0.0-3A342B)]()

</div>

---

## Current state

- **Version 1.0.0** (`APP_VERSION` in `mainfiles/backend/config.py`, also
  reported by `GET /api/about` and shown in Settings → General).
- Implementation programme: **729 Implemented / 4 Partially implemented /
  0 Not implemented of 733 requirements**
  ([`docs/planning/FEATURE_TRACEABILITY.json`](docs/planning/FEATURE_TRACEABILITY.json)).
- Phases 15–50 are complete. After Phase 50, work switched to
  fix-and-perfect rounds 1–50 (testing and fixing the current app, no new
  features); **round 50 is complete** and is the last fix round.
  Documentation/structure cleanup and the after-round-50 ZIP with the
  desktop app build followed, and the owner confirmed the desktop
  application and chat working (2026-12-20) — not perfect yet.
  **Phase 51 is now in progress** (features working perfect first,
  then fuller customization — see
  [`docs/planning/PHASE51-PLAN.md`](docs/planning/PHASE51-PLAN.md);
  batches 1–126 merged at `16f541900` (4,078 commits; batches 1–125 merged at `5ae14d9fd`; batches 1–124 merged at `68c250f0c`; batches 1–123 merged at `55aff7c1b`; batches 1–122 merged at `73f413649`; batches 1–121 merged at `ea1e623db`; batches 1–120 merged at `4faeaf439`; batches 1–119 merged at `d797f086e`; batches 1–118 merged at `c5b8ae14f`; batches 1–117 merged at `d3df27855`; batches 1–116 merged at `0efc799ff`; batches 1–115 merged at `d0a0b1e8a`; batches 1–114 merged at `fd73398f0`; batches 1–113 merged at `31bcd7742`; batches 1–112 merged at `d0802e031`; batches 1–111 merged at `e97b911ed`; batches 1–110 merged at `96ac47f66`; batches 1–109 merged at `6193601a6`; batches 1–108 merged at `1a7f1dbab`; batches 1–107 merged at `d3372a47f`; batches 1–106 merged at `2224be789`; batches 1–105 merged at `f4a91e535`; batches 1–104 merged at `43819186e`; batches 1–103 merged at `44af66385`; batches 1–102 merged at `5d4e4e79c`; batches 1–101 merged at `80409d213`; batches 1–100 merged at `dca1e77e6`; batches 1–99 merged at `24bbb36f0`; batches 1–98 merged at `bec27168b`; batches 1–97 merged at `756aa264e`; batches 1–96 merged at `643df4018`; batches 1–95 merged at `94b454ebd`; batches 1–94 merged at `682ce6525`; batches 1–93 merged at `bf549b207`; batches 1–92 merged at `2375ee9b1`; batches 1–91 merged at `b1324c4f4`; batches 1–90 merged at `5d52a232d`; batches 1–89 merged at `393004369`; batches 1–88 merged at `ebcfc118a`; batches 1–87 merged at `ea9e06d54`; batches 1–86 merged at `281b83d12`; batches 1–85 merged at `37adf5bd9`; batches 1–84 merged at `fcf347155`; batches 1–83 merged at `51935757c`,
  the final tested ZIP head sent 2026-12-21 ~21:51 IST; batches 1–82 merged at `63fd6ed5e`; batches 1–81 merged at `9cde139c5`; batches 1–80 merged at `435923be9`; batches 1–79 merged at `b7c8160eb`; batches 1–78 merged at `650770afb`; batches 1–77 merged at `3c5d73002`; batches 1–76 merged at `c1747cf43`; batches 1–75 merged at
  `f3e50793a`, the delivered ZIP head), including the desktop hang
  fix at `7e9753a6` after the owner's Windows white-screen /
  "not responding" photo — fixed in code, **Windows retest is
  still the proof, not claimed fixed for him from Linux**).
  The final tested Phase 51 ZIP was **delivered** 2026-12-21
  ~21:51 IST (owner testing until **2026-12-21 22:00 IST**,
  deadline extended from 18:00 IST, then extra time offered);
  his retest found the Windows build failing on PowerShell 5.1
  `Tee-Object` (fixed `a18ea9619`) and Settings duplicates
  (fixed batch 84, one place per setting), while browser via
  `start.bat` ran perfectly. Fixing continues; no push without
  his fresh word.
  Complete handover: [`docs/planning/HANDOVER.md`](docs/planning/HANDOVER.md);
  all 122 given links/projects:
  [`docs/planning/ALL_GIVEN_LINKS.md`](docs/planning/ALL_GIVEN_LINKS.md).
- Round 50 evidence, stated plainly: 11,542 passed-equivalent / 0 genuine
  failures / 112 skipped of 11,679 (delta-verified from round 49; no single
  full rerun is claimed), first load 453,082 B gzipped against a 455,000 B
  budget, tabs verifier 368 PASS. Customer journeys with a small local
  model were 12/14 on the final run; the 2 failures passed on a second run
  and are recorded as small-model variance, not hidden.
- Batch 126 evidence, stated plainly: 5 lanes
  (B/C/F/G/H) merged, A/D/I blocked awaiting owner
  yes (zero edits), chat/voice twins (96 answered,
  bua/phupha vocative root), artifacts probe
  35/35 twice, usability probe 46/46, fix-series
  chunk 8 (183 passed, 109/269 remain), seam 61
  passed, tabs 368, journeys 14/14, docs 1,127 MD
  0 duplicates (batch 127-F re-audit at
  `16f541900`; 1,128 after batch 127-F record),
  1,602 test files at base HEAD, first-load
  452,667/455,000 (2,333 headroom).
- Batch 125 evidence, stated plainly: 4 lanes
  (A/B/C/D) merged, F/G/H/I blocked awaiting owner
  yes (zero edits, retry batch 126), health/ready/
  version/startup plain with no leak, chat/voice
  twins (96 answered, tau/tai vocative root),
  Settings probe 52/52 (edit-during-save kept),
  build/install plain next steps with frozen
  register/login/code42/restart old-login, tabs 368,
  journeys 14/14, docs 1,122 MD 0 duplicates (batch
  126-F re-audit at `5ae14d9fd`; 1,123 after batch
  126-F record), 1,598 test files at base HEAD,
  first-load 452,667/455,000 (2,333 headroom,
  unchanged).
- Batch 124 evidence, stated plainly: all 8 lanes
  (A/B/C/D/F/G/H/I) merged, zero blocked,
  import/export/backup validate-first plain,
  chat/voice twins (96 answered, chacha/chachi),
  welcome/sidebar probe 30/30 twice, installer
  other-copy guards, media damaged/empty refused
  plain, fix-series chunk 7 (255 passed, 129/269
  remain), usability probe 46/46, cosmetic probe
  42/42, tabs 368, journeys 14/14, first-load
  452,667/455,000 (2,333 headroom).
- Batch 123 evidence, stated plainly: 5 lanes
  (A/B/C/D/I) merged, F/G/H blocked awaiting owner
  yes (zero edits, retry batch 124), auth/session
  plain waits named, chat/voice twins (96 answered,
  mama/mami vocative root), chat probe 40/40, QR
  identity frozen/Wi-Fi plain truth, cosmetic probe
  42/42, tabs 368, journeys 14/14, docs 1,110 MD
  0 duplicates (batch 124-F re-audit at
  `55aff7c1b`; 1,111 after batch 124-F record),
  1,587 test files at base HEAD, first-load
  452,024/455,000 (2,976 headroom).
- Batch 122 evidence, stated plainly: 3 lanes
  (A/F/I) merged, B/C/D/G/H blocked awaiting owner
  yes (zero edits), route errors plain at the root
  (262 sites), sheet damaged characters/cell shapes
  refused plain, formula errors in plain words,
  cosmetic probe 96/96, tabs 368, journeys 14/14,
  first-load 451,636/455,000 (3,364 headroom).
- Batch 121 evidence, stated plainly: all 8 lanes
  (A/B/C/D/F/G/H/I) merged, zero blocked, tool/media/
  research/stream errors plain, chat/voice twins
  (96 answered, uncle/aunty vocative root, 16 hijacks
  fixed), Settings probe 53/53, desktop plain states
  with frozen proof, damaged deck/surrogate/blank
  export refused plain, fix-series chunk 6 (157
  passed, 149/269 remain), usability probe 55/55
  (new automation no longer auto-enabled), cosmetic
  probe 48/48, tabs 368, journeys 14/14, docs 1,102
  MD 0 duplicates (batch 122-F re-audit at
  `ea1e623db`; 1,103 after batch 122-F record),
  1,579 test files at base HEAD, first-load
  451,444/455,000 (3,556 headroom).
- Batch 120 evidence, stated plainly: 6 lanes
  (A/B/C/D/H/I) merged, F/G blocked awaiting owner
  yes (zero edits), provider error plain in main
  chat, chat/voice twins (96 answered, sir/madam
  vocative root), Design/customize probe 29/29,
  backup/export/import validate-first plain,
  usability probe 25/25 measured, cosmetic probe
  42/42 measured, docs 1,094 MD 0 duplicates
  (batch 121-F re-audit at `4faeaf439`; 1,095 after
  batch 121-F record), 1,572 test files at base
  HEAD, first-load 450,547/455,000 (4,453 headroom).
- Batch 119 evidence, stated plainly: 5 lanes
  (A/C/D/F/G) merged, B blocked awaiting owner yes,
  continuation join parity, code/Run/Analyze probe
  30/30, installer preserved-files truth, sheet
  garbage CSV refused with cell echo gone, fix-series
  chunk 5 (163 passed, 169/269 remain), tabs 368,
  journeys 14/14, first-load 450,245/455,000
  (4,755 headroom).
- Batch 118 evidence, stated plainly: all 6 lanes
  (A/B/C/D/F/G) merged, first-load reclaim
  454,405 → 450,245 (4,875 headroom), chat/voice
  twins (120 probed, 96 answered), Thinking/streaming
  probe 26/26 twice, titlebar fullscreen/split/Escape
  truth with frozen proof, media/image/audio plain
  states (damaged voice note and picture refused),
  fix-series chunk 4 (141 passed, 189/269 remain),
  docs 1,083 MD 0 duplicates (batch 119-F re-audit
  at `c5b8ae14f`; 1,084 after batch 119-F record),
  1,562 test files at base HEAD,
  first-load 450,245/455,000 (4,875 headroom).
- Batch 117 evidence, stated plainly: 5 lanes
  (A/C/D/F/G) merged, in-stream run errors plain,
  welcome/auth/sidebar probe 28/28 twice, QR pairing
  plain states, automation/workflow runtime plain
  states, fix-series chunk 3 (145 passed), B blocked
  awaiting owner yes, docs 1,077 MD 0 duplicates
  (batch 118-F re-audit at `d3df27855`; 1,078 after
  batch 118-F record), 1,557 test files at base HEAD,
  first-load 450,245/455,000 (4,875 headroom).
- Batch 116 evidence, stated plainly: 5 lanes
  (A/B/D/F/G) merged, central validation plain
  thing-names (1,114-name sweep, 0 jargon labels),
  chat/voice twins (140 probed, 116 answered),
  start plain truth (second launch no longer kills
  running Sangam), design/code-agent plain states,
  fix-series chunk 2 (143 passed), C blocked
  awaiting owner yes (zero edits), docs 1,072 MD
  0 duplicates (batch 117-F re-audit at `0efc799ff`;
  1,073 after batch 117-F record), 1,553 test files
  at base HEAD, first-load 450,245/455,000
  (1,081 headroom, unchanged).
- Batch 115 evidence, stated plainly: 4 lanes
  (A/B/C/F) merged, sheet CONVERT Excel-true pinned,
  chat/voice twins (136 probed, 112 answered),
  Settings self-organized probe 55/55 twice,
  projects/workspaces plain states, D/G blocked
  awaiting owner yes (zero edits), docs 1,067 MD
  0 duplicates (batch 116-F re-audit at `d0a0b1e8a`;
  1,068 after batch 116-F record), 1,549 test files
  at base HEAD, first-load 450,245/455,000
  (1,081 headroom, unchanged).
- Batch 114 evidence, stated plainly: all 6 lanes
  (A/B/C/D/F/G) merged, converter/calculator plain
  states, chat/voice twins, artifacts panel probe
  24/24 twice, build-script plain states,
  notes/documents plain states, verification
  collection 13,854 with 0 errors and fix-series
  chunk 1 (175 passed), docs 1,063 MD 0 duplicates
  (batch 115-F re-audit at `fd73398f0`; 1,064 after
  batch 115-F record), 1,545 test files at base HEAD,
  first-load 450,245/455,000 (1,081 headroom).
- Batch 113 evidence, stated plainly: all 6 lanes
  (A/B/C/D/F/G) merged, CalDAV/agent-calendar plain
  states, chat/voice twins, composer/More/mic states,
  installer plain states, reminders/tasks plain states,
  verification chunk 20 final (188 passed, lane 392/392
  complete), docs 1,057 MD 0 duplicates (batch 114-F
  re-audit at `31bcd7742`; 1,058 after batch 114-F
  record), 1,540 test files at base HEAD, first-load
  453,467/455,000 (1,533 headroom).
- Batch 112 evidence, stated plainly: all 6 lanes
  (A/B/C/D/F/G) merged, agent-tool errors plain,
  chat/voice twins, palette New chat resets sidebar,
  desktop exact-origin gate, calendar plain states,
  verification chunk 19 (404 passed), docs 1,051 MD
  0 duplicates (batch 113-F re-audit at `d0802e031`;
  1,052 after batch 113-F record), 1,535 test files
  at base HEAD, first-load 450,245/455,000.
- Batch 111 evidence, stated plainly: 5 lanes
  (A/B/C/F/G) merged, validation answers plain
  field sentences, chat/voice twins, sidebar/search
  states visible, workflow plain states, verification
  chunk 18 (426 passed), docs 1,045 MD 0 duplicates
  (batch 112-F re-audit at `e97b911ed`; 1,046 after
  batch 112-F record), 1,530 test files at base HEAD.
- Batch 110 evidence, stated plainly: 5 lanes
  (A/B/C/F/G) merged, bare not-founds plain centrally,
  chat/voice twins, settings typed words kept and
  profile save fixed, automation plain states,
  verification chunk 17 (444 passed), docs 1,040 MD
  0 duplicates (batch 111-F re-audit at `96ac47f66`;
  1,041 after batch 111-F record), 1,526 test files
  at base HEAD.
- Batch 109 evidence, stated plainly: all 6 lanes
  (A/B/C/D/F/G) merged, artifact plain 404 states,
  chat/voice twins, chat probe 24/24 twice, titlebar
  plain states, audio/video import plain states,
  verification chunk 16 (387 passed), docs 1,035 MD
  0 duplicates (batch 110-F re-audit at `6193601a6`;
  1,036 after batch 110-F record), 1,522 test files
  at base HEAD.
- Batch 108 evidence, stated plainly: 5 lanes
  (B/C/D/F/G) merged, chat hijack roots + fresh twins,
  welcome/auth plain states, start.bat/start.py plain
  states, media/image plain states, verification
  chunk 15 (177 passed), docs 1,029 MD 0 duplicates
  (batch 109-F re-audit at `1a7f1dbab`; 1,030 after
  batch 109-F record), 1,517 test files at base HEAD.
- Batch 107 evidence, stated plainly: 5 lanes
  (A/B/D/F/G) merged, auth codes plain errors,
  chat/voice hijack roots, build needed-files gate,
  skills document generate/edit plain states,
  verification chunk 14 (226 passed), docs
  1,024 MD 0 duplicates (batch 108-F re-audit at
  `d3372a47f`; 1,025 after batch 108-F record),
  1,513 test files at base HEAD.
- Batch 106 evidence, stated plainly: 5 lanes
  (A/B/D/F/G) merged, API plain-error envelope,
  split-swallow root + fresh twins, relative store
  overrides in SangamData, document export plain
  states, verification chunk 13 (242 passed), docs
  1,019 MD 0 duplicates (batch 107-F re-audit at
  `2224be789`; 1,020 after batch 107-F record),
  1,509 test files at base HEAD.
- Batch 105 evidence, stated plainly: 4 lanes
  (A/B/D/F) merged, REQ-D…L recheck + CLI plain
  errors, reminder-clock + fresh twins,
  backup/export/import plain states, sheet
  union/3D references (C/G blocked awaiting owner
  yes), docs 1,014 MD 0 duplicates (batch 106-F
  re-audit at `f4a91e535`; 1,015 after batch 106-F
  record), 1,505 test files at base HEAD.
- Batch 104 evidence, stated plainly: 5 lanes
  (A/B/C/F/G) merged, REQ-C agent surfaces recheck,
  fraction/duration + fresh twins, Settings search
  order, sheet structured table references,
  verification chunk 12 (125 passed), docs 1,010 MD
  0 duplicates (batch 105-F re-audit at `43819186e`;
  1,011 after batch 105-F record), 1,501 test files
  at base HEAD.
- Batch 103 evidence, stated plainly: 4 lanes
  (A/C/F/G) merged, REQ-B H–J final re-audit
  (0/17/1), Create/Document/Sheet/Design plain
  states, sheet spill `A1#` reference, verification
  chunk 11 (134 passed), docs 1,005 MD 0 duplicates
  (batch 104-F re-audit at `44af66385`; 1,006 after
  batch 104-F record), 1,497 test files at base HEAD.
- Batch 102 evidence, stated plainly: 4 lanes
  (A/D/F/G) merged, REQ-B E1–G6 re-audit (partial 14,
  H–J 18 owe), natural image-edit forms local, phone
  QR pairing plain states, sheet `@` implicit
  intersection, verification chunk 10 (162 passed),
  docs 1,001 MD 0 duplicates (batch 103-F re-audit at
  `5d4e4e79c`; 1,002 after batch 103-F record), 1,494
  test files at base HEAD.
  Batch 101 evidence, stated plainly: 5 lanes
  (A/B/C/D/G) merged (F sheet/docs blocked), first-load
  reclaim 454,222 → 450,245 B gz, REQ-B C1–D6 re-audit,
  birth-year/daypart/fraction twins, settings probe
  30/30, installer honesty fixes, verification chunk 9
  (193 passed), docs 997 MD 0 duplicates (batch 102-F
  re-audit at `80409d213`; 998 after batch 102-F
  record), 1,491 test files at base HEAD.
  Batch 100 evidence, stated plainly: all 6 lanes
  merged, REQ-B A1–B6 re-audit, ratio/area/age/words
  twins, nav probe 38/38 twice, desktop merged-row/
  splash fixes, sheet bare-union import, verification
  chunk 8 (252 passed), tabs 368, journeys 14/14,
  docs 992 MD at that seam (`dca1e77e6`), 1,487 test
  files at that seam.
- Batch 99 evidence, stated plainly: 5 lanes
  (A/B/D/F/G) merged, #98's 10 repos audited
  (have 2/partial 7/flagged 1), log/ln + phrase twins,
  desktop backend-child plain port/host failure, sheet
  ROWS/COLUMNS/ISREF shapes, verification chunk 7
  (160 passed), tabs 368, journeys 14/14, docs 986 MD
  0 duplicates (batch 100-F re-audit at `24bbb36f0`;
  982 after batch 99-F record), 1,482 test files at
  that base.
  Batch 98 evidence, stated plainly: all 6 lanes
  merged, #97 names audited 30/30, phrase twins fixed,
  chat probe 26/26 twice, build/install script fixes,
  sheet multi-area INDEX/AREAS, verification chunk 6,
  tabs 368, journeys 14/14, docs 981 MD 0 duplicates
  (batch 99-F re-audit at `bec27168b`; 976 after batch
  98-F record), 1,478 test files at that seam.
  Batch 97 evidence, stated plainly: A/C/G merged
  (B/D/F blocked), REQ-A re-audit complete (final 35
  rows) + BibTeX escaping fix, first-open probe 33/33
  twice, verification chunk 5 (141 passed), docs 975 MD
  0 duplicates (batch 98-F re-audit at `756aa264e`;
  972 at batch 96 seam), 1,473 test files at that seam.
  Batch 96 evidence, stated plainly: A/B/F/G merged
  (C/D blocked), REQ-A re-audit 26 rows, Hinglish
  money/split/reminder/convert fixes, sheet 3D
  references, verification chunk 4, tabs 368, journeys
  14/14, docs 972 MD 0 duplicates (batch 96 seam
  `643df4018`; 968 at batch 96-F re-audit), 1,471 test
  files at that seam.
- Batch 95 evidence, stated plainly: A/C/D/F/G merged
  (B chat blocked), REQ-A re-audit + robots.txt fix,
  saved/preset Current honesty, old-.env upgrade
  preservation, ODS quoted sheet names, verification
  chunk, tabs 368, journeys 14/14, docs 968 MD
  0 duplicates (batch 96-F re-audit at `94b454ebd`;
  963 at batch 95-F), 1,468 test files at base HEAD.
  Batch 94 evidence, stated plainly: A/C/D/F/G merged
  (B chat blocked), config copy-paste remainder, settings
  search plurals, background-child no-window flags, sheet
  intersection/union refs, verification chunks, tabs 368,
  journeys 14/14, docs 963 MD 0 duplicates (batch 95-F
  re-audit at `682ce6525`; 958 at batch 94-F), 1,464 test
  files at base HEAD. Batch 93 evidence, stated plainly: A/B/F/G merged,
  config copy-paste normalisation, split/GST/voice-guard
  fixes, sheet whole-column/row refs, sequential
  verification chunk, tabs 368, journeys 14/14, docs
  958 MD 0 duplicates (batch 94-F re-audit at
  `bf549b207`; 954 at batch 93-F), 1,460 test files at
  base HEAD. Batch 92 evidence, stated plainly: A/B/D/F/G merged
  (C UI blocked), backend probe base-URL cleaning,
  GST-inclusive/verb-percent/dictation fixes, frozen
  Python-child spawns, sheet array constants, tabs 368,
  journeys 14/14, docs 954 MD 0 duplicates (batch 93-F
  re-audit at `2375ee9b1`; 949 at batch 92-F), first-load
  pin 452,866 / 455,000 B gz (batch 91), 1,457 test files
  at base HEAD. Batch 91: A/B/C/D/F/G merged, first-load
  reclaim to 452,866, percent/GST/dictation fixes, Settings
  search probe 27/27, frozen data-file fix, sheet DBCS,
  tabs 368, journeys 14/14, docs 949 MD, 1,453 test files. Batch 90: B/C/G merged (A/D/F blocked),
  rupaya/invoice fixes, 25 stale pins fixed 168/0.
- Batch 88 evidence, stated plainly: A/B/C/F/G merged (D desktop
  blocked, no edits), agents/Jarvis stale-pin fixes, Ollama
  num_ctx media-count fix, Settings search/checkbox fixes, sheet
  criteria/lookup/logical error-cell semantics, verification
  sweep 479 files, docs 935 MD 0 duplicates (batch 89-F re-audit
  at `ebcfc118a`; 930 at batch 88-F), tabs 368 PASS, journeys
  14/14, first-load pin 454,745 / 455,000 B gz, 1,445 test
  files at base HEAD.
- Batch 87 evidence, stated plainly: A/B/C/F/G merged (D desktop
  blocked, no edits), chat reminder/Continue pins, UI token/
  reduced-motion fixes, sheet blank/error-cell semantics, docs
  930 MD 0 duplicates (batch 88-F re-audit at `ea9e06d54`;
  925 at batch 87-F), tabs 368 PASS, journeys 14/14,
  first-load pin 454,653 / 455,000 B gz, 1,443 test files
  at base HEAD.
- Batch 86 evidence, stated plainly: A/C/D/F/G merged (B chat
  blocked, no edits), 122 extraction status refresh, Settings
  Design order/search probe, desktop/installer audit, sheet
  direct-argument aggregate fixes, collection 13,190 clean,
  docs 925 MD 0 duplicates (batch 87-F re-audit at `281b83d12`;
  920 at batch 86-F), tabs 368 PASS, journeys 13/14 (snapshot
  harness artifact, recorded in `P51B86-F.md`, not hidden),
  1,440 test files at base HEAD.
- Batch 85 evidence, stated plainly: A/B/C/D/F merged (E security
  blocked, no edits), Settings order/duplicates finished, PS5.1
  build/installer audit, sheet `^`/compare/empty-cell fixes, docs
  920 MD 0 duplicates (batch 86-F re-audit at `37adf5bd9`; 915 at
  batch 85-F), tabs 368 PASS (15 CDN skips in fresh worktree),
  journeys 14/14, first-load pin 454,631 / 455,000 B gz,
  1,436 test files at base HEAD.
- Batch 84 evidence, stated plainly: Settings duplicates removed
  (schema rows 154→83, one nav list, probe 17/17), Windows build
  PS5.1 fix, docs 915 MD 0 duplicates (batch 85-F re-audit at
  `fcf347155`), 198 JS files, 1,431 test files at base HEAD
  (batch 85-F count; 1,426 at batch 83).
- Batch 82 evidence, stated plainly: A/D/F merged (B/C/E
  blocked awaiting owner approval, no edits), seam 22 passed,
  first-load 454,109 / 455,000 B gzipped (891 B headroom),
  docs 911 MD 0 broken links (batch 83-F re-audit at
  `63fd6ed5e`), tabs verifier 212 PASS timing-assert run then
  368 PASS quiet rerun, journeys 13/14 in all three runs
  (J04 suggestion chip missed its 60 s wait under load —
  not 14/14, recorded in `docs/planning/phase51/P51B82-F.md`),
  198 JS files, 1,426 test files at base HEAD (batch 83-F
  count; 1,423 at batch 82).
- Batch 81 evidence, stated plainly: A/B/D/F merged (C+E
  blocked awaiting owner approval, no edits), seam 38 passed,
  first-load 453,883 / 455,000 B gzipped (1,117 B headroom),
  docs 908 MD 0 broken links (batch 82-F re-audit at
  `9cde139c5`), tabs verifier 212/212 timing-assert runs then
  368 PASS quiet, journeys 13/14 first run then rerun 14/14,
  198 JS files, 1,423 test files at base HEAD (batch 82-F
  count; 1,419 at batch 81).
- Batch 80 evidence, stated plainly: A/B/D/F merged (C+E
  blocked awaiting owner approval, no edits), seam 30 passed,
  first-load 453,668 / 455,000 B gzipped (1,332 B headroom),
  docs 904 MD 0 broken links (batch 81-F re-audit at
  `435923be9`), tabs verifier 368 PASS (quiet rerun),
  journeys 12/14 first run under load then rerun 14/14,
  198 JS files, 1,419 test files at base HEAD (batch 81-F
  count; 1,415 at batch 80).
- Batch 79 evidence, stated plainly: A–D/F merged (E security
  still blocked awaiting owner approval, no edits), seam
  36 passed, first-load 453,332 / 455,000 B gzipped (1,668 B
  headroom), docs 900 MD 0 broken links (batch 80-F re-audit
  at `b7c8160eb`), tabs verifier NOT 368 in batch 79 (212 PASS,
  frame-timing assert under shared load; batch 80-F quiet rerun
  is recorded in `docs/planning/phase51/P51B80-F.md`), journeys
  14/14, 198 JS files, 1,415 test files at base HEAD (batch 80-F
  count; 1,410 at batch 79).
- Batch 78 evidence, stated plainly: A–D/F merged (E security
  still blocked awaiting owner approval, no edits), seam
  35 passed, first-load 453,157 / 455,000 B gzipped (1,843 B
  headroom), docs 895 MD 0 broken links (batch 79-F re-audit
  at `650770afb`), tabs verifier 368 PASS, journeys 14/14,
  198 JS files, 1,410 test files at base HEAD (batch 79-F
  count; 1,405 at batch 78).
- Batch 77 evidence, stated plainly: A–D/F merged (E security
  still blocked awaiting owner approval, no edits), seam
  30 passed, first-load 453,231 / 455,000 B gzipped (1,769 B
  headroom), docs 885 MD 0 broken links, tabs verifier
  368 PASS, journeys 14/14, 198 JS files, 1,405 test files
  at base HEAD (batch 78-F count; 1,400 at batch 77).
- Batch 76 evidence, stated plainly: A–D/F/G merged (E security
  blocked awaiting owner approval, no edits), seam isolated
  37 passed, first-load 453,855 / 455,000 B gzipped (1,145 B
  headroom), chat probe 17/18 with live snake 2/3 compiles,
  finish=stop x3 (small-model variance, recorded not hidden).
  Batch 75 evidence before it: tabs verifier 368 PASS,
  journeys 14/14, frozen Linux fresh-open passed, first-load
  453,808 / 455,000 B gzipped (1,192 B headroom), snake 1/3.
  Windows GUI/installer proof remains the owner's laptop
  retest of the delivered ZIP.
- **Sangam is not claimed perfect, and zero defects are not claimed.** The
  owner's laptop and phone retest is the real proof. Known honest limits
  include: a small local (1B-class) model still writes 1B-class code, the
  composer is still two-row, and a cold local first reply can still take
  seconds.

### The 4 Partial requirements

These stay Partial on purpose. They are not rounded up to Implemented.

| ID | Requirement | Why it is Partial |
|---|---|---|
| SG-0095 | Tab permissions and data boundaries consistent with project ownership | Ownership is enforced across chat, projects, uploads and designs; legacy ownerless rows stay legacy-readable by re-decision rather than being force-claimed. |
| SG-0184 | Automatic response format selection | Explicit-format handling is implemented; choosing a format for an unmarked request needs a live-provider run to prove, not a local threshold. |
| SG-0189 | Automatic adjustment of explanation depth | Detail and proficiency guidance are implemented; depth adapting to question difficulty itself needs a live-provider run. |
| SG-0676 | Real-time two-way voice conversation | Staged transcription and speech work; live two-way voice needs a real-time voice engine and key, neither installed nor reachable here. |

**Wake word is not shipped.** A wake detector was proved in the lab only;
Sangam does not listen for a wake word, and this is not faked in the UI.

Other honest scope: Sangam is built for a single owner on their own
machine. Multi-tenant RBAC, OAuth/SCIM, horizontal scaling and direct
public-internet exposure are not design goals today. Voice cloning,
FaceSwap, own-app analytics and OS tweaking are not built and stay flagged
for the owner's decision. Autonomous exploitation and AI-detection evasion
are never built. The verified capability map is
[`docs/ALL_IN_ONE_COVERAGE.md`](docs/ALL_IN_ONE_COVERAGE.md).

---

## What you get

Chat is the pinned home tab. Every other tool opens as its own closable
tab — **30 feature tabs** in all (Agents, Code, Workflows, Documents,
Diagrams, Image, Voice, Design, Poster, Video & audio, Data, Files,
Research, Projects, Models, Skills, Automations, Night work, Calendar,
Email, and more), each mounted once with its state kept across switches.
Press `Ctrl+P` for the command palette, or use the **+** picker. The
sidebar stays minimal: New chat, Search, your history, your profile.

| Area | What it does |
|---|---|
| **Chat** | Streaming replies on a transparent background (no white or black box), attachments, RAG over your files, web search, multi-model compare, Council deliberation, routes/combos, expandable Thinking that shows real steps, Continue when a reply hits the length limit. Your typed prompt is never lost on failure or reload. |
| **Agents** | Custom agents and multi-agent teams with tools, approval policies and cost budgets. In chat, any capable model can drive Sangam live — create, read, update and delete your work, run automations, manage projects/goals/tasks — with visible activity, undo, and an approval gate on delete, publish and spend. Email has no send tool. |
| **Code** | Agentic coding with approvals (write, edit, run), a per-run sandbox, code map and symbol search. Human coding also works with no AI. |
| **Research** | Deep-research jobs with cited reports; uncited claims are refused rather than presented as fact. |
| **Knowledge** | Typed memory, a Markdown note store, hybrid retrieval (vector + BM25), a knowledge graph with provenance, projects with their own defaults, sources, plans and milestones. |
| **Create** | Documents (version history, templates), a spreadsheet grid with formulas and charts, a slide editor with Present mode, a poster canvas, diagrams, design systems, image generation and editing, and a voice studio. PDF, DOCX, XLSX, PPTX, ODT, ODS, ODP, CSV, Markdown and code files open and save. **Documents, spreadsheet, slides, poster, diagrams, automations, human coding and photo editing all work with no AI provider at all.** |
| **Workflows** | A plain-language automation builder: a grouped, searchable step palette, a DAG canvas, pause/resume for human input, retries and rescue paths, run history, and templates that start paused. Hand-building needs no AI; AI-drafted automations are never auto-activated. |
| **Calendar, email, automations** | Events with recurrence, reminders, iCal and CalDAV; an IMAP inbox with triage and reply drafts — **sending always asks first, never auto-sends**; check-first automations that call a model only when something changes. |
| **Models** | OpenAI-compatible cloud APIs, Anthropic, Gemini, NVIDIA NIM, Groq, Mistral, DeepSeek, Together and OpenRouter, plus local models via Ollama or any OpenAI-compatible gateway. A hardware-aware advisor recommends local models that fit your machine. |
| **One Sangam key** | Add provider and local keys once inside Sangam, then use one Sangam key and base URL from other tools (OpenAI-, Anthropic- and Gemini-shaped endpoints), budget-checked. |
| **Make it yours** | "Design your Sangam" customization in one place: calm presets, saved themes, accent, density, type and layout controls within Sangam's paper-and-chalk identity — refine it, no redesign needed. Five appearance modes (Light/Paper, Dark/Ink, System, High contrast, OLED) plus a Theme Studio with 49 theme tokens you can override. |
| **Welcome and languages** | A quiet welcome screen (chalk artwork, Namaste, a daily shloka; devotional artwork is a secondary option) → click → sign in. All 22 scheduled Indian languages are in the picker; coverage is shown honestly in the picker and further language work is held for now. |
| **Phone** | Link your phone by QR code on the same Wi-Fi, with host approval and revocable device tokens. QR pairing itself works on a real phone (first success 2026-12-16); the mobile-quality retest is still pending, so a failure there is a bug to report, not something you did wrong. |

Some December 2026 surfaces are API-first with no dedicated screen yet
(voice activity detection, recording summarization, image analysis and
editing, output validation, and others). They are real, tested endpoints;
[`ARCHITECTURE.md`](ARCHITECTURE.md) §13.2 lists the full endpoint surface
(1,354 `/api` routes across 111 route modules).

---

## Run Sangam from code

**You need:** Python 3.11–3.14 (from
[python.org](https://www.python.org/); on Windows tick
"Add python.exe to PATH"), a modern browser, and an internet connection
for the first start only (packages install once into a local `venv`
folder). No API key is needed to open Sangam or to use the no-AI tools.

```bash
git clone https://github.com/keshria-hacker/sangam.git
cd sangam
python start.py
```

`start.py` creates `.env` if missing, creates the `venv`, installs
dependencies, starts the backend and frontend, and your browser opens by itself
when Sangam is ready. The first start takes longer; keep that window open
while you use Sangam. On Windows you can instead double-click `start.bat`;
on Linux/macOS `./start.sh` does the same. Starting Sangam a second time
does not restart it or end a chat: it opens the Sangam that is already
running. To restart, update, or start with different options
(`--lan`/`--no-lan`, `--tls`/`--no-tls`), close the first start window
first. A misspelled option is refused in plain words and starts nothing;
asking for `--tls` without a usable certificate also stops plainly
instead of quietly serving without encryption.

| Service | Address |
|---|---|
| App | `http://127.0.0.1:5500` |
| Backend API | `http://127.0.0.1:8001` |
| OpenAPI docs | `http://127.0.0.1:8001/docs` |

First screen is the welcome page — tap **Begin**, then create your local
account (username + a password of 10+ characters with upper, lower and a
digit). That account lives only on this computer. To chat with a model,
either run a local model with [Ollama](https://ollama.com) (free, for
example `ollama pull qwen2.5:0.5b`) or add a provider key in
**Settings → Provider API Keys** — paste keys there yourself; never send a
key in chat. With no model, chat says so in plain words and everything
else still works.

Docker is also available:

```bash
docker compose -f docker-compose.all.yml up -d
```

### On a Windows laptop (plain steps)

- **Run:** double-click `start.bat` in the Sangam folder. Keep that window
  open. On a cold start Sangam can take up to about a minute to be ready,
  and your browser opens by itself; if it does not, open
  `http://127.0.0.1:5500` yourself.
- **After updating Sangam,** press `Ctrl+Shift+R` once in the Sangam tab
  (hard refresh) so the browser drops any old cached page. After that
  once, normal opening is fine.
- **Link your phone:** phone and laptop on the same Wi-Fi (not guest
  Wi-Fi, not mobile data, no VPN). In Sangam go to **Settings → Devices**
  and follow the one next step on the **Link your phone** card. The first
  time, turning phone linking on means one
  restart needed: close Sangam and start it again once. When the QR
  code appears, scan it with the phone camera, then approve the phone in
  Sangam. The code is single-use and expires in 5 minutes. If Windows asks
  whether Python may use the network, allow it on **Private networks**
  only.
- **Updating from GitHub:** `git pull`, start Sangam the usual way, then
  `Ctrl+Shift+R` once. If GitHub shows far fewer commits than you expect,
  that is normal: pushes travel as snapshots, so many small commits are
  compressed into a few large ones — the code is the same, only the
  history is compressed. (The Muse app's GitHub permission offers
  only **Ask** and **Deny**; there is no Allow option.)
- **Tests:** `venv\Scripts\python.exe -m pytest tests -v` from the Sangam
  folder. Tests are forced onto temporary in-memory data and refuse to
  start if anything points at your live data, so running them cannot touch
  your real Sangam data. (Do not run tests on a copy older than that fix.)

Evaluating or demonstrating Sangam? Follow the short, honest demo script
in [`docs/planning/fix7/FIX7-SUBMIT.md`](docs/planning/fix7/FIX7-SUBMIT.md).

---

## Desktop app

Sangam opens in **its own window — the browser does not open** — with a
minimal title bar carrying minimize, maximize and close buttons, like
VS Code or the Claude/ChatGPT desktop apps. No terminal, no address to
type, no Python setup for the person using it; phone QR pairing keeps
working over the same Wi-Fi. The shell (`desktop/`) is PyInstaller +
pywebview: the same Python backend and HTML/CSS/JS frontend inside a
native window (WebView2 on Windows), nothing rewritten.

**Build `Sangam.exe` on Windows — one line** (in the Sangam folder):

```text
desktop\build-desktop.bat
```

That produces `dist\Sangam\Sangam.exe`; double-click it and Sangam
opens. Honest limit: PyInstaller does not cross-compile, so the `.exe`
is built on Windows — this ZIP contains everything needed for that one
line, not a pre-built `.exe` made on Linux.

**What is in the ZIP, and what you do:** the ZIP is the Sangam source
tree (code, desktop shell, build and install scripts, docs, tests) with no
one's private data in it — no environment folders, no database, no
`.env`, no keys (the exact exclusion list and checks are the ZIP
manifest plan in
[`docs/planning/HANDOVER.md`](docs/planning/HANDOVER.md) §5). Unzip it into a fresh folder, run
`desktop\build-desktop.bat` once, then open
`dist\Sangam\Sangam.exe`. Welcome → Begin → create your local
account. To update later, unzip the new ZIP fresh, rebuild, and keep
your old `SangamData` folder and `.env` file together — they hold
your data.

**Install on Windows (built in Phase 51 batch 20, hardened in
batch 21 — Windows-unproven):**
after building, double-click `desktop\install\install-sangam.bat`
so Sangam installs like other desktop apps, per-user with no admin
rights: shortcuts on the desktop and Start menu, findable by typing
"Sangam" in Windows Search, listed in Settings → Apps, and an
uninstall that removes the program but keeps your data unless you
choose to delete it. Paths with spaces, a partly finished install
(running it again repairs it), quiet mode and plain error messages
were added in batch 21. Contract tests pass on Linux (35 passed);
this flow still has to be proved on a real Windows machine, and
until then the build line above is the proved path. The frozen
desktop app itself was proved on Linux in batch 21 (fresh data
folder: welcome, create account, login, chat, code run, restart
keeps the account; private files planted in the tree were kept out
of the bundle) — the Windows window and installer are the owner's
retest. Full
guide: [`desktop/README.md`](desktop/README.md); requirement and
options:
[`docs/planning/DESKTOP_APP_REQUIREMENT.md`](docs/planning/DESKTOP_APP_REQUIREMENT.md).

---

## Security and privacy

- Provider API keys are encrypted at rest (Fernet, `MASTER_KEY` in `.env`).
- scrypt password hashing, HTTP-only cookies, CSRF protection, login
  lockout, rate limiting, security headers, personal API tokens and
  optional TOTP two-factor.
- Phone pairing is opt-in, same-Wi-Fi, with host approval and revocable
  per-device tokens. TLS on the LAN is optional and off by default; the
  host can generate a self-signed certificate and require it
  (`LAN_REQUIRE_TLS`).
- Guarded execution: approvals before delete/publish/spend, a sandbox for
  code runs, Docker isolation where available — and a plain warning where
  it is not.
- Email never auto-sends. AI-drafted automations never auto-activate.
  Your typed prompt is never lost.

Sangam is not designed for direct public-internet exposure without extra
hardening. See [`SECURITY.md`](SECURITY.md).

Export and import are built in: conversations (Markdown or Sangam JSON),
projects, saved outputs (documents to PDF/Word/ODT/HTML/Markdown,
spreadsheets to Excel/ODS/CSV with formulas kept, slides and posters to
their formats), memories and settings. Provider keys and credentials are
never included in a settings export.

---

## How it is built

| Layer | Technology |
|---|---|
| Backend | Python + FastAPI (modular monolith, 111 route modules, 188 tables) |
| Frontend | Vanilla JavaScript, no build step (198 JS files, vendored libraries, no CDN) |
| Database | SQLite + SQLAlchemy (async), Alembic migrations (77 revisions) |
| Model access | LiteLLM + native provider adapters; Ollama for local models |
| Vector store | ChromaDB |
| Run | One-command launcher (`start.py`), Docker Compose, desktop app (`desktop/`) |

Repository layout:

```text
start.py / start.bat / start.sh   one-command launcher (browser mode)
desktop/                          desktop app shell (PyInstaller + pywebview,
                                  own window; build-desktop.bat on Windows)
mainfiles/backend/                FastAPI backend (modular monolith)
mainfiles/frontend/               vanilla-JS frontend (static, no build step)
mainfiles/config/                 provider config + built-in skill packs
mainfiles/extensions/             browser/editor extension sources
mainfiles/cli.py                  command-line tools
mainfiles/acp_server.py           agent-client-protocol server
mainfiles/lsp_server.py           language server
mainfiles/sangam_client.py/.ts    Python / TypeScript API clients
mainfiles/uploads/                user uploads at runtime (git-ignored)
tests/                            test suite (unit/cluster tests at the root)
tests/e2e/                        browser probes and Playwright specs
tests/integration/  tests/fixtures/  tests/data/  tests/cassettes/
scripts/                          verification and maintenance scripts
                                  (indexed in scripts/README.md)
docs/                             user and operator documentation
docs/planning/                    requirements, traceability and the dated
                                  phase/fix-round records (history, kept)
integration-program/              early integration analysis (history, kept)
ARCHITECTURE.md                   system design and full API surface
DESIGN.md                         visual language (tokens: docs/DESIGN.md)
CHANGELOG.md                      release changes and upgrade notes
Dockerfile / Dockerfile.all       backend-only / backend+frontend images
docker-compose*.yml               compose files for the two images
```

Runtime data never lives in git: `.env`, `venv/`/`.venv-linux/`,
`mainfiles/history/`, `mainfiles/uploads/`, `mainfiles/logs/`,
`mainfiles/.chromadb/`, `mainfiles/hive/`, `dist/`, `test-results/`
and `SangamData/` are
all git-ignored (and excluded from Docker build contexts).

The full design is in [`ARCHITECTURE.md`](ARCHITECTURE.md). The user
journey as epics and stories is in
[`docs/planning/EPICS.md`](docs/planning/EPICS.md). Day-to-day running
(backup, restore, operator tools) is in
[`docs/OPERATOR_RUNBOOK.md`](docs/OPERATOR_RUNBOOK.md). Start at
[`docs/README.md`](docs/README.md) for the documentation index.

## Testing

```bash
# Windows, from the repo root (temporary data only — see above)
venv\Scripts\python.exe -m pytest tests -v

# Linux full suite via the isolated runner
venv/bin/python scripts/run_isolated_tests.py --cached-embeddings --scratch-dir /dev/shm/sangam-suite

# Frontend parse + link check
node --experimental-vm-modules scripts/check_frontend_modules.mjs
```

Browser release checks (isolated Chromium suites for streaming, state
restoration, tabs, attachments and provider switching):

```bash
python -m pip install playwright==1.64.0
python -m playwright install chromium
python -X utf8 scripts/verify_browser_release.py --download-fixtures
```

Visual baselines for the Chat shell are described in
[`tests/e2e/visual-baselines/README.md`](tests/e2e/visual-baselines/README.md).

## Contributing

Focused pull requests are welcome. Keep the vanilla-JS/no-build frontend,
the modular-monolith backend, and the local-first, guardrails-first
philosophy: plain language first, developer depth one click deeper, calm
whitespace, no decoration without a job. Run the test suite before
submitting, and state results honestly — including what was not run.

Reference projects that informed Sangam are credited in
[`THIRD_PARTY_CREDITS.md`](THIRD_PARTY_CREDITS.md); their names and
branding do not appear inside Sangam.

## License

MIT — see [`LICENSE`](LICENSE).

---

<div align="center">

### Sangam

**One app. Every model. Every task. Your tabs.**

</div>
