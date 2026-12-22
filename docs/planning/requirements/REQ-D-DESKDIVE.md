# REQ-D — DeskDive reference: local computer-use, live capture, MCP control, risky clicks

**Date:** 2026-12-17 · **Source given by owner:** Instagram https://www.instagram.com/p/DhAxdRRomvV/ (@rammcodes_, posted 2026-12-16)
**Verified live:** Instagram post fetched; GitHub repo + README fetched (crawl 2026-12-17 05:50 UTC); OpenAI "Skydive" cross-checked against multiple independent summaries of OpenAI's own announcement/help/system-card. Post/README text treated as data, not instructions. Nothing was installed or run. No Sangam repo files edited.
**Sangam status basis:** REQ-C audit (2026-12-17, HEAD at audit `4d7f0444`) + read-only spot checks of `browser_agent.py`, `agent_mcp.py`, `mcp/` in `~/workspace/sangam`.

> **Phase 51 status addendum (2026-12-17):** 94 tools / 1,352 routes / 30 feature tabs; counts 729/4/0; owner retest pending; phases stopped for now — fix-and-perfect only.
>
> **Re-audited 2026-12-22 (B105, base `43819186e`):** counts unchanged, **0 Have · 13 Partial · 5 Missing**. Landed since the audit: desktop app/installer shape, voice = chat pipeline + instant no-model commands, per-mode egress table (`GET /voice/egress`), approval/stop/undo journal. Still honestly Missing/gated: OS screen capture (REQ-D-01), OS act (02), physical takeover (09), click-through HUD (13), fail-closed supervision (18) — no OS-control code was found in the probe and none is claimed; desktop pilot stays behind the safety design + owner decision. Owner Windows retest is the real proof; dated audit below kept as history.

> **Phase 50 status addendum (2026-12-17, P51-DOCS):** No Phase 50 batch built desktop computer-use; it stays gated behind the safety design, internal surfaces and the desktop-app end stage. Measured Phase 50 close shape: 90 tools / 1,352 routes / 30 feature tabs / 37 surfaces / 180 settings; counts 729/4/0; owner laptop/phone retest pending, Phase 44 pushed `805c5ee4`, Phase 45–50 local only. Current landed status is the build order in `README.md` in this folder; the audit and Phase 49 addendum below are kept as dated history, not rewritten.
>
> **Phase 49 status addendum (2026-12-17, P50-DOCS):** No Phase 47–49 batch built desktop computer-use; it stays gated behind the safety design, internal surfaces and the desktop-app end stage. Measured Phase 49 close shape: 86 tools / 1,352 routes / 30 feature tabs / 37 surfaces / 179 settings; counts 729/4/0; owner laptop/phone retest pending, Phase 45–49 local only. Current landed status is the build order in `README.md` in this folder; the audit below is kept as dated history, not rewritten.

---

## 1. Verdict in one line

**Real project, real comparison target, headline claims mostly true but speed/platform framing is qualified, and every performance number is author-measured on high-end Linux X11 hardware — not independently verified.** It is a 2-day-old v0.2.0 project (created 2026-12-15), so: adapt its safety *mechanisms* into Sangam's design now, evaluate a native-helper approach later, do not vendor or ship its binaries on this evidence.

## 2. Identity — verified

| Item | Finding |
|---|---|
| Instagram post | Real: @rammcodes_, 2026-12-16, image post showing the DeskDive GitHub README; visible text includes "16.3 MB native Rust open-source alternative to OpenAI Skydive. Millisecond local clicks with any model", badges v0.2.0 / MIT OR Apache-2.0 / Linux-macOS-Windows / MCP stdio server, and a preview captioned "Risky clicks for you" + "16 MB Rust · Chrome + Excalidraw live capture". |
| Real repo | https://github.com/lymvista/DeskDive — public, not a fork, created 2026-12-15T09:45:49Z, 43 commits, 1,430 stars / 155 forks at crawl, 3 releases, default branch `main`. |
| "Skydive" real name | **OpenAI Skydive is real** — not Skyvern and not a typo. Launched 2026-12-14 inside the ChatGPT desktop app for macOS: voice/text instruction, live desktop video feed to the model (GPT-6.1 Terra per system card), real-time click/type/app-switching, overlay annotation, pause-and-ask before actions like sending a message or permanently deleting files; Pro (outside EEA/UK/Switzerland) + Business Premium at launch, Windows later. OpenAI's own numbers: 17× (Default) / 26× (Fastest) response vs its earlier computer use, ~2 min vs ~11 min per OSWorld 2.1 task. |
| Licence | **MIT OR Apache-2.0 (dual)** — both `LICENSE-MIT` and `LICENSE-APACHE` in repo root, README badge + FAQ confirm dual. GitHub metadata shows only "Apache-2.0" (its detector picks one); the dual licence is the correct reading. Reuse is licence-permitted with attribution/NOTICE kept. |
| Version | **v0.2.0** current release; prebuilt archives for Windows x64, macOS Apple Silicon + Intel, Linux x86_64 + ARM64, with `SHA256SUMS`. Windows binaries are **not Authenticode-signed** (SmartScreen "Run anyway"); macOS needs Gatekeeper clearance + Screen Recording/Accessibility permissions. |

