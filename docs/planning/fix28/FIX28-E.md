# FIX28-E — customer E2E + first-load trim (worker E)

Phases stopped, no new features, no push/ZIP. Base `cae3ac40`.
Branch `fix28-e`, worktree `~/workspace/sangam-fix28-e`.

Sources: `docs/planning/EPICS.md` (19 epics / 90 stories / 761
points) + requirements; 729 Implemented / 4 Partial / 0 Not
(SG-0095, SG-0184, SG-0189, SG-0676 stay Partial honestly).
Fresh angles vs rounds 23–27: office CSV sheet import → xlsx
export + document artifact md export, chat export → import
roundtrip + bad-version import refused whole, notebook/note +
project/plan lifecycle, agent create + approvals strip/pending +
no-model run honesty, undo journal list + specific-entry undo
restores a deleted notebook, telling collect/what-needs-me/spoken
+ voice status/egress/manifest, Jarvis open-surface + list-mine
instant commands, spoken verb-first percent/discount/tip +
factorial/gcd/lcm/prime/leap/days-until/roman/binary, first-load
lazy modules absent at welcome/composer, mobile 390 instant
answer, REAL mini model pet-name recall + Thinking + reload.

Probe: `tests/e2e/probe_fix28_e2e.py` — real backend + Chromium,
fresh no-model account, plus a REAL mini-model leg (qwen2.5:0.5b
via ollama on 127.0.0.1:11499). Journeys J01–J14. Runs: 9/14 →
12/14 → 12/14 → **13/14 final** (J12 below). First-run failures: J09/J11
product defect (below); J02 probe overreach (artwork.js is eager
by design — the default background — so the check now pins only
the FIX28-E split modules absent); J05/J07 probe-side route
shapes (notebook create is `name`, plan item needs `kind`, agent
run field is `task`). The log-Traceback failures in runs 2–3 were the shared
/dev/shm filling from parallel workers (96% full): the final
run's only failure, J12, is a loguru `OSError: [Errno 28] No
space left on device` writing the backend log — environment,
not product; every customer journey J01–J11 and the real-model
J13/J14 passed in that run. An earlier auto-title-tags 500 in
run 3 coincided with the same disk-full window and did not
recur. The probe now captures Traceback context in the check
detail so a recurrence is diagnosable, not guessed.

## Defects fixed (2 groups)

1. **Everyday spoken sums fell through to the model.**
   "increase 200 by 10 percent" / "decrease 200 by 10 percent"
   (only "10 percent increase on 200" worked), "10 percent more
   than 200", "discount 20 percent on 500" / "tip 10 percent on
   800" (only percent-first forms worked), "factorial of 5" /
   "5 factorial", "gcd of 12 and 18" / "lcm of 4 and 6", "is 17
   prime", "is 2028 a leap year", "days until 2027-01-01", "42 in
   roman numerals", "10 in binary" / "255 in hex" were not
   instant commands — a no-model user got nothing. Strict
   whole-message grammar; look-alikes ("increase my salary by a
   lot", "factorial of the problem", "roman empire", "binary
   options trading", "days until my birthday") still fall
   through. Frontend candidate shapes in step
   (`instant_commands.js`).
2. **First load had 495 B of headroom.** 454,505 B gz against
   the 455,000 budget, so any parallel UI copy addition would
   break it. Palette-only search dedupe/ranking moved to
   `shared/search_rank.js` (the palette is lazy; eager sidebar
   search keeps the minimum-length/empty-state slice in
   `search.js`), and the Settings-only language picker +
   `PACK_META` moved to `shared/i18n_picker.js` /
   `shared/i18n_pack_meta.js` (generator
   `scripts/generate_i18n_meta.mjs` writes/checks both files;
   `--check` passes). Behaviour-identical: same ranking scores
   and dedupe (node-checked), same coverage numbers (hi 100%,
   sat 25%), same picker markup. Measured after: **451,658 B gz**
   (2,847 B saved, 3,342 B headroom, budget unchanged). Artwork
   was deliberately not lazy-loaded: the default background is
   artwork, so a dynamic import would still fetch at boot — that
   would game the pin, not trim the load.

Verified working, no fix needed: welcome→create→composer with
split modules absent from resource entries; CSV sheet import
201 + xlsx export PK bytes, document artifact + md export
carries marker; chat export→import new id with messages, bad
version 422 with no partial chat; notebook+note and
project+plan 201; agent created, approvals strip/pending 200,
no-model run plain 400 "No model available"; notebook delete →
undo journal lists `delete_notebook` → specific-entry undo
restores it; telling collect/what-needs-me 200, spoken 422
clean, voice status/egress/manifest 200; instant "open
documents" + "list my tasks" handled without a model; mobile
390 instant factorial 120, overflow 0, no errors; real mini
model recalls "Piku" across turns, Thinking present/expands,
history survives reload.

Regression pins `tests/test_fix28_e2e.py` (8). Isolated scratch
`/dev/shm/sangam-fix28e`: fix28+fix27 e2e pins, fin5 ranking,
p9 i18n and p51 perf-mobile suites pass together (37 passed).

Honest limits: J12 not green in the final run for the
environment reason above (a clean-disk rerun should confirm
14/14; not claimed here);
mini-model latency is the 0.5b model's under parallel load
(55–130s legs), not claimed fast; agent run with a real model,
image/TTS engines and live providers remain unexercised here;
owner's laptop/phone retest is the real proof. No zero-defect
claim.
