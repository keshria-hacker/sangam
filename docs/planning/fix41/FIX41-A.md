# FIX41-A — chat premium: transparent reply, single bubble, quiet menus

Base `854d5ff4` (round 40), branch `fix41-a-ui`, worktree
`~/workspace/sangam-fix41-a`. Phases stopped, no new features, no
push/ZIP, not merged. Owner laptop photos/feedback 2026-12-19
18:34-18:37 IST. Reference: Claude/ChatGPT-class pattern in
`docs/planning/fix13/REFERENCE-SPECS.md` (assistant = plain text on
the background; user = one right bubble, 18-24px radius, max
~70-75%; code header = slim strip; secondary actions behind one
menu), Sangam paper/chalk identity kept.

Probe: `tests/e2e/probe_fix41_a.py` before/after — real backend +
Chromium, 1440/1024/390/320, light/dark/oled, bubble preference
forced on (the owner's state), internal screenshots only, no page
errors, overflow 0 at every width. Composer protected:
**788x100 desktop and 374x134 phone, before and after.**

## Defects fixed (measured before -> after, 1440px)

1. **Box-in-box user bubble + white/black assistant card.** Root
   cause: the Chat-bubble preference painted the whole message
   row — user outer 646x233 `rgb(116,64,15)` (brown; `--accent-soft`
   is a text colour, not a surface) around a 431x152 inner bubble,
   assistant 788x515 `rgb(252,249,241)` card (dark `rgb(42,38,32)`,
   oled `rgb(10,10,10)`). Now the row paint is deleted: assistant
   outer/body/response are transparent, no border/shadow/padding
   in light/dark/oled; user outer transparent, one bubble sized to
   content ("hi" = 45x44), max `min(75%,40rem)` desktop, 20px
   radius, paper tint. The preference now only strengthens the
   user's one bubble; settings words say replies stay transparent.
   Contrast: body text on background 13.8:1 light / 14.1:1 dark /
   17.1:1 oled; on the user bubble 12.7:1 / 10.6:1.
2. **Code toolbar clutter (8 buttons).** Visible now: Copy, Run
   (Python), Expand (long blocks), and one "More code actions"
   button — probe shows Copy/Run/More. Wrap, Line numbers,
   Download code, Open code in Documents and Edit code live in
   that menu, all reachable; toggles keep it open showing state,
   Esc/outside-click close with focus back on the button, menu
   rows 36px desktop / 44px coarse, code surface itself unchanged
   and readable.
3. **Top chat links row.** Find in chat / Chat instructions /
   Branches / Compare conversations were permanent; now one quiet
   "Chat tools" button holds the same four buttons/handlers in an
   anchored menu (36px rows, 44px coarse, Esc + focus return,
   dialogs return focus to the visible button). Main chat and
   workspace template both.
4. **Confusing follow-up suggestions.** Generic filler chips
   ("Give me a concrete example", "What are the trade-offs?", …)
   and assistant-voice questions ("Want an example?") are gone
   server- and client-side (cached old chips filtered too). Chips
   appear only for a clear next step: heuristic = reply headings
   in the user's voice ("Tell me more about Costs"), model prompt
   = up to 3, under 8 plain words, `[]` when complete/greeting;
   long/vague/code-like dropped. Hidden after short, interrupted
   or length-limited replies. Quiet "You could ask:" label, full
   words never ellipsised, one row in the message flow — composer
   stayed 788x100 with chips shown, and the code reply correctly
   showed no chips at all.
5. **Length-limit notice.** Was small italic text buried in the
   actions row. Now its own plain notice under the reply:
   "Stopped at the length limit. This reply may be incomplete."
   with an obvious accent "Continue reply" button (36px, 44px
   coarse, AA 6.5:1 light / 8.0:1 dark). Interrupted replies keep
   their Continue in the actions row.

## Tests

- `tests/test_fix41_a_ui.py` (new, 6 tests) + `test_p7_13_chat_depth`,
  `test_p47_ui40_mobile`, `test_p7_11b_preferences`: **35 passed**
  via `scripts/run_isolated_tests.py`.
- Probe after: menus open/Esc/focus verified at all four widths,
  relevant chips shown (2, 36px), irrelevant chips hidden.

## Honest remaining

- Length-limit *generation* behaviour (reply stopping early, e.g.
  incomplete snake-game code) is another batch; this batch only
  makes the notice + Continue clear. The notice markup is unit-
  pinned; the mock provider cannot force a truncated reply, so it
  was not probe-rendered live.
- Assistant meta line (model name/time) and user avatar remain —
  owner settings control them; they are quiet but still present,
  unlike the reference apps.
- His laptop retest is the real proof; nothing here is claimed
  perfect for him until then.
