# P15-PERF — files/email FTS decided: opt-in per surface, not always-on

Branch `p15-perf`, base `d799a663`. Counts unchanged: 729 / 4 / 0.
Language held, flagged decisions untouched, no push/packaging.
Schema shape: +1 covering index (`ix_email_messages_user_folder_seen`,
Alembic 62 -> 63, head `p15perf1a2b3`); routes/tables unchanged.
Machine shared with parallel Phase 15 batches (load average ~2-5),
so CPU medians and byte counts are quoted, not wall times.

## Re-measurement (seeded, before)

Two scales, realistic vocabulary, exact shipped query shapes
(LIMIT + ordering; email list also pays its total-count scan):

- **Realistic**: 500 files x ~15 KB extracted text + 5,000 emails
  x ~2 KB body. DB 29.0 MB (files table 8.2, email 20.5).
- **Large**: 3,000 files + 20,000 emails (the P14 scale).
  DB 132.4 MB (files 49.2, email 82.1).

LIKE search, CPU ms (no-match / rare / common term):

| Surface | Realistic | Large |
|---|---|---|
| Files metadata only (filename) | 1.1-1.5 | 6.6-6.8 |
| Files content only (extracted_text) | 9.3 / 18.6 / 14.2 | 41.3 / 110.1 / 63.0 |
| Files combined (shipped) | 7.0 / 18.5 / 14.2 | 41.9 / 112.2 / 62.5 |
| Email headers (subject/sender/name/snippet) | 14.8 / 18.4 / 18.0 | 76.9 / 71.7 / 66.9 |
| Email body only | 17.6 / 36.5 / 0.3* | 77.2 / 136.6 / 0.3* |
| Email bare (shipped) | 20.3 / 38.0 / 0.3* | 83.9 / 156.3 / 0.3* |
| Email `subject:` / `from:` | 13.6-18.8 / 14.4-19.9 | 53.2-55.4 / 54.7-61.2 |

*Common-term email list early-exits at LIMIT 50, but the shipped
endpoint also runs a total-count scan, so a real common-term search
still pays a full scan. Metadata/headers LIKE is not cheap either:
the wide rows (15 KB / 2 KB bodies) mean a "headers-only" scan still
reads every table page.

Trigram FTS variants (candidate MATCH only; shipped clause adds
exact LIKE verification of candidates, <0.4 ms at these scales
except common-term candidate materialisation: files 1.4 ms/1,000
candidates, email 13.7 ms/6,667 at large scale):

| Index | Realistic disk/build | Large disk/build |
|---|---|---|
| Files filename only | 0.1 MB / ~0 s | 0.3 MB / 0.03 s |
| Files filename+content | 15.6 MB / 0.76 s | 93.2 MB / 7.0 s |
| Email headers, no snippet | ~1.1 MB / — | 4.4 MB / 0.24 s |
| Email headers + snippet | 7.4 MB / 0.32 s | 29.5 MB / 1.72 s |
| Email headers+snippet+body | 35.5 MB / 1.82 s | 141.6 MB / 10.9 s |

