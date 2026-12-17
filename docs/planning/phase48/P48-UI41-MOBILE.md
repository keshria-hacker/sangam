# P48-UI41-MOBILE — chat parity + UI round 41 + mobile latency

Branch `p48-ui41` from `f2efba2e` (Phase 47 COMPLETE).
Counts unchanged **729/4/0**; language held; flagged untouched;
no push/packaging. Root `DESIGN.md` followed and updated (UI41
lines). Laws kept, probe-measured: 43px see-through tab strip,
88px compact composer desktop, sidebar law untouched,
transparent tab bar default, background everywhere untouched,
right artifacts panel untouched, mobile 44px send target and
16px form text at 360/390/430, zero horizontal overflow.
RESUME head is the coordinator's — not edited here.

Shape change for the coordinator: **settings 177 → 178**
(`homeRecentChats`, `settings_core.js` regenerated); no new
route/table/tool/step type/tab, no Alembic migration (per-user
settings blob, server-validated mirror in
`mainfiles/backend/schema_migration.py`). Test files +1
top-level (+1 e2e probe). Docs drift pins naming 177 settings /
448,426 B gz need the coordinator roll.
**First-load 449,213 B gz (< 455,000 budget, 5,787 B headroom)**,
measured with the `test_p12_perf` eager-graph method
(+787 B vs the 448,426 B Phase 47 baseline).

Honest headline: Phase 46/47 chat fixes are **not claimed fixed
for Abhishek** — his laptop/phone retest is still pending.
This round closes the next parity/unseen-state gaps found in
code. Literal 100% customizable still not claimed.

## Chat parity continuation (REQ-B A2/A8)

- **Thinking auto-collapse overwrote the Expand choice (P1):**
  when a reply finished, `setThinkingPhase('done')` closed the
  `<details>` itself — and that programmatic close fired the
  toggle listener, which recorded remembered=0 + userToggled.
  So Show thinking = Expand silently stopped working after the
  first reply, and a remembered manual choice made the setting
  dead forever. The auto-collapse is now marked programmatic
  (never recorded), a manual toggle still remembers, and
  changing Show thinking in Settings clears the remembered
  choice so the setting is live again (probe-verified all
  three transitions).
- **Empty message edit silently discarded (P2):** clearing your
  message and pressing Save cancelled the edit and restored the
  original with no word — the clearing looked accepted, then
  undone. The editor now stays, says "Message cannot be
  empty", and Cancel still restores the original
  (probe-verified).
- **Malformed reply time crashed the message (P3):** a
  non-number `response_time` in history threw on `.toFixed`
  and took the whole message render with it. Guarded with
  `Number.isFinite` (pin-verified).

## UI round 41 — Sidebar, Notifications tell the truth

Next daily surfaces not carried in rounds 33–40. Classes
hunted: fake-empty, malformed rows, double-spend, stale labels.

### Sidebar (`sidebar/sidebar.js`)

- **Malformed chat rows blanked the history (P2):** a null or
  id-less row crashed `renderChatHistory` after the container
  was cleared — a blank sidebar with the good chats hidden.
  All three ingress paths (list, search, load-older) now
  normalise; good rows render (probe-verified via failure
  injection).
- **Inline rename could fire twice, or despite Escape (P2):**
  Enter/Escape replaced the input and the blur that followed
  ran `finish(true)` again — a double rename PATCH, or a
  rename the user had just cancelled. Finishing is once-only
  (probe-verified: Escape = 0 PATCHes, Enter+blur = exactly 1).

### Notifications (`notifications/notifications.js`)

- **Malformed rows read as a load failure (P2):** a null row
  crashed `renderList`, so the panel said "Could not load"
  and hid the good notifications; the badge trusted a
  non-array payload. Rows are normalised at ingress; the good
  note renders with an honest "1 notification · 1 unread"
  (probe-verified).

## Customization depth

- **Recent chats on Home** (`homeRecentChats`: 3 / 5 / 8,
  default 3): plain General setting, per-row reset,
  searchable, server-validated. Home fetched and sliced a
  fixed 3; it now asks for and shows the chosen count
  (probe-verified at 5: limit=5, 5 rows).

## Mobile continuation (measured)

- **Telling strip poll is conditional:** the P47 strip polled
  `GET /telling` every 60 s with the full body forever on a
  phone — the one always-on poll without the P40 ETag pattern.
  Unchanged digests now answer 304/no body; the strip keeps
  its render. While a speak sentence is pending the full body
  still answers every poll, so a failed voice attempt retries
  exactly as before instead of being 304'd away.
  **Measured in the probe: 200 / 390 B → revalidate 304 / 0 B**
  (empty digest; a populated digest saves proportionally
  more). Single-flight and hidden-tab guards were already
  present. Approvals/settings/plan/background/runs/teams/
  data-analysis/motion polls were already conditional +
  single-flight — audited, left as-is.

## Evidence

- Failing-first `tests/test_p48_ui41_mobile.py` (8 tests;
  8 failed on base, all pass after).
- Neighbours (isolated runner, `--scratch-dir /dev/shm/p48ui`):
  p48 + p47-ui40 + p47-telling = **28 passed**; p12 perf
  (incl. the 455,000 B first-load budget) + extensibility
  settings + settings API = **121 passed**, 0 failed.
  (p46-ui39 + surface-settings could not copy into the shared
  `/dev/shm`, full with parallel batches — see Leftovers.)
- Chromium probe `tests/e2e/probe_p48_ui41_mobile.py` (real
  backend, fresh account, fetch failure injection, desktop
  1280×900 + mobile 360/390/430 touch, internal only):
  **17/17 PASS, 0 page errors** — welcome first, 43px
  see-through strip, 88px composer, chat settles, Thinking
  expand transitions, empty-edit honesty, sidebar malformed
  rows, rename Escape/Enter PATCH counts, notifications
  malformed rows, Home count setting, telling 390 B → 304/0 B,
  mobile no-overflow/16px/44px at 360/390/430.
- `node --check` clean on touched modules;
  `generate_settings_core.mjs` regenerated (178).

## Leftovers (honest)

- Abhishek's laptop + phone retest of Phase 46/47 chat (and
  now these parity fixes) is still the real proof; pairing
  works, mobile not claimed perfect.
- p46-ui39 + p47 surface-settings could not run in the
  isolated runner this batch: shared `/dev/shm` filled with
  parallel batches' scratch (not touched). The coordinator's
  merge run should include those two suites.
- The malformed `response_time` guard and the speak-pending
  telling exception are pin-verified, not probe-exercised
  (the mock digest carries no speak sentence).
- Mobile composer height (146px at 360/390, 98px at 430) and
  51px mobile strip remain recorded design decisions.
- Overview notes crowding and Documents extra indent
  (P39-MOBILE cosmetic leftovers) still not reproduced/fixed.
- Live legs unproven as ever: real mailbox, real
  media/voice engines, real provider generation, physical
  screen reader.
