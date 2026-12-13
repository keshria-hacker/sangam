# P17-CAPABILITY — daily-driver gaps, no-AI first (2026-12-14)

Branch `phase17/capability`, base `4be7255a`. Counts 729/4/0 unchanged;
language held; flagged (voice cloning/FaceSwap/analytics/OS tweaking)
untouched; local only, no push, coordinator merges.

## Audit (checked in code before claiming a gap)

Already present, therefore NOT rebuilt: calculator + unit converter
(`life_routes`), money in/out records, QR encoder (pairing/TOTP only),
photo finishing incl. convert/resize (single image), local video/audio
editing (P16), office/diagrams/automation depth. Verified absent or
weak: PDF was text-extraction only; no JSON/CSV/XML tidy-or-check; QR
not available for arbitrary text/link/Wi-Fi; no password maker; money
records but no bill splitting/settle-up; no habit tracker; no focus
timer. These are the weekly "leave Sangam for a random website" jobs,
and every one is deterministic — the no-money/weak-laptop user is
served first, exactly per the standing direction.

## Landed (5 capabilities, Calendar page "Everyday tools")

1. **PDF tools** (`POST /everyday/pdf`, pypdf already a dependency):
   merge (order = upload order), keep-only-pages (`1,3-5`), rotate
   chosen pages 90/180/270, shrink (lossless stream recompression;
   if it does not help, the original is returned and the UI says so —
   never a bigger file pretending). Stateless: processed in memory,
   never stored, `no-store`. Caps: 20 files, 50 MB each; password-
   protected and damaged PDFs get plain-language 422s.
2. **Tidy or check data** (`POST /everyday/format`): JSON tidy/minify/
   check (error names line+column) and JSON→CSV; CSV check (ragged
   rows named), tidy, CSV→JSON; XML tidy/minify/check with DOCTYPE/
   ENTITY refused (XXE/entity-expansion safe). Stateless.
3. **Password maker + QR code**: password from `secrets` (OS CSPRNG),
   length/classes/avoid-look-alikes, entropy bits stated, never
   stored, and deliberately NOT an agent tool (a password must not
   land in a chat transcript — pinned by test). QR for any text/link
   or Wi-Fi joining code reuses the existing vendor encoder entirely
   client-side (text never leaves the device), with PNG download.
4. **Split a bill** (`POST /everyday/split`): people + expenses
   (each optionally shared by a subset), exact minor-unit (paise)
   math so balances sum to exactly zero, greedy settle-up transfers.
   Stateless. UI takes one expense per line (`Asha 900`,
   `Ravi 300 for Ravi, Meera`).
5. **Habits + focus timer**: owner-scoped habits (`habits` +
   `habit_checkins` tables, Alembic `p17cap1a2b3c` head, 64
   revisions) with tick/un-tick today (mistake-safe), streaks (today
   pending still counts yesterday's run), last-7-days dots; another
   account sees nothing and gets 404. Focus timer is client-side
   (5/15/25/50 min, pause/resume/reset, soft beep, nothing recorded).

Agent: one read-only `everyday_tool` (63 → 64 tools, allow-tier,
schema/audit/routing/permission registered) for split + format only;
password/habit-writes/PDF stay user actions. Email still has no send
tool.

Shape: routes 1,307 → 1,315 (+8, §13.2 rows added, drift pin moved),
route modules 110 → 111, tables 180 → 182 (§13.3 regenerated),
Alembic 63 → 64, frontend JS 155 unchanged (UI rides the lazy
calendar/life module, so first-load is untouched), test files 450
measured by `count_docs_numbers.py`.

## Evidence

- Failing-first: `tests/test_p17_capability.py` 9 failed → 9 passed
  (merge/split/rotate/shrink page counts + rotation, honest PDF
  errors + auth refusal, JSON/CSV/XML incl. XXE refusal, password
  length/entropy/no-class error, exact split balances/transfers,
  habit owner-scoping + toggle, streak math, agent tool read-only +
  password refusal, UI plain-language presence).
- Neighbours: alembic chain + p17 12 passed; docs-routes drift +
  tool result schemas + P8 life + first-load budget 14 passed;
  tool-surface/audit/tool-selection pins 21 passed (pins re-based
  63 → 64 tools, 71 → 72 candidates, with reasons in each test).
- Frontend 155/155 parse+link, design-slop 0 FAIL / 1 WARN (SLOP-07
  deliberate), `--check-arch` exit 0, ruff new tests clean (backend
  findings are the house relative-import/complexity classes already
  present in neighbours). One combined run hit shared-/dev/shm
  disk-full (3 failures, all `database or disk is full`); the same
  files pass in smaller groups — recorded, not hidden.

## Honest leftovers

- PDF shrink is lossless-only; scanned-image PDFs will not shrink
  much (no re-encoding/OCR — that would be a bigger, lossy tool).
- Split-a-bill is one currency per split and equal shares only
  (no percentage/weighted shares, no saved groups/history — by
  design, nothing stored).
- Habit days are UTC dates (same convention as life entries); a
  late-night tick near midnight in IST can land on the next UTC day.
- Focus timer does not survive page reload and records no history.
- QR payload cap is the vendor encoder's version 1–10 limit; longer
  text gets a plain error, not a broken code.
