# Swarm I — audit against all 122 given projects/links

Date: 2026-12-20. Base HEAD: `7e9753a6`. Branch: `swarm-i-references`.
Method: plain-text cross-check of `ALL_GIVEN_LINKS.md` against the owner
source list (`~/workspace/your_files/sangam-all-project-links.txt`,
read-only, outside repo), `HANDOVER.md` §11, `requirements/REQ-A`…`REQ-L`,
`ADAPTED_CODE_REGISTER.md`, `THIRD_PARTY_NOTICES.md`,
`THIRD_PARTY_CREDITS.md`, `REFERENCE_ASSESSMENT.md`,
`REFERENCE_INVENTORY.json`. No upstream site was re-fetched in this audit;
"adapted/credited" below means a repo record exists, not a fresh live
verification of the upstream project.

## Count — verified

- `ALL_GIVEN_LINKS.md` exists; **122 numbered rows, #1–#122 sequential**,
  no gaps, no extra rows.
- **116 rows carry a URL; 115 unique URLs.** The one repeated URL is
  orca (#6 = #101), counted once, credit A47.
- **#117–#122 are name-only** (6 UI-reference Instagram posts given
  2026-12-19; no post URL in repo records, none invented).
- Every URL in `ALL_GIVEN_LINKS.md` is present verbatim in the owner
  source list, and every owner-source URL is present in
  `ALL_GIVEN_LINKS.md` (URL multisets identical, including the repo URLs
  named inside #106–#116 notes).
- Duplicates counted once: PersonalJarvis = Dodaios (#52 = #59, A74);
  orca x2 (#6/#101, A47); 4 original-photo repeats inside #1–#89
  (93 photo URL lines → 89 unique); Diagram Design re-send folded into
  #36; #117–#122 internal repeats (Motion Primitives x3, SmoothUI,
  Tailark, Origin UI/coss ui, React Bits, MeltKit, Open Design,
  Superset = Paradev) each credited once. Full list:
  `ALL_GIVEN_LINKS.md` §Duplicates.
- `HANDOVER.md` §11 agrees: 122, same duplicates, same credit pointers.

## Credits / adaptations — present, with traceability limits

- Register: **134 rows, A1–A136 with A9/A10 never assigned** (now noted
  in the register header too). #117–#122 = A131–A136, each with a
  matching `THIRD_PARTY_NOTICES.md` §5 FIX46-F…K row and an existing
  `docs/planning/fix46/FIX46-*.md` record; claimed adaptation paths
  (e.g. `mainfiles/frontend/css/surfaces.css`) exist.
- `THIRD_PARTY_NOTICES.md` §1/§5 credits vendored libraries and adapted
  ideas (no code copied beyond the vendored set); §2 records an open
  desktop notices gap (pywebview/PyInstaller versions + licences + SBOM
  coverage) that must close on the Windows build machine before a
  desktop build is distributed.
- `THIRD_PARTY_CREDITS.md` is thin: only 2 GitHub URLs (Open WebUI,
  Spec Kit) plus the per-skill provenance table. It is **not** a
  per-given-project credit list; the register + notices §5 are.
- **97 of 122 rows** in `ALL_GIVEN_LINKS.md` carry only the generic
  note "REQ-A; register/credits pointer (see rule above)" — no per-item
  A-row. Per-item evidence for #1–#105 lives in REQ-A's table instead
  (105 rows: have 18, partial 65, missing 13, flagged+partial 4,
  flagged+missing 3, not-required 2). Only 25 rows name a specific
  credit/REQ file in `ALL_GIVEN_LINKS.md` itself.
- 11 of #1–#105 have **no register/notices/credits hit at all** (REQ-A +
  inventory only): #2 no-ai-slop, #18 claw-code, #20 openpanel,
  #22 Fooocus, #34 MiroFish, #43 quickemu, #52 PersonalJarvis (credited
  under Dodaios A74), #60 hackingtool, #65 ego-lite, #72 shannon,
  #75 Open-Generative-AI. For these, nothing was taken that needs a
  credit row — but the generic pointer note overstates the trail.
- #106–#116: requirements extracted in REQ-D…REQ-L (all 9 files exist;
  REQ-A/B/C also present, 12 REQ files total). Only #108 CLI-Anything
  and #114 unslop have register/notices hits; #106 Ideogram,
  #107 DeskDive, #110 rust-anything, #111 FFrames, #112 SleepyToken,
  #113 Visualize, #115 Ultron / #116 Mark-LVIII are REQ-only so far
  (recorded, not yet adapted/credited — honest, not missing).
