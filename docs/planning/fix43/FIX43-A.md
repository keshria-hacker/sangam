# FIX43-A — chat/composer/transparent output, next layer

Base `9b60a6e9` (round 42), branch `fix43-a`, worktree
`~/workspace/sangam-fix43-a`. Phases stopped, no new features, no
push/ZIP, not merged. Owner round-40 verdict carried forward:
transparent output, huge brown user box-in-box, 8-button code
toolbar, length-limit stop, suggestions confuse, premium
Claude/ChatGPT, nothing random, mobile + speed protected.

Probe: `tests/e2e/probe_fix42_a.py` harness before/after — real
backend + Chromium, 1440/1024/390/320, light/dark/oled, internal
screenshots only, no page errors, overflow 0 at every width.
Desktop composer **788x100 held**; phone composer **374x134 ->
374x102** (wrapped row gone, measured improvement).

## Defects fixed (measured before -> after)

1. **User box-in-box.** A one-word user turn was 788x104: avatar +
   "You"/time meta + bubble + action row. Now one right bubble
   (788x82 for "hi"): avatar and message-time defaults are off
   (Settings > Reading messages re-enables), the "You" label shows
   only with displayUsername on, and the meta row only when name
   or times are on. Assistant keeps its one quiet model line, now
   without the time by default. Reply itself stays transparent.
2. **Phone composer wrapped row.** Format sat alone on a second
   controls row at 55x28, under the 44px touch floor. Now Format
   is a 44x44 icon on the one controls row (model ellipsises to
   120px at 390, 64px at 320), the 78px reserve is gone, and the
   token counter stays quiet on phones until it warns. Composer
   374x102 phone / 304x102 at 320; desktop unchanged.
3. **"Open code in Documents" silently did nothing.** Since FIX41
   moved it into the code overflow menu, its own visibility check
   ran after the menu closed on click and aborted every time.
   The originating-tab guard remains; the button works again.
   Status words moved out of the slim code header to their own
   quiet line (empty = no space). Code icon buttons meet the
   44px touch width (Copy was 33px wide on phones). The
   outside-click handler now lives only while the menu is open —
   it was one permanent document listener per code block.
   Tables get the same slim header as code ("table" left,
   Copy table / Download CSV right) instead of floating buttons.
4. **Length limit, never silent, never promising nothing.**
   Providers spelling the stop `model_context_window_exceeded`,
   `context_length_exceeded`, `max-completion-tokens`,
   `output_limit` etc. read as UNKNOWN, so a cut reply looked
   finished; they now normalise to length (notice + Continue,
   auto-continue for local Ollama as before). The notice no
   longer promises Continue on a reply too long to continue
   (>100k chars — plain next step instead), and Continue stays
   visible on older truncated replies (the click explains only
   the latest continues in place; Branch carries on).
5. **Suggestions relevant or none.** Chips never repeat the ask
   just made ("Explain this code simply" after "explain this
   code" is gone; "show code" still earns the plain steps),
   incomplete code (unclosed fence) earns no run/explain chips,
   and no chip names a heading the user already asked to be
   told/explained. The "Open in Code Agent" row no longer sits
   under a plain table reply — code chip only when the reply
   carries code, artifact chip only for document-length replies.
   In the probe the mock echo is itself incomplete code, so chips
   correctly stayed away where they previously appeared.

## Tests

- `tests/test_fix43_a_chat.py` (new, 7 tests) + FIX41 A/B/features,
  FIX42 A/B, `test_p7_13_chat_depth`, `test_response_events`,
  `test_settings_api`: **77 passed, 1 failed** first run (heading
  rule too broad — refined, "analyze shop profit" earns its chip
  again), then fix43+fix41-features+fix42-A+chat-depth **30
  passed** via `scripts/run_isolated_tests.py
  --cached-embeddings --scratch-dir /dev/shm/sangam-fix43a`.
- `tests/test_p38_customize.py::test_token_count_is_49` fails at
  base HEAD too (50 tokens vs pin 49) — pre-existing, untouched;
  its avatar/time default pins were updated to the new defaults.
- JS `node --check` clean on every edited file. Probe after:
  overflow 0, no page errors, composer 788x100 / 374x102, user
  meta/avatar gone, code Copy 44px on phones.

## Honest remaining

- Assistant model-name line and always-reserved action row remain
  (quiet, one line each); composer is still two-row on desktop
  with model/attach/sources/More/Format visible — Sangam's
  breadth, geometry held.
- Auto-continue stays local-Ollama-only (no-cost); cloud replies
  keep the plain notice + Continue button rather than spending
  credits unasked. Small-model code quality is still small-model
  class.
- Phone model name ellipsises harder (120px at 390) to win the
  one-row composer; full name is in the picker.
- His laptop retest is the real proof; nothing here is claimed
  perfect for him until then.
