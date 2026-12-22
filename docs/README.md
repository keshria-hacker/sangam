# Sangam documentation

Start with the [project README](../README.md) — what Sangam is, its current
state, and how to run it. This page is the map for everything else.

Current state in one line: version 1.0.0, 729 Implemented / 4 Partially
implemented / 0 Not implemented of 733 requirements, Phases 15–50 and
fix-and-perfect rounds 1–50 complete, Phase 51 in progress (batches
1–126 merged at `16f541900`, 4,078 commits; batches 1–125 merged at `5ae14d9fd`; batches 1–124 merged at `68c250f0c`; batches 1–123 merged at `55aff7c1b`; batches 1–122 merged at `73f413649`; batches 1–121 merged at `ea1e623db`; batches 1–120 merged at `4faeaf439`; batches 1–119 merged at `d797f086e`; batches 1–118 merged at `c5b8ae14f`; batches 1–117 merged at `d3df27855`; batches 1–116 merged at `0efc799ff`; batches 1–115 merged at `d0a0b1e8a`; batches 1–114 merged at `fd73398f0`; batches 1–113 merged at `31bcd7742`; batches 1–112 merged at `d0802e031`; batches 1–111 merged at `e97b911ed`; batches 1–110 merged at `96ac47f66`; batches 1–109 merged at `6193601a6`; batches 1–108 merged at `1a7f1dbab`; batches 1–107 merged at `d3372a47f`; batches 1–106 merged at `2224be789`; batches 1–105 merged at `f4a91e535`; batches 1–104 merged at `43819186e`; batches 1–103 merged at `44af66385`; batches 1–102 merged at `5d4e4e79c`; batches 1–101 merged at `80409d213`; batches 1–100 merged at `dca1e77e6`; batches 1–99 merged at `24bbb36f0`; batches 1–98 merged at `bec27168b`; batches 1–97 merged at `756aa264e`; batches 1–96 merged at `643df4018`; batches 1–95 merged at `94b454ebd`; batches 1–94 merged at `682ce6525`; batches 1–93 merged at `bf549b207`; batches 1–92 merged at `2375ee9b1`; batches 1–91 merged at `b1324c4f4`; batches 1–90 merged at `5d52a232d`; batches 1–89 merged at `393004369`; batches 1–88 merged at `ebcfc118a`; batches 1–87 merged at `ea9e06d54`; batches 1–86 merged at `281b83d12`; batches 1–85 merged at `37adf5bd9`; batches 1–84 merged at `fcf347155`; batches 1–83 merged at `51935757c` (final tested ZIP head); batches 1–82 merged at `63fd6ed5e`; batches 1–81 merged at `9cde139c5`; batches 1–80 merged at `435923be9`; batches 1–79 merged at `b7c8160eb`; batches 1–78 merged at `650770afb`; batches 1–77 merged at `3c5d73002`; batches 1–76 merged at `c1747cf43`; batches 1–75 merged at `f3e50793a`
was the delivered ZIP head, desktop hang fix at `7e9753a6`; final
tested ZIP delivered 2026-12-21 ~21:51 IST, owner testing until
2026-12-21 22:00 IST then extra time offered, his retest fixes
landed in batch 84, no push without his fresh word). Sangam is
not claimed perfect; the owner's laptop and phone retest is the real
proof. Wake word is not shipped. First-load pin
452,667/455,000 B gz (2,333 headroom, batch 126 seam,
unchanged batch 125 seam; 452,024, 2,976 headroom,
batch 123 seam;
451,636, 3,364 headroom, batch 122 seam;
451,444, 3,556 headroom, batch 121 seam;
450,547, 4,453 headroom, batch 120 seam).

## Where every Markdown file lives (structure map, batch 76 audit)

