# FIX33-E — customer E2E + white/black-box (worker E)

Phases stopped, no new features, no push/ZIP. Base `61975a91`.
Branch `fix33-e`, worktree `~/workspace/sangam-fix33-e`.

Sources: `docs/planning/EPICS.md` (welcome → account → login →
chat → office/automation/media/agent/voice/undo/settings/
no-AI) + `docs/planning/fix32/FIX32-E.md`, deliberately not
repeated verbatim: everyday text/number spoken tools,
white-box authenticated route sweep sample, unauthenticated
sample, black-box malformed inputs, life CRUD edits, chat
rename/search/export/delete, own-data search, backup
run/list/verify, agent no-model honesty, workflow
catalogue/templates/versions, media/voice status honesty,
settings round-trip, undo journal, mobile spoken table.

Probe: `tests/e2e/probe_fix33_e2e.py` — real backend +
Chromium, fresh no-model account, plus a REAL mini-model leg
(qwen2.5:0.5b via ollama on 127.0.0.1:11499). Journeys
M01–M19. Runs: 14/19 first (M02/M03/M16 product defect
below; M07/M12 probe shapes — tasks are created under a
goal, there is no workflow-duplicate route so versions were
read instead; M09 first aimed at `/api/search`, which is web
search labelled with its provider, so own-data search was
re-aimed at chats/goals `?q=`) → **19/19 final** (mini model
answered "Blue" correctly, Thinking expanded, history after
reload).

## Defects fixed (2 groups)

**Everyday no-AI spoken tools fell through to the model.**
"good night", "thanks a lot", "dark theme" / "light theme"
(the settings screen's own word for the switch FIX32 added
as "dark mode"), "table of 7" / "multiplication table of 9"
/ "12 times table", "prime numbers up to 20", "spell
necessary" / "how do you spell sangam", "reverse Sangam"
(case preserved, colon form for phrases), "uppercase /
lowercase …", "count words in …" / "how many words in …",
"days in february 2028" (29) vs 2027 (28), bare "leap year
2028", "roman numeral for 42", "morse code for sos", and
"bmi for 70 kg and 170 cm" (24.2, plain band, not medical
advice) were not instant commands, so a no-model user got
silence for plain deterministic tools (Epic 15). Strict
whole-message grammar; look-alikes ("good night wishes for
my friend", "table of contents for my book", "spell check
my document please", "reverse engineering a motor", "bmi
chart for children", "morse code history essay") still fall
through. Frontend candidate shapes in step.

**2. FIX32 bare-sum hijacked incomplete sums.** "12 x",
"12 +" and "1/0 + 1/3" parsed as calculate (two FIX27 pins
were failing on the base). A bare sum must now end in a
digit/bracket and never divide by a literal zero; real bare
sums ("2+2", "17 * 6", "(2+3)*4") unchanged.

Verified working, no fix needed: white-box sweep sample of
82 authenticated GET routes across every epic family — 81×
200, zero 500s (the one 404 is `/api/analytics/stats`,
opt-in analytics off by design); unauthenticated sample of
14 routes all 401 with no marker/password leak; black-box
malformed sample of 20 (wrong types, null/list/huge text,
bad JSON, negative/huge/non-numeric pagination, traversal
and garbage ids, XSS search string, huge note) — no 500, no
traceback; task (under goal)/goal/note/calendar
create→edit→read-back→delete; chat rename in list, export
carries marker, delete then 404; own-data search finds own
chat/goal marker, web search labelled with provider; backup
run/list/verify (193 table row counts + file hashes match)
and data export with no password leak; agent create listed,
no-model run plain 400 "No model available" (never fake);
workflow catalogue/templates/versions readable;
image/media/voice statuses readable, no-engine generate
plain 503; profile/settings theme round-trip; undo journal
lists instant note and undo removes it; mobile 390 table +
good night answered, overflow 0, no errors; real mini model
noted/Thinking/"Blue"/history; no Traceback either leg.

Regression pins `tests/test_fix33_e2e.py` (8). Isolated
scratch `/dev/shm/s33e`: fix33+fix32…fix22 e2e pins
**83 passed** (incl. the two FIX27 pins defect 2 repairs).

Honest limits: route sweep is a sample (82 of ~1,331 route
definitions), not every route; agent run with a real model
driving tools, image/TTS/STT engines, LAN-on QR pairing
with a real phone and live providers remain unexercised
here; mini-model latency is the 0.5b model's under parallel
load; owner's laptop/phone retest is the real proof. No
zero-defect claim.
