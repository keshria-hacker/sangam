# Sangam — next agent handover (development-one)

Owner Abhishek is switching agents (to Codex). This clean branch
contains only what is needed to develop, run, test and understand
Sangam. Historical batch records/probes were removed from this
ZIP; they remain in the old `integration/full-program` archive.

## Read in this order
1. `AGENTS.md` — working flow and standing rules (read first).
2. `docs/planning/CURRENT_STATE.md` — single source of truth.
3. `docs/planning/HANDOVER.md` — full handover, gates, defects.
4. `README.md`, `ARCHITECTURE.md`, `DESIGN.md`, `docs/DESIGN.md`.
5. `docs/planning/requirements/` REQ-A to REQ-L + README.
6. `docs/planning/EPICS.md`, `FEATURE_TRACEABILITY.json`.
7. `docs/planning/ALL_GIVEN_LINKS.md` — ALL 122 given
   projects/links, numbered #1-#122, duplicates counted once,
   credits in `THIRD_PARTY_NOTICES.md` /
   `ADAPTED_CODE_REGISTER.md`. Never forget a given link: verify
   live first, adapt what genuinely improves Sangam, credit it,
   keep other projects' names/branding out of Sangam. New links
   from the owner append as the next number.

## State
729 Implemented / 4 Partially / 0 Not implemented of 733.
93/122 given projects partially or fully inside Sangam, 18 fully
have; heavy professional tools still separate. Owner-confirmed:
desktop app + chat working 2026-12-20, browser via `start.bat`
runs perfectly 2026-12-21. Windows GUI/installer/Search/taskbar
proof is the owner's laptop only. Never claim perfect/zero
defects; owner retest is the real proof.

## Future work (in order)
1. Push this clean tree as branch `development-one`, then
   end-to-end test the app (owner sequence).
2. Perfect existing Sangam first; no hardcore new features.
   Requirements first, then reproduce, implement, unit +
   white-box + black-box + usability + cosmetic + end-to-end
   testing; frozen first-open before any ZIP claim.
3. Settings stay self-organized: one clear place per thing,
   no duplicates, perfect order (owner retest owed).
4. Chat premium like Claude/ChatGPT/Muse + Open WebUI ideas:
   Thinking shows every real step (local + online, never fake
   reasoning), transparent output (no white/black box), visible
   mic/Speak button, voice dictation to English text, draft
   never lost, snake/code complete, Continue works.
5. Desktop: own window, browser must not open, Chrome-style
   merged tab + minimize/maximize/close row, no written
   "Sangam" in top row, current logo enlarged/sharp in taskbar,
   Windows install so Search finds Sangam like Claude/Muse.
6. Full customization within current identity, premium, clean,
   minimal, no AI slop, must not look AI-generated.
7. Close the 4 Partials honestly only with live proof:
   SG-0095 (by re-decision), SG-0184/SG-0189 (live providers),
   SG-0676 (live real-time voice). Wake word not shipped.
8. Future-only / owner-decision: live conference (skip for
   now), voice cloning, FaceSwap, own-app analytics, OS
   tweaking, all-Indian-languages expansion (held).
9. Jarvis vision: tell Sangam anything, it does it anywhere
   inside Sangam visibly with undo; Sangam also tells the user
   back (reports, reminders, warnings). Install only Sangam,
   use everything; single person alone; mobile by QR pairing.

## Standing rules
Plain simple English to the owner. Push only on his fresh
explicit word. No fake .exe. Email never auto-sends; AI
automations never auto-activate; delete/publish/spend need
approval. API keys never in chat; owner pastes into Settings.
If a part is blocked needing his approval, tell him at once in
plain words and keep unblocked work running.

## Git init / push (owner, one line at a time)
Unzip fresh, open terminal inside the `sangam` folder, then:
1. `git init -b development-one`
2. `git add -A`
3. `git commit -m "Sangam development-one clean"`
4. `git remote add origin <your-github-repo-url>`
5. `git push -u origin development-one`