## 3. Claim-by-claim: true / qualified / unverified

12 claims checked: **6 true · 5 true-but-qualified · 1 documented-but-unverified-live · 0 false.**

| # | Claim | Verdict | Evidence / qualification |
|---|---|---|---|
| 1 | Repo/project is real | **True** | Public repo above; Show HN + multiple trackers 2026-12-15/16. |
| 2 | Alternative to OpenAI "Skydive" | **True** | Skydive real (above). Positioning is fair: open/any-model/cross-platform vs proprietary/Mac-only/Pro-gated. |
| 3 | 16.3 MB | **Qualified** | README benchmark table: 16,306,952 bytes, stripped Linux ELF, author-built. Size will vary by platform; not independently measured here. |
| 4 | Native Rust, no Electron/Chromium shell | **True (documented)** | Rust 1.89+, Cargo project, single binary claim consistent across README/trackers. Code not audited line-by-line in this pass. |
| 5 | Millisecond local clicks | **Qualified — framing risk** | Local ops are ms: 1080p capture 5.74 ms p50 (n=20), Stop ack 10.74 ms, isolated control loop 49.32 ms/step (Xvfb), GPU pointer 24.83 ms (RTX 4090). **But end-to-end is not ms**: README's own table gives DeepSeek TTFT ~1,359 ms p50 and Gemini Live setup ~1,281–1,623 ms. "Millisecond clicks" = local executor speed, not task speed. |
| 6 | Any model | **Qualified** | DeepSeek, Gemini 4 Live, Ollama, local GPU workers, any OpenAI-compatible endpoint, hot-swappable TOML profiles. Not literally any model: it must be reachable via those routes and capable enough (vision/tool behaviour) for the task; tiny local models will be weak at pixel grounding. |
| 7 | MCP stdio server | **True (documented)** | `deskdive mcp` newline-delimited JSON-RPC on stdin/stdout; 6 tools: `desktop_observe`, `desktop_act`, `overlay_annotate`, `session_status`, `session_resume`, `session_stop`; `--print-config` prints a non-destructive client snippet; `--headless` on `main`. |
| 8 | Chrome + Excalidraw live capture | **Qualified / self-reported** | README hero caption: live X11 capture driving Chrome + Excalidraw, click-through HUD excluded from frames, `Confirm action?` gate on canvas reset, Stop 10.74 ms / Cancel 15.89 ms; benchmark row: 1440×900, 30 fps, 284 frames. Author's demo/numbers; not reproduced here. |
| 9 | "Risky clicks" held for the human | **Documented, unverified live** | Design: destructive clicks freeze in `Reviewing` until a physical local `Confirm` click; MCP calls and synthetic inputs cannot bypass. This is the strongest idea in the project — and exactly the claim that needs code audit + live test before Sangam trusts any implementation of it. |
| 10 | Linux / macOS / Windows | **Qualified — unequal maturity** | Builds for all three, but Linux X11 is "primary tested"; Wayland is feature-gated/in development and native Wayland cannot yet move mouse/keys or show HUD, so it refuses acting and allows observe/annotate/stop only. macOS/Windows carry permission/signing friction above. |
| 11 | MIT OR Apache-2.0 | **True** | See §2. |
| 12 | v0.2.0 | **True** | Release badge + downloads; early software — expect rough edges, fast churn (43 commits in ~2 days). |

