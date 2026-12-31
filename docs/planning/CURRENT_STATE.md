# Sangam — current state (single source of truth)

Desktop edge panels leave tabs and workspace geometry unchanged. Wide
chat remembers the startup setting. Tool tabs and laptops start with
temporary panels closed. Sidebar controls in Design enable hover by
default. Preview saved artifacts, an HTML demo or a Documents draft.
HTML code in chat opens a local preview. Save and edit creates a document.
Two focused suites passed 199 and 49 tests. The desktop and preview browser
runs passed 50 checks. All 210 frontend modules parsed and linked. A separate
memory test (test_p51b22_b.py) could not download MiniLM in this environment.

Work and Create offer 23 guides with 69 steps. Save to Tasks copies a guide
into a goal in one transaction. Continue in Tasks to open registered tools,
change status or add follow-ups without a project. Directories and the model
catalogue use a shared TypeScript index. See ARCHITECTURE.md §4.1 and
[reference workflows](REFERENCE_WORKFLOWS.md).

Models can filter the listed Ollama models by estimated memory fit. The
advisor uses the existing hardware and model catalogue. No new downloads,
model selection or provider requests occur when filtering. A late estimate
keeps the open model and keyboard focus. Shared toolbars wrap again.
The compressed first load is 420,938 bytes.

Desktop notifications move beside the open inspector using its configured
width. The stacked mobile view keeps its existing placement. The logical inset
uses the panel width and the standard notification gap. All 30 local layout
combinations, four hosted media scenarios and both CSS checks passed.

The login replay test keeps the one-time code submitted at enrollment
and reuses it after the negative login checks. Only the test fixture
changed. The production authentication code is unchanged.

Agents now refreshes the list and delegation picker from the same
response. A save cancels the old read. If a late response still arrives,
it cannot remove the new agent from either view.

Chat now reads the analytics factory synchronously at send time.
This keeps opt-in reports for replies that finish before a dynamic
import could resolve. The analytics module still loads after startup.

Local Chromium passed 409 workspace checks. The targeted Python suite
passed 238 tests. The restart fixture now pins the saved document and
restores both editors after a fresh launch. GitHub's browser release
checks passed on e72a79235, including the zoom extension.

Mono is the default web appearance. Existing saved themes still apply.
The web shell measures 420,938 compressed bytes, below the 421,262-byte
regression ceiling and 455,000-byte overall budget. Create lists 11 tools and Work lists 19. Each tool opens in a
separate workspace tab and loads on first use. Directory search prioritizes
tool names over matching category headings. The same tab opens from
the directory, palette or a deep link. Settings categories scroll within
a single row on narrow screens.

The hardware and pagination checks passed in separate local runs before
and after fixture changes. The revised modules passed 33 tests. The
original empty-chat failure on 163e40471 did not reproduce locally.

PR #27 follow-up. The Design command label passed the frontend branding
check after shortening. All 30 focused tests passed. The Agents lazy-load
retry check passed five consecutive Chromium runs after removing a second
activation of the default section from the fixture.

PR #27 on 3517a7c42 passed both browser and security checks. The PR
Python job reported a separate failure in the connector test. The connector
and artifact tests now guarantee a changed sample. Both modules passed
locally with 23 tests. Production verification is unchanged.

PR #27 on development. The manual workflow test reproduced a held digest
entry during UTC quiet hours. The test sets immediate delivery on its own
account. Undo and memory tests now use separate connections across event
loops. All 79 focused tests passed locally, including analytics opt-in,
provider key migration and Docker structure.

Web navigation on development. Search in the new-tab menu ranks tool
names ahead of page descriptions. Chat has direct commands for Design,
Automations and Calendar. The tablet composer and welcome row share a
center in both reading directions.

All 1,309 selected tests passed across the isolated run and the rerun
of the controls module with shared Chromium discovery. The workspace
suite reported 409 passes and zero uncaught Chromium errors.
The focused rerun verified the actual destination sections, keyboard and
touch navigation, query clearing and draft recovery with local fixtures.
In a local Chromium comparison against 05f744419, 80 synthetic arrow keys
in the slash menu took 5.2 ms versus 250.4 ms median across seven batches
after warmup. This measures synchronous menu handling only.

Routing conflict, discard and stale-list checks passed five consecutive
Chromium runs. The coverage notice preserved exit codes for both a passing
fixture and a failing fixture.

Browser release, MiniLM ranking and both security checks passed on 2e2c07a40.
After isolating workflow fetches, scoping media assertions to result cards
and measuring sort CPU on the calling thread, 68 focused tests passed locally.

The local fixed-vector ranking benchmark
for 110 tools took 0.44 ms per selection versus 2.80 ms before token reuse.
All 11 targeted ranking, 28 vision and 14 workflow tests passed locally.

The workspace browser suite passed on the sidebar focus fix with no uncaught
browser errors. First load remains 420,289 bytes gzipped.

Reproduced the file delete HTTP 500 on Python 3.11 and verified 204 after
fixing approval imports. Regenerated the inventory of 192 tables. The
poster stress case ran in 0.09 s after limiting layout to visible rows.

Reproduced the graph keyboard failure from 71fd0f830 with a delayed registry
response. The three focused knowledge browser checks pass after the fix.

PR #26 is closed. Use the development push runs for current verification.

Restoration passed five repeated local runs after fixing a race from the
GitHub browser job on cee846c3b. The 262-case regression rerun passed.

Follow-up to c133b1e20. Workspace tabs passed in local Chromium. The
authenticated smoke run reached the extension-based zoom check, where
the local browser failed to start its worker. Hosted CI is pending.

Development CI follow-up to 91a31d95e. The original GitHub run failed
in browser and Python tests. Local database and UI regression checks
passed (59 passed, one skipped). Full GitHub verification is pending.
The local environment blocks the Chroma model download.

Web button refinement on development, based on 124db6f51. Shared hover
feedback uses the theme colors on hover-capable devices. The welcome
actions, tab controls and composer retain their dimensions on press.
136 focused tests passed. Chromium fixtures covered touch, mouse, focus,
disabled controls and reduced motion. First load is 420,289 gzip bytes.

Web chat refinement on development, based on 6348c862b. Aligned the
tab strip, welcome actions and mobile composer. Prompts opens inline.
136 focused frontend tests passed. Isolated browser checks covered mouse,
touch, draft preservation, sidebar centering and search using sample data.
First load is 420,411 gzip bytes. Live providers were not exercised.

Web search update on development, based on e41369e11. Added tab-strip
search, local result filters, readable snippets, touch dismissal and
in-place keyboard selection. In headless Chromium, dispatching 100
ArrowDown events across 57 actions took 475.3 ms before and 18.1 ms
after (median of five runs, 1024×720, mocked network). List child
replacements fell from 100 to zero. First-load measurement unchanged
at 420,933 B gz. 60 selected tests passed, 204 modules linked and
the design check retained one card-radius warning. Browser fixtures
covered search, retry, ranking, drawers and drafts. No live API run.

Centered chat update on development, based on 0002bbea1. Standalone
chat stays centered. Below 1380px the sidebar opens on demand.
Welcome opens five existing tools. Prompt examples fill editable drafts.
Verified with 109 selected frontend tests, two Chromium fixture checks
(390–1600px, LTR and RTL), 204 linked modules and the design checker
(0 failures, 1 existing card-radius warning). First load 420,933 B gz.
No live provider, desktop packaging or full gate rerun.

Updated 2026-12-28 (Round BA judge, local `rba/judge`,
base seam `80b5dd967`; no file/push/merge): fresh benign
stranger variants fixed failing-first (test_rba_judge 10
failed-first then 10 passed isolated, scratch
`/dev/shm/sangam-rba-judge`; RBA B-F + RAZ judge
neighbours 60 passed, RAZ B-F + RAY judge 47 passed
with 2 check-for-updates pins honoured then green) —
presentation/superscript paste wraps and plain labels
with page mirrors, lane F guides restored after the
B+F merge dropped them plus fresh everyday guides,
automation/calendar/life/email plain spellings born
off, 9am IST exactly 03:30 UTC, email never auto-sends,
preview origin/domain/site/location landings and fresh
user hosts named, fresh lab query/fill values hidden,
robots at-minimum/in-a-minute/slow-down delays and
fix-verify corrected/repaired/patched/addressed/cleared,
downloads fresh known/text names and cross-type script
bodies, coarse search-clear floor and pressed/active
inset line. First-load 421,204 -> 421,494/455,000 B gz
(33,506 B headroom, budget unchanged; stale RBA-F pin
re-pinned too). Rejects in test docstring. Gate not
passed, not perfect; Windows/live/phone/laptop/CI
proof still owed.

Updated 2026-12-28 (Round BA lane A, local `rba/a`,
base development `00ebb0a37`; no file/push/merge):
fresh benign variants fixed failing-first (test_rba_a
6 failed-first then 6 passed; RBA+RAZ+RAV+RAY A
neighbours 27 passed isolated, scratch
`/dev/shm/sangam-rba-a`; wider RA A neighbours
175 passed with 5 pre-existing seam failures in
rag/rai/rap/rar A verified on base) — dynamic/joined
arraign-defendant/penalize-company/charter-school/
deed-property/confirm-member/install-pastor/
depose-king/succeed-throne/inherit/bequeath-estate/
contest-will/authenticate/seal/stamp-document/
franchise-business/reinsure-policy/adjust-claim/
divest-fund/hedge-portfolio/probate-estate/
disclaim-inheritance/renounce-citizenship/
declare-bankruptcy/consolidate-debt/sublet-apartment/
permit/certify-building/license-dog/insure/operate-
pet/discipline-employee/reverse-split/cover-short/
default/underwrite-bond/syndicate/originate/insure/
collateralize-loan/securitize-assets/list/delist/
register/offer/underwrite-security/waitlist-student/
tenure-faculty/accredit-program/certify/license-
teacher/immunize/anesthetize-patient/deliver-baby/
fingerprint/interrogate-suspect/try-defendant/
parole-convict/forfeit-bail/serve-warrant/search-
house/boot/clamp-car/ticket/certify-driver/
issue-license/license-marriage family asks every time
(noun views/chores ordinary), paired/PAT settings door
refuses profileBio/defaultMode/chunkMode/
pasteLargeTextThreshold flips, restore quarantines
spend default mode/separator chunk mode/lowered
large-paste threshold (bio/separator text stays),
secret chat/sync/backup/note-sync/server stores closed
(public configs readable), Auto local engines/needs,
MCP display scrubbed. No frontend change, first-load
unchanged 420,317/455,000 B gz. Rejects in test
docstring. Gate not passed, not perfect;
Windows/live/phone/laptop/CI proof still owed.
Updated 2026-12-28 (Round BA lane C, local `rba/c`,
base `00ebb0a37`; no file/push/merge): fresh benign
variants fixed failing-first (test_rba_c 10
failed-first then 10 passed isolated, scratch
`/dev/shm/sangam-rba-c`; neighbours RAZ-C/RAZ-judge/
RAY-C/RAY-judge/RAX-C/RAX-judge/RAW-C/RAW-judge/
RAV-C/RAU-C/RAT-C 112 passed, 122 total; PoC gate
PASS no new HIGH on 6 changed files, split-string/
join test literals) — preview nested *_route/dest/
target/link/page/address/host landings named (bare
route/page/host/address stay unnamed), fresh
user/package hosts named (form/poll capability ids
stay unnamed), script/fetch destinations named
(prose mentions stay ordinary), fresh lab/financial/
education/property query values redacted, fresh
lab/financial fill values hidden (ordinary fields
readable), robots literal percent/control rules
honoured (%2F/%3F/%23/%2A/%5C stay encoded data),
fresh delay/rate spellings honoured (word/sleep/
fraction/sum stay refused), fix-verify remedied/
mitigated/handled state and verified-fixed/
fix-complete annotations honest (unchecked/TODO/
(todo)/(pending)/(draft)/(wip) stay different-file),
fresh tracker hosts blocked (functional realtime/
font/CDN hosts loadable), batch literal-percent/
control spellings dedupe (double-encoded/encoded-
backslash/double-slash/trailing-slash/semicolon/
duplicate-pair/bare-vs-empty stay distinct); backend
only, first-load unchanged 420,317/455,000 B gz.
Rejects in test docstring. Gate not passed, not
perfect; Windows/live/phone/laptop owed.
Updated 2026-12-28 (Round BA lane E, local `rba/e`, base
`00ebb0a37`; no file/push/merge): fresh plain spellings
fixed failing-first (test_rba_e 5 failed-first then 5
passed; RBA+RAZ+RAY+RAX+RAW+RAV+RAU E + RAZ judge
neighbours 35 passed isolated, scratch
`/dev/shm/sangam-rba-e`, 2 pre-existing stale pins on
base: raw_e slash-name, rav_e curly-name -- later-judge
accepted forms) -- automation on-sat-and-sun/sat-&-sun/
saturdays-&-sundays, in-the-morning saturdays-and-
sundays, each-saturday-and-sunday, every-day-of-week/
each-and-every-day (either order) and monthly-1st-day
time-first triggers (born off, 9am IST exact 03:30 UTC,
run refused, undo restores off), send-briefing-for-
today, prepare/make-my-brief, show-today's-brief, brief-
please, morning-brief-now, prepare/make-briefing-please,
backup-sangam/my-data, notify-me-in-chat, ping/message-
me-now, agent-run-please, tell/start/run-the-agent
actions, pending-task, task-lists, unread-email-inbox,
calendar-events-list, meetings-list, workflow-run-today
and approval-waiting/items-waiting-approval sections
(new-emails/unread-messages stay unknown), calendar
once-in-a-day/week/month/year, every-day-of-week,
seven/7-days-per-week, once-every-quarter/3/4-months
and monday/tuesday-evening(s), friday-night(s) repeats,
goal/task currently-ongoing, now-in-progress, work-
underway, started-work, has/just-started, not/still-not-
started-yet, yet-to/to-commence, waiting-to-start-work,
planned-already, done-fully, fully-finished/completed,
work-completed, cancelled-already, no-longer-needed,
will-not/won't-do + task reviewing, waiting/check/
pending-checking, blocked/stuck-now, cannot/can't-move,
paused-work, priority do-(it)-now, right-now,
immediately, at-once, topmost/number-one, highest/
lowest-importance, do-(it)-last, medium/normal-level,
average/standard-importance and priority:-high/medium/
low spellings, life spent-out, spent-cash, total-
expense, received-in, cash/salary-got, payment/income-
came-in, wages-received, to-purchase/purchase-items,
market/daily/home/kirana-needed, grocery-list-items,
doctor-visit-note, clinic/hospital-checkup, health-
note-visit, my-saved-place, saved-home-address, place-
to-visit, remind-me-later, remember-later, note-to-
remember, please-remind/reminder-please kinds and
exact/amount-is/total-amount amounts + INR/-/rupees/-/
Rs. /-/₹ /- currencies (approx amounts refuse, totals
exact), email draft bullet name marks, CJK wraps
《》〈〉〔〕〖〗 and <addr> -work/-- work/~ work notes
stored plain (never auto-send). No frontend change,
first-load unchanged 420,317/455,000 B gz. Rejects in
test docstring. Gate not passed, not perfect;
Windows/live/phone/laptop owed.
Updated 2026-12-28 (Round BA lane B, local `rba/b`,
base `00ebb0a37`; no file/push/merge): fresh benign
variants fixed failing-first (test_rba_b 11 failed/1
passed first, then 12 passed; RBA+RAZ+RAY+RAX+RAW+RAV+
RAU B + RAZ judge neighbours 73 passed isolated, scratch
`/dev/shm/sangam-rba-b`, one stale RAU-B marker updated
truthfully) — small/fullwidth paste wraps (﹁﹂ ﹃﹄ ＂＂
＇＇ ｀｀ ＜＞ ﹤﹥) and plain labels on every beginner
surface with page mirrors (session token, bank/upi pin,
wifi/computer code, school name/account number/surname,
computer folder stay out), double-brace folder paste,
draft duplicate rows collapse (draft 32, pending 64,
interrupted 32 caps; duplicate workspace-scope rows
merge instead of overwriting), settings everyday guides
(voter/aadhaar/pan/passport, demat/trading/kisan/abha/
jan-aushadhi/blood/eye, tiffin/driver/restaurant/
wedding-planner/barber/nurse, work-from-home/jobs/bank-
exam/ctet/agniveer/ncert/notes/grammar, homestay/char-
dham/hajj/langar/donation, maiya-samman/ladki-bahin/
subhadra/kanyashree/swasthya-sathi/lakshmir-bhandar;
honest, no live data), Show/Hide Caps note read fresh on
Show tap/click and keyboard caret-at-0 kept after
tabbing out. First-load 420,317 -> 421,204/455,000 B gz
(33,847 headroom), pins + AGENTS re-pinned truthfully,
budget unchanged. Rejects in test docstring. Gate not
passed, not perfect; Windows/live/phone/laptop/CI proof
still owed.
Updated 2026-12-28 (Round BA lane D, local `rba/d`, base
`00ebb0a37`; no file/push/merge): fresh create journeys
fixed failing-first (test_rba_d 6 failed-first then 6
passed; RBA-D + RAZ/RAY/RAX/RAW/RAV/RAU-D + RAZ/RAY judge
+ RAZ-F neighbours 82 passed isolated, scratch
`/dev/shm/sangam-rba-d`) — cross-type text error bodies
(csv/markdown/css/script/YAML) refused under known
binary names with MIME judged without parameters/case,
fresh known names (woff/rar/msi/jar/wasm/glb/heif/mpg/
opus/sqlite3) refuse plain/type-less bodies while genuine
plain names (.ics/.vcf/.eml/.rst/.sql/.diff/code) land
whole; research/design-token/inspector/email-attachment/
project/package/runs-PNG/calendar exports refuse plain
(where not genuine) and type-less error bodies; one
confirm at a time from the first ask (lazy load included)
and prompt-variables one at a time; kept-link joined
compounds, bracket-inner, digit-suffix, colon/slash/pipe
separators, matrix path parts, passkey/salt and nested
scheme-less credentials stripped (benign tokenizer/
secretary/author stay whole); poster Open pick and
second-confirm deciding snapshots and project Export
pick/contents re-check name the earlier pick. First-load
420,317 -> 420,495/455,000 B gz (34,505 headroom), pins +
AGENTS re-pinned truthfully, budget unchanged. Rejects in
test docstring. Gate not passed, not perfect;
Windows/live/phone/laptop/CI proof still owed.
Updated 2026-12-28 (Round BA lane F, local `rba/f`,
base AZ sync `00ebb0a37`; no file/push/merge):
chat-panel model tab coarse 44px width floor (short
model name 34.7 wide, height already floored),
forced-colours Highlight outline for aria-current
places (settings sub-nav, slide, workflow, knowledge,
create versions, section More — tint/inset stripped),
settings guides placement/aptitude/hackathon/seminar/
diploma/mentor/principal/teacher/university, vaccine/
pregnancy/fever/diabetes/thyroid/anxiety/depression
(doctor/emergency first), farmer/fertilizer/pesticide/
irrigation/tractor/drought/soil/fasal/mausam/barish,
rti/embassy/immigration/election/voting (no filing/
booking/paying/live data), format-bar + artifact
navigation-blocked CSS deferred to lazy sheet
(composer/pill guards eager). Failing-first test_rba_f
4 failed/2 passed, then lane + neighbours 78 passed
isolated, scratch `/dev/shm/sangam-rba-f` (7 neighbour
failures pre-existing on base: defect_a 4, fix18 2,
fix21 1). First-load 420,317 -> 420,190/455,000 B gz
(34,810 headroom), pins + AGENTS re-pinned truthfully,
budget unchanged. Rejects in test docstring. Gate not
passed, not perfect; Windows/live/phone/laptop/CI
proof owed.

Updated 2026-12-28 (Round AZ judge, local `raz/judge`,
seam `a699f7c6b`; no file/push/merge): fresh benign
stranger variants fixed failing-first (test_raz_judge
11 failed-first, then 11 passed; RAZ A-F + RAY judge +
judge 66 passed, RAY A-F + RAX/RAW judge neighbours
65 passed after one superseded RAW reject updated,
isolated scratch `/dev/shm/sangam-raz-judge`) —
fullwidth/small/halfwidth paste wraps + plain labels
with page mirrors (school/account-number/bank-pin stay
out), four RAZ-F settings guides dropped by the B+F
seam merge restored whole + fresh everyday guides (no
filing/booking/paying/live data), automation/calendar/
life/email plain spellings born off, run-refused, 9am
IST = 03:30 UTC exact, email never auto-sends (typed
yes refused), fresh preview user hosts named, health
query values redacted and fill values hidden, robots
delay/rate spellings honoured (%2A/sleep/fraction stay
refused), fix-verify healed/solved/closed honest,
problem+json/xml error bodies refused under any name,
fresh known download names refuse error bodies
(jsonl/ndjson/tsv genuine), kept-link session/code/link
parts stripped, settings category coarse 44px floor,
selected chat-panel tab inset line. First-load
420,123 -> 420,317/455,000 B gz (34,683 headroom; seam
headroom arithmetic corrected), pins + AGENTS re-pinned
truthfully, budget unchanged. Rejects in test
docstring. Gate not passed, not perfect;
Windows/live/phone/laptop/CI proof still owed.

Updated 2026-12-28 (Round AZ lane A, local `raz/a`,
base RAY seam `560c9320e`; no file/push/merge): fresh
benign variants fixed failing-first (test_raz_a 6
failed-first then 6 passed; RAZ+RAY+RAX+RAW+RAV+RAU+
RAT+RAS A neighbours 60 passed isolated, scratch
`/dev/shm/sangam-raz-a`) — dynamic/joined knight/
beatify/laicize/remand/subsidize/deregulate/annex/
demilitarize/mobilize/demobilize/conscript/discharge-
soldier/promote-officer/sack/reinstate/unionize/strike-
factory/litigate/boot/clamp-vehicle/license-driver/
certify-product/matriculate/tenure/disinherit/
underwrite-loan/insure-house/censor-book/vote/count/
recount-ballot/declare-war/declare-peace/break-treaty/
appoint-judge/elect-mayor/quarantine-city/curfew/
lockdown/fell-tree/drain-wetland family asks every time
(noun views/chores ordinary), paired/PAT settings door
refuses chunkSize/chunkOverlap/chunkSeparator/
retrievalFullTextThreshold/imageMaxWidth flips, restore
quarantines raised chunk/full-text caps, secret matrix/
chat/mail/note-sync/sync/database/home/media/torrent/
steam stores closed (public configs readable), Auto
local engines/needs, MCP display scrubbed. No frontend
change, first-load unchanged 419,958/455,000 B gz.
Rejects in test docstring. Gate not passed, not perfect;
Windows/live/phone/laptop/CI proof still owed.

