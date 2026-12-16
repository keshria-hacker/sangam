# P36-CREATIVE-EVERYDAY — creative/everyday depth, no-AI first (2026-12-16)

Branch `p36-creative`, base `684d0db5` (Phase 35 COMPLETE).
Counts 729/4/0 unchanged; language held; flagged (voice
cloning/FaceSwap/analytics/OS tweaking) untouched; local only,
no push/packaging, coordinator merges. No new route, tool,
table or Alembic revision: everything rides existing surfaces
(`POST /everyday/text`, `everyday_tool` agent tool, lazy
frontend module), so route/tool/table shape is unchanged
(+1 test file, 579 test files / 573 top-level in this
worktree — coordinator reconciles the merged count).
DESIGN.md followed: plain labels first ("Newspaper bill",
"Parking charge", "Cricket run rate", "Bread hydration"),
no new visual language, no duplicate title bar, options added
to the existing everyday select in the lazy Calendar module
so first load does not grow. Approval rules preserved:
`everyday_tool` stays read-only pure compute. Password maker
stays out of the agent tool (pinned by test). All eight new
tools are agent-exposed: each is pure arithmetic/explanation
on numbers or text the user enters; subnet only explains, it
changes nothing; the SMS message is counted, never stored.

## Audit (probed in code before claiming a gap)

Already present, therefore NOT rebuilt: everything in the
P35 record and earlier (auto fare/parcel/catering/fees/
frame/timelapse/voiceover/chmod; gold/wage/printing/milk/
sheet-cut/yarn/pump/bus-pass; slab bill/CGPA/steel/plaster/
EV/recharge/grain/dilution; rainwater/LPG/stairs/power
bank/video size/typing/rent rise; concrete/solar/appliance/
field/list total/numbers/music; unit price, shop margin,
cash, inverter, download, bricks, wallpaper; print size/
fabric/knitting/garden/tempo/tank; recipe, paint/tiles,
travel, pay, tip/split, SRT/VTT, exact-paise money, fuel/
electricity/marks+attendance, SIP/clock/fractions, units,
ratio/Roman, amount in words/percent, colour, QR, money/
date tools, photo ops, speakable/transcript/subtitle voice
prep, encode/hash/regex code text). A laundry/ironing bill
was considered and dropped as too close to the existing
shopping-list total. Verified absent (searched
`everyday.py`, `life.js`, `feature_tools.py`, plus the wider
backend/frontend for newspaper bill, parking charge, cricket
run rate, SMS segments, candle batch, baker hydration, slow
motion, subnet/CIDR): all eight below. No medical, financial
or safety advice: every price, pace and percent is the
user's own entered number — Sangam does the arithmetic and
refuses plainly when honesty needs more (missed days above
the regular days entered, a cricket ball digit above 5, a
target already reached, fragrance above 50%, playback not
slower than recording, an IPv6 address in an IPv4 tool).

## Landed (all local, deterministic, stateless, no AI)

1. **Newspaper bill** (`text_tool` action
   `newspaper_bill`): "newspaper 26 regular days at ₹6, 4
   sundays at ₹10, missed 2 regular days, delivery ₹50" →
   24 billed regular days ₹144 + Sundays ₹40 + delivery
   ₹50 = ₹234. Sunday/missed/delivery optional in that
   order; missed days are regular days only, so which days
   were missed is never guessed. Note: holidays, special
   editions, a missed Sunday and old balance are the
   vendor's bill.
2. **Parking charge** (`parking_charge`): "parking 5
   hours, ₹40 first 2 hours, ₹20 each extra hour, daily
   cap ₹150" → ₹100. A part extra hour counts whole
   (2.5 hours → ₹60); the cap bites per day and past 24
   hours each day restarts (30 hours → ₹270 capped,
   ₹600 uncapped). Note: grace minutes, lost-ticket fees,
   taxes and operator rounding excluded.
3. **Cricket run rate** (`cricket_run_rate`): "cricket
   score 180 for 3, overs 32.3 of 50, target 287" → 195
   balls bowled, 105 left, 107 needed, scoring 5.54 an
   over, required 6.11. Overs are cricket notation
   (32.6 refused: balls run 0–5); all-out and no-balls-
   left states state plainly with no invented required
   rate. Note: DLS/revised targets not modelled.
4. **SMS segments** (`sms_segments`): "sms: your message"
   or "sms ₹0.25 each: your message". Plain (GSM-7) text
   160 units in one segment then 153; extension characters
   (€ { } etc.) count two units. Any Hindi/emoji makes
   the whole message unicode: 70 then 67, emoji two units
   (71 Hindi letters at ₹0.20 → 2 segments, ₹0.40). Note:
   operator counting, template rules and taxes govern the
   real bill; only the entered price is used.
5. **Candle batch** (`candle_batch`, creative making):
   "candles 12 jars, 200 g wax each, fragrance 8%, wax
   ₹450 per kg, fragrance ₹1200 per kg" → 2.4 kg wax,
   192 g fragrance (percent of wax weight), ₹1,310.40 in
   all, ₹109.20 a candle. A missing price never fakes a
   total (fragrance percent without its price → amounts
   only). Note: supplier limits and a test burn govern;
   this arithmetic does not approve a recipe.
