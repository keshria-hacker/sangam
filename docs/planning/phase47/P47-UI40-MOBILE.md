# P47-UI40-MOBILE — UI round 40 + chat parity + mobile latency

Branch `p47-ui40-mobile` from `db5f70f8` (Phase 46 COMPLETE).
Counts unchanged **729/4/0**; language held; flagged untouched;
no push/packaging. Root `DESIGN.md` followed and updated (UI40
lines, incl. the recorded message-actions exception). Laws kept:
43px see-through tab strip (probe-measured desktop), compact
composer 88px desktop (probe-measured), sidebar law untouched,
transparent tab bar default, background everywhere untouched,
right artifacts panel untouched. RESUME head is the
coordinator's — not edited here.

Shape change for the coordinator: **settings 176 → 177**
(`messageActionsVisibility`, `settings_core.js` regenerated);
no new route/table/tool/step type/tab, no Alembic migration
(per-user settings blob, server-validated mirror in
`mainfiles/backend/schema_migration.py`). Chat stream schema
relaxed in one place (below). Test files +1 top-level
(+1 e2e probe). Docs drift pins naming 176 settings /
444,427 B gz need the coordinator roll.
**First-load 445,808 B gz (< 455,000 budget, 9,192 B headroom)**,
measured with the `test_p12_perf` eager-graph method
(+1,381 B vs the 444,427 B Phase 46 baseline).

Honest headline: Phase 46 chat fixes are **not claimed fixed
for Abhishek** — his laptop/phone retest is still pending.
This round closes the next REQ-B parity gaps found in code.
Literal 100% customizable still not claimed.

## Chat parity continuation (REQ-B A3/A4)

- **Length-truncated reply was silent (P1):** the backend has
  flagged `generation.truncated` since SG-0246, but chat never
  showed it — a reply cut mid-sentence read as complete, with
  no Continue. Now labelled "Stopped at the length limit —
  this reply may be incomplete" with **Continue reply**
  (probe-verified via history injection).
- **Continue replaces, never duplicates:** continuing a saved
  truncated reply sends `resume_prefix` + `replace_response_id`
  together (schema previously forbade the pair). The route
  verifies the prefix is exactly the stored reply (409
  otherwise — Continue can never rewrite under the user), the
  continuation replaces that reply in place, earlier
  regenerated versions survive, and the truncated prefix is
  not kept as a pageable "version" (it is contained in the
  continued text). Schema contract test-verified; the
  replace-in-place persistence reuses the regenerate path.
- **Duration chip counted writing as thinking (P2):**
  "Thought for Xs" used total generation time. It now counts
  time to the first visible token when the provider gave
  reasoning; without reasoning it stays an honest total
  "Done — Xs" (probe: chip settles, e.g. "Done — 0.4s").
- **Stop looked dead (P2):** clicking Stop changed nothing
  visible until the stream unwound — a hung provider read as
  a dead button. Stop now disables itself and reads
  "Stopping…" (button + thinking label) at once, restoring on
  settle (probe-verified synchronously; a fast abort restores
  within frames). Escape in the composer also stops a running
  reply and never clears typed words (pin-verified).
- **Message actions quiet (P3):** every message showed its
  action row always — clutter down a long chat. Default is
  now latest-message-only; earlier rows return on hover/focus
  and are always shown on touch (no hover). The row keeps its
  height either way, so nothing jumps while streaming
  (layout stability). Probe-measured opacities 0/1.
  Recorded as the one exception to DESIGN.md's
  no-hover-hidden-actions rule, with Always one setting away.

## Customization depth

- **Message actions** (`messageActionsVisibility`: Latest
  message only / Always show / Only on hover or focus,
  default Latest): plain Chat setting, per-row reset,
  searchable, server-validated, applied live via
  `data-message-actions` on the messages container (synced on
  both render and append paths — the probe caught the append
  path missing it).

## UI round 40 — Models, Inspector, Home tell the truth

Next surfaces not carried in rounds 33–39. Classes hunted:
fake-empty/fake-success, lost shown state, malformed rows,
stale presented as current.

### Models (`models/models.js`)

