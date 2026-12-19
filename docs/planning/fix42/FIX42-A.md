# FIX42-A — chat/output premium: transparent inside the reply too

Base `7df8c67c` (round 41), branch `fix42-a-chat`, worktree
`~/workspace/sangam-fix42-a`. Phases stopped, no new features, no
push/ZIP, not merged. Owner round-40 verdict carried forward:
transparent output, length-limit stop, suggestions confuse, code
not proper, premium Claude/ChatGPT, nothing random, mobile +
speed protected.

Probe: `tests/e2e/probe_fix42_a.py` before/after — real backend +
Chromium, 1440/1024/390/320, light/dark/oled, rich reply (heading,
link, inline code, quote, table, code), plus real-class injected
thinking/tool/citation/clarify/length-notice surfaces, internal
screenshots only, no page errors, overflow 0 at every width.
Composer protected: **788x100 desktop and 374x134 phone, before
and after.**

## Defects fixed (measured before -> after)

1. **Boxes inside the transparent reply.** Round 41 removed the
   reply card; inside it still sat a filled blockquote (788x51,
   tinted fill, 12/18px padding), a tool-call box-in-box (outer
   card + filled summary strip + filled args code, 788x151),
   citation pills with a hover tooltip box, a clarification card,
   a warning-filled length-limit box, and a zebra/uppercase table
   in a bordered scroll box. Now all are plain text on the
   background with hairlines only: quote 788x35 transparent with a
   2px left rule, tool call 788x88 transparent (summary/args plain,
   indented), citation a plain row, clarification a left rule,
   length notice plain words with the same obvious accent
   Continue, table header normal-case transparent, no zebra.
   The fake heading `#` anchor (not a link, clipped at -24px) and
   the random external-link glyph are gone; links read as links by
   underline. Inline code lost its border. The "Open in Code
   Agent" offer is a quiet text action, not an accent pill.
2. **Anonymous code block.** The header row was right-aligned
   icons over code that never said its language (dead
   `.code-block-header` CSS, no label in the DOM). Now one slim
   header: `python` on the left (48x20), Copy/Run/More on the
   right, hairline under it; Copy has a title. Code surface and
   Run/Expand/More behaviour unchanged.
3. **"Done — 0.1s" thinking confusion.** Every plain reply settled
   with a Done chip above it, although a reloaded reply has no
   such line. When there was no reasoning and nothing happened
   beyond preparing/asking, the settled panel now leaves; real
   reasoning, a fallback/cache/routing/wait/tool step, the expand
   preference, or the user's own toggle keeps it reopenable.
   The remaining toggle keeps the 44px touch floor (was 32px on
   phones); reasoning text is upright, not italic.
4. **Meta/action rows wrapping randomly.** Assistant meta wrapped
   to 370x44 (two rows) on phones — model + invisible time +
   response time. Now one quiet line at every width (370x19 /
   300x19); response time and provider tag (duplicates of the
   thinking line and model name) step aside on phones. The
   visible assistant row is Copy / Regenerate / More; Save moved
   into More as "Save as Markdown file" (same handler). At
   320px the four word-buttons wrapped the row to 300x92; now
   icons with title/aria-label keep one 44px row, words return
   where they fit. The code-incomplete warning sat inside the
   actions row (68px desktop / 139px phone); it is now its own
   plain line above the actions, like the length notice.
5. **Confusing suggestion chips, deeper.** Heading chips named
   the document, not a topic: "Tell me more about Conclusion",
   "about 1. Costs". Generic section headings (Conclusion,
   Summary, Introduction, Overview, …) earn no chip; numbering
   and markdown are stripped ("Tell me more about Costs" /
   "Risks" still earn plain chips); near-duplicate model chips
   differing only in case/punctuation collapse; cached generic
   heading chips are dropped client-side too. Relevant code
   chips and the quiet "You could ask:" row are unchanged.
6. **Composer/welcome quiet.** More/Format were the only boxed
   pills in a row of quiet controls; they now match their
   neighbours (direct children only, so More-menu active toggles
   keep their state), geometry unchanged. Welcome suggestion
   cards were filled cards with tinted icon squares (389x58);
   now quiet transparent rows (389x46 desktop, 350x41 phone).

## Tests

- `tests/test_fix42_a_chat.py` (new, 7 tests) + FIX41 A/B/features,
  `test_p7_13_chat_depth`, `test_p47_ui40_mobile`: **50 passed**
  via `scripts/run_isolated_tests.py --cached-embeddings
  --scratch-dir /dev/shm/s42a`.
- Probe after: overflow 0, no page errors, composer 788x100 /
  374x134 held, code language label present, meta one line,
  actions one row at 320px.

## Honest remaining

- Assistant meta line (model name/time) and user avatar remain —
  owner settings control them; they are one quiet line now, but
  still present, unlike the reference apps.
- Composer is still two-row (textarea row + controls row) and
  the length-limit *generation* behaviour is another batch; this
  batch makes the notice plain and Continue obvious.
- Small-model code quality is still small-model class.
- His laptop retest is the real proof; nothing here is claimed
  perfect for him until then.
