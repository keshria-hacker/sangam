# FIX12-E2E — customer E2E round 12 (chat/voice/Jarvis)

Round 12 worker B. Phases stopped, no new features, no push.
Base `8efc36a0` (fix round 11 final). Branch `fix12-e2e`,
worktree `~/workspace/sangam-fix12-e2e`.

Sources: `docs/planning/EPICS.md` Epics 4 (Chat), 6 (Jarvis),
7 (Voice); 733 traceability rows (729 Implemented / 4 Partial /
0 Not — SG-0095, SG-0184, SG-0189, SG-0676 stay Partial honestly).
FIX7–11 journeys not repeated; this round: draft reload,
rename/search/delete, branch exactly-once, project share
snapshot/revoke, dangerous upload, voice summarize/VAD/instant
variants, telling/briefing, temporary chat, agent
calendar/task/note/email-draft, approval Allow path in the UI,
undo-twice, real mini model.

Probe: `tests/e2e/probe_fix12_e2e.py` — real backend + Chromium,
fresh no-model account, mock-provider Jarvis leg, real local mini
model `qwen2.5:0.5b` (Ollama port 11499). Final run **26/26
checks passed** (exit 0; earlier runs 21/26 and 25/26 — failures
analysed below). Regression pins `tests/test_fix12_e2e.py` (3) +
neighbours `test_fix11_e2e` + `test_p48_wake` + `test_fix11_chat`:
**56 passed** isolated (`/dev/shm/sangam-fix12e2e`).

## Journey table

| Journey | Customer requirement | Result |
|---|---|---|
| G01 cold start | Healthy, no Traceback | PASS |
| G02 draft reload | Typed draft (₹) survives reload verbatim, restored in composer | PASS (restore is async; probe polls — one early run read too soon) |
| G03 rename/search | Rename works, blank rename plain 422, search case-insensitive + Hindi content, empty search empty | PASS |
| G04 branch copy | Branch created, original path kept | PASS |
| G05 share plain chat | Plain unavailable, no fake link | PASS |
| G06 project share | Reviewed snapshot publishes, public read works, later message not leaked, revoke → 404 | PASS |
| G07 dangerous upload | `.exe` plain 415; `.html` stored as text preview only, never served inline | PASS |
| G08 voice summarize/VAD | Transcript summary from real words; VAD answers on WAV, junk audio plain 422 | PASS |
| G09 instant commands | Calc/note/reminder/wake-honest/OS-refusal/what-needs-me/help; story + recurring reminder fall through to model | PASS after fix |
| G10 instant note idempotent | Double-send same key stores one note | PASS |
| G11 telling | Briefing/what-needs-me/spoken-mark answer plainly | PASS |
| G12 delete chat | Deleted chat 404 after | PASS |
| G14 temporary chat | Mock reply streams, nothing saved to history | PASS |
| G15/G16 agent creates | Calendar event, task, note stored; email is draft only, never auto-sent | PASS |
| G17 approval ask | Agent delete asks in UI strip; voice button says tap needed (sensitive) | PASS |
| G18/G19 approval Allow | Owner taps Allow → document actually deleted | PASS |
| G20 undo twice | Undo once works; same entry again plain 409, nothing changed | PASS |
| G22 branch double-tap | Same idempotency key forks once (`deduplicated: true`), original kept | PASS |
| G23 mini model | Real `qwen2.5:0.5b` replies through Sangam stream (11.5 s here, VM contention — not a laptop number) | PASS |
| G13/G21/G24 logs | No Traceback in any leg | PASS |

## Defect found and FIXED

**Spoken arithmetic fell through to the model** (G09):
`what is 15% of 200`, `calculate 15 percent of 200`,
`what's 20% of 5,000`, `calculate 1,000 plus 500`,
`what is 7 times 8`, `what is 100 divided by 4`,
`calculate 2 to the power 10` all returned `handled: false` —
a no-model/voice user got no answer to plain sums, and
`what day is today` / `date please` also fell through.
Fix (`instant_commands.py`, new `_parse_spoken_arithmetic`):
percent-of and spoken operators (plus/minus/times/divided by/
multiplied by/to the power, comma-grouped numbers) normalise —
only after a calculate/what-is prefix, numbers only — into the
same exact calculator; date variants added. Ordinary chat is
never hijacked (`what is the meaning of life`,
`what is 15% of the budget` still fall through). Pin:
`test_spoken_arithmetic_and_date_instant`.

Probe-side corrections (not product defects): share publish
needs `confirmed: true` + token from share metadata; temporary
mock model id is `mock::smoke-test`; calendar/note storage
checked via search `q=` (default calendar window is 30 days);
instant-note count counts note rows, not string occurrences;
draft restore is asynchronous (poll, don't read once).

## Honest remaining

- The 4 Partials stay Partial (SG-0095, SG-0184, SG-0189,
  SG-0676). Wake word not shipped/faked — instant answer says
  so plainly (G09). Voice/image generation needs a real
  engine/key; plain refusals verified in earlier rounds.
- Mini-model timing here is VM contention, not evidence about
  the owner's laptop; his retest after a push he instructs is
  the real proof. No push made.
- Approval Deny path and voice-decision API were covered in
  round 11 (reject) / existing pins; this round proved the
  Allow path and the sensitive-voice tap hint in the real UI.