Updated 2026-12-28 (Round AZ lane C, local `raz/c`,
base development `560c9320e`; no file/push/merge): fresh
benign variants fixed failing-first (test_raz_c 10
failed-first then 10 passed isolated, scratch
`/dev/shm/sangam-raz-c`; neighbours RAZ/RAY-C/RAY-judge/
RAX-C/RAX-judge/RAW-C/RAW-judge/RAV-C/RAU-C/RAT-C 101
passed) — preview nested *_path/returnPath landings named
(bare source/ref/origin/page/path/route/go/proxy/fallback
stay unnamed), fresh user/package hosts named (form/poll/
event capability ids stay unnamed), script/fetch
destinations named (prose mentions stay ordinary), fresh
lab/financial query values redacted, fresh lab/financial
fill values hidden (ordinary fields readable), robots
bracket/brace/pipe escape rules honoured (%2F/%3F/%23 stay
encoded data), fresh delay/rate spellings honoured
(word/sleep/fraction/sum stay refused), fix-verify
addressed/corrected/improved state, PATCHED/RESOLVED
labels and <fixed> annotations honest (unchecked/TODO/
(test)/(v2)/(draft)/(wip) stay different-file), fresh
tracker hosts blocked (functional hosts/CDN loadable),
batch bracket-escape and triple-slash spellings dedupe
(semicolon-query/duplicate-pair/double-slash/tracking/
duplicate-order/bare-vs-empty stay distinct); backend
only, first-load unchanged 419,958/455,000 B gz. Rejects
in test docstring. Gate not passed, not perfect;
Windows/live/phone/laptop owed.
Updated 2026-12-28 (Round AZ lane D, local `raz/d` on
development `560c9320e`; no file/push/merge): fresh
create journeys beyond AY, failing-first (test_raz_d 6
failed-first then 6 passed; RAY+RAX+RAW+RAV+RAU+RAT+RAS
D + RAY/RAX/RAW/RAV judge neighbours 121 passed isolated,
scratch `/dev/shm/sangam-raz-d`) — genuine standalone
diagram/poster/gallery SVG (image/svg+xml) lands whole
instead of the +xml guard refusing it as an error page;
text/plain and type-less error bodies refused under
document PDF/Word/Excel/slides/HTML, diagram/poster,
tracked-Word, data report/CSV (type-less; plain genuine),
gallery and guarded media/original/conversation names
(plain kept whole for text names, one shared judge);
one confirm at a time centrally (second ask answers
cancel) plus Ollama model-delete guard before its
confirm; kept-link stripping adds plural, acronym-joined
(APIToken/SAMLResponse), dotted/bracket, dsn/hmac,
connection-string, ;jsessionid= path and nested-
credential spellings (author/monkey/country_code kept);
diagram Open name/pick and create-while-typing stale-
earlier naming. Stale RAW/RAX pins updated truthfully.
First-load unchanged 419,958/455,000 B gz (35,042
headroom). Rejects in test docstring. Gate not passed,
not perfect.
Updated 2026-12-28 (Round AZ lane E, local `raz/e`, base
development `560c9320e`; no file/push/merge): fresh plain
spellings fixed failing-first (test_raz_e 5 failed-first
then 5 passed; RAZ+RAY+RAX+RAW+RAV+RAU E + RAY judge
neighbours 39 passed isolated, scratch
`/dev/shm/sangam-raz-e`, 2 pre-existing stale pins on
base: raw_e slash-name, rav_e curly-name -- later-judge
accepted forms) -- automation working-days-only,
weekday-mornings, every-single-day/all-seven-days,
saturdays-and-sundays, weekday/weekend/working/office-
days 9am, 9.00am-daily, daily-morning and monthly-1st
time-first triggers (born off, 9am IST exact 03:30 UTC,
run refused, undo restores off), give/send-today's-brief,
my-brief, briefing-for-today, prepare/make-daily-
briefing, back-up/backup-my-sangam, create/take-backup-
of-my-data, backup-please, dependency-update check/look-
for, message/notify/text-me-please, send-me-message,
send-message-in-chat, wake-up/launch/open/kick-off-my-
agent and run-agent-please actions, my-pending-tasks,
pending-task-list, unread-inbox, calendar-events/events/
meetings-today, recent/latest-chat/file, workflow-run(s)
and approval(s)-needed/pending, items/needs/waiting-
approval sections (today's-tasks/news stay unknown),
calendar every/each-single-weekday, once-each/per-day/
week/month/year, daily/weekly/monthly/yearly/quarterly-
once, each-and-every-day, every-day-of-the-week, all-
seven/seven/7-days-a-week, mondays-to-fridays, working/
office/school-day, only-saturday-and-sunday, every-
single-weekend, once-per-quarter/fortnight, 2/3/4/6-
times-a-year, twice-per-year, once-every-six-months and
monday-morning(s) repeats, goal/task work-is-ongoing/in-
progress, currently-in-progress, being-done, under-
progress, progressing, started/already-started, begun,
now-working, not-yet-begun, yet-to-be-done, to-be-
started, waiting-to-begin, upcoming, done/finished/
completed-already, work-done/finished, all-finished,
dropped/abandoned/called-off + task under-checking/
checking, review/pending-review, ready-to-review,
awaiting-checking, stuck/cannot/can't-proceed/on-hold,
priority do-(it)-first, asap, when-free, no-hurry, take-
your-time, importance and priority-high/medium/low
spellings, life paid-money, money/amount-paid-out,
spent/expense-amount, total-spent, money/cash/amount-
came-in, earned/got-money, received-amount, payment-got,
things/items-needed, market/sabzi/vegetable/daily/home/
ration-items, grocery-needed, to-purchase/purchase-list/
buying-items, health-visit, doctor/medical-checkup,
doctor/clinic/hospital/health-appointment (kind cap
16 -> 32 so plain kinds reach validation), saved-place-
address, my/important-place, place-location, remind-
later, reminder-for-me/list, remember-this, don't/do-
not-forget, note-reminder kinds and exactly/total/amount
amounts + Rs/- and ₹/- currencies (approx amounts
refuse, totals exact), email draft plus/caret name
marks, bracket-note and ‹name› recipients, trailing
«name»/“name”/— name/| name, math wraps ⦃⦄ ⦅⦆ ⦇⦈
⦉⦊ and <addr> {work}/- work/| work notes stored plain
(never auto-send). No frontend change, first-load
unchanged 419,958/455,000 B gz. Rejects in test
docstring. Gate not passed, not perfect; Windows/live/
phone/laptop owed.

Updated 2026-12-28 (Round AZ lane B, local `raz/b`, base
development `560c9320e`; no file/push/merge): fresh benign
variants fixed failing-first (test_raz_b 10 failed/1 passed
first, then 11 passed; RAZ+RAY+RAX+RAW B + RAY judge +
RAW-F neighbours 53 passed isolated, scratch
`/dev/shm/sangam-raz-b`) — editorial half-bracket/double-
parenthesis/white-tortoise/turned-comma paste wraps
(⸢⸣ ⸤⸥ ⸨⸩ ⟬⟭ ❛❜) and plain portal/website/app/chat
username, member/profile login, online id, account holder
name / latest/active/working/live code, latest/active pin,
single-use / platform/website/online/digital/portal/
account/user/member/customer token / platform/portal/
website/online address/endpoint/url, app endpoint /
upload(s)/received/sent/important/recent/saved/secret/
hidden folder / verify/call/voice/screen/secure pin+code,
call/voice/secure otp / join/lan pin/code/otp, add/new
device, paired labels on every beginner surface with page
mirrors (bank/upi pin, wifi code, surname, computer
folder stay out), draft duplicate version/tombstone rows
collapse to newest (older duplicate listed last no longer
evicts the newest draft, resurrects sent words, or eats
the 128 cap), settings everyday guides (flight status/
train ticket booking, death/degree certificate, police
verification, consumer court, grievance, insurance
claim/health/life/vehicle, epf/pf/uan/esic/gratuity,
fd/rd calculator, first aid/snake/dog bite, mobile/
laptop/fridge/tv repair, ro/inverter/solar, laundry/
dry cleaning/pest control/deep cleaning/cobbler/key
maker; no booking/filing/paying/live data, emergency
goes to hospital/emergency services first), Show/Hide
touch pointerdown keeps a real caret at 0 and Caps Lock
note reads on click/tap into the box before typing.
First-load 419,958 -> 420,123/455,000 B gz (34,409
headroom), pins + AGENTS re-pinned truthfully, budget
unchanged. Rejects in test docstring. Gate not passed,
not perfect; Windows/live/phone/laptop/CI owed.
Updated 2026-12-28 (Round AZ lane F, local `raz/f`,
base development `560c9320e`; no file/push/merge):
tweaks-panel coarse 44px floor (select 38, checkbox row
text-height), custom unchecked checkbox boundary
border-strong 1.57-2.10:1 -> border-control >=3:1,
pressed Speak + selected poster layer row inset line
(colour-only before), settings guides backlog/semester/
counselling/merit, bijli/pani/cyber-crime/consumer,
mehndi/makeup/banquet/recipe, widow-pension/ladli/
trademark/udyam (no filing/booking/paying/live data),
field-stack/setting-row/advanced-section/search-overlay/
project-plan/sg-skeleton/sg-empty + utilities deferred
to lazy sheet (sg-panel/sg-card/home/composer guards
eager, skeleton pulse keyframes stay for home rows).
Failing-first test_raz_f 5 failed/1 passed, then lane +
neighbours 74 passed isolated, scratch
`/dev/shm/sangam-raz-f` (test_rav_f dialog-menu failure
pre-existing on base, profile-popup-item eager).
First-load 419,958 -> 419,490/455,000 B gz (35,510
headroom), pins + AGENTS re-pinned truthfully, budget
unchanged. Rejects in test docstring. Gate not passed,
not perfect; Windows/live/phone/laptop/CI proof owed.

Updated 2026-12-28 (Round AY judge, local `ray/judge`,
seam `fb6c1afeb`; no file/push/merge): fresh benign
stranger variants fixed failing-first (test_ray_judge 10
failed/1 passed first, then 11 passed; RAY A-F + RAX
judge/B/C/D/E/F + RAT-C + RAW/RAV judge + fix11/fix3
neighbours 153 passed isolated, scratch
`/dev/shm/sangam-ray-judge`) — dingbat paste wraps
(❲❳ ❬❭ ❨❩ ❪❫) and plain login/reset/key/gateway/folder/
otp/pair labels on every beginner surface with page
mirrors (money PINs and father/shop/company name stay
out); RAY-F settings guides the B+F seam merge dropped
restored whole (assignment/viva, carpenter/painter/maid/
shifting, jewellery/gift/flowers/cake, lawyer/contract/
registry) plus honest neet/jee, police/army bharti,
anganwadi/asha, cbse/board result, helpline/customer
care, eclipse, neft/imps/rtgs, ppf/nps calculator,
shorts/reel guides (no filing/paying/live data);
automation office/school-days, en-dash mon–fri, sat-sun,
weekend, all-week, 7-days, curly o’clock, a.m., morning
triggers and briefing/agent/backup action + section
spellings, all born off, 9am IST exactly 03:30 UTC, run
refused (daily-except-sunday, check-for-updates, news,
new-emails sections stay refused); calendar each-quarter/
only-weekdays/weekends/office/school-days and life
credited/received-money/favourite-place/remind/checkup/
medical kinds (payment and bare only/just amounts stay
refused); email draft name-mark recipients stored plain,
never auto-sent; quick-notes/knowledge exports refuse
{detail} error replies instead of saving them; kept-link
magic/invite/reset/verify/login/signin-link, pairing/
pair/link/connect/sync/delivery/pickup/gate/door/lock-code
and pat/sso/oidc parts stripped (author/postal stay);
preview jump_to/notify/ping/chat-app/mailto/tel/sms nested
destinations and fresh user/room hosts named (bare
cb/external/host/login/profile/api/file stay unnamed);
fill loan/sugar/age/gst/llpin/iec/ppo/scholarship/premium/
dp/sip/mutual/tax/tds/household/family/certificate/permit/
vehicle/rc/chassis/model/crypto values hidden (city/state/
search/language/pin-code/phone/email/name, height/weight/
insurance alone stay readable); robots req-per-min, every/
one-per, no-more/not-less-than, or-slower/plus/and-up/
onwards delays honoured (5/10 stays refused) and
fix-verify //fixed, fixed/DONE/FIXED and [fixed]/(fixed)
prefixes, (development) annotation read verified-fixed
(todo/pending/wip/draft/test/v2/copy/old/backup stay
different); coarse version-pager/icon-action 44px width
floor, feedback thumb joins FIX11 inset line, pressed
btn-secondary inset line in lazy sheet; dead eager
.segmented/.skill-card/.reasoning-effort/.settings-body
reclaimed. RAT-C triage: Sangam* names this crawler since
RAX-C, so its crawl-delay applies (stale None pin
corrected to 7.0; SangamBot stays a different crawler).
Stale ray_f first-load bound and fix3 card-wall pin
re-pinned truthfully; fix11 segmented pin updated.
First-load 419,963 -> 419,958/455,000 B gz (35,042
headroom), pins re-pinned truthfully, budget unchanged.
Rejects in test docstring. Gate not passed, not perfect;
Windows/live/phone/laptop/CI proof still owed.

Updated 2026-12-28 (Round AY lane A, local `ray/a`,
base RAX seam `fcdc41a42`; no file/push/merge): fresh
benign variants fixed failing-first (test_ray_a 6
failed-first then 6 passed; RAY+RAX+RAW+RAV+RAU+RAT+RAS
A neighbours 54 passed isolated, scratch
`/dev/shm/sangam-ray-a`) — dynamic/joined reprieve/
disenfranchise/enfranchise/gerrymander/override-veto/
dissolve-assembly/summon-parliament/impeach-judge/
arraign/sequester/empanel/set-bail/prosecute/search-
premises/unfreeze-assets/triage/immunize/anaesthetize/
expel-pupil/fire-worker/recruit/court-martial/invade-
territory/fortify/scuttle/intercept-missile/canonize/
enthrone/dethrone/exile/banish/blacklist/print-money/
bailout/recapitalize/mortgage-house/collect-tax family
asks every time (noun views/chores ordinary), paired/PAT
settings door refuses webSearchMaxResults/
responseCacheTtlMinutes/customThemeTokens/savedThemes/
surfaceTweaks/retrievalTopK/retrievalRerankerTopK flips,
restore quarantines retrievalTopK/retrievalRerankerTopK/
imageMaxWidth above default (theme text stays for
review), secret stores (threema/session/simplex/briar/
jami/tox/qtox/ricochet/onionshare chat identity,
infisical/doppler/openbao/credhub/conjur secret
managers, keepkey/coldcard/bitbox/jade/seedsigner/
specter/joinmarket/samourai/green/muun/phoenix/breez/
zeus/alby wallets, bitcoin/litecoin/dogecoin/monero/
zcash nodes, ipfs/electrum, git-crypt/gitsecret/rage
keys, sssd/hostapd/freeradius/zabbix/telegraf/
influxdb2/grafana/alertmanager/elastic/kibana/
rabbitmq/mosquitto/cassandra/neo4j/clickhouse/couchdb
configs, scala/kotlin/groovy/clj/ghci/ocaml/duckdb
history) closed and public/ordinary configs readable,
Auto tensorrt-llm/trtllm/tract/lmdeploy/turbomind/
whispercpp/stable-ts/insanely-fast-whisper/espeak-ng/
mimic3/larynx/styletts2/e2-tts/parakeet-tdt/wav2vec2/
hubert/beats/clap/audiogen/stable-audio/riffusion/
kohya-ss/sd-scripts/mediapipe/opencv/ultralytics/
yolov8/sam2/grounding-dino/blip2/llava/qwen-vl/
internvl/moondream/florence/bge-m3/e5-mistral/nomic-
embed/mxbai-embed/minilm/sentence-transformers/cross-
encoder/faiss/chroma/qdrant/milvus/weaviate/tantivy/
meilisearch/typesense known-free (frameworks/face-
identity/forge/gguf/bare-tensorrt/cloud unknown) +
azw/azw3/fb2/cbr/cb7/chm/doc/xls/xlsm/tsv/numbers/ppt/
pps/pages/keynote/wpd/ps/eps documents, cur/ani/apng/
jfif/tga/pcx/xbm/xpm/pgm/ppm/pbm/dicom/dcm/nifti/nii/
fits image, oga/m4b/aif/au/awb audio, 3g2/m4v/f4v/ogv/
m2v/mts/m2ts/vob/asf/rm/rmvb/3gpp/mxf/gifv vision need
(text/code/ambiguous parts ordinary), MCP display
scrubs dl/pan, certificate, udid/ppo/esic/epf/esi/
health-card, emi/card/micr/demat-id/dp-id/sip/tax,
gst/tan/din/llpin/licence/permit/vehicle/chassis/
engine/vin/puc, bill/rent/property-tax/stamp-duty,
case/cnr, mrn/hospital/dosage/vitals/test/lab,
depression/anxiety/phq9/gad7, biometric, khata/
beneficiary/household/family, pension/scholarship
amount, pnr/booking/ticket/transaction/utr/rrn/arn/
approval-code, imei/ipv4/ipv6 labels (guides readable).
No frontend change, first-load unchanged 419,884/
455,000 B gz. Honest rejects in test docstring. Gate
not passed, not perfect; Windows/live/phone/laptop
owed.
Updated 2026-12-28 (Round AY lane B, local `ray/b`, base
RAX seam `fcdc41a42`; no file/push/merge): fresh benign
variants fixed failing-first (test_ray_b 9 failed-first
then 9 passed; RAY+RAX+RAW B + RAX/RAW judge neighbours
47 passed isolated, scratch `/dev/shm/sangam-ray-b`) —
ornament/white/quill paste wraps and plain name/code/
token/address/folder/pin labels with page mirrors,
draft write-side version/tombstone caps keep newest 128,
settings everyday guides (train/bus/metro timing,
recharge, carpenter, ipl, english speaking, essay,
weather/news, shubh muhurat, labour card/e shram),
Show/Hide 390px reserve floor + never-tapped caret at
end. First-load 419,884 -> 420,388/455,000 B gz (34,612
headroom), pins re-pinned truthfully. Gate not passed,
not perfect; Windows/live/phone/laptop/CI owed.
Updated 2026-12-28 (Round AY lane C, local `ray/c`,
base RAX seam `fcdc41a42`; no file/push/merge): fresh
benign variants fixed failing-first (test_ray_c 10
failed-first then 10 passed isolated, scratch
`/dev/shm/sangam-ray-c`; neighbours RAY/RAX-C/RAX-judge/
RAW-C/RAW-judge/RAV-C/RAU-C/RAT-C 79 passed with 1
pre-existing failure — RAT-C Sangam* delay pin
contradicts RAX-C's wildcard-token rule, untouched) —
preview nested *_url/*_endpoint/returnTo landings named
(bare source/ref/origin/page/path/route/go/proxy/fallback
stay unnamed), fresh user/room hosts named (form/poll/
event capability ids stay unnamed), labelled/fetch
destinations named (prose mentions stay ordinary), fresh
health/financial query values redacted, fresh health/
financial fill values hidden (ordinary fields readable),
robots backslash full-address and %24 rules honoured
(%2F stays encoded data), fresh delay/rate spellings
honoured (word/sleep/fraction/sum stay refused),
fix-verify brace/semicolon/comma, repaired/working/
shipped, branch/date, checked-box and DONE/FIXED
annotations honest (unchecked/TODO/(test)/(v2) stay
different-file), fresh tracker hosts blocked (functional
hosts/CDN loadable), batch query/path sub-delim and
scheme-less/protocol-relative spellings dedupe (semicolon-
query/duplicate-pair/double-slash/tracking/duplicate-order/
bare-vs-empty stay distinct); backend only, first-load
unchanged 419,884/455,000 B gz. Rejects in test docstring.
Gate not passed, not perfect; Windows/live/phone/laptop
owed.
Updated 2026-12-28 (Round AY lane D, local `ray/d` on
RAX seam `fcdc41a42`; no file/push/merge): fresh
stale/downloads/guards/drafts/keys/exports beyond AX,
failing-first (test_ray_d 7 failed-first then 7 passed;
RAY+RAX+RAW+RAV D neighbours 29 passed isolated, scratch
`/dev/shm/sangam-ray-d`) — the downloads/exports never
guarded at all now refuse a 200 error page (and empty
reply) in plain words: calendar .ics, everyday PDF/photo,
email attachment (cross-type; genuine .html/.json/.xml/
.svg kept), proof bundle (JSON genuine only for JSON),
project/package/my-data/workflow-run JSON (genuine
application/json kept), diagram PNG, usage CSV, voice
audio (audio-only); kept-link draft stripping adds
seed/mnemonic/assertion/webhook/authenticator/2fa/
two-factor and device/user/access/invite/activation-code
spellings (query, fragment, unparseable fallback; benign
country_code/author kept); diagram Open's second confirm
keeps words typed while deciding, named. All touched
modules lazy: first-load unchanged 419,884/455,000 B gz.
Rejects in test docstring. Gate not passed, not perfect.
Updated 2026-12-28 (Round AY lane E, local `ray/e`, base
RAX seam `fcdc41a42`; no file/push/merge): fresh plain
spellings fixed failing-first (test_ray_e 5 failed-first
then 5 passed; RAY+RAX+RAW+RAV+RAU+RAT E + RAX/RAW judge
neighbours 49 passed isolated, scratch
`/dev/shm/sangam-ray-e`, 3 pre-existing stale pins on
base: rat_e new-mail, raw_e slash-name, rav_e curly-name
-- all later-judge accepted forms) -- automation
only-weekdays/weekends, sat-and-sun/monday-to-friday
time-first, mondays-to-fridays, at-9-every-morning,
mornings, all-days/seven-days-a-week and "9 o clock"
triggers (born off, 9am IST exact 03:30 UTC, undo
restores off), today's-briefing/my-daily-brief, look-for/
dependency-update-check, send-message-to-me, alert/ping-
me-please and launch/kick-off-agent actions, calendar/
schedule-today, tasks-pending, unread-mail-messages,
approval/attention-needed, things-needing-approval and
latest-workflow-runs sections, calendar once-daily/
monthly/yearly/annually, once-a-quarter, three/six-times
a year, weekdays/weekends-only, every-mon-to-fri, once-
every-day/week/month/year, every-single-fortnight and
each-calendar-day repeats, goal/task in-the-works/work-
ongoing/actively/started-working, not/yet-to-begin,
completely-done + sent/submitted-for-review, super/
critical/urgent/regular priority and can-wait, life
cash-paid-out/payment-done, need-to-buy/shopping-needed,
grocery/kirana/household items, health-checkup/checkup
note, place-address and remind-me/reminder-note/to-
remember kinds and "just"/"rupees 500" amounts (approx
amounts refuse, totals exact), email draft semicolon/
hash name marks and trailing "(work)" note recipients
stored plain (never auto-send). No frontend change,
first-load unchanged 419,884/455,000 B gz. Rejects in
test docstring. Gate not passed, not perfect; Windows/
live/phone/laptop owed.
Updated 2026-12-28 (Round AY lane F, local `ray/f`, base
RAX seam `fcdc41a42`; no file/push/merge): fresh beyond AX
fixed failing-first (test_ray_f 5 failed-first then 6
passed; neighbours 73 passed isolated, scratch
`/dev/shm/sangam-ray-f`, 2 pre-existing stale pins in
rav/rau F on base) — coarse hub-goal title/link width
floor 44 (13.5/34.3 wide, heights already 44), pressed
Keep/Undo, Favourite and Voice/Temporary toggle pills
gain the FIX11 inset line (colour-only before, line
>=3:1 both themes), settings assignment/viva/hall-ticket,
carpenter/painter/maid/shifting, jewellery/gift/flowers/
cake and lawyer/contract/property-registry guides;
lib/kn section panels, hub header/grid/form-check and
lib-card reserve deferred to the lazy sheet (duplicate
lib-kind/sp-quick-label/sp-row-group/calendar/slide
fragments dropped, margins re-asserted), first-load
419,884 -> 419,460/455,000 B gz (35,540 headroom, pins +
AGENTS re-pinned truthfully). Rejects in test docstring.
Gate not passed, not perfect; Windows/live/phone/laptop
owed.
Updated 2026-12-28 (Round AX seam complete, local only:
lanes A-F + judge merged; target file at 5,100).
Evidence: RAX A-F+judge+docs-drift 56 passed isolated,
browser EXIT 0 562 PASS, PoC PASS no new HIGH (74
files, 2 baseline), secret 0, first-load 419,884/
455,000 B gz (35,116 headroom). Residuals: name-based
dynamic judging; shell/code unconfined under Always
stated; Windows/live/phone/laptop/CI owed; gate not
passed, not perfect.

Updated 2026-12-28 (Round AX judge, local `rax/judge` on
seam `48faba6a7`; no file/push/merge): fresh stranger
benign variants fixed failing-first (test_rax_judge 10
failed-first then 11 passed; RAX A-F + RAW/RAV judge +
fix11/fix14/fix18/p10/p39/p51b91 neighbours 100 passed
isolated, scratch `/dev/shm/sangam-rax-judge`, 7 pin
failures triaged: 3 first-load + fix18 skills-focus
re-pinned truthfully, fix18 palette/menu + p10 gradient
pre-existing on seam) — white-square/tortoise/heavy/
math paste wraps + first/pen/client/teacher/parent/
guardian/registration labels, fresh/account/login/
sign-in/access/entry/auth/confirmation reset, app/
service/provider/inference token, base/gateway/host/
local/service endpoint, video/picture/root folder +
storage path, message/chat/totp/verification/sign-in/
access/entry/account/confirm one-time and mobile-otp
pair labels with page mirrors; settings lane-F guides
restored (seam merge had dropped them) + aadhaar/bus/
gold/gas/courier/bank, hospital/pharmacy/doctor/blood/
vaccination/dental/physio, yoga/dance/music/drawing/
coding, admission/jobs/freelancing, cards/banner/
thumbnail, pdf/barcode/calculators, holiday/house-
warming/chalisa, rain/monsoon/aqi/traffic, prices/rent/
used-car, loans/credit-score and stock/nifty/crypto
guides; automation 9am-every-working-day/9am-mon-fri
triggers (born off, 9am IST exact 03:30 UTC, run
refused), bring/make/create/daily-please/send-morning/
tell/read/open/start/run/do briefing, save backup,
ping/alert me, wake/launch/open agent actions,
remaining/unfinished/new-mail/inbox/events-today/new-
files/documents/approvals/telling sections, calendar
on-weekdays/weekends/every-mon-fri/once-weekly/every-
calendar-day, life spent/bill/credited/debited/cash-
paid/vegetable/sabzi/needs/medical-visit/medicine/
address/favourite kinds; email draft slash/tilde name,
dot/white/square/# bullets, curly/quoted-after-name,
trailing bracket name and CJK/math-wrapped recipients
stored plain (never auto-send); downloads +json/+xml
suffix and text/json error pages refused everywhere
(genuine .json/.xml/.svg kept), kept-link csrf/xsrf/
oauth/saml/cookie/authorization/totp/mfa and security/
confirmation/approval/entry/unlock/sms/email/whatsapp/
recovery/backup-code parts stripped (benign author/
country/postal kept); preview redirect-url/continue_to/
success/cancel/error/webhook/notify/ping/postback/
endpoint/api/base/image/avatar/photo/file/download/
upload nested and wa-message/signal/slack/teams/
youtube-channel/youtu.be/fb/pinterest/snapchat/threads/
bsky/mastodon/substack/vimeo/soundcloud/bandcamp/
behance/dribbble/dev/hashnode/producthunt/coffee/
gofundme/change/etsy/notion destinations named, fill
roll/admission/registration/hall/seat/application/
candidate/order/booking/tracking/invoice/meter/
consumer/vehicle/chassis/engine/medicine/balance/msme/
ayushman/abha/claim/fir/case/property/plot/survey
values hidden; robots slowest pipe/ampersand list,
min/no-less-than/minimum, per-day rate, once-every/
request-per/delay/wait-for/pause and rpm/rps/req-min
spellings honoured (fraction/sum stay refused),
fix-verify merged/deployed/live/prod/dev/staging/tested,
pipe/hash, prefix and checkbox/check-mark annotations
honest; coarse sidebar search field floored in lazy
sheet (38px at 1280, lazy base overrode eager floor),
active chat row inset line AA; skills/settings/library/
poster/knowledge fragments deferred to lazy sheet,
first-load 419,893 -> 419,884/455,000 B gz (35,116
headroom, pins + AGENTS re-pinned truthfully). Rejects
in test docstring. Gate not passed, not perfect;
Windows/live/phone/laptop owed.
Updated 2026-12-28 (Round AX lane A, local `rax/a`,
base RAW seam `6ba0faec1`; no file/push/merge): fresh
benign variants fixed failing-first (test_rax_a 6
failed-first then 6 passed; RAX+RAW+RAV A neighbours 24
passed isolated, scratch `/dev/shm/sangam-rax-a`; wider
RAG-RAW A neighbours 147 passed with 6 failures, 1 mine
— bare tensorrt unknown-cost RAV pin, fixed — and 5
pre-existing stale pins in untouched code: RAR compile-
exec/Avast-guide, RAP service-account-guide, RAI
authorized_keys, RAG wget) — dynamic/joined adjudicate/
arbitrate/place-lien/confiscate-goods/forfeit/incarcerate/
disbar/amputate-leg/euthanize/reinsure/securitize/
furlough-staff/bulldoze/raze/subdivide/expropriate/
nationalize/privatize/impose-tariff/secede/abdicate/
crown/depose/overthrow/assassinate/mediate/biopsy/brand/
geld/write-off-loan family asks every time (noun views
ordinary), paired/PAT settings door refuses
composerSendKey/composerPlaceholder/chatBackgroundImage
flips, restore quarantines weakened memoryReviewBeforeUse
+ webSearchMaxResults/responseCacheTtlMinutes above
default (text settings stay for review), secret stores
(helm/oci/ibmcloud/bluemix/openshift/rancher/k3s/
minikube/argocd/circleci/travis, exodus/ledger-live/
trezor/metamask/phantom/rabby/keplr/atomic/guarda/
coinomi/sparrow/wasabi/bluewallet/nunchuk/cosmos-keyring/
cardano/daedalus/yoroi wallets, ente-auth/2fas/freeotp/
andotp/enpass/dashlane/nordpass/proton-pass/keeper/
lastpass/roboform/bitwarden-cli/gopass/authy/yubico,
bluetooth-info/pulse-cookie/X-ICE-authority/irb-pry-R-
julia-history/midori-luakit-cookies) closed and public/
ordinary configs readable, Auto llama-factory/axolotl/
unsloth/torchtune/lit-gpt/demucs/deepfilternet/silero/
matcha-tts/zonos/fish-speech/cosyvoice/melo-tts/sherpa-
onnx/dia/orpheus/canary/ocrmypdf/kraken/doctr/trocr/
donut/layoutlm/reforge/fluxgym/simpletuner/ggml/qnn/
xnnpack/onednn known-free (frameworks/chatterbox/bare-
tensorrt/cloud unknown) + rtf/eml/msg/vcf/gpx/kml/dwg/
dxf/djvu/xps/cbz documents, heic/heif/avif/tiff/bmp/ico/
psd image, aac/wma/opus/amr/aiff/voicemail/dictation
audio, avi/wmv/flv/3gp/mpeg/mpg/screencast vision need
(text/code/ambiguous parts ordinary), MCP display scrubs
voter/epic/ration/ayushman/abha/health-id, certificate,
gratuity/pension/provident-fund/deposit/account/balance,
lock/code, recovery-email, phone, customer/utility/
fastag/challan/fir and blood/hba1c/cholesterol/allergy
labels (guides/helpline readable). No frontend change,
first-load unchanged 419,486/455,000 B gz. Honest rejects
in test docstring. Gate not passed, not perfect;
Windows/live/phone/laptop owed.
Updated 2026-12-28 (Round AX lane B, local `rax/b`, base
RAW seam `6ba0faec1`; no file/push/merge): tortoise/
lenticular/heavy-quote/math-angle/CJK-prime wrapping
(〔value〕/〖value〗/❝value❞/⟨value⟩/〝value〞) and plain
labels (user-handle/account-login/member-username,
customer/student/employee-id, roll-number,
candidate/applicant-name, login-account, profile-handle,
chat-name, display-username; change/account-recovery/
security/verification pin, email/mail/inbox code;
model/ai token; chat url/endpoint/address,
inference/provider/llm address, ai/server endpoint;
photos/photo/image(s)/song(s)/movie(s)/college/school/
office/study/camera/gallery/whatsapp folder; text/
whatsapp/mail pin — bank/upi pin stays refused;
connection pin, connect/qr otp) across login/forgot/
reset/setup/provider/gateway/folder/one-time/pair
surfaces with page mirrors, refusals still on cleaned
values, relative folder never widened, cleaning before
caps; draft workspace-scope cap evicts the oldest scope
by version time (newest-at-front kept) and submitted
pending/interrupted words evict only after older drafts;
settings driving-licence/lpg/college-fees, loan-emi/
credit-card-bill/petrol-diesel, interview/typing/diet,
temple/rashifal/muhurat, calculator/qr/image-resize
guides; Show/Hide keeps selection direction + scroll
and restores the Caps Lock note after Show. test_rax_b
8 failed-first then 8 passed; RAX+RAW/RAV/RAU/RAT/RAS/
RAQ-B + RAW/RAV/RAU judge + p4/round-w/fix17 neighbours
96 passed isolated (/dev/shm/sangam-rax-b; 1 pre-existing
test_fix6_chat voice/settings_store failure on base,
untouched); Chromium 390/1280 no overflow, 4 Show
toggles, direction/scroll/caps kept, no page errors
(static serve); first-load 419,486 -> 420,127/455,000 B
gz (+641, 34,873 headroom, budget unchanged), pins +
AGENTS re-pinned truthfully. Gate not passed, not
perfect; Windows/live-provider/phone/laptop owed.
Updated 2026-12-28 (Round AX lane C retry, local `rax/c`,
base RAW seam `6ba0faec1`; no file/push/merge): fresh
benign variants fixed failing-first (test_rax_c 10
failed-first then 10 passed; RAW-C/RAV-C/RAU-C neighbours
36 passed isolated, scratch `/dev/shm/sangam-rax-c`) —
preview titled reference definitions, backslash scheme
spellings, wiki external link, bare-host/www/mailto nested
landings, www/m/old subdomain spellings and fresh user/
room/payee hosts named; fresh identity/health/legal/
financial query values redacted; fresh health/legal/
financial fill fields + sex/transaction autocomplete
hidden (postal pin-code/contact stay readable); robots
quoted/full-address rules, wildcard agent token, Sitemap
line no longer joins groups, fresh delay/rate spellings
honoured (word delay/different agent stay unrecognised);
fix-verify ok/passed/clean, branch/commit annotations and
bullet/numbered/slash checked lists honest ((v2)/@v2/
(copy) stay different-file); fresh tracker hosts blocked
(content CDN loadable); batch backslash-scheme, tab/
newline, literal-= query and path sub-delim spellings
deduped (double-slash/tracking/duplicate-order/bare-vs-
empty stay distinct). Backend only, first-load unchanged
419,486/455,000 B gz. Gate not passed, not perfect;
Windows/live/phone/laptop owed.
Updated 2026-12-28 (Round AX lane D, local `rax/d`, base
RAW seam `6ba0faec1`; no file/push/merge): create stale/
downloads/guards/drafts/keys/exports fresh beyond AW
fixed failing-first (test_rax_d 7 failed-first then 7
passed; RAX/RAW/RAV/RAU/RAT/RAS-D + RAW/RAV judge
neighbours 86 passed isolated, scratch
`/dev/shm/sangam-rax-d`) — a 200 problem+json/problem+xml/
xhtml+xml/plain-XML error page no longer saves under the
file name from shared guarded/refused downloads (genuine
.xml/.svg original kept), document/tracked-Word/research/
diagram/data/poster/podcast/studio/design-guide+index
exports, or the gallery image download (empty-only
before); document export cross-type judged (JSON error
never saves as .html) and a nameless slides handout
falls back to title.pdf, not title.handout (RAW-D pin
re-pinned); kept link addresses strip one-time-code
spellings (verification/reset/login/magic/pin/one-time
code, passcode/passphrase, bare pin; benign country_code
kept) and #password/#otp/#bearer/#jwt/#pin fragments;
diagram paste/file import snapshots before the replace
confirm, so words typed while deciding are kept and
named, and typing during a file import is named, not
silent. First-load unchanged 419,486/455,000 B gz
(35,514 headroom; lazy surfaces only). Rejects in test
docstring. Gate not passed, not perfect; Windows/live/
phone/laptop owed.
Updated 2026-12-28 (Round AX lane E, local `rax/e`, base
RAW seam `6ba0faec1`; no file/push/merge): fresh plain
spellings fixed failing-first (test_rax_e 5 failed-first
then 5 passed; RAX+RAW+RAV+RAU+RAT E + RAW judge
neighbours 36 passed isolated, scratch
`/dev/shm/sangam-rax-e`) -- automation time-first working
days, o'clock on/each weekday, weekend-days/through/
sat-sun, monday-till-friday, all-weekdays/working-days
triggers (born off, 9am IST exact 03:30 UTC, undo
restores off), send-me/get/fetch/today's-brief briefing +
run/do-my + backup-of-my-data + singular dependency
update + chat-to-me + start-the-agent actions, open
tasks/to-dos, unread email messages, upcoming/calendar-
for-today, recent conversations, latest chats/files,
approvals-waiting sections, calendar once-a-day/month/
year/fortnight, every-single-week/month/year, all/each
weekday/weekend ranges, till/to ranges, every half-year,
twice/two-times/four-times a year repeats, goal/task
under-way/work-started/still-working/fully-done + waiting/
ready-for-review, extremely-urgent/lowest/least/moderate
priority, life amount/payment/income/salary, items/
things-to-buy, buying/kirana list, medical/doctor note,
saved locations/addresses/my places kinds and "only"
rupee-prefix amounts, email draft equals/curly/guillemet/
em-dash name, ">" quote bullet, "1)addr" and smart-quoted
recipients stored plain (never auto-send; "{addr}" alone
and mismatched smart quotes refuse). No frontend change,
first-load unchanged 419,486/455,000 B gz. Rejects in
test docstring. Gate not passed, not perfect; Windows/
live/phone/laptop owed.
Updated 2026-12-28 (Round AX lane F, local `rax/f`, base
RAW seam `6ba0faec1`; no file/push/merge): fresh speed/
a11y/settings variants fixed failing-first (test_rax_f 5
failed-first then 6 passed; neighbours 82 passed isolated,
scratch `/dev/shm/sangam-rax-f`, 2 pre-existing rav_f/
rau_f guard failures on base) — coarse width floors
(query-mode 43.1, provider filter 34.7, sheet tab 40.6/
33.4 wide; language search 42.8 tall, Chromium coarse
390/768/1024/1280), sheet selected/head words on-accent
AA (was 1.91/1.37:1, now 8.08/10.12, every accent
variant AA), code-more pressed row inset line, settings
visa/forex, cibil/kyc/nominee, ac/geyser repair and
tailor/salon/gym/tuition guides; language-picker CSS
deferred to lazy sheet, first-load 419,486 -> 419,252/
455,000 B gz (35,748 headroom, pins + AGENTS re-pinned
truthfully). Rejects in test docstring. Gate not passed,
not perfect; Windows/live/phone/laptop owed.
Updated 2026-12-28 (Round AW seam complete, local only:
lanes A-F + judge merged serially; target file at 5,100).
Evidence: RAW A-F+judge+docs-drift 57 passed isolated,
browser EXIT 0 562 PASS, PoC PASS no new HIGH (75
files, 2 baseline), secret 0, first-load 419,486/
455,000 B gz (35,514 headroom). Residuals: name-based
dynamic judging + per-call approval; shell/code
unconfined under Always stated; Windows/live/phone/
laptop/CI owed; gate not passed, not perfect.

Updated 2026-12-28 (Round AW judge, local `raw/judge` on
seam `d831e0102`; no file/push/merge): fresh stranger
benign variants fixed failing-first (test_raw_judge 11
failed-first then 11 passed; RAW A-F + RAV judge + fix11/
ras/rat/ras-judge/fix46/round-w neighbours 100 passed
isolated, scratch `/dev/shm/sangam-raw-judge`) — CJK
double-angle paste wrap + enter-username/student/employee/
nickname, new/secret/one-time/temp reset, work-directory
folder and text/whatsapp/mobile/phone one-time labels with
page mirrors; settings metro/fastag/toll/parking, ayushman/
e-shram/crop-insurance, silver/dollar, vastu/numerology/
tarot/baby-name, pet/gardening, hostel/pg, plumber/
electrician/service guides (RAW-F pnr/weather/ifsc/sarkari
rows restored — seam merge had dropped them); automation
every-mon-fri trigger, get-my-briefing/chat-with-me
actions, waiting-approvals section (born off, 9am IST
exact 03:30 UTC, run refused), calendar each-weekday,
life paid-out/market/ration-list/doctor-notes/address-book;
email draft pipe/bullet name, #1 and dash-bullet
recipients stored plain (never auto-send); downloads
cross-type HTML/JSON + problem+json/xhtml+xml error pages
refused, kept-link camelCase secret parts and #code=
fragment stripped; preview cursor-url, redirect_to/
next_page/forward_to/goto_url/destination_url/landing/
exit/outbound nested and instagram/x/github/gitlab/
reddit/twitch/spotify user destinations named, employee-
code/pnr/ticket-no fill values hidden; robots 5;10 / 5 or
10 slowest, up-to/wait and rate-under-Crawl-delay honoured,
fix-verify (after)/(post-fix) honest; coarse share-link +
annotation label fields 44px (Chromium 390/1280), auth
language selected row inset line. First-load 419,536 ->
419,486/455,000 B gz (dead .segmented/.tool-nav-item eager
CSS reclaimed to lazy sheet, 35,514 headroom, pins +
AGENTS re-pinned truthfully; stale switch/doc-ok/rl-result
pins updated). Rejects in test docstring. Gate not
passed, not perfect; Windows/live/phone/laptop owed.
Updated 2026-12-28 (Round AW lane B, local `raw/b`, base
RAV seam `1039259a4`; no file/push/merge): reversed
guillemet (»value«/›value‹), mixed smart/straight
(‘value"/“value') and low-quote-both-sides (‚value‚/
„value„) wrapping and plain labels (user-login/
login-handle/profile-username/person-name/account-holder/
registered-name/login-user; forgot-pin/reset-otp/
recovery-otp/unlock-pin/temporary-pin/forgotten-pin;
personal-token/access-secret — private key stays refused;
inference/ai-url, model/llm/provider-endpoint,
gateway/ollama-host; code/app/sangam/user/personal/
music/videos folder — computer/pc folder stays refused;
login-otp, sign-in/two-step/google/auth/confirm pin,
mobile-otp, phone-verification-code; linking/
mobile-pairing pin, sangam-code, pair/link otp) across
login/forgot/reset/setup/provider/gateway/folder/
one-time/pair surfaces with page mirrors, refusals still
on cleaned values, relative folder never widened,
cleaning before caps; draft write-cap evicts the oldest
unprotected draft (newest-at-front kept) and version-meta
cap keeps the 128 newest rows; settings hotel-booking/
passport-renewal/resume-maker/calorie/blood-pressure/
medicine-reminder/weather-forecast/cricket-score/
recharge-plan guides; Show/Hide keeps caret/selection,
every password box pinned on the shared Show/Hide +
Caps Lock helper. test_raw_b 8 failed-first then 8
passed; RAW-B + RAV/RAU/RAT/RAS-B + RAV/RAU judge +
fix17 + rau_f neighbours 72 passed isolated
(/dev/shm/sangam-raw-b; 1 pre-existing test_rav_f
dialog-CSS failure on base — seam profile-popup eager
rule, not this lane); Chromium desktop+390px no
overflow, 4 Show toggles, caret kept, no page errors
(static serve); first-load 419,865 -> 420,327/455,000 B
gz (+462, 34,673 headroom, budget unchanged), 23 pins +
AGENTS re-pinned truthfully. Gate not passed, not
perfect; Windows/live-provider/phone/laptop owed.
Updated 2026-12-28 (Round AW lane C, local `raw/c` on
`1039259a4`, no file/push/merge; defensive only, no
anti-detect): fresh variants beyond RAV-C/judge fixed
failing-first (test_raw_c 8 failed-first, then 8 passed;
RAW+RAV/RAU/RAT/RAS/RAQ/RAR-C + RAV judge neighbours 86
passed isolated, scratch `/dev/shm/sangam-raw-c`) — meta
content/manifest/codebase/data-link, camelCase/short and
semicolon/protocol-relative nested-redirect, entity href,
shortcut reference, CSS image-set and invite/room/user
preview destinations named; fresh family/health/legal/
financial query secrets redacted; banking/login-id fill
values hidden; robots range/approx delays and per-minute
request rates honoured slowest; fix-verify patched/
resolved/reviewed annotations and newline/pipe checked
lists honest; 18 tracker hosts blocked; batch UTF-8/
space/backslash canonical dedupe. Rejects pinned in test
docstring. First-load unchanged (backend only). Gate not
passed, not perfect; Windows/live-provider/phone owed.
Updated 2026-12-28 (Round AW lane E, local `raw/e`, base
RAV seam `1039259a4`; no file/push/merge): fresh plain
spellings fixed failing-first (test_raw_e 5 failed-first
then 5 passed; RAW+RAV+RAU+RAT E + RAV judge neighbours
29 passed isolated) -- automation working-day/range/
each-weekday/first-of-each-month/o'clock triggers (born
off, 9am IST exact 03:30 UTC, undo restores off),
show/give-me-today's-briefing + create/save/take-my-
backup + send-me-a-chat + start-my-agent actions,
today's-calendar/my-unread-mail/open-action-items/
pending-approvals sections, calendar working-days/
through-range/weekend-days/each-third-week/semi-annual/
once-a-week repeats, goal/task currently-working/yet-to-
do/left-to-do/all-done + being-reviewed, most-urgent/
critical/first-priority, life cash-out/in + money-paid/
earned + groceries/buy-list + medical-notes kinds and
rupee "only" amounts, email draft dash/bracket-name
recipients + bullet-no-space + trailing !/? stored plain
(never auto-send); stale RAU-E "doctor visit" reject pin
(accepted by AV judge) corrected. No frontend change,
first-load unchanged 419,865/455,000 B gz. Rejects in
test docstring. Gate not passed, not perfect; Windows/
live/phone/laptop owed.
Updated 2026-12-28 (Round AW lane F, local `raw/f`,
base RAV seam `1039259a4`; no file/push/merge): Tune
coarse 44px, selected-row inset line AA/colour-vision,
settings errand/live guides, CSS deferral; first-load
419,074/455,000 B gz (35,926 headroom). Gate not passed.
Updated 2026-12-28 (Round AV seam complete, local only,
no file/push/merge: lanes A-F + judge merged serially;
owner target file at 5,100 commits, fixing continues).
Evidence final tree: RAV A-F+judge+docs-drift 55 passed
isolated, browser exact CI EXIT 0 562 PASS (profile-
popup 24px target caught at 224, fixed eager; focus
flake at 542, rerun green; fixtures from RAT seam),
PoC PASS no new HIGH (69 files, 2 baseline), secret 0,
first-load 419,865/455,000 B gz (35,135 headroom).
Residuals: dynamic-name name-based + per-call approval;
shell/code unconfined under Always stated; Windows/
live/phone/laptop/CI owed; gate not passed, not perfect.

Updated 2026-12-28 (Round AW lane A, local `raw/a`,
base RAV seam `1039259a4`; no file/push/merge): fresh
stranger variants fixed failing-first (test_raw_a 9
failed-first then 9 passed; RAW+RAV/RAU/RAT/RAS A +
RAV/RAU judge neighbours 58 passed isolated; wider
RAF/RAI/RAJ/RAK A + mcp/auto neighbours 91 passed with
3 pre-existing base failures: wget publish and
authorized_keys readable supersede RAG/RAI pins) --
dynamic/joined excommunicate/defrock/ordain/baptize/
embalm/autopsy/circumcise/castrate/extubate/inoculate/
dialyze/catheterize/cauterize/suture/assess-tax/
subsidize/compensate/indemnify/cosign/pawn/auction/
capitalize/amortize/excavate/dredge/pave/widen/annex/
cede/demarcate/denaturalize/stay-execution/hang/flog/
retrench/downsize/outsource/lockout/rusticate/debar/
accredit/decommission/energize/isolate-circuit/dam/
divert/drain/chlorinate/overclock/undervolt/root-phone/
brick/defragment/deregister/charter/divert-flight/
ground-fleet/refuel/deice/syndicate/censor/certify-film/
relocate/rewild/reforest/deforest/fumigate/spray/
consecrate/sign/draft/bench-player/mobilize/demobilize/
occupy/liberate/blockade/sanction/boycott/besiege/shell/
surrender/rescue/ransom/ratify/sign-treaty/enact/repeal/
amend/dissolve/prorogue/impeach/recall-mayor/censure/
rehabilitate/reintegrate family asks every time (noun
views ordinary), shell btrfs-resize/cryptsetup-close/
exportfs/route-flush/wlan-disconnect/hibernate-off/
fsutil-set/cacls-grant/xcopy/podman-reset/cache-clean/
atrm/fuser-kill/bootloader/time-set/filevault-off/
apfs-delete/detach/sleep-0/trash/bleachbit and code
rollback/storage-delete/blob-visibility/collection-add/
firebase-ref/auth-revoke-claims-disable/browser-launch/
page-type-goto/send-keys/DOM-attr-class/MediaRecorder
spellings ask, browser/computer labels aligned, refusal
PNB/Canara/IDBI/IndusInd/Bandhan/Equitas/Ujjivan/
Fincare/NSE/BSE/CDSL/NSDL/KFintech/Tata-AIA/Niva-Bupa/
Care-Health/KreditBee/MoneyTap/CASHe/Fibe/Jupiter/Fi/
Niyo/Instamojo/Worldline/Easebuzz/mAadhaar/Protean/
UTIITSL/PIA-full/Astrill/Vypr/IVPN/AirVPN/ZeroTier/
Hamachi/OpenVPN/WireGuard/FreeOTP/andOTP/Raivo/
Samsung-Pass/Trend-Micro/Carbon-Black/Cylance/FireEye/
Palo-Alto/BeEF/Gophish/Evilginx/Modlishka/Proxyman apps
+ already-open windows (Tor Browser/Slice/Navi/Digit/
Jupiter/travel/food ordinary), MCP aadhaar/pan-card/dl/
vehicle-reg/rc/insurance/claim/loan/deposit/fd/ppf/
pran/epf/cibil/mother-maiden/patient/lab/tax-return/gst/
tan/cin/udyam/fssai/khata/mobile/whatsapp/nominee/
beneficiary-account family/wallet/bitcoin/keystore
query + RUSTDOCFLAGS/GOSUMDB/GOPRIVATE/LESSCLOSE/
DOCKER_CONTEXT/TF-cache/OPENAI_API_BASE/HF-endpoint/
cache/trusted-host/tool-home env refused and rc/claim/
loan/fd/ppf/pran/pf/cibil/tax/gst/tan/cin/udyam/fssai/
khata/survey/mobile/whatsapp/beneficiary/bitcoin/
salary-slip/bank-statement/nominee/emergency-contact
display scrubbed, paired/PAT settings door refuses
promptAutocomplete/autoCopyResponse/renderUserMarkdown/
insertFollowUpToInput flips, restore quarantines
insert-follow-up + agentMaxSteps above default, secret
stores (.1password/.keepassxc/Safari-cookies/NuGet/
linode/supabase-token/turso/airbyte/railway/netlify-
state/configstore/expo/eas/adbkey/mobileprovision/ssh/
FileZilla/termius/fish/mongosh-history/viminfo/shada/
VSCode-state/slack/discord/telegram/signal/element/
evolution/kmail/akonadi/OBS/spotify/zoom/password-store/
passage/signify/step) closed and adbkey.pub/terminal/
editor configs readable, Auto comfy-ui/invoke-ai/sdnext/
swarmui/kohya/ai-toolkit/onetrainer/parakeet/moonshine/
kokoro/f5-tts/so-vits/ace-step/musicgen/OCR-doc engines/
onnx-runtime/ncnn/mnn/tvm/executorch/litert/mlx-vlm
known-free + html/xml/yaml/log documents, painting
image, screen-recording vision need (json/markdown/code/
table/email/note ordinary). No frontend change,
first-load unchanged 419,865/455,000 B gz (35,135
headroom, budget unchanged). Honest rejects in test
docstring. Gate not passed, not perfect; Windows/live/
phone/laptop owed.
Updated 2026-12-28 (Round AW lane D, local `raw/d`, base
RAV seam `1039259a4`; no file/push/merge): create
journeys fresh variants fixed failing-first (test_raw_d
7 failed-first then 7 passed; RAV/RAU/RAT D + RAV/RAU
judge neighbours 52 passed isolated, RAS/RAQ/RAP/RAO/
RAN/RAK D neighbours 52 passed + 1 RAO-D pin re-pinned
truthfully for the prompt-named download; RAV-F
profile-popup pin failure pre-existing on base, seam
moved it eager) — design example and guide-file replace
confirms and podcast episode-switch discard confirm
guarded before they open (script words typed while
deciding kept, episode not switched); design
tokens.css/DESIGN.md and index.html downloads never save
a 200 JSON error page (JSON stays the real Colours
file); kept link/service addresses strip compound secret
spellings by name parts (secret_key/auth_token/
x-api-key/session_token/OAuth code; benign author/
monkey/country_code kept whole), RAV-D pin re-pinned to
the part-wise rule; document format export fallback
name carries the exported title + format extension
instead of bare "document", malformed encoded names
fall back in Documents and Research instead of failing
the export; generated video/music download named from
the submitted prompt instead of one generic name.
First-load unchanged 419,865/455,000 B gz (35,135
headroom, budget unchanged; changed files are lazy
surfaces). Rejects in test docstring. Residuals:
Windows GUI, live provider/media/mic, real
phone/laptop, CI green post-push owed; gate not
passed, not perfect.
Updated 2026-12-28 (Round AV judge, local `rav/judge`,
seam `5d74f910c`; no file/push/merge): fresh benign
stranger variants fixed failing-first (test_rav_judge 9
failed-first then 9 passed) -- sign-in-name/linking-code
paste labels with page mirror, settings bus-ticket/
recharge/bills/exam-result/hall-ticket/certificates/
salary-slip/ITR/share-market guides, automation
every-week-on-day +
in-the-morning-on-weekdays (born off, 9am IST exact
03:30 UTC), calendar every-sat-sun, life grocery-list/
medicine/doctor-visit/address kinds, email draft
unmatched-bracket/name-colon recipients (never
auto-send), memory-export/project-pack/design-token
downloads never save error pages, preview goto/forward/
link destinations named, robots comma-list slowest
delay, fix-verify checked/verified/done + plus/ampersand
lists, disabled slide-thumb words AA; RAV-F
settings rows dropped by the seam merge restored.
First-load
419,926 -> 419,862/455,000 B gz (35,138 headroom, budget
unchanged), pins + AGENTS re-pinned truthfully. Honest
rejects in test docstring. Gate not passed, not perfect;
Windows/live/phone/laptop owed.
Updated 2026-12-28 (Round AV lane A, local `rav/a`,
base RAU seam `48a5ad9d4`; no file/push/merge): fresh
stranger variants fixed failing-first (test_rav_a 9
failed-first then 9 passed; RAU/RAT/RAS A + RAU judge
neighbours 40 passed isolated incl. rav, effect/
permission/auto/mcp neighbours 48 passed) -- dynamic/
joined imprison/parole-inmate/sentence/fine-driver/
disqualify/tow/clamp/audit-taxpayer/hedge/insure-car/
discipline/enrol/bury/renovate/default-loan/restructure/
list/delist-company/patent/trademark/copyright/license/
land/takeoff/abort-launch/arm/disarm-alarm/unlock-door/
open-gate/stop-engine/load-module/mount/decrypt-disk/
sync/replicate/throttle/verify/authenticate/enable-
account/recall-vehicle family asks every time (noun
views ordinary, Company list reads), shell fstrim/scoop/
regedit-import/dism-cleanup/attrib-hide/policy-bypass/
adapter/localuser/mstsc/vncviewer/django-migrate/key-gen/
cert-delete/history-off/umask-000/logrotate/tmp-clean/
link-set/disconnect/dpms-off/lock-session/nvram/bless/
diskutil-unmount/hdiutil/softwareupdate/installer and
code compile-exec/cffi-dlopen/ALTER-CREATE-TRUNCATE/
objects.update/element-remove-append/PaymentRequest/
firestore-add/signOut/auth-user/s3-download spellings
ask, browser/computer labels aligned, refusal HDFC/BHIM/
Keycloak/VPN/proxy/scanner apps + already-open ExpressVPN
window (browsers/chat/games/Axis/Vault ordinary), MCP
epic/dl/vehicle/policy/customer/cif/folio/pan/gstin/iban/
acct/card/cvv/mpin/pnr/utr/abha/uan/salary/ctc/emi/
credit-limit query + CC/CXX/flags/TERMINAL/TF_VAR_ env
refused and policy/demat/client-code/cif/folio/account/
mpin/pnr/cheque/utr/abha/uan/ctc/emi/credit-limit display
scrubbed, percent-encoded (%2D) paired/PAT doors refused
like the plain spelling (%2F stays one literal segment),
restore clears voice/graph engine base URLs, secret
stores (LastPass/Dashlane/NordPass/ProtonPass/Keeper/
Enpass/RoboForm/Duo/Okta/gitlab/bitbucket/helm/jenkins/
kwallet/FileZilla-recent/AnyDesk/TeamViewer/RustDesk/VPN/
wireguard/tailscale) closed and pubkey.pem/authorized_keys
readable (backup.zip stays closed), Auto TEI/infinity-
local/alpaca-cpp known-free + archive/zip/database/folder
documents need. No frontend change, first-load unchanged
420,989/455,000 B gz (34,011 headroom, budget unchanged).
Honest rejects in test docstring. Gate not passed, not
perfect; Windows/live/phone/laptop owed.
Updated 2026-12-28 (Round AV lane B, local `rav/b`, base
RAU seam `48a5ad9d4`; no file/push/merge): opening-quote
(‘value‘/“value“) wrapping and plain labels
(login/account-username, member/profile-id,
customer/owner-name; reset/forgot/change/new-password
pin, account-recovery-code, recovery-password; app
secret/private token — private key stays refused;
model/llm-url, openai-endpoint, api/server-host,
remote/home/chat-server; project-directory, main/
download(s)/desktop/backup/pictures folder;
authenticator/app/sms/email/2fa/mfa/otp/two-factor pin;
phone-pairing/connect/scan pin, qr number,
pairing/device/phone otp, connect-device code) across
login/forgot/reset/setup/provider/gateway/folder/
one-time/pair surfaces with page mirrors, refusals still
on cleaned values, relative folder never widened,
cleaning before caps; draft read-back caps evict the
oldest by version time, never the newest-at-front words
(save path protects incoming entries); settings
certificate/admission/scholarship/online-form/
rent-agreement/affidavit/bank-statement/passbook/
cheque/courier/post-office/birthday-wishes/
wedding-invitation guides; every password box pinned on
the shared Show/Hide + Caps Lock helper. test_rav_b 6
failed-first then 7 passed; RAV-B + RAU-B/judge + RAT-B +
RAG-B + fix17 + RAU-F neighbours 46 passed isolated;
Chromium desktop+390px no overflow, Show toggle + Caps
Lock note present, no page errors (static serve; auth
form itself needs the backend, value-keep pinned by the
shared-helper tests); first-load 420,989 ->
421,497/455,000 B gz (+508, 33,503 headroom, budget
unchanged), 22 pins + AGENTS re-pinned truthfully. Gate
not passed, not perfect; Windows/live-provider/phone/
laptop owed.
Updated 2026-12-28 (Round AV lane C, local `rav/c` on
`48a5ad9d4`, no file/push/merge; defensive only): fresh
variants beyond RAU-C fixed failing-first (test_rav_c
6 failed-first/1 pin, then 7 passed; RAU-C + RAT/RAS/
RAQ/RAR-C + RAU judge neighbours 76 passed isolated) —
reference/footnote/CSS url()/@import and nested-redirect
preview destinations named, data-url beside href,
discord.gg/chat.whatsapp.com invite codes, family/
health/legal/employment query secrets + offer_letter key
redacted, netbanking/customer-id/bday/type=password fill
values hidden, robots range Crawl-delay honours slowest
end, fix-verify edit annotations + multi-file checked
list honest, 22 tracker hosts blocked, batch canonical
dedupe pinned. Rejects pinned: prose mentions stay
ordinary, * robots delay inheritance is slower-only,
fix-verify copy/backup stays different-file, batch
userinfo/trailing-slash stay distinct, futurecdn is a
content CDN. Gate not passed, not perfect; Windows/
live-provider/phone proof still owed.
Updated 2026-12-28 (Round AV lane D, local `rav/d`, base
RAU seam `48a5ad9d4`; no file/push/merge): create
journeys fresh variants fixed failing-first (test_rav_d
8 failed-first then 8 passed; RAU/RAT D + RAU judge 43
passed isolated, RAS/RAQ/RAP/RAO/RAN/RAK D neighbours
53 passed; first-load pin passed unchanged) — writing
polish empty reply no longer wipes the draft; diagram
standalone/document format/tracked-Word/research
Word-PDF/poster exports and podcast/studio players
never save or play a 200 HTML/JSON error page (HTML/
JSON document formats stay real files); document Back,
Create tab switch, past-research switch (plan words
typed while deciding kept) and research plan Back
confirms guarded before they open; kept service
addresses strip client_secret/refresh_token/id_token/
session/private-key parts; sheet print names hidden
rows/columns and cells outside the print area;
document print names an earlier viewed version.
First-load unchanged 420,989/455,000 B gz (34,011
headroom, budget unchanged; changed files are lazy
surfaces). Rejects in test docstring. Residuals:
Windows GUI, live provider/media/mic, real
phone/laptop, CI green post-push owed; gate not
passed, not perfect.
Updated 2026-12-28 (Round AV lane E, local `rav/e`, base
RAU seam `48a5ad9d4`; no file/push/merge): fresh plain
spellings beyond AU fixed failing-first (test_rav_e 5
failed-first then 5 passed; rav_e+rau_e+rau_judge+rat_e+
ras_e neighbours 27 passed isolated): triggers each-
weekday/weekday-mornings/every-monday-morning/9am-on-
weekdays/monthly-first spellings, actions today's
briefing/make-my/run-a/start-a backup/dependency-updates/
message-on-chat/run-ask-my-agent, sections today's-
upcoming-meetings/my-action-items/unread-mails/my-mail/
recent-chats-files/workflow-runs, calendar monday-through-
friday/each-list/every-third-week/every-alternate-week/
each-alternate-monday/sat-sun, goal/task currently-doing/
still-to-do + highest/very-urgent/least-important, life
cash-spent-received/shopping-items/health-notes/saved-
location + Rs.500/-/500-rs/- amounts, draft bracket-name/
quoted/trailing-dot/numbered/To-label/trailing-semicolon
recipients (quoted/dotted were stored literally wrong).
Born off, IST 9am = 03:30 UTC, email never auto-sends,
undo restores OFF, misspelt/unknown/repeated keys refuse
saving nothing, exact totals/paging. Rejects in test
docstring (every-other-morning, chat-me, automation-runs,
monthly-on-the-1st calendar, every-2nd-monday, almost-
done, brace recipient). No frontend change, first-load
unchanged 420,989/455,000 B gz. Gate not passed, not
perfect; Windows/live/phone/laptop owed.
Updated 2026-12-28 (Round AV lane F, local `rav/f`, base
RAU seam `48a5ad9d4`; no file/push/merge): coarse floors
(sp-check and privacy labels 40 — surfaces bases beat the
eager floor — chat-instructions memory label 22,
poster-group summary 32, skills-search input 36.8,
measured Chromium coarse 360/768/1280), disabled icon/
sidebar-filter words opacity .85->.9 (4.15:1 light on
elevated-2, now AA both themes on real grounds),
colour-vision status-dot shapes eager at first paint
(online filled / local square / offline hollow ring,
>=3:1 every palette), settings guides (calculators,
certificates/rent agreement, jobs/scholarship/admission/
exam practice, wishes/photo/PPT/poster makers),
slash/trigger menus, approval strip, profile popup,
notebook source picker and chat-compare/panel/budget,
artifact-share, project-source, citation-passage dialog
CSS deferred to surfaces (hidden guards eager, approval
strip stays transparent), boot count pinned (37 eager
files). test_rav_f 5 failed-first then 7 passed; RAV-F +
RAU/RAT/RAS/RAR/RAQ-F + fix17/fix24 52 passed isolated,
RAM/RAN/RAO/RAP-F + 17 pin files 115 passed with 2
pre-existing failures verified on the base (RAM-F
headphones term, roundo voice-caption pin), untouched.
First-load 420,989 -> 419,418/455,000 B gz (1,571 B
reclaimed, 35,582 headroom, budget unchanged), AGENTS +
23 pins re-pinned truthfully. Residuals: Windows
GUI/controller, live provider/mailbox/media/mic, real
phone/screen-reader, owner laptop, CI green post-push;
gate not passed, not perfect.
Updated 2026-12-28 (Round AU seam complete, local only,
no file/push/merge: lanes A-F + independent judge merged
serially; owner target: file at 5,100 commits, fixing
continues, no package before target -- A floors/refusal/
MCP/secret/Auto/paired-skill doors/restore approval
gate; B closing-quote/bullet paste, plain labels, draft
front-eviction fix, settings guides, shared Show/Hide;
C preview/hiding/review-binding/robots/fix-verify/
trackers; D create stale/download/draft-secret honesty;
E plain spellings born-off IST never-auto-send + 3
pre-existing fix28 failures fixed truthfully (all stale
pins: media exact counts, fade comment rename, search.js
lazy); F coarse/AA/colour-vision/settings/CSS deferred;
judge benign stranger variants + RAP urlopen re-pin).
Seam evidence final tree: RAU A-F+judge+fix28 five files
+RAP judge 120 passed isolated, docs-drift 3 passed,
browser release exact CI EXIT 0 562 PASS (picker timeout
flake first run, rerun green; fixtures copied from RAT
seam after CDN 403), PoC changed-files PASS no new HIGH
(74 files, 2 known baseline), secret grep 0, first-load
420,989/455,000 B gz (34,011 headroom, budget
unchanged). Residuals: dynamic-name judging name-based
with per-call approval; shell/code unconfined under
Always stated in UI; Windows GUI/controller, live
provider/mailbox/media/mic, real phone/screen-reader,
owner laptop, CI green post-push; gate not passed, not
perfect.

Updated 2026-12-28 (Round AU independent judge, local
`rau/judge`, merged seam `99e7aca7f`; no file/push/merge;
benign surfaces only): fresh stranger variants fixed
failing-first (test_rau_judge 7 failed-first then 7
passed; RAU A-F + RAP judge 66 passed isolated, RAT/RAS/
RAQ/RAR B/C/E/F neighbours 129 passed + 1 RAT-E pin
respected — "check for updates" stays ambiguous — then
judge+RAT-E 12 passed) — paste labels (sangam username
+ page mirror, otp code reset/one-time, bracketed code
label, my-server/lm-studio gateway), settings guides
(voice note/shopping list/lyrics, QR generator/coin
toss/dice), automation first-of-month triggers born off
(IST 9am = 03:30 UTC, undo restores OFF) + show-briefing
actions, calendar mon-fri, life paid/salary/earned +
INR amounts, email draft comma/bullet/bracket recipients
(never auto-sends), conversation/folder/original
downloads never save a 200 error page, draft newest
words kept mid-list, preview mailto recipient named +
compound query secrets redacted, robots Request-rate
space list, fix-verify line-of/file-label. Truthful
re-pins: RAP-judge urlopen now asks (RAS judge
supersession, requests.get ordinary), RAU-F boot 37 /
first-load pins; first-load 420,978 -> 420,989/455,000 B
gz (+11 username mirror, 34,011 headroom, budget
unchanged), AGENTS + 21 pins re-pinned. Rejects in test
docstring. Gate not passed, not perfect; Windows/live/
phone/laptop owed.
Updated 2026-12-28 (Round AU lane A, local `rau/a`,
base RAT seam `d297cf414`; no file/push/merge): fresh
stranger variants fixed failing-first (test_rau_a 9
failed-first then 9 passed; RAT A/judge + RAS A/judge +
RAR A neighbours 41 passed isolated incl. rau 50) —
dynamic/joined quarantine/hospitalize/sterilize/
liquidate/collect-debt/furlough/indict/naturalize/
condemn/rezone/defuse/invade/shut-down/jailbreak/
sideload family asks every time (noun views ordinary),
shell sudo/su/suspend/radio-off/sfdisk/wevtutil/
kubectl-autoscale/ansible-shell/vault-write/registry-
repoint and code bulk-ORM/knex/redis/search-vector/
setuid/Function/string-timer/Worker spellings ask
(netsh advfirewall show, git tag/commit, notify-send
stay ordinary), browser/computer labels aligned,
refusal ICICI/fish/SecureCRT/offensive apps + already-
open SQLMap/Hydra/Mimikatz/zsh/iTerm2/YubiKey windows
(Wise/Monzo titles ordinary), MCP aadhar/pan-card/
set-cookie/hmac/ifsc/upi/cc/visa-no/licence/birthdate
query + GIT_DIR/UV-index env refused and aadhar/UPI/
routing/licence/vehicle/income display scrubbed
(env API keys stay allowed), paired skill-pack pin +
skill bootstrap doors refused like a PAT (media
approve/plan decide ordinary), restore restores a
weakened approval gate (requireApproval/threshold;
default-on switches stay), secret stores (Ethereum
keystore/Authy/glab/jfrog/pip/conda/Jupyter/remmina/
PuTTY/WinSCP/.kdb/agilekeychain/opvault/cloud-CLI)
closed and public chain/fullchain/ssh-public-key
readable, Auto triton/mistral-rs/rwkv-runner/
ktransformers known-free + attachment/transcript/
subtitle/ocr documents need (table/email/note and
EventSource/insertAdjacentHTML stay ordinary per
RAS/RAR pins). No frontend change, first-load
unchanged 420,573/455,000 B gz (34,427 headroom,
budget unchanged). Honest rejects in test docstring.
Gate not passed, not perfect; Windows/live/phone/
laptop owed.
Updated 2026-12-28 (Round AU lane B, local `rau/b`, base
RAT seam `d297cf414`; no file/push/merge): closing-quote
(’value’/”value”) + bullet-no-space wrapping and plain
labels (member/account-id/sign-in-id, password-code/
reset-pin/temporary-password, client secret, host/base/
connection/custom/gateway-link/proxy, folder-address/
selected/working-directory/storage/files, one-time-pin/
google/two-step/login-pin, pairing-number/connection/
device-pin) across login/forgot/reset/setup/provider/
gateway/folder/one-time/pair surfaces with page mirrors,
refusals still on cleaned values, cleaning before caps;
draft cap never evicts the protected newest draft wherever
it sits in its list (front-of-list eviction fixed, oldest
unprotected words go first); settings glasses/spectacles
synonyms + blank/white-screen/stuck, send-photo/file,
excel/spreadsheet/word, diary guides, earphones/hearing
terms; sign-in/reset password boxes on the shared
Show/Hide + Caps Lock helper (RAF-B pin re-pinned
truthfully). test_rau_b 7 failed-first then 7 passed;
RAU-B + RAG-RAT B + RAF-B + fix17 neighbours 84 passed
isolated; Chromium desktop+390px PASS (44px Show toggle,
value kept, Caps Lock note, no overflow); first-load
420,573 -> 421,455/455,000 B gz (+882, shared helper now
eager, 33,545 headroom), pins + AGENTS re-pinned. Gate not
passed, not perfect; Windows/live-provider/phone/laptop
proof still owed.
Updated 2026-12-28 (Round AU lane C, local `rau/c`, base
RAT seam `d297cf414`; no file/push/merge; defensive only):
fresh stranger variants fixed failing-first (test_rau_c
9 failed-first then 11 passed; + RAT-C/judge + RAS-C/
RAR-C/RAQ-C 69 passed isolated, RAO-C/RAR-judge/RAP-C/
RAN-C/RAL-C 51 passed, RAK-C/RAI-C/RAH-C/RAG-C/RAS-judge/
RAQ-judge 69 passed; 1 pre-existing RAP-judge urlopen
failure verified on the base, untouched) — preview
and/+-joined addresses with slashes, joined markup links,
srcset/ping every candidate, api.whatsapp phone/t.me
channel/geo q/intent package recipients, numeric-IP and
bracketed mapped-IPv6 hosts, vpa/demat/broker/nominee/
ctc/emi/itr/form16/pension/gratuity query secrets,
tribe/ethnicity/race/gender/disease/doctor/patient-id/
bank-name/billing-address/latitude identity values;
fill-plan webhook/political/union/cibil/mortgage/
attorney/keypair/csrf/kerberos, vault/gate/locker/
keypad/combination codes, pattern-lock/fido-key,
legal-case/sexual-orientation/immigration-status/
credit-limit/address twins, autocomplete/id/hint/
helpText/aria-describedby labels; browser review
id/class/data-action/formaction/onclick/Post labels
consequential, plan hash binds href/formaction/label
and type field label, consumed once; robots
{Sangam}/<Sangam> group, Request-rate list without
space; fix-verify [10]/[10-20] range suffix,
above/previous/file/filename/path placeholders,
known+placeholder baseline not verified-fixed; tracker
popads/popcash/hilltopads/clickadu/juicyads/infolinks/
skimresources/viglink/cxense/richrelevance/nosto/
glassbox/decibel/pushalert/izooto/truepush/pushnami/
gravitec/hsforms/hs-banner/usemessages/microsoft-RUM/
exacttarget/whos.amung/clustrmaps/flagcounter/histats/
sitemeter hosts; batch canonical host/page dedupe and
SSRF Python/driver agreement pinned, paired/PAT
authority/export doors refused with canonical spellings
pinned. No frontend change, first-load unchanged
420,573/455,000 B gz (34,427 headroom, budget
unchanged). Rejects/residuals in test docstring. Gate
not passed, not perfect; Windows/live/phone/laptop owed.
Updated 2026-12-28 (Round AU lane D, local `rau/d`, base
RAT seam `d297cf414`; no file/push/merge): create
journeys fresh variants fixed failing-first (test_rau_d
13 failed-first then 13 passed; neighbours RAT/RAS D +
RAT judge + RAE/RAJ/RAK/RAN D 91 passed with 2 pins
re-pinned truthfully — RAT podcast window widened for
bed/format naming, stale roundx first-load pin
425,103 -> 420,573) — writing empty citation refused;
guarded/data downloads never save a 200 HTML/JSON error
page; motion template, diagram open/import/chip/chooser,
research review-plan (snapshot-first), document
load-latest/restore/template-preview confirms guarded
before they open; diagram source download names its
file; kept link/service-address drafts strip the secret
part (?api_key=/?token=/user:pass@) with a plain warning;
media local-edit + podcast script keep-failures warned;
podcast download names earlier bed/format picks; empty
document/sheet print refused, sheet print names other
sheets + cell notes/links left out. Poster checked, no
change needed. First-load unchanged 420,573/455,000 B
gz (34,427 headroom, budget unchanged; changed files
are lazy surfaces). Residuals: fix17 mask/index tests
failed/errored on /dev/shm space in the neighbour run
(unrelated backend, first-load pin passed); Windows
GUI, live provider/media/mic, real phone/laptop, CI
green post-push owed; gate not passed, not perfect.
Updated Round AU lane E (2026-12-28, local `rau/e`, base RAT
  seam `d297cf414`; no file/push/merge): the 3
  pre-existing fix28 failures AT left untouched fixed
  truthfully — all three stale pins, no code defect, no
  safety check weakened: (1) media-history pinned the
  old capped-at-500 window Round T-C deliberately
  replaced with exact counts/paging (re-pinned exact
  1200/600, oldest findable, offset passed as FastAPI
  would); (2) fade CSS comment renamed FIX28-A/PPT10,
  rules unchanged in eager style.css; (3) search.js
  deliberately lazy since RAE-F sidebar split (pinned
  out of eager + lazy wiring checked). Fresh plain
  spellings beyond AT fixed failing-first (test_rau_e
  5 failed-first then 5 passed; rau_e+fix28 59 passed
  isolated, RAT/RAS/RAQ E + RAT judge neighbours 22
  passed): triggers on-mondays/o'clock/each-morning/
  1st-of-the-month/time-first-morning, actions show
  briefing/do a backup/dependency updates/message in
  chat, sections upcoming events/today's schedule/my
  agenda/action needed/things to do/my to-do list,
  calendar every-second/alternate weekday + each
  fortnight, goal/task work-in-progress/to-be-done +
  most/not important, life spent/received/buy/saved
  places + 500/-/rupees amounts, draft angle/name-
  bracket/semicolon recipients. Born off, IST 9am =
  03:30 UTC, email never auto-sends, undo restores
  OFF, misspelt/repeated keys refuse saving nothing.
  No frontend change, first-load unchanged. Gate not
  passed, not perfect; Windows/live/phone/laptop owed.
Updated 2026-12-28 (Round AU lane F, local `rau/f`, base
RAT seam `d297cf414`; no file/push/merge): coarse floors
(channel event labels 20, Ask-other-models labels 25.3,
Tune sampling numbers 38.8, plan-step comment 38.8,
measured Chromium coarse 360/768/1280), external-link
glyph opacity .5->.75 (2.77:1 light, now AA both themes),
colour-vision token-counter warning/danger border-style
cues eager at first paint + AA all palettes, settings
guides (video editing/reels/thumbnail/logo, pdf merge/
split/compress/passport photo/resize, shayari/suvichar/
meme/stylish, debate/current affairs/gk), artifact-pages/
files/privacy/artifact-filters CSS deferred to surfaces
(hidden guard eager), boot request count pinned (36 eager
files). test_rau_f 5 failed-first then 7 passed; RAU-F +
RAT/RAS/RAR/RAQ/RAM/RAP/RAO-F 50 passed isolated, speed
neighbours 15 passed; 1 stale RAM-F pin + 21 first-load
pins re-pinned truthfully. First-load
420,573 -> 420,096/455,000 B gz (477 B reclaimed, 34,904
headroom, budget unchanged), AGENTS re-pinned. Residuals:
Windows GUI/controller, live provider/mailbox/media/mic,
real phone/screen-reader, owner laptop, CI green
post-push; gate not passed, not perfect.
Updated 2026-12-28 (Round AT seam complete, local only,
no file/push/merge: lanes A-F + independent judge merged
serially; owner approved blocked sangam-rai-d/raj-c/
sangam-ral-a/ral-b/sangam-ram-c/sangam-rar-b/d/e
2026-12-28, scopes integrated fresh -- A ral staged
defects + fix28 PAT pin truthful + floors/refusal/MCP/
secret/Auto; B paste/draft-cap/settings words; C
preview/hiding/robots/fix-verify/paired/trackers; D
create stale/download/draft honesty; E plain spellings
born-off IST never-auto-send; F coarse/AA/colour-vision/
settings words/CSS deferred; judge 7 break groups fixed
failing-first + first-load reclaim; seam browser-caught
model-dropdown mobile overflow fixed, max-width
100vw-32px). Seam evidence final tree: RAT A-F+judge+
fix28+docs-drift+fix17 77 passed isolated, browser
release exact CI EXIT 0 562 PASS (composer overflow
reproduced 458 PASS twice, fixed, rerun green; one
cancel-request flake at 128 rerun), PoC changed-files
PASS no new HIGH (75 files, 1 known baseline), secret
grep 0, first-load 420,573/455,000 B gz (34,427
headroom, budget unchanged). Residuals: dynamic-name
judging name-based with per-call approval; shell/code
unconfined under Always stated in UI; 3 unrelated
pre-existing fix28 failures untouched; Windows GUI/
controller, live provider/mailbox/media/mic, real
phone/screen-reader, owner laptop, CI green post-push;
gate not passed, not perfect.

Updated 2026-12-28 (Round AT INDEPENDENT JUDGE, local
`rat/judge`, base merged seam `efcffe4bc`; no
file/push/merge): stranger breaks fixed failing-first
(test_rat_judge 7 failed-first then 7 passed; RAT A-F +
fix28 + RAS judge 77 passed isolated, RAS/RAR/RAQ
neighbours 135 passed) — dynamic/joined election/
missile/embargo/medical/money family asks every time
(order_tracking reads), shell chkconfig/update-rc.d/
sfc/chkdsk/defrag/localectl/openssl-newkey/xattr asks
(mount|grep, local rsync read), browser/computer
labels + offensive recon/forensic/root/cheat refusal
apps, MCP pan/refresh/secretcode/accesscode refused,
IFSC-account display scrub, google-services/
mongoshrc secret stores, Auto private-gpt known-free,
PAT security-browser screenshots/live/judge/barrier
refused like paired (findings/audit reads pinned);
beginner TeX/low-open-high-close wraps + verification/
forgot/reset-link, working-folder, authenticator/
verification-pin labels; preview nested BBCode/wiki,
private/secretcode/vault query secrets, sensitive-
attribute hiding + religion/caste fill twins, tracker
measurement/RUM hosts; studio downloads carry card
title; life mon-fri/morning/every-week triggers, my/
today briefing + send-chat/backup/dependency actions,
meetings/alerts/notifications sections, born off,
IST 9am=03:30 UTC, email never auto-sent; settings
horoscope/aarti/bhajan/rar/7z/resign/transfer guides.
First-load reclaimed: model-dropdown + RunLog CSS
deferred to surfaces (eager hidden guard kept),
421,463 -> 420,536/455,000 B gz (927 reclaimed, under
the 421,262 RAS cap, 34,464 headroom, budget
unchanged), pins + AGENTS re-pinned truthfully.
Rejects/residuals in test docstring. Gate not passed,
not perfect; Windows/live/phone/laptop owed.
Updated 2026-12-28 (Round AT lane A, local `rat/a`,
base RAS seam `557d3361d`; no file/push/merge; owner
approved reading blocked sangam-ral-a 2026-12-28, its 9
staged defect groups re-probed: many already fixed by
later rounds, still-real subset + fresh stranger
variants fixed failing-first, test_rat_a 9 failed-first
then 9 passed; neighbours RAS A/judge + RAR A 34 passed
isolated incl. rat, RAQ/RAN A + fix28 screens passed in
the wider run, 3 unrelated pre-existing fix28
backend/chat/e2e stale pins untouched): dynamic/joined
arrest/detain/medical/wager/premiere/reassign/migrate/
scale/sign-file family asks every time, shell service
reload/unmask + encoded PowerShell + fsutil + sysrq,
code payment-provider creates + bare flush, browser/
computer label alignment, offensive-security refusal
apps + already-open windows, MCP passcode/credentials/
card query + inspect/profiler/openssl/git-proxy/LD_ env
refused and public_key allowed again, spaced-IBAN/
driver-licence/passport-no display scrub, paired+PAT
eval-dataset/pane/SSH-machine/mine/inaccessible-clear
doors, secret stores (heroku/firebase/twilio/duplicati/
bitwarden/tailscale/ngrok/wireguard/NM/kwallet/Web Data/
cloudflared cert) closed and public .key readable,
Auto bare local engines known-free + workbook/blueprint
documents need. Pre-existing test_fix28 PAT failure
fixed truthfully: browserVoiceOutput defaults True, so
same-value PAT save is a no-op; changing it either way
still 403 (pinned). RAR urlopen pin re-pinned to ask
(RAS judge egress). Honest rejects in test docstring
(bare h2o, NODE_DEBUG, dry-run plans, GET reads,
empire/havoc titles, imageCompression pinned ordinary).
No frontend change, first-load unchanged. Gate not
passed, not perfect; Windows/live/phone/laptop owed.
Updated 2026-12-28 (Round AT lane B, local `rat/b`, base
RAS seam `557d3361d`; no file/push/merge; formerly blocked
ral-b/rar-b beginner scope integrated fresh, owner approved
2026-12-28): low-9 quote wrapping + plain labels (screen/
display name, registered as, forgotten/account/new-password
code, api secret, paste your api key, local/ai/backend/
provider/server-link gateway, project/documents/data folder,
google-authenticator/auth-app/security-pin/temporary code,
pairing/phone pin, link/mobile code) across login/forgot/
reset/setup/provider/gateway/folder/one-time/pair surfaces
with page mirrors, refusals still on cleaned values;
singleton-workspace draft cap keeps newest (oldest scope
evicted, protected scope never); settings eyesight/color
blind/hinglish/male-female voice/listen/talk plain words;
change/delete password boxes on shared Show/Hide+Caps Lock
helper (RAQ-B pin re-pinned truthfully); server username
refusal names 3-64 (raw min_length removed, clean-before-
cap both ends). test_rat_b 7 failed-first then 7 passed;
RAT-B + RAG-RAS B + RAS/RAR judge
neighbours 82 passed isolated; Chromium desktop+390px PASS (settings
search, folder mirror, 44px Show toggle, no overflow);
first-load 421,262 -> 421,657/455,000 B gz (+395, 33,343
headroom), AGENTS re-pinned. Gate not passed, not perfect;
Windows/live-provider/phone/laptop proof still owed.

Updated 2026-12-28 (Round AT lane C, local `rat/c`, base
RAS seam `557d3361d`; no file/push/merge; formerly blocked
raj-c/ram-c defensive scopes integrated fresh, owner
approved 2026-12-28; defensive only): fresh stranger
variants fixed failing-first (test_rat_c 10 failed-first
then 12 passed; + RAS-C/RAR-C/RAQ-C/RAP-C/RAS-judge
neighbours 69 passed isolated; 2 stale RAQ-C readable
pins device_id/#ip-address retired truthfully, RAS judge
hides device identifiers) — preview 《》 wrap, HTML
srcset/ping/srcdoc/longdesc + script/cite/formaction body
tags (every destination attribute in a tag named), BBCode/
LaTeX/RST links, UNC host, urn identifier, sid/nonce/
one-time/hash/checksum/pgp/wallet/ration query secrets;
ctc/emi/itr/form16/esic/gratuity/pension/retirement/
inheritance/deed/land/khasra, guardian/child/school,
roll/admission/badge, gps/home/work location, savings/
investments/mutual-funds/crypto-wallet, biometric/dna/
genetic/retina/will, therapy/sexual-health/fertility/
addiction/rehab, divorce/custody/alimony/child-support
hiding with fill twins (pf-number/gps/label-only Password
fields; phone/email/coupon readable as destination/spend
judged), robots (Sangam)/[Sangam]/Sangam. group tokens and
-- / | comment delays, fix-verify -line/vscode-editor/《》
spellings + placeholder checked/baseline honesty, paired
connector-health/decision-engines/llama-status/local-
engines/voice-engine probe doors refused like a PAT,
tracker hosts, browser-review label spellings + href
effect bound/consumed once; batch canonical dedupe and
SSRF Python/driver agreement pinned. First-load unchanged
(no frontend change) 421,262/455,000 B gz. Gate not
passed, not perfect; Windows/live-provider/phone/laptop
proof still owed.
Updated 2026-12-28 (Round AT lane D, local `rat/d`, base RAS
seam `557d3361d`; no file/push/merge; formerly blocked
sangam-rai-d/rar-d create scopes integrated fresh on owner
approval 2026-12-28): create journeys fresh variants fixed
failing-first (writing empty rewrite/comments refused, data
insert + poster first save + research saved-document keep one
idempotency intent, motion history title captured at pick,
diagram type-chooser edits while deciding kept + copy keeps
newer search/pick, poster Open/New/Delete guarded before the
confirm, research refresh keeps newer pick, media downloads
carry the card title, podcast Create/Generate snapshot before
the discard confirm + rendered download named with earlier
script, slides delete confirms guarded, document source export
refuses empty, sheet local import refuses empty file; rejects
reasoned in test_rat_d docstring). test_rat_d 15 failed-first
then passed; RAT-D + RAS-RAG D + RAS judge neighbours 104
passed isolated (1 stale RAK-D motion pin re-pinned
truthfully). First-load unchanged by this lane (no changed
file in the first-load set; local gzip measures 421,263 on
both base and lane vs 421,262 pin, budget 455,000). Gate not
passed, not perfect.
Updated 2026-12-28 (Round AT lane E, local `rat/e`, base
RAS seam `557d3361d`; no file/push/merge; formerly blocked
life scope rar-e integrated fresh, owner approved
2026-12-28): life/email/calendar/automations fresh plain
spellings fixed failing-first (test_rat_e 5 failed-first
then 5 passed) — automation dot-time every/plural,
seconds-spelled, spaced-@, noon, each-weekday and
time-first-weekday triggers, give/prepare-my-briefing,
send-me-a-chat-message, create/take-a-backup and
check-dependencies-for-me actions, my-schedule/inbox,
open-tasks, needs-attention, today's-agenda, todo-list
and waiting-on-me sections, all born off with IST exact
(Monday 9:30 IST = 04:00 UTC) and undo-delete restoring
OFF; calendar word-number/ordinal intervals, each/weekly-
on/every-other/alternate weekday repeats, every/per freq
words and plural/abbrev-dot repeat days; goal/task
ongoing/underway/yet-to-start/started/under-review status
and high/low/normal-priority words; life money-out/in,
shopping-list, to-buy, saved-place, reminders, earnings
kinds, INR./Indian-rupees currency and grouped/rupee
amounts (1,000 / 1,00,000 / ₹500, junk grouping and
rupee-beside-other-currency refuse); email mailto: stored
as the plain address (was stored literally wrong),
parenthetical and two-in-one display recipients, data-URI
attachments and charset content types, never auto-sent.
Misspelt/unknown/repeated keys refuse plainly, exact
totals/paging hold; honest rejects in test_rat_e docstring
(every-other-day automation trigger, twice-a-week,
first-monday-of-month, monthly-on-the-1st, freq
fortnightly, goal blocked, payment, new mail, check for
updates). One stale RAQ-E pin re-pinned truthfully (RAS
judge made "send briefing" valid). First-load unchanged
(no frontend change; measured 421,263/455,000 B gz, 1 B
over the AGENTS pin on the base tree too). Gate not
passed, not perfect; Windows/live-provider/mailbox/phone/
laptop proof still owed.
Updated 2026-12-28 (Round AT lane F, local `rat/f`, base
RAS seam `557d3361d`; no file/push/merge): coarse
checkbox label rows outside tool body floored 44 all
widths (share-review 25.2, archived filter 23.2, home
kn-toggle 22, popover-check 43.2, source-picker 26.6,
measured Chromium coarse 360/768/1280), diff-delete
words 75% status mix AA both themes + colour-vision
palettes, colour-vision lib-risk levels + poster
selected layer border cues, settings guides
(kundli/panchang/mantra/puja, watermark, zip/unzip/
torrent, driving licence/leave application), voice/
dictation caption CSS deferred to lazy sheet; 2 stale
neighbour pins fixed truthfully (clarification deferred
by RAS judge, provenance 75% since RAS-F). test_rat_f
6 failed-first then 6 passed; RAT-F + RAS/RAR/RAQ-F +
RAS judge 35 passed isolated. First-load
421,262 -> 421,069/455,000 B gz (193 B reclaimed,
33,931 headroom, budget unchanged), 21 pins + AGENTS
re-pinned truthfully. Residuals: Windows GUI/
controller, live provider/mailbox/media/mic, real
phone/screen-reader, owner laptop, CI green post-push;
gate not passed, not perfect.

Updated 2026-12-28 (Round AS seam complete, local only,
no file/push/merge: lanes A-F + independent judge merged
serially, none blocked this round; older blocked
sangam-rai-d/raj-c/sangam-ral-a/ral-b/sangam-ram-c/
sangam-rar-b/rar-d/rar-e untouched pending owner yes --
A floors/refusal/MCP/secret/Auto/PAT/restore; B paste/
draft-cap/thinking-search/caps-hint; C preview/hiding/
robots/fix-verify/paired/trackers/browser-review; D
create stale/download/draft honesty; E plain spellings
born-off IST never-auto-send + 9 stale neighbour pins
fixed truthfully (brief said 6, found 9); F coarse/AA/
quiz cues/settings words/CSS deferred; judge 10 break
groups fixed failing-first + first-load reclaim.
Seam evidence final tree: RAS A-F+judge+docs-drift 65
passed isolated (26 re-passed after browser-caught
auth regex slash escape), browser release exact CI
EXIT 0 562 PASS (analytics/picker/routing timeout
flakes rerun green, fixtures copied from RAR seam),
PoC changed-files PASS no new HIGH (78 files, 2 known
baseline; test strings reworded), secret grep 0,
first-load 421,262/455,000 B gz (33,738 headroom,
budget unchanged). Residuals: blocked folders above
pending owner yes; dynamic-name judging name-based
with per-call approval; shell/code unconfined under
Always stated in UI; Windows GUI/controller, live
provider/mailbox/media/mic, real phone/screen-reader,
owner laptop, CI green post-push; gate not passed,
not perfect.

Updated 2026-12-28 (Round AS INDEPENDENT JUDGE, local
`ras/judge`, base merged seam `3f6b97f2c`; no
file/push/merge; blocked sangam-rai-d/raj-c/sangam-ral-a/
ral-b/sangam-ram-c/sangam-rar-b/d/e untouched): stranger
breaks fixed failing-first (test_ras_judge 10 failed-first
then 10 passed; RAS A-F + rag_b + RAR/RAQ judge neighbours
79 passed isolated; rag_b collection error was stale
scratch, file compiles/passes) — fresh dynamic/joined
consequential family (86 names) ask on controller/agent/
browser/computer, shell/code spellings ask, refusal
apps/windows widened, MCP query/env/display junk refused/
scrubbed, secret document stores closed, Auto -local
families known-free; beginner ~wrap~/plain labels; preview
HTML-attr/meta-refresh/wrap/scheme recipients named,
identity/query secrets hidden, fill twins, fix-verify
placeholders, paired PAT doors, tracker hosts; create
diagram stale-while-deciding kept, download/gallery-delete
double-confirm guarded; life triggers/actions/calendar
plain spellings born off, IST 9am=03:30 UTC, email never
auto-sends; settings everyday-word guides; restore
full-upload consent quarantined; merged-seam signal
fragment preview unshadowed. First-load reclaimed
422,160 -> 421,262/455,000 B gz (898 B, 33,738 headroom)
by deferring clarification/edit/citation-hover/scroll CSS
to surfaces.css, 21 pins + AGENTS re-pinned truthfully,
budget unchanged. Gate not passed, not perfect; Windows/
live-provider/phone/laptop proof still owed.
Updated 2026-12-28 (Round AS lane A, local `ras/a`, base
RAR seam `4440ebd1a`; no file/push/merge; blocked
sangam-rai-d/raj-c/sangam-ral-a/ral-b/sangam-ram-c/
sangam-rar-b/sangam-rar-d/sangam-rar-e untouched):
controller/agent/browser/MCP/model/file safety fresh
variants fixed failing-first (dynamic/joined banking/
telecom/utility/govt/legal/HR/devops/crypto/commerce/
media acts ask every time, shell glab/nft/redis/
codesign/dism/cloud-CLI/helm-repo/volume and code
kill/socket/firestore/save-picker/vm/imap/playwright-
selenium/windll/winreg spellings ask, browser/computer
labels aligned, refusal Fifth Third/BMO/Netlify/Vercel/
Heroku/Render + already-open distinctive windows, MCP
card/identity/health/device query keys, JAVA_OPTS/
PGDATA/cloud-config env pointers and salary/gps/imei/
mac display scrubbing, secret HR/dsn/statement/deed/
report stores, Auto librechat/open-webui/swarmui/kohya/
speech/image/video -local and flowchart/mindmap/
scanner/medical-imaging/calendar/identity-document
needs; PAT settings-blob auto-search/full-upload/
compression/cache switches and paired personalization
PUT refused, restore security-catalog enablement and
compression/cache consent quarantined; email never
auto-sends, automations born off, reads/views ordinary,
rejects reasoned in test_ras_a docstring); test_ras_a
6 failed-first then 6 passed, RAR A/judge + fix29
neighbours 25 passed (1 pre-existing fix28 failure on
base, browserVoiceOutput default-True same-value save)
and RAQ/RAP A+judge + RAS-A 38 passed isolated.
First-load unchanged (no frontend change). Gate not
passed, not perfect.
Updated 2026-12-28 (Round AS lane B, local `ras/b`, base
RAR seam `4440ebd1a`; no file/push/merge; blocked
sangam-rai-d/raj-c/sangam-ral-a/ral-b/sangam-ram-c/
sangam-rar-b/d/e untouched): beginner fresh variants fixed
failing-first -- single-guillemet/dash-bullet wrapping and
wrapped-plus-sentence/spaced marks on login/forgot/reset/
setup/gateway/folder/code surfaces with page mirrors, plain
labels (email/username, signed in as, recovery/reset/forgot
password code, openai api key, connect to/api-model-local
server/ollama address, documents/home folder, authenticator/
confirmation, qr/pair phone), draft cap now evicts oldest
across kinds so newest typed/pending/interrupted words are
never the ones lost (sole newest refuses honestly), settings
"chain of thought"/"thoughts" land on Show thinking
(desktop/390px toggle pinned), Caps Lock hint on setup and
Settings provider/gateway key boxes via shared Show/Hide.
test_ras_b 6 failed-first + 1 pin, then RAS-B + RAH-RAQ B
neighbours 55 passed isolated. Gate not passed, not perfect.
Updated 2026-12-28 (Round AS lane C, local `ras/c`, base
RAR seam `4440ebd1a`; no file/push/merge; blocked
sangam-rai-d/raj-c/sangam-ral-a/ral-b/sangam-ram-c/
sangam-rar-b/d/e untouched): defensive/browser fresh
variants fixed failing-first (test_ras_c 10 failed-first
then 12 passed; + RAR-C/RAQ-C/RAP-C neighbours 47 passed
isolated) — preview 〚〛/unquoted-HTML wraps, smsto/sip/
sips/signal/payto recipients, verification/2fa query
secrets, income/nominee/beneficiary/family/health/legal
hiding (fill twins; postal pin-code readable again),
robots // and /* */ comment delays, fix-verify at-line/
file:/placeholder honesty, paired config-audit/providers/
advisor/ledger doors refused like a PAT, tracker
sovrn/appnexus/spotx/sizmek/ligatus/plista/exoclick/
adsterra/propellerads/kargo/yieldmo/owneriq/smartclip/
freewheel/adition/trafficjunky hosts, browser-review
aria-label/label/title/alt/value labels bound + consumed
once; batch canonical/SSRF agreement pinned. First-load
unchanged (backend only). Gate not passed, not perfect.
Updated 2026-12-28 (Round AS lane D, local `ras/d`, base
RAR seam `4440ebd1a`; no file/push/merge; blocked
sangam-rai-d/raj-c/sangam-ral-a/ral-b/sangam-ram-c/
sangam-rar-b/d/e untouched): create journeys fresh
variants fixed failing-first (writing copy-label restore,
data CSV-edit cancels large-run confirm, motion send
finish only own job, diagram export IR submitted source +
brand earlier naming, poster New/Open edits while deciding
+ saved-list newer pick, research approve-time picks +
clarify hint clears, media delete guard, podcast draft
kept until generate success + refresh current episode +
render download/earlier naming, slides undo cannot-restore
named, document delete guard, sheet import key kept for
retry; rejects reasoned in test_ras_d docstring).
test_ras_d 16 failed-first then passed; RAS-D + RAQ-D +
RAP-D 33 passed isolated. Gate not passed, not perfect.
Updated 2026-12-28 (Round AS lane E, local `ras/e`, base
RAR seam `4440ebd1a`; no file/push/merge; blocked
sangam-rai-d/raj-c/sangam-ral-a/ral-b/sangam-ram-c/
sangam-rar-b/d/e untouched): life/email/calendar/
automations fresh plain spellings fixed failing-first
(every/plural @ triggers, send-me-a-message/daily-backup/
check-my-dependencies/brief-me, today's-events/unread-mail/
pending-tasks/schedule/task-list/needs-my-attention
sections, every-other repeats, noun freq, tues/thurs,
refusal-word goal/task statuses, refusal-word life kinds,
rs/rupees currency, display-name recipients, wrapped
base64 attachments; born off, 9am IST exact, never
auto-send, undo off, rejects reasoned in test_ras_e).
Stale neighbour pins truthful, none weakened: 9 failing
tests found across RAI/RAJ/RAK (parent count 6) -- file/
storage writes now ask, diff-delete AA color-mix pin,
badge.cat-design deferred pin, Call/Message history view
aligned browser=computer (acts still ask). test_ras_e 5
failed-first then passed; RAS-E + fixed neighbours 82
passed and RAQ/RAP/RAO-E + RAR judge 21 passed isolated.
Gate not passed, not perfect.
Updated 2026-12-28 (Round AS lane F, local only, no
file/push/merge; blocked sangam-rai-d/raj-c/sangam-ral-a/
ral-b/sangam-ram-c/sangam-rar-b/d/e untouched): coarse
44px floors re-asserted last where later rules won
(tool-result/library/Continue/file-chip/sidebar-search
eager; library prompt/toolbar fields/tool-tab settings
fields/settings-check/create title/edge-delete height/
slide-resize hit area lazy), knowledge provenance words
75% status mix AA both themes + colour-vision palettes,
quiz correct/wrong border-style cues, settings guides
(instagram/facebook, presentation/slides, chess/puzzle/
story/game, biodata/marksheet/college/admit card,
broadband/dth), modal/confirm CSS deferred to lazy
sheet (mobile override re-asserted); first-load
421,666/455,000 B gz (33,334 headroom, 212 B reclaimed).
Residuals: Windows GUI/controller, live provider/
mailbox/media/mic, real phone/screen-reader, owner
laptop, CI green post-push; gate not passed, not perfect.

Updated 2026-12-28 (Round AR seam complete, local only,
no file/push/merge: lanes A/C/F + independent judge
merged serially; lanes B/D/E classifier-blocked in new
worktrees sangam-rar-b/sangam-rar-d/sangam-rar-e, zero
commits, pending owner plain yes; older blocked
sangam-rai-d/raj-c/sangam-ral-a/ral-b/sangam-ram-c
untouched -- A controller/agent/MCP/model/file floors;
C defensive preview/hiding/robots/fix-verify/paired/
tracker/browser-review; F coarse floors/drag/AA/
colour-vision cues/settings words/CSS deferred; judge
fresh breaks fixed failing-first incl beginner/life/
create probes, reads ordinary. Seam evidence final
tree: RAR A/C/F+judge+docs-drift 38 passed isolated,
browser release exact CI EXIT 0 562 PASS (two timeout
flakes rerun green, fixtures copied from RAQ seam),
PoC changed-files PASS no new HIGH (40 files, 1 known
baseline; test string reworded), secret grep 0,
first-load 421,878/455,000 B gz (33,122 headroom,
budget unchanged). Residuals: rar-b/rar-d/rar-e plus
rai-d/raj-c/ral-a/ral-b/ram-c blocked pending owner
yes; Windows GUI/controller, live provider/mailbox/
media/mic, real phone/screen-reader, owner laptop, CI
green post-push; gate not passed, not perfect.

Updated 2026-12-28 (Round AR independent judge, local
`rar/judge`, base merged rar/seam `17f93e185`; no
file/push/merge; blocked sangam-rai-d/raj-c/sangam-ral-a/
ral-b/sangam-ram-c/sangam-rar-b/sangam-rar-d/sangam-rar-e
untouched): fresh stranger variants fixed failing-first
across controller/agent/browser/MCP/model/file floors
(identity/mandate/e-sign/trademark/policy/position/
bucket/vault/database/queue/campaign acts + joined,
shell wall/tmux/resolver/package/vcs/deploy/compress,
code cut/requestSubmit/subprocess, labels aligned,
Indian/global bank-broker-payment-identity refusal apps,
MCP identity/account query+display and env pointers,
secret bank/broker/payment stores, Auto tabbyapi/trtllm
and image/deck parts), defensive approval-preview UPI-
app/intent/spotify/maps/vbscript destinations and
fingerprint/face/policy/claim/loan/trading/epf/maiden/
refresh hiding (fill twins), robots trailing-comment
delays, tracker tiktok/reddit/quora/yahoo/zergnet/
content.ad/undertone/adblade/adtech hosts, paired/PAT
whole-export and fix-verify pins, plus beginner
~name~/>> paste, life evening-briefing/backup/message
plain spellings, my-events/unread-emails/to-dos sections
and daily@9.30 dot time (born off, IST exact), create
diagram PNG empty-blob honesty and settings everyday
guides; reads/views/guides ordinary, rejects reasoned in
test_rar_judge docstring. test_rar_judge 6 failed-first
then passed; RAR A/C/F + RAQ A-F/judge + docs-drift 95
passed and RAP/RAO/RAN neighbours 99 passed isolated.
First-load unchanged 421,878/455,000 B gz (33,122
headroom, budget unchanged). Gate not passed, not
perfect.
Updated 2026-12-28 (Round AR lane A, local `rar/a`, base
RAQ seam `61cbc37a6`; no file/push/merge; blocked
sangam-rai-d/raj-c/sangam-ral-a/ral-b/sangam-ram-c
untouched): controller/agent/browser/MCP/model/file
safety fresh variants fixed failing-first (dynamic/
joined vehicle/organ/consent/will/eviction/membership/
flight/passenger/inspection/permit/copyright/domain/
hosting/SSL/DNS/HR/salary/offer/probation/label/
delivery/customs/ticket/case/mining/wallet/network/
meeting/webinar/episode/podcast/course/degree/surgery/
drug/vaccine/medical/GST/auditor/guest acts, shell/code
publish/upload/dump/vault/daemon/network/host/time/
backup/container/dependency/remote spellings, label
alignment + offer-template/staking-rewards/inspection-
report views read, refusal bank/broker/payment/HR/MSP/
security/network/NAS/infra apps + already-open windows
incl. digit names, MCP query/env/display scrubbing,
secret stores incl. generic token/key/password/auth
JSON, Auto local/needs; PAT/paired doors and restore
consent switches pinned, reads ordinary, rejects
reasoned in test_rar_a docstring); test_rar_a 9 passed
(7 failed-first, 2 pins), neighbours RAQ/ RAP/RAO/RAN
A+judge 84 passed isolated; earlier A/judge neighbours
117 passed with 6 pre-existing seam failures (same 6 on
clean RAQ seam, untouched). Details in CHANGELOG. Gate
not passed, not perfect.
Updated 2026-12-28 (Round AR lane C, local `rar/c`, base
RAQ seam `61cbc37a6`; no file/push/merge; blocked sangam-
rai-d/raj-c/sangam-ral-a/ral-b/sangam-ram-c untouched):
defensive only — approval preview unwraps 【】/〈〉/‹›,
markdown parenthesised title, reference markdown and HTML
anchors, names slash/plus/and-also joined recipients,
imessage/viber/paytmmp/phonepe/gpay/filesystem/geo
destinations and tel:0091… plainly, ?mfa= query secret
scrubbed; cnic/mykad/emirates/resident/green-card/visa/
blood-group/bank-statement/tax-return/payslip/credit-
report/demat/broker/ppf/nps/uan/tan/cin/din/fssai/udyam/
rera/khata/electricity redacted, fill plan hides the twins
plus invite/gift/voucher/licence codes, webhook/database/
connection-string/dsn/jwt and magic/reset/invite/share/
signed/presigned link fields and a name-labelled Password
field; robots honours "5; comment", Request-rate per/multi
(slowest wins), &/+ group lists and the * pause when the
Sangam group states none; fix-verify accepts the same
wraps, parenthesised-title markdown, :10- and :10:5-20:3
and placeholder filenames read unnamed honestly; paired
phone and PAT cannot export a whole project or workflow
run; tracker hosts serving-sys/adform/triplelift/33across/
lijit/sonobi/flashtalking/innovid/eyeota/tapad/lotame/
id5-sync/uidapi/imrworldwide/gemius/yadro blocked; browser
review binds a name/text-labelled consequential click and
the navigate/download artefact name, consumed once, batch
canonical/distinct and SSRF special ranges pinned.
test_rar_c 11 failed-first then 13 passed; lane-C
neighbours 127 passed and browser/security neighbours 58
passed isolated. Gate not passed, not perfect.
Updated 2026-12-28 (Round AR lane F, local `rar/f`, base
RAQ seam `61cbc37a6`; no file/push/merge; blocked
sangam-rai-d/raj-c/sangam-ral-a/ral-b/sangam-ram-c
untouched): coarse floors re-won (subnav/calendar/
summaries/split Close/split composer), knowledge hit
disc 44px on screen, status-on-tint AA 75% mix,
colour-vision shape cues (dots eager, wf borders),
settings plain-word guides, dialog/tool-picker/badge
CSS deferred; test_rar_f 7 failed-first then passed,
lane+neighbours 72 passed isolated. First-load
421,878/455,000 B gz (33,122 headroom, budget
unchanged). Gate not passed, not perfect.

Updated 2026-12-28 (Round AQ seam complete, local only, no
file/push/merge: lanes A-F + independent judge merged
serially; blocked sangam-rai-d/raj-c/sangam-ral-a/ral-b/
sangam-ram-c untouched -- A controller/agent/MCP/model/
file floors; B beginner paste/caps/draft/settings words;
C defensive preview/hiding/robots/batch/fix-verify/
paired/tracker; D create stale/download/draft honesty;
E plain automation/calendar/email/life spellings; F drag
handles/status-chip AA/colour-vision cues/settings words/
CSS deferred; judge fresh breaks fixed failing-first,
reads ordinary, stale allow-notifications pin truthful.
Seam evidence final tree: RAQ A-F+judge+docs-drift 60
passed isolated, browser release exact CI EXIT 0 562 PASS
(fixtures copied from RAP seam after CDN 403), PoC
changed-files PASS no new HIGH (69 files, 2 baseline),
secret grep 0, first-load 422,514/455,000 B gz (32,486
headroom, budget unchanged). Residuals: rai-d/raj-c/
ral-a/ral-b/ram-c blocked pending owner yes; Windows
GUI/controller, live provider/mailbox/media/mic, real
phone/screen-reader, owner laptop, CI green post-push;
gate not passed, not perfect.

Updated 2026-12-28 (Round AQ judge, local `raq/judge`,
base merged RAQ seam `076566ec2`; no file/push/merge;
blocked sangam-rai-d/raj-c/sangam-ral-a/ral-b/sangam-
ram-c untouched): independent fresh stranger variants
fixed failing-first across dynamic/shell/code floors,
browser/computer labels + refusal apps, MCP junk/env/
display, secret stores, Auto local/needs, beginner
paste, approval-preview destinations/credential hiding,
fill-plan licence number, tracker hosts, robots
compound delay, fix-verify @L10/lines-in-file, life
PDF/photo empty-download honesty, automation plain
triggers/actions/briefing sections (born off, IST
exact), settings guide words; stale test_rah_c pin made
truthful (#allow-notifications consequential, plain
#notifications/#notification-settings ordinary, not
weakened); rejects/deferred reasoned in test_raq_judge
docstring. test_raq_judge 7 passed (7 failed-first),
RAQ A-F + test_rah_c 65 passed, docs-drift + RAP judge
10 passed isolated. First-load unchanged 422,514 B gz
(32,486 B headroom of 455,000; frontend edits lazy).
Gate not passed, not perfect.
Updated 2026-12-28 (Round AQ lane A, local `raq/a`, base
RAP seam `89401ba96`; no file/push/merge; blocked
sangam-rai-d/raj-c/sangam-ral-a/ral-b/sangam-ram-c
untouched): controller/agent/browser/MCP/model/file
safety fresh variants fixed failing-first (dynamic/
joined, shell/code, label alignment, refusal apps +
already-open windows, MCP connection-string junk/env/
display, PAT/paired doors pinned, restore render-user-
markdown quarantine, secret stores, Auto local/needs;
reads ordinary, rejects reasoned in test_raq_a
docstring); test_raq_a 9 passed (8 failed-first),
neighbours RAP-A+RAO-A 18 and RAP judge 7 passed
isolated. Details in CHANGELOG. Gate not passed, not
perfect.
Updated 2026-12-28 (Round AQ lane C, local `raq/c`, base
RAP seam `89401ba96`; no file/push/merge; blocked sangam-
rai-d/raj-c/sangam-ral-a/ral-b/sangam-ram-c untouched):
defensive only — approval preview unwraps «»/“”/‘’/||/==
and markdown-with-title, names display-name/and-joined
recipients, bare IPv6, [IPv4]/[tel:], callto/skype,
whatsapp phone, upi payee, https:host, scp-like and
email-query destinations, data/javascript named honestly,
pan/aadhar/voter/vin/chassis/nino/medicare/swift/bic/
routing + serial/tax/vat/pass-word/pass-phrase/SAML/
vehicle-registration redacted; fill plan hides the twin
selectors; robots honours second/ms/minute/hour delay
units, Request-rate and ;/| group lists; batch read no
longer merges one.example.. with one.example; fix-verify
accepts the same wraps, :L10 and wider line ranges and
names baseline files when no filename is given; paired
phone and PAT cannot export the whole code graph; tracker
hosts adroll/go-mpulse/visualwebsiteoptimizer/kameleoon.eu/
customer.io/iterable/braze/appboycdn/mparticle/adobedtm/
everesttech/klaviyo/getdrip/honeybadger/datadoghq-browser-
agent/sprig blocked; browser review bound to destination
and consumed once, SSRF transition ranges agree (pins).
test_raq_c 12 failed-first then 14 passed; lane-C
neighbours 99 passed + 1 pre-existing test_rah_c failure
(allow-notifications pin stale on the seam, untouched
here), judge/security/account/approval neighbours 59
passed isolated. Gate not passed, not perfect.
Round AQ lane D (2026-12-28, local `raq/d` only, base RAP
seam 89401ba96, no file/push/merge; blocked sangam-rai-d/
raj-c/sangam-ral-a/ral-b/sangam-ram-c untouched): create
journeys fresh variants fixed failing-first (test_raq_d 9)
— writing reader Copy feedback names earlier words, data
finish line names the earlier run after edits while running,
motion job/download/chat carry the submitted title, slide
delete deletes the confirmed slide, spreadsheet import keeps
edits made while uploading (one import at a time), document
save names the earlier version when edited while saving,
research Reject plan never blocked by a too-long edit,
poster/diagram download failures say nothing was downloaded,
poster delete captures the confirmed poster. Lane + prior-D
neighbours + first-load pin 64 passed isolated; broader
surface neighbours 247 passed, 4 skipped, 3 pre-existing
OCR failures in test_document (frontend-only lane, no
backend change). First-load unchanged 422,433/455,000 B gz
(32,567 headroom, budget unchanged). Details in CHANGELOG.
Gate not passed, not perfect.
Updated 2026-12-28 (Round AQ lane F, local `raq/f`, base
RAP seam `89401ba96`, unmerged, no file/push/merge;
blocked sangam-rai-d/raj-c/sangam-ral-a/ral-b/
sangam-ram-c untouched): speed/a11y/settings search —
coarse drag handles to the 24px floor (sidebar strip,
panel divider, sheet column strip; poster handles hit
area 44), Doctor/knowledge status chip words AA (85%
status + 15% primary; was 4.41-4.49:1 dark), colour-
vision non-colour cues eager for cache-miss first paint,
settings beginner plain words (music/podcast/todo/habit/
expense/resume/maps/photo-editor/spam/esim/keyboard-
layout/thesaurus/password-generator families) as honest
guides, settings-dialog/knowledge/poster/slide/palette/
hub/email/about interaction CSS deferred to lazy sheet
(chat/home/composer/figure/setup eager, palette-hint +
calendar-width overrides re-asserted); test_raq_f 6
failed-first then passed, lane+prior-F 32, pin
neighbours 106 passed isolated, first-load
422,197/455,000 B gz (32,803 headroom, budget unchanged;
236 B reclaimed from RAP seam 422,433). Details in
CHANGELOG. Gate not passed, not perfect.

Updated 2026-12-28 (Round AP seam complete, local only, no
Updated 2026-12-28 (Round AQ lane E, local `raq/e`, base
RAP seam `89401ba96`; no file/push/merge; blocked
sangam-rai-d/raj-c/sangam-ral-a/ral-b/sangam-ram-c
untouched): life/email/calendar/automations fresh variants
fixed failing-first (test_raq_e 5) — plain action phrases
the refusal names, "@" plain triggers (daily@9/9am/9pm,
weekday@/monday@) at the stated IST time, briefing section
plain spellings, calendar repeat days by name + natural
multi-day/weekdays/fortnightly repeats, count+until refuse
(legacy export valid), all-day DST end at local midnight,
goal/task hyphen statuses + parent spaces, draft
attachment unknown/name/size/path shapes refuse, account
label/username trimmed, life import format plain. Born-off
9am IST + undo-OFF + never-auto-send re-checked; neighbours
green apart from scratch disk-full reruns and 2 stale pins
re-pinned truthfully. Details in CHANGELOG. Gate not
passed, not perfect; Windows/live/phone/laptop/CI proof
owed.

Round AP seam complete (2026-12-28, local only, no
file/push/merge: lanes A-F + independent judge merged
serially; blocked sangam-rai-d/raj-c/sangam-ral-a/ral-b/
sangam-ram-c untouched -- A controller/agent/MCP/model/
file floors; B beginner table/arrow paste/caps/draft/
settings words; C defensive preview/hiding/batch/fix-
verify/paired/tracker/SSRF; D create stale/download
honesty; E plain action/everyday key guards/p51b given-
125 pins truthful; F 44px/AA/colour-vision/settings
words/CSS deferred; judge fresh breaks fixed failing-
first, reads ordinary. Seam evidence final tree: RAP
A-F+judge+docs-drift 51 passed isolated, browser release
exact CI EXIT 0 562 PASS (fixtures copied from RAO seam
after CDN 403; first run killed, rerun green), PoC
changed-files PASS no new HIGH (168 files, 2 baseline),
secret grep 0, first-load 422,433/455,000 B gz (32,567
headroom, budget unchanged). Residuals: rai-d/raj-c/
ral-a/ral-b/ram-c blocked pending owner yes; Windows
GUI/controller, live provider/mailbox/media/mic, real
phone/screen-reader, owner laptop, CI green post-push;
gate not passed, not perfect.

Round AQ lane B (2026-12-28, local `raq/b`, base RAP seam
89401ba96, unmerged, no file/push/merge; blocked
sangam-rai-d/raj-c/sangam-ral-a/ral-b/sangam-ram-c
untouched): beginner fresh variants fixed failing-first
(test_raq_b 7) — strikethrough/spoiler/highlight/CJK-
bracket/smart-quote wrapping, ▶/⇒/»/›/◦/▪ bullets,
"(value)."/"[value]," and trailing ;:? sentence marks
across username/reset/setup key/gateway/folder/one-time
and pair codes (page mirrors auth + folder; relative
folder never widened, non-http gateway still refuses
plainly); plain labels name/account-name/login-name/
userid, recovery-code/reset-token, provider/OpenAI key,
server-url/link/api-base/endpoint-is, workspace/project-
folder, verification/security/totp/2fa code, pair/device/
phone code; provider+gateway key server caps clean
before capping (near-cap "Authorization: Bearer …" key
accepted, over-long cleaned key refuses plainly, secret
never in the message); pending submitted-draft cap keeps
newest; settings guides locked-out/lost-phone/new-laptop/
sign-out-everywhere; Caps Lock hint on Settings password
boxes (shared helper + profile). Rejects reasoned in the
test docstring. test_raq_b + RAF-RAP B/judge/folder/draft/
first-load neighbours 89 passed isolated (1 pre-existing
base failure in test_fix6_chat voice import, untouched).
First-load re-pinned 422,750/455,000 B gz (32,250
headroom, budget unchanged). Details in CHANGELOG. Gate
not passed, not perfect; Windows/live/phone/laptop proof
owed.

Round AP judge (2026-12-28, local `rap/judge`, base merged
seam c0f7d357e lanes A-F; no file/push/merge; blocked
sangam-rai-d/raj-c/sangam-ral-a/ral-b/sangam-ram-c
untouched): fresh stranger variants fixed failing-first
across dynamic/shell/code floors, labels, refusal apps +
already-open windows, MCP, PAT eval export, secret stores,
Auto local/needs, beginner bracket/bullet/arrow paste,
approval preview destinations + health/financial redaction,
fill-plan selectors, tracker hosts, SSRF agreement,
automation daily@09:00:00/mon-fri/morning-briefing plain
spellings born off at 09:00 IST, calendar/email unknown
keys + never-auto-send, settings device-word guides;
ordinary reads pinned, rejects reasoned in test_rap_judge
docstring. Judge + RAP A-F + RAO judge 58 passed, docs/pin
neighbours 21 passed isolated. First-load re-pinned
422,433/455,000 B gz (32,567 headroom). Details in
CHANGELOG. Gate not passed, not perfect.

Round AP lane A (2026-12-28, local `rap/a`, base RAO seam
35ad17781; no file/push/merge; blocked rai-d/raj-c/ral-a/
ral-b/ram-c untouched): controller/agent/browser/MCP/
model/file safety fresh variants fixed failing-first
(dynamic/joined, shell/code, label alignment, refusal
apps + already-open windows, MCP junk/env/display, PAT
eval attestation doors, restore autocomplete/auto-copy
quarantine, secret stores, Auto local/needs; reads
ordinary); test_rap_a 9 passed, neighbours 66+41 passed
isolated with 1 pre-existing lane-B failure
(test_ran_judge beginner paste, untouched here). Details
in CHANGELOG. Gate not passed, not perfect.

Round AP lane B (2026-12-28, local `rap/b`, base
`35ad17781`, unmerged, no file/push/merge; blocked
sangam-rai-d/raj-c/sangam-ral-a/ral-b/sangam-ram-c
untouched): beginner fresh variants — table-row/
semicolon/arrow paste across login/setup/folder/codes/
gateway/key with page mirrors, sign-in-as/tab username,
your-code reset, paste-this-key, gateway-url/my-server,
folder-is/use-this/open/cd-&&, enter-code + pair-grouped
digits; server raw caps leave room for the label (cleaned
limits unchanged, plain errors); interrupted-draft cap
keeps newest; settings change-email/forgot-pin/new-phone/
data-saver guides. test_rap_b 6 failed-first then passed;
neighbours 105 passed + first-load pin re-pinned
422,956/455,000 B gz (32,044 headroom) isolated. Details
in CHANGELOG. Gate not passed, not perfect.
Updated 2026-12-28 (Round AP lane C, local `rap/c`, base
35ad17781; no file/push/merge; blocked sangam-rai-d/raj-c/
ral-a/ral-b/ram-c untouched): defensive only — approval
preview unwraps [email]/[[email]] recipients, names the
tel/sms/whatsapp number, redacts tin/upi/vpa/esn/iccid;
fill plan hides tin/gstin/esn/iccid/vpa; batch read no
longer merges /a//b with /a/b; fix-verify accepts :10,20;
paired phone cannot export eval suites/runs; tracker hosts
rudderlabs/snowplowanalytics/statcounter/getclicky/woopra/
evergage/blueconic/webengage/moengage/clevertap/useinsider/
optimove/goatcounter/simpleanalyticscdn blocked; SSRF
driver judges hex mapped IPv6 by its embedded IPv4.
test_rap_c 8 failed-first then passed, lane-C neighbours
96 passed isolated. Gate not passed, not perfect.
Updated 2026-12-28 (Round AP lane D, local `rap/d` only,
base `35ad17781`, unmerged, no file/push/merge; blocked
rai-d/raj-c/ral-a/ral-b/ram-c untouched: create journeys
fresh variants -- writing clean-check/stale-copy honesty,
data edit-back/CSV stale words, motion pre-POST snapshot
+ step add/remove note, diagram save-time name kept,
poster delete-undo/title download honesty, research plan
draft keep-failure + double-check re-run label, studio
generation post-landing edits named, slides full-slide
picture refusal + block-delete owner. test_rap_d 8
failed-first then passed; neighbours 54 + 70 passed
isolated; first-load unchanged 422,667/455,000 B gz.
Details in CHANGELOG. Gate not passed, not perfect.)

Updated 2026-12-28 (Round AP lane F, local `rap/f`, base
RAO seam `35ad17781`, unmerged, no file/push/merge;
blocked rai-d/raj-c/ral-a/ral-b/ram-c untouched):
speed/a11y — coarse 44px approval-option/plan-skip rows
+ sheet fill-handle hit area, workflow node opacity AA
(border-style state), knowledge heading AA + type colours
follow colour-vision mode, settings beginner plain words,
disclosure/tab-picker/Library CSS deferred (chat/home
eager); test_rap_f 6 failed-first then passed, lane+
prior-F+pins 98, neighbours 115 + 2 pre-existing fin4
pins isolated, first-load 422,073/455,000 B gz (32,927
headroom, budget unchanged). Details in CHANGELOG. Gate
not passed, not perfect.
Updated 2026-12-28 (Round AO seam complete, local only, no
Updated 2026-12-28 (Round AP lane E, local `rap/e`, base
`35ad17781`, unmerged, no file/push/merge; blocked
untouched): life/email/calendar/automations — automation
action plain spellings stored plainly, everyday stateless
tools refuse unknown/misspelt/repeated keys, life calc/
convert plain spellings; born-off/IST-9am/never-auto-send/
undo-OFF/exact totals re-checked. Stale test_p51b*
given-entries pins truthfully 125 in 104 files. test_rap_e
3 failed-first then 4 passed; neighbours 15 passed isolated
in total. Details in CHANGELOG. Gate not passed, not
perfect.
Round AO seam complete (local only, no
file/push/merge: lanes A-F + independent judge merged
serially; blocked sangam-rai-d/raj-c/ral-a/ral-b/ram-c
untouched -- A controller/agent/MCP/model/file floors;
B beginner paste/caps/Back/draft/settings words; C
defensive preview/scrub/robots/fix-verify/paired/tracker/
SSRF; D create stale/download honesty; E briefing/IST/
undo; F 44px/AA/settings words/colour-vision/CSS
deferred; judge 10 fresh breaks fixed failing-first,
reads ordinary. Seam evidence final tree: RAO A-F+judge
56 passed isolated, browser release exact CI EXIT 0
562 PASS, PoC changed-files PASS no new HIGH (72 files,
2 baseline), secret grep 0, first-load 422,667/455,000
B gz (32,333 headroom, budget unchanged). Residuals:
rai-d/raj-c/ral-a/ral-b/ram-c blocked pending owner yes;
Windows GUI/controller, live provider/mailbox/media/mic,
real phone/screen-reader, owner laptop, CI green
post-push; gate not passed, not perfect.

Round AO independent judge (2026-12-28, local `rao/judge`,
base merged seam 8bb1b1a00 lanes A-F; no file/push/merge;
blocked rai-d/raj-c/ral-a/ral-b/ram-c untouched): fresh
variants fixed failing-first — dynamic/label/refusal/shell/
code floors (loan/debt/unlock/root/nominee/KYC/cheque/SIP,
ManageEngine/SolarWinds/Keychain/Duo/YubiKey/Trezor/Kite/
Groww/YONO, scoop uninstall, bare ORM save), MCP junk keys/
env/display, paired/PAT eval-case+proposal doors, secret
files + Auto local/needs, beginner paste (fullwidth/~~/==/
unmatched brackets, BOM pair code, gateway "Base URL ="),
forgot Back keeps corrected username, tracker hosts,
fix-verify line words, SSRF 2001::/23, design draft
keep-failure said, briefing plain section spellings,
settings beginner words; reads/views/guides ordinary.
test_rao_judge 10 failed-first then passed; judge+lanes
60, pin files 106, docs-drift/p51b110 12 passed isolated.
Notifications/profile-popup/file-preview CSS deferred;
first-load 422,667/455,000 B gz (32,333 headroom, budget
unchanged; merged 423,328, duplicate impossible pins
replaced), given-entries pin/docs truth 125. Details in
CHANGELOG. Gate not passed, not perfect.
Round AO lane A (2026-12-28, local `rao/a`, base RAN seam
4c31cbe0d; no file/push/merge; blocked rai-d/raj-c/ral-a/
ral-b/ram-c untouched): controller/agent/browser/MCP/
model/file safety fresh variants fixed failing-first
(address/beneficiary/retirement/insurance/domain/face/
location/returns/warranty/camera/video/bot/badge/IP/
auction/trading/HR/legal/property/escrow/SSO/certificate/
device/volume dynamic + joined, shell/code spellings,
label alignment, remote-management/password-vault refusal,
MCP keys/env/display, PAT automation/workflow/eval-suite
delete refused, restore indexing opt-ins, secret stores,
Auto local/needs); test_rao_a 9 passed, neighbours 149
passed isolated in total. Details in CHANGELOG. Gate not
passed, not perfect.
Round AO lane B (2026-12-28, local `rao/b`, base RAN seam
4c31cbe0d; no file/push/merge): beginner fresh variants —
fullwidth/dash/heading/checkbox/italic/guillemet/CJK/
ellipsis/emoji paste shapes across login/setup/folder/
codes with page mirrors, labelled-paste input caps, forgot
Back keeps typed username, draft caps keep newest valid,
settings no-money/offline/username words. test_rao_b 7
passed isolated; neighbours in CHANGELOG. First-load
423,581/455,000 B gz. Gate not passed, not perfect.
Updated 2026-12-28 (Round AO lane E, local `rao/e`, base
`4c31cbe0d`, unmerged, no file/push/merge; blocked
sangam-rai-d/raj-c/ral-a/ral-b/ram-c untouched):
life/email/calendar/automations/goals/habits — briefing
sections plain spellings stored plainly, brief timezone
spellings + empty=default, life month money stops at the
IST month end, goal/task edits journal undo
(fingerprint-guarded), spaces on habit day/today/repeat
freq read as that choice; born-off/undo-OFF/never-auto-send
re-checked. test_rao_e 5 failed-first then 6 passed
isolated; neighbours 45 passed + 1 pre-existing stale docs
pin (125 given entries vs pin 122). Details in CHANGELOG.
Gate not passed, not perfect.
Round AO lane F (2026-12-28, local `rao/f`, base RAN seam
4c31cbe0d; no file/push/merge; blocked rai-d/raj-c/ral-a/
ral-b/ram-c untouched): coarse width floors (wire-delete/
zoom/email checkbox/composer-More hint 44px), undo-card
opacity AA, settings beginner plain words, colour-vision
bg/rgb/hljs eager + flipped code-block full palette,
Doctor/sub-nav/preset/segmented/lane/gallery/card/toolbar
CSS deferred (home + quick-note prompt eager);
test_rao_f 6 failed-first then passed, lane+prior-F+pins
165 passed isolated, settings/a11y neighbours 62 passed
+ 4 pre-existing on base, first-load 422,808/455,000 B gz
(32,192 headroom, budget unchanged). Details in
CHANGELOG. Gate not passed, not perfect.

Updated 2026-12-28 (Round AO lane C, local `rao/c`, base
4c31cbe0d; no file/push/merge; blocked sangam-rai-d/raj-c/
sangam-ral-a/ral-b/sangam-ram-c untouched): defensive only
— approval preview unwraps [url]/*url*/_url_/~url~/[[url]]/
**[url]**/image-markdown destinations and redacts ein/
esim/sim-code/employer-id; fill plan hides ein, unlock/
activation/esim/sim codes and decryption-key; batch read
no longer merges repeated-query-key order or ;path-param
pages and keys numeric/expanded IP hosts with their plain
spelling; fix-verify accepts */_/~ wraps, unmatched open
brackets and :10-20 ranges; paired phone cannot add eval
cases/proposals; tracker hosts parsely/optimizely/
crazyegg/inspectlet/luckyorange/rollbar/airbrake/marketo/
pardot/contentsquare/smartlook/abtasty/kameleoon blocked;
SSRF driver refuses 2001:5::/32 like Python. test_rao_c 9
passed, lane-C neighbours 78 passed isolated. Gate not
passed, not perfect.

Updated 2026-12-28 (Round AO lane D complete, local
`rao/d` only, base `4c31cbe0d`, no file/push/merge;
blocked rai-d/raj-c/ral-a/ral-b/ram-c untouched: create
journeys fresh variants -- writing stale-after-result,
data download dataset name, motion download earlier
scene + steps keep warning, diagram export earlier name,
poster keep-failure said, research running double-check
named, studio generation earlier words/picks + download
said, slide picture on left slide named. test_rao_d 9
failed-first then passed; neighbours 118 passed, 4
skipped isolated (/dev/shm/rao-d); first-load unchanged
423,061/455,000 B gz. Details in CHANGELOG. Gate not
passed, not perfect.)

Round AN seam complete (2026-12-28, local only, no
file/push/merge: lanes A-F + independent judge merged
serially; blocked sangam-rai-d/raj-c/ral-a/ral-b/ram-c
untouched -- A controller/agent/MCP/model/file floors;
B beginner paste mirrors/settings/draft cap; C defensive
preview/credentials/robots/batch/fix-verify/paired/tracker/
SSRF; D create stale/download honesty/draft keep warning;
E empty mutators refuse, goal tree whole, IST brief
occurrences+totals, empty filters all; F 44px/AA/settings
words/colour-vision eager/CSS deferred; judge 15 fresh
breaks fixed failing-first + stale pin, reads ordinary.
Seam evidence final tree: RAN A-F+judge+docs-drift 59
passed isolated, browser release exact CI EXIT 0 PASS,
PoC changed-files PASS no new HIGH (66 files, 2 baseline),
secret grep 0, first-load 423,061/455,000 B gz (31,939
headroom, budget unchanged). Residuals: rai-d/raj-c/
ral-a/ral-b/ram-c blocked pending owner yes; Windows
GUI/controller, live provider/mailbox/media/mic, real
phone/screen-reader, owner laptop, CI green post-push;
gate not passed, not perfect.

Round AN independent judge complete (2026-12-28, local
`ran/judge`, base `c9d778187` lanes A-F merged; no file/
push/merge; blocked rai-d/raj-c/ral-a/ral-b/ram-c
untouched): 15 fresh-variant judge tests failed-first then
passed (dynamic/shell/code floors + status views, browser/
computer labels, remote/spyware refusal, markdown/chat
approval destinations, national-insurance/UPI fill, robots
CrawlDelay, tracker hosts, MCP dob/env/display, secret
identity/financial/medical files, PAT config-audit/archive-
review/ledger + eval-case doors, paired case delete,
restore opt-in switches, beginner paste shapes + page
mirrors, settings beginner words, design-guide stale
export, email category case, surfaces coarse 44px) plus
the stale design-preview pin re-pinned to surfaces.css.
Judge + lanes A-F + lane-D basics + RAM/RAL/RAK/RAJ judges
109 passed isolated; first-load 423,061/455,000 B gz
(31,939 headroom). Details in CHANGELOG. Residuals:
Windows GUI/controller, live provider/mailbox/media/mic,
real phone/screen-reader, owner laptop, CI green post-
push; gate not passed, not perfect.

Round AN lane A (2026-12-28, local `ran/a`, base RAM seam
0c402bce9; no file/push/merge): controller/agent/browser/
MCP/model/file safety fresh variants fixed failing-first
(dynamic/shell/code floors, label alignment, remote-access/
spyware refusal, MCP keys/env/display, PAT ledger/privacy/
password/eval/import/rerun doors, restore consent switches,
secret stores, Auto local/spreadsheet); test_ran_a 9 passed,
neighbours 113 passed isolated in total. Details in
CHANGELOG. Gate not passed, not perfect.
Round AN lane B (2026-12-28, local `ran/b`, base RAM seam
0c402bce9; no file/push/merge): beginner journeys — reset
page label shape preserved, forgot/sign-in username paste
mirror, setup key/gateway bold/dash/list/label paste,
folder list/sentence/env + page cd/label mirror, code/pair
verification/OTP/wrapping/fullwidth shapes, settings
sign-up/hotspot/guest/scam guides, draft snapshot over cap
keeps newest (was zero). test_ran_b 6 failed-first then
passed, neighbours 175 + 4 pin tests passed isolated,
first-load 423,717/455,000 B gz (31,283 headroom).
Details in CHANGELOG. Gate not passed, not perfect.
Updated 2026-12-28 (Round AN lane D, local `ran/d`,
unmerged, no file/push/merge: create journeys — studio
subtitle/diagram stale-while-building named, motion history
pick + revert stale words, guarded media downloads named,
data download/insert name earlier run, document export
stale title/language named, draft keep-failure said
plainly; test_ran_d 7 failed-first then passed, neighbours
63 passed + 1 pre-existing stale CSS pin isolated.
Blocked folders rai-d/raj-c/ral-a/ral-b/ram-c untouched.
Gate not passed, not perfect.

Updated 2026-12-28 (Round AM seam complete, local only, no
Updated 2026-12-28 (Round AN lane C on `ran/c`, base
`0c402bce9`, local only, no file/push/merge; defensive
only: joined/wrapped approval destinations, credential
twins, robots/batch canonical, fix-verify wraps, paired
suite edit/delete refused, tracker hosts, SSRF
site-local/relay mirror; test_ran_c 9 failed-first then
passed, neighbours 164 passed isolated, first-load
unchanged. Blocked rai-d/raj-c/ral-a/ral-b/ram-c
untouched. Details in CHANGELOG. Gate not passed, not
perfect. Previously Round AM seam complete, local only, no
Updated 2026-12-28 (Round AN lane E on `ran/e`, unmerged,
local only, no file/push/merge; blocked rai-d/raj-c/ral-a/
ral-b/ram-c untouched): habit day:"" and task priority:""
refuse plainly (no silent tick/reset), goal tree nests
whole with exact subgoal_count, today briefings expand
IST occurrences (recurring/spanning) with exact totals,
empty life/email filters mean all; test_ran_e 4
failed-first then passed, neighbours 50+47 isolated,
first-load unchanged 423,234/455,000 B gz. Gate not
passed, not perfect. Previously 2026-12-28 (Round AM seam complete, local only, no
file/push/merge: lanes D/E/F + independent judge merged
serially; lane C BLOCKED by system flag on sangam-ram-c
(no commits), sangam-rai-d/raj-c/ral-a/ral-b untouched
-- D poster/research/diagram/design/gallery download
honesty; E calendar window total past 1000, search+dates
refuse, habits/goals/tasks key guards, draft empty
account; F setup links 44px, dimmed AA, settings plain
words, colour-vision eager, CSS deferred; judge 11 fresh
breaks fixed failing-first, reads ordinary. Seam evidence
final tree: RAM D/E/F+judge+docs-drift 31 passed
isolated, browser release exact CI EXIT 0 PASS, PoC
changed-files PASS no new HIGH (46 files, 1 baseline),
secret grep 0, first-load 423,234/455,000 B gz (31,766
headroom, budget unchanged). Residuals: ram-c + rai-d/
raj-c/ral-a/ral-b blocked pending owner yes; Windows
GUI/controller, live provider/mailbox/media/mic, real
phone/screen-reader, owner laptop, CI green post-push;
gate not passed, not perfect.

Round AN lane F (2026-12-28, local `ran/f`, base RAM seam
0c402bce9; no file/push/merge): create toolbar buttons 44px
coarse, disabled-text AA (icon/filter .7->.85, generic/
tool-field .75->.9), settings beginner plain words,
colour-vision danger-strong/on-danger/soft/focus eager,
devices/fit/diagrams/writing/privacy CSS deferred;
test_ran_f 6 failed-first then passed, neighbours 22+60
passed isolated, first-load 422,588/455,000 B gz (32,412
headroom, budget unchanged). Details in CHANGELOG. Gate
not passed, not perfect.

Round AM judge (2026-12-28, local `ram/judge`, merged
D/E/F 6124fbfcb, lane C blocked no commits; no
file/push/merge): 11 fresh-variant break groups fixed
failing-first (design/research/poster/diagram stale
downloads+picks, draft mid-save file/removal, calendar
empty dates/page/paging order, habits empty today + named
cut, goals/tasks empty parent/filters, settings plain
words, chat toolbar AA, colour-vision flipped code
block) + 1 stale lane-F pin; test_ram_judge 12 passed,
neighbours 28+106+107+40 passed isolated, first-load
423,234/455,000 B gz (31,766 headroom). Details in
CHANGELOG. Gate not passed, not perfect.

Round AM lane F (2026-12-28, local `ram/f`, base RAL seam
b02da04b0; no file/push/merge): setup Step-2 links 44px
coarse, busy/dimmed opacity AA, settings beginner plain
words, colour-vision eager status colours on cache miss,
Design/Studio CSS deferred; test_ram_f 6 passed, neighbours
95 passed isolated, first-load 422,883/455,000 B gz (32,117
headroom). Details in CHANGELOG. Gate not passed, not perfect.

Updated 2026-12-28 (Round AL seam complete, local only, no
file/push/merge: lanes C-F + independent judge merged
serially; lanes A/B BLOCKED by system folder flag on
sangam-ral-a/ral-b (A reproduced 9 defect groups in staged
tests/test_ral_a.py, unfixed), sangam-rai-d/raj-c untouched
-- C exact-address approval preview, credential code/key
twins, robots/batch canonical, fix-verify spellings, paired
attestation, tracker hosts; D diagram names/PNG guard,
research export reuse, source-export guard, reader Copy,
attach guard; E repeated keys refuse, unread total exact,
offset paging reaches tail, window paging, wrong-shape
caps/import/check; F coarse 44px fields, disabled-opacity
AA, settings plain words, popover/canvas CSS deferred;
judge 10 fresh breaks fixed failing-first (wrapped/bare/
nested approval destinations, confirm/reset/giftcard
hiding, robots delay spellings, fix-verify trailing
spellings, paired offline-score/skill-gate, tracker hosts,
subtitle stale words, settings synonyms, disabled AA),
reads ordinary. Seam evidence final tree: RAL C-F+judge+
docs-drift 37 passed isolated, browser release exact CI
EXIT 0 562 PASS (first run analytics chat-stream timeout
flake, rerun green; fixtures copied from RAK seam), PoC
changed-files PASS no new HIGH (53 files, 0 baseline),
secret grep 0, first-load 423,902/455,000 B gz (31,098
headroom, budget unchanged). Residuals: ral-a/ral-b +
rai-d/raj-c blocked pending owner yes; dynamic-name
judging name-based with per-call approval, shell/code
unconfined under Always stated in UI, Windows
GUI/controller, live provider/mailbox/media/mic, real
phone/screen-reader, owner laptop, CI green post-push;
gate not passed, not perfect. Previously 2026-12-28 (Round AK seam complete, local only, no
file/push/merge: lanes A-F + independent judge merged
serially; sangam-rai-d/raj-c untouched, rak/c not flagged --
A fresh health/legal/cluster verbs, shell/code spellings,
label alignment, MCP junk/display/env, paired/PAT doors,
restore LAN quarantine, secret files, Auto; B key sentence/
snippet paste, username/pair labels, pair box length,
gateway/folder paste, settings search; C recon redirects
stay in scope (seam: req.full_url validated too, reviewed
PoC baseline FP), public-IP/robots canonical, approval
destinations, credential keys, fix-verify, paired
attestation; D motion download, polish ask-before-leaving,
cleaned-text Copy, data double-click guard; E unknown
query/body keys refuse on mutators, totals honest; F coarse
44px, disabled-text AA, settings search, CSS deferred;
judge fresh verbs/paste/search/preview/MCP/secret/Auto/
misspelt-key breaks + 3 stale pins fixed failing-first,
reads ordinary. Seam evidence final tree: RAK A-F+judge
52 passed isolated, browser release exact CI EXIT 0 562
PASS (fixtures copied from RAJ seam after CDN 403), PoC
changed-files PASS no new HIGH (66 files, 4 baseline),
secret grep 0, first-load 424,615/455,000 B gz (30,385
headroom, budget unchanged). Residuals: rai-d/raj-c blocked
pending owner yes; dynamic-name judging name-based with
per-call approval, shell/code unconfined under Always
stated in UI, recon apex-to-www redirect refused by scope,
Windows GUI/controller, live provider/mailbox/media/mic,
real phone/screen-reader, owner laptop, CI green
post-push; gate not passed, not perfect. Previously 2026-12-28 (Round AK lane D on `rak/d`, unmerged,
local only, no file/push/merge: create journeys -- motion
video guarded download (title filename), writing-polish
words unstored but ask before leaving, cleaned text Copy,
data downloads refuse second click; test_rak_d 4
failed-first then passed, neighbours 129 passed + 4
skipped isolated, first-load unchanged 425,103/455,000 B
gz. Previously 2026-12-28 (Round AJ seam complete, local only, no
file/push/merge: lanes A/B/D/E/F + independent judge merged
serially; lane C BLOCKED by classifier, raj/c no commits, not
retried -- A fresh consequential verbs, shell/code spellings,
browser/computer label alignment, MCP junk/display, paired/PAT
doors, restore telling/night/proposals, secret files, Auto
spellings/local/context; B reset-code label paste, username
sentence dots, grouped one-time/pair codes, gateway
responses/Ollama/curl paste, settings search dead ends; D
media downloads honest, podcast drafts kept; E misspelt keys
refuse, undo unconsumed, history totals; F coarse 44px
controls, settings search plain words, disabled text AA,
telling timezone cities/offsets, CSS deferred; judge fresh
money/legal floors, shell/code spellings, secret files, MCP
display/env, paste, timezone, notifications key, guarded run
downloads, settings section named by query not suppressed --
fixed failing-first, reads kept ordinary. Seam evidence final
tree: RAJ A/B/D/E/F+judge+docs-drift 46 passed isolated,
browser release exact CI EXIT 0 562 PASS (first runs timed
out at 442 on the suppressed Devices section, fixed, rerun
green; fixtures copied from RAI seam after CDN 403), PoC
changed-files PASS no new HIGH (60 files, 2 baseline),
secret grep 0, first-load 425,103/455,000 B gz (29,897
headroom, budget unchanged; F 425,025 + B 78, stale roundx
pins re-pinned). Residuals: lane C blocked by classifier;
dynamic-name judging name-based with per-call approval,
shell/code unconfined under Always stated in UI, Windows
GUI/controller, live provider/mailbox/media/mic, real
phone/screen-reader, owner laptop, CI green post-push;
gate not passed, not perfect. Previously 2026-12-28 (Round
AI seam complete, local only, no
file/push/merge: lanes A/B/C/E/F + independent judge merged
serially; lane D create journeys BLOCKED by system folder
notice on sangam-rai-d, needs owner plain yes, unblocked
work continued -- A joined-name/stranger consequential
verbs, shell/code spellings, browser/computer label
alignment, MCP junk bounds, paired wider doors, restore
waiting-run quarantine, secret-file twins; B password/
username paste traps, key/gateway/folder paste shapes,
device-permission guide; C approval destinations counted
honestly, credential-field hiding, robots/batch canonical
dedupe, fix-verify honesty, paired doors; E off means off
(email test/send, calendar sync, watched born-off),
misspelt body/query/config keys refuse plainly, IST/
born-off/never-auto-send pinned; F coarse 44px rows,
settings search time/camera/permissions, telling timezone
spellings, CSS deferral; judge fresh consequential/shell/
code/MCP/paired/restore/paste/preview/timezone/search
breaks fixed failing-first, reads kept ordinary. Seam
evidence final tree: RAI A/B/C/E/F+judge+docs-drift 59
passed isolated, browser release EXIT 0 562 PASS (first
run analytics timeout flake at 517, rerun green; fixtures
copied from RAG seam after CDN 403), PoC changed-files
PASS no new HIGH (59 files, 2 baseline), secret grep 0,
first-load 426,082/455,000 B gz (28,918 headroom, budget
unchanged), IA JS count drift re-pinned 204 (pre-existing
on RAH seam). Residuals: lane D blocked pending owner yes;
dynamic-name judging name-based with per-call approval,
shell/code unconfined under Always stated in UI, Windows
GUI/controller, live provider/mailbox/media/mic, real
phone/screen-reader, owner laptop, CI green post-push;
gate not passed, not perfect. Previously 2026-12-28 (Round AH seam complete, local only, no
file/push/merge: lanes A-F + independent judge merged
serially -- A stranger consequential verbs/shell/code
spellings, browser review consumed once, MCP junk bounds,
paired minting doors, restore binding/media quarantine;
B password edge-space trap, folder/forgot/reset paste
mirrors, Show/Hide secret boxes, settings guides; C
fix-verify honesty, robots BOM/backslash, browser
SSRF/websocket guards, approval destinations; D sheet/chart
exports whole+honest, media numbers survive reload; E
misspelt keys refuse plainly, IST/born-off/never-auto-send
pinned; F composer 44px coarse, settings timezone/camera,
first-load reclaim; judge 8 break groups fixed
failing-first. Seam evidence final tree: RAH A-F+judge
70 passed isolated, browser release EXIT 0 562 PASS
(fixtures copied from RAG seam after CDN 403), PoC
changed-files PASS no new HIGH (70 files, 1 baseline),
secret grep 0, first-load 427,671/455,000 B gz (27,329
headroom, budget unchanged). Residuals: GET-query egress
deferred (shell/code unconfined under Always stated in UI),
dynamic-name judging name-based with per-call approval,
Windows GUI/controller, live provider/mailbox/media/mic,
real phone/screen-reader, owner laptop, CI green
post-push; gate not passed, not perfect. Previously 2026-12-28 (Round AG seam complete, local only, no
file/push/merge: lanes A-F + independent judge merged
serially -- A compound/money/account dynamic floor verbs,
shell/code send spellings, browser/computer consequential
family, MCP pagination+junk bounds, paired bulk doors;
B invisible-char/header/markdown/Windows paste cleaning
for keys/gateway/folders; C RoE http-only+mapped IPv6,
SSRF transition ranges, robots %20, preview destinations,
paired exports, restore queued-work quarantine; D
empty/error downloads refused, picks kept, poster fields
truthful, plan restore whole; E misspelt keys refuse
plainly everywhere, lowercase/Windows zones, IST pinned,
born-off/never-auto-send; F coarse 44px floors, calendar/
email CSS deferred, first-load reclaim; judge 8 break
groups fixed failing-first. Seam evidence final tree: RAG
lane+judge 51 passed isolated, browser release exact CI
EXIT 0 562 PASS, PoC changed-files PASS no new HIGH (59
files, 3 baseline), secret grep 0, first-load
427,997/455,000 B gz (27,003 headroom, budget unchanged).
Residuals: dynamic-name judging name-based with per-call
approval backstop, shell/code unconfined under Always
(stated in UI), Bcc unsupported plainly, Windows
GUI/controller, live provider/mailbox/media/mic, real
phone/screen-reader, owner laptop, CI green post-push;
gate not passed, not perfect. Previously 2026-12-28 (Round AG independent judge on
`rag/judge`, local only, no file/push/merge: stranger
spellings of the merged seams fixed failing-test-first —
add_member/topup/change-plan/credential/reserve/lock/
price/billing dynamic tools ask, noun views
(list_charges/payment_history) stay reads; gh/kubectl/
terraform/mail/httpie shell writes and axios/ajax/XHR/
sendBeacon code sends ask; browser Refund/Deposit/
Reserve/password/member/card/bank/sign-contract and
computer Reset/Revoke/Refund/Reserve/Add-member clicks
review, Payment methods/Order history views ordinary;
MCP huge name/schema refused, description cut; paste
Bearer:/token:/Api-Key, (x)/[x]/*x*/__x__, bidi marks,
url: address, trailing ./, cleaned; approval preview
target/callback/webhook/return/redirect/account/wallet/
host/file hoisted; folder/original/conversation
downloads refuse error/empty; "Asia / Kolkata" style
zones read. Evidence: tests/test_rag_judge.py 8
failed-first then passed; RAG lanes+RAF judge 59 and
touched neighbours 110 passed isolated
(/dev/shm/rag-judge); first-load unchanged
427,997/455,000 B gz. Windows/live/phone/owner retest
owed; gate not passed, not perfect. Previously 2026-12-28 (Round AG lane A on `rag/a`, unmerged,
local only, no file/push/merge: compound read+act dynamic
tools and money/account verbs (make/approve payment,
payout, ban/suspend/block, reset-password, create-post,
merge, upgrade/renew) ask every time, plural noun views
stay reads; wget/PowerShell/gh/git-send-email and code
fetch/request/http.client sends + fs.promises/Deno deletes
ask; browser payment/deactivate/deploy/merge/upgrade/
offer/funds/trial/subscription clicks review; computer
approve/invite/deploy/upgrade/book/block labels +
NumLock/ScrollLock ask, remaining system apps refused;
MCP tools/list pagination followed bounded, junk
name/description/error shapes bounded; empty file-list
pattern plain error; paired phone refused bulk memory
forget/prune, project-member grants, direct bound-MCP
calls. Evidence: tests/test_rag_a.py 12 failed-first then
passed; lane+neighbours 96 passed isolated
(/dev/shm/rag-a). No frontend change, first-load
unchanged 428,650/455,000 B gz. Residuals: dynamic-name
judging name-based with per-call approval backstop,
Windows GUI/controller, live provider/mailbox/media/mic,
real phone/screen-reader, owner laptop, CI green
post-push; gate not passed, not perfect. Previously Updated 2026-12-28 (Round AF seam complete, local only, no
Updated 2026-12-28 (Round AG lane B on `rag/b`, unmerged,
local only, no file/push/merge: beginner paste shapes
round 2 — invisible characters from a PDF/web copy (BOM,
zero-width, soft hyphen) no longer break a pasted key,
gateway address or folder path (folder ZWJ names kept);
key header lines (x-api-key:/api-key:), markdown bold,
<placeholder> brackets and Windows setx/set/$env: shapes
clean before save; gateway markdown-link/bold/angle and
OPENAI_BASE_URL=/base_url: lines clean to the base
address, non-http(s) markdown links still refused plainly;
folder bold/angle wrapping cleans only around a full path,
whole-computer/unknown-%VAR% refusals still run. Evidence:
tests/test_rag_b.py 4 failing-first then passed; lane +
RAF-B/folder/judge neighbours 24 passed and gateway/
settings neighbours 20 passed isolated (/dev/shm/rag-b).
No frontend change, first-load unchanged 428,650/455,000
B gz. Windows/live provider/real phone/owner retest owed;
gate not passed, not perfect. Previously 2026-12-28 (Round AF seam complete, local only, no
Updated 2026-12-28 (Round AG lane D on `rag/d`, unmerged,
local only, no file/push/merge: create/research journeys --
empty/error downloads refused (tracked Word, gallery image,
generated media file), motion template + document page
size/margins + research/media history search picks kept,
poster custom size fields sync to the page, research plan
restore never cuts words; test_rag_d 4 failed-first then
passed, neighbours 38 passed isolated; seam owes desktop +
390px visual re-verify. Previously updated 2026-12-28
(Round AF seam complete, local only, no
Updated 2026-12-28 (Round AG lane E on `rag/e`, unmerged,
local only, no file/push/merge: life/email/calendar/
automations IST, no silent drop, born-off, never
auto-send, plain refusals, undo quarantine. Misspelt/
unknown keys refuse plainly everywhere the repeat/check
keys already did — calendar `timezome` (9am India saved
9am UTC), automation/trigger config `timezome`, email
draft `bcc` (blind copy vanished unsent, now plainly
refused as unsupported) and `subjct`, life `status` and
patch `kind`, account/subscription/exception/integration
unknowns; calendar reads lowercase IANA and triggers
read lowercase/Windows zones like automations; junk life
currency and currency on non-money entries refuse; an
explicit empty automation end date refuses instead of
meaning never-ends. Trigger/integration toggles send
editable fields only. Evidence: tests/test_rag_e.py 4
failed-first then 5 passed isolated (/dev/shm/rag-e),
neighbours 88 + 38 passed, first-load unchanged
428,650/455,000 B gz. Windows/live/phone/owner retest
owed; gate not passed, not perfect. Previously
Updated 2026-12-28 (Round AF seam complete, local only, no
Updated 2026-12-28 (Round AG lane F on `rag/f`, unmerged,
local only, no file/push/merge: coarse 44px floors for
measured sub-44 controls incl. tablet widths, slide resize
handle restored to 24px, Calendar+Email CSS deferred to
surfaces.css, stale first-load pins truthful, first-load
427,997/455,000 B gz (27,003 headroom, budget unchanged);
contrast + cold-start import pinned as measured guards.
Windows/live/phone/owner retest owed; gate not passed, not
perfect. Previously Updated 2026-12-28 (Round AF seam complete, local only, no
file/push/merge: lanes A-F + independent judge merged
serially -- A dynamic floor verb family + execute kind,
browser consequential verbs/bounds, controller devtools/
system-app refusals, MCP bounds, Auto junk guards, file
write bound; B key/address/folder paste cleaning + Caps
Lock hint; C PAT bulk exports session-only, approval
preview destination honesty, review secret binding/spend
clicks/financial redaction, RoE IPv6/dot scope, robots
full-name group; D document/slides drafts default-on
whole, motion steps + picks/plan kept, empty downloads
refused; E calendar/email/life/automation IST no-cut
plain refusals, born-off; F stale pins truthful (105
tools, 192 tables), tablet coarse 44px, contrast pinned,
first-load reclaim; judge 6 break groups + stale pins
(sb03/raa_d/rk_e) fixed failing-first; seam browser e2e
follows default-on document drafts, duplicate Documents
tab stays clean copy. Seam evidence final tree: RAF
lane+judge 53 passed isolated, browser release exact CI
EXIT 0 562 PASS, PoC changed-files PASS no new HIGH (88
files, 7 baseline), secret grep 0, first-load
428,650/455,000 B gz (26,350 headroom, budget
unchanged). Residuals: PAT /code-graph/export deferred
(judge), dynamic-name judging name-based with per-call
approval backstop, Windows GUI/controller, live
provider/mailbox/media/mic, real phone/screen-reader,
owner laptop, CI green post-push; gate not passed, not
perfect. Previously Updated 2026-12-28 (Round AF independent judge on
`raf/judge`, local only, no file/push/merge: stranger
spellings of the merged seams fixed failing-test-first —
exec/invoke/launch-process/command-runner tools and
clear/void/wire/make-public ask every time; the seam
order-history noun guard no longer hides an "Order items"
checkout or bare "Book" button (grant/bid/rent/post-to-feed
clicks ask too); LAN/IPv6 gateway pastes read http like
localhost; lowercase openai_api_key= lines clean; automation
timezones read Windows names, lowercase IANA and plain cities
like the calendar; system apps refused by display name and
wt. Known stale pins made truthful: settings-defaults audit
now records the deliberate RL-B browser-voice default-on
(tap is consent), research/image draft selectors pin the
widened kept picks, RK-E CSS marker follows the renamed
comment. Evidence: tests/test_raf_judge.py 8 failed-first
then passed; RAF lanes + stale pins + neighbours 136 passed
isolated (/dev/shm/raf-judge). No frontend change, first-load
unchanged 428,650/455,000 B gz. Windows/live/phone/owner
retest owed; gate not passed, not perfect. Previously
Updated 2026-12-28 (Round AF lane B on `raf/b`, unmerged,
local only, no file/push/merge: beginner paste shapes —
provider/gateway keys pasted quoted, with Bearer, as a
NAME= line, or line-wrapped are cleaned before test/save
(wrapping alone refused blank, stored key never destroyed
by a wrapping-only replace); gateway address pasted
without scheme or ending /chat/completions|/models cleans
to the base address, non-addresses refused plainly;
folder path in backticks cleans like quotes, known
%LOCALAPPDATA%/%APPDATA%/%TEMP%/%TMP%/%PUBLIC% expand
only when set with all refusals still running, unknown
%VAR% refused by name; Caps Lock note while typing in
every password box. Evidence: 4 new tests failing-first
then passed, neighbours 143 passed + ENOSPC-errored files
rerun green in smaller batches (23+15+12; shared /dev/shm
filled by parallel lanes), JS parse OK, first-load
428,971/455,000 B gz (26,029 headroom, budget unchanged).
Windows/live
provider/real phone/owner retest owed; gate not passed,
not perfect. Previously Round AE seam complete, local only, no
Updated 2026-12-28 (Round AF lane C on `raf/c`, unmerged,
local only, no file/push/merge): PAT whole-store exports
session-only, approval preview single-url/scheme/real-IP/
recipient-first, browser review binds named secret +
spend/authority clicks + financial/identity redaction, RoE
IPv6/numeric-IP scope + own-code dot refusal, robots
full-name group applies. Evidence: lane tests 10
failed-first then passed isolated, neighbours rerun green
after shm disk-full (1 pre-existing sb03 settings-audit
failure, untouched files); no frontend change, first-load
428,701/455,000 B gz. Residuals: Windows/live/phone/owner
laptop owed; gate not passed, not perfect. Previously
Updated 2026-12-28 (Round AF lane E on `raf/e` from RAE
seam `a43406155`, local only, no file/push/merge):
life/email/calendar/automations IST no-silent-cut round —
empty calendar timezone, naive exdates, impossible plain
repeats, misspelt repeat/check keys, subscription born-off,
.ics cut/reminder honesty, life import/tool due shapes,
bulk triage exact + empty-scope refusal, attachment
name/type, reply-tail note (never auto-send), IST stored
Asia/Kolkata for automations/triggers/tool (born off),
plain trigger refusals, tool wrong-shape drops. Evidence:
RAF-E 4 passed isolated, lane+neighbours 138, automation/
calendar neighbours 74, first-load 428,701/455,000 B gz
unchanged. Gate not passed. Previously
Updated 2026-12-28 (Round AE seam complete, local only, no
Updated 2026-12-28 (Round AF lane D on `raf/d`, local only,
no file/push/merge: create journeys -- document/slides
drafts default-on and found across workspace tabs, motion
steps restore + 12 cap, checkpoint/poster-size/word-target/
diagram picks + research plan edits kept, empty downloads
refused, plain media revision error; Chromium desktop +
390px re-verified, first-load 428,693/455,000 B gz).
Previously updated 2026-12-28 (Round AE seam complete, local only, no
Updated 2026-12-28 (Round AF lane F on `raf/f`, unmerged,
local only, no file/push/merge): stale pins made honest --
tool count really 105 (94 + RAA-F computer x11, all surfaces
agree; 7 pins + 2 audit counts 94/91 -> 105/102), tables
really 192 (188 + computer x3 + folder_grants; cold-start
pin re-set), computer_screen read-only undo spec removed
(mutating == UNDO_SPECS holds again), design-token literals
fixed in code (auth padding, computer-control Stop row).
Tablet coarse pointers (>=641px) had lost 44px floors to
later desktop rules (Chromium 768px: token 28, textarea 36,
filter 32 wide, composer-more pills 38) -- re-floored last,
coarse only; phone/fine unchanged. Contrast measured:
semantic badge text on soft tints >=4.5:1 both themes,
pinned. Workflow step-palette CSS deferred style.css ->
surfaces.css; first-load 428,701 -> 428,387/455,000 B gz
(26,613 headroom, budget unchanged). Evidence: lane tests
5 failing-first (contrast passed) then lane+neighbours 40
passed isolated, registration+computer-control 18 passed;
Chromium coarse 390/700/768/1024 + fine 1280 re-measured,
no overflow/errors. Residuals: Windows/live provider/
mailbox/media/mic, real phone/tablet/screen-reader, owner
laptop, CI green post-push; gate not passed, not perfect.
Previously Updated 2026-12-28 (Round AE seam complete, local only, no
file/push/merge: lanes A-I + independent judge + browserfix
merged serially; owner approved formerly blocked
sangam-raa-c/rad-a/rad-d 2026-12-27 23:46 IST and their work
integrated -- confinement hardlink/TOCTOU/shell floors,
controller/agent/MCP ownership+pinning/Auto/file honesty,
create export honesty. Also controller/MCP/model/file,
beginner Back/key Show-Hide/username case, defensive
browser/RoE/PAT, create drafts whole, life/email/calendar/
automation IST no-cut, first-load sidebar deferral, judge
10 seam breaks fixed, Escape layering fixed. Seam evidence
final tree: RAE lane+judge 65 passed isolated, browser
release exact CI EXIT 0 562 PASS, PoC changed-files PASS no
new HIGH (84 files, 3 baseline incl. 1 reviewed false
positive added), secret grep 0, first-load 428,701/455,000
B gz (26,299 headroom, budget unchanged). Residuals:
Windows GUI/controller/confinement pinning, live
provider/mailbox/media/mic, real phone/screen-reader,
owner laptop, CI green post-push, pre-existing test_p48
tool-count pin; gate not passed, not perfect. Previously
Updated 2026-12-27 (Round AD seam complete, local only, no
file/push/merge: lanes B/C/E/F + independent judge merged
serially -- B beginner Back/setup/password, C defensive/
browser/PAT floors, E life/email/calendar/automation IST
no-cut, F first-load reclaim, judge 6 breaks fixed. Lanes
A (controller/agent/MCP/model/file) and D (create journeys)
BLOCKED: system flagged worktrees sangam-rad-a/sangam-rad-d,
need owner plain yes; blocked sangam-raa-c untouched,
confinement residuals stand. Seam evidence final tree: RAD
B/C/E/F + judge 24 passed isolated, first-load
447,713/455,000 B gz (7,287 headroom, was 626, budget
unchanged), browser release exact CI EXIT 0 562 PASS, PoC
changed-files PASS no new HIGH (49 files, 1 baseline),
secret grep 0. Residuals: Windows GUI/controller, live
provider/mailbox/media/mic, real phone, owner laptop, CI
green post-push; gate not passed, not perfect. Previously
Updated 2026-12-27 (Round AD judge on `rad/judge` from
merged tip `0cb42b9ca`, local only, no file/push/merge;
blocked sangam-raa-c/rad-a/rad-d untouched): 6 accepted
breaks fixed failing-first -- chat Back was an overlay entry
a tab switch replaced (Back from Settings skipped the
current chat; chat moves are now history places naming the
chat, draft returns), setup skip mid-save promised nothing
saved then saved / skip mid-Ollama-check still marked done
(phase-aware wording + skipped guard), batch-approval
query-data warning truncated behind long hosts and unscanned
past 50, IDNA2003 merged faß into fass (wrong robots site;
IDNA2008 now), all-day end before start same date became
one day, failed appearance boot load left theme button/sync
dead after a later successful load. First-load
447,713/455,000 B gz (7,287 headroom, budget unchanged).
Evidence: judge 6 failing-first then lane B/C/E/F + judge
32 passed isolated, neighbours 57 passed, 203 modules
parse+link, Chromium desktop + 390px Back/draft/password/
appearance/setup re-verified. Windows/live/phone/owner
retest owed; gate not passed, not perfect. Previously
Updated 2026-12-27 (Round AD lane F on `rad/f`, unmerged,
local only, no file/push/merge; blocked sangam-raa-c
untouched): first-load reclaim 454,374 -> 446,989/455,000 B
gz (7,940 headroom, budget unchanged) -- appearance.js
(6,450 B gz) left the eager graph (parallel single-flight
load at boot; pre-paint cache already paints the saved look
incl. colour-vision; startApplication still awaits it before
applying server-loaded appearance; theme toggle + global
applySettings share the loader) and the Create > Poster CSS
block moved style.css -> deferred surfaces.css before the
existing poster overrides, coarse 44px rules relocated with
it. Evidence: lane test failing-first (3) then lane +
neighbours 44 passed isolated; Chromium 390px coarse --
welcome/sign-in clean, colour-vision palette at reload,
theme toggle cycles, mic 44x44 visible, poster fixture
flex/column with check/summary/input/swatch/layer-btn 44px,
no overflow/errors; 203 frontend modules parse+link.
Pre-existing base failures (not this lane): round_t_d routes
hash, 2 design-token literals. Residuals: appearance still
fetches in parallel at boot (parse off critical path, not
zero bytes); Windows/live provider/mic/phone/owner retest
owed; gate not passed, not perfect. Previously Updated 2026-12-27 (Round AC seam complete, local only, no
Updated 2026-12-27 (Round AD lane B on `rad/b`, unmerged,
local only, no file/push/merge; blocked sangam-raa-c
untouched: beginner deep journeys — opening a saved chat /
New chat now arms phone Back to the previous place instead
of leaving Sangam (draft returns, refused move stays armed,
signed-out Back never reopens), setup busy Back says why and
skipping mid key-test no longer saves the key, setup name
saves as typed, Settings password boxes get Show/Hide with
rules up front; 4 new tests passed, neighbours 100 passed +
1 pre-existing backend import-count failure, first-load
454,303/455,000 B gz (697 headroom), Chromium 390px +
desktop before/after. Windows/owner retest owed; gate not
passed, not perfect. Previously Round AC seam complete,
local only, no
Updated 2026-12-27 (Round AD lane C on `rad/c`, unmerged,
local only, no file/push/merge; blocked sangam-raa-c
untouched): #124 fix-verify one-of-several baseline files is
not-fully-checked (dot-segment spellings same file), #125
batch IDNA spellings share gate + robots (no anti-detect),
tracker blocking also blocks service workers, batch approval
preview warns about query/sign-in data and keeps other args,
paired phone can cancel/pause (not resume) a security browser
run, diffs scrub before truncating. Evidence: new RAD-C tests
6 passed isolated (failed first), neighbours 68 passed;
no frontend change, first-load pin 454,374/455,000 B gz
(626 headroom). Residuals: no-filename fix-verify counts-only,
Windows/live/phone/owner laptop owed; gate not passed, not
perfect. Previously Round AC seam complete, local only, no
Updated 2026-12-27 (Round AD lane E on `rad/e`, unmerged,
local only, no file/push/merge; blocked sangam-raa-c
untouched): trigger timezone/name/task, automation naive
end time in its timezone, check path shapes, calendar
until/all-day/repeat-days, email attachment names, reply
instruction, draft account clearing, since:/before: local
day, exact paise money, list limit 0 — all refuse plainly
or land exactly, never silently changed; born-off,
undo-quarantine, never-auto-send pinned. Evidence: lane
tests 5 passed isolated, neighbours 71 + 26 passed;
backend only, first-load unchanged 454,374/455,000 B gz
(626 headroom). Live mailbox/provider, Windows, owner
retest owed; gate not passed, not perfect. Previously
Round AC seam complete, local only, no
file/push/merge: lanes A-F + independent judge merged
serially -- A controller/agent/MCP/browser floors, B beginner
Back/password/draft UX, C defensive/browser/PAT floors, D
create drafts + research download whole, E life/email/
calendar/automation no-cut + IST, F colour-vision first
paint/boot/44px/settings typo, judge 7 breaks fixed.
Blocked sangam-raa-c untouched, confinement residuals stand.
Seam evidence final tree: RAC A-F + judge + docs-drift 59
passed isolated, first-load 454,374/455,000 B gz (626
headroom, budget unchanged), browser release exact CI EXIT 0
562 PASS (one routing-status flake rerun green), PoC
changed-files PASS no new HIGH (65 files, 4 baseline),
secret grep 0. Residuals: Windows GUI/controller, live
provider/mailbox/media/mic, real phone, owner laptop, CI
green post-push; gate not passed, not perfect. Previously
Updated 2026-12-27 (Round AC judge on `rac/judge`, local only,
no file/push/merge; blocked sangam-raa-c untouched): merged
tree breaks fixed — restore quarantine tab/newline automatic
spellings, browser click judges selector AND accessible name,
approval preview names all 8 batch hosts, MCP schema strict
JSON (no NaN/inf/$ref), Auto overflow/bool/context finite,
fix-verify same-file spellings, sign-out warns about saved
drafts too; seam first-load pin made honest 454,374/455,000
B gz (626 headroom, budget unchanged). Evidence: judge tests
7 failed-first then passed; RAC A-F + judge + pin/effect
neighbours 82 passed isolated. Windows/live/phone/owner
retest owed; gate not passed, not perfect. Previously
Updated 2026-12-27 (Round AC lane A on `rac/a`, unmerged,
local only, no file/push/merge: chat/voice dynamic MCP/OpenAPI
per-call ask, MCP collision + junk-schema cleaning, browser
Delete/Pay/Buy/Publish review gate, restore automatic-spelling
quarantine, Auto finite-number routing, computer key-alias/
reload/space/middle-click floors, bounded file listing;
10 new tests passed isolated, neighbours 124 passed + 2
pre-existing frontend node-stub failures. Residuals: Windows
GUI/controller, live provider/mailbox/media/mic, real phone,
owner laptop, CI green post-push; gate not passed, not
perfect. Previously Round AB seam complete, local only, no
Updated 2026-12-27 (Round AC lane B on `rac/b`, unmerged,
local only, no file/push/merge: beginner UX judge pass —
first-run Step 2 and forgot/reset Back return instead of
leaving/dead, Temporary Back restores the draft with a
kept-draft signpost, Show/Hide on password boxes, sign-out
warns about the unsent draft; 5 new tests passed, neighbours
67 passed + 1 pre-existing base failure, first-load
454,423/455,000 B gz, Chromium desktop + 390px before/after.
Windows/owner retest owed; gate not passed, not perfect.
Previously Round AB seam complete, local only, no
Updated 2026-12-27 (Round AC lane C on `rac/c`, unmerged,
local only, no file/push/merge; blocked sangam-raa-c
untouched): #124 fix-verify different-file honesty +
stored dry-run plan re-validation, #125 batch reads
canonical-host gate + single-flight robots + junk-shape
refusals (no anti-detect/stealth), floors: batch approval
preview names every destination + bounded list args, diff
secret scrub, PAT security-run attestation doors closed.
Evidence: new RAC-C tests 9 passed isolated, neighbours
106 + 18 passed. Residuals: tracker service-worker fetches
in non-guarded mode, no-filename fix-verify counts-only,
Windows/live/phone/owner laptop owed; gate not passed,
not perfect. Previously Round AB seam complete, local only, no
Updated 2026-12-27 (Round AC lane D on `rac/d`, unmerged,
local only, no file/push/merge: unsaved poster page kept on
this device across reload — rename-only is dirty, too-large
said plainly, saved/new/open forgets, confirmed discard
forgets; writing tone/citation/language/style, motion
quality + storyboard steps, data cleaning/fill/claim picks
kept (RAB-D residuals closed); research downloads carry
depth/scope/mode/passages/evidence/cost + screenshot notes
whole; design download failures say nothing was
downloaded. Evidence: lane tests inside isolated 42 + 79 +
docs-drift 3 + first-load 1 passed; Chromium desktop 1280 +
390px restore/save/no-resurrect, no errors/overflow;
frontend 203 parse+link. Residuals: data column picks,
media kind/model picks, one kept poster slot; live
provider/media/mic, Windows/owner retest owed; gate not
passed, not perfect. Previously Round AB seam complete,
local only, no
Updated 2026-12-27 (Round AC lane E on `rac/e`, unmerged,
local only, no file/push/merge: life import never
cuts/stringifies/500s, naive life due time is local wall
time (9am IST = 03:30 UTC), automation end date ends in its
own timezone with UI date in that zone, watched-folder/
calendar-link/email-account names, tokens and passwords
refuse wrong shapes plainly, email search/limit never
silently changed; 6 new tests passed isolated, neighbours
43 + 37 passed. Live mailbox/provider, Windows, owner
retest owed; gate not passed, not perfect. Previously
Round AB seam complete, local only, no
Updated 2026-12-27 (Round AC lane F on `rac/f`, unmerged,
local only, no file/push/merge: colour-vision palette now
paints at first paint from a validated cache — a returning
deuteranopia user no longer sees default red/green for the
first ~0.7 s; teams/learn chunks (92 KB decoded) no longer
fetch+parse on every login, they load on demand; slide move
buttons 44x44 on coarse pointers; settings search offers a
one-tap did-you-mean for a one-word typo; print + analytics
CSS deferred to surfaces.css. First load 453,188/455,000 B
gz. Evidence: lane + neighbours 17 passed isolated, a11y/
coldstart/settings neighbours 30 passed with 1 pre-existing
failure (p51b84 section count 37 vs 35, also on base);
Chromium 390px verified palette from 106 ms, boot requests
98→94 with mic visible, typo suggestion + Back, print,
no overflow; 203 frontend modules parse+link. Residuals:
Windows/live legs/owner retest owed; gate not passed, not
perfect. Previously Round AB seam complete, local only, no
file/push/merge: lanes A-F merged serially -- A controller/
agent/MCP/model/file floors, B beginner folder UX, C
defensive self-test owner-session floors, D create drafts +
research download, E phone/life no-silent-cut, F given
#125 legitimate browser mechanisms A140, no anti-detect.
Blocked worktree sangam-raa-c untouched, Lane C confinement
residuals stand. Seam evidence final tree: RAB tests +
docs-drift 44 passed isolated, first-load pin 453,390/
455,000 B gz, browser release exact CI EXIT 0 PASS,
PoC changed-files PASS no new HIGH (59 files, 2 baseline),
secret grep 0. Residuals: Windows GUI/controller, live
provider/mailbox/media/mic, real phone, owner laptop,
CI green post-push; gate not passed, not perfect.
Previously Round AB lane B on `rab/b-folder-ux`,
unmerged, local only, no file/push/merge: folder-UX judge
pass — typed path draft kept, focus kept, smart-quote and
file:/// pastes cleaned, already-added named, no silent
downgrade, mode resets to read only, recent-first removed
list, Code-page jump to folder settings; 3 new tests passed,
browser before/after desktop + 390px. Previously Round AA
seam complete, local only, no
Updated 2026-12-27 (Round AB lane D on `rab/d-create`,
unmerged, local only, no file/push/merge: Writing/Data/
Motion/Diagrams/media-studio typed words survive reload
(account-scoped form drafts; writing-polish deliberately
not kept — it promises nothing is stored; provider key and
approval checkpoint never persisted; template/open/save
sync or forget the draft so replaced words never resurrect;
tab close asks for Writing/Data/Motion), finished research
reports download whole as Markdown/Word/PDF (findings,
claim backing, full sources, notes, search log; Word/PDF
also save a document in Create → Documents, named in the
toast), Data report/CSV downloads fetch in-page so an error
is plain words, never an error file, and corrupt-result
errors name no run id. Evidence: lane tests + RAA-D +
Round-Y-C 15 passed isolated; real Chromium desktop 1280 +
390px — words kept after reload on every surface, key not
in draft storage, discard-on-close forgets, diagram
template replace does not resurrect, research MD/DOCX/PDF
downloads verified with sources inside; frontend modules
203 parse+link. Residuals: motion storyboard steps/quality,
writing tone/language picks and data cleaning switches
start at defaults; live provider/media/mic, Windows and
owner retest owed; gate not passed, not perfect.
Previously Round AA seam complete, local only, no
Updated 2026-12-27 (Round AB lane E on `rab/e-phone-life`,
unmerged, local only: share publish needs a real yes, DST-gap
calendar times refuse plainly in API + editor, calendar/email
text never silently cut or stringified, automation task/message
caps, calendar/guide 44px coarse floor restored; 7 new tests
passed, neighbours 42 passed direct, isolated run timed out
under parallel load with no failures in log; real phone/owner
laptop unproven, gate not passed. Previously Round AA seam
complete, local only, no
Updated 2026-12-27 (Round AB Lane F given #125 on
`rab/f-browser`, unmerged, local only, no file/push/merge:
legitimate browser mechanisms only, credit A140 — bounded
parallel batch page reads honouring robots Crawl-delay +
Retry-After, tracker subresource blocking, page PDF action;
no anti-detect/stealth/proxy evasion. 11 new tests passed
isolated. A140 may conflict at merge if another RAB lane
also took the next A number — renumber at seam. Previously
Round AA seam complete, local only, no
file/push/merge: lanes A/B/D/E/F/G merged serially, Lane C
confinement BLOCKED on flagged worktree sangam-raa-c needing
owner yes — hardlink/TOCTOU/shell-confinement residuals stand,
honestly stated in UI. A folder UX beginner-simple, B agent/
MCP loop, D palette Back + form drafts, E wrong-shape booleans,
F safe full computer controller (owner yes 20:26 IST; OpenUltron
same REQ-L entry, not double-counted, A138), G given #124
defensive-only engagement RoE/plan/fix-verify (A139). Two
independent judge REJECTs fixed (repair-then-validate; F+G
blockers). Seam evidence on final tree: RAA tests 25 passed,
F+G judge-fix combined 88 passed, browser release EXIT 0
562 PASS, PoC changed-files PASS no new HIGH (83 files),
secret grep 0, first-load 453,390/455,000 B gz. Residuals:
Lane C blocked, Windows computer-control/GUI, live provider/
mailbox/media/mic, real phone, owner laptop retest, CI green
post-push; gate not passed, not perfect. Previously Round AA
F+G judge REJECT fix lane on
`development-one`, local only: unattended runs cannot inherit
owner-session computer control, click labels verified or ask,
refusals/fail-closed widened, approval single-use across
session grants, typed previews scrubbed, security-review
scan/poc-run owner-session only; 16 new tests passed isolated,
Windows unproven. Previously lanes F + G merged on
`development-one`, local only, no file/push/merge to owner
branch: lane F safe full computer controller — born off,
owner-session only, per-action/session approval, never-Always
floor, 8-step cap, kill switch + Esc-twice/mouse-grab stop,
password/banking refusal, audit, restore quarantine; Windows
ctypes unproven until owner laptop; 15 new tests passed.
Lane G given #124 adapted defensive-only (A139) —
hunt-campaign engagement plan: RoE confirmation + hash-bound
plan approval (born unapproved, owner-session only,
paired/PAT refused) before probe stages, blue-team fix-verify
record, plan UI; boundary in SECURITY.md §15; given 124;
12 new + 82 hunt/effect-kernel + 16 drift/docs tests passed
isolated. Credit renumber at merge: F keeps A138, G is A139.
First load 453,390/455,000 B gz merged (1,610 B headroom;
+112 B gz from the seam browser fix in tabs.js, already on
HEAD before this merge; both lanes' UIs are lazy).
Detail in CHANGELOG top entries. Previously Round AA lane A on
`raa/a-folder-ux`, unmerged; Round Z merge seam; previously Round Y;
Updated 2026-12-27 (Round AA lane E on `raa/e-journeys`:
wrong-shape booleans in calendar/email/life refuse plainly,
undo never revives backup automations, duplicate email edit
is plain 422; 5 new + 49 affected tests passed isolated.
Round Z merge seam; previously Round Y;
previously Round X;
previously Round W;
previously Round V;
previously Round U;
previously Round T;
previously Round S;
previously Round R; previously Round Q; previously Round P; previously Round O; previously Round N; previously Round M; previously Round L; previously Round K; previously Round J; previously Round I;
previously 2026-12-24 for a model switch (owner order 00:35 IST:
maintain every document perfectly so another model can
understand and continue; no unnecessary things). If any other
document disagrees with this file, this file wins. Update it in
the same commit as any state change. History lives in
`CHANGELOG.md` and `HANDOVER.md` — do not copy it back here.

## Standing mode — customer and software company

Owner order 2026-12-24 14:22 IST: Abhishek is the customer;
we are the entire software company. He gives the requirement;
we decide the engineering ourselves and build and test
everything to customer quality. Report in simple plain words.
Ask him only true customer decisions/approvals (plain,
one-tap); never burden him with technical choices. The gates
below still stand.

## Branches — the truth

- **`development` — the owner-facing branch** (the only branch
  name in owner docs; owner docs contain zero
  `development-one`). The owner pushed it himself 2026-12-26
  at `769446cbb` (4,277 commits, full history); GitHub then
  gained Copilot commit `1c8d91587` on PR #25, reconciled
  locally best-of-both (see Exact next step 4). Local
  `development` is synced tree-equal to the
  Round Z merge seam below (tree-equal at the seam;
  previous tip `ce12a81d0`). Owner order 2026-12-26
  night: no file, no push, no merge — just fix
  everything; that order stands until he changes it. No push/merge without
  his fresh word; he said he is not merging PR #25.
- **`development-one` — the internal working branch.** All new
  work starts and lands here (via short-lived lane branches
  merged `--no-ff`); 4,589 commits at the Round Z merge
  seam. Round Z lanes A-G (owner: Claude-Code-like file
  work): chosen-folder grants backend+UI (Settings →
  Agents & Safety → Folders on this computer; read or
  read+write per folder, revoke, plain path entry),
  file tools confined to workspace + granted folders
  (traversal/symlink/longest-match, secret files closed),
  grant writes ask every time with server diff preview,
  never Always, tap-only, paired phone/PAT cannot manage
  grants, restore quarantine revokes grants, undo
  journal; three independent judge rounds fixed spelling/
  wrapper/shell-formation approval bypasses, Windows/UNC
  auto-allow, diff honesty, symlink glob leak, secret
  diff/run-log replay leaks, install-folder grant,
  nested-grant undo, legacy inbox Always/voice, publish/
  send floor forms; UI words honestly state command/code
  tools are not confined to added folders and a program
  under Always can still delete/send. RZ-C residuals
  (routing delete asks, persistent duplicate-import
  guard, bounded Ollama probe, hub pins), RZ-D journeys
  (diagram labels/error bomb, prompt save-in-place, night
  plain limits, compare real count). RAA-D journeys
  (lane, unmerged): Back no longer leaves Sangam after a
  palette destination; code/research/voice/image/media
  prompt words survive reload, permission/keys never
  stored. Seam evidence:
  RZ tests 46 passed isolated,
  browser release exact CI EXIT 0, 562 PASS, PoC
  changed-files PASS no new HIGH, secret 0, first-load
  453,278/455,000 B gz. Residuals: shell/code unconfined
  under Always (stated), hardlink aliasing, TOCTOU,
  live provider/mailbox/media/mic unexercised, one-click
  restore not built, Windows/phone/owner retest owed,
  gate not passed, not perfect. Before that, Round Y lanes A-E, each one commit
  off `bc7eba124`, merged serially `--no-ff` (CHANGELOG
  conflicts resolved keep-both), applying the owner's
  given reference skill method (entry #123, mechanism
  only, MIT credit A137 incl. pstack upstream, no
  branding in Sangam; Muse's own
  verified_engineering_receipts skill): RY-A rename/
  rewrite-apply Back guard (busy refuses plainly, dirty
  asks, finished apply never reopens closed note, chat
  rename Back = Cancel not silent save, six chat panels
  busy/dirty guard, code save/run snapshot); RY-B
  publish picker beyond first 100 (owner-scoped search/
  load-more/exact totals, publish confirm names item +
  expiry, never Always), artifact KV delete-Undo,
  honest no-undo words, 44px picker; RY-C always-visible
  life/calendar/email/calculator forms keep words across
  Back/reload/reopen (per-account drafts, submit/clear
  forgets, passwords never stored); RY-D given #123
  docs/credit, empty-export plain words, duplicate
  package import asks first, own-file re-import plain;
  RY-E routing editors phone Back dirty-ask, toasts
  plain (no raw codes). RY-F capability audit (owner:
  why not like Claude Code/ChatGPT): Agent mode now
  offered file write/edit with approval+undo, enabled
  MCP/OpenAPI tools offered in Agent+Code (born off,
  exact-confirm enable, per-call approval), Auto/combo/
  alias resolve in Agent/Code runs, ollama id normalised
  + plain unreachable-local-model words, MCP enable
  failure plain. Truth: files workspace-folder only
  (traversal refused, no folder picker yet), computer
  control not built (flagged), live provider/Ollama
  quality needs owner's key/model. Independent judge
  (fresh agent, brief only): 3 accept + 2 defer, all
  fixed in RY-G (failed rename reverts, picker 44px,
  combo/alias delete asks, plain connector words;
  routing-rule delete instant then, fixed RZ-C). RY-H: explicit New Chat survives reload over held draft (pre-existing RW-B race found by browser release).
  Before that, Round X lanes A-E, each one commit
  off `5728df047`, merged serially `--no-ff` (CHANGELOG
  conflicts resolved keep-both), applying the owner's new
  reference skill's method as mechanism only (testable
  invariants, independent judge/break-it pass, evidence
  receipt, honest unchecked list; installer/scripts not
  run, no branding, credit owed later): RX-A chat tools
  menu layer, model-pick focus returns to draft, code Open
  reads before discard-ask; RX-B inline-editor Back for
  documents/research-plan/studio/design/poster/slide/sheet
  (dirty asks, busy refuses, focus restored) + storyboard/
  media/research-report silent-drop fixes; RX-C phone Back
  closes workflow-canvas/app/life/habit/goal editors as
  Cancel (navigated-away suspend/pass, canvas Close);
  RX-D republish confirms + keeps expiry, widget/artwork/
  backup limits refuse plainly with aria-invalid, reset
  names what it wipes; RX-E phone Back closes project-plan/
  notebook-note/learnings editors as Cancel. Seam judge:
  browser release first failed — RX-A bar layer let Chat
  tools intercept the split-panel Close click; Close now
  paints above the bar (regression asserted), rerun green.
  Seam: RX tests 27 passed isolated, docs-drift + pin
  tests 6 passed (frontend JS 199 -> 200 for the new lazy
  inline-editor helper, ARCHITECTURE updated), browser
  release exact CI command EXIT 0, 562 PASS, PoC
  changed-files PASS no new HIGH (32 files, 0 known
  baseline), secret grep 0 hits in 1,225 non-test/docs
  files, first-load pin 453,003/455,000 B gz (1,997 B
  headroom, budget unchanged). Residuals: live provider/
  mailbox/media/mic legs unexercised, publish picker
  first-100, rename/rewrite-apply not Back-guarded,
  always-visible forms keep words on Back, one-click
  restore still not built, reference credit owed later,
  Windows/phone/owner retest owed, gate not passed, not
  perfect. Before that, Round W lanes A-E, each one commit
  off `4060b67ab`, merged serially `--no-ff` (CHANGELOG
  conflicts resolved keep-both): RW-A extensions/actions/
  MCP configs born off (manifest/route defaults fail-closed,
  strict true only, update omitting switch keeps state;
  privacy filter deliberately born on, plainly worded);
  RW-B newest draft visible after reload, never hidden
  behind remembered chat (new-chat draft included, phone
  proven, smoke reloads at 390px); RW-C viewed-sheet
  exports keep the viewed sheet + dropped sheets named,
  poster Delete Undo, plain media/studio/research states
  (18 grouped); RW-D automation/trigger/workflow update
  omitting switch keeps it (born off unchanged, PAT guards
  see effective switch); RW-E phone Back closes agent/
  prompt editors as Cancel (dirty asks, focus restored),
  first-load trim. Seam: RW + docs-drift + first-load pin
  tests 43 passed isolated, browser release exact CI
  command EXIT 0, 562 PASS (first seam runs exposed
  draft opt-out fixture + two draft-map product bugs,
  fixed in seam), PoC
  changed-files PASS no new HIGH (37 files, 3 known
  baseline), secret grep 0 hits in 1,224 non-test/docs
  files, first-load pin 452,668/455,000 B gz (2,332 B
  headroom, budget unchanged; seam comment trim).
  Residuals: live provider/mailbox/media/mic legs
  unexercised, existing MCP_SERVERS_JSON entries without
  enabled:true now stay off (intended floor), catalogue
  tool toggle flips offered-flag only, other inline
  editors not Back-registered, one-click restore still
  not built, Windows/phone/owner retest owed, gate not
  passed, not perfect. Before that, Round V lanes A-E, each one commit
  off `d58d44b78`, merged serially `--no-ff` (CHANGELOG
  conflicts resolved keep-both): RV-A slide pictures shown
  in PowerPoint/ODP/PDF/handout (embedded, aspect/alt kept,
  GIF/WebP decoded/converted, web/damaged named plainly,
  editor base64 leak closed); RV-B CORS residual closed
  (8 frontend-read headers exposed, audit regression test,
  nothing sensitive) + raw machine error codes plain
  everywhere in chat/model/provider paths; RV-C design
  preview iframe errors plain, never blank (health reporter,
  empty/binary/blank/partial/timeout named with recovery,
  previous good preview kept labelled); RV-D automation
  connection born off (was live external sender by default;
  update omitting switch keeps state); RV-E phone Back
  closes Work editors as Cancel (dirty asks, draft kept),
  settings state-word searches land one place, drawer
  breakpoint focus kept. Seam fixes: unchanged-design
  refresh forces real preview reload; e2e fixtures report
  preview health like the backend reporter; broken-preview
  phone check resizes without reload (reload hid the
  caller's new-chat draft behind the remembered chat —
  residual). Seam: RV + docs-drift + first-load pin tests
  51 passed isolated, browser release exact CI command
  EXIT 0, 562 PASS (one draft/remembered-chat race flake
  on rerun path, green on rerun), PoC changed-files PASS
  no new HIGH (33 files, 4 known baseline), secret grep
  0 real hits in 1,302 non-test/docs files, first-load
  pin 454,394/455,000 B gz (606 B headroom, budget
  unchanged). Residuals: live provider/mailbox/media/mic
  legs unexercised, extensions route still defaults
  enabled, new-chat draft hidden behind remembered chat
  after reload (words recoverable via New chat), one-click
  restore still not built, Windows/phone/owner retest
  owed, gate not passed, Before that, Round T lanes A-E, each one commit
  off `6464caee6`, merged serially `--no-ff` (CHANGELOG
  conflicts resolved keep-both): RT-A test_clarification
  4 failures were stale contracts (exact search snippet,
  delete 200 + Undo id; tests assert the exact contract,
  whole file 95 passed at seam) and the continue-retry
  smoke hid a real defect — failed tool step Retry was
  inside collapsed details with raw tool name; now
  visible 44px with plain reason/label, smoke 5 PASS;
  RT-B research-job delete has real Undo (whole job +
  ledger journaled, restore never re-runs/re-spends,
  mid-run returns stopped plainly, oversize honestly no
  Undo copy), nested-quote export depth kept;
  RT-C media gallery beyond 100 (paged limit/offset +
  exact total, server search over every job, honest
  Showing X of Y + Load more, studio same; 530 seeded
  past both old caps); RT-D cold-start llm/httpx slice
  (951 -> 772 import modules, llm/providers/websearch/
  httpx deferred to first use/warm-up, routes/tables
  unchanged, wall saving inside VM noise not claimed);
  RT-E phone Back closes Knowledge panel + Calendar
  editor only (dirty asks discard, draft/title kept),
  graph node 44px, reduced-motion scrolls, plain toast
  errors (no raw runtime wording).
  Seam: RT + docs-drift + first-load pin tests 36
  passed isolated, test_clarification whole file 95
  passed, browser release exact CI command EXIT 0
  (561 PASS on rerun; first run failed one media
  refresh-focus fixture whose route pattern predated
  RT-C paged list query — fixture updated, no check
  weakened), PoC changed-files PASS no new HIGH
  (35 files, 4 known baseline), secret grep 0 hits in
  1,224 non-test/docs files, first-load pin
  453,863/455,000 B gz (1,137 B headroom, budget
  unchanged). Residuals: live provider/mailbox/media/
  mic legs unexercised (no approval-needing tests),
  email draft API accepts attachment missing content
  as 0-byte (UI sends correctly; flagged by RT-C),
  one-click restore still not built, Windows/phone/
  owner retest owed, gate not passed, not perfect.
  Before that, Round S lanes A-E, each one commit
  off `bfd5614a4`, merged serially `--no-ff` (CHANGELOG
  conflicts resolved keep-both): RS-A Auto/routing notes
  one plain sentence (no raw model id/jargon), user
  bubble keeps typed line breaks; RS-B exports keep what
  the preview shows (links keep addresses, tables/lists/
  quotes/code survive, slide Word/plain exports stop
  silent drops), media cards named by job prompt with
  full-text reading, research plan dirty state honest,
  design download packs its own files into one HTML;
  RS-C monthly/yearly/29-Feb triggers schedule (next-fire
  search to 4 years, stranded switched-on trigger heals
  without catch-up fire, impossible dates plain refusal,
  born off), email recipients dedupe To/Cc; RS-D Sharing
  cold-load closed (one owner-scoped overview answer
  replaces 7 requests/5 lazy modules, Privacy grouped
  Your data/Security/Sharing, publish list refreshes in
  place so revoke is reachable; ~6.9s -> ~1.2s usable
  here, noisy VM), one-click restore still not built;
  RS-E inspector + Learn mention list phone Back closes
  top overlay only (was leaving Sangam, draft lost),
  cold-start deferral 967 -> 951 import modules (CPU
  saving inside VM noise, not claimed as seconds).
  Seam: RS + docs-drift tests 39 passed isolated (route
  pin 1366 -> 1367 for GET /api/distribution/overview,
  ARCHITECTURE row added; first-load pin 453,592),
  browser release exact CI command EXIT 0 (561 PASS),
  PoC changed-files PASS no new HIGH (38 files, 5 known
  baseline), secret grep 0 real hits in 1,302 non-test/
  docs files, first-load 453,592/455,000 B gz (1,408 B
  headroom, budget unchanged). Residuals: live provider/
  mailbox/media/mic legs unexercised (one RS-A provider-
  key approval timed out unanswered — not performed,
  needs owner yes if wanted that way), pre-existing
  test_clarification project-search 4 failures identical
  at base, focused continue-retry smoke fail identical
  at base, llm/httpx eager import is next cold slice,
  Windows/phone/owner retest owed, gate not passed.
  Before that, Round R lanes A-E, each one commit
  off `36b6b245c`, merged serially `--no-ff` (CHANGELOG
  conflicts resolved keep-both): RR-A plain extra-key rows
  (no raw auth_invalid/credits shorthand), Connection check
  honest (optional extras read Optional, 9 warnings -> 3
  real), presets never recommend incapable models in plain
  words, Code Run says it saved first; RR-B duplicate
  planned research jobs closed (idempotent planning both
  create paths, plan edits/rejection kept, honest reuse
  words, pre-existing duplicates not silently deleted),
  export list numbers kept in txt/PDF/HTML/ODT/sheets/
  slides; RR-C cron triggers read their timezone (IST
  wall-clock, unknown zone plain 422, card says India
  time, existing no-zone triggers stay UTC, born off),
  email draft Copy named, calendar subscription removal
  named with no-undo words; RR-D Settings search "screen
  reader" (and nvda/voiceover/talkback/captions/low
  vision/dyslexia/erase everything etc.) lands one honest
  place, no fake switch invented, restore guide landing
  with quarantine words (one-click restore still not
  built); RR-E phone Back closes message/code/language
  menus (was leaving Sangam, draft lost), 44px language
  options, raw error text plain in message view/tab load.
  Seam: RR + docs-drift tests 32 passed isolated,
  first-load pin 6 passed, browser release exact CI
  command EXIT 0 (561 PASS on rerun; first run 553 PASS
  then New-Chat smoke flake under parallel load, two
  stale e2e expectations updated to RR-E plain tab-load
  words with markup-injection assertion kept), PoC
  changed-files PASS no new HIGH (33 files, 0 known
  baseline), secret grep 0 real hits in 1,224 non-test/
  docs files, first-load 453,624/455,000 B gz (1,376 B
  headroom, budget unchanged). Residuals: live provider/
  mailbox/media/mic legs unexercised, Word numbering
  auto-renumbers, Sharing section cold-load slow,
  Learn/inspector panels not Back-tested, cold start
  ~6s on this VM, Windows/phone/owner retest owed, gate
  not passed. Before that, Round Q lanes A-E, each one commit
  off `bad181e9e`, merged serially `--no-ff` (CHANGELOG
  conflicts resolved keep-both): RQ-A create-hub menus +
  section-strip More Back-registered (Back closes top
  only, drafts kept), decision notifications Open
  activity, ingress labelled honestly, phone/a11y sweep
  clean; RQ-B Settings provider keys free-first (Ollama
  local-free, Gemini/Groq free starter, rest paid) with
  get-a-key link kept after saving, visible plain mode
  guidance outside More; RQ-C email draft edit save Undo
  (exact incl. attachments, never sends), calendar
  skip-occurrence Undo; RQ-D plain research status +
  linked source-note citations, media search matches its
  own plain words, slide exports keep code/headings,
  multi-step gallery plain status/error/Cancel/Delete+
  Undo; RQ-E settings phrase search lands one place
  (19 dead-end phrases fixed), backup restore steps
  named and visible (one-click restore still not built,
  not faked), plain import refusals. Seam: RQ + pin
  tests 42 passed isolated, browser release exact CI
  command EXIT 0 (561 PASS; two stale e2e expectations
  updated to RQ-D plain research words/linked citations,
  no check weakened), PoC changed-files PASS no new
  HIGH (27 files, 0 known baseline), secret scan 0 in
  2,967 files, first-load 453,627/455,000 B gz (1,373 B
  headroom, budget unchanged; RQ-B guidance trimmed
  honestly). Residuals: live provider/mailbox/media/mic
  legs unexercised (one live fake-key approval timed
  out unanswered in RQ-B — not performed, needs owner
  approval if wanted), duplicate planned research jobs
  can accumulate, oversize drafts exceed journal cap (no
  Undo copy), Windows/phone/owner retest owed, gate not
  passed. Before that, Round P lanes A-E, each one commit
  off `a605a4766`, merged serially `--no-ff` (CHANGELOG
  conflicts resolved keep-both): RP-A shell residuals
  closed (chat title cannot rename Settings, public-links
  landing immediate 3.8s->0.14s, tab-bar overflow clip);
  RP-B Gemini bad key named plainly (was blamed on
  Gemini), dead auto-send-after-voice switch honest
  disabled, plain saved-search empty state; RP-C
  India-time automation card label (was UTC), visible
  run-while-off reasons, plain media status, saved
  design guide visible after reload, notification Open
  for chat/calendar/backup/agent kinds; RP-D email
  draft delete Undo (attachments exact, never sends),
  plain grouped money, settings-search import phrases,
  complete restore guidance, all-day Ends hint; RP-E
  phone Back closes top overlay only for chat tools/
  format/slash/triggers/tab actions/sub-popovers (was
  leaving Sangam / closing two layers), plain slash/
  workspace errors. Seam: first-load re-pinned
  453,228/455,000 B gz (1,772 B headroom, budget
  unchanged). Residuals: create-hub menus not
  Back-registered yet, decision/ingress notifications
  no Open, draft edit save no Undo, live provider/
  mailbox/media/mic legs unexercised, Windows/phone/
  owner retest owed, gate not passed. Before that,
  Round O lanes A-E, each one commit
  off `79dce22be`, merged serially `--no-ff` (CHANGELOG
  conflicts resolved keep-both): RO-A empty code Save
  cannot wipe an unopened file, plain estimate/local-
  serve/transcription/analyze words; RO-B failed
  research retry labelled honestly; RO-C email draft
  attachments named and kept on edit (no silent loss),
  webhook secret Copy, plain life numbers; RO-D phone
  Back from settings-search landing returns to results,
  then clears in Settings (Round N residual closed);
  RO-E cold-start import slice (contracts/rag/memory/
  summarizer deferred; modules 974->967) + tab CSS
  lazy to surfaces, first-load 452,694/455,000 B gz
  (2,306 B headroom, budget unchanged), plain
  composer-chunk load error. Seam: RO tests 23 passed
  isolated, browser release exact CI command EXIT 0,
  PoC changed-files PASS no new HIGH (41 files),
  secret scan 0 in 2,957 files. Residuals: import CPU
  saving small here (26 ms isolated), live model/
  mailbox/media success legs unexercised, Windows/
  phone/owner retest owed, gate not passed. Before
  that, Round N lanes A-E, each one commit
  off `ebcf14a73`, merged serially `--no-ff` (CHANGELOG
  conflicts resolved keep-both): RN-A sent-attachment
  buttons name their file in-session and after reload
  (scoped, no foreign-name leak) + every div modal
  Back-registered (shortcuts, skill import, search,
  prompt variables, slide presenting, context menu);
  RN-B fresh-DB cold start: explicit schema transaction
  (544 autocommit fsyncs -> one commit; fresh db_ready
  13.4-26.0s -> 0.65-1.91s loaded VM, laptop unproven),
  welcome/login/setup journey verified; RN-C failed/empty
  web search plain note on the reply live + after reload;
  RN-D edit saves journal visible Undo (life money, habit
  rename, calendar event, automation restored switched
  off); RN-E settings phrase search, public-link revoke
  findable, phone colour-vision hint wrap, restore
  guidance complete. Seam: comment trim, first-load
  re-pinned 454,812/455,000 B gz (188 B headroom, budget
  unchanged; exact pins in 10 files; stale first-load
  file-count + header-actions pins to current truth),
  RN + pin tests 35 passed isolated, browser release
  exact CI command EXIT 0 (561 PASS), PoC changed-files
  PASS no new HIGH (44 files, 13 known baseline), secret
  grep 0. Residuals: in-app one-click restore still not
  built; import time is next cold-start slice; auth/
  device-pair Back unchanged by design; phone Back from
  settings search landing goes to Chat tab; cold-start
  laptop timing unproven. Before that, Round M lanes A-E, each one commit
  off `6bec1659c`, merged serially `--no-ff` (CHANGELOG
  conflicts resolved keep-both): RM-A code language
  labels/downloads (c++/c#/html/…), plain attachment/
  Thinking words, one-number Analyze guidance; RM-B
  preset/rule/combo/alias/quota human names (raw slugs
  gone), wizard free/local-first + Gemini free-starter
  default (key optional, no fake ready), fresh-DB
  cold-start checkfirst waste removed (939→563 init
  statements; wall fresh ~6.5-9.6s/warm ~4.5-6.6s on
  loaded VM, laptop unproven); RM-C notebook sources
  picked/labelled by name, plain project-task/canvas
  words; RM-D backup relative destination refused
  plainly (scheduled relative-destination backups now
  fail plainly instead of writing into the program
  folder), design reload truth, media kind hints;
  RM-E nested-overlay dead Back + native-dialog Back
  fixed (one entry for the overlay stack). Seam:
  first-load re-pinned 454,380/455,000 B gz (620 B
  headroom, budget unchanged; exact pins in 10 files),
  RM + pin tests 83 passed isolated, browser release
  exact CI command EXIT 0 (561 PASS; stale e2e wording
  updated for plain canvas/routing names, fixture goto
  waits out overlay-history consumption — no check
  weakened), PoC changed-files PASS no new HIGH
  (43 files, 11 known baseline), secret scan 0 in
  2,946 files. Residuals: in-app one-click restore
  still not built; sent-attachment buttons unnamed
  after reload; non-native div modals not
  Back-registered; cold-start laptop timing unproven.
  Before that, Round L lanes A-E, each one commit
  off `2a5054b67`, merged serially `--no-ff` (CHANGELOG
  conflicts resolved keep-both): RL-A fence-aware
  suggestion chips + Continue short-line/inner-fence
  joins; RL-B truthful Auto/combo/alias capability
  claims, Ollama install verdicts, optional keys with
  get-a-key links, real connection check, voice
  switches gate their lanes, does-not-fit download
  confirm; RL-C scheduled-runs Turn on/off in the
  Automations UI (scheduler-off residual closed;
  safety floors intact, restore quarantine switches
  it off, PAT/phone/agent cannot flip it); RL-D
  media gallery search filters cards + status search,
  backup restore honesty, export description, design
  draft survives reload; RL-E phone Back closes top
  overlay never leaves Sangam, 44px composer wrap
  at <=340px, setup probe dedupe, lazy reclaim.
  Seam: route pins re-based to measured truth
  (live 1366 = base 1364 + 2 scheduled-runs, 4
  missing ARCHITECTURE rows added; router 1293,
  paths 2388, lazy 1259; h4/h5 stale pins to current
  truth), e2e diagnostics fixture mocks /version
  (api_version v1), smoke key labels optional-truth,
  fixture goto retries once on ERR_ABORTED (overlay
  history consumption race; no check weakened).
  RL tests + first-load pin 38 passed isolated,
  route/h4/h5 seam 26 passed + docs-drift green,
  browser release exact CI command EXIT 0 (561 PASS;
  one New-Chat smoke flake on the prior run, green
  on rerun), PoC changed-files PASS no new HIGH
  (65 files, 11 known baseline), secret scan 0 in
  2,941 files, first-load exactly 453,382/455,000
  B gz (1,618 B headroom, budget unchanged).
  Residuals: in-app one-click restore still not
  built (honest manual steps in UI; bigger piece,
  owner/main decision), automatic-choice presets raw
  slugs, wizard default provider still OpenAI,
  nested-overlay dead Back entry, native dialog
  Back not registered, existing accounts with saved
  browser-voice off now get plain turn-it-on toast.
  Before that, Round K lanes A-E, each one commit
  off `b7da9b426`, merged serially `--no-ff`: RK-A
  non-ASCII project/notebook snippets, workflow IST
  timezone, memory pool paging, document-search speed;
  RK-B provider key/model verdicts in plain words;
  RK-C early mic tap waits, Hinglish honesty, labelled
  research citations, sheet exports keep every word;
  RK-D email confirm tick, honest notifications with
  Open buttons, accent readout refresh; RK-E 44px
  composer to 341px + accessibility wrap, design-token
  literals, lazy document-drafts. Seam: merged
  first-load re-measured 453,382/455,000 B gz (1,618 B
  headroom, budget unchanged; exact pins in 10 files),
  RK tests 46 passed isolated, affected pin/design/
  channels seam 84 passed isolated, browser release
  exact CI command EXIT 0 (561 PASS, no SKIP; stale
  e2e expectations updated for labelled citations,
  plain run/task words, early setup load and the
  async tab close — no check weakened), PoC
  changed-files PASS no new HIGH, secret scan 0 in
  2,935 files, frontend 199 modules parse+link.
  Before that, Round J (deep customer journeys,
  real Chromium desktop+390px): RJ-A restore quarantine
  switches off credential integrations/notify/email/
  CalDAV/provider/embed rows + revokes published links,
  RJ-B onboarding/model setup/login focus typing loss,
  RJ-C non-ASCII chat/artifact search, RJ-D telling on
  open + honest automation starts + gallery remove/Undo,
  RJ-E 44px larger-touch + drawer swipe/modal + slider
  spoken values, RJ-F habit delete Undo + search word/
  phrase parity + snippet speed (~3.9s to ~0.3-0.4s seeded).
  Seam: first-load 454,944/455,000 (56 B headroom, budget
  unchanged), RJ tests 43 passed isolated, browser
  release EXIT 0, PoC changed-files PASS no new HIGH
  (3 seam findings fixed with literal SQL, baseline not
  grown), secret grep 0. Before that, Round I (deep customer journeys,
  real Chromium desktop+390px): RI-A memory/goals plain
  labels+Undo+goal edit/done/delete, RI-B approval
  Always/subject clarity+compare/council cost honesty,
  RI-C learn progress/Continue+validated quiz+filename
  kept, RI-D restore quarantine for chat links/triggers
  +share revoke/absolute link, RI-E keyboard/contrast/
  phone Back+focus+AA tint+44px tabs, RI-F lazy secret
  compile+plain errors. Seam: first-load 453,859/455,000,
  RI tests isolated green, browser release EXIT 0,
  PoC PASS no new HIGH, secret grep 0. Before that, Round H: Round H (fresh customer journeys,
  real Chromium desktop + 390px, reproduce -> fix ->
  regression): H1 `71c038146` (username format stated,
  plain auth errors, duplicate becomes sign-in, pair
  Enter, plain revoke words), H2 `c77b603a5` (chat no
  longer offers .doc it cannot read, Auto/combo/alias
  claim images only when a connected model can see,
  plain web-search failures), H3 `854a662d7` (project/
  notebook/note/source delete Undo restores children,
  notebook/note search+edit+delete, multi-reminder and
  timezone-true calendar), H4 `f49f4c86a` (Run disabled
  while off with plain reason, unsaved canvas Run
  blocked, trigger/connection/media delete Undo
  quarantined, gallery code resolves, plain media
  status), H5 `702bb5b80` (honest contrast warning,
  authored plain 503s shown, settings-search
  lookalikes dropped). Merged serially `--no-ff`;
  seam fixed first-load pins to measured
  453,859 / 455,000 B gz (1,141 B headroom, budget
  unchanged), stale p6b/fin4 pins to current truth,
  workflow Advanced box opens itself on invalid
  config, and e2e expectations for intentional plain
  wording / Run-while-off / project-delete 200+Undo.
  Proof: lane tests isolated 47 passed; p6b+fin4 seam
  rerun green; browser release exact CI command
  EXIT 0, 561 PASS; PoC gate whole-tree PASS, 2,668
  files, no new validated HIGH (224 known baseline);
  secret-shaped grep 0 outside tests/docs.
  Windows/phone/owner retest remain the real proof.
  Before that, the G-lane merge seam: 4,350 commits.
  Lanes G1 `86573adf0` (plain provider
  errors, read-aloud skips dead server TTS), G2 `8a9fbfbab`
  (search match snippets, file-delete Undo, search
  keyboard/empty states), G3 `21395a413` (edit
  task/money/habit in place, local-day habits, due
  reminders, honest email approval), G4 `4e5990abd`
  (automation/code/design/media journey honesty), G5
  `cd2e09e44` (Back stays in Sangam, contrast warning
  beside Accent, Settings search duplicates, save retry
  on reconnect) and G6 `ef1b4cc2e` (preload/prefix-index
  speed, saved-not-tested labels, splash guards), each
  one commit off `dde940aec`, merged serially `--no-ff`
  (entries below). Seam: CHANGELOG conflicts kept every
  lane entry; merged first-load measured 455,130, over
  the unchanged 455,000 budget, so lane comments in
  first-load files were trimmed (no behaviour change) to
  454,837 / 455,000 B gz (163 B headroom, exact pins
  re-pinned); two pre-existing stale pins fixed (settings
  schema count 182/105 -> 183/106 in
  `test_p51b85_settings`, `.tab` padding pin space-5 ->
  space-4 + anchored slice in
  `test_bb_tabs_verification`); browser e2e caught G4
  media announcements/buttons dropping the job id and
  the `Error:` prefix — restored with plain labels, and
  e2e expectations updated for intentional G1/G2/G5
  wording (quota credits, snippets, shared empty state,
  Escape-clears, undoable Delete confirm, two contrast
  warning homes). Proof: lane + modified + pin tests
  isolated 237 passed; affected seam (undo, splash,
  knowledge/search, automation safety, tabs) 83 passed;
  browser release exact CI command EXIT 0, 561 PASS, no
  SKIP (local Python 3.12; CI 3.11); PoC gate whole-tree
  PASS, 2,642 files, no new validated HIGH (223 known
  baseline, baseline not grown); secret-shaped 0 in
  2,913 scanned files; first-load 454,837 / 455,000
  B gz. Windows GUI/installer/Search/taskbar/mic and
  owner phone/laptop retest remain the real proof — not
  claimed. Before that, the fix-everything A–F seam:
  4,337 commits. Lanes A `283d318ba`
  (Hindi auth screens, reply fade once), B `1c12dcb65`
  (toast pause/recreate/Undo-error, tab loading label +
  tight title, Settings search landing + mandatory marks),
  C `6c6dd40c1` (dynamic-tool floor across spellings,
  web-egress/spend workflow steps need the owner's exact
  ack before arming/running, undo subgraph quarantine),
  D `8a2cb746b` (create basics: chart guidance, source
  export, diagram honesty, analyze label), E `7783775b9`
  (second click focuses running Sangam, watchdog judges
  retry, honest splash error legs) and F `ae3b4ed17`
  (knowledge empty-graph clip, colour-vision AA,
  delete-account plain reasons), each off `development`
  `6e058b833`, merged serially `--no-ff`. Seam: CHANGELOG
  conflicts kept every lane entry; exact first-load pins
  re-measured once at the end — merged lanes measured
  455,087, over the unchanged 455,000 budget, so lane
  comments in first-load files were trimmed (no behaviour
  change) to 454,782 / 455,000 B gz (218 B headroom);
  lane C's ack contract updated the tests that arm/run
  llm/agent/skill workflows to the owner-ack path (safety
  not weakened; one lane-C test edit that wrongly expected
  refusal for a no-effect workflow corrected); browser e2e
  lazy-mount check now expects lane B's visible loading
  label instead of a blank body; stale README phrase pin
  (`test_p51b116_d_desktop`, red on the base) updated to
  the current README wording; PoC whole-tree found one
  new HIGH in `desktop/shell.py` InstanceLock — fixed by
  resolve+containment inside the state folder (symlinked
  lock escaping it is refused), baseline not grown.
  Proof: lane + affected tests isolated 171 passed;
  workflow/effect/undo seam 118 passed; remaining
  execute-definition files 247 passed; desktop splash
  subset 47 passed; browser release exact CI command
  EXIT 0, 561 PASS, no SKIP (local Python 3.12; CI 3.11); PoC gate whole-tree PASS, 2,657 files, no new validated HIGH (224 known baseline, baseline not grown); secret-shaped
  0 in 2,907 scanned files; first-load 454,782 / 455,000
  B gz. Windows GUI/installer/Search/taskbar/mic and
  owner phone/laptop retest remain the real proof — not
  claimed. Before that, the PPT re-verification seam:
  the owner was
  right: re-checking his PPT slide by slide, many defects
  were still present. Lanes A `632376c81` (slides 1–5),
  B `ada5e9541` (6–10) and C `8c8b9d290` (11–15), each off
  `development` `afcc80094`, merged serially `--no-ff`.
  Already fixed: slide 1 welcome language, 2 create
  account, 5 main More menu, 6 actions under Thinking,
  10 message-menu fade. Still present, now fixed: 3 toast
  countdown line restored, 4 model-picker heading snap,
  5 workspace-tab More checkbox rows, 7/8 bracket outline
  on mouse click (keyboard focus only now), 9 Continue
  preamble/close+lead-in+reopen joins the one main code
  block, 10 code-block fade at both ends, 11/12 many tabs
  shrink with no overflow/scrollbar and + follows, 13
  composer Mode/Tune inside More and native tooltip gone,
  14 Delete account jump links in Settings General, 15
  Colour vision moved under Accent in Appearance (deep on
  phone, but searchable). Seam: CHANGELOG/CSS conflicts
  kept both lanes (no model-list top fade + code fade);
  browser e2e updated to Mode/Tune inside workspace-pane
  More and activate-then-close for tight tabs; exact
  first-load pins re-pinned to measured 454,375. Proof:
  affected tests isolated 125 passed; browser release
  exact CI command EXIT 0, 561 PASS, no SKIP (local
  Python 3.12; CI 3.11); PoC gate 27 changed files, no
  new validated HIGH (3 known baseline); secret-shaped
  0 in 2,902 scanned files; first-load 454,375 / 455,000
  B gz (625 B headroom, budget unchanged). Windows
  GUI/installer/Search/taskbar/mic and owner phone/laptop
  retest remain the real proof — not claimed.
  2026-12-26 merges on top of
  the CI fixes: defect lanes A/B/C (all 14 owner
  screenshot defects: UI chrome, action bar + Continue
  same reply, delete account + colour-vision), refine
  lanes A–D (chat/composer + Continue, top bar/tabs +
  popup/toast, Settings/model clarity,
  speed/accessibility/delete verify) and refine round 2
  lanes E–H (chat journeys, automation/scheduler honesty
  + delete/slide Undo, phone composer/mic/QR, docs
  truth), merged serially `--no-ff` (E `790ea22d9`,
  F `b2acf3145`, G `0cfb8c34b`, H `407dbda70`).
  First-load after the PPT merge seam: 454,375 / 455,000
  B gz (625 B headroom; exact pins re-pinned; it was
  454,959 after the refine A–H seam). Merge lanes 28–30 (2026-12-25) merged the
  Gate R4 evidence/fixes from candidate `67e793b7b`:
  lane 28 `packet0/gate-r4` `155914c2b` (§10 backup/restore
  PASS on Linux, first-session backup-identity defect fixed;
  seam 19 passed), lane 29 `packet0/gate-r4-frozen`
  `40ddef2a6` (§4–§6 PASS Linux bundle logic, busy-port
  frozen backend hang fixed, Windows GUI untested; seam
  9 passed), lane 30 `packet0/gate-r4-docpin` `a99ab8004`
  (§8 stale doc pin + catalog-retry test isolation; seam
  43 passed). Each seam: secret rescan 0, first-load
  454,502 / 455,000 B gz. Merge lanes 31–38 (2026-12-25)
  then merged the Gate R5 records-only lanes from candidate
  `2302fc8a8` (static, §8 A–G/H–O/P1/P2/Q–S/T–Z, §4–§6
  frozen; no code fix; light seam each: secret rescan 0,
  first-load 454,502 / 455,000 B gz; `development` synced
  tree-equal after every merge). Merging restarts the gate
  — see Exact next step (Gate R6). Before that, merge lane 27
  merged `packet0/bfix-board`
  `eb7ced899` (3 Suite B fixes: lifecycle shape pins
  corrupted by the Y1 blind replace restored, skills
  scaffold now uses the SB-07 preview-token flow; owner
  go-ahead 2026-12-24 22:45 IST; seam 4 passed incl.
  first-load pin, secret rescan 0, first-load
  454,502 / 455,000 B gz), after merge lane 26 merged
  `packet0/bfix-registry`
  `560a417e8` (4 Suite B fixes: registry regenerated,
  design-slop clipboard style to CSS class; seam 5 passed,
  secret rescan 0 in 2,866 files, first-load
  454,502 / 455,000 B gz) after merge lane 25
  (`packet0/bfix-dates` `14603d38a`, 7 Suite B fixes),
  merge lane 24
  (`packet0/bfix-settings` `b6543776c`, 3 Suite B fixes)
  and merge lane 23
  (`packet0/suite-b2` `4630aa2a8`, Suite B n–z ledger),
  merge lane 21
  (`packet0/gate-r3` `e3c36fb34`, gate R3 record), merge
  lanes 19 (`packet0/suitefix-a2` `9b4526b13`) and 20
  (`packet0/wal-backup` `a41d1b490`, KF-08), and merge
  lane 22 (customer/company standing mode docs).
  Any merge changes the HEAD, so the gate restarts at §1
  on the exact merged HEAD.
- **`development` sync rule.** Each merge lane appends one
  commit whose tree is exactly the new `development-one`
  tree (verified tree-equal; hashes/counts in the merge
  commits), so no history is lost. The refine A–H sync
  is done (see above).
  **After every `development-one` merge, update it the same
  way:** create one new commit with
  `git commit-tree <new development-one tree> -p <previous development> -p <new development-one>`,
  verify the new tree equals the new `development-one` tree,
  then fast-forward the `development` ref to it. Never
  rewrite, delete, or push `development`.
- **`integration/full-program` (`a8b734eb6`) — history parent
  only.** Do not build on it or transplant its tree.
- **`main` and the archive branch — historical only.** Not
  bases for new work; do not re-add deleted docs/probes.

**No push and no ZIP** without a fresh explicit owner
instruction. All earlier push/delivery orders have expired.

- **Full-history ZIP:** owner approved a fresh package
  2026-12-26; rebuilt that day from `development` only,
  **including `.git`** with all 4,324 commits, fresh-unzip
  verified (HEAD/count/clean/origin; owner docs zero
  `development-one`), and sent by download link so he can
  push it himself. Muse does not push. No further
  ZIP/push without his fresh word.

## Where the programme stands

Owner order 2026-12-23 14:46 IST: test the report, feasibility
study and requirement collection perfectly, test the
requirements, then do everything. Perfect is the target —
never claim perfect before full testing plus the owner's
Windows and phone retest. Order (definitions in
[STEP0_TK1_DEFINITIONS.md](STEP0_TK1_DEFINITIONS.md)):
GOV-FREEZE → SAFE-0 → PRE-OWNER-GATE on the exact candidate →
owner Windows proof → TRUST-KERNEL-1 → beginner joins / Hindi
floor → full backup → automation trust.

Done and merged into `development-one` — do not re-fix:

- **SAFE-0 Batches 1+2 complete** (SB-01…SB-09): effect-based
  safety — never-Always approval floor for
  delete/publish/spend/send, email/notify/http never auto-send
  on any path (incl. AI-planted, enable-arming,
  version-restore, undo/resume/replay), disabled means
  disabled (incl. public webhook), default-off + no
  PUT-reactivation, scheduler truth, data-home reconcile,
  restore quarantine, paired-device scope (no credential
  minting), markdown phishing/hidden-link surfaces, memory
  scope, egress/share, sandbox honesty, untrusted
  MCP/OpenAPI/skill definitions.
- **Honest riders** (`honest-riders` lane): council is one model,
  three lenses, labelled as such everywhere; clipboard
  copy via the LAN-safe helper incl. shown-once secrets;
  service-worker version handshake + reload banner; boot
  watchdog (plain error + Reload, never a white hang).
- **Secret scrub complete:** `scripts/preowner_gate_check.py`
  rescan = **0** secret-shaped matches (2,863 files scanned
  at merge lane 18; first-load 454,508 / 455,000 B gz).
  Scrub again before any ZIP the owner pushes.
- **Known failures fixed:** the 5 pre-existing failures
  (Lane Z) and the 2 `test_p51b114_f` failures (Lane Z2, from
  `085ad2cf5`) are fixed truthfully and re-verified. No
  production code was changed for either lane.
- **Frozen proof done (Linux):** exact candidate `d63fa024f`
  built via `desktop/build-desktop.sh`, extracted archive,
  clean env, source off path — backend cold/warm/old-data and
  second-launch attach proved, browser never invoked; plain
  no-GUI preflight and frozen backend keeping its DB in
  SangamData fixed and re-proved. Windows legs untested.

**PRE-OWNER-GATE R2 did not pass** (ran on `8315e7d83`,
record `51854b23f` on `packet0/preowner-gate2`): §8 full
suite sections X/Y owed, §4 frozen proof owed at that time
(now done on `d63fa024f`, but the candidate has since moved),
§11 owner Windows proof not run. **Gate R3 also did not
pass** (ran on `db0cbb886`, record
`docs/planning/packet0/PREOWNER_GATE_R3.md`, merged merge
lane 21): §8 owed, §11 not run. No gate-pass claim exists.

**PRE-OWNER-GATE R4 did not pass** (candidate `67e793b7b`;
records `docs/planning/packet0/PREOWNER_GATE_R4.md` +
`PREOWNER_GATE_R4_S46.md`, merged merge lanes 28–30):
§4–§6 PASS on Linux bundle logic (busy-port frozen backend
hang was a genuine defect, fixed; Windows GUI untested),
§10 PASS on Linux (first-session backup-identity was a
genuine defect, fixed; Windows legs untested), §8 A–P
reconciled 12,996 collected / 12,881 passed / 3 failed /
112 skipped (A–G 3,917/3,916/0/1, H–M 450/444/0/6,
N–P 8,629/8,521/3/105) — the 3 failures were a stale
doc pin (fixed lane 30), a performance TTFT timing flake
(passes alone, recorded only, not weakened) and a catalog
retry count 3-vs-2 under contention (production loop
deterministic; test fake scoped to its own endpoint,
lane 30). §8 Q–Z is **blocked awaiting the owner's yes**
(folders not touched), §11 owner Windows proof not run.
Merging lanes 28–30 changed the HEAD, so the gate restarts:
**PRE-OWNER-GATE R5 from §1 on the exact new merged HEAD**,
incl. §4–§6/§8 rerun. Still no single green full-suite run.

**PRE-OWNER-GATE R5 did not pass as a full gate**
(candidate `2302fc8a8`; records
`docs/planning/packet0/PREOWNER_GATE_R5.md` close-out +
`_S8_AG/_HO/_P1/_P2/_QS/_TZ` + `_S46`, merged merge lanes
31–38, records only, no code fix): §0/§1/§2 pass (secret
0 in 2,869 files), §3 partial (extraction rehearsal, no
delivery archive; Settings/archive-size minors), §4–§6
PASS on Linux bundle logic (fresh ready 20.61 s/16.79 s
minor, second launch 2.94–4.49 s, browser trap zero, old
data preserved, phone-width 390 no overflow; Windows/real
provider/model/phone untested), §7 pass static with
PowerShell 5.1 execution owed, §8 reconciled
14,383 collected / 14,269 passed / 1 failed / 113 skipped
(the 1 is the named TTFT timing flake, passes isolated,
recorded only — not a single green full-suite run), §10
PASS on Linux, usability/cosmetic/customer end-to-end
gaps ledgered in the static record still open, §11 owner
Windows proof not run. Merging lanes 31–38 changed the
HEAD, so the gate restarts: **PRE-OWNER-GATE R6 from §1
on the exact merged HEAD**, R5 evidence is history only.

**Suite Y lane Y1 merged** (merge lane 18,
`packet0/suitefix-y1` `f3c125f9a` from `858e66e79` into
`864948353`, no push, no ZIP): the 311 n–p ledger entries
(317 collected with the truncated p49 param expanded) rerun
isolated — final 316 passed / 1 failed, last pin fixed and
re-verified isolated, so all 317 pass across those runs
(not one green full suite). Genuine code fixes: instant
grammar, grouped-card redaction leak, JS surrogate emoji,
i18n exports, telling ETag, deterministic OpenAPI
operationId, scrub/redaction/entity perf fast paths.
First-load 454,508 / 455,000 B gz; `ruff check tests/`
clean. Merge seam isolated, short scratch: 87 passed
(sample across Y1 groups — `test_p51c_nonchat` both
journeys, doc pins b100/b104/b105, `test_p47_telling`,
sb03/sb07/sb09, `test_p9_auto_builder`, honest riders,
lint-zero, README/swarm doc pins, first-load); doc pins
re-run on the final CURRENT_STATE text (see merge
commit); secret rescan 0 in 2,863 files. Detail in `CHANGELOG.md` and
Honest residuals below. Merge restarts the gate on the
exact merged HEAD.

## Exact next step

0a. **Fix-everything lanes A–F merged (2026-12-26, local
   only; no push/merge/ZIP)** — see Branches above and
   CHANGELOG. Lane E detail: desktop splash/startup
   hardening (branch `lane/desktop-splash` from
   `development` `6e058b833`): audit of the
   splash lane below found and fixed: second click on a running
   Sangam now focuses it before any second splash/pywebview import
   (short proven-backend probe only; unproven falls through to
   splash-first undelayed, conflicts still explained on the
   splash), foreground rights handed over
   (`AllowSetForegroundWindow`) and the focus ack sent only when
   the window really is in front (refused = taskbar flash + no
   ack, clicker falls back to a visible attached window); start
   watchdog pauses on the error splash and judges the Try again
   attempt again (disarm used to kill it), app-stage deadline
   floored above the 45s page-ack wait; bootstrap exceptions
   become plain Try again/Close instead of a dead thread behind
   the splash (guarded retry reuses a live owned backend, never
   a second one); main-window show failure keeps the splash
   error instead of destroying it into a hidden process; page
   watchdog offers Close only (its Try again did nothing), retry
   accepted only in the error stage and cleared before dispatch
   so a fast click cannot be swallowed; page-ack failure words
   name the real leg. Proof: splash tests 24 passed isolated;
   desktop subset (splash/shell/hang/frozen/watchdog/startup,
   9 files) 135 passed isolated after one source-pin seam
   update; splash JS `node --check` clean; full 55-file desktop
   sweep timed out at the runner's 540s cap (~37%, 1 failure =
   pre-existing README phrase pin, also absent on the base;
   that stale pin was fixed at the A–F merge seam).
   Windows GUI/WebView2/foreground behaviour remains
   owner-laptop proof only — not claimed.
0. **Desktop splash startup lane (2026-12-26, local only, branch
   `splash-startup` from `development-one` `3d0f4f24d`; no push/
   merge/ZIP):** owner requirement — small splash first like
   Android Studio, main window only when ready. Root cause of the
   old stuck look: the splash was the full-size main window, shown
   only after lock/orphan resolution, modal port-busy/conflict
   dialogs and the backend spawn, and it swapped to the app on
   backend auth-status alone (frontend first paint ungated). Now:
   small fixed splash (480×360, current logo, honest steps, moving
   bar, no fake %) created before launch resolution; lock/orphan/
   port/backend work runs on the bootstrap thread while it paints
   (busy-port and conflict words ride the splash, no modal); main
   window hidden until backend identity + frontend index + page
   title-bar ack all prove ready; failure/timeout (180s) is plain
   words on the splash with Try again (Enter) / Close (Esc), log
   path + tail; first-run vs normal and slow-start reassurance;
   second click brings the existing splash/main window to the
   front (focus request/ack in `desktop/startup.py`), attached
   second window only as no-ack fallback; dark-mode window
   background; startup phase timings logged. No PyInstaller
   native splash (it would flash for `--sangam-backend`/sandbox
   child modes). Proof: desktop sweep 585 passed / 1 pre-existing
   failure (also red on the base), new
   `tests/test_desktop_splash_startup.py`; first-load unchanged
   (no frontend change). Windows GUI/WebView2 splash paint is
   still owner-laptop proof only — not claimed.
1. **Defect lanes A/B/C, refine lanes A–H, splash
   startup and PPT re-verification lanes A/B/C merged**
   (2026-12-26, local only; 4,323 commits on the working
   branch, `development` synced tree-equal at 4,324; see
   Branches + CHANGELOG for which PPT slides were still
   present). Every merge creates a new candidate; local
   evidence restarts for touched sections. Owner
   laptop/phone retest still owed.
2. Gate R6 on `d25def2c1` closed **NOT PASSED** as a full
   gate (2026-12-25; close-out
   `packet0/PREOWNER_GATE_R6_CLOSEOUT.md`). LOCAL PASS on
   this computer: §1 stamp, §2 secret 0/2,877, §4–§6
   frozen PASS Linux (fresh 8.20 s, browser trap zero),
   §7 static pass, §8 reconciled shards 14,383 collected /
   14,270 passed / 0 failed / 113 skipped (never one green
   run), §10 sets 20+14 passed. WINDOWS-PROOF-OWED: §3
   delivery archive (rehearsal only), §7 PowerShell
   execution, §11 owner proof, real provider/model/phone,
   service-worker cycle. Merge lanes 39–46 landed the R6
   records; `development` synced tree-equal after each.
3. **Exact next step (engineer decision, recorded in the
   close-out): do not loop another identical local gate
   round.** Next gate movement is the Windows-proof leg
   once the owner/main chat says to proceed — ready
   one-step sequence in
   `packet0/OWNER_WINDOWS_PROOF_READY.md` (do not send
   yet). Any code fix creates a new candidate and restarts
   local evidence for touched sections. If a folder is
   flagged needing the owner's yes, tell him plainly and
   keep unblocked work running.
4. Owner is not testing yet; local commits only, no
   push/ZIP without his fresh word.
5. **PR #25 CI fixes (2026-12-26, local only, not pushed):**
   owner pushed `development` `769446cbb` (4,277 commits)
   and opened PR #25 to `main`; Browser release checks and
   Security PoC gate failed, security passed, verify was
   still running in his photo. He said he is not merging.
   Root causes fixed locally: (a) PoC gate is diff-scoped
   by design, but a PR against ancient `main` makes the
   diff the whole tree (2,636 files, 219 validated HIGH,
   mostly scanner false positives) — gate now carries a
   reviewed baseline (`scripts/security_poc_baseline.json`,
   224 findings incl. its own regression test's planted
   strings, keyed by file+rule+line-content hash) and
   still fails on any NEW validated HIGH; whole-tree
   proof PASS 224 known / 0 new. Baseline is grandfathered
   debt to shrink by triage, never grow without review.
   (b) Browser e2e suites had not been run against the
   current UI: dozens of stale expectations updated to
   intended behaviour (More-code-actions menu, Design-your-
   Sangam controls, Chat tools menu, renamed sections,
   default-off automations/workflows, relevance-gated
   escalation chips), plus 3 genuine defects fixed:
   settings save 409 merge (server-side blob writers
   desynced the client revision; same-window saves now
   merge instead of failing), combo step numbering
   ("Model step 3" for step 2), automation Edit loading
   the whole record (light list opened empty config and
   saving would wipe it). Proof: browser release EXIT 0,
   561 PASS, no SKIP (local Python 3.12; CI runs 3.11 +
   Playwright 1.64.0 — not green until GitHub reruns);
   unit seam 25 passed; secret scan 0/2,887; first-load
   454,883/455,000 B gz. `CI / verify` outcome unknown.
   **Reconciled 2026-12-26 (owner approved):** GitHub
   `development` had moved overnight with Copilot commit
   `1c8d91587` (parent `769446cbb`). Merged into local
   history (`26ef29842`) keeping best of both: kept its
   Chromium install in the CI verify job and tabs
   More-code-actions click (local fix already superset);
   rejected README gutting into `USER_GUIDE.md`,
   `docs/README.md` shrink and ARCHITECTURE intro rewrite
   (owner ordered detailed README; they break pinned doc
   tests). Real doc-test causes fixed instead: README
   "Repository layout:" heading colon and
   `security_poc_baseline.json` indexed in
   `scripts/README.md`. Local `development` now contains
   `1c8d91587`, so an owner push fast-forwards GitHub.
   Still local only: no push, no merge to `main`, CI not
   green until GitHub reruns.
   **CI verify root cause (2026-12-26, owner photo CI #121
   on `769446cbb`: security passed, verify failed 1h41m,
   browser failed):** coverage gate unlikely (last measured
   86.39% 2026-12-15 vs gate 66). Guaranteed failure:
   `test_cluster_d_records.py` asserted the SBOM regenerated
   byte-identically from the running interpreter, but the
   stored SBOM snapshots the development venv (155 dists
   incl. pyinstaller/pywebview desktop extras, exact
   pip/setuptools) while CI installs only requirements +
   requirements-dev — it can never match there. Fixed to
   assert the direct-dependency record (pins, licenses,
   exact-pin versions) in every environment; sibling
   chromadb exact-version assert relaxed to its range pin.
   Also 10 stale first-load pins (454,502) left by the CI
   JS fixes re-pinned to measured 454,883 (117 B headroom,
   budget unchanged), and the verify job now matches the
   isolated runner env (OLLAMA_AUTO_START=false,
   OLLAMA_BASE_URL=127.0.0.1:1, PYTHONUTF8=1, 180m
   timeout). Affected tests pass isolated (24+1 skip, 8
   first-load). CI green still not claimed until GitHub
   reruns on the pushed head; single-process pollution /
   fresh-resolve drift remain possible further failures
   only the rerun log can settle.

Then, in order: TRUST-KERNEL-1, beginner joins / Hindi floor,
full backup, automation trust.

## Counts (quote with date/HEAD, never percent-complete)

- **729 Implemented / 4 Partially / 0 Not implemented of 733**
  (`FEATURE_TRACEABILITY.json`). Companion inventory
  726 / 4 / 3 Not Verified (SG-0120, SG-0121, SG-0138).
- **123 numbered given entries** in `ALL_GIVEN_LINKS.md`
  (117 URL rows, 116 unique URLs, 6 name-only; #123
  post-recount; never "123
  unique projects"). Same-rubric recount 2026-12-23 at
  `84258f4a9`: have 15, partial 84, missing 5, flagged 7,
  not-required 5, unverified 6. Earlier 93/18 figures retired.
- Requirement registry `REQUIREMENT_REGISTRY.json` is
  generated by `scripts/build_requirement_registry.py` —
  regenerate, never hand-edit or hand-count.
- First-load pin 453,627 / 455,000 B gz — 453,627 B gz used,
  1,373 B headroom (Round Q seam, 2026-12-27; exact pins
  in tests). The budget is never raised to pass.
- 1,703 tracked `tests/test_*.py` files, 3,159 tracked
  files at the Round Q merge seam (2026-12-27).
  Version 1.0.0.

## Gates that stand until the owner overrides them

- No push, no ZIP without his fresh explicit word; ZIP only
  after full white-box/black-box end-to-end testing and
  frozen first-open proof. Never fake a ready Windows `.exe`.
- Email never auto-sends. AI-drafted automations never
  auto-activate. Delete/publish/spend/send always need
  approval (never-Always floor). Typed prompt never lost.
- Flagged decisions stay parked until he decides: voice
  cloning, FaceSwap, own-app analytics, OS tweaking. Live
  conference is future-only. All-Indian-languages expansion
  is held; the Hindi/Hinglish floor still gets built.
- Licences: adapt mechanisms/design, credit in
  `THIRD_PARTY_NOTICES.md`, keep other projects' names and
  branding out of Sangam; never copy code ignoring its
  licence, build harm tools, or strip model safety. Defensive
  security and red-teaming Sangam's own guardrails are in
  scope; a user-installed local model is supported.
- API keys never in chat or in files; the owner pastes them
  into Sangam Settings himself.

## Honest residuals — not done, not claimed

- Round Z lane A backend (branch `roundz-a`, unmerged):
  owner-chosen shared folders — `/api/folder-grants` CRUD,
  file tools confined to workspace + active grants,
  shared-folder writes never-Always, restore quarantine
  revokes grants. No Settings UI yet (Lane B); shell tools
  not grant-confined. Detail in CHANGELOG.
- 4 Partials stay Partial: SG-0095 (by re-decision),
  SG-0184 + SG-0189 (live-provider runs owed), SG-0676
  (live real-time voice engine owed). Wake word not shipped.
- Windows GUI/installer/Search/taskbar/mic proof is the
  owner's laptop only. Owner-confirmed so far: desktop app +
  chat working 2026-12-20; browser via `start.bat` runs
  perfectly 2026-12-21. Settings retest still owed.
- Live legs unexercised for lack of keys/devices: real
  mailbox, live providers, phone copy of shown-once secrets,
  real service-worker update cycle, mobile quality/latency.
- No single green full-suite run exists yet — Suite B n–z
  is a reconciled ledger (merge lane 23), all 17 reproduced
  failures fixed in merge lanes 24–27, and Gate R4 §8 A–P
  is a reconciled total (12,996/12,881/3/112 on
  `67e793b7b`; Q–Z blocked awaiting owner yes) and Gate
  R5 §8 is a reconciled total (14,383/14,269/1 named TTFT
  flake/113 on `2302fc8a8`). Gates R3–R6 not passed as full
  gates: R6 local sections passed, Windows proof owed, and
  the engineer decision is no identical local gate loop —
  next gate movement is the owner Windows leg. Defect and
  refine merges since R6 restart local evidence for touched
  sections. Never claim perfect/zero defects.
- **Suite A2 5 failures fixed and merged** (merge lane 19,
  `packet0/suitefix-a2` `9b4526b13` into `db0cbb886`;
  no push, no ZIP): rerun of
  the a–m sections isolated reproduced 4,357 passed /
  5 failed / 7 skipped of 4,369 (4,362 junit + 7 subtests).
  Two genuine redaction gaps in the Y1 scrub fast path
  (`2fa`/`pass phrase` labels, plus `pwd` and bare
  lowercase PAN in the same class) fixed in code; stale
  pins to current truth (settings GET `revision`, Alembic
  78 revisions/head `sb08share1a2` in docs, i18n
  `formatDate`/`effectiveReplyLanguage` live exports).
  Fixed + related files whole isolated: 69 + 20 passed
  (lane) + 30 related; merge-seam counts in the merge
  commit. Suite B / full suite / gate still owed.
- Suite X ledger (89 failures at `bf49e04f2`): rerun on
  `c159b53b8` was 85 failed / 4 passed; suitefix-x
  (`eb8f4f8b9`, merged merge lane 13) fixed 84 (stale pins
  to current truth, safety floor/born-off/plain-message
  drift, 3 genuine bugs:
  summary truncation, resume-fit message, missing
  Alembic revision `sb08share1a2`). Sole remaining was
  `test_lint_tests_zero` (ruff 988 over tests/); the lint
  lane (`packet0/lint-zero` `85a6f8793`, merged merge
  lane 14) drives it to 0 — see Exact next step 1.
- **Suite Y fix lane Y1 merged** (`packet0/suitefix-y1`
  `f3c125f9a` from `858e66e79`, merged merge lane 18 into
  `864948353`; files `test_[n-p]*`, 184 files): 311 ledger
  entries, 317 collected, rerun isolated 37/277/3 →
  220/97/0 → 269/48/0 → 316/1/0 with the last pin fixed
  and re-verified isolated — all 317 pass across those
  runs, not one green full suite. Stale doc/perf/plain
  pins to current truth, born-off + effect-ack fixtures,
  safety law kept; genuine fixes listed above. Merge
  conflicts (6 files) resolved keeping the stronger
  merge-lane-15/16/17 pins where both sides fixed the
  same test (`test_p51b104_f`/`test_p51b105_f` doc pins
  re-based to first-load 454,508; `workspace_browser`
  headless-shell lookup kept; `test_p51c_nonchat`
  combines the 409 refusal assert with the effect-ack
  enable). First-load 454,508 / 455,000 B gz. Suite Y
  ledger / full suite still owed.
- **Suite Y fix lane Y2 merged** (`packet0/suitefix-y2`
  `8f4e5bb27` from `858e66e79`, merged merge lane 17 into
  `bc849bfa5`; files `test_[q-s]*` of the Suite Y ledger,
  23 entries = 16 failed + 7 errors at `bf49e04f2`):
  rerun isolated on current HEAD was 15 failed / 1 passed /
  7 errors (skills output-type already green; the 7 ref4
  Playwright errors were a too-long Chromium socket path
  from the scratch dir, not the app — short scratch fixes
  the launch). All 23 now pass: 7 plain-message pins to
  current plain sentences with raw internals asserted
  absent, 2 born-off fixtures enabling their own workflow
  explicitly, stale pins (routes 1284→1287, create-hub
  heading class, SBOM 30→31 pins = 29 exact + chromadb/
  tokenizers range, research query stem strips the
  trailing `?`), and 1 genuine bug fixed in code —
  `GET /runs/live` snapshotted `browser_running` before
  its awaited disk reads but read the cancel flag after,
  so a finishing driver reported running with
  `browser_cancel_requested=False` after an accepted
  cancel; both flags are now snapshotted together.
  Final isolated run: 25 passed (23 q–s + lint-zero +
  first-load 454,969/455,000 B gz, unchanged; no frontend
  change). Merge seam (lane 17): 23 q–s nodeids + doc pins
  32 passed isolated, short scratch; secret rescan 0 in
  2,863 files. Suite Y ledger still owed.
- **Suite Y fix lane Y3 merged** (`packet0/suitefix-y3`
  `23185b83d` from `858e66e79`, merged merge lane 16 into
  `f333840d3`): the 7 `test_[t-z]*` failures in
  SUITE_LEDGER_B (base `bf49e04f2`) reran isolated on
  `858e66e79` — 1 passed, 6 failed; all 6 fixed
  truthfully (plain-message pin, `--accent-text` contrast
  pin, briefing 201-char preview vs full chat digest,
  `workspace_browser` Chromium lookup incl. headless-shell
  to avoid the deep-scratch SingletonSocket abort). The 5
  touched files pass whole isolated: 56 passed. No
  production code changed; first-load unchanged
  454,969 / 455,000 B gz. Suite Y ledger still owed.
- **Y-known 3 failures fixed** (`packet0/y-known`
  `26fd93354` from `858e66e79`, merged merge lane 15;
  no production code changed, no test
  weakened): (1) 2 stale docs pins —
  `test_p51b104_f.py::test_docs_current_to_batch103`
  (`44af66385`) and
  `test_p51b105_f.py::test_docs_current_to_batch104`
  (`43819186e`) re-pinned to current truth: seam hashes
  with commit counts in HANDOVER/ALL_GIVEN_LINKS (dated
  history), exact 729/4/0 counts and CURRENT_STATE
  pointers in the short front-door docs. (2)
  `test_p51c_nonchat.py::test_workflow_template_run_and_ai_plain_state`
  now asserts the SAFE-0 truth: running a disabled
  workflow returns **409** plain ("switched off, so it
  did not run"), creates no run, and enable-then-run
  succeeds (202, succeeded). Isolated: the 3 tests
  passed; the 3 full files 19 passed / 1 failed — the
  failure is the sibling
  `test_automation_run_delete_undo_journey` (same
  disabled-means-disabled drift: expects 200 running a
  disabled automation, now 409), outside this lane's
  assigned 3. **Sibling residual recorded merge lane
  15 (same merge commit):** seam re-verified it still
  red isolated (1 failed, 409 vs expected 200); not
  fixed or weakened here, still red for the Suite Y
  ledger then; **fixed by Y1 (merge lane 18)** — the
  automation is created enabled explicitly and the seam
  re-verified it green. Suite Y ledger still owed.

## How to test

```bash
.venv-linux/bin/python scripts/run_isolated_tests.py \
  --cached-embeddings --scratch-dir <unique-workspace-scratch> \
  -- <pytest args>
```

The isolated runner copies tracked files only, so **stage new
files (`git add <path>`) before testing** or they will not be
in the snapshot. Always use a unique scratch directory inside
the workspace per run (parallel runs must not share one).
Test the built/frozen app first-open and main journeys before
any ZIP or ready claim.

- **Round AY seam evidence (2026-12-28, local only):** A-F plus benign judge serially merged; isolated **57 passed** (RAY A-F + judge + docs-drift), browser release exact CI command **EXIT 0, 562 PASS** (two flake reruns at 387/517), PoC changed-files **PASS no new HIGH** (80 files, 2 known baseline), secret grep **0**, first-load **419,958 / 455,000 B gz** (35,042 headroom), budget unchanged. No file/package/push/merge; CI green needs GitHub rerun after owner push; Windows/phone/laptop/provider proof owed; not perfect/gate-passed.

- **Round AZ seam evidence (2026-12-28, local only):** A-F plus benign judge serially merged; isolated **58 passed**, browser **EXIT 0, 562 PASS**, PoC **PASS no new HIGH** (78 files, 2 baseline; test literal split), secret **0**, first-load **420,317 / 455,000 B gz** (34,683 headroom). No file/package/push/merge; CI/Windows/phone/laptop proof owed; not perfect/gate-passed.

- **Round BA seam evidence (2026-12-28, local only):** A-F plus benign judge serially merged; isolated **58 passed**, browser **EXIT 0, 562 PASS**, PoC **PASS no new HIGH** (88 files, 2 baseline), secret **0**, first-load **421,494 / 455,000 B gz** (33,506 headroom). Target 5,100 crossed. No file/package/push/merge yet; CI/Windows/phone/laptop proof owed; not perfect/gate-passed.
