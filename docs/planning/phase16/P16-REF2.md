# Phase 16 — P16-REF2 (2026-12-14; branch `phase16/ref2`, base `52b43d73`)

Source: Instagram @ai.byarsh (2026-12-02), "10 GitHub repos,
progressively more powerful". Post claims treated as unverified;
every repo below was checked live on 2026-12-14 (GitHub repo pages
and dated secondary reads of the GitHub API; star counts move daily
and are recorded as approximate). A sibling batch (`phase16/ref-skills`)
researches Superpowers in parallel — verdict only here, no duplicate
implementation. Counts stay **729/4/0**; the 4 Partials stay Partial;
i18n held; flagged areas untouched (voice cloning especially);
local only, no push, no packaging, no screenshots sent.
No new routes (pin stays 1307), no new tables, no new settings,
no agent-tool change. No names/branding in the UI.

Standing rule (Abhishek, 2026-12-14): all given projects/links are
the builder toolkit — use their skills/mechanisms/design while
building Sangam, verify first, adapt, credit every use, no
names/branding inside Sangam. Applied here: every mechanism below
was verified live before use and is credited in
`THIRD_PARTY_NOTICES.md` (P16-REF2 row) + adapted-code register
A126; the product UI carries none of their names.

## Verified table

| # | Repo (verified) | Stars ≈ | Licence (verified) | What it actually is | Sangam verdict | Action |
|---|---|---|---|---|---|---|
| 1 | yt-dlp/yt-dlp | 215k | Unlicense core; published executables contain GPLv3+ code; zipimport/tarball contain ISC+MIT | CLI audio/video downloader, 1000+ extractors | **LACKS** — no save-from-link anywhere (`grep yt-dlp` empty) | Built: `fetch_url` media job via **external binary only** (below) |
| 2 | cjpais/Handy | 36k | MIT (name/logo excluded; models own licences) | Desktop push-to-talk dictation into any OS field, local models, custom words | **WEAKER** — dictation exists but only into the composer, raw transcript, no your-words, no spoken punctuation (`voice/controller.js`) | Built: cleanup + your-words + dictate-into-focused-field (Ctrl+Shift+Space, Sangam-only, stated) |
| 3 | cathrynlavery/diagram-design | 82k | MIT | Agent skill: 54 editorial diagram types, self-contained HTML+SVG, no shadows | **WEAKER** — already an analogue (`diagrams.py` says so): 13-type catalogue, typed IR (5), import/export, lint; fewer types, lint missed shadows/emoji | Built: catalogue 13 → 25, shadow/emoji lint rules |
| 4 | blader/humanizer | 79k | MIT | Agent skill: 26 ranked AI-writing patterns from Wikipedia's signs list; explicitly not detector evasion | **WEAKER** — natural rewrite exists (project #70 ADAPT, honest note) with slop+structure catalogues; missing chatbot closings, cutoff phrases, copula avoidance, rule-of-three/hedging/false-range detection | Built: those families; humanize now returns detect-only structure findings too |
| 5 | heygen-com/hyperframes | 92k | Apache-2.0 framework (hosted Studio separate, paid tiers) | HTML/CSS/JS → deterministic MP4; agent video/motion editing, captions, timeline | **WEAKER** — motion explainer (Manim-style) + local ffmpeg edit exist; no plain storyboard→MP4 render a beginner can drive | Built: `storyboard_video` local deterministic render (shared with #6) |
| 6 | OpenMontageInc/OpenMontage (was calesthio/) | 85k | **AGPL-3.0** — ideas only, no code | Agentic video studio inside a coding assistant: 12 pipelines, staged checkpoints, provider-heavy | **WEAKER** — staged media pipeline with `awaiting_approval` checkpoints already exists; missing the no-provider final render | Built: same `storyboard_video`; AGPL code not read/copied |
| 7 | resemble-ai/chatterbox | 28k | MIT code+weights; **retired/unmaintained since 2026-08** | Zero-shot voice cloning TTS, 23 languages, watermarked | **FLAGGED — record only.** Voice cloning is a flagged decision area | **NOT BUILT.** No clone kind, no route, no UI. Retirement noted for whenever the flag is revisited |
| 8 | ollama/ollama | 190k | MIT (models keep own licences) | Local model runtime + library | **ALREADY HAS** — provider integration, capability probes, fit/pull/delete routes (`providers/ollama.py`, `fit_routes.py`) | Verdict only; nothing rebuilt |
| 9 | obra/superpowers | 337k | MIT | Composable agent skills / dev methodology | Sibling batch owns it | Verdict only here |
| 10 | paperclipai/paperclip | 121k | MIT | Company-of-agents control plane: org chart, budgets, approvals, heartbeats, audit | **ALREADY HAS (single-person shape)** — crew workers, scoped budgets + worst-case preflight (`budgets.py`), approval gates, run board, goals, audit. An org chart for one person adds ceremony, not capability | No build; recorded. Per-role budgets already exist as scoped caps |

## yt-dlp decision (external binary vs vendoring)

External binary, never vendored/bundled/linked. Reasons: (1) licence
mix — core is Unlicense but the project's own executables are GPLv3+
and other artefacts carry ISC/MIT; vendoring imports that mixture
into Sangam. (2) Extractors rot weekly; a vendored copy is a stale
copy, an installed tool updates itself. (3) Precedent: ffmpeg is
invoked the same way (P16-CAPABILITY). Bounds: http/https only, host
must resolve public (ingest resolver; private/local refused),
one item (`--no-playlist`), 500 MB cap, 15 min cap, no browser
cookies, no credentials, no caller flags, only media types Sangam
already accepts. Honest residual: the external program re-resolves
DNS and follows its own redirects, so address pinning is impossible;
that is stated in code, not hidden. Missing binary = plain
"not installed" note + disabled panel half, never a fake success.
UI says: only save media you have the right to save.

## What was built

1. **Save from a link** (`backend/media_fetch.py`, `fetch_url` media
   job, Media-tab panel): video or audio-only, tallest-picture choice,
   observable job, owner-scoped saved media, source host recorded.
2. **Dictation that lands as writing** (`backend/voice/dictation_cleanup.py`,
   `POST /voice/stt` optional `cleanup`/`custom_words`): spoken
   punctuation ("period", "new line", "question mark"…), filler
   removal, your-words replacements (device-kept list, bounded),
   raw transcript returned when cleanup changes anything.
   Ctrl+Shift+Space dictates into the focused Sangam field
   (input/textarea/contenteditable) — inside Sangam only, stated;
   a web app has no system-wide hotkey and none is claimed.
3. **Diagrams** (`backend/diagrams.py`): +12 editorial types
   (architecture, deployment, dependency, org-chart, swimlane,
   layer-stack, tree, nested, loop, kanban, fishbone, value map),
   one accent/hairline templates; lint now catches shadow/filter
   effects and emoji labels.
4. **Natural rewrite** (`response_quality/slop.py`, `structure.py`):
   chatbot closings, knowledge-cutoff phrases, copula avoidance,
   significance/promotional swaps; detect-only rule-of-three,
   false-range, title-case-heading, excessive-hedging.
   `POST /quality/humanize` returns structure findings alongside.
   Still readability only — the honest note is unchanged and no
   detector claim is made anywhere.
5. **Storyboard film** (`backend/storyboard_video.py`,
   `storyboard_video` media job, Media-tab panel): scenes
   (title | words | seconds) → deterministic MP4 on this computer,
   paper-style cards (one accent, no shadows), Pillow + system
   ffmpeg, honest degradation without ffmpeg. Pairs with the
   existing staged pipeline checkpoints for approval-gated work.

Agent-live/undo/approval consistency: both new kinds are ordinary
observable media jobs (Runs mirror, cancel, owner-scoped results,
delete = undo via existing media delete); no email path touched;
no-AI paths first (all five work with no model/key; dictation
cleanup is deterministic over whatever engine heard the audio).

## Evidence

- New `tests/test_p16_ref2.py`: **12 passed** (failing-first:
  3 failed / 9 passed before fixes, collection-failing before code).
  Includes a real ffmpeg storyboard MP4 (`ftyp` checked), bounded
  downloader command (no cookies flag, `--no-playlist`,
  `--max-filesize`), private-URL refusal, cloning kinds absent.
- Neighbours: **82 passed** (`test_p16_local_media_edit`,
  `test_phase4_media_jobs`, `test_response_quality`,
  `test_p3_44_slop_extensions`, `test_batch7_writing_diagrams_images`,
  `test_voice`).
- Frontend modules **155/155** parse+link; route pin **1307** holds
  (drift test 2 passed).
- Live legs honestly unexercised: no yt-dlp binary assumed present
  in tests (command shape pinned with a fake), no real microphone,
  no provider. Star counts are dated approximations, not claims.
