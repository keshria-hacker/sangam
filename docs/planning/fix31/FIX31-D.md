# FIX31-D — non-chat screens UI/UX/a11y/content measured fixes

Base `0ed47c45`, branch `fix31-d`. Phases stopped, no new
features, no push/ZIP, mobile protected, composer untouched
(agent A). Scope: all 30 tab tools + shell, premium
nothing-random.

Probes (real backend + Chromium, internal only):
`tests/e2e/probe_fix31_screens.py` — new angles vs fix30:
320/768/1920 widths (spill/alignment/row-variance/target-gap
census), snake/camel/ALL-CAPS visible text, CLS with shift
sources on every tool at 1440+390, API-500 + slow-loading
states (12 tools), focus-obscured tab walks, forced-colors and
reduced-motion. Scratch `/dev/shm/s31d`. After-probe
(`F31_MODE=verify`) re-measured every fix at
320/390/768/1440/1920.

## Defect groups fixed (4)

1. **Spills at 320px (and Templates at 390px, Poster at
   768px).** Templates cards measured 350px wide (L55 R405) in
   a 320px viewport — and the same at 390px, the owner's phone
   width; MCP catalogue Add buttons R357; Agents
   Template-division select, Code terminal filter label (R358)
   and Poster fields past the edge; Poster actions row spilled
   at 768px (Download JPG/SVG to R978, the >=641px nowrap row).
   Root causes: card min-content blowing the one-column grid,
   the MCP command `<code>` as one unbreakable line, selects
   sized by their longest option. Now grid/row children may
   shrink, template/command text wraps, selects/inputs cap at
   container width at every width, poster row wraps below
   1100px, terminal toolbar wraps. Verified: no spill on the
   fixed surfaces at 320/390/768/1440/1920.
2. **Activity CLS 0.051 desktop / 0.071 phone** (the fix28/30
   honest-remaining item, now source-attributed). Loading
   reserves (#liveRuns 9rem, #needsYou 3.5rem, crew list
   3.2rem) collapsed to 19px settled empty panels, pulling
   every panel below up 113px. Reserves now match the settled
   empty state (live 19px desktop/37px phone, needs/crew
   19px, ops strip 38/42/56px) and `runs.js` remembers the
   settled height per width, so a filled account reserves its
   real shape next open instead of a blank 9rem. After:
   CLS 0.010–0.017 across widths (residual 8–12px panel steps
   as each leg lands).
3. **Create/Work job-line CLS.** Switching section changed the
   one-line description to a two-line one (Documents job 37px)
   and pushed the whole sub-body down 18–20px (Documents CLS
   0.030 desktop; Work sections 0.015–0.024 phone). Two-line
   reserve (more on phones): the body now starts at the same
   deliberate place on every section. Documents CLS gone at
   every width in verify.
4. **Plain words.** Extensions kind badge and kind filter
   showed the raw registry kind (`mcp_server`) while Reference
   already said "Tool server"; the DevQA starter description
   said "human_input node". Now Tool server / approval step;
   stored values unchanged.

## Clean as measured (no change)

Forced-colors: no borderless buttons on the sampled tools.
Reduced-motion: no running animations. API-500 states on 12
tools: plain words + retry everywhere a list loads, no raw
500/Internal Server Error; Documents landing loads no list,
so no fake-empty. Slow loading: aria-busy/skeletons present.
Focus walks: switch focus ring sits on its track (input
covered by design), calendar Due outline solid 3px on
:focus-visible, panel containers are the only "offview"
stops. Calendar password field types are deliberate (length
number + generated output). Media/Studio 2px segment gaps are
the segmented control. Extensions exact registry name
(`tool:list_artifacts`) stays one line under the plain name —
developer depth, plain first, per DESIGN.md; tool
descriptions naming their own parameters likewise. Empty
states present and plain on every tool. No camelCase or
ALL-CAPS shouting text; heading left edges aligned per tool.

## Tests

`tests/test_fix31_screens.py` (4 pins) + neighbours, isolated
under `/dev/shm/s31d`: fix31+fix30+fix29+fix28+fix27+fix26+
fix25+fix3 screens + devqa = 79 passed; extensions + runs/
artifacts + poster p10–p12 = 84 passed. First-load grows by
the JS/CSS above; seam re-pins the exact gz figure.

## Honest remaining

Activity residual CLS ~0.01–0.017 (8–12px steps as legs
land); Templates phone CLS 0.012 and Poster 320 CLS 0.016
(job-line height differs by section at 320). Calendar's
everyday tools under the calendar (92 Tab stops, fix27) and
the h3-first heading system remain seam/IA calls. The 4
Partials stay Partial; wake word not shipped. Owner's laptop
retest after a push he instructs is the real proof; nothing
claimed perfect.
