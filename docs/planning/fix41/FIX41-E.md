# FIX41-E — customer E2E journeys (worker E)

Phases stopped, no new features, no push/ZIP. Base `854d5ff4`.
Branch `fix41-e-e2e`, worktree `~/workspace/sangam-fix41-e`.
Journeys: welcome → account → login → draft → chat (real
mini model) → documents/office → automation → email →
agent/undo → telling → settings → mobile → restart/old data,
plus owner feedback 2026-12-19 18:36 IST: analyze + every
chat mode, code run valid+broken, suggestion chip click,
length-limit continue, small model + no model.

Probe: `tests/e2e/probe_fix41_e2e.py` — real backend +
Chromium, fresh no-model account, plus a REAL mini-model leg
(qwen2.5:0.5b via ollama on 127.0.0.1:11499). Journeys
J01–J20 (J15 log check). Pre-fix probe **12/15** — every
failure was the spoken-floor group below (J02 composer, J04
instant floor, J11 mobile). With J16–J20 added, the first
full run was **19/20**: J18 reproduced the confusing-chip
defect below. Post-fix probe **20/20 PASS** (real-model leg
48s; J18 chip was the heuristic 'Give me a concrete
example', click sent it and the draft was correctly kept
when the small model then failed under parallel load).

## Defects fixed (2 groups)

**1. Demo-day labelled asks fell through to the model.**
"days/weeks in a year", "hours in a day", chained
"10 plus 20 plus 30" / "100 minus 30 minus 20", "hcf of
12 18" (no "and"), bare "7 table", "perimeter of rectangle
10 5", "emi for loan 100000 rate 10 percent 12 months"
(only "emi loan X at Y for Z" worked), "time distance 120
speed 60", "price with gst 1000 18 percent" / "gst
included 1180 at 18 percent" (reverse GST: 1000 + 180),
"10 percent tip on bill 500", "monthly salary 50000
annual" / "50000 monthly in yearly", "petrol cost 10
litres rate 105", "mileage distance 300 fuel 10 litres" /
"fuel average 300 km 10 litres" (30 km per litre), "age
from date of birth 15 august 2005" / "age calculator
01/01/2000" (DD/MM/YYYY), "marks percentage 420 out of
600", "offer price mrp 2000 discount 30 percent", "ratio
10 20 simplify", "12/18 simplify", "fraction to percent
3/4" / "3/4 in percent" / "0.75 in percent" / "75 percent
in fraction", bare "2 power 10", "temperature 100 f to
c", rupees<->paise, "pick a number 1 to 10", "hello
sangam" / "your name", "pass marks 40 percent of 100",
"five hundred in numbers" were not instant commands, so a
no-model demo user got "Connect a model first" for plain
deterministic tools. Strict whole-message grammar;
look-alikes ("emi in my life story please write", "gst in
india essay please write", "age of my dreams essay",
"mileage of my car story", "ratio in my class plan",
"table for dinner booking") still fall through. Frontend
candidate shapes in step. Live-rate/assumption asks
(currency conversion, CTC in-hand, grade bands) honestly
still fall through — no invented rates.

**2. Suggestion chip could be raw JSON (owner: suggestions
confusing).** Reproduced with the real small model: it
answered the follow-up prompt with `{"answer": "Pune"}`
and that JSON became a clickable chip (clicking would send
JSON as the next message). `parse_followups` now only
accepts plain sendable sentences (no braces/brackets/
backticks/JSON keys; non-string list items dropped), so a
JSON answer parses to nothing and the route falls back to
heuristic chips. A chip must also be a question or plain
request — the model's statements ('Pune', 'I said Pune.')
are rejected the same way. Cached chips from before the
rule are re-validated on read, so old chats stop showing
JSON/statement chips.

Verified working, no fix needed: welcome → create account
in UI; typed draft survives reload; wrong-password login
plain 401, correct login works; document office exports
docx/pdf/md real bytes, bogus format plain 422; automation
draft-first OFF — AI-assist with no model honest 409 and
saves nothing, explicit OFF stays OFF; email draft saved
as draft, send without confirmation plain 422; agent
create → delete → undo journal restores; telling
list/settings/what-needs-me readable; settings theme
persists, invalid plain and does not corrupt; mobile 390
marks% + GST-inverse answered, overflow 0; restart with
old data — login, document, theme, workflow OFF survive;
real mini model noted/Thinking expands/follow-up
completes/history after reload; **every chat routing mode
on the small model (chat/fast/think/heavy/analyze with
task_mode/research with web search) streams a reply with
no error event**; **code run: valid Python prints 42,
syntax error plain 422, runtime error plain, JavaScript
honest 422 "Only Python blocks can run here"**;
**length-limit reply (max_tokens 8) is marked
`truncated: true` in the saved generation so Continue can
offer**; no-model analyze streams an honest plain error
and instant commands still answer; no Traceback either
leg.

Regression pins `tests/test_fix41_e2e.py` (8). Isolated
scratch `/dev/shm/s41e`: fix41+fix40+fix39+fix38 e2e pins
+ `test_p7_13_chat_depth.py` **36 passed** (its two
follow-up expectations updated to sendable chips).

Honest limits: analyze/modes verified at stream level on
the 0.5b model (answer quality of a 0.5b model not
claimed); research web search ran in this sandbox, live
sources on the owner's network unexercised; length-limit
Continue verified via the truncated generation flag, the
full Continue click journey is batch B's surface; code
run is Python-only by design (stated plainly); instant
answers are not persisted as chat history; image/TTS/STT
engines, LAN QR pairing with a real phone and live
providers remain unexercised here; owner's laptop/phone
retest is the real proof. No zero-defect claim.
