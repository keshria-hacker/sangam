# FIX46-G — reference toolkit 2 (11 UI libraries + animated backgrounds)

Source: Instagram @motresku.kosta, given by Abhishek 2026-12-19
23:17 IST. Same-priority builder toolkit. Phases stopped, no new
features, no push/ZIP. Base `c7de7e72`, branch `fix46-g`, worktree
`~/workspace/sangam-fix46-g`. Verified live by public web search
2026-12-19; only facts returned by search are recorded — counts/
prices are as read in dated reviews, not re-measured. All kits are
React/Tailwind (shadcn-registry) except Design Minis (directory)
and MeltKit (paid desktop app) — Sangam stays Python + vanilla JS,
**no React, no code copied**; mechanism/design only, Sangam tokens.
No kit name/branding inside Sangam UI (pinned by test). Credit:
register row A132 + `THIRD_PARTY_NOTICES.md` §5 FIX46-G row.

**Calm ruling for the whole set:** these kits sell animated
backgrounds, shader heroes, glow, beams, marquees and text
scramble. DESIGN.md law (calm paper, no glow/AI slop, motion
explains never decorates) rejects that layer wholesale — welcome
keeps its chalk soul, chat output stays transparent on the
background. Only quiet state feedback is adapted, reduced-motion
respected, in lazy `surfaces.css` (first-load pin 453,226/455,000 B
gz unchanged).

| # | Kit | Verified | What it is (live evidence) | Licence (as evidenced) | Sangam ruling |
| --- | --- | --- | --- | --- | --- |
| 1 | React Bits | VERIFIED | 220+ animated React components/backgrounds, JS/TS × CSS/Tailwind flavours, shadcn registry; Pro tier paid | **MIT + Commons Clause** (no sell/redistribute components; not OSI open source); some shader material Apache-2.0/MIT upstream | ADAPT pattern only: quiet state feedback. Backgrounds/text effects REJECTED (calm law). Commons Clause = never vendor its code. |
| 2 | Design Minis | VERIFIED | Directory of ~169 single-job designer tools (colour/type/easing/CSS/backgrounds), run by Kosta Motresku (the post's author); few in-house tools | Proprietary-free directory; terms forbid scraping/republishing; exports from in-house tools usable commercially; listed tools keep own terms | RECORD-ONLY: a directory, not a library. Single-job-tool idea already native (Sangam tools). Nothing taken. |
| 3 | Coss UI | VERIFIED | Cal.com design system (ex-Origin UI, FIX46-F #10), Base UI + Tailwind v4, ~56 accessible components | Mixed repo: `apps/ui`+`apps/origin` MIT, rest AGPL-3.0 (newer split `cosscom/ui` reported MIT) — only MIT component side is ever a reference | ADAPT pattern: native-control accent tint in tool surfaces. Nothing copied, mixed licence triggers no obligation. |
| 4 | Motion Primitives | VERIFIED (dup of FIX46-F #7) | Copy-paste animated React components by ibelick | MIT | Already adapted in FIX46-F (press settle). No duplicate work; text shimmer/scramble stays rejected. |
| 5 | Animate UI | VERIFIED | Animated Radix/Base UI/React Aria primitives (tabs/accordion/dialog gain motion), Motion engine | **MIT + Commons Clause** (README/badge sometimes say plain MIT — licence file governs) | ADAPT pattern: accordion open fade + summary hover. Never vendor code (Commons Clause). |
| 6 | Magic UI | VERIFIED | 150+ animated React/Tailwind/Motion components (marquee/bento/globe/beams), shadcn registry; Pro templates paid | MIT (free library); Pro per its own licence, no resale | ADAPT pattern: card focus ring (spotlight → calm ring, no glow). Marquee/globe/beams REJECTED. |
| 7 | Aceternity UI | VERIFIED | 100+ free animated landing components (3D card, beams, parallax hero); All-Access paid | **Own licence, not MIT**: unlimited end products, no resell/redistribute source or templates | RECORD-ONLY: hero/landing showpieces conflict with calm law + no landing page; restrictive licence. Nothing taken. |
| 8 | Cult UI | VERIFIED | shadcn registry, ~154 animated niche components (AI prompt inputs, mockups, kanban); Pro paid | MIT (free registry); Pro restrictive commercial licence | ADAPT pattern: card focus-within ring (with Magic UI). Prompt-input/mockup blocks = existing surfaces/feature work. |
| 9 | SmoothUI | VERIFIED (dup of FIX46-F #8) | Animated React components, Motion/GSAP, shadcn registry | MIT | Already adapted in FIX46-F (input ring). No duplicate work. |
| 10 | Fancy Components | VERIFIED | ~40 playful React micro-interactions/text effects by Daniel Petho, Motion, @fancy registry | MIT | RECORD-ONLY: playful text/cursor/physics effects conflict with calm law; toolkit note for creative tools if phases resume. |
| 11 | MeltKit | VERIFIED | Paid desktop app (Mac/Windows) for looping animated gradient backgrounds, exports video/PNG/HTML/React, local MCP server; by Motresku | Proprietary paid (one-time, ~$9–19 as read); exports licensed for commercial use per listings | RECORD-ONLY/REJECTED for Sangam UI: animated gradient backgrounds are exactly the excess DESIGN.md forbids; paid proprietary tool, nothing taken. Idea noted: still-first fallback + reduced-motion check for any future background work. |

UNVERIFIED: none of the eleven. Re-check licences before any
future code-level reuse (none happened here); Commons-Clause and
own-licence kits (React Bits, Animate UI, Aceternity) must never
have code vendored into Sangam.

## Adaptations (mechanism only, vanilla CSS, Sangam tokens)

All in lazy `mainfiles/frontend/css/surfaces.css`: first-load pin
**453,226 / 455,000 B gz unchanged**.

1. **Accordion fade** (Animate UI pattern): opened `<details>`
   content in tool surfaces fades in, opacity only, `--dur-fast`;
   off under `prefers-reduced-motion`.
2. **Native-control tint** (Coss UI form polish): checkbox/radio/
   range/progress in tool surfaces use marigold `accent-color`
   instead of browser blue.
3. **Card focus ring** (Magic UI / Cult UI spotlight, calmed):
   `.hub-card`/`.wf-template-card` `:focus-within` ring matching
   the existing `.lib-card` treatment — no glow.
4. **Summary hover** (Animate UI accordion header): knowledge-room,
   drawer and tweaks summaries answer hover like other rows.

Merge-fallout repair: base `c7de7e72` first-load had shrunk to
453,226 B gz (FIX46-F pin stale) and a FIX46-C comment named two
kits in frontend CSS (FIX46-F branding pin red on base) — both
fixed here, verified red-on-base before the fix.

## Pins

`tests/test_fix46g_reference_toolkit.py`: accordion fade + reduced
motion, accent tint, card focus ring, summary hover, no kit
branding anywhere in frontend, no animated-background/glow
keyframes in the section, first-load exact pin.
