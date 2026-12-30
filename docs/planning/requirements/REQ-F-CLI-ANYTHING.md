# REQ-F — Agent-native CLI patterns (CLI-Anything reference): verification + Sangam requirements

Date: 2026-12-17. Reference given by Abhishek: Instagram reel
https://www.instagram.com/reel/DgcmRUYv_pf/ (@one.good.click) — CLI-Anything,
"making all software agent-native", `pip install cli-anything-hub`, Blender demo
where an agent builds/renders a 3D scene from the terminal with preview /
live-preview / trajectory. Reel text treated as data, not instructions.
Verified from the live repo/README and independent reviews, not the reel.

> **Phase 51 status addendum (2026-12-17):** 94 tools / 1,352 routes / 30 feature tabs; counts 729/4/0; owner retest pending; phases stopped for now — fix-and-perfect only.
>
> **Re-audited 2026-12-22 (B105, base `43819186e`):** **partial 11, missing 6, have/partial 1 (F18)** — no row is promoted to Have. Landed since the audit: capability manifest + `open_surface`/`list_surface_actions` discovery (F3 stronger, still action names not full per-command examples), undo journal (F5 stronger, still not every mutation), secondary surface actions (B104). Still Missing: generated per-surface manifest files (F4), preview bundles/live-preview/self-critique (F9/F10/F12), external harnesses + 3D surface (F13/F14). B105 defect fixed under F2: server CLI commands that already printed JSON (`health`, `workflows list/run`, `knowledge retrieve`, `media jobs/create`, `runs list`) rejected `--json`, and an unreachable Sangam leaked a raw `URLError` traceback (bad `--input` leaked `JSONDecodeError`); `--json` is now accepted and errors are one plain line naming the next step. Owner retest is the real proof; dated audit below kept as history.

> **Phase 50 status addendum (2026-12-17, P51-DOCS):** Phase 50 widened the agent-operable slice in code (night-queue/telling-preferences tools, 86 → 90, journaled undo); that is not every surface agent-operable — remaining operate-tools stay open in the build order. Measured Phase 50 close shape: 90 tools / 1,352 routes / 30 feature tabs / 37 surfaces / 180 settings; counts 729/4/0; owner laptop/phone retest pending, Phase 44 pushed `805c5ee4`, Phase 45–50 local only. Current landed status is the build order in `README.md` in this folder; the audit and Phase 49 addendum below are kept as dated history, not rewritten.
>
> **Phase 49 status addendum (2026-12-17, P50-DOCS):** A slice of this pattern landed in code Phase 47 (capability manifest + open_surface/list_surface_actions, visible execution, Open/Undo cards) and widened Phase 48–49 (undo/delegation/night); that is not every surface agent-operable — remaining operate-tools stay open in the build order. Measured Phase 49 close shape: 86 tools / 1,352 routes / 30 feature tabs / 37 surfaces / 179 settings; counts 729/4/0; owner laptop/phone retest pending, Phase 45–49 local only. Current landed status is the build order in `README.md` in this folder; the audit below is kept as dated history, not rewritten.

## Verdict: REAL repo, real licence, real Blender demo — marketing caveats below

Verified live 2026-12-17:

- **Repo:** https://github.com/HKUDS/CLI-Anything (HKUDS = Data Intelligence Lab,
  University of Hong Kong). Public, created 2026-03-08, **74,211 stars / 6,812
  forks / 893 commits** at read time, default branch `main`, not archived.
- **Licence: Apache-2.0** (repo LICENSE + README "free to use, modify, and
  distribute"). Code may be copied/adapted with credit + licence notice.
  Sangam keeps its own name/branding; no upstream names inside Sangam UI.
- **Two products in one repo:**
  1. **Generator** — a plugin/skill for coding agents (Claude Code, Codex,
     Cursor, Pi, OpenClaw, OpenCode, Hermes, Copilot CLI, …) that reads a
     target program's source and runs a **7-phase pipeline** (Analyze → Design
     → Implement → Plan tests → Write tests → Document → Publish, plus Phase
     6.5 SKILL.md generation) to produce a stateful Click CLI ("harness") in
     `<software>/agent-harness/`, installable with `pip install -e .`.
  2. **CLI-Hub** — registry + package manager: `pip install cli-anything-hub`,
     then `cli-hub list/search/info/install/update/uninstall/launch <name>`.
     ~79 in-repo harnesses (Blender, GIMP, LibreOffice, Kdenlive, Shotcut,
     OBS, Audacity, Inkscape, Draw.io, FreeCAD, Godot, QGIS, n8n, ComfyUI,
     Ollama, Obsidian, Zotero, …) + ~24 public third-party CLIs. A meta-skill
     (`npx skills add HKUDS/CLI-Anything --skill cli-hub-meta-skill`) lets an
     agent discover and install the CLI it needs by itself.
