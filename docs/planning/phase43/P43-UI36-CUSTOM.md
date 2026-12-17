# P43-UI36-CUSTOM — UI round 36 (Analytics/Presets) + customization

Branch `p43-ui` from `155e4657` (Phase 42 COMPLETE). Counts unchanged
**729/4/0**; language held; flagged untouched; no push/packaging.
Root `DESIGN.md` followed. Laws kept exact: 43px see-through tab
strip (probe-measured), compact composer (<150px measured, 88px
class), sidebar law untouched, transparent tab bar default,
background artwork everywhere untouched, right artifacts panel
untouched. RESUME head is the coordinator's — not edited here.

Shape change for the coordinator: **settings 172 → 173**
(`analyticsDefaultRange`); no new route/table/tool/step type/tab, no
Alembic migration (per-user settings blob, server-validated mirror in
`mainfiles/backend/schema_migration.py`). Test files +1 top-level
(+1 e2e probe). Docs drift pins naming 172 settings / 452,886 B gz
need the coordinator roll.
**First-load 453,022 B gz (< 455,000 budget, 1,978 B headroom)**,
measured with the `test_p12_perf` eager-graph method (+136 B vs the
452,886 B Phase 42 baseline; schema + CSS are eager,
Analytics/Presets stay lazy).

Honest headline: **literal 100% customizable is still not claimed**;
the P39-UI32 remaining-fixed list stands (syntax palette by decision,
raw scales, sidebar destinations, logo/icon family, welcome artwork
set, composer height bounds, accent presets, per-tab themes, language
held, panel auto-open deliberately not, embedded browser panel,
preset-gallery tab-bar look).

## Real-phone evidence (recorded, not claimed beyond it)

QR pairing works on Abhishek's real phone (2026-12-16 23:09 IST);
mobile quality/latency retest on his phone is still pending and
mobile is **not** claimed perfect.

## UI round 36 — Analytics and Presets tell the truth

Surfaces rounds 17–35 had not carried deep (Analytics and both
preset surfaces last deep in round 24). Classes hunted:
fake-empty/fake-success, duplicate submit, stale results presented
as current, silent drops, dead-end errors.

### Analytics (`analytics/analytics.js`)

- **Failed refresh wiped shown usage (P2):** every load cleared the
  content first, so a failure blanked real numbers into fake-empty.
  Shown usage now stays during loading and on failure, labelled by
  its period ("Showing the last 14 days, which may be out of date"),
  with retry in place (probe-verified fail + retry recovery).
- **Malformed rows crashed the screen (P2):** `d.day.slice` /
  `t.type.replace` threw on unexpected shapes, losing the whole
  screen. Rows are normalised (missing day/type/model named, bad
  counts read as 0 in the chart, never a guessed total elsewhere).
- **Arena retry could double-fire (P3):** retry disables itself and
  fires once.

### Setup presets (`setup-presets/setup_presets.js`)

- **Failed re-preview wiped the earlier preview (P2):** the preview
  region was replaced with "Preview unavailable", losing the diff
  and its Apply button. The earlier preview now stays, labelled
  "may be out of date", with retry in place (probe-verified);
  a first failure is named with the same retry. A malformed preview
  shape is named, not a crash; a missing agent-template label no
  longer throws.
- **Apply/undo refresh failure read as plain success (P2):** local
  settings/feature refresh failures were swallowed, so the screen
  could show old settings under a success toast. It now says
  "may show old settings — reload Sangam to see them".
- **Render race (P3):** overlapping list loads are sequenced; a
  stale answer never overwrites a newer render.

### Workspace presets (`settings/sections.js`)

- **Load failure was a dead end (P2):** "Presets unavailable." with
  no way forward. Named with retry in place.
- **Buttons only aria-disabled while applying (P3):** they stayed
  focusable and silently did nothing; now really disabled, matching
  the setup-preset lesson from round 24.

## Customization depth

- **Usage screen opens on** (`analyticsDefaultRange`: Last 7/14/30
  days, default 14): plain Privacy setting beside the analytics
  opt-in, per-row reset, searchable, server-validated. The range
  picker on the screen still changes it for that visit
  (probe: opens on 30 when chosen).

## Mobile continuation (measured, Chromium 390×844 touch DPR2)

- Analytics range select + Refresh measured under the 44px floor by
  construction; coarse-pointer rule now floors both at 44px
  (probe-measured 44/44px, zero horizontal overflow).

## Evidence

- Failing-first `tests/test_p43_ui36_custom.py` (10 tests, 10 failed
  on base, all pass after).
- Neighbours (isolated runner, `--scratch-dir /dev/shm/p43ui`):
  p43 + p42-ui35 + p41-ui34 + p31-ui24 + analytics + batch8
  analytics + setup presets + extensibility settings + design
  tokens + p12 perf = **198 passed**, 0 failed.
- Chromium probe `tests/e2e/probe_p43_ui36_custom.py` (real
  backend, fresh account, fetch failure injection, desktop
  1280×900 + mobile 390 touch, internal only):
  **13/13 PASS, 0 page errors** — welcome first, 43px see-through
  strip, compact composer, analytics render with malformed rows,
  failed refresh keeps shown stats labelled + retry recovers,
  default range 30 honoured, setup preview renders / failed
  re-preview keeps earlier preview labelled + retry recovers,
  workspace preset applies, mobile 44px controls + no overflow.
- `node --check` clean on touched modules; `git diff --check` clean.

## Leftovers (honest)

- Real-phone retest still required (quality + latency); pairing
  works, mobile not claimed perfect. First-load headroom is
  1,978 B gz; lazy i18n catalogue + eager chat graph remain the
  next byte wins, and request count is unchanged.
- Overview notes crowding and Documents extra indent (P39-MOBILE
  cosmetic leftovers) still not reproduced/fixed.
- Analytics arena-retry-once, setup apply/undo refresh-failure
  wording, workspace-preset load retry and real-disabled buttons
  are pin-verified, not probe-exercised; the probe exercised their
  sibling paths.
- Mobile composer height at phone widths remains a design
  decision, not silently taken here.
- Live legs unproven as ever: real media/voice engines, a real
  provider generation, physical screen reader, laptop retest.
