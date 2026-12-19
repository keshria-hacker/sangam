# FIX39-C — screens/content/buttons/a11y (FIX round 39, no push)

Probes: `tests/e2e/probe_fix39_screens.py` (390 + 320/768/1024 census),
`probe_fix39b_screens.py` (tab picker/model dropdown/composer More/
palette/notifications/profile/settings sections at 390),
`probe_fix39c_screens.py` (seeded duplicate/long records at 320).
Real backend + Chromium. Angles vs fix38: duplicate accessible names,
label-in-name, disabled-without-reason, expanded/controls on persistent
panels, plain-language copy, CLS reserves, 320/768/1024 spill.

## Fixed (6 groups)
1. Duplicate names: identical agents/projects/prompts/calendar events
   produced identical Run/Edit/Delete/Open/Use/Copy names at 320.
   `surface.js fixDuplicateNames` suffixes duplicates in DOM order
   ("Run X (1 of 2)"), visible words first, unique names untouched,
   tabs/menu items excluded. Seeded census after: clean.
2. Label-in-name: pipeline "Advance: <stage>" named "Advance pipeline
   stage" -> "Advance: <stage> (next pipeline stage)".
3. Disabled without reason: motion Send video to chat, compare
   + Add model (four/all chosen), tune preset Apply/Remove, document
   Save — plain titles saying what unlocks each, synced on enable.
4. Expanded/controls: profile -> aria-controls="profilePopup";
   workspace composer More panel gets id + aria-controls; tab "+"
   gains aria-haspopup="dialog".
5. Plain language: history filters (Model name or ID / Group name /
   Source link or ID / world time, UTC); agent MCP endpoint ->
   Connection address (endpoint).
6. CLS reserve: chat media image/video reserved box
   (min(480px,100%), 4:3 contain / 16:9), no crop, no text shove.

## Verified not defects
No spill/doc-scroll at 320/390/768/1024 any tool; settings sections,
palette, notifications, profile, model dropdown, composer More clean
on the same census. Format pill 28px / model chips 32px on phones
carry 44px coarse halos (owner-approved). 36px desktop = premium
fine-pointer rhythm. aria-controls only while dialog exists is the
FIX34 pattern. Model button name contains visible model name
(provider word display:none on phones). Delegate select / wake word /
compare catalog status already explain themselves.

Tests: `tests/test_fix39_screens.py`. Mobile protected (no phone
geometry change except chat-media reserve width capped at 100%).
