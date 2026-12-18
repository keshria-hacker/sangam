# FIX13-UIAUTO — automation/workflow placement + premium pass

Branch `fix13-uiauto` from `d51b414f`. No new features, no push,
AI automations still never auto-activate (AI draft + templates open
paused, pinned by test). Paper/chalk identity kept; no reference
branding copied.

## Reference standard studied (measured specs, applied in Sangam tokens)

Canvas builders (n8n-class) and calm AI apps (Claude/ChatGPT-class)
share a placement grammar, rebuilt here in Sangam's paper tokens:

- Palette is a left rail (~300px), sticky, its own scroll; the work
  column owns the rest. Toolbar sits directly above the canvas:
  view/zoom left as one segmented group with a visible % level,
  Run/Save anchored top-right, Save the one primary.
- One control height per surface (40px desktop, 44px touch), 8px
  gaps, radius 10 (nodes) / 12 (panels, cards), hairline borders,
  one soft shadow level, 120ms state transitions, reduced-motion
  respected. Type: 17px surface title, 14px row title, 13px node
  name, 12px meta — hierarchy by size/weight, not decoration.
- Cards contain their actions: actions wrap inside the card,
  delete separated at the end; a card never sizes by its longest
  unbreakable row.
- Forms show only the fields the chosen kind/target uses; first
  field focused; typed words survive every re-render; focus is
  restored to the same control after a reload.
- Keyboard canvas journey: Tab to a step (visible 2px focus ring),
  arrows move (Shift = bigger step), Enter selects, Escape cancels
  connecting, port exposes aria-pressed, hit area 32px (44px touch)
  around the 14px dot.

## Before → after (probe_fix13_uiauto, real backend + Chromium,
## seeded workflows/automations/triggers/integrations)

| Measure | Before | After |
|---|---|---|
| Canvas position 768px | palette 1040px tall, canvas y2862, Save y2758 | canvas y1135, Save y1043 in toolbar above it |
| Canvas position 390px | palette 1484px, canvas y3599 | canvas y1708 (work column first), palette after editor |
| Desktop 1280px | palette full-width wall above canvas | rail x304 w300 sticky, canvas x616 w630, Save x1124 top-right of toolbar |
| Automation card actions | overflow card by 92–144px; delete outside card; 439px card on 390px phone | overflow 0 at 1280/768/390/320; card ≤ viewport |
| List-view canvas 390px | 415px wide (longest step name) | 342px, names wrap |
| Editor label 390px | 389px (longest select option) | shrinks to column |
| Typed AI/group/playground words + zoom | all wiped, focus to body | kept, focus stays on zoom |
| Node keyboard | arrows dead, Escape dead, no focus outline, port no state | arrows move 10/40px, Escape cancels, 2px ring, aria-pressed |
| Duplicate names | Run/Canvas/Activity/… ×3, Delete edge ×5 | every control named for its workflow/wire (dup=[]) |
| Check/trigger forms | URL+file+count together; cron+automation+task together; no focus | only relevant fields; first field focused |
| Describe box Enter | nothing | drafts (honest no-model error in probe) |
| Delete step | one click, no confirm | confirm dialog, History note |

Probe: 13/14 checks in the full run (the one failure was the probe
measuring before the canvas finished loading; fixed to wait for the
Save button), then 11/12 at 1280+390 with the remaining check being
the no-model draft error — Enter provably fired. Page overflow 0 at
all four widths before and after.

## Defect groups fixed (10)

1. Canvas buried under palette; Save mid-stack → rail + toolbar grid.
2. Automation/trigger/integration cards overflowed by their actions.
3. Canvas re-render wiped typed words and focus.
4. Node keyboard journey missing (arrows/Escape/focus ring/port state).
5. Duplicate accessible names across workflow rows and wire deletes.
6. Irrelevant form fields shown together (check + trigger forms);
   trigger/integration forms never focused.
7. Card reload dropped focus to body (toggle/run/test/delete).
8. Narrow intrinsic-width overflow (list view, editor selects).
9. Describe/AI/group Enter keys dead; zoom had no level or end state.
10. Delete step one-click permanent; icon deletes missing titles;
    ellipsised badges had no title; attempts squeezed in a row.

## Honest remaining

- Palette items are still individual Tab stops (grouped/collapsed,
  search jumps to first match); a roving palette is a bigger change.
- Canvas nodes are individual Tab stops with nested port buttons —
  deliberate (each step reachable), but long flows are many stops.
- Switch inputs measure 18px (the switch track + 44px coarse hit
  area carry the target; desktop visual size unchanged).
- "Show details" prose toggles measure 32px tall (shared chrome,
  outside this surface's files).
- Real phone / screen reader / owner's laptop retest still the proof.
