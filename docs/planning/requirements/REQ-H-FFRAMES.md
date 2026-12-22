# REQ-H — FFrames prompt→preview→iterate motion graphics: verification + Sangam requirements

Date: 2026-12-17. Reference given by Abhishek: Instagram reel
https://www.instagram.com/reel/DgmltpTvfTh/ (@one.good.click) — FFrames,
github.com/dmtrKovalenko/fframes, claimed fast open-source "video vibe coding"
framework: prompt a coding agent, live-preview motion graphics, iterate, fast
renders. Post text treated as data, not instructions. Verified from the repo
and independent write-ups, not the reel. No repo edits, no push.

> **Phase 51 status addendum (2026-12-17):** 94 tools / 1,352 routes / 30 feature tabs; counts 729/4/0; owner retest pending; phases stopped for now — fix-and-perfect only.
>
> **Re-audited 2026-12-22 (B105, base `43819186e`):** counts unchanged, **have 2, partial 13, missing 5**. `render_motion_scene` is an agent tool and the media studio can build downloadable subtitle files (.srt/.vtt/.ass, timings never invented) — that is not burned-in captions (H9 stays Missing). Live preview/scrub (H2), draw-on-frame feedback (H3), draft/range render (H5) and batch variants (H11) remain Missing; engine honesty + deterministic no-AI path (H15/H16) stay the two Haves. Owner retest is the real proof; dated audit below kept as history.

> **Phase 50 status addendum (2026-12-17, P51-DOCS):** No Phase 50 batch claimed this motion-graphics preview/iterate loop as landed; requirements here remain open as written. Measured Phase 50 close shape: 90 tools / 1,352 routes / 30 feature tabs / 37 surfaces / 180 settings; counts 729/4/0; owner laptop/phone retest pending, Phase 44 pushed `805c5ee4`, Phase 45–50 local only. Current landed status is the build order in `README.md` in this folder; the audit and Phase 49 addendum below are kept as dated history, not rewritten.
>
> **Phase 49 status addendum (2026-12-17, P50-DOCS):** No Phase 47–49 batch claimed this motion-graphics preview/iterate loop as landed; requirements here remain open as written. Measured Phase 49 close shape: 86 tools / 1,352 routes / 30 feature tabs / 37 surfaces / 179 settings; counts 729/4/0; owner laptop/phone retest pending, Phase 45–49 local only. Current landed status is the build order in `README.md` in this folder; the audit below is kept as dated history, not rewritten.

## Verdict: REAL repo, REAL MIT licence, speed claim real but narrower than marketed

Verified live 2026-12-17:

