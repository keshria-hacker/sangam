# P14-DOCS — docs accuracy audit at Phase 13 base (2026-12-13)

Branch `p14-docs`, base `0f97c889` (Phase 13 COMPLETE). Docs only;
no code, route, table, migration or count change. Counts stay
729/4/0; i18n held; flagged decisions untouched; local only.
Phase 14 results are NOT claimed here — other batches land in
parallel and the coordinator consolidates.

## Measured shape (from the tree at base)

`scripts/count_docs_numbers.py --check-arch` exit 0; live-route pin
in `tests/test_docs_routes_drift.py` 1,302; FEATURE_TRACEABILITY.json
parsed 729 Implemented / 4 Partially (SG-0095, SG-0184, SG-0189,
SG-0676) / 0 Not implemented of 733; Alembic chain walked: 62
revisions, single head `p13perf1a2b3`; `NODE_TYPES` 45 engine step
types, `NODE_CATALOG` 46 entries (45 + subgraph), 16 templates;
agent tools 62 (pin in `tests/test_p10_agent_live.py`); artwork
manifest 19 images / 64 variants; first-load replicated from
`tests/test_p12_perf.py` method: 447,656 B gz (budget <455,000 B);
settings schema 133 keys / 12 categories; theme tokens 41 (pin in
`tests/test_theme_tokens_derivation.py`); 22 scheduled languages
(12 + English full core catalogue, 10 core packs; held);
requirements.txt 30 direct deps (29 exact pins + chromadb range),
SBOM 148 installed distributions; per-skill credits 43 rows =
43 tracked skills (44th SKILL.md is the template-skill scaffold,
excluded from discovery).

Shape: 1,302 `/api` routes, 110 route modules, 180 tables,
62 Alembic revisions, 426 test files (424 collectable), 155
frontend JS (1 app + 3 core + 113 features + 31 shared + 7 vendor),
29 feature tabs, Work 11 / Create 10 / Knowledge 12 / Library 5,
Settings 12 x 33, 133 schema settings, 62 agent tools, 45 step
types / 46-entry catalogue, 19 artwork / 64 variants, first-load
447,656 B gz.

## Stale claims fixed (16)

1. README workflows palette 45 steps (44+subgraph) -> 46 (45+subgraph).
2. README endpoint list 1,300 -> 1,302 `/api` routes.
3. README version story stopped at Phase 12 -> Phase 13 complete
   clause with measured shape + first-load 447,656 B.
4. ARCHITECTURE §13.2 catalogue row 45 entries/44 steps -> 46/45.
5. ARCHITECTURE §13.3 intro "133 tables" -> 180 (table itself was
   already 180 rows).
6. ARCHITECTURE §15 heading -> Phase 13 first.
7. ALL_IN_ONE_COVERAGE snapshot note Phase 10/44 steps -> refreshed
   P14-DOCS at Phase 13 base, 45 steps.
8. ALL_IN_ONE_COVERAGE gains a Phase 13 addendum (measured shape +
   milestone; historical Phase 10/12 addenda left historical).
9. OPERATOR_RUNBOOK counts-refreshed line -> P14-DOCS, 1,302/62.
10. OPERATOR_RUNBOOK §6 Alembic 61/head `p8agent2a2b3` -> 62/head
    `p13perf1a2b3`.
11. AGENTS.md RESUME ~6,400 -> ~6,500 lines.
12. ADAPTED_CODE_REGISTER A122 step count -> 45 after P13 (46-entry
    catalogue).
13. CODEX_PROGRESS head Phase 6/milestone-pending -> Phase 13
    complete pointer (dated sections historical, latest at end).
14. Credits: SangamQR (`js/vendor/qrcode.min.js`, original Sangam
    encoder) was uncredited — THIRD_PARTY_NOTICES §1 row added
    (Nayuki QR Code generator MIT, reference tables only).
15. THIRD_PARTY_NOTICES §5 gains Nayuki row + Phase 13 A122-extension
    row.
16. ADAPTED_CODE_REGISTER §1 copied-code row names SangamQR/Nayuki
    so "vendored libraries ONLY" is no longer misleading.

Verified clean, no change: no dead relative links in product docs;
no reference-project branding in README/capability map/DESIGN/
runbook/SECURITY; notices §2 dependency table matches
requirements.txt pin-for-pin (30/29+range); vendored library
versions/hashes pinned by manifest; RESUME head + ARCHITECTURE
§12/§15 shape already Phase 13-true; CHANGELOG Phase 13 entries
complete (7 batches + milestone).

## Evidence

- `count_docs_numbers.py --check-arch` exit 0 (numbers above).
- Isolated doc-pin tests: docs-drift + coverage + cluster-D +
  p11-stress-docs + closeout + skill-provenance + first-load budget
  + p10-agent-live = **66 passed / 1 skipped**
  (`test-results/isolated-pytest-20261213-120740.log`, scratch
  `/dev/shm/sangam-p14-docs`).

## Honest leftovers

- Historical dated sections (RESUME/CODEX bodies, ARCHITECTURE §15
  dated entries, Phase 10/12 addenda, CHANGELOG) keep their
  then-true numbers by design.
- RESUME "Current repository state" table is a Phase 6-era snapshot
  superseded by the head line + end sections; rewriting the whole
  table was left to the coordinator's Phase 14 consolidation to
  avoid clobbering parallel batches.
- Live legs unexercised (providers/phone/mailbox/engines); 4
  Partials stay Partial; white-box/black-box + push gated.