MATCH no-match/rare: 0.02-0.07 / 0.09-0.30 ms everywhere.
Write amplification when an index exists (per row, large scale):
files insert 0.07 -> 4.69 ms, content update 0.17 -> 7.23 ms,
delete 0.30 -> 1.93 ms; email insert 0.09 -> 2.07 ms, body update
0.09 -> 4.65 ms, delete unchanged (~1.5 ms). Semantics probe
(37 terms: `%`/`_`/`\`, quotes, newline, café/CAFÉ, Devanagari,
Greek, emoji, NULL columns, cross-column phrases): candidate +
exact LIKE verification == plain LIKE in every case; FTS folding
only ever adds candidates that verification rejects.

## Decision (delegated, recorded before landing)

1. **No always-on content FTS.** It would grow a realistic DB by
   +51 MB on 29 MB (+176%) and a large DB by +235 MB on 132 MB, plus
   seconds of first-build and per-upload/mail-sync trigger cost, to
   speed an occasional 7-156 ms search. Weak-laptop/no-money first:
   disk the user can see beats milliseconds they mostly cannot.
   This confirms P14's measured-not-landed call with separated
   numbers.
2. **Metadata-only FTS also not always-on.** Filename (0.3 MB) and
   headers-without-snippet (4.4 MB) indexes are cheap, but they
   cannot speed the dominant combined searches (filename-or-content,
   bare/text email still scan content), and snippet-inclusive
   headers cost 29.5 MB because the 300-char snippet trigrams like
   body text. A covering B-tree on headers (1.43 MB) was measured
   and the planner does not choose it for `subject:` LIKE.
3. **Content FTS is opt-in per surface** — the bounded outcome for
   users whose library/mailbox is large enough to feel the scan:
   `SANGAM_FILES_FTS=1` and/or `SANGAM_EMAIL_FTS=1` (true/yes/on)
   build the derived trigram index at startup (one-time build cost
   above; triggers keep it synced). Default off: startup drops the
   derived index + triggers, so turning it off reclaims the pages
   for reuse (file shrinks only after a VACUUM; startup deliberately
   does not run one). Same candidate+verification clause shape as
   chat FTS (P13/P14), term >= 3 chars, exact LIKE semantics;
   short terms / missing index / opt-in off = the old scan.
   Wired into: files list search, knowledge document search,
   project search files+webpages, email bare/`text:`/`subject:`/
   `from:`. Draft search stays LIKE (small, local). No Alembic
   revision creates the opt-in tables (an Alembic-built DB must
   match the default startup schema); `migrations/env.py` excludes
   them from autogenerate like `messages_fts`.
4. **Always-on wins instead** (other hot paths profiled):
   - Email folder counts: Python scan of every (folder, seen) row
     (77.5 ms large / 18.7 realistic) -> GROUP BY over new covering
     index `ix_email_messages_user_folder_seen` (4.9 ms large;
     GROUP BY alone 68.4/14.6 ms). Disk 0.35 MB at 20,000 emails.
     Model + startup ensure + Alembic `p15perf1a2b3`.
   - Knowledge document search loaded `extracted_text` for every
     result and for the 500-row fuzzy pool just to read filename +
     frontmatter: fuzzy pool 61.8 -> 12.0 ms CPU (large) and ~7.5 MB
     less text into Python; result rows likewise id+filename, with
     full text fetched only for `---`-prefixed frontmatter
     candidates (parse_frontmatter's own gate, so fields are
     byte-identical).
   - Email list defers `body_text`/`headers_json` (list shape never
     reads them; `triage_summary` IS read and stays): full-row
     3.1 -> 2.6 ms CPU for 50 rows at 2 KB bodies, and up to
     200 x 100 KB bodies stay out of a list page at the body cap.

## Implementation

- `database.py`: FTS specs generalised (chat default-on with its
  kill switch unchanged; files/email opt-in default-off), one
  savepoint per surface so one failure never breaks startup or the
  others; folder covering index created at startup when
  `email_messages` exists.
- `api_routes/common.py`: `_substring_matches` candidate+verify
  builder (unique bind params, so `from:`+`subject:` in one
  statement cannot clash), `file_text_matches`, `email_text_matches`.
- Call sites: `files_routes`, `knowledge_routes` (+ narrowing),
  `projects_routes`, `email_routes` (search clauses, folder
  GROUP BY, list defer).
- `email_inbox.py` model index; migration `p15perf1a2b3`;
  `migrations/env.py` derived-FTS autogenerate exclusion.

## Tests

- New `tests/test_p15_perf.py` (5): off-by-default (no derived
  tables, folder index present, LIKE truth), opt-in exact semantics
  vs LIKE for 17 terms x files + 4 email field sets, two-clause
  statement, trigger insert/update/delete, kill-switch drop +
  fallback, per-surface independence, model index shape, and an
  endpoint test (files/email bare+field search, folder counts,
  knowledge frontmatter + fuzzy) with both opt-ins on.
  Failing-first: the suite could not run before implementation
  (/tmp full from parallel batches), first green run 4 passed, then
  endpoint test caught `triage_summary` being wrongly deferred
  (MissingGreenlet) before landing — recorded honestly.
- Neighbours: p15+p13+p14 perf + Alembic chain **20 passed**;
  email + P12 capability **11 passed**; P8 misc + P14 capability
  **21 passed**. Two combined neighbour runs failed only with
  `database or disk is full` (/tmp filled by parallel Phase 15
  batches mid-run) and passed on split re-run. Ruff clean on the
  new test file (backend ruff backlog pre-existing);
  `count_docs_numbers.py --check-arch` exit 0 (Alembic 63).

## Honest leftovers

- Opt-in is an environment setting, not a Settings UI toggle
  (chat-FTS precedent); a UI toggle would need build/drop on save.
- Common-term opt-in searches pay candidate materialisation
  (email 13.7 ms at 6,667 candidates) vs LIMIT early-exit; the
  total-count scan already made the shipped path pay a full scan.
- Turning an opt-in off frees pages for reuse; the DB file does
  not shrink until a VACUUM (not run at startup, deliberately).
- Cold start / gateway not re-profiled this batch (breadth-bound /
  no provider leg, as recorded in P14); the profiled hot paths
  were search, folder counts, knowledge pool and email list.
