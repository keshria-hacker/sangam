# SWARM-F — measured premium design / customization (2026-12-20)

Base `7e9753a6`, branch `swarm-f-design`. Reference: FIX13
REFERENCE-SPECS (one grid, quiet boundary, calm states) + DESIGN.md
(paper/chalk, AA measured). No redesign, no new controls.

## Measured before (headless Chromium, static frontend)
Widths 320/360/390/768/1024/1280/1920: no horizontal overflow,
no <24px targets, no <11px visible text, sidebar drawer inert
when closed. CLS 0.014–0.030; 0.14 at 1920 (font/surface settle
behind auth overlay; composer reserve already exists ≤640px).
Customization extremes (320px + 1.5× UI scale + roomy + wider
letter-spacing + round corners; 1024px chat column 1600px;
768px sidebar 420px; 1280px 1.5× roomy): one overflow —
welcome language select 11px past viewport.
Contrast audit: primary 12.2–17.1:1, secondary ≥5.4:1, accents
AA both themes; gaps below.

## Fixed (style.css tokens/geometry only)
1. OLED true-black completion: hover/active/input/bubble/glass/
   borders were warm-brown dark steps (#302B23/#353027/#2A2620/
   #363026) on pure black, disabled text 2.74:1. Neutral steps
   (#141414/#1f1f1f/#0a0a0a/#1a1a1a), disabled #948B7A
   (≥4.2:1 on lightest OLED ground), border-control #9a9a9a.
2. High-contrast completion: inherited dark glass/composer/code
   grounds + semantic colours 4.6–5.7:1 on hover/active. Neutral
   grounds, semantic ≥7.4:1 on --bg-active, ring shadows instead
   of soft dark shadows, visible scrollbar token.
3. prefers-contrast:more: hairlines were full ink (wireframe)
   while field boundaries were not strengthened. Soft = 65% ink,
   --border-control = full ink.
4. Disabled text lift: light #827A6D→#756C5E (3.21→3.91:1 on
   active), dark #787267→#847B6C (2.74→3.14:1); hierarchy kept
   (still quieter than secondary, still <4.5:1 on base).
5. Welcome language select `min-width:0` — rendered overflow
   1→0 at 320px extreme customization.
6. `text-size-adjust:100%` (iOS landscape auto-inflation).

## Proof
- `tests/test_swarm_f_design.py` 6 pins (contrast computed from
  tokens, neutrality, geometry).
- Isolated run: new + ui-polish + design-tokens + theme
  derivation + saved themes + first-load = 70 passed, 7 failed;
  the same 7 fail on clean base (stale pins, verified by stash).
- First-load 454,818/455,000 B gz (was 454,413; comments trimmed
  to stay under pin, budget not raised).
- Rendered re-probe: extremes all overN=0, composer unchanged
  (390px: 378×134, controls 78px settled).

Not claimed: Windows GUI, owner retest, CLS at 1920 fixed
(measured, left — font/surface settle behind auth; reserve
exists where it matters on phones).
