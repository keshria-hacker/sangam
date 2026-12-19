# FIX14-CONTENT — copy, buttons, states, usability/a11y

Branch `fix14-content` from `0fc7bf11` (FIX13 seam, phases STOPPED,
no new features, no push/ZIP). Surfaces: documents/office, automation,
media/design, knowledge, everyday tools, settings. Counts unchanged
**729/4/0**. RESUME/CODEX heads are the coordinator's — not edited here.

Standard: plain language first, developer depth one click deeper
(technical term kept in the description so settings search still finds
it); every button named for its job; disabled only with a reason that
stays truthful when the control enables; empty states name the next
step; loading announced (`role=status`) with a named subject; AA
contrast; desktop targets ≥36px, coarse ≥44px; content text ≥12px.

## Measured before → after

Probe `tests/e2e/probe_fix14_content.py`: 29 surfaces × 1280×900 +
390×844 touch, real backend + Chromium (internal only). Per surface it
records unnamed controls, duplicate accessible names, vague one-word
names, placeholder-only fields, disabled-without-reason, heading
order, tiny text (<12px), computed contrast, small targets, images
without alt, empty-state copy, visible jargon, loading live regions.

| Measure (60 surface-visits) | Before | After |
|---|---|---|
| Overflow / page errors | 0 / 1 sandboxed-iframe note | 0 / same note |
| Surfaces with vague one-word buttons | 14 | 2 (focus-timer Start, in its named section; toggles Pause/Resume) |
| Surfaces with disabled-no-reason | 20 | 0 in final subset re-probe* |
| Surfaces with tiny (<12px) content text | 15 | 0 in final subset re-probe* |
| Surfaces with <36px desktop targets | 12 | 0 in final subset re-probe* |
| Surfaces with duplicate names | 6 | Agents/Automations tab-vs-button roles remain |
| Contrast failures (UI chrome) | 0 real (probe parse bug fixed) | 0; poster canvas "YOU ARE INVITED" is design content over a shape, not chrome |
| Placeholder-only fields / imgs without alt | 0 / 0 | 0 / 0 |

\* Full after-run, then a final 7-surface re-probe after the last
batch (poster layer name, media save reason, calendar search dup,
library status size, settings repo link, skill-pack name, projects
loading titles): all clean except the focus-timer Start and
developer-depth jargon below.

## Defect groups fixed (14)

1. **Targets/text size (CSS)**: Show-details toggle, poster swatches
   + layer buttons, calendar day numbers + "more", slide thumbs
   32→36px; everyday-tool h5 was UA 11.62px → 13px; knowledge zoom,
   library kind/status tags, extension exact names, agent tool chips,
   settings nav group labels 11→12px sentence case (surfaces.css was
   re-imposing 11px uppercase over style.css's readable rule);
   other-month calendar cells opacity .45→.68 (AA); link-buttons
   (settings repo link 17→36px tall).
2. **Vague buttons named**: diagrams Open/Copy diagram, New design,
   New/Open poster, Refresh gallery, Get new mail, Sort inbox,
   Export/Import settings, Reading voice + Read aloud, Work-it-out
   money/date, Copy password, Run many, Open canvas, Download bundle,
   poster layer "Select the … layer", enable skill pack.
3. **Disabled reasons, truthful on enable**: image Generate
   (aria-describedby availability), voice Stop, poster Undo/Redo/
   saved list, design preview controls, email cluster (connect
   first), research Run/Delete, PDF pages/angle, files paging,
   media save/storyboard, projects loading.
4. **Loading announced**: media, library, activity, email, calendar,
   knowledge, diagrams, poster pictures — `role=status` + subject
   ("Loading your mail…", not "Loading…").
5. **Automation plain words**: env var `SANGAM_RUN_TRIGGERS=1` removed
   from the screen; "Start automatically" / "Send results elsewhere";
   schedule code (cron) with a 9am example; concurrency/catch-up
   badges and form labels in plain words; integrations→connections.
6. **Workflows**: empty state no longer sends beginners to JSON;
   run input, Bulk run, Canvas, Bundle, edges→wires, templates empty.
7. **Email**: Sync→Get new mail, Triage→Sort (inbox/category/AI),
   search placeholder plain, empty state names the button.
8. **Calendar/everyday**: Previous/Next period, Search events,
   cron/regex options plain-first, PDF job named, Add to list.
9. **Home**: doctor checks "Sangam is running / Your saved data /
   AI models" (was Backend reachable/Database/Providers);
   telemetry→"Send activity measurements (telemetry, off by
   default)", collector address, calendar sync plain-first.
10. **Media/design/image/voice**: configured engine→Sangam's image
    maker, Generate image, media-ID label says where IDs live,
    job-created status plain (no raw id/status), Token JSON→Colour
    tokens (JSON), voice-engine→voice service, notetaker hint plain.
11. **Documents**: editor hints plain-first (Markdown/sandboxed/
    JSON/raw data one line deeper, spec/figure hints rewritten).
12. **Knowledge**: memory/pinned row buttons named with the memory's
    first words; loading/error with retry guidance; pinned empty
    names the next step; files "How files are prepared for search"
    (chunk→pieces); projects heading + saved-copy wording (snapshot
    one line deeper); research heading, depth/source/domain/screenshot
    hints plain (recursive tree/headless/Pixel RAG gone from surface).
13. **Library**: Extensions heading + what switching off means;
    skill-pack status plain (unparseable→could not be read, licence
    not stated), Always available (was Not toggleable).
14. **Settings**: schema labels plain-first — Read thin pages as
    screenshots, Keep the same model for a conversation, Shrink long
    tool output, Brief the new model, Custom colours (advanced),
    Which model answers what (advanced), Reuse an identical reply —
    technical terms kept in descriptions, search verified by test;
    provider-key states Working/Resting/Stopped (was healthy/
    cooldown/terminal), per-provider button names, Backend
    unavailable→plain toast, Try saving again.

Headings added where a surface had none: diagrams, design (sr-only,
tab already names it), research, projects, extensions.

## Verification

- Probe before/after/final-subset (above); overflow 0 at both widths,
  phone 44px floors untouched.
- `tests/test_fix14_content.py` (11 pins) + fix13 uidocs/uiauto/
  uimedia/uiset/uitabs + p37 everyday + p8 surface/plain + batch11
  media/design + p10 poster + knowledge files + opt6 research:
  **144 passed** isolated
  (`scripts/run_isolated_tests.py --cached-embeddings --scratch-dir
  /dev/shm/sangam-fix14-content`).
- Two older pins updated to the new truth (workflow run-input name,
  cron-explainer label); no test weakened.
- `node --check` on every edited JS file.

## Remaining / honest leftovers

- Developer-depth surfaces still show their terms by design: Library
  Reference/tool catalog (RAG/embedding/MCP), tool-server (MCP/token)
  setup, workflow JSON import, everyday data tools (JSON/CSV/regex
  options, plain-first), agent template descriptions from backend
  data (token/backend/frontend words are data, not static copy).
- Agents/Automations names appear as both a Work sub-tab and an
  in-page link — different roles, left as is.
- Focus-timer Start stays one word: its section heading names it and
  the label toggles Start/Pause/Resume truthfully.
- Knowledge graph surface starts on the graph (headings are in the
  sections below); data/diagrams/design headings are sr-only because
  the tab already titles the panel.
- Owner laptop/phone retest still pending; nothing claimed fixed on
  his devices until he retests after a push he instructs.