1,127 tracked `.md` files at batch 127-F re-audit
(2026-12-22, HEAD `16f541900`): 0 exact duplicates; the
5 added since batch 126-F are the five
`phase51/P51B126-*.md` (B/C/F/G/H) records
(planning 1,011 → 1,016); this batch's record makes 1,128.
Previous audit: 1,122 tracked `.md` files at batch
126-F re-audit (HEAD `5ae14d9fd`, planning
999 → 1,011); before that 1,110 tracked `.md` files at batch
124-F re-audit (HEAD `55aff7c1b`, planning
991 → 999); before that 1,102 tracked `.md` files at batch
122-F re-audit (HEAD `ea1e623db`, planning
983 → 991); before that 1,094 tracked `.md` files at batch
121-F re-audit (HEAD `4faeaf439`, planning
972 → 983); before that 1,083 tracked `.md` files at batch
119-F re-audit (HEAD `c5b8ae14f`, planning
966 → 972); before that 1,077 tracked `.md` files at batch
118-F re-audit (HEAD `d3df27855`, planning
961 → 966); before that 1,072 tracked `.md` files at batch
117-F re-audit (HEAD `0efc799ff`, planning
956 → 961); before that 1,067 tracked `.md` files at batch
116-F re-audit (HEAD `d0a0b1e8a`, planning
952 → 956); before that 1,063 tracked `.md` files at batch
115-F re-audit (HEAD `fd73398f0`, planning
946 → 952); before that 1,057 tracked `.md` files at batch
114-F re-audit (HEAD `31bcd7742`, planning
940 → 946); before that 1,051 tracked `.md` files at batch
113-F re-audit (HEAD `d0802e031`, planning
934 → 940); before that 1,045 tracked `.md` files at batch
112-F re-audit (HEAD `e97b911ed`, planning
929 → 934); before that 1,040 tracked `.md` files at
batch 111-F re-audit (HEAD `96ac47f66`, planning
924 → 929); before that 1,035 tracked `.md` files at batch
110-F re-audit (HEAD `6193601a6`, planning
918 → 924); before that 1,029 tracked `.md` files at batch
109-F re-audit (HEAD `1a7f1dbab`, planning
913 → 918); before that 1,024 tracked `.md` files at batch
108-F re-audit (HEAD `d3372a47f`, planning
908 → 913); before that 1,019 tracked `.md` files at batch
107-F re-audit (HEAD `2224be789`, planning
903 → 908); before that 1,014 tracked `.md` files at batch
106-F re-audit (HEAD `f4a91e535`, planning
899 → 903); before that 1,010 tracked `.md` files at batch
105-F re-audit (HEAD `43819186e`, planning
894 → 899); before that 1,005 tracked `.md` files at batch
104-F re-audit (HEAD `44af66385`, planning
890 → 894); before that 1,001 tracked `.md` files at batch
103-F re-audit (HEAD `5d4e4e79c`, planning 886 → 890);
before that 997 tracked `.md` files at batch 102-F
re-audit (HEAD `80409d213`, planning 875 → 886);
before that 986 tracked `.md` files at batch 100-F
re-audit (HEAD `24bbb36f0`, planning 870 → 875);
before that 981 tracked `.md` files at batch 99-F
re-audit (HEAD `bec27168b`, planning 864 → 870);
before that 975 tracked `.md` files at batch 98-F
re-audit (HEAD `756aa264e`, planning 857 → 864);
before that 968 tracked `.md` files at batch 96-F
re-audit (HEAD `94b454ebd`, planning 852 → 857);
before that 963 tracked `.md` files at
batch 95-F re-audit (HEAD `682ce6525`, planning 847 → 852);
before that 958 tracked `.md` files at
batch 94-F re-audit (HEAD `bf549b207`, planning 843 → 847);
before that 954 tracked `.md` files at
batch 93-F re-audit (HEAD `2375ee9b1`, planning 838 → 843); before that 949 tracked `.md` files at
batch 92-F re-audit (HEAD `b1324c4f4`, planning 832 → 838);
before that 943 tracked `.md` files at
batch 91-F re-audit (HEAD `5d52a232d`, planning 824 → 832);
before that 935 tracked `.md` files at batch 89-F re-audit (HEAD `ebcfc118a`); before that 930 tracked `.md` files at batch
88-F re-audit (HEAD `ea9e06d54`, planning 814 → 819);
before that 925 tracked `.md` files at batch
87-F re-audit (HEAD `281b83d12`, planning 809 → 814);
before that 920 tracked `.md` files at batch
86-F re-audit (HEAD `37adf5bd9`, planning 804 → 809); before
that 915 tracked `.md` files at batch
85-F re-audit (HEAD `fcf347155`);
the 4 added since batch 83 are the `phase51/P51B83-*.md`
records (A/D/F) and `P51B84-settings.md` (planning 800 → 804);
this batch's record makes 916. Previous audit: 911 tracked
`.md` files at batch 83-F (HEAD `63fd6ed5e`); before that 908 tracked `.md`
files at batch 82-F (HEAD `9cde139c5`); before that 904 tracked `.md`
files at batch 81-F (HEAD `435923be9`); before that 900 tracked `.md`
files at batch 80-F (HEAD `b7c8160eb`); before that 895 tracked `.md`
files at batch 79-F (HEAD `650770afb`); before that 890 tracked `.md`
files at batch 78-F (HEAD `3c5d73002`); before that 885 tracked `.md`
files at batch 77-F (HEAD `c1747cf43`). Original
audit: 879 tracked `.md` files, audited 2026-12-21 (batch 76-F): 0 exact
duplicates, 0 real broken relative links (5 apparent hits are
illustrative examples inside code spans in dated records). No file
was moved in that audit: every location below is either the
conventional place, colocated with the code it documents, runtime
content the app loads, or a dated record whose path is pinned by
inbound links, tests and handover references — moving those would
break findability, not improve it. Structure perfect means findable
from this index, not churn.

