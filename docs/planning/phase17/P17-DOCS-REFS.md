# P17-DOCS-REFS — docs accuracy + reference extraction honesty (Phase 17)

Branch `phase17/docs`, base `4be7255a` (Phase 16 merge: ref3-icons).
Docs-only batch: no feature code changed, no new routes/tables/
settings/tools. Counts unchanged 729/4/0; 4 Partials stay Partial;
i18n held; flagged untouched; no push/packaging/white-box.

## 1. Measured shape at base (tree, not memory)

Measured 2026-12-14 with `scripts/count_docs_numbers.py --check-arch`
(exit 0), grep/count over the tree, the subset manifest, and the
first-load gzip walk replicated from `tests/test_p14_perf.py`
(import graph from `js/app.js` + the 8 shell files, gzip-9):

| Claim | Measured | Where pinned |
|---|---|---|
| `/api` routes | 1,307 | `tests/test_docs_routes_drift.py` pin + ARCH §13.2 rows |
| Route modules | 110 | count script; §3.4 covers all |
| Tables | 180 | `__tablename__` grep (count script) |
| Alembic | 63 revisions, single head `p15perf1a2b3` | versions dir; head = revision never a `down_revision` |
| Frontend JS | 155 (1 app + 3 core + 113 features + 31 shared + 7 vendor) | count script |
| Test files | 449 (447 collectable; fixture + manual excluded) | `tests/**/test_*.py` |
| Feature tabs | 29 | `features/tabs/features.js` ids |
| Settings | 12 categories × 33 custom sections, 135 schema settings | count script + `settings_schema.js` keys |
| Agent tools | 63 | `tests/test_p16_leftovers.py` / `test_p10_agent_live.py` pins |
| Automation steps | 45 step types / 46-entry catalogue, 16 templates | `tests/test_p11_palette.py`; `graph_canvas.TEMPLATES` |
| Artwork | 20 images / 68 variants | `tests/test_p16_artwork.py` |
| First-load | 452,049 B gz (budget <455,000) | gzip walk above; budget pinned in `test_p12_perf` + `test_p14_perf` |
| Subset icons | 179 named icons | `subset-manifest.json` used_codepoints + subset CSS `:before` names |
| Indexed skills | 46 | `scripts/check_skill_index.py` + `check_skills.py` (both OK) |
| Theme tokens | 41 | `tests/test_extensibility_settings.py` |
| Diagram catalogue | 25 types | `backend/diagrams.py` CATALOGUE |
| Languages | 22 scheduled (12 + English full core, 10 core packs) | `js/shared/i18n.js` registry |
| Theme modes | 5 (Paper default, Ink, System, High contrast, OLED black) | `settings_schema.js` theme options |

The Phase 16 milestone shape (446 test files, first-load 451,896 B)
was measured before the three reference batches merged; the merged
tree is 449 files / 452,049 B. No new full-suite total is claimed
for the merged tree — the 6,642 passed-equivalent milestone figure
stands as the milestone record only.

## 2. Stale current-state claims fixed

History sections (dated phase records, old changelog entries) were
left untouched; only claims presented as current were corrected.

- **README.md**: §13.2 route count 1,303 → 1,307; welcome artwork
  64 variants → 20 images / 68 variants; Phase 16 shape 446 test
  files → 449, first-load 451,896 → 452,049 B gz (noted as
  re-measured after the reference merges); themes four modes →
  five (OLED black, Paper default).
- **ARCHITECTURE.md**: §1 theme line (five modes, accent
  `#8A4B12` 5.81:1 computed from the token pair); §4.5 design
  system re-read from CSS — five modes, Paper default (was
  "default Dark"), density three wired steps (was
  stored-but-unconsumed), token table values (Paper/Ink grounds,
  surfaces, accent/soft, text), Roomy landed, OLED exception to
  the no-pure-black rule; §12.1 test files 440/438 → 449/447 and
  latest milestone Phase 15 → Phase 16 (+ reference merges after
  it, no new suite total claimed); SLOP rules 01–07 → 01–09;
  §15 heading/TOC now span Phase 16…6; current-shape paragraph
  446/444 → 449/447, first-load 452,049 B, + 179 icons / 46 skills.
- **DESIGN.md** (root): subset icons 182 → 179 named icons.
- **docs/DESIGN.md**: five theme modes + OLED; `--bg-base`
  light `#F3EDE0` / dark `#1C1A17` / OLED `#000` with current
  `style.css` line refs (149/219/5180, surface-page 129, type
  scale 81–92, spacing 104, radii 23–27); accent defaults light
  `#8A4B12` (5.81:1) / dark `#DFA66B` (8.11:1), earlier values
  marked superseded. (The FIN-1 derivation measurements naming
  `#96501A`/`#D99A62` are a dated measurement record and stay.)
