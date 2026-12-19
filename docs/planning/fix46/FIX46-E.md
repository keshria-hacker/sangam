# FIX46-E — customer E2E every-feature audit

Phases stopped, no new features, no push/ZIP. Base `dd421af6`.
Branch `fix46-e`, worktree `~/workspace/sangam-fix46-e`.
Owner round-40 retest: chat + research working, replies stop
at length limit, suggestions/thinking confuse, analyze and
other features not working, code not proper; output must be
transparent — no white box, no black box.

Probe: `tests/e2e/probe_fix46_e2e.py` — real backend +
Chromium, fresh no-model account, plus a REAL mini-model leg
(qwen2.5:0.5b via ollama on 127.0.0.1:11499). K01–K22:
welcome -> create account -> draft survives reload -> analyze
comma-list in composer (no model) + **transparent output
measured** (assistant `.msg.assistant` and `.msg-body`
computed background both `rgba(0, 0, 0, 0)`) -> wrong-password
plain -> instant floor FIX46 forms -> document office exports
-> automation draft-first OFF -> email draft never sends ->
agent create/delete/undo restore -> telling -> settings
persist + invalid plain -> single-owner isolation + wrong
shapes + sheet export -> mobile 390 -> restart/old data ->
real mini model streaming + Thinking + follow-up + history ->
every chat mode -> code run -> **K22 K18 isolation: same long
ask direct via API stream** -> suggestion chip click ->
length-limit truncated -> no-model analyze honest.

Run (shared box, load up to ~7.7, parallel agents on the same
ollama): **19/22 PASS**.

## Defects fixed (7 groups, all instant no-model floor)

Customer phrasings that fell through to a tiny/no model
although deterministic:

1. **Amount-first GST.** "1000 with 18% gst", "1000 plus gst
   18 percent", "1000 including 18 percent gst" (total 1180).
2. **Bare simplify + fraction-of.** "simplify 12/18" (2/3),
   "ratio 12:18 simplify" (2:3), "what is 3/4 of 100" (75).
3. **Distance/time speed forms.** "distance at 60 kmph for
   3 hours" (180 km), "time to cover 120 km at 40 kmph"
   (3 hours).
4. **Rectangle area by.** "area of rectangle 5 by 4" (20).
5. **Bill split.** "bill 1200 split 4 people" (300 each).
6. **BMI attached units / weight-height order.** "my bmi
   70kg 175cm", "weight 70 height 175 bmi" (22.9).
7. **Hinglish percentage/discount.** "600 mein se 450 ka
   percentage" (75 percent), "mera percentage 450/600 hai",
   "1000 par 20 percent discount kitna" (800).

Frontend candidate mirror updated for all. Look-alikes
("gst story 1000", "simplify my life", "bill split story",
"mera percentage in life", "ratio in my essay", "my bmi
story", "1000 par discount story") still fall through.

## Verified working (no fix needed)

Welcome/account/login, **transparent output (computed
rgba(0,0,0,0) on message + body)**, document docx/pdf/md +
sheet csv/xlsx real bytes, automation draft-first OFF, email
draft never auto-sends, agent create/delete/undo, telling,
settings persist, isolation + wrong shapes 422 plain, mobile
390 no overflow/errors, restart/old data, all six chat modes
stream on real 0.5b, code Run valid + class Snake + plain
syntax/runtime errors + js honest 422, length-limit reply
marked truncated, no-model analyze honest plain, **K22 long
ask direct API stream answers** (200, 62,569 B, no error
event; 136 s under contention, first text 51 s).

## Tests

Regression pins `tests/test_fix46_e2e.py` (6). Isolated
scratch `/dev/shm/sangam-fix46e`: fix46 + fix45-e2e +
fix44-e2e **18 passed**. JS `node --check` clean.

## Honest remaining

- **Suggestion chip click (K18) still FAILS in UI** — long
  ask drops again: "No reply — qwen2.5:0.5b could not get an
  answer / Sangam could not reach a model", draft kept in
  the box + Retry offered (behaviour correct), chip never
  reached; 401 console errors + ERR_ABORTED polls
  (plan-usage/approvals/settings) seen. **New isolation
  evidence (K22): the identical long ask direct via API
  stream PASSes** — so backend + provider path can answer
  it; the drop is in the UI send path (history/context/
  tools payload, stream handling, or a timeout under slow
  generation), for the seam/chat owner to trace. Not fixed
  here; do not claim chips work.
- **K02 draft-survives-reload FAILED this run** (kept=''
  after reload polling; analyze + transparent output in the
  same check passed, no page errors). Passed in FIX43–45
  runs; intermittent under load or a real race — owner/chat
  to confirm, not claimed fixed.
- **K14 real-model check FAILED on its gates, journey
  itself completed**: follow-up answered "Pune." correctly
  and history survived reload, but no "done" word in the
  tail and Thinking toggle not found (219 s under load).
  Thinking visibility remains unproven this round.
- Length Continue verified at stream level (truncated
  flag, K19); Continue button click in UI not exercised.
- Media engines, live providers, LAN QR pairing with a
  real phone unexercised. No zero-defect claim; owner's
  laptop/phone retest is the real proof.
