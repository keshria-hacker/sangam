# P40-UI33-MOBILE — UI round 33 (Voice/Media/Teams) + mobile + customization

Branch `p40-ui` from `a3f86896` (Phase 39 COMPLETE + late fixes).
Counts unchanged **729/4/0**; language held; flagged untouched; no
push/packaging. Root `DESIGN.md` followed and updated (UI33 line,
inspector width). Phase 23 laws kept exact: 43px see-through tab
strip desktop, compact composer (88px measured), sidebar law,
transparent tab bar default, background artwork everywhere,
composer More disclosure untouched. RESUME/CODEX/CHANGELOG/
ARCHITECTURE are the coordinator's — not edited here.

Shape change for the coordinator: **settings 169 → 170**
(`inspectorWidth`); no new route/table/tool/step type/tab, no
Alembic migration (per-user settings blob, server-validated mirror
in `backend/schema_migration.py`). Test files 610 → 611 top-level
605. First-load eager delta measured file-by-file (gzip-9 vs base):
style.css 78,594 → 78,975 B gz (+381, still <80,000 tripwire),
settings_schema +121, appearance +101 → **first-load ≈454,399 B gz
(<455,000, ~601 B headroom)**. Voice/Media/Teams are lazy
(+862/+971/+163 B gz on their own chunks).

Honest headline: **literal 100% customizable is still not claimed**;
the inspector-width leftover is closed, the rest of the P39-UI32
remaining-fixed list stands (syntax palette by decision, raw
scales, sidebar destinations, logo/icon family, welcome artwork
set, composer height bounds, accent presets, per-tab themes,
language held, panel auto-open deliberately not, embedded browser
panel, preset-gallery tab-bar look).

## Real-phone evidence (recorded, not claimed beyond it)

QR pairing works on Abhishek's real phone (2026-12-16 23:09 IST);
mobile quality/latency retest on his phone is still pending and
mobile is **not** claimed perfect. This batch closes the recorded
P39-MOBILE leftovers that were reproduced here; his retest decides.

## UI round 33 — Voice, Media, Teams tell the truth

Surfaces rounds 17–32 had not carried deep. Classes hunted:
fake-empty/fake-success, duplicate submit/spend, lost typed words,
stale results presented as current, silent drops, dead-end errors.

### Voice (`voice/studio.js`)

- **Words typed while cleaning/tidying wiped (P1):** Clean and Tidy
  replaced the box with the result for the earlier words. Both now
  snapshot and keep newer words, named in plain words.
- **Over-limit Speak (P1):** >8,000 characters sent a doomed
  request (server max 8,000), then fell back to the browser reading
  the whole thing. Now held before sending: count, limit, next step,
  field marked, nothing sent (probe-counted zero TTS requests).
- **Transcription replaced the box (P1):** a new recording wiped
  words already there (typed or an earlier transcript being fixed),
  and silence announced "Transcription ready." over an empty box.
  New transcripts are added below existing words; silence is named
  ("No words were heard…") and existing words stay.
- **Voice list fake-empty (P2):** a failed `/voice/voices` silently
  left only Default, as if no voices exist. Now named with a retry
  in place; retry clears it (probe-verified).
- **Stale audio unlabelled (P2):** editing text/voice/speed after
  audio was made left "Audio ready." standing over different words.
  Speed joined the fingerprint; the status now says the audio is
  for the earlier words, and restores when words match again.

### Media (`media/media.js`)

- **Duplicate spend (P1):** Save-from-link / storyboard buttons were
  never disabled during submit — double-click or the sibling button
  started a second job. One at a time now, capability-disabled
  halves stay disabled (probe: double-click + sibling = 1 POST).
- **History search dishonesty (P2):** unsequenced (slow earlier
  search overwrote newer), clearing did not stop resurrection, and
  a capped list showed no showing-note. Sequenced, clear
  invalidates, "Showing X of Y" when capped.
- **Jobs list wiped on refresh/failure (P2):** every refresh blanked
  to "Loading…" and failure replaced shown jobs with an error box.
  Shown jobs now stay, labelled "may be out of date" with retry.
- **Local edit (P2):** Run was live before capabilities loaded (and
  after they failed) with an empty operation; switching operation
  wiped typed field values. Run waits for a proven operation with a
  plain note; each operation keeps its typed values.
- **Polling (latency + honesty):** `watchJob` polled every 2s even
  hidden, could overlap, never backed off, and a **cancelled** job
  was not terminal so it polled forever. Now: hidden tabs skip,
  no overlap, failure backoff 2s→15s, cancelled is terminal and
  announced. Validation in Ref2 marks the blamed field.

