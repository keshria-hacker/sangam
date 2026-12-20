# Swarm H — docs / handover / structure (2026-12-20 late)

Branch `swarm-h-docs`, worktree `~/workspace/sangam-swarm-h`, base
`7e9753a6` (Phase 51 hang fix; batches 1–23 merged before it,
2,847 commits). Owner deadline **2026-12-21 18:00 IST, no ZIP
right now** — no ZIP built, no push, branch commit only.
`RESUME.md`/`CHANGELOG.md` untouched (coordinator seam; both
already current to the hang fix at base).

## What was stale, what changed

Docs were current to batch 22 (`1731978d`, "batch 22 running").
Brought current to batch 23 + hang fix + new deadline:

- `README.md` — current state: batches 1–23, hang fix `7e9753a6`
  (owner Windows white-screen photo; Windows retest pending, not
  claimed fixed from Linux), deadline/no-ZIP line.
- `docs/README.md` — same one-line state; added the missing
  `planning/requirements/README.md` map row.
- `docs/planning/HANDOVER.md` — header/base/commits, §2 batch
  22 + 23 evidence (frozen fresh-`SangamData`, tabs 368,
  journeys 37/37, e2e 14/14, snake 0.5b variance honest, seam pin
  454,413/455,000), hang-fix summary, deadline superseding the
  23:00–24:00 ZIP plan, §5 tracked count 3,457 at `7e9753a6`
  with exclusion simulation re-run, §6 worktree example, §12
  next steps (deadline first, ZIP only near deadline after proof).
- `docs/planning/ALL_GIVEN_LINKS.md` — re-verified header: 122
  rows sequential #1–#122 by script, #117–#122 name-only, no new
  link in batches 19–23/hang fix, count stays 122.
- `docs/planning/requirements/README.md` — heading corrected:
  122 given total (REQ-A…REQ-L cover 116; #117–#122 UI references
  in `ALL_GIVEN_LINKS.md`, adapted fix round 46). Previously read
  as if 116 were the total.
- `docs/planning/PHASE51-PLAN.md` — status block current to
  batch 23 + hang fix + deadline; older ZIP plan kept as history,
  marked superseded.

## Structure audit (measured at base, nothing deleted)

- 3,457 git-tracked files: tests 1,448, mainfiles 1,177, docs
  725, scripts 41, integration-program 19, desktop 17, .github 3,
  root files 27. Root layout is the documented one (README /
  ARCHITECTURE / CHANGELOG / DESIGN / SECURITY / credits /
  launchers / Docker); no stray tracked junk.
- Tracked-junk scan (`__pycache__`, caches, `node_modules`,
  `test-results`, venvs, `dist`/`build`, `*.pyc/log/tmp/zip`):
  **zero hits**. Empty tracked files are only the intentional
  `mainfiles/uploads/.gitkeep` + two `tests/__init__.py`.
- ZIP exclusion simulation (HANDOVER §5 patterns, case-insensitive,
  against `git ls-files` at `7e9753a6`): hits are exactly the two
  named exceptions — `.env.example`, `mainfiles/uploads/.gitkeep`.
  Simulation only; **no ZIP built** (owner instruction).
- Nothing deleted: no verified junk found in the tracked tree;
  history records (`docs/planning/`, `integration-program/`)
  preserved per standing rule. Largest tracked files are the
  RESUME/CODEX records and vendored `mermaid.min.js` — all
  intentional.

## Verification

- `FEATURE_TRACEABILITY.json` counted by script: 729 Implemented /
  4 Partially implemented (SG-0095, SG-0184, SG-0189, SG-0676) /
  0 Not implemented of 733 — docs match.
- Relative-link check over README, docs/README, HANDOVER,
  ALL_GIVEN_LINKS, PHASE51-PLAN, requirements/README,
  desktop/README, scripts/README: 0 broken.
- `tests/test_swarm_h_docs.py` pins: no stale "batch 22 running" /
  `1731978d` current-state claims in the updated docs, deadline +
  hang-fix + 122 + 729/4/0 present, ALL_GIVEN_LINKS rows exactly
  #1–#122 sequential, key relative links resolve.

## Honest residuals

- Windows hang-fix retest, installer/Search, GUI/taskbar: owner
  proof on real Windows, unproven here.
- Snake on 0.5b: variance (batch 23 H record), not always complete.
- 4 Partials stay Partial; wake word not shipped; no
  perfect/zero-defect claim. Live providers/phone/mic retest pending.
- ARCHITECTURE.md / CODEX_PROGRESS.md not rewritten this batch
  (coordinator seam records; ARCHITECTURE §13.2 route count
  1,354 already matches README/HANDOVER).

## 122-links audit (owner reminder, same day)

Re-audited against HANDOVER §11: 122 rows sequential, 116 URLs /
115 unique (orca #6 = #101 the only repeated URL, counted once),
#117–#122 name-only, duplicates section complete (PersonalJarvis
= Dodaios A74, orca A47, photo repeats, Diagram Design re-send,
#117–#122 internal repeats), credits register A1–A136 (134 rows,
A9/A10 never assigned — now stated in ALL_GIVEN_LINKS + HANDOVER),
A131–A136 with NOTICES §5 FIX46-F…K rows. Frontend branding grep
(distinctive given names, vendor excluded): no user-visible
branding; "Voice" tab / generic "Voice Studio" heading only,
remaining mentions are code-comment provenance. HANDOVER §11 now
records this audit so the next agent does not re-derive it.
