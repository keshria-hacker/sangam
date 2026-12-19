# Design Skills Part 08 — reference verification (FIX46-F)

Source: Instagram @thebotfather.ai, given by Abhishek 2026-12-19
23:05 IST. Same-priority builder toolkit. Verified live by public
web search 2026-12-19; only URLs returned by search are recorded.
All ten kits are React/Tailwind (mostly shadcn-registry) — Sangam
stays Python + vanilla JS, **no React rewrite, no code copied**;
mechanism/design patterns only, reimplemented in Sangam tokens.
No kit name/branding inside Sangam UI (pinned by test).

| # | Kit | Verified | What it is (live evidence) | Licence (as evidenced) | Sangam ruling |
| --- | --- | --- | --- | --- | --- |
| 1 | mapcn.dev maps | VERIFIED | React map components on MapLibre GL, shadcn-style copy-in, markers/popups/routes/clusters, free CARTO basemap default (dev.to write-up; registry skill mirrors) | MIT (repo AnmolSaini16/mapcn); **CARTO tiles separate terms — enterprise licence for commercial use** | RECORD-ONLY: Sangam has no map surface; adding one = new feature (phases stopped) + tile terms. Pattern noted: composable marker/popup, attribution always kept. |
| 2 | EvilCharts | VERIFIED | Animated chart components, Recharts + ECharts variants, one config object (label/light+dark colour per series), tooltip/legend/brush; evilcharts.com/docs live | MIT (multiple reviews of repo legions-developer/evilcharts) | ADAPT pattern: quiet designed bars, tabular counts, settle transition (analytics). No glow/gradient fills — DESIGN.md no-glow law. |
| 3 | Kibo UI | VERIFIED | shadcn companion registry, 41 components/28 blocks (Gantt, Kanban, colour picker, code block, status/pill/avatar-stack), kibo-ui.com | MIT (shadcnblocks/kibo) | RECORD-ONLY this round: Sangam already has kanban/calendar/code surfaces; status-pill pattern already native. Toolkit for future surface work. |
| 4 | React Flow | VERIFIED | Node-based editor library (@xyflow/react), MIT, attribution in free tier, Pro removes it | MIT | ADAPT pattern: selected node lifts (shadow), pressed settles. Sangam's own canvas stays; no library, no attribution owed (nothing copied). |
| 5 | ReUI | VERIFIED | shadcn registry, data grid (TanStack Table/Virtual: sort/filter/pin/resize/virtual rows), MCP server for agents | Free components MIT; Pro/Ultimate paid one-time (pricing read in reviews) | ADAPT pattern: sticky grid header + quiet row hover (analytics table). Full grid/virtualisation = feature work, not now. MCP idea already native in Sangam. |
| 6 | Tremor | VERIFIED | Dashboard components (KPI cards, bar list, tracker, spark charts), tremor.so; Vercel-acquired Jan 2025, maintenance mode | Components Apache-2.0; blocks/templates MIT | ADAPT pattern: bar-list with aligned tabular numbers (analytics). |
| 7 | Motion Primitives | VERIFIED | Copy-paste animated React components (text/number effects, morphing dialog/popover), motion-primitives.com, by ibelick | MIT | ADAPT pattern: one-pixel press settle, short calm transitions, reduced-motion off. Text shimmer/scramble rejected — DESIGN.md motion explains, never decorates. |
| 8 | SmoothUI | VERIFIED | Animated React components (183 listed), Motion/GSAP, shadcn registry, smoothui.dev | MIT (educlopez/smoothui) | ADAPT pattern: input focus ring state. Note: only ~half its components handle reduced motion — Sangam's adaptation does. |
| 9 | Tailark | VERIFIED | Marketing/landing blocks for Next.js (hero/features/pricing/FAQ…), tailark.com | Free kits (Mist/Dusk/Veil) MIT; Quartz Pro paid one-time | RECORD-ONLY: Sangam is a personal app, welcome is the chalk soul — no landing/marketing sections. Paid tier not used. |
| 10 | Origin UI inputs | VERIFIED | Input-heavy shadcn-style registry (input variants, tags, character limit, password strength); acquired by Cal.com, now coss ui, legacy collection kept | Legacy Origin components MIT; **repo is mixed-licence (rest AGPL-3.0)** — only the MIT component side is ever a reference | ADAPT pattern: focus + invalid input rings, disabled state. Nothing copied, so mixed licence triggers no obligation. |

UNVERIFIED: none of the ten. Exact component counts/prices above
are as read in dated reviews, not re-measured; licences are as
evidenced by repo/review records — re-check before any future
code-level reuse (none happened here).