### Teams (`teams/teams.js`)

- Monitor poll (5s) now skips hidden tabs and never overlaps.
- Restart cleared the task box unconditionally, wiping a newer task
  typed while restarting (and clearing even on a failed restart).
  Only the sent words clear, only on success.

## Mobile continuation (measured, Chromium 390×844 touch DPR2)

- **44px floor completed:** send was still 40px (a later base rule
  beat the P39 phone rule — the recorded leftover), scroll-to-latest
  36px, sidebar hint link 36px, toast close 32px wide, chat menu
  40px, primary/secondary buttons 40px. All 44px on coarse pointers
  (probe-measured send 44×44, hint 44 high, voice Speak 44).
- **16px form floor actually applied:** the P39 rule lost on
  specificity to class rules (`.vs-section textarea` measured 14px,
  so phones still zoomed). The floor now wins outright via the
  `--text-input-mobile` token (also fixing the P39 literal that
  broke the design-token gate; `test_p39_mobile` pin updated to the
  token, guarantee unchanged). Voice box measures 16px.
- **Drawer brand duplicate closed:** the drawer sits under the
  mobile topbar, which already carries the brand; the sidebar brand
  row hides ≤900px (probe: drawer open, brand hidden, close 44px).
- **First load measured:** 65 requests unauthenticated (same count
  as P39-MOBILE); 2,075,531 B content-length sum on the probe's
  uncompressed static server — not comparable to P39's 769,318 B
  wire through the gzipping backend, and not claimed as either.
  Eager gzip delta above is the comparable number (+603 B).
- Mobile tab strip is 51px (44px tab targets + padding); desktop
  stays 43px exact. No horizontal overflow desktop or mobile.

## Customization depth

- **Details/inspector panel width** (`inspectorWidth`, 240–560px,
  default 300 exact): plain Appearance setting, live apply via
  `--inspector-width`, per-row reset, searchable, server-validated
  (invalid stored value resets to 300; probe: 420 applies, reset
  exact). Phones still stack it full-width. Closes the recorded
  "inspector panel width: fixed 300px" leftover.

## Evidence

- Failing-first `tests/test_p40_ui33_mobile.py` (15 tests, 14 failed
  on base — the drawer pin was added with its fix — all pass after).
- Neighbours (isolated runner, `--scratch-dir /dev/shm/s40ui`):
  p40 + p39-mobile/chatfix/ui32 + p38-customize + settings API +
  extensibility + opt8 perf + wb_startup + voice/voice2 + local
  media edit + design tokens = **253 passed / 1 failed**, the
  failure being the design-token literal-16px gate (the P39 literal
  plus mine); fixed via the token and delta-verified:
  p40 + design tokens + opt8 + p39-mobile = **45 passed**.
- Chromium probe `tests/e2e/probe_p40_ui33_mobile.py` (real backend,
  fresh account, fetch delay/failure/count injection, desktop
  1280×900 + mobile 390×844 touch, internal only):
  **24/24 PASS, 0 page errors** — welcome first, 43px see-through
  strip, 88px composer, voice-list failure + retry, clean keeps
  newer words, over-limit held with zero TTS requests, local-edit
  capability honesty + field preservation, job created, failed
  refresh keeps labelled list, cleared search stays cleared,
  storyboard double-click = 1 job, inspector 420/reset, mobile
  44px targets, 16px voice text, drawer brand, no overflow.
- `node --check` clean on touched modules; design-slop
  0 FAIL / 1 deliberate WARN; `git diff --check` clean.

## Leftovers (honest)

- Real-phone retest still required (quality + latency); pairing
  works, mobile not claimed perfect. Request count (65 first load)
  unchanged: max-age/SWR still a coordinator decision (stale-module
  window), lazy i18n catalogue + eager chat graph still the next
  byte wins. First-load headroom is now ~601 B gz — the next eager
  addition needs a byte win or a budget decision.
- Overview notes crowding and Documents extra indent (P39-MOBILE
  cosmetic leftovers) were not reproduced/fixed here.
- Media create/local-edit/Ref2 typed words are not all draft-tracked
  for tab-close warnings (only the create panel is); recorded, not
  silently dropped. Media studio (pipeline) list still wipes on
  load failure — next surface for the keep-shown pattern.
- Live legs unproven as ever: real voice engine/microphone, real
  media engines, physical screen reader, laptop retest.
