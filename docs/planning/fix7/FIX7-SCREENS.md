# FIX7-SCREENS — 360/430/landscape/zoom hunt + mobile request diet

Branch `fix7-screens` from `430d5649` (FIX6 seam, phases STOPPED).
No new features/tools/functions/settings, counts unchanged
**729/4/0**, no new route/table/tool/step/tab/setting, no
migration, language held, flagged untouched, no merge, no push.
RESUME/CODEX heads are the coordinator's — not edited here.

## Method (black-box, real backend + Chromium, text-only)

Fix2–6 covered 390px CLS/overflow/targets deeply. New angles:
all 36 screens (30 tabs + sections) at **360×740, 430×932,
landscape 844×390, 640×900 (desktop 200% zoom), 1280×900**:
document overflow, clipped button/label text, 44px targets,
unnamed controls, aria-expanded vs visible region, duplicate ids,
horizontal scrollers, tiny text, small field text, raw
undefined/NaN/null. Plus per-screen API request count with
duplicate-URL detection on open and on reload (mobile latency),
typed words surviving tab switch away/back, grouped "More"
naming the active section. Static audit alongside: form buttons
without type, async submit handlers without a double-submit
guard, visible jargon.

Clean before and after: **zero document overflow and zero small
targets on all 36 screens at every width**, no page errors, no
duplicate ids, no raw junk, typed words kept on every field
tested, grouped More correctly names the active section
("More · Night work"). Two probe false positives were chased to
ground and excluded with reasons: the closed mobile drawer is
`inert` (correctly out of the accessibility tree), and the
"unnamed" Skills button is a `content-visibility:auto` card
below the fold whose `innerText` reads empty until scrolled to —
its text and name are real. The cw1 "clipped" headings are the
intentional screen-reader-only duplicate titles.

## Defects found and fixed

1. **Selected tab announced "collapsed" (P2, a11y).** Every
   top-level tab carried `aria-haspopup="menu"` +
   `aria-expanded="false"` for its right-click menu while
   `aria-controls` named the visible panel — `aria-expanded` is
   not a tab state, so screen readers got a selected tab that
   claimed to be collapsed. The attributes now exist only while
   the tab-actions menu is actually open, and closing removes
   both.
2. **Boot fired two requests twice (P2, mobile latency).** Every
   reload: `/approvals/strip` ×2 (the connect-time live
   `snapshot` event replayed the initial fetch through the
   forced-refresh pending slot) and `/settings/providers` ×2
   (providers-ready and models-ready subscriptions both
   refreshed the offline boundary). Snapshot now coalesces with
   an in-flight fetch; the configured-provider list is shared
   for 15s. Reload boot: 15 API requests, zero duplicates.
3. **Screen opens fetched the same list twice (P2).** Work:
   My agents + delegate picker both `GET /agents`. Media: two
   panels both `GET /media-edit/capabilities`. Each now shares
   one in-flight (media: 15s window) answer.
4. **Activity fired 12 requests on open (P2).** The Quality
   loop panel sits far below the fold yet loaded its module +
   4 requests eagerly. It now loads when it approaches the
   viewport (`IntersectionObserver`, 600px margin, plain-words
   placeholder reserves its place; no-observer fallback loads
   immediately). Activity open: no quality-loop requests.
5. **Code "Max steps" select overflowed its label at 360px
   (P3).** The global select min-width is 7rem; the label sized
   to the select's smaller width, so the select spilled 22px
   into the next control. Label/select now reserve the real
   width (178px, scrollWidth == clientWidth verified).
6. **Double-tap created twice (P3).** Pin-a-fact (Knowledge)
   and team mailbox send / board task had no in-flight guard —
   a double Enter/tap duplicated the fact/message/task. All
   three disable their submit button while saving, matching
   the guarded forms elsewhere. (Agent diary/import already
   carry idempotency keys; eval/calendar/automations already
   guard — audited, left alone.)
7. **Plain words (P3).** "Dry-run preview" → "Preview first
   (nothing installed)", "Install dry-run preview" → "Preview
   an install first", "Detect stack" → "Check my tools",
   "Stack suggestions" → "Suggested skills", crew "worktrees
   are created first" → "separate copies are made first"
   (+ "no worktree"/"re-ran in its worktree"), Image tab
   description "inpaint" → "repaint a part".

## Verification

- `tests/e2e/probe_fix7_screens.py` (new, standalone): baseline
  sweep 36 screens × 5 viewports found the defects above;
  targeted pins after fixes: grouped More label, tab ARIA
  clean, no unnamed Skills buttons, reload boot zero duplicate
  requests, Work/Media/Artifacts/Knowledge/Activity opens zero
  duplicates, Activity zero quality-loop requests, Max steps
  unclipped, typed words kept (5 fields) — **16/16 PASS**.
  Final 360+430 all-36 re-sweep after fixes: zero flags
  (no overflow/clipped/small/unnamed/aria/raw on any screen),
  16/16 checks.
- `tests/test_fix7_screens.py` (new static pins, 7) + fix2–fix6
  screens: **55 passed** (isolated, `/dev/shm/f7s` scratch).
  Tab bar + slop + fix6 speed + frontend perf: **40 passed**.
  Design-slop gate 0 FAIL / 1 WARN (pre-existing). JS syntax
  checked on every edited file.
- Full tabs 406 + smoke 155 not re-run in this batch —
  coordinator seam should re-run them.

## Remaining / honest leftovers

- Boot is still 15 API requests and Activity ~12 screen
  requests (agents/group-chats/presets/templates load with the
  Work destination even for Activity/Artifacts sections).
  Cutting those means restructuring destination mounts —
  bigger than a fix-round hunk; named here for the coordinator.
- Grouped section strips still scroll horizontally on phones
  (up to +629px of tabs behind a swipe at 360px). The active
  section is named by the More toggle and every tab stays
  reachable, but there is no visible scroll cue. Design call,
  not silently changed.
- `chat.js` carries one small hunk (defect 2, configured-
  provider cache) despite the avoid-chat-core guidance — the
  duplicate lived there; it is 12 lines beside the existing
  sequence guard.
- Owner laptop/phone retest still pending for everything;
  nothing here is claimed fixed for Abhishek until he retests.