- **docs/ALL_IN_ONE_COVERAGE.md** snapshot note: 449/447 test
  files, first-load 452,049 B gz, re-measured note. Dated addenda
  below the table stay as history.
- **docs/planning/RESUME.md** head: shape updated to the merged
  tree; "reference batches land after this milestone — merge them
  next" replaced with the fact that all three merged
  (`e4babcee` ref-skills, `bdfcd392` ref2, `4be7255a` ref3-icons).
  The Phase 16 sections below stay as the historical record
  (including their milestone shape); this batch's section is
  appended at the end. Note: RESUME had no P16-REF3 section and
  CODEX_PROGRESS had no reference-batch sections — the merge
  record is `docs/planning/phase16/P16-REF3-ICONS.md` plus the
  merge commits; not back-filled here to avoid rewriting history.

Verified already-correct (no change): routes/modules/tables/
Alembic/tabs/settings/tools/step types/artwork/languages/token
count/template count/diagram types, README tab list (29),
FastAPI badge (0.141 vs pinned 0.141.1), version 1.0.0.

## 3. Reference extraction — remaining post teams: UNVERIFIED

P16-REF audited the 9 named projects from the @leadgenman
"30 Claude skills" post (Superpowers, Addy Osmani Skills,
CLI-Anything, Chrome DevTools MCP, Agent Browser, Plannotator,
Firecrawl, Hallmark, Last 30 Days — verified live 2026-12-14,
credit A126). The post's other teams (UI/office/growth/safety)
were not extracted then. This batch tried, from verifiable
sources only:

1. **The post itself.** The public profile
   (instagram.com/leadgenman) is readable but exposes no post
   list/captions to a text fetch. Instagram topic search for the
   account + "30 Claude skills" (since 2026-12-01) returned
   0 results. No post URL is recorded in the repo (only the
   handle + date in P16-REF-SKILLS.md), so there is nothing
   exact to look up.
2. **Web search** for the handle + distinctive combinations of
   the 9 named projects (e.g. Plannotator + Hallmark +
   CLI-Anything) found no transcription of this post. It did
   find *different* "30 Claude plugins/skills" lists (five-row
   coding/research/design/writing lists). Those lists do not
   contain 6 of the 9 named projects (CLI-Anything, Chrome
   DevTools, Agent Browser, Plannotator, Firecrawl, Hallmark),
   so they are not this post and their contents are **not**
   imported as the missing teams — attributing them would be
   invention.
3. **Named projects' own repos** were already the P16-REF
   evidence base; they name no further post teams.

**Conclusion: the remaining teams' contents stay UNVERIFIED.**
No names, stars or licences are recorded for them. If Abhishek
shares the post link or screenshots of the remaining slides,
extraction can be done from that source in a later batch.
No new project was verified, so no new credit-register entry
is added (nothing taken); A126/A127 stand.

## 4. Recorded queue (gaps already verified in P16-REF, still open)

Docs-only batch — these stay queue items for later phases
(checked against the tree):

1. Inline plan annotation (comment on a plan line, feedback back
   to the agent) — no such surface exists; needs UI + storage +
   feedback loop together.
2. Schema-shaped structured web extraction + site-map endpoint
   (ideas only; upstream AGPL-3.0) — narrower than P16-REF
   recorded: crawl jobs already accept an `extract_schema`
   (typed JSON per page, `knowledge_routes.py` P3-8), document
   structured extraction exists (`document_capability.py`), and
   sitemap/Common-Crawl URL discovery exists (`conn2_routes.py`).
   What is missing is a standalone single-URL schema-extract /
   site-map surface; that is the queue item.
3. Live network/perf-trace inspection of the user's own app in
   the contained browser agent; covered/hidden click-failure
   honesty from the same audit.

## 5. Evidence

Isolated runner (`--cached-embeddings --scratch-dir
/dev/shm/sangam-p17-docs`): `test_docs_routes_drift.py`,
`test_p16_artwork.py`, `test_p11_palette.py`, first-load budget
test, `test_extensibility_settings.py`, `test_p16_ref3_icons.py`
— **131 passed**. Also `count_docs_numbers.py --check-arch`
exit 0, `scripts/audit_icons.py` clean, skill index/check
scripts OK (46 skills).