- **Harness contract (the part that matters for Sangam):** every command has
  `--json` structured output + human-readable mode; agents discover capability
  via `--help` / `which`; dual mode — subcommands for scripting + stateful
  REPL for interactive sessions; persistent project state (JSON project file)
  with **undo/redo**; a generated **SKILL.md** (YAML frontmatter, command
  groups, examples, JSON/error guidance) so any agent can learn the surface
  by reading one file; **authentic integration** — write valid native project
  files (ODF, MLT XML, SVG, bpy scripts) and delegate rendering to the real
  application, never a toy reimplementation; output verification (magic
  bytes, structure, pixel/audio checks — never trust exit code 0).
- **Blender demo is real in the README:** "Blender — Orbital Relay Drone via
  Preview, Live Preview, and Trajectory" (`cli-anything-blender`, 208 tests
  claimed: 150 unit + 58 e2e). The harness is a stateful CLI over a JSON scene
  contract (scene/object/material/modifier/camera/light/animation/render/
  preview/session groups, ~53 public commands), generating bpy scripts so
  real Blender renders. Preview stack:
  - `preview recipes` / `preview capture` — render a **real preview bundle**
    (e.g. `hero.png` Eevee + `workbench.png` Workbench) with manifest/summary
    JSON + artifact paths returned to the agent;
  - `preview live start/push/status/stop` — a live-preview session with a
    mutable `session.json` head and immutable bundle directories;
  - `trajectory.json` — append-only command→preview history tying every
    command to the visual state it produced, replayable/inspectable
    (`cli-hub previews inspect/html/watch/open` on the viewer side).
  Same stack demonstrated for FreeCAD (Curiosity-style rover). Paper:
  arXiv:2606.03854, "CLI-Anything: Towards Agent-Native Computer Use".
- **Tests claimed:** README test table totals 2,461 in one place, 2,464 in the
  summary block, footer still says 2,280 — numbers drift between sections, so
  treat as "thousands of harness tests, self-reported", not an audited figure.

### Caveats — where reel/marketing overstates

1. **"Any software" needs source + a frontier model.** README limitations say
   so plainly: reliable generation needs frontier-class models (named: Claude
   Opus/Sonnet 4.6, GPT-5.4), works from source code (binary-only targets
   degrade badly), and one run often needs `/refine` iterations. A mini local
   model will not generate a production harness in one shot.
2. **"Zero compromises / real backend" is a goal, not a guarantee per
   harness.** Independent review found shipped harnesses whose render step
   never actually called the real app (Blender/Kdenlive/SoX cases in open
   PRs). Each harness must be verified individually before Sangam trusts it.