- **Failed provider refresh wiped known providers (P2):**
  `setProviders([])` on any `/providers` failure read as "no
  providers exist" and degraded every provider label. Shown
  providers now stay; the pulse reads "Provider status may
  be out of date" (probe-verified). Malformed provider rows
  (null/id-less) are normalised instead of crashing the
  pulse/list. Note: `#providerStatusList` no longer exists
  in the DOM (sidebar law), so `renderProviderStatusList`
  is a dead path — its stale note is pin-verified only; the
  pulse is the live surface.

### Inspector (`inspector/inspector.js`)

- **Live-runs refresh wiped shown runs (P2):** reopening the
  Inspector blanked the list before fetching, and a failure
  left it empty (fake-empty). Shown runs now stay until
  fresh ones land; failure labels them possibly out of date
  with retry (probe-verified). Malformed runs (non-list,
  null rows) render plainly.
- **Proof-ledger refresh wiped the shown ledger (P2)** and
  malformed claims/egress crashed into that wipe; both fixed
  (stale-keep labelled, shapes normalised, non-numeric counts
  honest). Empty audit-bundle export was a fake-success
  download; it now refuses plainly (pin-verified).

### Home (`home/home.js`)

- **Malformed recent/suggestion rows stuck Home on
  "Loading…" (P2):** null/id-less chat rows threw after the
  fetch, outside the try. Rows are normalised; good rows
  render (probe-verified).

## Mobile continuation (measured)

- **Approvals fallback poll backs off:** live events push
  instantly and the poll is conditional (ETag/304), yet it
  still fired every 15s forever on a phone (4 req/min). It
  now self-schedules: 15s only while something is pending,
  45s when empty (**4 → 1.3 req/min** idle). Settings sync
  (30s, visible-only, conditional) and plan pill (60s,
  hidden-guarded) were already conditional — left as-is.
- **44px floors:** Home rows, Inspector evidence rows/buttons
  and provider status rows floor at 44px on coarse pointers.
  Probe-measured at 360/390/430 (touch): home rows 44px,
  zero horizontal overflow. Recorded measurements, not
  changed here: mobile tab strip 51px (44px tab + padding),
  mobile composer 146px at 360/390 and 98px at 430 (the
  recorded mobile-composer design decision from UI39).

## Evidence

- Failing-first `tests/test_p47_ui40_mobile.py` (11 tests;
  9 failed on base, all pass after).
- Neighbours (isolated runner, `--scratch-dir /dev/shm/p47ui`):
  p47 + p46-ui39 + p46-chat + p45-ui38 + extensibility
  settings + p12 perf + continue-retry cluster + settings API
  = **181 passed**, 0 failed.
- Chromium probe `tests/e2e/probe_p47_ui40_mobile.py` (real
  backend, fresh account, fetch failure injection, desktop
  1280×900 + mobile 360/390/430 touch, internal only):
  **15/15 PASS, 0 page errors** — welcome first, 43px
  see-through strip, 88px composer, two chat exchanges with
  settled chip, quiet actions 0/1, truncated label + Continue,
  immediate Stopping state, provider stale pulse, inspector
  malformed + stale-keep, home malformed rows, mobile
  44px/no-overflow at 360/390/430.
- `node --check` clean on touched modules; `git diff --check`
  clean; `generate_settings_core.mjs` regenerated (177).

## Leftovers (honest)

- Abhishek's laptop + phone retest of Phase 46 chat (and now
  these parity fixes) is still the real proof; pairing works,
  mobile not claimed perfect.
- Continue-on-truncated replace-in-place is schema +
  pin-verified and reuses the regenerate persistence path;
  the probe exercised the label/button, not a full
  length-truncated generation (mock provider does not
  length-finish). A live provider run would prove it end
  to end.
- Escape-to-stop, proof-ledger stale-keep/empty-export and
  the dead provider-list note are pin-verified, not
  probe-exercised.
- Mobile composer height (146px at 360/390) and 51px mobile
  strip remain design decisions, not silently taken here.
- Overview notes crowding and Documents extra indent
  (P39-MOBILE cosmetic leftovers) still not reproduced/fixed.
- Live legs unproven as ever: real mailbox, real
  media/voice engines, real provider generation, physical
  screen reader.
