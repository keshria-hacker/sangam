# Open-source design apps — reference verification (FIX46-H)

Source: Instagram @motresku.kosta, given by Abhishek 2026-12-19
23:20 IST. Same-priority builder toolkit. Verified live by public
web search 2026-12-19; only evidence returned by search is recorded.
Sangam stays Python + vanilla JS; **no code copied from any of them**,
mechanism/design patterns only, reimplemented in Sangam tokens.
No app name/branding inside Sangam UI (pinned by test). Copyleft
(MPL/GPL/AGPL) = mechanism only, never code. MeltKit is a duplicate
of an earlier reference and, on verification, is **not open source**.

| # | App | Verified | What it is (live evidence) | Licence (as evidenced) | Sangam ruling |
| --- | --- | --- | --- | --- | --- |
| 1 | OpenPencil | VERIFIED | AI-native design editor opening/saving `.fig`/`.pen`, local-first, CLI/MCP agent driving (open-pencil/open-pencil) | MIT editor/engine/CLI; Apache-2.0 Cloud server | ADAPT pattern: agent-editable canvas with view-only guides (poster grid). `.fig` import = new feature, not in a fix round. |
| 2 | Penpot | VERIFIED | Design/prototype platform on open standards (SVG/CSS/HTML/JSON), self-hostable, design tokens, MCP (penpot/penpot) | **MPL-2.0 (weak copyleft — mechanism only)**; paid Enterprise tier | ADAPT pattern: open-format export honesty (design download note). Already native: token export CSS/JSON/guide. No code. |
| 3 | Open Design | VERIFIED | Prompt→design workspace: coding agent + skills + portable DESIGN.md, local-first BYOK, artifact preview/iterate (nexu-io/open-design) | Apache-2.0 | Already native: Design tab prompt→preview→refine, draft preserved, stale-preview labelled, own design guide. ADAPT: export honesty note. No daemon/agent-CLI spawning added. |
| 4 | Graphite | VERIFIED | Procedural vector+raster editor, nondestructive node graph, alpha (GraphiteEditor/Graphite) | MIT OR Apache-2.0 dual (branding assets separate, not used) | ADAPT pattern: nondestructive view guides over the canvas (poster grid). Node-graph editor = feature work, record-only. |
| 5 | Krita | VERIFIED | Digital painting, brush engines, non-destructive layers/masks (KDE) | **GPL-3.0 (copyleft — mechanism only)**; artwork created is the user's | ADAPT pattern: transparency checkerboard (gallery). Brush engine = feature work, record-only. No code. |
| 6 | Excalidraw | VERIFIED | Hand-drawn-style infinite whiteboard, PNG/SVG/JSON export (excalidraw/excalidraw) | MIT; Excalidraw+ paid hosted tier | ADAPT pattern: canvas grid guide + snap (snap already native in poster). Whiteboard surface = feature work, record-only. |
| 7 | Pixelorama | VERIFIED | Pixel-art editor/animator, sprites/tiles, Godot/GDScript (Orama-Interactive/Pixelorama) | MIT | ADAPT pattern: transparency checkerboard so clear pixels read as clear. Pixel-art look already native in image ops. Sprite editor = feature work. |
| 8 | Pika | VERIFIED | macOS colour picker, foreground/background pair, WCAG + APCA contrast verdicts (superhighfives/pika) | MIT (paid Mac App Store build is a support copy) | ADAPT pattern: plain readability verdict where colour is chosen — poster word colour vs page colour. Everyday colour tool already had the verdict; poster did not. |
| 9 | Upscayl | VERIFIED | Local AI image upscaler, Real-ESRGAN/Vulkan, "guessing what details could be" (upscayl/upscayl) | **AGPL-3.0 (copyleft — mechanism only)**; some bundled models non-commercial; paid Cloud separate | ADAPT pattern: upscale honesty — plain "Make bigger" naming + which path ran. No model/engine vendored (GPU/Vulkan + AGPL + model licences). |
| 10 | MeltKit (duplicate) | VERIFIED — **not open source** | Paid desktop app for animated gradient backgrounds, exports video/stills/HTML/React, local MCP | Proprietary paid licence ($9 launch / $19 one-time as evidenced); no open-source licence found | RECORD-ONLY: duplicate reference, paid/proprietary, and animated gradients contradict DESIGN.md (no gradients/glow). Nothing adapted. |

UNVERIFIED: none — all ten resolved live, including MeltKit's
correction from "open-source" to paid proprietary. Star counts,
prices and versions in search evidence are dated snapshots, not
re-measured; licences are as evidenced — re-check before any future
code-level reuse (none happened here).