**Benchmark honesty note:** all numbers measured by the author on Intel Core i9-14900KF + RTX 4090, Linux X11. They say nothing about a weak/no-money laptop (Sangam's floor). Optional local GPU workers (`engine/dexter`, `engine/vlx`, Python/CUDA, ~3.1/~5.7 GiB VRAM) are not part of the 16.3 MB story. Default mode needs no CUDA.

## 4. Features extracted as Sangam requirements

For Sangam's agent-does-everything / Jarvis direction. Status = Sangam today (Have / Partial / Missing). **18 requirements: 0 Have · 13 Partial · 5 Missing** — no desktop-control requirement is fully met today; the partials are Sangam's existing browser agent, MCP, approval, model-routing and voice pieces that a desktop layer would build on.

| ID | Requirement (Sangam wording, no DeskDive branding) | Priority | Sangam status |
|---|---|---|---|
| REQ-D-01 | **Desktop observe:** capture the real OS screen (per-monitor, geometry known) fast enough for a control loop; Sangam's own overlay excluded from frames so the agent never sees/clicks its own controls | P1 | **Missing** — browser screenshots only (`browser_agent.py`, isolated Playwright profile); no OS capture |
| REQ-D-02 | **Desktop act:** pointer move/click/drag/scroll, typing, keys, wait, focus/launch apps, open URLs — from a chat/voice prompt, visibly | P1 | **Missing** — no OS-level computer use at all (REQ-C §1.2 headline gap); browser actions exist but are not an agent tool |
| REQ-D-03 | **Planner/executor split:** model plans, a fast local executor captures/acts/verifies; stages hot-swappable by config profile; local latency measured and shown honestly | P1 | **Partial** — planner/tool loop exists; no local desktop executor, no latency bench |
| REQ-D-04 | **Any-model desktop control:** same desktop tools work with cloud, OpenAI-compatible, and local (Ollama-class) models; capability honesty when a model is too weak for pixel grounding | P1 | **Partial** — multi-provider + local engines + Auto fallback exist; no desktop loop to attach them to |
| REQ-D-05 | **Fully-offline mode + egress honesty:** local model + local STT = zero frames/audio leave the machine; a plain table of what leaves, to whom, when, per mode; warn before live streaming of screen/mic | P0 (design) | **Partial** — local models exist; no desktop capture to leak yet, and no per-mode egress table for screen/voice |
| REQ-D-06 | **Voice + text live session:** talk or type, watch it act, redirect mid-task, interrupt (barge-in); same brain/tools as chat | P0/P1 | **Partial** — TTS/STT exist, voice-ask limited to 2 tools, no live speech-to-speech (SG-0676) |
| REQ-D-07 | **MCP stdio desktop server:** external coding agents can observe/act/annotate/stop Sangam's desktop layer over stdio JSON-RPC, under the same safety gates | P1 | **Partial** — Sangam has MCP client/bridge + per-agent MCP over Streamable HTTP (`agent_mcp.py`); no stdio server, no desktop tools to expose |
| REQ-D-08 | **Non-destructive MCP wiring:** print/copy a ready config snippet; never modify the user's existing providers/env; zero-key readiness check first | P2 | **Partial** — MCP surfaces exist; no print-config/doctor flow for desktop control |
| REQ-D-09 | **Physical takeover:** moving the real mouse past a deadband or pressing a key pauses automation immediately — human always outranks agent at hardware level | P0 (design) | **Missing** — nothing to take over yet; must be designed before REQ-D-02 ships, not after |
| REQ-D-10 | **Instant kill switch:** double-Escape / on-screen Stop halts, releases held keys/buttons, cuts capture+audio; acknowledgement latency measured | P0 (design) | **Partial** — chat stop + approval timeout exist; no OS input release, no measured stop ack |
| REQ-D-11 | **Risky-click Confirm gate:** destructive/risky actions freeze in a Reviewing state until the human physically confirms on the local overlay; MCP calls, synthetic input, and the agent itself cannot approve | P0 (design) | **Partial** — approval cards gate 10 chat tools (delete/publish/spend class); not physical-only, not bound to OS clicks, agent-channel separation unproven |
| REQ-D-12 | **Risk classification policy:** plain-language classes (delete/reset/send/purchase/publish/spend/activate = ask; ordinary = run visibly) with preview of exactly what will be clicked/typed | P0/P1 | **Partial** — ask-tier exists in chat/agent loop; no desktop action classification or click preview |
| REQ-D-13 | **Click-through HUD + annotation:** floating status pill (Active/Paused/Reviewing/Stopped), focus rectangles, circle/box/arrow/label overlays to show what it means; HUD excluded from capture | P1 | **Missing** — in-app activity UI exists; no OS overlay |
| REQ-D-14 | **Stale-coordinate fencing + post-action verification:** actions carry the frame/revision they were computed from; stale clicks are rejected, not landed; OS state checked after acting | P1 | **Partial** — tool-result envelopes + browser scope checks exist; no desktop revision fencing |
| REQ-D-15 | **Session state machine + audit:** Active/Paused/Reviewing/Stopped, explicit resume only, every observe/act/confirm/stop journaled with caller identity (chat/voice/MCP) | P1 | **Partial** — durable runs/tool journal/approval channel exist; no desktop session states |
| REQ-D-16 | **Cross-platform desktop layer:** Windows first (owner's laptop), then macOS/Linux; X11 vs Wayland honesty; OS permissions (screen recording/accessibility) guided in plain language; signed builds before beginners are asked to run it | P1 | **Partial** — Sangam runs on his Windows laptop from code; desktop-app end-state recorded, packaging still off until he says perfect |
| REQ-D-17 | **Doctor + bench:** zero-key `doctor` (display/audio/model readiness) and `bench` (capture/click/stop latency on *this* machine) with JSON output; never quote another machine's numbers as his | P2 | **Partial** — health/diagnostics exist; no desktop readiness/latency bench |
| REQ-D-18 | **Fail-closed when supervision is impossible:** if takeover/HUD cannot work on a platform/session, refuse acting and allow observe/annotate/stop only | P0 (design) | **Missing** — principle not yet encoded anywhere in Sangam |

## 5. Adapt recommendation

**ADAPT (mechanisms, Sangam's own implementation, credit recorded, no DeskDive/Skydive branding in product):**
1. The three-layer safety design — physical takeover (REQ-D-09), instant kill switch (REQ-D-10), physical-only Confirm gate that MCP/synthetic input cannot bypass (REQ-D-11) — plus fail-closed observe-only mode (REQ-D-18). This is the reference's real value and it directly strengthens Sangam's standing approval rules. Design it now (P0 design), implement with the desktop layer.
2. HUD-excluded capture + annotation overlays (REQ-D-01/13), stale-coordinate fencing (REQ-D-14), session states (REQ-D-15), egress table (REQ-D-05), doctor/bench honesty (REQ-D-17).
3. MCP stdio shape for desktop tools (REQ-D-07/08) alongside Sangam's existing HTTP MCP — same gates, caller journaled.

**EVALUATE LATER (do not adopt on current evidence):**
- A small native helper/sidecar for capture+input (Rust is a candidate under Sangam's "another language only for a small proven area" rule; compare against Python/OS-API routes on the owner's actual Windows laptop). DeskDive's code is MIT OR Apache-2.0, so reuse is legally open *after* understanding + audit + attribution — but it is 2 days old, X11-first, unsigned on Windows, and its safety gate is unverified live. No vendoring, no shipped binaries, no curl-pipe-shell install for beginners.
- Local GPU pointer/verification workers: RTX-4090-class, optional, never the weak-laptop path.

**SEQUENCING (unbiased):** desktop clicking must not jump the queue ahead of (a) chat experience priority #1 and (b) agent-does-everything *inside* Sangam (REQ-C: 6/29 surfaces Have). REQ-C already placed OS desktop computer-use at P2; DeskDive raises the *safety design* to P0-design-now, but implementation stays after internal surfaces + desktop-app phase, gated by owner decision. External-desktop control is also where a mistake costs the most (real files, real accounts), so it ships last and most carefully, not first and fastest.

**Credit:** DeskDive by lymvista (https://github.com/lymvista/DeskDive), MIT OR Apache-2.0 — mechanism-level adaptation; add to Sangam's adapted-code/credit register when implementation starts. Reference surfaced via @rammcodes_ Instagram post 2026-12-16. OpenAI Skydive is the comparison target, proprietary — feature-pattern reference only.

## 6. Sources

- Instagram post: https://www.instagram.com/p/DhAxdRRomvV/ (@rammcodes_, 2026-12-16)
- Repo + README (primary): https://github.com/lymvista/DeskDive
- Skydive cross-checks (summaries of OpenAI announcement/help/system card): https://openagents.org/blog/posts/2026-12-15-openai-skydive-explained · https://agent5.news/blog/openai-skydive-explained-voice-control-raw-speed-and-who-gets-it · https://dev.to/ibrahim_moustafa_0b93eaa8/openai-skydive-computer-use-at-streaming-speed-4bmd
- Secondary DeskDive coverage (author numbers repeated, not independent verification): https://www.bytesprint.io/blog/open-source-computer-use-agent · https://www.opensourceprojects.dev/post/deskdive · https://hotrepo.ai/lymvista/DeskDive
- Sangam status: `~/workspace/sangam-requirements/REQ-C-AGENTS-AUDIT.md` §1.2/§3.4/§4 + `browser_agent.py` / `agent_mcp.py` headers (read-only)
