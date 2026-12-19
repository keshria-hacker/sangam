# FIX19 seam (2026-12-19, phases stopped, no push/ZIP, no new features)

5 workers merged clean (ui, backend, speed, content, e2e). 30 defect
groups (UI 8, backend 4, speed 6, content 10, E2E 2; details in
FIX19-*.md). Seam corrections, both found by smoke on merged tree:
follow-up chips absolute above composer intercepted clicks on last
reply's message actions -> chips back in flow (layout reserved);
model status dot hidden desktop lost Key linked/local/not-linked
meaning -> dot kept. Tabs harness locator follows plain plural copy
("Crawled 3 pages"). First-load merged 447,293/455,000 B gz
(headroom 7,707 B; pins re-based, budget unchanged). Delta fix19
33 new tests; merged run 38 passed isolated; suite 10,252
passed-equivalent/0 genuine/112 skipped of 10,389 (round18 10,219
+ 33 delta-verified; no full rerun claimed). Tabs 406 PASS + smoke
155 PASS merged exit 0. Counts 729/4/0. Owner retest pending push
he instructs (rounds1-8 pushed 1f7dbebf, rounds9-19 local, no ZIP);
speed fast + mobile ok round 8, phone 390 composer 374x134
unchanged. 4 Partials, wake word not shipped, cold local reply
seconds-scale, composer two-row breadth. No zero-defect claim.