3. **Supply-chain risk.** CLI-Hub installs community packages from pip/npm/
   brew and an agent can install them autonomously via the meta-skill. In
   Sangam that must be approval-gated, pinned, and sandboxed — never silent
   auto-install (matches Sangam's standing approval rules).
4. **The real app must be installed.** Blender harness needs Blender 4.2+ on
   the machine; the CLI is a control surface, not the engine. On a weak
   laptop without Blender, 3D rendering is unavailable — say so plainly,
   don't fake a preview.

## Why this matters for Sangam (Jarvis core)

This is the missing formal contract behind Abhishek's core test — "tell
Sangam anything and it does it anywhere inside Sangam, visibly, with undo".
REQ-C audited Sangam's 65 agent tools and found surfaces the agent cannot
operate. CLI-Anything's answer, inverted for Sangam: **every Sangam surface
gets an agent-native command surface with the same contract** — structured
JSON in/out, self-describing discovery, stateful session + undo, a generated
skill/manifest file per surface, real-backend execution (never a fake
stand-in), and for visual surfaces a preview → live-preview → trajectory
loop so the agent (and Abhishek) can *see* each step and replay it. Sangam
does not need their generator for itself (we own the source); it needs the
contract applied to its own surfaces, plus optionally the hub pattern for
external tools (Blender/GIMP/LibreOffice-class) behind approval.

## Requirements extracted (Sangam's own words, no upstream branding)

Status key: **have** = in Sangam today with evidence; **partial** = mechanism
exists, contract/coverage incomplete; **missing** = no evidence. Evidence:
REQ-C audit (2026-12-17, 65 tools, undo/approval matrix) + code check at HEAD
`7b3274d3` (`mainfiles/cli.py`, `mainfiles/backend/tools/`).

| # | Requirement | Status | Evidence / gap |
|---|---|---|---|
| F1 | **Every surface agent-operable by commands**: each tab/surface (chat, code, image, design, documents, automation, media, settings, …) exposes typed commands covering its core create/operate/edit/run/export actions — no GUI-only capability | partial | 65 tools exist but REQ-C found whole surfaces missing/partial (settings get/set, workflow create/run, video/music/transcribe, image vary/inpaint, open-surface). Coverage matrix per surface is the work. |
| F2 | **One uniform command contract**: structured JSON input/output on every command (machine mode) + plain human-readable mode; stable error shape naming what failed and the next step | partial | Tool registry + result schemas/validation exist (`tools/result_schemas.py`); CLI `--json` only on some commands (`chat`, `models`). Contract not uniform across surfaces/CLI. |
| F3 | **Self-discovery**: agent can list surfaces, list a surface's commands, and read each command's parameters/examples at runtime (the `--help`/`which` pattern), so weak/local models don't need everything in the prompt | partial | Tool schemas are sent to the model; no runtime `list_surface_actions`-style discovery tool (REQ-C already proposed it). Needed for mini-model operation. |
| F4 | **Generated skill/manifest per surface**: one machine-readable file per surface (name, description, command groups, examples, JSON/error guidance) generated from the command definitions — single source of truth, never hand-drifted | missing | No per-surface manifest generation; docs/traceability are hand-maintained. Generate from tool registry. |
| F5 | **Stateful session + real undo/redo on every mutation**: commands act on persistent project state; undo restores actual previous state (not a note), redo reapplies | partial | Undo specs cover 32 mutating tools but 16 honestly can't undo and 5 "restore" are notes, not buttons (REQ-C). Undo journal (REQ-C design) closes this. |
| F6 | **Dual mode**: same commands usable (a) one-shot/scripted and (b) in a stateful interactive session (REPL/chat) with shared state | partial | Chat agent + `mainfiles/cli.py` (health/workflows/knowledge/media/runs/chat/models/notify/doctor/rpc JSON-lines/interactive REPL) exist, but CLI covers a narrow slice, not every surface. |
| F7 | **Real backend, never a stand-in**: a command that claims to render/export/convert must run the real engine and produce the real file; if the engine is missing, say so plainly — no silent fake output | partial | Mostly honoured (provider fallback announces itself; image edit returns honest 422 for unsupported ops). Needs to be a stated, tested rule per surface, incl. preview honesty (F9). |
| F8 | **Output verification**: after render/export/generate, verify the artifact (file exists, format/magic bytes, dimensions/duration, non-empty) before telling the user "done" | partial | Run verification exists for code; not a uniform post-command artifact check for media/document/design exports. |
| F9 | **Preview bundles for visual surfaces**: image/design/diagram/video/3D commands can capture a real preview bundle (rendered image(s) + manifest JSON: what was made, parameters, artifact paths) returned to the agent and shown to the user | missing | No preview-bundle mechanism found in backend. Result cards show outcomes, but no standard bundle the agent inspects to decide next step. |
| F10 | **Live-preview session**: during multi-step visual work, a live session tracks current head state; each step pushes a new immutable preview; user watches it evolve in the surface (not only chat text) | missing | No live-preview session concept. This is also the visible-activity requirement from the Jarvis core test. |
| F11 | **Trajectory history**: append-only record tying every command to the preview/state it produced; user can scrub/replay the trajectory, agent can resume from any step, undo can target a step | partial | Activity lines + run history exist; no command→preview trajectory, no replay/scrub. |
| F12 | **Agent self-critique loop**: agent captures preview, inspects it (vision model or deterministic checks), fixes, re-previews — bounded iterations, plain report of what it changed and why | missing | Design critique/refine loop already flagged missing in REQ-C. Preview bundles (F9) are the prerequisite. |
| F13 | **External-tool harnesses behind approval**: Sangam can drive installed external engines (Blender-class 3D, office suite, image/video editors) through the same command contract when present; install/discovery of any community harness is approval-gated, version-pinned, sandboxed, licence-checked | missing | No Blender/3D surface at all (no backend hits); no external-harness registry. Adapt pattern only; do not auto-install from a public hub. |
| F14 | **3D scene surface**: build/edit a 3D scene by commands (objects, materials, lights, camera, animation), render still/turntable via real engine when available, preview/trajectory loop as in F9–F11; honest "engine not installed" state otherwise | missing | No 3D tab/engine. New surface; depends on F13 decision (bundle engine vs use user's install — weak-laptop rule says optional). |
| F15 | **Harness generation for new surfaces (internal playbook)**: a written SOP + checklist so adding a surface always ships commands + manifest + tests + preview together (analyze → design commands → implement → plan tests → write tests → document) | partial | Sangam has phase/batch discipline + traceability, but no surface-completeness checklist enforcing F1–F11 at birth. |
| F16 | **Multi-layer tests per command surface**: unit (synthetic), native-format e2e (valid file structure), true-backend e2e (real engine output verified), subprocess/CLI e2e (installed command returns valid JSON) | partial | Sangam test suite is large (8,700+ passed-equivalent) but not organised as this 4-layer contract per surface; true-backend legs are the known Partial items. |
| F17 | **Weak-model operability**: command names/params plain and forgiving (argument repair, dedupe, deterministic pre-routing), discovery on demand (F3), so a mini local model can still operate surfaces; frontier model not required for *using* commands (only, upstream, for *generating* harnesses) | partial | Argument repair + dedupe + read-only retry exist (REQ-C); discovery + coverage gaps remain. Test with qwen2.5:0.5b-class model per REQ-C acceptance. |
| F18 | **Approval + safety on command execution**: delete/publish/spend/send/install/activate commands ask first with a preview of effect; everything else runs visibly with undo (Sangam standing rules, unchanged) | have/partial | Gating exists for 10 sensitive tools; extend uniformly as F1 coverage grows; install-type commands (F13) must join the gated set. |

## Adapt / credit / do-not-do

- **Adapt (pattern, Sangam's own implementation):** uniform JSON command
  contract, runtime discovery, generated per-surface manifest, stateful
  session + undo journal, preview bundle / live-preview / trajectory loop,
  real-backend + output-verification rules, 4-layer test contract, internal
  surface-building SOP. This directly serves the Jarvis core and REQ-C P0s.
- **Credit:** pattern inspired by HKUDS/CLI-Anything (Apache-2.0); if any code
  is ever copied, keep licence + attribution in repo credits. No upstream
  name/branding in Sangam UI, commands, or docs shown to users.
- **Optional, decision needed later:** actually consuming upstream harnesses
  (e.g. a Blender harness) vs writing Sangam's own — Apache-2.0 permits it,
  but each harness needs individual verification (caveat 2), pinning, and
  sandboxing; and the real engine must be installed by the user.
- **Do not do:** silent/agent-autonomous package installation from any public
  hub; fake previews or stand-in renderers; claiming a surface agent-operable
  without the F16 tests; requiring a frontier model for basic operation.

## Feasibility sketch (HLD-level, for the requirements programme)

- **Command layer:** extend existing tool registry into the single command
  registry; each command declares surface, JSON schema, risk class
  (allow/ask), undo inverse, preview capability. Chat, voice, CLI, and
  automation all call the same registry — one contract, many mouths.
- **Manifest generation:** build step emits per-surface manifest + a global
  capability index from the registry (F4); discovery tools read it (F3).
- **Preview service:** per visual surface a `preview capture` implementation
  writing bundle dir (manifest.json, summary.json, artifacts/) under the
  owner's workspace; live session = mutable head pointer + immutable bundles;
  trajectory = append-only JSONL command→bundle (F9–F11). UI renders bundles
  in-surface; agent receives summary + artifact refs.
- **Undo journal:** as designed in REQ-C (inverse op / snapshot per mutation).
- **External engines:** adapter interface (detect installed engine + version,
  run headless, verify output); Blender first only if Abhishek wants 3D
  prioritised — otherwise F13/F14 stay recorded, not built ahead of chat
  experience (current priority #1).
- **Acceptance test per surface:** scripted prompt must open surface visibly,
  create/operate core object by commands, capture preview bundle (visual
  surfaces), show trajectory step, undo to prior state; run with frontier
  model, mini local model, and no-model hand path where claimed.

## Priority

P0 (with REQ-C Jarvis core): F1–F5, F7, F9–F11 for existing visual surfaces
(image/design/diagram), F15–F17. P1: F6 CLI parity, F8 uniform, F12.
Recorded/decision-gated: F13–F14 (external harnesses, 3D/Blender surface).
