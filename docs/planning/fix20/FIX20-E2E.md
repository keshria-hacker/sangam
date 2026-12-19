# FIX20-E2E — customer E2E + accessibility/usability round 20

Round 20 worker. Phases stopped, no new features, no push/ZIP.
Base `1ef1161f`. Branch `fix20-e2e`, worktree
`~/workspace/sangam-fix20-e2e`.

Sources: `docs/planning/EPICS.md` (19 epics / 90 stories / 761
points) + `docs/planning/requirements/REQ-A..L`; 729 Implemented /
4 Partial / 0 Not (SG-0095, SG-0184, SG-0189, SG-0676 stay Partial
honestly). Assigned: end-to-end customer journeys
(welcome→account→login→chat, agent/documents/automation/media/
voice/settings/mobile states) with an accessibility lens — AA
contrast, 44px targets, focus, keyboard, SR labels, reduced
motion. Fresh angles vs round 19 (draft/undo/email/settings-blob):
computed contrast of every visible text node, accessible names of
every visible control across 10 surfaces, focus-indicator strength
while tabbing, Escape/focus-return on More/palette/model menu,
palette focus trap, skip link, sidebar-resize keyboard, 640px
(200% zoom) / RTL / 150% font-scale reflow, reduced-motion
emulation, wrong-password error association.

Probe: `tests/e2e/probe_fix20_e2e.py` — real backend + Chromium,
fresh no-model account. Audit JS computes WCAG contrast from
computed styles (incl. `color(srgb …)` layers and occlusion, so
the sidebar behind the welcome overlay is not miscounted),
accessible names, and halo-aware target sizes (the Format pill's
44px `::after` hit area counts). Runs: 13/24 → 25/27 → 29/35 →
33/41 → 37/41 → 39/41 → final **41/41 checks passed** (exit 0).
Regression pins `tests/test_fix20_e2e.py` (4) + palette/auth/a11y
neighbours: **108 passed, 2 failed** — both failures
(`test_p6b_accessibility.py::test_dimmed_text_not_below_contrast`,
`::test_graph_node_hit_area_and_focus_stroke`) reproduce on the
unmodified base `1ef1161f` (verified by stash), pre-existing, not
round-20 regressions. Isolated scratch
`/dev/shm/sangam-fix20-e2e`.

## Journey table

| Journey | Customer requirement | Result |
|---|---|---|
| J01 cold start | Healthy, no Traceback | PASS |
| J02/J02b welcome | lang/title/landmarks/img-alt; controls named; text AA | PASS |
| J03 auth form | Labels + autocomplete; named; AA | PASS |
| J04 account→composer | Create account lands in composer, no page errors | PASS |
| J05–J07 main desktop | Every visible control SR-named; text AA; landmarks + aria-live | PASS |
| J08 keyboard | Tab reaches controls; every focus indicator strong | PASS after fix 1 |
| J09 More panel | Named+AA open; Escape closes; focus returns to trigger | PASS |
| J09b palette Ctrl+P | Opens + focuses search early after login; Escape closes | PASS after fix 2 |
| J10 no-model chat | Plain connect message; prompt retained | PASS |
| J11 surfaces ×10 | documents/automations/media/voice/agents/email/calendar/workflows/design/image named+AA, no overflow | PASS after fix 3 |
| J12 dark/oled | Named+AA in both dark themes | PASS |
| J12b profile dialog | Named+AA; Escape closes | PASS |
| J12c model menu | Named+AA; Escape closes; focus returns | PASS |
| J12d settings | Named+AA, no overflow | PASS |
| J12e skip link | Focus lands on showing pane's main content | PASS |
| J12f sidebar resize | Arrow keys resize; aria-valuenow updates | PASS |
| J12g palette trap | Tab cycles inside dialog only | PASS |
| J12h–j reflow | 640px zoom / RTL / 150% font: no overflow, composer usable | PASS |
| J13 reduced motion | Emulated: no long animation/transition | PASS |
| J14–J16 mobile | 390 named+AA+no overflow; targets ≥44px (halo-aware); 320px reflow | PASS |
| J17 wrong password | Plain "Invalid username or password", aria-invalid + describedby, focus in field | PASS |
| J18/J19 login+reload | Correct login after error; reload keeps session | PASS |
| J20 logs | No Traceback | PASS |

## Defects found and FIXED

1. **Search-chats keyboard focus nearly invisible** (J08): the
   sidebar search row's `:focus-within` ring was an accent border
   plus a 0.1-alpha halo, far fainter than every sibling search
   row's FIX18 inset ring (model/palette/tab-picker/skills). A
   keyboard user tabbing into Search chats could not see where
   they were. Fix: same inset `0 0 0 2px var(--focus-ring)` ring;
   colour only, no geometry change, mobile untouched. Pin:
   `test_sidebar_search_focus_ring_matches_sibling_search_rows`.
2. **Ctrl+P vanished early after login** (J09b): the palette
   chunk is lazy-loaded; a Ctrl+P pressed before it arrived had
   no listener and did nothing (measured repeatedly: never opened
   from the composer More button early in the session, opened
   fine minutes later; `initPalette` already guarded the
   flags-fetch gap, not the import gap). Fix: a tiny stub in
   `app.js` catches open-palette/search-content presses until the
   chunk is ready, loads it and opens; `initPalette` is now
   idempotent so stub + eager import cannot double-register
   (which would toggle open-then-closed). No first-load bytes
   added beyond the stub; speed/mobile protected. Pin:
   `test_palette_shortcut_survives_lazy_chunk_load`.
3. **Design-guide file input name** (J11): the sr-only
   `#dsGuideFile` input relied on its wrapping label alone; it
   now carries an explicit `aria-label="Pick a design guide
   file"`. Pin: `test_design_guide_file_input_has_explicit_name`.

Probe-side corrections (not product defects): `color(srgb …)`
backgrounds parsed at 0–255 scale (sidebar falsely 1.08:1);
occluded elements behind the welcome overlay counted; Format
pill's 44px halo not counted as target size; accessible names
from `textContent`/label text (innerText is empty for
not-yet-rendered subtrees); palette is Ctrl+P, not Ctrl+K; skip
link correctly targets the showing pane.

## Honest remaining

- The 4 Partials stay Partial (SG-0095, SG-0184, SG-0189,
  SG-0676). Wake word not shipped/faked.
- 2 pre-existing `test_p6b_accessibility.py` failures at base
  (dimmed-text contrast, graph-node hit area) — untouched here,
  flagged for the seam/content worker.
- Real mini-model streaming/Thinking, agent create+undo, office
  exports, automation draft-first and email gates were covered
  in round 19 (17/17) and not re-run; this round's chat leg is
  the no-model plain state. Image/audio generation with a real
  engine, live providers, real mailbox and full QR lifecycle
  remain unexercised (no-engine honesty verified in prior
  rounds).
- Desktop composer remains two-row/busier than ChatGPT's single
  row; cold local first reply seconds-scale. No zero-defect
  claim; his laptop/phone retest after a push he instructs is
  the real proof.
- No push made, no merge.
