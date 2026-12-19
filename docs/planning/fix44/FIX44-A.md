# FIX44-A — chat/output/composer premium, next layer

Base `a40aee6c` (round 43), branch `fix44-a`, worktree
`~/workspace/sangam-fix44-a`. Phases stopped, no new features, no
push/ZIP, not merged. Owner truth carried forward: transparent
output, length-limit stops, code improper, suggestions confusing,
nothing random, premium Claude/ChatGPT, mobile + speed protected.

Probe: new `tests/e2e/probe_fix44_a.py` (real backend + Chromium,
1440/390/320, internal screenshots only, overflow 0, no page
errors) before/after. Composer held **788x100 desktop /
374x102 phone / 304x102 at 320**. First-load **454,606 ->
454,873 B gz** (budget 455,000; comment trims in edited files
offset the additions — seam must watch the 127 B headroom).

## Defects fixed (measured before -> after)

1. **Phone message More menu was in-flow.** Opening it grew the
   actions row 44->642px at 390 (826px at 320) and the reply
   435->1033px: a transparent wrap of 20 buttons shoving the
   conversation away. The desktop overlay rules now apply at
   every width (`width:min(280px,100vw-24px)`), and the
   flip/cap-to-composer logic runs on phones too. After: menu
   280x360 absolute, bottom 687 < composer top 737 at 390
   (483 < 533 at 320), actions stay 44px, reply height unchanged.
2. **Code More menu slid under the composer.** At 320 it ended
   y=560 against composer top 533. It now flips above its button
   when it would cross the composer/viewport bound (after:
   y=20..262 at 320; desktop/phone positions unchanged where
   they already fit).
3. **Action row carried words.** Desktop Copy 75 + Regenerate
   114 + More 75px under every reply. Icon-only is now the
   default (32x32 each, aria/title unchanged; "Icon and word"
   stays a Settings choice, saved choices untouched). Phones
   were already icon-only at 44px.
4. **Incomplete code had no Continue.** A reply that stopped
   inside its fence without a length flag (the snake-game shape)
   only said "ask for a rewrite". The notice now offers the same
   styled Continue reply (44px coarse, hidden while generating,
   >100k chars excluded) and `continueResponse` accepts it —
   resume joins the exact stored prefix, same as a length cut.
5. **Suggestion chips for unfinished code.** The heuristic gate
   returned none, but model/cached chips bypassed it. The
   follow-up endpoint now returns no chips for an unclosed fence
   on every path (`source: "incomplete"`), like truncated.
6. **Thinking "Writing…" shift + stopwatch words.** A plain
   reply's Writing line sat above the stream, then vanished at
   Done and shifted the reply up; it now leaves when writing
   starts (reasoning, real steps, user toggle, or Expand
   preference keep the panel). Elapsed past a minute reads
   "Thought for 2m 5s", not "125.4s".

## Tests

- `tests/test_fix44_a_chat.py` (new, 7 tests, incl. a behavioral
  endpoint test for incomplete-code chips) + FIX43-A (one pin
  updated for the widened selector), FIX42-A, FIX41-A,
  FIX41-B, FIX42-B, `test_settings_api`, first-load budget:
  **49 passed** via `scripts/run_isolated_tests.py
  --cached-embeddings --scratch-dir /dev/shm/sangam-fix44a`.
  Earlier run: 28 passed incl. chat-depth chips node.
- JS `node --check` clean on every edited file; probe after:
  overflow 0, no page errors, measurements above.

## Honest remaining

- Assistant model-name meta line still repeats on every reply
  (quiet, 19px); deduping same-model repeats needs render-path
  state and was not faked with CSS. Composer still two-row
  desktop with model/attach/sources/More/Format visible.
- Auto-continue stays local-Ollama-only; cloud and
  incomplete-code replies keep the plain notice + Continue
  rather than spending credits unasked. Small-model code
  quality is still small-model class.
- First-load headroom is 127 B gz after this worker; the seam
  merge with other round-44 workers may need its own trim.
- His laptop retest is the real proof; nothing here is claimed
  perfect for him until then.
