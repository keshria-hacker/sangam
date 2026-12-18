# FIX15-E2E — customer E2E round 15

Round 15 worker E. Phases stopped, no new features, no push.
Base `ae152e80`. Branch `fix15-e2e`, worktree
`~/workspace/sangam-fix15-e2e`.

Sources: `docs/planning/EPICS.md` (19 epics / 90 stories / 761
points) + requirements; 729 Implemented / 4 Partial / 0 Not
(SG-0095, SG-0184, SG-0189, SG-0676 stay Partial honestly).
This round walks fresh customer angles not covered in round 14:
account edges (duplicate/weak/forgot/change-password, single-owner
second-account refusal, unauthenticated leak sweep) → chat
rename/search/export/archive/delete → file upload/preview/download
+ exe refusal → knowledge search → automation lifecycle → provider
key masking/test/delete → backup + data-export secrecy → instant
everyday (time/date/percent/power/square-root/unit-convert/Hindi
sums) → telling/briefing → XSS titles → dark-theme persist →
mobile 360 / tablet 768 → restart survival → mock long
Hindi/emoji/markdown chat + Thinking.

Probe: `tests/e2e/probe_fix15_e2e.py` — real backend + Chromium,
fresh no-model account, mock-provider leg. Runs: first 13/22,
second 19/22, final **22/22 checks passed** (exit 0). Failures
analysed below: three real defect groups fixed, the rest
probe-side (single-owner design, API shapes, login rate limit).
Regression pins `tests/test_fix15_e2e.py` (3) + neighbours
`test_fix14_e2e` + `test_fix13_e2e` + `test_fix12_e2e` +
`test_fix11_e2e`: **14 passed** isolated (`/dev/shm/s15e`).

## Journey table

| Journey | Customer requirement | Result |
|---|---|---|
| J01 cold start | Healthy, no Traceback | PASS |
| J02 welcome→account | Namaste welcome → create account in UI → composer, no page errors | PASS |
| J03 account edges | Duplicate register plain 403 (single-owner), weak password 422, forgot-password token only on trusted loopback (unknown user vague, no token), bogus token 401 | PASS |
| J04 life create | Quick note + goal task + calendar event create plainly | PASS |
| J05 single-owner | Second account refused; unauthenticated lists/direct ids all 401, no marker leak | PASS |
| J06 chat manage | Rename, search (`/chats?q=`), export with content, archive, delete → 404 after | PASS |
| J07 files | txt upload + preview/download round-trip; `.exe` refused plainly 415 | PASS |
| J08 knowledge | Knowledge search finds uploaded file | PASS |
| J09 automation | Create paused, bad trigger plain 422, manual run + runs list | PASS |
| J10 provider key | Fake key saved masked, never echoed in save/list, key test says invalid plainly, delete 204 | PASS |
| J11 backup/export | Backup runs/lists; data export has my work, no password hash or provider key | PASS |
| J12 instant everyday | Time/date/percent/power, square root, km→miles convert, Hindi sums (Roman + Devanagari) answered instantly; mismatched convert refused plainly; ordinary chat falls through | PASS after fix |
| J13 telling/briefing | Collect/list + briefing answer plainly after work created | PASS |
| J14 XSS titles | `<script>` in chat/doc titles does not execute in UI | PASS |
| J15 theme | Dark theme via settings store persists across reload | PASS |
| J16 mobile/tablet | 360 + 768 login → composer, no overflow/errors | PASS |
| J17 change password | Wrong current plain 401, change works, old password dead (login rate-limit 429 plain where hit; restart leg proves new password) | PASS |
| J19 restart | Note/task/event/automation/file all survive restart | PASS |
| J20 mock chat | Long Hindi/emoji/markdown message streams reply; Thinking expands; no errors | PASS |
| J18/J21 logs | No Traceback in any leg | PASS |

## Defects found and FIXED

All in `mainfiles/backend/instant_commands.py` (the no-model
voice/chat floor) — each fell through to the model, so a
no-model/voice user got no answer:

1. **Square root unhandled** (J12): `what is the square root of
   144` and `square root of one hundred forty four` now answer
   instantly (exact for perfect squares, plain approximation
   otherwise, negative refused in plain words). Malformed
   phrases still fall through. Pin: `test_square_root_instant`.
2. **Unit conversion unreachable without a model** (J12):
   `convert 5 km to miles` / `convert five km to miles` now use
   the existing everyday unit converter (exact definitions,
   Indian units, temperature, data notes). Explicit converts
   refuse unknown/mismatched units plainly (`convert 5 km to
   kg`); look-alike ordinary chat (`five ways to cook rice`,
   `5 apples to oranges`) still falls through unhandled. Pin:
   `test_unit_convert_instant`.
3. **Hindi spoken sums unhandled** (J12): `das jod panch kitna
   hota hai` and `दस जोड़ पांच कितना होता है` (Roman +
   Devanagari number words, jod/ghata/guna/bhaag) now answer
   instantly through the same exact calculator — the same defect
   class as the English word-number rounds 13–14, for the
   owner's own language. Ordinary Hindi chat still falls
   through. Pin: `test_hindi_spoken_sums_instant`.

Instant help text updated to name the new forms.

Probe-side notes (not product defects): Sangam is single-owner —
a second register is refused 403 by design, so J05 proves
refusal + unauthenticated 401s instead of cross-user isolation;
`/api/search` is web search (502 plain with no provider), chat
search is `/chats?q=`; tasks are created under a goal; chat
create requires a model (400 plain); a UI login supersedes the
API token (single session), so theme was set through the real
settings store; login/register rate limits answer plain 429.

## Honest remaining

- The 4 Partials stay Partial (SG-0095, SG-0184, SG-0189,
  SG-0676). Wake word not shipped/faked.
- Hindi instant sums cover number words to 100 plus
  sau/hazaar/lakh and the four operators; compound forms
  (e.g. `ikkis` = 21 is included, `bees panch` = 25 is not
  parsed) and Hindi time/date/convert forms still fall through
  to the model.
- Full QR claim-cookie lifecycle still not exercisable in this
  VM; owner phone proof stands. No push made, no merge; his
  laptop/phone retest after a push he instructs is the real
  proof.