| Location | Count | What belongs there, and why it stays |
|---|---:|---|
| repo root | 9 | `README.md`, `ARCHITECTURE.md`, `CHANGELOG.md`, `DESIGN.md`, `SECURITY.md`, `AGENTS.md`, `THIRD_PARTY_CREDITS.md`, `THIRD_PARTY_NOTICES.md`, `FIX_LOG.md` (dated fix history) — conventional root docs, heavily linked |
| `docs/` | 13 | this index, operator/coverage/design-token docs, dated audits kept as history, `connectors/`, `extensions/`, `audit/` |
| `docs/planning/` | 1,016 | continuation truth (`RESUME.md`), `HANDOVER.md`, `ALL_GIVEN_LINKS.md` (122), `requirements/` REQ-A…REQ-L, and dated `phase<N>/`, `fix<N>/`, `phase51/` batch records — history is kept, never deleted or renamed to look tidy |
| `integration-program/` | 19 | early integration analysis (history, kept, indexed from the README layout) |
| `mainfiles/` | 67 | runtime content, not documentation to relocate: skill-pack `SKILL.md` files, team personas, config skills — the app loads these paths |
| `desktop/`, `scripts/`, `tests/e2e/visual-baselines/` | 3 | colocated READMEs beside the code they describe |

## Using and running Sangam

| Document | What it covers |
|---|---|
| [../README.md](../README.md) | Overview, features, run from code, Windows plain steps, phone linking, desktop app when built |
| [OPERATOR_RUNBOOK.md](OPERATOR_RUNBOOK.md) | Day-to-day operation: where data lives, backup/restore, operator tools, GitHub snapshot pushes |
| [../desktop/README.md](../desktop/README.md) | Desktop app: build `Sangam.exe` on Windows (one line), install + Windows Search (built batch 20, hardened batch 21, Windows-unproven); frozen Linux first-open proved batch 21, ZIP contents and plain user steps, your data |
| [ALL_IN_ONE_COVERAGE.md](ALL_IN_ONE_COVERAGE.md) | Verified capability map — what is actually built, entry by entry |
| [../SECURITY.md](../SECURITY.md) | Security posture and limits |
| [planning/fix7/FIX7-SUBMIT.md](planning/fix7/FIX7-SUBMIT.md) | Short, honest demo/evaluation script |

