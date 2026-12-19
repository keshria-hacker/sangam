# FIX46-F — reference toolkit (Design Skills Part 08)

Phases stopped, no new features, no push/ZIP. Base `dd421af6`,
branch `fix46-f`, worktree `~/workspace/sangam-fix46-f`.
Verification record: `REFERENCES-DESIGN-SKILLS-08.md` (same folder)
— all 10 kits VERIFIED live, none UNVERIFIED; licences/paid tiers/
tile terms recorded there. Credit: register row A131 +
`THIRD_PARTY_NOTICES.md` §5 FIX46-F row.

## Adaptations (mechanism only, vanilla CSS, Sangam tokens)

All in lazy `mainfiles/frontend/css/surfaces.css` (media=print →
all on boot): first-load pin **454,874 / 455,000 B gz unchanged**
(126 B headroom — nothing added to first load).

1. **Input states** (Origin UI / SmoothUI pattern): soft 3px focus
   ring + matching invalid ring — border colour was the only cue,
   against DESIGN.md "focus never colour alone". Search rows that
   own their ring (FIX18-UI) and the composer opt out (no double
   ring); disabled inputs quiet + `not-allowed`.
2. **Analytics numbers/bars** (Tremor bar-list / EvilCharts config
   discipline): tabular figures on KPI/stat/bar counts, pill bars
   with a calm width settle. No glow/gradient (design law).
3. **Grid** (ReUI data-grid pattern, small slice): analytics table
   sticky header + quiet row hover.
4. **Node editor** (React Flow pattern): selected workflow node
   lifts (`--shadow-2`), pressed settles.
5. **Press feedback** (Motion Primitives / SmoothUI): primary/
   secondary buttons settle 1px on press; all of the above respect
   `prefers-reduced-motion`.

Record-only with reasons: mapcn (no map surface; tile terms),
Kibo UI (surfaces already exist), Tailark (no landing page;
welcome soul). Full grid/virtualisation, maps, morphing dialogs =
feature work for when phases resume, not smuggled into a fix round.

## Pins

`tests/test_fix46f_reference_toolkit.py` (6): rings + opt-outs,
tabular/grid, node lift/press, reduced motion, no kit branding
anywhere in frontend, first-load exact pin.