6. **Bread hydration** (`baker_hydration`, creative
   kitchen): "bread flour 500 g, water 350 g, salt 10 g,
   yeast 5 g" → hydration 70%, salt 2%, yeast 1%, dough
   865 g; reverse "bread dough 1000 g, hydration 70%,
   salt 2%, yeast 1%" → flour 578.03 g, water 404.62 g,
   salt 11.56 g, yeast 5.78 g. Every percent is of flour
   weight. Note: flours drink differently, the recipe
   governs; arithmetic, not baking advice.
7. **Slow motion** (`slow_motion`, creative video):
   "slow motion 10 seconds at 240 fps, play at 24 fps" →
   2,400 frames, plays 1:40, 10x slower; frames form and
   minutes accepted. Playback at or above the recording
   rate refused plainly. Note: dropped/variable frames,
   shutter blur and sound not modelled.
8. **Subnet** (`subnet_calc`, code): "subnet
   192.168.1.10/24" → network 192.168.1.0, broadcast
   .255, mask 255.255.255.0, 256 addresses, 254 usable,
   .1–.254; mask form accepted, /31 (2 usable) and /32
   (single host) explained honestly, IPv6 and
   non-contiguous masks refused with the example. Note:
   explanation only, changes nothing; router assignment
   is the router's setting.

Licence/credit: no external code copied; stdlib (`decimal`,
`fractions`, `ipaddress`) only. GSM-7 alphabet is the
standard SMS character set, written out as data.

## Evidence

- Failing-first: `tests/test_p36_creative_everyday.py` **9
  failed** pre-fix → **9 passed** post-fix (isolated runner,
  scratch `/dev/shm/p36cre`): newspaper Sunday/missed/
  delivery + refusals; parking part-hour/cap + refusals;
  cricket overs-and-balls/required rate + refusals; SMS
  plain/unicode/emoji/priced + refusals; candle wax/
  fragrance/cost + refusals; baker percentages both ways +
  refusals; slow-motion frames/playback + refusals; subnet
  /24, mask form, /32 + refusals; routes (all eight
  actions, unauth refused), agent enums/descriptions,
  password absent from the agent enum, UI labels.
- Neighbours: new + P35–P20 creative + P19/P18 everyday
  **136 passed** (isolated runner). Additions are in a lazy
  module (8 select options in life.js), so first-load does
  not grow.
- Chromium probe (Playwright, real browser, fresh scratch
  DB, no provider): register through the real UI, skip
  setup, command palette (Ctrl+P) → Calendar everyday form
  ran all eight new actions with correct results shown
  (bill ₹234, parking ₹100, required 6.11, 1 SMS segment,
  candle ₹1,310.4, hydration 70%, slow motion 1:40,
  subnet 192.168.1.0/24), mobile 390px overflow 0,
  **12/12 checks, 0 page errors**.
- Gates: node --check clean on the touched JS module,
  frontend modules **155/155** parse+link
  (`--experimental-vm-modules`), design-slop **0 FAIL / 1
  deliberate WARN**, `count_docs_numbers.py --check-arch`
  exit 0 (1,329 routes / 111 modules / 184 tables / 155 JS /
  579 test files in this worktree), ruff on touched backend
  + new test **188 = base 188** (three findings in added
  ranges fixed; new test file itself clean).
- Extra edge probes (manual, same venv): "rs" spelling
  newspaper with every regular day missed (delivery only);
  30-hour parking across two capped days; cricket all out
  and no balls left; SMS extension characters (€, braces)
  and priced long Hindi; candle amounts with a missing
  fragrance price (no total faked); reverse baker without
  salt/yeast; minutes-form slow motion; subnet /31,
  non-contiguous mask and IPv6 refusals. Out-of-order
  clauses (daily cap before the base prices), "sms"
  without the colon, and overs 32.10 refused with the
  example.

## Honest leftovers

- Newspaper bill bills the entered regular/Sunday counts;
  holidays, special editions and a missed Sunday stay the
  vendor's bill, not modelled.
- Parking charge restarts the first-hours price each day
  and counts part extra hours whole; an operator with
  grace minutes or different rounding will differ — the
  note says match the receipt.
- Cricket run rate is plain score arithmetic; DLS and
  other revised-target rules are not modelled and the
  official scorecard governs.
- SMS segments follow the standard plain/unicode limits;
  an operator's own counting, template (DLT) rules and
  taxes can change the bill.
- Candle batch is wax-weight arithmetic; supplier
  fragrance limits, wick choice and burn testing govern
  safety and quality, none of which this approves.
- Bread hydration is flour-weight arithmetic; flour
  absorption and the baker's recipe govern the dough.
- Slow motion assumes the entered frame rates are exact;
  variable-frame-rate phone video can drift from it.
- Subnet explains IPv4 only; IPv6 is refused plainly, and
  which addresses a router hands out is not decided here.
- ARCHITECTURE.md test-file count updated in this worktree
  (578 → 579, 573 top-level); the coordinator reconciles
  the merged Phase 36 count across parallel batches.