## Design and architecture

| Document | What it covers |
|---|---|
| [../ARCHITECTURE.md](../ARCHITECTURE.md) | System design and the full API surface (§13.2) |
| [../DESIGN.md](../DESIGN.md) | Sangam's visual language: paper/chalk soul, plain language first, calm loading |
| [DESIGN.md](DESIGN.md) | Design systems inside Sangam |
| [connectors/CUSTOM_CONNECTOR.md](connectors/CUSTOM_CONNECTOR.md) | Building a custom connector |
| [extensions/CONTRACT.md](extensions/CONTRACT.md) | Extension and theme-token contract |
| [planning/EPICS.md](planning/EPICS.md) | The user journey as epics and stories, with points |

## State, evidence and history

These are records, not marketing. Where a record and the code disagree,
the code and a fresh test run win.

| Document | What it covers |
|---|---|
| [planning/RESUME.md](planning/RESUME.md) | Source of truth for continuation: current state, verified baseline, next steps, gates |
| [planning/HANDOVER.md](planning/HANDOVER.md) | Complete handover: vision, current state, architecture map, run/test/build, rules, gates, residuals, how another AI refines and returns work |
| [planning/ALL_GIVEN_LINKS.md](planning/ALL_GIVEN_LINKS.md) | All 122 given links/projects numbered, duplicates counted once, credit pointers |
| [planning/requirements/README.md](planning/requirements/README.md) | Jarvis requirements programme REQ-A…REQ-L (116 numbered links; #117–#122 UI references in ALL_GIVEN_LINKS) |
| [planning/FEATURE_TRACEABILITY.json](planning/FEATURE_TRACEABILITY.json) | All 733 requirements with status and evidence, including the 4 Partial rows (SG-0095, SG-0184, SG-0189, SG-0676) |
| [planning/CODEX_PROGRESS.md](planning/CODEX_PROGRESS.md) | Development history and checkpoints |
| [../CHANGELOG.md](../CHANGELOG.md) | Release changes and upgrade notes |
| [TEST_EVIDENCE.md](TEST_EVIDENCE.md) | How to verify the test-suite claim |
| [planning/WHITE_BLACK_BOX_VERIFICATION_2026-12-16.md](planning/WHITE_BLACK_BOX_VERIFICATION_2026-12-16.md) | White-box and black-box verification record |
| [planning/PHASE51-PLAN.md](planning/PHASE51-PLAN.md) | What comes after round 50: features working first, then fuller customization |
| [planning/DESKTOP_APP_REQUIREMENT.md](planning/DESKTOP_APP_REQUIREMENT.md) | Desktop app requirement: own window, browser must not open, options and honest limits |
| [../THIRD_PARTY_CREDITS.md](../THIRD_PARTY_CREDITS.md) | Reference projects and third-party credit |

Dated audits kept as history (superseded numbers are marked in each
file; do not quote them as current state):
[AUDIT_2026-10-26.md](AUDIT_2026-10-26.md),
[STUDIO_AUDIT.md](STUDIO_AUDIT.md),
[UI_SIMPLIFICATION.md](UI_SIMPLIFICATION.md),
[REPO_COVERAGE.md](REPO_COVERAGE.md),
[audit/](audit/) and the root [FIX_LOG.md](../FIX_LOG.md).
Root records: [AGENTS.md](../AGENTS.md) (development rules),
[THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md) (vendored-library
notices). Repository layout and what is git-ignored are in the
[project README](../README.md); every maintenance script is indexed in
[../scripts/README.md](../scripts/README.md).

Per-round fix records live under `planning/fix<N>/` (for example
`planning/fix50/`), Phase 51 batch records under `planning/phase51/`
(for example `planning/phase51/P51B75.md`), and older audits under
`docs/` and `planning/` are kept as dated records. A dated audit describes the tree on its date; it is not a
claim about today's tree unless it says so.