- #97 @leadgenman, #98 @ai.byarsh, #100 @python4dev list posts have no
  subject trace outside `ALL_GIVEN_LINKS.md`/REQ-A; their listed repos
  are the numbered rows that follow them.

## Gaps list (open, in priority order)

1. **REQ-A is stale**: written at 105 links (2026-12-17); #106–#122 are
   covered by REQ-D…L + fix46 records, not REQ-A. Its 18 UNVERIFIED
   rows (#2, 18, 20, 22, 34, 42, 43, 52, 54, 60, 62, 65, 72, 75, 91,
   95, 97, 98) still owe upstream feature extraction; 13 rows are
   "missing" and 7 flagged — adapting a mechanism is not having the
   whole project, and REQ-A says so. Do not quote REQ-A counts as the
   122 picture.
2. **`REFERENCE_INVENTORY.json` is stale**: 95 entries, largely
   2026-12-05/09; `REFERENCE_ASSESSMENT.md` likewise. Neither covers
   #106–#122. `ALL_GIVEN_LINKS.md` already warns not to quote them as
   current.
3. **Generic-pointer traceability** (97 rows): a reader cannot go from a
   given project to its A-row without REQ-A. Fix when convenient by
   adding the A-row/REQ status to each row; not done here (97-row edit
   belongs in a coordinator seam, REQ-A statuses are dated).
4. **Desktop notices gap** (notices §2): pywebview/PyInstaller licence
   + version + SBOM records owed on the Windows build machine before
   distributing the desktop build.
5. #117–#122 account names (@thebotfather.ai, @motresku.kosta,
   @craftwork.design) appear only in `ALL_GIVEN_LINKS.md`/fix46, not in
   register/notices rows (which credit the toolkits, A131–A136). Credit
   trail is complete via ALL_GIVEN_LINKS → A-row; adding account names
   to the register is optional.
6. No live re-verification of the 116 URLs was done in this audit
   (repo-record audit only); upstream renames/deletions since the
   recorded checks would not be caught here.

## Small fixes made on this branch

- `ALL_GIVEN_LINKS.md`: header re-verification updated to swarm I at
  `7e9753a6` with a pointer to this audit; 9 stale
  `sangam-requirements/REQ-*` paths corrected to
  `docs/planning/requirements/REQ-*`; #100 name corrected from
  "the post post" to "@python4dev post" with its note fixed.
- `ADAPTED_CODE_REGISTER.md`: header now states 134 rows, A9/A10 never
  assigned.
- This audit file added.

No merge to main, no push, no ZIP (per task).

## Swarm K closure note (2026-12-20, base `e9309ef6`, branch `swarm-k-refgaps`)

- Gap 3 (generic pointers) **closed**: all 97 generic notes replaced;
  #1–#105 now carry dated REQ-A status + evidence, #106–#116 an
  explicit credit position. URL multiset in `ALL_GIVEN_LINKS.md`
  verified identical before/after; 122 rows sequential.
- Gap 1 (REQ-A stale) **pointer-closed, extraction still owed**:
  REQ-A gained a coverage addendum mapping #106–#122 to
  REQ-D…REQ-L / fix46 A131–A136 and restating that its counts are
  the 105 picture. The 18 UNVERIFIED upstream extractions remain
  open — nothing invented.
- Gap 2 (inventory stale) **banner-closed, entries still owed**:
  `REFERENCE_ASSESSMENT.md` count corrected (95: 23/43/29, was
  "94: 17/47/30") + stale-scope banner; checker docstring corrected.
  No #106–#122 inventory entries fabricated (schema needs a recorded
  upstream commit + licence evidence the repo does not hold).
- Gap 4 (desktop notices) **still open, record corrected**:
  `pywebview>=5.0,<7` with owner's resolved 6.2.1 now recorded in
  notices §2 from `desktop/requirements-desktop.txt`; neither
  package is installed in the Linux VM, so no licence metadata
  could be read here. Closure still requires the Windows build
  machine steps in notices §2 before distribution.
- Gap 5 **closed**: register A131–A136 now name the
  @thebotfather.ai / @motresku.kosta / @craftwork.design accounts
  and given numbers #117–#122 (name-only, no URL invented).
- Correction to this audit: #114 unslop-anything has **no**
  register/notices credit — A134/FIX46-I credit the different
  heydamir/unslop. Only #108/#109 CLI-Anything (A126) of #106–#116
  is register-credited. `THIRD_PARTY_CREDITS.md` gained a scope
  note (provenance only, not the 122 credit list).
- Gap 6 (no live re-verification) **unchanged**: no upstream site
  was re-fetched in swarm K either.
