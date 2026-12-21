# P51B84 — Settings duplicates: deep audit + fix

Owner feedback 2026-12-21 (browser via start.bat works perfectly):
"Settings has many duplicates, user confused where to go for
particular thing." Base `a18ea9619`, branch `p51b84-settings`.
No push, no ZIP, `desktop/build-desktop.ps1` untouched.

## Audit (evidence at base)

181 settings, 154 schema rows, 34 custom sections, 12 categories.
Duplicates found, by kind:

1. **Same key, two/three editors** (~71 keys):
   - Design your Sangam's grouped controls/sliders/accent/tab-bar
     blocks repeated as schema rows in Appearance (theme, accent,
     density, fonts, tab bar, sidebar, panels, welcome, background
     strength…), Chat (message/composer look, ~28 keys) and General
     (homeRecentChats). Comment in code admitted it: "the same
     persisted setting the detailed rows below write".
   - Tab bar twice on the Appearance page itself (Design segment +
     dedicated Tab bar block with strength/preview).
   - Voice: voiceAutoSpeak/voiceId/voiceEngineBaseUrl as schema
     rows + Voice section; voiceEngineBaseUrl a third time and
     browser-voice toggles in Personalization; webSearchProvider in
     Research + Personalization; defaultImageModel in Models +
     Personalization "Engines"; followUp/autocomplete prompts in
     Chat rows + Personalization (and Personalization save did not
     mirror them into the live store); customCssEnabled in
     Appearance + Personalization; homeLocation/geolocation in
     Privacy rows + Personalization.
   - Raw-JSON rows (routingRules/modelCombos/modelAliases) beside
     the friendly Automatic-model-choice editor; gatewayAliases row
     in Models while its editor is in Security; chunkMode/
     chunkSeparator rows beside Search tuning, which did not edit
     them.
2. **Nav duplicates**: "Most used" repeated 7 sections already in
   the categories (Provider keys, Connection check, Usage, Models
   for this computer, Shortcuts, Model score checks, Writing
   cleanup) — 19 nav entries for 12 categories.
3. **Wrong/orphan homes**: Telling you things had no browse home
   (search-only; General groups omitted it); default/pinned models
   inside Profile (General) while all other model choices are in
   Providers & routing; notification switches in four categories
   (notifyOnDone Agents, notificationSound Voice, whatsNew/
   updateToasts General, telling/push/channels General);
   analyticsDefaultRange in Privacy while Usage is its screen.
4. **Same thing, several names**: Appearance (label) vs Design
   your Sangam (heading); Connection diagnostics vs Doctor vs
   Connection check; Automatic model choice vs Routing rules vs
   Routes, Combos & Quota; One key for models (gateway in) vs Your
   Sangam key (key out) — opposite directions, near-identical
   names; Personalization vs Make Sangam yours; Profile & password
   vs Profile; Settings presets vs Workspace presets; Memories vs
   Memory; Writing cleanup preview vs Writing cleanup; Device
   pairing vs Devices & LAN access; Models for this computer vs
   Model Fit; Model score checks vs Evaluation tasks; Voice
   settings vs Voice. Background artwork had no heading at all.
5. **Search duplicates**: a section and its own control returned as
   two results for one thing (e.g. provider keys); friendly-editor
   keys depended on section terms that did not cover plain words
   ("dark mode", "password" had no direct control result).
6. **Order**: Appearance relied on a visual-only CSS reorder
   (DOM/tab order disagreed); General opened on About/Shortcuts;
   Models groups ordered gateway before catalogue/local.

Deliberate, kept (contextual, same store, not Settings duplicates):
composer Tune/Background/model picker, profile-popup and palette
shortcuts into Settings sections, accent preset swatches inside
the one Accent block, theme presets vs settings presets vs setup
presets (different scopes, now distinctly named), Export settings
vs Download my data vs Backups (now distinguished in words),
Memories/Data-overview links to their workspaces.