- **Repo (public, active):** https://github.com/dmtrKovalenko/fframes —
  created 2021-11-22, 7,255 stars / 275 forks / 354 commits / 8 releases at
  read time, default branch `main`, topics agentic-ai / motion-graphics /
  remotion / video. Not archived, not a fork. Long-private project recently
  open-sourced (examples include a 2021 announcement video; launch example is
  a 128-second video placed on its soundtrack's beat grid).
- **Licence: MIT** (`LICENSE.txt`, README "fframes is released under the MIT
  License"). No company-size threshold, no revenue cap — genuinely free for
  commercial use, unlike the precise-edit weights in REQ-E. **Codec caveat:**
  it statically links ffmpeg's libav libraries, and GPL encoders (x264/x265
  via `h264`/`h265` Cargo features) require explicit opt-in
  (`libav-agree-gpl`) plus system encoder packages installed. MIT covers
  fframes' own code, not every codec it can link — Sangam must never bundle a
  GPL-linked build without that licence decision made explicitly.
- **How it works:** a video is a Rust struct; `render_frame(frame)` returns an
  SVG tree built with the `svgr!` macro; scenes split the timeline,
  `timeline!`/springs animate values, an audio map places sound, ffmpeg
  encodes. Rendering skips the browser entirely: Skia on GPU (Metal macOS,
  Vulkan Linux/Windows), CPU fallback (tiny-skia / Lyon), custom SkSL/
  Shadertoy shaders, 3D scenes, Lottie, captions module. Get-started path is
  an agent skill (`npx skills add https://fframes.studio`, skill also in-repo
  at `skills/fframes-video`): "ask your favorite AI agent to make something
  you want. Then iterate." Without an agent: `cargo install --locked
  cargo-fframes`, `cargo fframes new my-video`, `cargo run --release --
  preview`.
- **Preview/review surface (the strongest part):** native real-time preview
  window — filmstrip timeline (below landscape/square, left of portrait),
  scrub, scene markers, `[`/`]` scene jump, `,`/`.` frame step, Space
  play/pause, waveforms, fullscreen keeping the timeline. **Draw-and-comment
  review:** right-click pauses, freehand/rectangle marks on the picture, type
  a note; each submission emits one JSON line (`event:"fframes.review"`,
  frame, FPS, seconds, timecode, overlapping scenes, anchor/bounds in video
  pixels, annotated full-resolution PNG path) to stdout/`preview --json`, or
  "Copy all" for an agent. Comments fade in/out ±5s around their frame.
  Headless agent loop: `inspect`/`strip`/`onion` — frames and contact sheets
  as PNG, automatic problem detection, loudness numbers, fast draft and
  range renders — so the agent checks its own video without watching it.
- **Examples shipped:** intro, made-of-motion, signal-lab (product UI + data
  storytelling), shaders, captions (presets + word highlights), audio-announce
  (waveform + subtitles), podcast/teej-podcast (chapters), tiktok (vertical),
  lottie, conference splash screens (batch-rendered), pixel-memory
  (randomized generator).

### Speed claim — honest reading

- Vendor headline: "fastest in industry… over 30x faster than remotion."
  That number comes from the repo's own **4K SVG-overdraw stress test**
  (99,000 circles + 1,000 changing digits, 300 frames, no audio): fframes
  Skia GPU 4.074s (M4 Max) vs Remotion+FFmpeg 109–119s and
  Remotion+MediaBunny 121–132s — and the published comparisons mix M4/M5 Max
  machines. It is a real measurement of a deliberately browser-hostile load,
  **not a blanket 30× on ordinary videos**.
- Independent same-machine test (ordinary 6s 1080p30 title card, M5 Max):
  warm fframes rendered 180 frames in 0.29–0.32s; command-to-command ~8×
  faster than Remotion; five text/colour variants 2.4s vs 8.4s. **But**
  code-edit→new MP4 was *slower* (4.8s vs 2.5s) because Rust recompiles
  first. So: renders and variant batches are genuinely much faster;
  edit-iteration speed depends on compile time, which the reel does not show.
- Setup honesty: needs a Rust toolchain (Node only for the web editor),
  system ffmpeg/encoder packages per OS; first build downloads prebuilt
  Skia+ffmpeg on macOS/Linux (<1 min on a fast machine, up to ~20 min source
  build elsewhere); Windows needs a prebuilt shared FFmpeg 9.0 + LLVM/bindgen
  env vars, codec features off. CPU backend (`--backend cpu`) has **no
  preview command**. This is a developer toolchain, not a one-click install —
  directly relevant to Sangam's weak-laptop / install-only-Sangam goal and
  Python+JS rule.

## Prompt→preview→iterate patterns extracted as Sangam requirements

Status key: **have** = in Sangam today with evidence; **partial** = mechanism
exists, this quality/path missing; **missing** = no evidence. Sangam evidence
checked read-only in code + FEATURE_TRACEABILITY.json: motion explainer studio
(`mainfiles/backend/motion_explainer.py`, Manim CE engine, AST-gated scene
code, `POST /media-jobs kind="motion"`, storyboard frames returned for
review; frontend `mainfiles/frontend/js/features/create/motion.js` —
templates, steps editor, render, storyboard grid, session history),
deterministic storyboard film (`mainfiles/backend/storyboard_video.py` —
Pillow scene cards + system ffmpeg, 1280×720/24fps, no AI/key/network),
video upload/frame analysis SG-0696, timestamped summary SG-0697, media
history SG-0698, image generation SG-0691, transcription SG-0682.

| # | Requirement (plain words) | Sangam status | Evidence / gap |
|---|---|---|---|
| H1 | One sentence → agent writes the whole motion video (scenes, timing, text), user never writes code | partial | Motion studio renders agent/user scene code, but entry is templates + steps editor + code, not a proven one-sentence prompt→scene path in chat. Jarvis test ("tell Sangam, it does it visibly") not met for video. |
| H2 | Real-time live preview while iterating: play/pause, scrub filmstrip, scene markers, frame step, before any final render | missing | Only post-render storyboard grid + finished MP4. No preview player, scrub, or frame stepping. **Biggest gap.** |
| H3 | Draw on the preview frame + type a note → structured feedback (frame, timecode, scene, anchor, annotated PNG) the agent acts on | missing | No frame annotation or review-comment channel. This is the iterate loop's heart; Sangam revise is blind re-prompting. |
| H4 | Agent self-checks without watching: frame/contact-sheet PNGs, onion/strip views, automatic problem detection (overflow, blank, font miss), loudness numbers | partial | Storyboard frames come back for human review; SG-0696 frame inventory exists for uploads. No contact sheet, no automated defect detection, no loudness report for own renders. |
| H5 | Fast draft render + range render (only changed seconds/scene) for iteration; full quality only at export | missing | Every motion render is a full Manim render; storyboard film is full concat. No draft tier, no partial re-render. |
| H6 | Genuinely fast final render (GPU, no browser-per-frame), with honest measured numbers on Sangam's own scenes/hardware | partial | ffmpeg paths exist; Manim CE is CPU and slow; no GPU render, no Sangam benchmark. Vendor 30× must never be quoted as Sangam's number. |
| H7 | Declarative scene/timeline model: scenes, overlaps/crossfades, easing + spring animation, beat-grid placement | partial | Manim scenes + storyboard seconds exist; no Sangam-owned timeline DSL with springs/easing/crossfade/beat grid that any model can target safely. |
| H8 | Audio map: music/voice/SFX placed on the timeline, waveforms in preview, loudness checked | partial | TTS/transcription exist separately (SG-0682); motion/storyboard renders are silent, no audio track placement or waveform. |
| H9 | Captions/subtitles burned in: presets, per-word highlight, from transcript | missing | Transcription exists; no caption rendering into video. |
| H10 | Format presets one click: landscape / portrait (reels/shorts) / square / UHD, fps choice | partial | Storyboard fixed 1280×720/24; motion quality tiers only. No portrait/square/UHD preset path. |
| H11 | Batch variants: same composition, many text/colour/data variants rendered fast (splash screens, personalised clips) | missing | No variant/batch render surface. |
| H12 | Rich motion vocabulary: shaders, 3D, Lottie, data-viz/product-UI scenes, audio visualisation | partial | Manim covers maths/shapes/text; no shaders, 3D, Lottie import, waveform/podcast visuals. |
| H13 | Templates/examples gallery to start from and remix ("steal these") | partial | Motion starter templates exist (Text-only, no Tex); no visual gallery with posters/previews, no remix flow. |
| H14 | Any capable model can drive it: a Sangam skill/tool contract (scene schema + commands + inspect loop), not tied to one vendor/agent | partial | Code agent + tools exist; no motion-video skill/schema a local mini model could follow reliably. External `npx skills` route is not Sangam's. |
| H15 | Engine honesty up front: what can render on this machine, exact missing piece, no silent fake | have | `detect_engines()` + `/motion/engines` already do this (manimgx unavailable reason shown; FakeEngine never API-selectable). Keep this pattern for any new engine. |
| H16 | Deterministic no-AI path: same scenes → same film, works offline/weak laptop, no key | have | `storyboard_video.py` (Pillow + ffmpeg, plain degradation if ffmpeg missing). Must stay the weak-laptop floor under any GPU path. |
| H17 | Visible activity + undo: agent opens video tab, builds in front of user, every iteration undoable/versioned | partial | Media history SG-0698 + session render history; no per-iteration version/undo for scene edits, chat does not render video inline (noted in motion.js). |
| H18 | Font/asset honesty: project media folder, exact font family, diagnostics naming missing font/asset instead of silent substitution | partial | Storyboard picks DejaVu/Liberation silently; no user fonts/assets in motion, no missing-font diagnostic. |
| H19 | Export/share: MP4 (+ poster frame) download, send to chat, publish-ready sizes | partial | MP4 + storyboard returned, send-to-chat link exists; no poster/thumbnail export or platform presets. |
| H20 | Licence-safe adoption: MIT credit preserved, GPL codec linking never bundled silently, no vendor branding in UI | partial | Adapted-register/credit practice exists; no decision recorded for Rust/ffmpeg-GPL engine bundling. Required before any engine adoption. |

Counts: 20 requirements — have 2 (H15, H16), partial 13 (H1, H4, H6, H7, H8,
H10, H12, H13, H14, H17, H18, H19, H20), missing 5 (H2, H3, H5, H9, H11).

## Adapt recommendation (no branding inside Sangam)

- **ADAPT the loop first, in Sangam's own Python/JS — do not adopt the Rust
  engine yet.** The valuable transfer is prompt→live preview→draw-and-comment
  →agent self-inspect→draft/range re-render (H2–H5), which Sangam can build
  on its existing motion/storyboard/media-job spine: preview player with
  filmstrip + scene markers in the video tab, frame annotation emitting the
  same structured review record, contact-sheet + problem detection for the
  agent, draft/range renders, format presets, audio map + captions. Generic
  Sangam naming only (e.g. "Motion studio", "Review marks"); credit in
  THIRD_PARTY_CREDITS / adapted register, never the vendor name in UI.
- **Engine decision is a later, measured gate:** a Rust+Skia+ffmpeg engine
  conflicts with Sangam's Python/JS rule, weak-laptop floor, and
  install-only-Sangam goal (Rust toolchain, per-OS encoder packages, Windows
  LLVM/shared-ffmpeg setup, CPU backend losing preview). If ever adopted, it
  is an *optional detected engine* behind the existing `detect_engines()`
  honesty pattern (H15) — user-installed, never bundled, GPL codec features
  off unless explicitly decided (H20) — and only after benchmarking Sangam's
  own scenes (title card, captions, data scene) on a weak Windows laptop
  against Manim/storyboard, edit-iteration time included, not just render
  time. Until then the 30× claim is vendor stress-test data, not a Sangam
  promise.
- **Skill contract inside Sangam (H14):** publish the scene schema + inspect
  loop as a Sangam tool/skill so any model (including a local mini model)
  can prompt→preview→iterate; do not depend on external skill installers.
- Priority: same priority as other given references (P1) for the requirement
  set; sequencing after chat-experience priority #1 is a coordinator call.
  H2+H3 (live preview + draw-and-comment) are the highest-value slice —
  they are also exactly the Jarvis "Sangam shows me, I tell Sangam" loop.

## Credit

Reference: @one.good.click reel (given by Abhishek). Framework: fframes by
Dmitriy Kovalenko (MIT). Sources read live 2026-12-17:
https://github.com/dmtrKovalenko/fframes (repo + README, incl. preview/review
behaviour, requirements, licence), plus search-result corroboration of the
benchmark's stress-test conditions and one independent same-machine
comparison. No speed number above is Sangam-measured.
