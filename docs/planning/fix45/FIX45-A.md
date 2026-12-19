# FIX45-A — chat/output/composer premium, next layer

Base `00b29692` (round 44), branch `fix45-a`, worktree
`~/workspace/sangam-fix45-a`. Phases stopped, no new features, no
push/ZIP, not merged. Owner truth carried forward: transparent
output, length-limit stops, code improper, suggestions confusing,
nothing random, premium Claude/ChatGPT, mobile + speed protected.

Probe: new `tests/e2e/probe_fix45_a.py` (real backend + Chromium,
1440/390/320, internal screenshots only, overflow 0, no page
errors) before/after. Composer held **788x100 desktop / 374x102
phone / 304x102 at 320**. First-load **454,293 -> 454,842 B gz**
(budget 455,000; dead code-header/heading-anchor CSS removed to
offset; pin updated in `test_fix21_speed.py`).

## Defects fixed (measured before -> after)

1. **Model name repeated above every reply.** Three same-model
   replies carried three 19px meta lines (the FIX44 honest
   remaining). The model is now named on the first reply and when
   it changes, live and final (no streaming jump); a repeat keeps
   only the time line when message times were asked for. After:
   1 meta line for 3 replies at every width.
2. **Touch message actions invisible-but-tappable.** Older rows
   measured opacity 0 at 390/320 touch — the coarse/hover-none
   `opacity:1` lost on specificity to the latest-only hide rule
   (`:not(:last-child)` counts). Matching-specificity rule at the
   sheet end; after: opacity 1 on touch, desktop hover behaviour
   unchanged.
3. **Slow plain reply kept a "Done — 16.7s" Thinking line.**
   Wait-note steps ("Still waiting…") kept the settled panel
   forever, then it vanished on reload. Wait notes now settle
   like preparing (writing + done); real steps/reasoning arriving
   after the plain-Writing hide bring the panel back instead of
   happening invisibly.
4. **Code header was four bordered boxes of four widths.**
   Copy 33 + Expand 60 + Run 40 + More 36px desktop, and Expand
   appeared for a 16-line block only 9px over the height cap.
   Expand moved into the More menu, shown only when a full line
   is hidden; near-fit blocks expand silently (16-line block:
   352px capped + scrollbar -> 361px whole). Header now Copy 32 +
   Run 48 + More 32 quiet (44/56/44 coarse), no borders.
5. **Table word-strip.** Every table carried a "Table | Copy
   table | Download CSV" strip. Two quiet icon actions (Copy
   table / Download CSV, aria + title) in the code-header
   language, no strip border, table margin tightened.
6. **Composer order flipped by width, empty middle.** Desktop
   read model/attach/sources/More/Format then ~300px empty then
   Send; phone read Format/More. One deliberate order now:
   left model + attach + sources, right Format -> More -> mic ->
   Send (DOM order = tab order = visual, 401-640 band included),
   meta pushing the right cluster. Phone geometry/order of the
   visible controls unchanged (Format icon 44 at x235, More 281,
   Send 327 at 390, as before).
7. **Suggestion chips gate, frontend half.** Unfinished code
   (unclosed fence) now gets no chips in `loadFollowupChips`
   too, not only on the server — Continue is the one next step.

## Tests

- `tests/test_fix45_a_chat.py` (new, 9 tests) + FIX44-A, FIX43-A
  (table pin updated), FIX42-A, FIX41-A (Expand pin updated),
  first-load pin: **37 passed** via `scripts/run_isolated_tests.py
  --cached-embeddings --scratch-dir /dev/shm/sangam-fix45a`.
- Neighbours FIX40-chat/P46/P51/FIX29/FIX17: 37 passed, 3 failed —
  2 pre-existing pin drift on base (verified against `00b29692`:
  chips slice + stale-failure window in `test_p51_ui44_chat.py`),
  1 mine (More-panel slice after the meta move) fixed and
  re-proven (10 passed with the new file).
- JS `node --check` clean on every edited file; probe after:
  overflow 0, no page errors, measurements above. The final
  probe re-run ran under test contention and completed fewer
  turns; the full 3-turn measurements are from the run before
  the specificity fix, touch opacity + code widths from the
  re-run. Thinking settle is pin-proven; that run's replies were
  fast, so no wait note occurred to photograph.

## Honest remaining

- Composer still two-row desktop (textarea row + controls row)
  with model/attach/sources/Format/More visible; the right
  cluster is deliberate now, but it is not ChatGPT's single row.
- Auto-continue stays local-Ollama-only; cloud and
  incomplete-code replies keep the plain notice + Continue.
  Small-model code quality is still small-model class.
- First-load headroom is 158 B gz after this worker; the seam
  merge with other round-45 workers may need its own trim.
- His laptop retest is the real proof; nothing here is claimed
  perfect for him until then.