## Fix

- **One editor per key**: FRIENDLY_EDITOR_ONLY_KEYS 27 → 98;
  schema rows 154 → 83. Design your Sangam is the one look editor
  (whole-look saved themes/ready looks/reset untouched); Chat
  keeps behaviour only; Voice section owns voice keys (browser-
  voice test buttons moved there); Make Sangam yours owns
  variables/labels/+menu/folder/task-wording/location/own-CSS and
  no longer repeats Research/Voice/Models blocks (pointer line
  names the homes; omitted save fields leave values unchanged —
  backend treats omitted as unchanged); Automatic model choice /
  Security own routing/aliases (JSON duplicate editor removed);
  Search tuning now also edits chunk mode/separator. Artwork
  picker gained gradient/dots/grid/your-own-image choices that
  only the removed schema select offered, so no choice was lost.
- **One nav list**: Most-used duplicates removed; each category
  carries a one-line hint saying what lives there (and where the
  neighbouring thing lives).
- **Grouping/order**: General = You (Profile, Language, Make
  Sangam yours) → Notifications (Telling, Push, Channels + the
  four notification switches gathered) → Presets → Backups →
  Opening & about. Models = Keys → All models (incl. Default &
  pinned models, moved from Profile) → Local → Automatic choice
  → Gateway → Connection check. Appearance/Voice/Knowledge lead
  with their friendly section in DOM order; remaining Appearance
  rows are only what Design does not cover (own fonts, panel
  sizes, own background image, banner), grouped and labelled.
- **One name per section**: label = heading = search result for
  every renamed section above; old words kept in search terms.
  Gateway renamed "Model gateway (optional)" with the in/out
  distinction stated; Security keeps "Your Sangam key".
- **Search finds the one place**: control match suppresses the
  duplicate section result; direct control results added for
  Theme, Accent, Saved themes, Background artwork, Default/
  pinned models, Change password, Display name; section terms
  cover plain words (dark mode, wallpaper, password…).
- Values, keys, persistence unchanged throughout; every removed
  duplicate keeps a verified surviving path (probe + tests below).

## Verification

- Probe `tests/e2e/probe_p51b84_settings.py`: **17/17 PASS**
  (1280×900 + 390×844): nav 12 categories no duplicates; General
  hint; Notifications group reaches Telling/Push/Channels;
  Appearance heads Design your Sangam → Background artwork, 11
  remaining rows, zero keys repeated from Design; Chat 28
  behaviour rows, no look rows; search "dark mode" → one Design
  result, "password" → Change password; overflow 0 both sizes;
  no page errors.
- Isolated tests (`.venv-linux/bin/python
  scripts/run_isolated_tests.py --cached-embeddings --scratch-dir
  /dev/shm/settings-audit`): new `test_p51b84_settings.py` plus
  fix13/fix46-L/p51b7/p39/p8-pref1/fix34/opt8/artwork/sidebar/
  polish — 126 passed; 2 failures are pre-existing at base in
  untouched files (`test_fix34_screens::test_inputmode_semantics`
  surface.js, `test_p8_pref1::test_frontend_personalization_surface`
  i18n catalogue `"ur"`), plus `test_p13_ui_round6::
  test_comfort_targets_reach_32px` pre-existing (36px at base).
  Pins that asserted the old duplicate structure updated with
  reasons (fix13 counts, p13/sidebar Most-used, ref4 JSON block,
  fix34 evaluation name, p8 voice wording home).
- First load: Settings/schema/surfaces are lazy; only first-load
  file touched is `css/style.css`, +2 B gz (95,903 → 95,905),
  inside the 455,000 gz budget (`test_opt8_frontend_perf` PASS).
- `node scripts/generate_settings_core.mjs`: no drift (181
  settings, core unchanged). `desktop/build-desktop.ps1`
  untouched. `.venv-linux` is a symlink, never staged.

Owner laptop retest is the real proof; not claimed perfect.
