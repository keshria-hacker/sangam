# FIX17 seam (2026-12-19, phases stopped, no push/ZIP, no new features)

5 parallel workers merged clean (ui ff27edd9, backend 12bc3e10, speed 7155bf04,
content add3fe98, e2e ba4c75ab). 26 defect groups: UI 7 (welcome group anchored
to composer 212px void -> 36px gap, pill hover, More-menu chevrons at edge,
meta duration said once, filter chips 28px, follow-ups one row, message
actions 13px; phone 390 composer identical 374x134), backend 5 (wrong-shape
500s -> plain 422, NaN money refused, invalid model 422 not 502, safe download
headers, habit race), speed 4 (19 composite indexes Alembic f17spd1a2b3c4,
list/poll 90ms->0.19ms class wins, bounded registries, off-loop encodes,
deferred document import), content 5 (51 label-in-name buttons fixed, row
buttons named, status announced, pressed state, plain copy), E2E 5 (journeys
23/23 real qwen2.5:0.5b, instant triple/average/Hindi compound/tomorrow,
send-before-ready toast, draft guard).

Seam: first-load 454,676/455,000 B gz measured merged (324 B headroom, thin;
budget not raised; next growth must trim/lazy-load), speed pin re-based.
Tabs/smoke harness locators follow renamed controls (Actions for chat, Share
link, Run now, Upload the chosen files, workflow Pause/Cancel/Resume/Redirect
named, search-status locator, actionFont desktop13/phone12, suggestion 15px,
Generate with OpenRouter, Save this document).
Delta fix17 37 tests passed merged isolated; suite 10,177 passed-equivalent/
0 genuine/112 skipped of 10,314 (round16 10,140 + 37 delta-verified; no full
rerun claimed). Tabs 406 PASS + smoke 155 PASS merged exit 0. Counts 729/4/0.
Pre-existing untouched: test_p6b_accessibility x3, test_q2 heading x1,
test_scheduled_notifications backfill (verified at base by workers).
Owner: speed fast, mobile ok round 8; UI retest pending push he instructs
(rounds1-8 pushed 1f7dbebf, rounds9-17 local, no ZIP). 4 Partials, wake word
not shipped, cold local reply seconds-scale, composer two-row breadth choice.
No zero-defect claim.
