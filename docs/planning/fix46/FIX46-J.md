# FIX46-J — reference UI libraries Part 2

Phases stopped, no new features, no push/ZIP. Base `c7de7e72`,
branch `fix46-j`, worktree `~/workspace/sangam-fix46-j`.
Source: Instagram @craftwork.design "UI libraries Part 2", given
by Abhishek 2026-12-19 23:22 IST. Same-priority builder toolkit.
Verified live by public web search 2026-12-19; only evidence
returned by search is recorded. All nine are React/Tailwind
(mostly shadcn-registry) or paid design assets — Sangam stays
Python + vanilla JS, **no React rewrite, no code/assets copied**;
mechanism/design patterns only, reimplemented in Sangam tokens.
No kit name/branding inside Sangam UI (pinned by test).
Credit: register row A132 + `THIRD_PARTY_NOTICES.md` §5 FIX46-J
row. (Parallel FIX46-H/I branches may also claim A132 — the
coordinator renumbers on merge if needed.)

| # | Kit | Verified | What it is (live evidence) | Licence (as evidenced) | Sangam ruling |
| --- | --- | --- | --- | --- | --- |
| 1 | Craftwork | VERIFIED | Paid design-asset marketplace (craftwork.design): UI kits/Figma templates/fonts/icons, Pro subscription + per-pack prices, commercial licence with Pro, extended licence to sell products built on assets | **Paid/proprietary** — no open licence; assets licensed per purchase | **DESIGN STUDY ONLY, never copy assets.** No asset, screen, or kit look taken. General lesson only: deliberate spacing rhythm, one primary action — already DESIGN.md law. |
| 2 | React Bits (dup) | VERIFIED | Animated React components/backgrounds (reactbits.dev, DavidHDev/react-bits), free set + paid Pro | **MIT + Commons Clause** (not plain MIT, not OSI): use in products, never sell/redistribute/port the components themselves | RECORD-ONLY: showpiece text/background effects (shimmer, scramble, WebGL) break DESIGN.md motion law; Commons Clause bars porting anyway. Nothing taken. |
| 3 | Dice UI | VERIFIED | Accessible shadcn/ui-extending React components (diceui.com, sadmann7/diceui): sortable, file upload, data grid/table | MIT, no paid tier found | ADAPT pattern: file-chip remove keeps a visible keyboard ring; upload/drop states already native (composer drag outline). Sortable/grid = feature work, not now. |
| 4 | Kokonut UI | VERIFIED | 100+ React components for AI chat/agents (kokonutui.com, kokonut-labs/kokonutui): tool calls folding to one line, tool approval, model selector, context meter, inline citations, diff review, voice; separate paid Pro | Free library MIT; **Pro is a paid commercial licence** (no resale/open-source use) — Pro not used | ADAPT patterns (the heart of this batch): approval on the background, tabular context/usage numbers, full-reading suggestion chips, wrapping citation titles. Sangam's tool/thinking/citation surfaces already exist; this quiets them. |
| 5 | coss ui (dup) | VERIFIED | Cal.com design system, successor to Origin UI (coss.com/ui, cosscom/coss), Base UI + Tailwind, incl. Chat UI components | **Mixed**: component dirs (`apps/ui`, `apps/origin`) MIT per LICENSING.md; rest of repo AGPL-3.0 | Already credited via FIX46-F (Origin UI inputs). No new taking; AGPL side never a reference. Chat-UI existence noted for future surface work. |
| 6 | Base UI | VERIFIED | Unstyled accessible React primitives (base-ui.com, mui/base-ui, creators of Radix/Floating UI/Material UI): menu/dialog/combobox/toast/toolbar, state data-attributes | MIT, no paid tier | ADAPT pattern: state discipline in vanilla CSS — visible focus ring on tool summary, disabled chip state, open-state quieting. No library, no React. |
| 7 | Tailark (dup) | VERIFIED | Marketing/landing blocks for Next.js (tailark.com) — as recorded in FIX46-F | Free kits MIT; Quartz Pro paid | RECORD-ONLY (unchanged): no landing page; welcome is the chalk soul. |
| 8 | Motion Primitives (dup) | VERIFIED | Copy-paste animated React components (motion-primitives.com, ibelick) — as recorded in FIX46-F | MIT | Already adapted in FIX46-F (press settle). This batch extends it: streaming cursor still under reduced motion. Text shimmer/scramble still rejected. |
| 9 | Skiper UI | VERIFIED | 106 animated shadcn components (skiper-ui.com), recreations of known interactions; 37 free, rest Premium | **Murky/conditional**: free = use/modify with **attribution required**; Premium $129 one-time (Exclusive $549); site terms/FAQ disagree with registry metadata | **INSPIRATION ONLY, nothing copied** (attribution-in-product + murky terms). Smooth-caret idea realised natively: accent caret + selection in composer/reply. Premium never used. |

UNVERIFIED: none of the nine. Exact counts/prices are as read in
dated reviews/search evidence, not re-measured; licences are as
evidenced there — re-check before any future code-level reuse
(none happened here). Paid tiers (Craftwork Pro, Kokonut Pro,
React Bits Pro, Tailark Quartz, Skiper Premium) were not bought
or used.

## Adaptations (mechanism only, vanilla CSS, Sangam tokens)

All in lazy `mainfiles/frontend/css/surfaces.css` (media=print →
all on boot): first load untouched, pin stays as FIX46-F left it.

1. **Tool approval transparent** (Kokonut approval pattern +
   owner's transparent-output order): `.approval-strip` loses its
   filled `bg-secondary` box, sits on the background with its
   existing hairline — same family as the reply/Thinking/tool
   lines FIX42 de-boxed.
2. **Context numbers calm** (Kokonut context-meter pattern):
   composer usage, token counter, thinking elapsed, citation
   badge use tabular figures — digits stop jittering width while
   streaming/counting.
3. **Suggestions read in full** (Kokonut AI-chat pattern; owner:
   "suggestions confuse him"): follow-up chips wrap
   (`max-width:min(420px,85vw)`) instead of truncating to an
   ellipsis in the scroll row; press settle + honest disabled
   state (Base UI state discipline).
4. **Citations wrap on phones** (Kokonut inline-citation
   pattern): citation titles wrap instead of one-line ellipsis
   under 640px.
5. **Keyboard states** (Base UI / Dice UI): tool-call summary
   and file-chip remove get a visible focus ring.
6. **Caret/selection** (Skiper smooth-caret idea, native only):
   composer caret and text selection carry the marigold accent.
7. **Reduced motion** (Motion Primitives discipline): streaming
   cursor stops blinking, chip press/transition off.

Record-only with reasons: Craftwork (paid assets, study only),
React Bits (Commons Clause + showpiece motion), coss ui (dup,
already credited; AGPL side excluded), Tailark (dup, no landing
page), Skiper premium (paid + murky terms). Sortable/data-grid/
diff-review/checkout components = feature work for when phases
resume, not smuggled into a fix round.

## Pins

`tests/test_fix46j_reference_ui2.py` (7): brace balance,
transparent approval + tabular numbers, full-reading chips,
keyboard/caret states, phone citation wrap, reduced-motion
cursor, no kit branding anywhere in frontend.
