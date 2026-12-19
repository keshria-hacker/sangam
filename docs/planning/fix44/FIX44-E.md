# FIX44-E — customer E2E every-feature audit

Phases stopped, no new features, no push/ZIP. Base `a40aee6c`.
Branch `fix44-e`, worktree `~/workspace/sangam-fix44-e`.
Owner round-40 retest: chat + research working, replies stop
at length limit, suggestions/thinking confuse, analyze and
other features not working, code not proper; output must be
transparent — no white box, no black box.

Probe: `tests/e2e/probe_fix44_e2e.py` — real backend +
Chromium, fresh no-model account, plus a REAL mini-model leg
(qwen2.5:0.5b via ollama on 127.0.0.1:11499). K01–K21:
welcome -> create account -> draft survives reload ->
analyze comma-list answered in composer (no model) +
**transparent output measured** (assistant `.msg.assistant`
and `.msg-body` computed background both
`rgba(0, 0, 0, 0)`) -> wrong-password plain -> instant
floor FIX44 forms -> document office exports -> automation
draft-first OFF (AI draft saves/activates nothing, honest
409) -> email draft never sends (send needs confirm) ->
agent create/delete/undo restore -> telling -> settings
persist + invalid plain -> single-owner isolation (2nd
register 403 plain, bogus token 401, no list leak) +
wrong-shape inputs plain 422 + sheet csv/xlsx export ->
mobile 390 -> restart/old data -> real mini model streaming
+ Thinking + follow-up ("Pune" correct run 2) + history ->
every chat mode (chat/fast/think/heavy/analyze/research)
-> code run valid/class-Snake/syntax/runtime/js ->
suggestion chip click -> length-limit truncated (Continue
can offer) -> no-model analyze honest + instant answers.

Run 1 **18/21**: K02 probe selector wrong (analyze itself
answered in composer; selector fixed to `.msg.assistant`),
K14/K18 dropped under shared-model contention. Run 2
**20/21**: everything PASS except K18 chip — the long ask
itself dropped again ("could not reach a model", draft kept
in the box + Retry shown, correct behaviour; chip click
itself unproven, same as FIX43-E). Thinking toggle clicked
run 1, not found run 2 (check does not gate on it).

## Defects fixed (6 groups, all instant no-model floor)

Customer phrasings that fell through to a tiny/no model
although deterministic:

1. **Analyze comma list + stats heads.** "analyze
   10,20,30" / "analyze numbers: 10,20,30" fell through —
   the number token ate the whole comma list as one grouped
   number (102030). A bare comma list whose groups are not
   all 3-digit grouping is now a value list ("analyze
   1,000 2,000" still reads 1000/2000). "data analyze …",
   "statistics/stats/summary [of] 10 20 30" now answer
   instantly like "analyze …". Frontend candidate mirror
   updated — composer answers with no model (K02).
2. **Marks/money forms.** "marks 450/600 percentage",
   "i got 450 out of 600", "450/600 percentage" (75%),
   "add gst 18% to 1000" (word order twin), "price after
   30 percent discount on 1000" (frontend candidate existed,
   backend declined), "mrp 1000 discount 30 percent",
   "share/divide 900 among 4 people", "loan emi …" /
   "emi calculator …" word orders.
3. **CGPA/attendance value-first.** "cgpa 8.5 to/in
   percentage", "attendance 80 present out of 100",
   "attendance percentage 80 out of 100", "80 out of 100
   attendance".
4. **Geometry/speed bare forms.** "circumference radius 7",
   "diagonal of rectangle 3 4", "speed 100 km in 2 hours".
5. **Arith/misc.** "how much is 250 plus 175", "multiply
   6 and 7", "count words …", "coin toss", "multiplication
   table for 7", "today date", "age from 2000-01-01",
   "todo buy milk" (task; "todo list app essay" falls
   through).
6. **Reminder after/in without "to" (real misparse).**
   "reminder after 10 minutes drink water" saved a
   due-less reminder titled with the span; "reminder in
   10 minutes …" refused. Both now keep title + due,
   like the "… to …" twin.

Look-alikes ("summary of my life story", "statistics in
india essay", "share my feelings", "attendance in school
essay", …) still fall through to the model.

## Verified working (no fix needed)

Welcome/account/login, draft survival, **transparent
output (computed rgba(0,0,0,0) on message + body)**,
document docx/pdf/md + sheet csv/xlsx real bytes,
automation draft-first OFF, email draft never auto-sends,
agent create/delete/undo, telling, settings persist,
wrong shapes 422 plain, mobile 390 no overflow/errors,
restart/old data, real 0.5b streaming + follow-up +
history, all six chat modes stream, code Run valid +
class-based Snake + plain syntax/runtime errors + js
honest 422, length-limit reply marked truncated, no-model
analyze honest plain.

## Tests

Regression pins `tests/test_fix44_e2e.py` (6). Isolated
scratch `/dev/shm/sangam-fix44e`: fix44 + fix43-e2e +
fix42-b + fix41-e2e + fix40-e2e **35 passed**; fix43 +
fix42 backend **20 passed**. JS `node --check` clean.

## Honest remaining

- Suggestion chip click (K18) unproven again: the long ask
  dropped in both runs under parallel workers sharing the
  0.5b model ("could not reach a model", draft kept, Retry
  offered — behaviour correct, chip not reached). Seam
  re-run with a quiet model should close it; if it drops
  quiet too, the long-ask timeout is a real defect to fix.
- Length Continue verified at stream level (truncated
  flag, K19); the Continue button click in UI not exercised
  here (needs a UI truncation, not forced).
- Thinking toggle found+clicked run 1, not found run 2;
  owner retest is the proof.
- Media engines, live providers, LAN QR pairing with a
  real phone unexercised here. No zero-defect claim;
  owner's laptop/phone retest is the real proof.
