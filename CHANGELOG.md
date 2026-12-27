# Sangam changelog

- Round R lane A chat/code/model/voice plain honesty
  (2026-12-27, local lane branch `roundr-a` only; no
  merge/push/ZIP/file): real Chromium desktop 1280 + phone 390
  journeys (fresh account, mock provider, local route fixtures
  only — no external provider/fake-key test). Fixed:
  (1) Settings extra-key rows showed internal shorthand raw
  ("Stopped: auth_invalid", "disabled · paused for:
  gemini::gemini-2.5-pro (access_denied)") — now plain words
  (rejected key, no credits, switched off, cannot use it),
  unknown reasons generic, saved still not tested.
  (2) Connection check on a fresh setup showed nine Warnings,
  mostly optional extras (four voice engines, tool servers)
  plus a duplicate providers row and "Sangam check: voice:
  kokoro" titles with "(s)"/registry/pack-roots details —
  optional extras now read Optional, duplicate row gone,
  titles/details plain; real warnings (no model/key, Ollama
  not running) stay (9 warnings -> 3 in the probe).
  (3) Automatic-choice presets called a model matching none of
  the needs the recommendation ("Vision: matches 0 of 1",
  "Learning: 0 of 0", "Multimodal") — now "no connected model
  can see pictures yet, closest is …" in plain words.
  (4) Code page Run silently saved unsaved edits first (now
  says so), large-file part-open and "Debt ledger" wording
  plain ("Shortcut notes"). Proof:
  tests/test_roundr_a_chat_model_voice.py + fix34/RL-B/pool/
  routing/RQ-B/RP-B/RO-A 78 passed isolated; frontend 199
  modules parse+link; first-load unchanged 453,627/455,000 B
  gz (lazy surfaces + backend only, pin test green). Verified
  good, unchanged: chat send/edit-branch/quote/failed-send
  draft kept, code block Run, write-code save/run/refusals,
  model picker, mic draft kept, Speak failure plain, phone
  send/no overflow. Live provider/mic/Windows/owner retest
  owed; not perfect, gate not passed.
- Round R lane B research/documents/design/media/slides
  (2026-12-27, local lane branch `roundr-b` only; no
  merge/push/ZIP/file): (1) Duplicate planned research jobs
  (Round Q residual) reproduced — every create minted a fresh
  not-started row, so re-reviewing the same plan after a reload
  piled identical jobs into Recent research. Planning is now
  idempotent on both create paths (plain + notebook): an
  identical still-planned job for the same owner/notebook/depth/
  domains (case/whitespace and domain order ignored) is returned
  with `reused_existing`, its plan edits/skips/rejection kept,
  never reset; a different shape, another owner, or a job that
  already ran creates fresh. Pre-fix duplicates are not silently
  deleted (a reviewed one is preferred, the rest stay listed).
  UI says plainly "You already had this plan waiting — showing
  that one. No duplicate was made…"; Run research on a waiting
  rejected plan re-shows it for review instead of failing or
  searching. (2) Export list numbers: txt stripped every list
  marker and PDF turned numbered items into dashes — the typed
  numbers (incl. a list starting at 3 and a restart) now survive
  txt/PDF/HTML (`value=`)/ODT (`start-value`)/sheet rows/slides;
  Word keeps its real List Number style. Verified: new
  `tests/test_roundr_b_research_dedupe.py` 7 tests (6 failed
  pre-fix), RQ-D + P18 plan + office P11–P14 + export/import +
  research clusters 173 passed isolated across runs in total, first-load
  pin unchanged 453,627/455,000 B gz (research.js is lazy).
  Real Chromium desktop 1280 + 390px, isolated backend, mock
  provider, no media engines: 31/31 probe checks — plan review
  twice across reload = one stored job + plain reuse words at
  both widths, reject then Run re-shows plan with nothing
  searched, media no-engine plain failure reason, plain-kind
  search, Delete+Undo restores, design guide check plain status,
  writing studio, slide editor both slides, media studio, no
  horizontal overflow, no page errors. Live web research was
  not run (human-check blocked here; no fake-key/provider test
  attempted) — citations were verified in prior rounds and by
  the export/source fixtures, not live. Residuals: Word
  numbering still auto-renumbers (start-at-3 not preserved in
  .docx), pre-existing duplicate planned rows remain for the
  user to delete, Windows/phone/owner retest owed, gate not
  passed, not perfect.
- Round R lane C automation triggers/calendar/life/email
  (2026-12-27, local lane branch `roundr-c` only; no
  merge/push/ZIP/file): real Chromium desktop + 390px
  (Asia/Kolkata) journeys. Fixed: (1) cron triggers had no
  timezone — the form said "0 9 * * * means 9am every day" but
  it fired 9am world time (UTC), 2:30pm in India; the timezone
  now rides the trigger config like an automation's, new
  trigger/automation forms fill in the person's own timezone
  (editing never silently re-zones), the card says "India time
  (IST)" (incl. Chromium's Asia/Calcutta name), an unknown zone
  refuses plainly, and existing no-timezone triggers keep UTC.
  (2) A copied email draft kept the exact subject, leaving two
  identical rows — the copy is "Copy of ...", still a draft,
  never sent. (3) Removing a calendar subscription now names
  it, says plainly there is no undo (private link forgotten,
  paste it again), and confirms removal; life summary grammar
  ("1 shopping item open"). Sweep verified good, unchanged:
  templates/automations/triggers born off, workflow Run
  disabled while off, life re-import dedupes, money/habit/
  calendar IST labels, email compose draft-only without an
  account. Proof: new
  tests/test_roundr_c_trigger_timezone_email_calendar_life.py
  4 passed isolated; Round Q-C + run-guardrails + automation
  safety + P13 suites 123 passed with one stale duplicate-
  subject expectation updated to the named copy (never-sends
  assertion kept), then 5 passed; browser re-verified both
  widths (IST prefill/card, grammar, copy subject, no
  overflow/page errors); frontend 199 modules parse+link.
  First-load unchanged (lazy surfaces only; budget unchanged).
  Live mailbox/provider, Windows and owner retest still owed;
  not perfect, gate not passed.

- Round Q merge seam (2026-12-27, local only; no file/push/merge):
  lanes A-E merged serially `--no-ff` into `development-one`
  (CHANGELOG keep-both). RQ-A create-hub/section-More Back +
  decision notification Open; RQ-B Settings free-first provider
  order + visible mode guidance; RQ-C email draft edit Undo +
  calendar skip Undo; RQ-D plain research status/linked citations,
  media plain-word search, slide exports keep content, gallery
  Cancel/Delete+Undo; RQ-E settings phrase search, visible backup
  restore steps, plain import refusals. Seam evidence: RQ + pin
  tests 42 passed isolated; browser release exact CI command
  EXIT 0, 561 PASS (stale e2e wording updated to RQ-D plain
  research status and linked source-note citations — count+href
  asserted, no check weakened); PoC changed-files PASS, no new
  HIGH (27 files, 0 known baseline); secret scan 0 in 2,967
  files; first-load 453,627/455,000 B gz (1,373 B headroom,
  budget unchanged). `development` synced tree-equal. Residuals:
  live provider/mailbox/media/mic unexercised, Windows/phone/
  owner retest owed, gate not passed, not perfect.

- Round Q lane A create-hub Back + notification Open + phone/a11y
  sweep (2026-12-27, local lane branch `roundq-a` only; no
  merge/push/ZIP/file): real Chromium desktop 1280 + phone 390/320
  (coarse touch pointer, stubbed API). (1) Create-hub menus (New
  blank, editor History, editor Export) and the section-strip More
  expansion were never Back-registered — phone/browser Back left
  Create/the editor for Chat instead of closing the top menu only.
  Now one stable closer per surface (RP-E pattern): Back closes only
  the menu/expansion, focus returns to its button, chat and editor
  drafts kept; item pick, outside tap, Escape, focus-out, menu
  switch and editor re-render all unregister, so no dead Back entry
  (verified: second Back leaves to Chat, outside-tap close then
  Back leaves at once, History->Export switch Back closes Export
  only). (2) Decision notifications ("A typed decision needs you")
  gain Open activity — Work > Activity, where the waiting approval
  and its typed-decision panel live (verified navigating to the
  "Needs you" section). Ingress notifications (sent in from outside
  Sangam) have no in-app destination and now say so plainly with
  the source named, no fake button. (3) Fresh sweep 390/320:
  drawer, tabs, composer, Create menus, editor, notifications —
  no overflow, no unnamed controls, all visible controls >=44px
  with a coarse pointer, drawer focus/Escape/Tab-cycle correct,
  reduced-motion zeroes drawer/menu transitions, sampled contrast
  AA in light+dark x all three colour-vision modes; no further
  genuine defect found, nothing changed for the sweep. Proof:
  tests/test_roundq_a_create_back_notifications.py + Round P E/C +
  RK-D notifications 23 passed isolated, ruff clean, frontend 199
  modules parse+link. First-load unchanged 453,228/455,000 B gz
  (lazy surfaces only; budget unchanged). Windows/phone/owner
  retest still owed; not perfect, gate not passed.

- Round Q lane B provider order + mode guidance
  (2026-12-27, local lane branch `roundq-b` only; no
  merge/push/ZIP/file): real Chromium desktop + 390px journeys
  (fresh account, mock provider, fake keys only). Fixed:
  (1) Settings provider key list followed the backend order —
  paid providers first, Gemini ninth — while the setup wizard
  is free-first; now Ollama (Local · free), Gemini, Groq (Free
  starter key), then the rest (Paid provider), saved-key state
  untouched, and the get-a-key link stays visible with a saved
  key (a rejected/empty key is when a fresh one is needed).
  (2) /analyze and the other modes set silently — the typed
  command vanished, only a dot on More remained; now plain
  guidance shows outside More in both composers ("Analyze is
  on — type what to look closely at, then Send. Type /chat to
  turn it off."), on its own full row so phone mic/Send are
  never pushed off. Verified good as-is: long reply, code
  labels/Run/save actions, Thinking real timed steps, chips
  hidden for generic replies, model picker plain words, mic
  visible/editable dictation, provider errors naming bad key /
  no credits / rate limit. First-load 453,735/455,000 B gz
  (1,265 B headroom, budget unchanged). Live provider/mic and
  Windows/owner retest owed; not perfect, gate not passed.
- Round Q lane C email/calendar/automation/life
  (2026-12-27, local lane branch `roundq-c` only; no
  merge/push/ZIP/file): real Chromium desktop + 390px
  (Asia/Kolkata) journeys. Fixed: (1) saving an edit to an
  email draft had no Undo (delete got one in Round P) — the
  previous draft, attachments included, was overwritten for
  good; the edit now journals it and Undo on the "Draft
  saved" toast restores it exactly, fingerprint-guarded
  against newer work, never sending (no-change saves journal
  nothing). (2) Skipping one occurrence of a repeating
  calendar event was irreversible from the screen; skipping
  now journals an Undo that brings the occurrence back.
  Sweep verified good, unchanged: workflow templates and
  automations born off/paused, Run now disabled while off
  with the plain reason visible, "09:00 India time (IST)"
  labels, email send approval names subject/From/To/Cc/
  attachments and impossible sends (no account, no SMTP)
  are refused before approval, all-day + timed IST events,
  grouped money, life/habit edit Undo. Proof: new
  tests/test_roundq_c_email_calendar_automation_life.py
  7 passed isolated; browser re-verified both widths (edit
  -> Undo -> original back with attachment, no overflow, no
  page errors). First-load unchanged 453,228/455,000 B gz
  (email/calendar are lazy; budget unchanged). Live
  mailbox/provider, Windows and owner retest still owed;
  not perfect, gate not passed.
- Round Q lane D research/documents/design/media sweep
  (2026-12-27, local lane branch `roundq-d` only; no
  merge/push/ZIP/file): real Chromium desktop + 390px journeys
  (isolated backend, mock provider, no media engines). Fixed:
  (1) past-research list/status showed raw codes ("planned",
  "done") — plain words now, and source-note/per-question
  [S#] citations link to real safe sources like the report;
  (2) media gallery search matched nothing for the plain kind
  words its own cards show ("Text to speech", "Generate
  image") and hid every card — plain kind/status phrases now
  match; (3) PowerPoint/OpenDocument slide exports silently
  dropped code blocks and second headings (verified in the
  downloaded file at both widths) — every line is kept;
  (4) multi-step media gallery showed raw status codes, hid
  the failure reason, and had no Cancel or Delete+Undo —
  plain status, error on the card, Cancel while live,
  Delete with Undo when finished. Verified good, unchanged:
  research plan review/reject + failed-search plain note,
  document create/edit/save + other export formats, design
  brief/guide persistence + CSS download after reload,
  colour-vision set + reload, media delete+Undo, no phone
  overflow. Proof: tests/test_roundq_d_*.py; browser
  re-verified both widths. Windows/phone/owner retest owed;
  not perfect, gate not passed.

- Round Q lane E settings/backup/share/plain-errors sweep
  (2026-12-27, local lane branch `roundq-e` only; no
  merge/push/ZIP/file): real Chromium desktop 1280 + phone
  390 (isolated backend, mock provider). Natural phrase
  queries dead-ended at 0 matches — "change colour/language",
  "make it dark", "sign me out", "stop sharing", "unshare",
  "remove public link", "who can see my chats", "automatic
  backup", "backup every day", "bigger buttons", "text too
  small", "easy to read", "notifications off", "stop
  notifications", "reset everything", "factory reset",
  "clear all data", "import from chatgpt" — now each lands
  first on its one clear place (filler words change/it/me/
  too/from/all/every, place terms, ranking on place words so
  Accent colour leads "change colour"); the empty state now
  gives a plain next step. Backup restore guidance was one
  paragraph collapsed behind generic "Show details" — now a
  named "How to restore a backup by hand" expander with
  numbered steps, quarantine words kept verbatim (one-click
  restore still honestly not built), and the destination/
  keep-newest fields explain themselves. Import settings
  picked with the my-data or theme file read as "No settings
  to change. Skipped 4 unknown values." — now plainly names
  the file and the one place it belongs, nothing changed.
  Verified already-good: accent/colour-blind/delete-account
  landings, backup create + relative-path refusal, public-
  link revoke landing. Cold start measured honestly on the
  loaded VM (import backend.main 2.0-5.3s wall, 967 modules;
  no safe slice taken). First-load unchanged 453,228/455,000
  B gz (settings files are lazy; budget unchanged; one stale
  453,115 pin re-based to the Round P seam truth). Proof:
  tests/test_roundq_e_settings_backup_share.py + affected
  settings/backup suites 51 + 20 passed isolated, frontend
  199 modules parse+link, Chromium desktop+390 re-verified
  (no page errors, no overflow). Windows/phone/owner retest
  still owed; not perfect, gate not passed.
- Round P lane A shell residuals + welcome/chat/code/analyze
  (2026-12-27, local lane branch `roundp-a` only; no
  merge/push/ZIP/file): real Chromium desktop + 390px journeys
  (isolated backend, mock provider). Three Round O residuals
  fixed: (1) a pinned-chat reply finishing while Settings was
  open renamed the browser tab to the chat title — chat titles
  now go through tabs.setChatTitle, shown only while Chat is
  active and otherwise remembered for the return (no stale
  "Generating…" either); (2) the public-links settings-search
  landing opened/focused only after the whole Data overview
  section settled (3.8s desktop, 1.7s phone) though its summary
  renders at once — a field already on the page now lands
  immediately (0.14s/0.17s) and re-centres after settling if
  focus stayed, fields that appear after loading still wait;
  (3) overflow:hidden shell containers (.app-shell, .tab-strip,
  .tool-view) are still scroll containers, so scrolling one slid
  Settings header buttons under the tab bar with no way back —
  overflow:clip now, and the real scrollers (.tool-view-body,
  .sp-list) gain scroll-padding-top. Fresh journeys verified
  working as-is: welcome, wrong-password plain error with
  username kept, draft across reload, send/stream, Stop ->
  Continue joins the same reply, edit, regenerate, Thinking
  shows the real connecting step, code Copy/Run/Download,
  attachment chip + named source, Analyze plain answer.
  Proof: tests/test_roundp_a_shell_chat.py + RO-D suite
  5 passed isolated, fix3/fix5/RN-E 28 passed isolated,
  frontend 199 modules parse+link. First-load 452,807/455,000
  B gz measured (2,193 B headroom, budget unchanged; exact
  pins re-measured at the seam). Windows/phone/owner retest
- Round P lane B model/voice/research/documents
  (2026-12-27, local lane branch `roundp-b` only; no
  merge/push/ZIP/file): deep journeys in real Chromium
  desktop + 390px (fresh accounts, mock provider and a
  no-model instance, fake keys only; live provider/Ollama/
  mic legs unexercised). Fixed: (1) Gemini — the setup
  wizard's free-starter default — rejects a bad key with
  HTTP 400 "API key not valid" (details reason
  API_KEY_INVALID), which the key probe classified as
  generic provider trouble, so setup blamed Gemini's side
  and told the beginner to retry the same bad key; the
  probe now names invalid/expired keys from the provider's
  own words (credits/rate-limit/trouble unchanged).
  (2) Settings had a live "Auto-send after voice
  transcription" switch no code reads — dictated words
  always land editable (owner rule); it is now honest
  disabled with plain words, like the wake-word switch
  (stored key harmless, eager settings core unchanged).
  (3) Saved-outputs/document search with no match said
  "No artifacts match these filters" — now plain words.
  Verified good, unchanged: wizard free/local first, key
  optional, Ollama-unreachable guidance, Settings key
  saved-not-tested, mic/read-aloud off toasts, research
  plan approve/skip-all/failure-retry honesty, document
  create/edit/export in every offered format (PDF emoji
  refusal plain), document title+content search, no
  phone overflow. Proof: new
  tests/test_roundp_b_model_voice_documents.py; browser
  re-verified both widths. Windows/phone/owner retest
  remain the real proof; not perfect, gate not passed.
- Round P lane C design/media/automation/notifications
  (2026-12-27, local lane branch `roundp-c` only; no
  merge/push/ZIP/file): reproduced in real Chromium desktop +
  390px (isolated backend, mock provider, no media engines).
  An automation set for 09:00 India time (next run correctly
  03:30 UTC) was labelled "Every day at 09:00 UTC" — the light
  list dropped config.timezone and the card assumed UTC; the
  list now carries the timezone slice and the card says India
  time (IST) / the real zone / world time (UTC), check-first
  badge in plain words. Run-while-off reasons lived only in
  hover titles (invisible on a phone) on the automation card
  and workflow list row; both now say it on the card/row
  (canvas already did; template workflows verified born off).
  Media history search showed raw status codes and job
  announcements said "succeeded"/"awaiting approval" — plain
  words now, like the gallery chips; no-engine failure already
  plain. A saved design system came back after reload inside
  the closed guide section (download row/status invisible);
  the section now opens when one exists (brief draft already
  survived). Notifications for a background chat reply,
  calendar/life reminder, backup or agent task had no Open
  button; Open now reaches chat/calendar/backups/activity as
  well as workflow/automation, and no longer leaves a dead
  Back entry. Theme/accent/colour-vision verified applying
  and surviving reload; 390px no overflow. Safety floors
  unchanged (born off, Run disabled while off, approvals
  untouched); no first-load growth (all touched surfaces
  lazy). Proof: tests/test_roundp_c_design_media_automation.py
  + lane H4 pin updated. Windows/phone/owner retest remain
  the real proof; not perfect, gate not passed.
- Round P lane D calendar/life/email/settings/backup
  (2026-12-27, local lane branch `roundp-d` only; no
  merge/push/ZIP/file): reproduced in real Chromium desktop
  1280 + phone 390 (Asia/Kolkata, isolated backend, mock
  provider). Email: deleting a draft was permanent with no
  Undo, unlike calendar/life/habit deletes — it now journals
  the whole draft (attachments included, bytes under the
  content key so the journal scrubber cannot redact the file)
  in the same transaction; Undo restores it exactly and never
  sends (oversize drafts honestly say no undo copy). Life:
  money printed raw (INR 1234.5, net -1234.5) — rows, month
  summary, bill split and money maths now read grouped with
  two decimals (123,456.50). Settings search: "import chats"
  landed on a memory toggle — Export/Import your data now
  answer to chat/conversation phrases, honest scope words
  unchanged. Backup: restore guidance now names that public
  links are revoked, embed widgets return switched off, and
  paired phones / personal API tokens are revoked (one-click
  restore still not built, not faked). Calendar: all-day
  editor explains Ends is the morning after the last day.
  Verified journeys: event create/edit/delete+Undo with IST
  reminders, all-day/weekly agenda truth, life money
  add/edit+Undo, habit tick, draft compose/attach/copy/
  delete+Undo, settings phrase search, delete-account and
  colour-blind findable, backup run + restore guidance.
  Proof: tests/test_roundp_d_calendar_life_email_settings_backup.py
  + Round O lane C suite 14 passed isolated; affected
  undo/email/settings-search/first-load suites in lane
  report. Windows/owner retest remain the real proof; not
  perfect, gate not passed.
- Round P lane E phone Back / accessibility / speed / plain
  errors (2026-12-27, local lane branch `roundp-e` only; no
  merge/push/ZIP/file): reproduced in real Chromium desktop +
  390px + 320px (isolated backend, mock provider). Phone Back
  left Sangam entirely from the Chat tools menu, Format bar,
  slash menu, @/#/$ trigger menu and tab actions menu (never
  registered with the overlay-history stack; typed draft lost
  with the page), and closed two layers at once from the
  More > Mode/Tools/Tune drill-in (Escape already closed only
  the sub-popover). All six now register on open / unregister
  on every close path, Back mirrors Escape, focus returns to
  the owning button or message box, draft kept; closing More
  no longer strands an open drill-in inside it. Slash-command
  and workspace-open failures showed raw error text; now plain
  words with a next step ("Your message is kept"). Checked
  clean, no change needed: 44px touch targets on chat/Settings
  at 390/320, accessible names, drawer/model/tab-picker Back +
  focus restore, keyboard focus visible, contrast >=4.5:1 in
  light/dark and all three colour-vision modes on chat,
  reduced-motion (no running animations). Speed measured
  honestly on the loaded shared VM (no claim): backend import
  cumulative ~6.2 s under importtime, warm /api/health median
  ~16 ms; first load 452,694 -> 453,115/455,000 B gz (1,885 B
  headroom, budget unchanged; +421 for eager Back wiring).
  Proof: Chromium journeys above at 390/320 + desktop tab
  actions; new tests/test_roundp_e_phone_back.py. Windows/
  real phone/owner retest remain the real proof; not perfect,
  gate not passed.

- Round O lane E cold-start import slice + first-load trim +
  plain errors (2026-12-27, local lane branch `roundo-e` only;
  no merge/push/ZIP/file): fresh `import backend.main` was
  compiling backend.contracts (157 KB, only for PaginationParams
  via eager chats routes), backend.rag (218 KB, api re-exports +
  chat-stream), memory.store/extract/retrieval and summarizer
  before first paint, though the background warm-up already
  loads memory/rag/contracts during welcome/sign-in.
  PaginationParams/paginate now live in light
  backend.pagination (contracts re-exports identical objects),
  api rag re-exports resolve lazily, and chat-stream
  memory/rag/summarizer names are call-time wrappers keeping
  the historical patch points (load failure lands in the same
  guarded degraded-memory/weak-evidence/skipped-summary paths).
  Modules at import 974 -> 967, tables still 188; the removed
  set's isolated import cost measured 26 ms CPU median on this
  VM (whole-import CPU ~2.0-2.2 s is load-noise dominated, no
  bigger claim). First load: Design Studio / Code Agent /
  Image Studio tab CSS plus their equal-specificity later
  overrides moved render-blocking style.css -> deferred
  surfaces.css in original relative order (chat-first
  .btn-danger/.file-chip-thumb/voice stay eager):
  454,812 -> 452,694/455,000 B gz (188 -> 2,306 B headroom,
  budget unchanged, exact pins in 10 files re-measured).
  Plain errors: composer lazy chunks (slash/triggers/format/
  ghost) failed silently — typing "/" did nothing with no hint;
  they now say once, plainly, that some composer helpers could
  not load and chat still works. Proof: new
  tests/test_roundo_e_coldstart_firstload.py + first-load/CSS
  pins 14 passed isolated; rag-to-thread, startup-defer,
  project-memory scope and extension-contract suites 14 passed
  isolated. Windows/phone/owner retest remain the real proof;
  not perfect, gate not passed.
- Round O lane A chat/code/analyze + model/local + voice
  (2026-12-27, local lane branch `roundo-a` only; no
  merge/push/ZIP): reproduced in real Chromium desktop +
  390px (isolated backend, mock provider). Code: a fresh
  empty editor named hello.py wiped the saved hello.py to
  0 lines on one accidental Save — empty save over a file
  not opened here now refuses plainly (emptying an opened
  file stays allowed); Estimate cost named the raw model
  id and scoring jargon, now names the model as the picker
  does in plain words. Voice studio threw away the
  server's plain transcription reason ("Transcription
  failed." only, recording already deleted) and said
  hold/release for a tap/tap-again mic — reason, unchanged
  words and microphone-permission fix now show; speaking/
  listening not-set-up messages drop STT/TTS jargon and
  the local-engine URL that made the plain filter fall
  back to generic. Local models: LM Studio/vLLM serve
  said "Could not serve via lm-studio. Sangam is not
  ready…" for the same URL-in-detail reason — now "Could
  not serve with LM Studio. LM Studio is not reachable on
  this computer. Start LM Studio, load a model, and
  enable its local server." Analyze: ragged CSV said
  "1 cells" with no next step and a 1-row preview said
  "1 rows" — plain plurals plus the fix. Chat send,
  draft-after-reload, failed-send draft + plain retry,
  mic-empty, model picker, does-not-fit download confirm
  and voice conversation verified working as-is. Proof:
  Chromium verify 18/18 desktop+phone; new
  tests/test_roundo_a_code_voice_model.py. First-load
  unchanged 454,812/455,000 B gz (188 B headroom; every
  touched frontend module is lazy). Windows/phone/owner
  retest remain the real proof.

- Round O lane B research/documents/design/media
  (2026-12-27, local lane branch `roundo-b` only; no
  file/push/merge): real Chromium journeys desktop +
  390px phone against an isolated backend — research
  run/review-plan, document create/type/save/export
  PDF, design generate with no model, poster
  save/download PNG/add text, media storyboard film,
  TTS with no engine, save-from-link unavailable.
  One defect fixed: a failed research job re-showed
  its plan card as a fresh "Review the plan" with no
  hint that approving re-runs the search; it now says
  "Try this research again", "The last run did not
  finish", and "Approve and run again" (fresh plans
  keep the old wording). research.js is lazy-loaded,
  so first-load is unchanged. Proof: browser
  re-verified desktop + phone, overflow 0, no page
  errors; new
  tests/test_roundo_b_research_retry_label.py plus
  the P18 plan-surface test passed isolated.
- Round O lane C automation/calendar/life/email
  (2026-12-27, local lane branch `roundo-c` only; no
  file/push/merge): real-browser journeys desktop + 390px.
  Email draft attachments were invisible — row, editor and
  send confirmation never named them, and adding a file
  while editing silently replaced every stored attachment.
  Rows and the send confirmation now name attached files
  (names extracted in SQL; contents stay out of the light
  list), the editor lists stored attachments with Remove
  each, and editing appends/removes by index (caps re-checked
  across old + new; bad index refused, draft untouched).
  A webhook trigger's shown-once secret lived only in an
  auto-dismissing toast with no Copy button: it now stays
  60s with Copy code, and a failed copy re-shows it.
  Calculator/converter printed raw floats
  (0.30000000000000004); answers now use ten significant
  figures. Bill split with every line unreadable named the
  lines instead of "Add at least one expense". Safety
  floors unchanged: email never auto-sends, automations/
  triggers/connections start switched off. Proof: browser
  re-verified desktop + 390px (append/remove, copy to
  clipboard, 0.3, 0.6213711922 mi); new
  tests/test_roundo_c_auto_calendar_life_email.py 8 passed
  isolated; affected g3/p7_9/p7_10/lane_c/p8/fix42/roundn_d
  46 passed + 1 stale fix42 cc pin to current truth, then
  green; first-load pin green (lazy modules only).
- Round O lane D settings-search Back (2026-12-27, local
  lane branch `roundo-d` only; no merge/push/ZIP): phone
  Back from a settings-search result landing went straight
  to the Chat tab and the next Back left Sangam (the Round
  N residual), reproduced in real Chromium phone 390px +
  desktop 1280px on an isolated backend; Back from the
  results themselves did the same. The search now registers
  with the shared overlay Back stack: Back from a landing
  returns to the results with the words restored (desktop
  refocuses the search box; a phone does not pop its
  keyboard), Back from the results clears the search and
  stays in Settings, and only then does Back leave
  Settings. Clearing by tap/Escape/category/section chip
  consumes the entry (no dead Back), leaving the Settings
  tab disarms it, and a dialog over the landing still
  closes first. Same probe also re-verified: colour-vision
  modes change the palette and persist across reload,
  backup run completes restore-verified, bad settings
  import refuses in plain words, settings export
  downloads, no 340px overflow. Proof:
  tests/test_ro_d_settings_search_back.py (node harness
  over the real focus_trap module + wiring pins) and
  affected settings/Back suites isolated; first-load
  unchanged (settings page is lazy; 454,812/455,000 B gz).
  Residuals: public-links landing opens/focuses only
  after the slow section settles (~3 s desktop); the
  browser title can be overwritten by the pinned chat
  while Settings is active (chat lane). Windows/phone/
  owner retest remain the real proof.
- Round N merge seam (2026-12-27, local only; no
  file/push/merge): lanes A-E merged serially into
  development-one, comment trim, first-load re-pinned
  454,812/455,000 B gz (188 B headroom, budget
  unchanged), RN + pin tests 35 passed isolated, browser
  release exact CI command EXIT 0 (561 PASS), PoC
  changed-files PASS no new HIGH (44 files, 13 known
  baseline), secret grep 0. Residuals in CURRENT_STATE.
- Round N lane A residuals (2026-12-27, local lane branch
  `roundn-a` only; no merge/push/ZIP): sent-attachment buttons
  and div-modal Back, reproduced in real Chromium desktop +
  390px (isolated backend, mock provider). Sending two files
  showed "Open attached file 1/2" before and after reload —
  the message payload carried only file ids, so no button
  could name its file; media buttons said "Open image in tab"
  though the filename was already in the payload. GET
  /chats/{id} now names each message's files (one query for
  the page, scoped exactly like opening the file: a deleted
  or another account's file keeps the plain numbered label
  and never leaks its name; file-less messages keep their
  exact old shape), and the buttons say "Open
  quarterly-report.txt" / "Open pasted.png in tab" in-session
  and after reload, keyboard-reachable and working; Compare
  evidence names its files the same way. Back with a
  non-native div modal open left Sangam entirely
  (about:blank): shortcuts help, skill import, prompt
  variables and the search overlay were never registered
  with the shared overlay stack (Round M fixed nested stack
  + native dialogs). All div modals register now — those
  four plus slide presenting and the chat context menu — so
  Back closes the top one only and never leaves Sangam; a
  dirty skill draft asks before discarding and refusing
  keeps Back armed; nested confirm-over-shortcuts closes
  one at a time; manual Escape close leaves no dead Back.
  Proof: Chromium probe 22/22 desktop, 20/20 phone (390px);
  new tests/test_rn_a_attachment_names_modal_back.py plus
  RM-E/RL-E/RM-A suites 18 passed isolated; smoke e2e button
  names updated to the named labels (stricter, none
  weakened). First-load 454,680/455,000 B gz (320 B
  headroom, budget unchanged; coordinator re-pins at seam).
  Windows/phone/owner retest remain the real proof.
- Round N lane B cold start + welcome/login/setup
  (2026-12-27, local lane branch `roundn-b` only; no
  merge/push/ZIP): fresh-database startup was paying one
  WAL fsync per schema statement — the SQLite driver's
  legacy isolation only auto-BEGINs before DML, so all 544
  CREATE TABLE/INDEX statements in `init_db` autocommitted
  alone (fresh `db_ready_ms` 13.4-26.0 s on the loaded VM;
  `create_all` alone 16,640 ms sync vs 414 ms inside an
  explicit BEGIN). `init_db`, `reset_db` and the FTS
  settings toggle now open the SQLite transaction
  explicitly (`_begin_schema_transaction`): one commit for
  fresh creation and every upgrade step, and a failed
  upgrade rolls back whole instead of half-applying.
  After: fresh `db_ready_ms` 653-1,908 ms, warm restart
  178-436 ms (was 299-786 ms), fresh server health
  32.5 s -> 7.2 s end-to-end on the loaded VM; import
  (~2-5 s under load) is now the biggest slice. Laptop
  timing unproven. Real Chromium desktop + 390px journey
  verified unchanged: pure welcome -> create account
  (plain short-password/mismatch errors, typed values
  kept) -> setup wizard (free model on this computer
  first, Gemini free-starter default, key optional,
  rejected key "not saved", cloud draft kept across Back,
  Ollama not-reachable verdict plain) -> skip banner,
  "No model yet", composer draft kept across reload;
  390px wrong-password plain error with username kept,
  no horizontal overflow, no page errors. Proof: new
  `tests/test_roundn_b_coldstart.py` 5 passed isolated
  (BEGIN-first shape reproduced failing before the fix,
  atomic rollback, upgrade restore with data kept,
  wording pins, first-load budget), targeted fix4/fix6
  init tests and p13/p15 perf suites green. First-load
  unchanged 454,380/455,000 B gz (no frontend change).
- Round N lane C chat/thinking/suggestions/voice/research
  (2026-12-27, local lane branch `roundn-c` only; no
  merge/push/ZIP): deep journeys in real Chromium desktop +
  390px (send/stream/Stop/queue, Continue, edit/regenerate,
  Thinking real steps, suggestion chips, draft on
  failure/reload/switch, dictation, read-aloud, research)
  reproduced one genuine defect: a Research/manual web
  search that failed or found nothing left no plain note on
  the reply — the truth sat only in the collapsed Thinking
  steps, so the reply looked web-backed when written
  without sources, and an auto-search failure would still
  have claimed it searched. The stream now carries
  `web_search_notice`, the reply shows "Web search
  unavailable — written without web sources" (or the
  no-sources words) live and after reload
  (`generation.web_search_status`), winning over the
  auto-search claim. Verified working unchanged: queue
  while streaming, Stop returns the queued words to the
  draft, Continue on truncated/interrupted replies, edit/
  regenerate, Thinking expand/collapse with real steps,
  chips filtering junk and protecting the draft, plain
  stream error with draft kept + Retry, dictation
  tap-to-stop editable text, plain mic-refused/no-engine
  errors, research citations labelled under "Context
  supplied to the model". Proof: new
  `tests/test_roundn_c_chat.py` + auto-search suite green
  isolated; Chromium re-probe shows the note live and
  after reload; first-load 454,637/455,000 B gz (363 B
  headroom, budget unchanged).

- Round N lane D edit-Undo (2026-12-27, local lane branch
  `roundn-d` only; no merge/push/ZIP/file): deep journeys in
  real Chromium desktop + 390px, Asia/Kolkata (documents
  create/edit/export .docx, code block in preview,
  design/media/email honest empty/connect states,
  automation create/edit, calendar event + reminder,
  life money, habit rename) found one defect class:
  editing a life entry (money included), renaming a
  habit, editing a calendar event and editing an
  automation saved with no way back, while every delete
  beside them journals an Undo and the agent-tool edits
  already journal theirs — a mistyped amount or moved
  event was permanent unless remembered exactly. All
  four edit saves now journal a conflict-guarded Undo in
  the same transaction and offer it in the save toast;
  no-change saves and pure automation on/off toggles
  journal nothing, automation secrets are never
  journaled, and undoing an automation edit restores
  the previous settings switched off for review (never
  auto-activates; email still never auto-sends).
  Verified in Chromium: money 450→4500→Undo→450, habit
  rename→Undo, event edit→Undo, automation message
  edit→Undo restored and still off, document export
  download, 390px calendar no horizontal overflow, no
  page errors. Proof: new
  `tests/test_roundn_d_edit_undo.py` 7 passed +
  `test_g3_life_email.py` 6 passed isolated (13 total,
  scratch `~/workspace/scratch-rnd`); first-load
  unchanged 454,380/455,000 B gz (620 B headroom; lane
  files are lazy). Residuals: design draft/reload and
  media gallery remove/Undo not re-driven this lane
  (covered by Round L/M lanes; empty states verified);
  Windows/phone/provider proof still owed. Not perfect,
  gate not passed.
- Round N lane E settings/design, backup/share,
  phone/accessibility (2026-12-27, local lane branch
  `roundn-e` only; no merge/push/ZIP): deep journeys in
  real Chromium desktop + 390/340px reproduced four
  genuine defects. Settings search dead-ended on natural
  phrases ("how do i backup", "my password", "make text
  bigger", "turn on dark mode" all 0 matches) while
  "the"/"a"/"i" flooded 38/84/61 — filler words are now
  dropped in section/control matching too, and a
  filler-only query matches exact label words only
  ("about" still finds About). The public-link revoke
  place was unsearchable ("share" found only packages,
  "revoke" only paired devices, "public link" the wrong
  section); Review public conversation links is a search
  result now and landing opens its collapsed list —
  verified publish (absolute link) → public open →
  search-landing revoke on 390px. The colour-vision hint
  measured 611px at 390px and clipped off the right edge
  (flex:none); it shrinks and wraps now, no overflow at
  390/340px. Backup restore words never said where the
  current sangam.db lives, omitted the -wal/-shm replay
  hazard and the loss statement; the plain steps name
  SangamData/history/sangam.db, both sidecars, and that
  newer data is absent from a restored copy (one-click
  restore still not built, quarantine words kept).
  Verified working unchanged: theme/accent/colour-vision
  whole-app + persistence + AA contrast pairs, save
  retry on reconnect, backup create + restore-verified,
  delete-account findability/focus, 44px phone targets,
  visible keyboard focus, Back in settings/overlays.
  Proof: new `tests/test_rn_e_settings_backup_phone.py`;
  first-load 454,417/455,000 B gz (583 B headroom,
  budget unchanged). Windows/phone/owner retest owed;
  not perfect, gate not passed.

- Round M lane A chat journeys (2026-12-27, local lane
  branch `roundm-a` only; no merge/push/ZIP): deep chat
  journeys in real Chromium desktop + 390px (code
  copy/run/more-actions, Analyze, suggestion chips,
  Thinking expand/collapse, attachments
  upload/preview/remove, Continue, plain errors, honest
  labels) reproduced six genuine defects. c++/c#/f# code
  blocks were labelled just "code" and downloaded as
  `code.txt` (language pattern excluded `+`/`#`); common
  languages (html, java, rust, go, ruby, php, markdown,
  jsx/tsx) also downloaded `.txt` — labels and extensions
  are real now (`code.cpp` verified). A fast reply settled
  as "Thought for 0.0s"; it says "under a second". An
  unreadable attachment said only "Unsupported file type —
  1 file was skipped"; it names the file and what Sangam
  can read. A picture sent to a text-only model said
  "Choose a model that accepts Chat images"; it now says
  the model cannot look at pictures, names the file, and
  gives the next step (all four sites). "analyze 42" /
  "analyze jan 100" fell through to a model or a no-model
  dead end; one stated number now earns plain instant
  guidance ("give at least two numbers", example shown),
  while document references ("analyze chapter 5") and
  prose look-alikes still fall through, and
  median/mode/range of one number answer instantly. The
  Thinking step "Read 1 attached/source file" is plain
  file words now, and the "Summarize a document" card
  says "Attach the document first" instead of leaving a
  prompt about an attached document with nothing attached.
  Verified working unchanged: code Copy/Run/More/Edit,
  Run plain errors, chips + draft protection, Thinking
  real steps, attachment preview/remove/re-add and
  send-while-uploading queue, Continue (incomplete code
  and length-truncated), plain stream error with draft
  kept + Retry. Proof: new `tests/test_roundm_a_chat.py`
  8 passed isolated; affected Analyze/stats suites 79
  passed + 1 stale pin updated to the new guidance
  (re-run green); first-load re-pinned 453,832/455,000 B
  gz (1,168 B headroom, budget unchanged); Chromium
  re-verified desktop + 390px, no overflow/page errors.
  Residuals: sent-attachment buttons still do not name
  the file ("Open attached file 1/2" after reload);
  Analyze of an attached CSV still needs a model.
  Windows/phone/owner retest remain the real proof.
- Round M lane B beginner setup + residuals (2026-12-27,
  local lane branch `roundm-b` only; no merge/push/ZIP):
  fresh journey in real Chromium desktop + 390px (welcome ->
  account -> setup -> model choice -> first chat, no-model and
  mock-model) reproduced the two named residuals. Setup step 1
  made the online path primary and its cloud step defaulted to
  OpenAI (paid, key needed); the free on-this-computer path is
  now first and primary (honestly "not ready until Sangam
  checks"), a key is stated optional, and the cloud step lists
  Gemini/Groq first labelled "free starter key" with Gemini
  preselected. Settings Provider keys likewise puts the free
  no-key Ollama row first instead of last. Automatic model
  choice presets showed raw slugs ("mock::smoke-test" for every
  task); presets, routing rules, combos (steps + strategy),
  aliases, quota, performance and score-check rows now show
  plain human model/provider names, with saved-but-not-connected
  models labelled as such. Cold start measured honestly on the
  shared VM under parallel-lane load (load avg up to 8.5):
  before, fresh data home health 10.4-11.7 s wall and warm
  restart 6.6-9.2 s; import+create_app ~1.6-1.9 s CPU spread
  over ~974 modules with no single fixable hog. The one genuine
  waste: fresh-database create_all ran checkfirst — 376 PRAGMA
  table_info statements asking an empty database whether its
  tables exist, after the one sqlite_master scan had proved it.
  The scan-proven-empty path now skips checkfirst (939 -> 563
  fresh init statements; upgrades keep the exact old path);
  after, fresh health 6.5-9.6 s and warm 4.5-6.6 s wall under
  heavier load — direction only, wall numbers are noisy here.
  Proof: new `tests/test_rm_b_beginner_setup.py` plus affected
  onboarding/provider/perf suites 55 passed isolated, and
  routing/settings/welcome/first-load suites 64 passed
  isolated; Chromium re-verified desktop + 390px (free path
  primary, Gemini default, Ollama-absent honest, no-model
  "10 + 5 = 15" first chat, mock first chat, presets human
  names, no page errors). First-load unchanged 453,382 /
  455,000 B gz. Windows/phone/owner retest remain the real
  proof; not perfect, gate not passed.
- Round M lane C projects/notebooks/automation (2026-12-27,
  local lane branch `roundm-c` only; no merge/push/ZIP): deep
  customer journeys in real Chromium desktop + 390px (project
  create/chat/file/task/search, notebook note/source/find,
  automation create/edit/run-now/delete-Undo, workflow
  template canvas + AI draft) reproduced genuine defects.
  Adding a notebook source meant typing an internal
  note/file/chat id (a note's title was refused) and the
  source list showed that raw id; sources are now picked by
  name, the list API carries a human label (deleted targets
  say so plainly), and the screen speaks plainly (Find in
  this notebook, ready-made transforms, no context-mode/
  retrieval/seed jargon). Project task statuses showed raw
  values (in_progress); badge and picker now use the plain
  labels the Agents Tasks view already had, stored values
  unchanged. Canvas said Node/Edge/subgraph/pinned; it now
  says Step/Wire/reusable group/saved sample. Safety floors
  verified in the journey, unchanged: new automation and
  template workflow start off, Run now unavailable while off
  with the plain reason, scheduled runs off by default,
  AI draft failure created nothing, delete Undo restored
  the automation turned off. Proof: new
  `tests/test_rm_c_projects_notebooks_automation.py` plus
  affected notebook/project/automation/workflow suites
  78 passed + 1 stale validation pin updated and re-run
  green (10 passed with the new file); Chromium journey
  15/15 desktop + 390px, picker adds the note by name and
  the source row shows its title, no overflow/page errors.
  First-load unchanged 453,382/455,000 B gz (lazy modules
  only). Windows/phone/owner retest remain the real proof;
  not perfect, no zero-defect claim.

- Round M lane D design/media/calendar/life/email/backup
  (2026-12-27, local lane branch `roundm-d` only; no
  merge/push/ZIP): deep customer journeys in real Chromium
  desktop + 390px. Fixed three reproduced defects. Backup:
  a short/relative destination was accepted and resolved
  against the backend's working folder — the Sangam program
  folder in both launchers — so the copy landed where an
  update could remove it; it is now refused plainly before
  anything is written (blank = Sangam's own backup folder,
  full paths unchanged; a relative `SANGAM_BACKUP_DIR`
  resolves against the data home). This supersedes the
  P51B120-D "report relative as full path" behaviour and
  its pin follows. Design: "New design" cleared the screen
  but not the saved-project pointer, so a reload brought
  the old prototype back; a saved design system lost its
  download row on reload; an applied refinement's cleared
  words could resurrect — all three now persist truthfully.
  Media: the job box placeholder now names what each kind
  needs (Transcribe asks for the gallery code up front
  instead of refusing typed words after Create). Verified
  working: design generate with no model (plain error,
  brief kept), guide check/save/download; media honest
  failures + storyboard film + gallery search; calendar
  create/edit/all-day/search/.ics; life add/done/export +
  habits; goals add/reload; email draft save/reload,
  send-with-no-account refused plainly, edit-cancel
  confirm (never auto-send); backup run + verify restore
  and export-my-data download; restore stays honest
  manual steps (in-app one-click restore still not built).
  Proof: new `tests/test_roundm_d_design_media_backup.py`
  + Round L D + P51B120-D 21 passed isolated; wider backup
  suites 45 passed; Chromium re-verified desktop + 390px
  (no overflow/page errors); frontend 199 modules
  parse+link; first-load unchanged 453,382 / 455,000 B gz.
  Windows/phone/owner retest remain the real proof; not
  perfect, no gate claim.
- Round M lane E phone/accessibility/settings/Back
  (2026-12-27, local lane branch `roundm-e` only; no
  merge/push/ZIP): the two RL-E residuals are fixed.
  Nested overlays (drawer > profile) pushed one history
  entry each but a manual close consumed only one, so
  tap-closing both — or choosing Settings from the
  profile — left a dead entry (next Back did nothing
  visible). One entry now represents the whole overlay
  stack: Back closes the top overlay and re-pushes the
  entry while more remain, closing the last by tap or
  Escape consumes it, and a destination replaces it.
  Native modal dialogs were never registered, so Back
  switched the tab underneath (Settings import review)
  and then left Sangam with the dialog open; every
  `showModal()` now registers centrally in
  `focus_trap.js` — Back is the Escape twin, so a busy
  dialog preventing `cancel` while saving also refuses
  Back — and the shared confirm dialog registers its
  cancel close the same way. Fresh journeys verified in
  real Chromium (390px + 320px): settings search finds
  colour vision (both spellings) and delete account and
  lands focused in view, colour-blind mode applies
  whole-app and persists across reload, delete-account
  wrong-password and bad-import/wrong-password errors
  are plain, Design and Settings have no sub-44px or
  unnamed targets and no horizontal overflow, keyboard
  focus is visible and trapped in the drawer. Proof:
  new `tests/test_rm_e_phone_back_dialogs.py` (node
  harness, 17 sequence checks) + RL-E/RK-E and the ten
  first-load pins green isolated; affected suites green
  after one stale auth-import pin (red on the base)
  followed current truth; frontend 199 modules
  parse+link. First-load 453,930/455,000 B gz (1,070 B
  headroom, budget unchanged; exact pins re-pinned).
  Windows/phone/owner retest remain the real proof.
- Round L lane A chat journeys (2026-12-27, local lane
  branch `roundl-a` only; no merge/push/ZIP): deep chat
  journeys in real Chromium desktop + 390px (long reply,
  code copy/download/Run/more-menu, Analyze mode + numeric
  Analyze, suggestion chips, plain errors) reproduced
  three genuine defects. A complete ````markdown example
  wrapping a ``` block got no suggestion chips — the chips
  route counted fence lines (odd = "incomplete") while the
  screen is fence-aware; it now uses the same fence-aware
  check, which also catches a still-open ```` block with a
  ``` line inside. Continue duplicated a short repeated
  last code line when the cut had no trailing newline
  ("x += 1" ran twice, a repeated "}" glued as "}}"), and
  Continue inside a ````/~~~ block ate the inner example's
  closing fence and glued a starting fence onto the cut
  line ("x = 1```"); only a fence that could reopen the
  open block is stripped now and a starting fence is its
  own line, mirrored backend + lazy JS join so display ==
  saved. One stale mirror pin in `test_fix44_backend`
  (red on the base) follows the current trimEnd compare.
  Proof: new `tests/test_roundl_a_chat.py` 4 passed
  isolated; affected continuation/chips suites 143 passed
  + that 1 stale pin, re-run green after the pin fix;
  Chromium re-verified desktop + 390px (chips appear,
  Continue joins one code block, no overflow/page
  errors). First-load unchanged (lazy join module only),
  within the 455,000 B gz budget. Windows/phone/owner
  retest remain the real proof.
- Round L lane B model + voice honesty (2026-12-27, local
  lane branch `roundl-b` only; no merge/push/ZIP): reproduced
  in real Chromium desktop + 390px (fresh beginner, no model /
  mock model, Ollama absent). Auto/combo/alias picker entries
  no longer claim reasoning/tools/documents/citations/
  structured output no connected model has (thrifty claims
  only from free/local models). Serve & test and download
  verdicts name the real fix (free Ollama install at
  ollama.com/download, model not downloaded) instead of
  "try again in a moment". Keys settings: ten providers no
  longer look mandatory ("No key yet (optional)"), each with
  a Get-a-key link; wizard names free starter keys.
  Connection check shows the real version, actually checks
  Ollama, drops never-checked rows, and doctor fixes point
  at Models & providers › Keys in plain speaking/listening
  words. Browser voice typing/read-aloud switches default
  on and really gate their lanes (off explains plainly);
  wake-word help no longer promises release-to-send —
  dictation lands editable. A local model marked "does not
  fit" asks before downloading. First-load unchanged at
  453,382 / 455,000 B gz (growth offset in the generated
  settings-core header; no pin edits).
- Round L lane C projects/automation/life/email (2026-12-27,
  local lane branch `roundl-c` only; no merge/push/ZIP):
  deep customer journeys in real Chromium (desktop + 390px)
  over projects, automation builder canvas, calendar/life
  and email compose were honest; the one genuine defect was
  the scheduler-off residual — a switched-on automation said
  "scheduled runs are off in this Sangam, so it will not run
  by itself" with no way in the UI to turn them on (only a
  launch environment variable). Now the Automations page
  shows a plain Scheduled runs card with a Turn on/off
  button (`GET/PUT /api/scheduled-runs`, backend-owned
  settings-blob switch, env opt-in still honoured and named
  as the source); scheduler truth on automations, triggers,
  workflows and night work follows env OR the switch, and
  both scheduler loops check it each tick so no restart is
  needed. Safety floors unchanged: the switch alone runs
  nothing (items still born off, each switched on itself),
  send/spend/publish/delete still ask (never Always), a PAT
  or paired phone cannot flip it, the agent cannot set it,
  and restore quarantine switches it back off. Workflows
  and Night screens now say where to turn it on in plain
  words. Proof: reproduced before, verified after in
  Chromium desktop + 390px (card, turn on, banner/badge
  clear, next run shown, turn off restores the honest
  banner; no overflow); lane + affected tests 48 passed
  isolated; first-load unchanged 453,382 / 455,000 B gz.
  Windows/phone/owner retest remain the real proof.
- Round L lane D design/media/backup/settings (2026-12-27,
  local lane branch `roundl-d` only; no merge/push/ZIP):
  deep customer journeys in real Chromium (desktop +
  390px) reproduced and fixed: gallery "Search history"
  now filters the gallery cards (it said "No history
  matches" above a full gallery) and status/code search
  matches as its placeholder promises ("done", "failed",
  the mj- code); Settings > Backups now says plainly how
  restoring works (not a button yet: close Sangam, copy
  the backup's sangam.db back, start again — send/sync/
  spend connections come back switched off for review,
  keys kept); Settings search "Export your data" now
  matches the file (settings and chats; importing is
  settings-only); the Design tab brief, refinement and
  design guide survive a page reload (per-account draft,
  cleared by New design). Proof: new lane tests +
  media-history seam 6 passed isolated; affected
  design/media/settings/backup set 33 passed with 2
  pre-existing stale-pin failures in untouched files
  (workflows triggerLabel, theme contrast debounce);
  first-load unchanged 453,382 / 455,000 B gz (lazy
  files only, no pin edits); secret scan 0. Windows/
  phone/owner retest remain the real proof.

- Round L lane E phone/accessibility/speed (2026-12-27,
  local lane branch `roundl-e` only; no merge/push/ZIP):
  phone Back no longer leaves Sangam from an open overlay
  on the first history entry (drawer, tab picker, composer
  More, model picker, sources picker, profile, notifications,
  palette, sign-in — each pushes one history entry, Back
  closes only the top one, focus returns to the trigger;
  nested drawer+profile and picker-to-Settings verified in
  real Chromium at 390px). Composer targets wrap at 44px
  at <=340px for everyone instead of shrinking to 40px
  (320px verified, no overflow). First open with setup owed
  no longer probes /models and /providers 4x each (setup
  trusts the boot catalogue, single-flight rechecks;
  measured 2x). settings/open.js, artwork_core.js and
  project_sources.js lazy-load on use, offsetting the new
  wiring: first load stays exactly 453,382 / 455,000 B gz,
  budget and pins unchanged. Windows/phone/owner retest
  remain the real proof.
- Round K merge seam (2026-12-27, local only; no
  push/merge-to-main/ZIP): lanes A-E (each one commit
  off `b7da9b426`) merged serially `--no-ff` into
  `development-one`; CHANGELOG kept every lane entry,
  first-load pins in 10 files re-measured on the merged
  tree at 453,382 / 455,000 B gz (1,618 B headroom,
  budget unchanged). Lane E (no separate entry above):
  44px composer targets down to 341px with an
  accessibility wrap, design-token literals, and lazy
  document-drafts first-load reclaim. Seam proof: RK
  tests 46 passed isolated; affected pin/design/
  channels seam 84 passed isolated; browser release
  exact CI command EXIT 0, 561 PASS, no SKIP (stale
  e2e expectations updated for labelled citations,
  plain run/task words, early setup load, slider
  name and the async tab close — no check weakened);
  PoC changed-files PASS, no new validated HIGH;
  secret scan 0 in 2,935 files; frontend 199 modules
  parse+link and node --check clean. Windows/phone/
  owner retest remain the real proof.
- Round K lane A residuals backend (2026-12-27, local lane
  branch `roundk-a` only; no merge/push/ZIP): project list/
  search and notebook note search now find non-ASCII case
  variants (café finds CAFÉ, CAFÉ finds "Café …"), and project
  search results plus knowledge note results show the matched
  snippet explaining a body-only match. A daily workflow can
  start at 9:00 India time (IST) as well as 9:00 world time
  (UTC) — the timezone is a validated workflow setting, shown
  in the list/canvas, and an unknown stored timezone refuses
  plainly instead of silently starting in UTC. The memory
  list pool no longer silently caps at 200: it pages until
  the asked-for count (up to 1,000) is really filled, so
  search/scope post-filters cannot starve it. Document
  search snippets for big texts locate the match in Python
  over size-bounded fetches instead of SQLite lower() over
  each megabyte (seeded 20 x 1.1 MB documents, needle at the
  end: knowledge document search ~0.32-0.50 s before,
  ~0.10-0.20 s after on the throttled VM; the remaining time
  is the full-text scan itself, faster search stays the
  opt-in Settings toggle). First-load unchanged (lazy
  modules only), within the 455,000 B gz budget.
- Round K lane B beginner/provider (2026-12-27, local lane
  branch `roundk-b` only; no merge/push/ZIP): key-test and
  model-refresh verdicts now name the real failure in plain
  words — rejected key, no credits/billing limit, provider
  limiting requests, unreachable, provider trouble, or an
  accepted key listing no models (probe classifies
  402/quota shapes and 429; `reason` on the response, older
  clients ignore it). Setup no longer tells an empty balance
  to check the internet, and no longer saves/claims
  "connected" for a key with zero models. Settings refresh
  no longer toasts success "Fetched 0 models" for a rejected
  or unreachable key (endpoint no longer reports success it
  did not prove); auto-assign carries the same reason and
  assigns nothing on an empty catalogue. Key-pool rows now
  show the resting minutes and the stopped reason (dead
  label-vs-state comparison), pool add/replace say "not
  tested yet" like the main save, and the welcome card's
  Open Settings lands on Provider API keys. Verified in
  real Chromium desktop + 390px, fresh no-model account:
  draft kept through setup/send/reload, overflow 0.
  First-load 454,587 / 455,000 B gz (413 B headroom, budget
  unchanged; history comments in models.js shortened).
  Tests: new `test_rk_b_beginner_provider` (22) + REF-3 +
  RJ-B 42 passed isolated; probe/auto-assign neighbours
  11 passed isolated.
- Round K lane C voice + research citations + documents
  (2026-12-27, local lane branch `roundk-c` only; no
  merge/push/ZIP): an early mic tap, before voice setup
  knew whether a local speech engine exists, fell into
  the recording lane and failed although browser voice
  typing was ready — it now waits briefly ("Checking
  voice setup…") and falls back to browser voice typing,
  never a recording posted to an engine that may not
  exist. Browser-lane Hinglish landed as heard while the
  mic promised a clean English prompt; the title now
  promises editable words, never auto-sent, and Hinglish
  or Devanagari words get a plain "Words shown as heard"
  note pointing at the local engine that translates.
  Research sources now carry their [S#] label, citation
  markers in the report and per-question findings link
  only to real sources with safe web URLs (an invented
  [S99] stays plain text; javascript:/credential/relative
  URLs were already plain), and a failed run no longer
  says "a deeper run may help" when search itself was
  blocked. Document export to Excel/ODS/CSV kept only
  the first table — heading, prose, bullets and later
  tables vanished silently — and prose with one comma
  was parsed as CSV (literal "# Title"); every block now
  exports in order and plain CSV text still grids.
  Verified in real Chromium desktop + 390px: dictation
  editable/not auto-sent, error toasts plain, all 11
  document formats download and open with content.
  First-load 454,944 → 454,910 B gz (headroom 56 → 90 B,
  budget 455,000 unchanged). Tests: new
  `test_rk_c_voice_research_documents` (7 passed
  isolated); voice/research suites 159 passed isolated;
  combined export/sheet run reached 64%+ with no
  failures before the 540 s runner timeout under lane
  contention (not a green run, recorded plainly).
- Round K lane D design/automation/notifications
  (2026-12-27, local lane branch `roundk-d` only; no
  merge/push/ZIP): the Email workflow step offered
  Draft-or-send but the promised confirm tick existed
  nowhere in the UI, so send mode could never be saved
  except by hand-editing JSON — the tick is now a real
  checkbox in the step (backend still refuses send
  without it, switch-on still asks the send
  acknowledgement). A manual Run-now automation
  notification no longer claims it was scheduled, the
  repeated-failure alert speaks plain words, and a
  workflow needs-attention notification no longer says
  "Open the run" twice. Notifications now have an Open
  button to their workflow/automation; recent workflow
  runs use plain status words, name the real Activity
  button, and open. After typing a custom accent
  colour, the Soft/Text/Contrast readout refreshes
  once the colour applies instead of showing the
  previous colour's values. First-load comments in
  eager files trimmed honestly: 454,465 / 455,000 B gz
  (535 B headroom, budget unchanged, pins re-measured).
  Verified in real Chromium desktop 1280 + phone 390.
- Round J lane A restore/import quarantine residual
  (2026-12-27, local lane branch `rj-a` only; no
  merge/push/ZIP): a restored/copied database revived
  integration rows with stored credentials live —
  result-posting connections (Slack/GitHub/webhook),
  notification channels (Telegram/email/Gotify), email
  and CalDAV accounts, private calendar subscriptions,
  watched folder/repo syncs, telemetry export, provider
  connections, public embed widgets and published-page
  links — while the plain summary said nothing needed
  switching off (reproduced on a scratch restored DB).
  Quarantine now switches those rows off (notification
  channels via the existing auto-disable with a plain
  reason Settings already shows; saving or a successful
  test turns them back on), revokes published-page
  links (republish mints a fresh one), keeps every row
  and encrypted credential for deliberate re-enable,
  counts only rows that were actually live, and names
  each kind in the restore summary. The Backups hint
  now says restored connections that can send, sync or
  spend come back switched off with saved keys kept.
  Tests: new `test_rj_a_restore_integrations` (4) +
  RI-D/SB-04 (20 passed isolated); backup/restore,
  channels, integrations, Gotify and distribution
  suites 48 passed isolated; first-load budget pin
  green.
- Round J lane B onboarding + model setup + login focus
  (2026-12-27, local lane branch `rj-b` only; no
  merge/push/ZIP): Back to welcome → Begin returns to
  the field being typed in (password characters no
  longer land in the filled username); a failed
  sign-in selects the wrong password so retyping
  replaces it instead of appending; register/reset
  check all password rules before submit; the submit
  button no longer disables itself and drops keyboard
  focus while signing in. First-run setup starts in
  parallel with boot and probes in parallel (appeared
  3.1 s after sign-up here, was 12–21 s), Back keeps
  the chosen provider and pasted key (memory only),
  the name greeting follows typing, path buttons say
  "online provider" / "free model on this computer",
  and "Check Ollama" no longer claims Ollama is
  running when it is not (backend reachable header).
  "Connect a provider" and Overview's "Add a key or
  local model" land on Provider API keys, not the
  empty model catalogue; no more "No models match
  that search" with no search typed. Verified in
  real Chromium desktop + 390px, fresh no-model
  backend, overflow 0, no page errors. First-load
  source within the unchanged 455,000 B gz budget.
- Round J lane C chat history/search + artifacts panel +
  code runner (2026-12-27, local lane branch `rj-c` only;
  no merge/push/ZIP): searching CAFÉ now shows the matched
  snippet explaining the chat result (snippet query was
  single-form; SQLite LIKE folds ASCII case only), and
  artifact list search CAFÉ finds "Café notes" by title
  and content (same variant-OR chat search already used,
  now shared as `case_variants`). Verified in real
  Chromium desktop 1280 + 390px: sidebar search/snippet/
  no-results, open chat, Run Python (output/error/timeout/
  truncation/non-Python refusal), Edit code -> version kept
  -> Run edited, Open code in Documents panel, chat
  delete -> Undo. No frontend change; first-load unchanged.
- Round J lane D image/design gallery + automation
  templates + notifications/telling (2026-12-27, local
  lane branch `rj-d` only; no merge/push/ZIP): the
  telling strip now shows on open (the next-open digest
  response was treated as JSON, so finished-work updates
  hid until the minute poll); switching on a manual
  workflow says it runs only when you press Run and to
  change Starts on the canvas to run by itself, and the
  daily 9:00 start is labelled world time (UTC); a
  manual run's notification no longer claims it was
  scheduled; template and Monday-routine cards speak
  plain words (no node/subgraph/approval-value/endpoint
  jargon, no "Monday morning" for 09:00 UTC, no
  "0 event(s)"); the image gallery can remove a card
  with Undo (file stays), Re-run is honestly off when
  no prompt was saved, design's empty preview points
  above not left, and title-less notifications never
  show a raw kind code. Templates/routines still start
  switched off. Verified in real Chromium desktop +
  390px (overflow 0). First-load unchanged (lazy
  modules only), within the 455,000 B gz budget.

- Round J lane E settings design customisation + phone
  gestures/nav + accessibility screen-reader labels
  (2026-12-27, local lane branch `rj-e` only; no
  merge/push/ZIP): "Larger touch areas" now means 44px
  everywhere (it measured the default 40px on desktop,
  tabs 32px); the phone drawer swipes away and a sideways
  swipe on chat no longer becomes the browser's swipe-back
  out of Sangam; the open drawer is modal for screen
  readers (dialog + inert page behind, welcome inert
  untouched); design sliders announce the shown words
  (105 percent, 14 pixels) not raw stored numbers; the
  phone theme button names the current theme; resizing
  phone to desktop with the drawer open no longer drops
  focus to the page body. Verified in real Chromium
  desktop + 390px. First-load 454,740 / 455,000 B gz.
- Round J lane F habit Undo + knowledge search/speed
  (2026-12-27, local lane branch `rj-f` only; no
  merge/push/ZIP): deleting a habit now journals an
  Undo (habit + whole tick history, same ids,
  conflict-guarded, refuses plainly into a full
  100-habit list) and the screen offers it — it was
  the remaining permanent delete beside life entries
  that restore. Knowledge search agrees with itself:
  every word must match (quoted = one phrase) for
  documents, memories and notes, as chats already
  did — "cat budget" missed the document holding
  both words and '"budget review"' found nothing
  outside chats. Snippets no longer flatten/haul
  whole texts: window-first snippet (~200 ms ->
  ~2-15 ms per 1.1 MB text), SQL substr window for
  file snippets, first matching message per chat
  chosen in SQL (chat-list + knowledge search).
  Seeded knowledge search (20 x 1.1 MB documents +
  3,000 matching messages) ~3.9 s -> ~0.32-0.41 s
  on the throttled VM (later rerun under heavier
  lane load 0.61-1.39 s; document leg still scans
  extracted_text, opt-in FTS unchanged). First-load
  unchanged 453,859 / 455,000 B gz (life.js lazy).
- Round I lane A memory/personalisation + goals/habits
  (2026-12-27, local lane branch `ri-a` only; no
  merge/push/ZIP): memory chips/counts plain
  Fact/Event/How-to (was episodic/semantic/procedural);
  forgetting a memory (Settings, Knowledge, pinned)
  offers the journaled Undo instead of claiming
  permanent; Knowledge rows label Importance; memory
  rows wrap on a 390px phone; personalisation preview
  uses the local (IST) date and only offers renames
  that really show (Overview, not dead Search/Home);
  memory toggle words say the on/off effect; goals
  gain Edit/Mark done/Reopen/Delete with Undo and
  plain status words; one empty-task message.
  Undo-restored memories (naive-UTC stamps) no longer
  crash the memory list sort and empty it silently.
  Verified in real Chromium desktop + 390px, IST.
  First-load unchanged 453,357 / 455,000 B gz.
- Round I lane B approvals/compare/council honesty
  (2026-12-27, local lane branch `ri-b` only; no
  merge/push/ZIP): approval strip no longer offers
  Always for delete/publish/spend/send tools (it
  failed on click), tray Always works instead of
  404ing, inbox cards name the note/page/query,
  Agents > Approvals stops saying "Nothing needs
  you" under waiting strip approvals and shows
  plain tray/always words; council says about 9
  calls to one model over 3 rounds (slower/costlier
  than one reply) and Compare says each picked
  model is a separately charged reply. Verified in
  real Chromium desktop + 390px. First-load
  453,467 / 455,000 B gz.
- Round I lane C learn/courses + files/library
  (2026-12-27, local lane branch `ri-c` only; no
  push/merge/ZIP): a graded quiz now finishes the
  lesson in progress (it stayed "0 of 1 finished ·
  resume: … (started)" forever), answering the check
  question records progress, and resume is a real
  Continue button instead of dead text. Quiz/outline
  teacher replies are validated like slides/scenario
  already were — unanswerable questions never reach
  the learner and unreadable replies say so in plain
  words instead of "not JSON" (slides/scenario/project/
  interactive wording aligned). Files keep the
  customer's own filename spacing/punctuation
  ("My Notes (final) #2 — café.txt" no longer becomes
  underscores, so searching the uploaded name finds
  it; very long names keep their extension), the
  delete-Undo status says the file is back instead of
  staying "… deleted.", and sizes read "1.7 KB" not
  "(1,620,000 bytes)". Verified in real Chromium
  desktop + 390px (overflow 0); first-load within the
  unchanged 455,000 B gz budget.

- Round I lane D share/export/import + backup/restore
  (2026-12-27, local lane branch `ri-d` only; no
  push/merge/ZIP): restore quarantine now deletes public
  chat/message snapshot links and switches off
  scheduled/webhook run triggers (webhook secret
  cleared) — a restored backup no longer revives a
  revoked link or armed triggers. Copied public share
  link is absolute (it was relative `/api/…` when Sangam
  served its own page). Confirm dialogs mount inside an
  open modal dialog, so revoking a public link can
  actually be confirmed. Default backup folder follows
  the one data home. Plain wording when a chat cannot
  have a public link. Verified real Chromium desktop +
  390px and API probes (expiry/revoke, corrupt/wrong
  import and backup files, authority keys skipped).
  First-load within the unchanged 455,000 B gz budget.
- Round I lane E keyboard/contrast/phone (2026-12-27,
  local lane branch `ri-e` only; no merge/push/ZIP):
  keyboard-only welcome -> login -> chat -> settings ->
  tabs verified in real Chromium (focus visible, order,
  menu/dialog traps, Esc restores focus, tablist arrows
  and Delete); measured text contrast passes AA on
  welcome, login, chat, settings and the tab picker in
  light/dark and deuteranopia/protanopia/tritanopia;
  phone 390px reaches every picker destination with no
  overflow and 44px targets. Five defects fixed: Back
  with the picker or phone drawer open now closes the
  overlay instead of switching the tab underneath;
  typing on a focused picker row searches instead of
  vanishing; the composer keyboard focus ring is a
  visible 2px focus-ring (was an 18% tint, ~1.3:1);
  status text on its soft tint clears AA in dark
  tritanopia and for dark reasoning (was 4.02-4.40:1);
  phone tabs keep 44px width when many are open.
  First-load 453,749 / 455,000 B gz (1,251 B headroom,
  budget unchanged).

- Lane RI-F speed + plain errors (2026-12-27, local lane
  branch only; no merge/push/ZIP): the two mirrored
  ~450-pattern secret lists compile lazily on first use
  instead of at import (contracts+response_events import
  CPU 0.55 -> 0.42 s median of 3 on the throttled VM; app
  import CPU ~2.13 -> ~2.02 s), and the background
  first-chat warm-up compiles them during welcome/sign-in
  so the first reply/error does not pay inline. Error
  sweep: no-model validation now says "Choose a model
  first, then send again." (was "Model is too short");
  upload-too-large, unsupported-type (hint no longer
  dropped by the error envelope), empty/mismatched
  upload, recording-too-large and provider rate-limit
  messages are plain words with a next step and MB, not
  MiB. Dead provider, bad key, provider 500, offline and
  wrong password already read plainly and are pinned.
  First-load budget unchanged (no frontend change).
- H lanes H1–H5 merged (2026-12-27, local only; owner
  order: no file, no push, no merge, just fix
  everything): H1 first-open/QR plain auth errors and
  duplicate-becomes-sign-in; H2 chat files/research
  honesty (.doc not offered, image claim follows real
  models, plain search failures); H3 projects/
  notebooks/calendar real Undo, search/edit/delete,
  multi-reminder + timezone-true calendar; H4
  automation/design/media Run-while-off honesty,
  delete Undo quarantined, gallery code resolves,
  plain status; H5 settings honest contrast, plain
  503s, search lookalikes. Seam: first-load
  453,357 / 455,000 B gz, browser release 561 PASS,
  PoC whole-tree PASS no new HIGH, secret grep 0.

- Lane H5 settings/design/accessibility (2026-12-26,
  local lane branch only; no merge/push/ZIP): contrast
  warning now measures the ink-mixed link colour actually
  on screen (a white/yellow accent falsely claimed links
  at 1.17:1) and names raw-accent marks at the 3:1
  non-text floor; the first custom colour re-checks after
  its lazy apply (it showed no warning). An authored
  plain-sentence 502/503 detail reaches the person
  instead of "try again in a moment" (raw exception text
  still never shows; 500 stays generic); a failed
  provider-key save restores its Save/Replace word
  instead of a check mark. Settings search drops prefix
  lookalikes when the exact place exists ('mic' no longer
  lists Microsoft 365, 'lan' no longer lists Language).
  Reset-design dialog says the colour-vision choice is
  kept. Verified in real Chromium desktop + 390px.
  First-load within the unchanged 455,000 B gz budget.
- G lanes G1–G6 merged (2026-12-26, local only; no push,
  no merge to main, no ZIP): G1 `lane/g1-chat-voice`
  `86573adf0`, G2 `lane/g2-search-library` `8a9fbfbab`,
  G3 `lane/g3-life-email` `21395a413`, G4
  `lane/g4-auto-create` `4e5990abd`, G5
  `lane/g5-settings-phone` `cd2e09e44` and G6
  `lane/g6-speed-splash` `ef1b4cc2e`, each one commit off
  `dde940aec`, merged serially `--no-ff` into the working
  branch (entries below). Seam: CHANGELOG conflicts kept
  every lane entry; merged first-load measured 455,130
  B gz, over the unchanged 455,000 budget, so lane
  comments in first-load files were trimmed back (no
  behaviour change) and exact pins re-pinned to measured
  454,837 / 455,000 B gz (163 B headroom, budget
  unchanged). Two pre-existing stale pins fixed:
  settings schema count 182/105 -> 183/106
  (`test_p51b85_settings`) and the `.tab` padding pin
  space-5 -> space-4 with an anchored slice
  (`test_bb_tabs_verification`). Browser e2e caught G4
  media announcements/Retry/Refresh dropping the job id
  and the `Error:` prefix — restored with the plain
  kind labels kept; e2e expectations updated for
  intentional G1/G2/G5 wording (quota out-of-credits,
  match snippets, shared empty state, Escape-clears,
  undoable Delete confirm, two contrast-warning homes).
  Proof: lane + modified + pin tests isolated 237
  passed; affected seam (undo, splash, knowledge/search,
  automation safety, tabs) 83 passed; browser release
  exact CI command EXIT 0, 561 PASS, no SKIP (local
  Python 3.12; CI 3.11); PoC gate whole-tree PASS,
  2,642 files, no new validated HIGH (223 known
  baseline, baseline not grown); secret-shaped 0 in
  2,913 scanned files; first-load 454,837 / 455,000
  B gz. `development` synced tree-equal (previous tip
  `443178082`). Windows GUI/installer/Search/taskbar/mic
  and owner laptop/phone retest remain the real proof —
  not claimed, not gate-passed, not perfect.
- Lane G1 chat provider errors plain + voice/mic
  (2026-12-26, local lane branch only; no merge/push/ZIP):
  "no credits" now classifies as quota/billing under any
  status (was invalid-request/rate-limit guidance), a 403
  model-access refusal no longer blames the API key,
  temporary chat shares the saved-chat plain-error
  classifier (401/no-credits were generic), the chat error
  banner's real guidance survives a language repaint (was
  overwritten with "connection dropped"), interrupted-stream
  words are plain (no terminal-event jargon or raw browser
  text), quota guidance names out-of-credits, and
  read-aloud goes straight to the browser voice when no
  server speech engine exists (was a doomed 503 first).
  Verified in real Chromium desktop + 390px: mic visible,
  dictation editable and never auto-sent, mic
  denied/no-mic/no-engine plain, draft kept on every
  provider error, Retry sends once, no-model draft survives
  reload. First-load 454,864 / 455,000 B gz on this lane
  (exact pins re-measured at seam). Windows mic/provider
  proof remains the owner's laptop/phone — not claimed.
- Lane G2 search + library/knowledge (2026-12-26, local lane
  `lane/g2-search-library` off `dde940aec`; no merge/push/ZIP):
  body-text search matches now show the matched snippet (sidebar
  chats, Files, Knowledge search, global search) instead of a
  bare title/filename; sidebar search shows one clear ×, not two;
  Knowledge search keyboard (arrows into results, Escape clears)
  and grammar ("1 result", "Memories") fixed; Library skills
  search uses the shared empty-state wording and hides unfiltered
  sections while searching; deleting an uploaded file is journaled
  with Undo (toast + undo list; over-cap files stay permanent and
  say so), stale upload status cleared, Knowledge header counts
  refresh after upload/delete/undo. Proof: real Chromium desktop
  1280 + phone 390 journeys, `tests/test_lane_g2_search_library.py`
  11 passed isolated; first-load 454,955 / 455,000 B gz (exact pins
  re-measured at seam, budget unchanged).
- Lane G3 calendar/tasks/life + email safety labels
  (2026-12-26, local lane branch only; no merge/push/ZIP):
  life entries (task/money/shopping/…) and habits can now be
  edited/renamed in place instead of delete + recreate
  (streak/history kept, kind named and fixed, money in/out
  labelled); habit "today" is the device's local day (IST
  after midnight no longer ticks yesterday or reads as a
  future date) and life "this month" money follows the
  user's timezone offset; due life reminders notify in-app
  automatically via the every-minute loop while Sangam runs
  (manual button kept as a re-check; calendar hint says the
  same); email compose/draft rows say plainly "Saving a
  draft never sends it" / "Draft — not sent" / AI-vs-template
  source, the send approval names From + To + Cc, and an
  impossible send (no account / no SMTP) is refused before
  any "Send now?" approval instead of failing after it.
  Draft list rows now carry Cc for that approval. Proof:
  real-browser desktop + 390px IST journeys (calendar
  create/edit/delete, task/money edit, habit tick/rename/
  delete, draft save/edit/send-refusal/delete) with no page
  errors or horizontal overflow; `test_g3_life_email.py`
  6 passed + first-load pin unchanged 454,782 / 455,000 B gz
  (all touched frontend is lazy-loaded); affected
  habit/life/draft tests 8 passed. Windows/owner retest
  remains the real proof — not claimed perfect.
- Lane G4 automation builder + code/design/media journeys
  (2026-12-26, branch `lane/g4-auto-create` off `dde940aec`,
  local only; no merge, no push, no ZIP): real-browser
  desktop + 390px journeys (no model + mock model) verified
  automation create/edit/enable/run honesty (off by default,
  run-while-off refused plainly, agent no-model failure
  recorded, briefing delivers with no AI), workflow AI draft
  never auto-activates (draft shown first, open saves
  disabled; mock draft failure honest, nothing saved),
  poster PNG/JPG/SVG export, and media no-engine refusals.
  Fixed: image Make-bigger local resize was unreachable
  without an image engine; Describe/Generate missing-model
  refusals were 503 whose plain next step the UI masks as
  "try again in a moment" (now plain 422); design preview
  empty-state words stayed above the finished preview and
  example clicks filled the brief silently; code Run on the
  empty editor created an empty file and claimed success,
  run errors now say plainly the code hit an error, stale
  output no longer survives "Could not run", and the cost
  estimate no longer says "No provider fits: No usable
  candidates were supplied.."; automation/media cards show
  plain labels instead of raw codes, "1 run" not "1 runs",
  and media failure messages are no longer truncated
  mid-sentence. First-load unchanged 454,782 / 455,000 B gz.
- Lane G5 settings/design + phone navigation + accessibility
  (2026-12-26, local lane only; no merge/push/ZIP): measured in
  real Chromium against the real backend, desktop 1280 + phone
  390 touch. Phone/browser Back from Settings left Sangam
  entirely (no history entries) — a tab switch is now a history
  entry, Back/Forward move between tabs, a since-closed tab
  lands on Chat, and URL cleanups no longer wipe the entry
  state. A custom accent's contrast warning sat ~5,500px below
  the accent control on a phone while the chip beside it said
  "readable" — the warning now also sits beside Accent (both
  homes stay in sync). Settings search listed the one place
  twice when a control carried its section's exact name
  ('background', 'about') and 'english' found nothing — both
  fixed. A settings change made offline never retried on
  reconnect and was lost on reload — it now retries itself.
  Verified already-good, unchanged: theme/accent/colour-vision
  apply whole-app and persist across reload and a fresh phone
  context; preset contrast AA (Paper/Ink/High contrast/OLED,
  all accent presets); 44px targets and no overflow in every
  settings category at 390px; drawer/menu Escape focus return.
  First-load 454,875 / 455,000 B gz (125 B headroom; budget
  unchanged, funded by trimming a first-load header comment).
- Lane G6 speed + honest labels + desktop splash logic
  (2026-12-26, local lane `lane/g6-speed-splash` off
  `dde940aec`; no merge, no push, no package): measured
  first-open/chat/search — backend import+create_app 6.47 s,
  warm `/` and `/api/auth/status` ~20-100 ms, first-hit lazy
  `/api/search` 599 ms and `/api/knowledge/search` 1,187 ms
  (401s: import cost, not handler). Fixes: palette-search /
  chat-open lazy modules (knowledge, artifacts,
  chat_perfection, chat_depth, polish) preload at positions
  1-5 instead of 76-92; `modules_for_path` first-segment
  prefix index + all-loaded fast path (same-process A/B:
  /api/chats 621→116 µs/call, /api/auth/status 720→45 µs,
  /api/knowledge/search 503→77 µs; index equivalence pinned
  against brute force over every prefix). Honest labels: a
  saved pool key is "Saved", not "Working"/online; linked
  provider, Ollama (now "when Ollama is running"), gotify
  token and channel secret saved-states lose the green online
  class; model fit labels mock as the built-in local test
  model and gateway as "via gateway" (local=None), never
  cloud. Splash: reveal only from opening-workspace stage;
  late note_* after error/close cannot resurrect flags;
  re-entering preparing resets the gate; garbage elapsed no
  longer raises; attached wording no longer overrides
  ready/error; dead-backend retry is respawn/recheck, not
  reload; frontend probe rejects foreign "SangamFake" titles
  and garbage ports and reads 8 KB, not the whole page;
  transient focus-show failure retries on the next poll
  instead of burning the second click; garbage focus-ack
  timeout/clock cannot hang; watchdog judges an app load
  after an error pause even without note_retry; stale
  title-bar acks from a previous attempt (generation floor +
  error/closed stage) cannot disarm the watchdog or reveal
  early; focus poll 0.4 s→0.15 s. Proof: new
  `tests/test_g6_speed_labels_splash.py` + splash suite
  40 passed isolated; affected refine/fix14/refine-c/fix17/
  desktop-hang 43 passed; model-advisor provider scoring
  3 passed; first-load unchanged 454,782 / 455,000 B gz
  (sections/fit are lazy, not first-load). Windows
  GUI/WebView2 and owner laptop retest remain the real
  proof — not claimed.
- Fix-everything lanes A–F merged (2026-12-26, local only;
  no push, no merge to main, no ZIP): lanes A
  `lane/chat-welcome` `283d318ba`, B `lane/shell`
  `1c12dcb65`, C `lane/automation-safety` `6c6dd40c1`, D
  `lane/create` `8a2cb746b`, E `lane/desktop-splash`
  `7783775b9` and F `lane/ux-accessibility` `ae3b4ed17`,
  each one commit off `development` `6e058b833`, merged
  serially `--no-ff` into the working branch (entries
  below). Seam: CHANGELOG conflicts kept every lane entry;
  exact first-load pins re-measured once at the end —
  merged lanes measured 455,087 B gz, over the unchanged
  455,000 budget, so lane comments in first-load files
  were trimmed back (no behaviour change) and pins
  re-pinned to measured 454,782 / 455,000 B gz (218 B
  headroom, budget unchanged). Lane C's ack contract:
  tests arming/running llm/agent/skill workflows now use
  the owner's exact-effect ack path (safety not weakened;
  one lane-C test edit expecting refusal for a no-effect
  workflow corrected). Browser e2e lazy-mount check now
  expects lane B's visible loading label, not a blank
  body. Stale README phrase pin in
  `test_p51b116_d_desktop` (red on the base) updated to
  current README wording. PoC gate whole-tree found one
  new HIGH (`desktop/shell.py` InstanceLock path) — fixed
  by resolve+containment inside the state folder, a
  symlinked lock escaping it is refused, baseline not
  grown. Proof: lane + affected tests isolated 171
  passed; workflow/effect/undo seam 118 passed;
  remaining execute-definition files 247 passed; desktop
  splash subset 47 passed; browser release exact CI
  command EXIT 0, 561 PASS, no SKIP (local Python 3.12; CI 3.11); PoC gate whole-tree PASS, 2,657 files, no new validated HIGH (224 known baseline, baseline not grown);
  secret-shaped 0 in 2,907 scanned files; first-load
  454,782 / 455,000 B gz. `development` synced tree-equal
  (previous tip `6e058b833`). Windows
  GUI/installer/Search/taskbar/mic and owner laptop/phone
  retest remain the real proof — not claimed, not
  gate-passed, not perfect.
- Lane A welcome/login + chat fixes (2026-12-26, local lane
  `lane/chat-welcome` off `development` `6e058b833`; no push,
  no merge to main): deep Chromium audit (desktop + 390px)
  of welcome, login/create, forgot/reset, streaming,
  Thinking, suggestions, Continue paths, composer, draft,
  queue, error recovery. Fixed two reproduced defects:
  (1) Hindi welcome led to a half-English sign-in and a fully
  English forgot/reset flow — auth screens now use catalogue
  keys (12 new keys translated in all 12 full packs, pack
  meta regenerated); (2) the finished reply blinked faint
  because `.msg:last-child` replayed fadeUp on every reply
  rebuild — only a new live message (`.msg-enter`) animates
  once. First-load re-pinned to measured 454,736 / 455,000
  B gz (264 B headroom, budget unchanged). Residuals: auth
  error messages and the TOTP label still English; Windows
  and owner laptop/phone proof still owed. Not perfect.
- Fix-everything lane B — shell (2026-12-26, local lane
  `lane/shell` off `development` `6e058b833`; no push, no
  merge): real-Chromium audit desktop 1280px + phone 390px of
  tabs/top bar, popup/toast, model/provider selection and
  Settings clarity. Model picker, provider keys, delete-account
  and colour-vision search, colour-vision effect/persistence,
  tab keyboard/context menu and popup Escape/focus were already
  correct. Fixed, each reproduced first: (1) toast dedup refresh
  dismissed under the hovering pointer (timer ignored the pause
  the CSS countdown honoured); (2) closing a toast and showing
  the same message during its exit animation lost the new toast;
  (3) a throwing toast Undo action was an unhandled error with
  no word to the user — now "Undo did not work. Try again.";
  (4) tab first open was a blank page while the renderer
  lazy-imported (loading label removed before the await, and
  clipped by a negative margin) — label now stays, with space,
  until the render settles; (5) Settings search landing parked
  the field at the list edge — Delete account landed on blank
  boxes, Colour vision at the bottom edge — now centred;
  (6) mandatory change-password/delete-account fields had no
  asterisk (provider keys already did) — now " *" +
  aria-required; profile jump links no longer duplicate the
  action button names; (7) phone tight active tab read "Se…"
  at 88px — 124px, title readable. First-load 454,682 /
  455,000 B gz (318 B headroom, budget unchanged; exact pins
  re-pinned). Residuals: phone composer model name still
  truncates ("Mock (s…", owner-okay layout protected); Windows
  GUI/installer/mic and owner retest still owed.
- Fix-everything lane C automation/scheduler/approval safety
  (2026-12-26, local lane `lane/automation-safety` off
  `development` `6e058b833`; no push, no merge): customer
  Chromium audit desktop+phone found scheduled workflows with
  web-search/agent-team steps arming with no confirmation (the
  effect preview said "no send steps"), and dynamic tool names
  in camelCase/dotted spelling (`sendEmail`, `gmail.send`,
  `deleteUser`, `payNow`) slipping past the never-Always floor
  so the automatic policy allowed them unasked. Fixed:
  tool-name tokens judged across spellings (read/draft names
  stay off the floor), `git -C repo push` and shell HTTP writes
  on the floor, web-egress (search,
  header-carrying GET) and spend/opaque (model/agent/skill/
  image/voice) workflow steps are acknowledged effects before
  arming/running (pinned steps excluded), undo restore checks
  send steps through subgraphs and clears the old ack when
  quarantining. Verified: automations born off, scheduler-off
  shown honestly, email-send ack refused, delete undo id
  issued — desktop+phone, no page errors, no overflow.
- Fix-everything lane D, documents/code/design/media basics
  (2026-12-26, local lane `lane/create` off `development`
  `6e058b833`; no push, no merge to main): real-Chromium audit
  (desktop 1440×900 + 390×844, mock model) of create/open/edit/
  save/export for documents, spreadsheet, slides, diagram, code
  file, HTML page and bar chart, plus Image/Design/Poster/
  Media/Data subviews, code-block Copy/More, Analyze mode and
  saved-outputs preview. Fixed: blank/invalid bar chart now
  explains its JSON shape instead of "Chart data is
  unavailable."; code/chart/diagram/react/figure/poster/design
  Export gains "Source file" with the right extension (a Python
  code file downloads as `.py`, label follows the language
  picker); diagram lines that cannot be read are named as not
  drawn instead of vanishing; Data "Normalise numbers" label
  corrected ($1,000 → 1000, not 1200); editor hints no longer
  claim the preview is "on the right" at phone width; disabled
  Image Generate says why in its title; slides Present counter
  is readable on the dark backdrop; Design preview note has
  card padding. Verified clean: document save/export
  (md/txt/pdf/docx) with unsaved guard, spreadsheet formulas
  and error values, slides add/save/PowerPoint/present, poster
  save/PNG, media honest no-engine failures, data statistics,
  exact code Copy, mobile no-overflow. First-load re-pinned
  454,421 / 455,000 B gz (579 B headroom, budget unchanged).
- Desktop splash/startup hardening, fix-everything lane E
  (2026-12-26, local lane `lane/desktop-splash` from
  `development` `6e058b833`; no push, no merge, no ZIP):
  second click on a running Sangam brings it to the front
  before any second splash or window-package import (only on a
  quickly proven running backend; anything unproven falls
  through to the splash-first launch undelayed, and conflicting
  options are still explained on the splash), with foreground
  rights handed to the running shell and the focus ack sent
  only when the window really reached the front. The start
  watchdog now pauses while a failure waits on the splash and
  judges the Try again attempt again; its page stage can no
  longer fire before the page-ack wait it guards. Unexpected
  bootstrap failures and main-window show failures stay on the
  splash as plain Try again / Close instead of a frozen splash
  or a hidden process; a guarded retry reuses a live owned
  backend. The splash page watchdog offers Close only (its
  Try again did nothing), retry is accepted only for a shown
  failure, and page-ack failure words name the real leg.
  Windows GUI/WebView2/foreground proof remains the owner's
  laptop only.
- Lane F usability/accessibility sweep (2026-12-26, local lane
  `lane/ux-accessibility` off `development` `6e058b833`; no push,
  no merge to main): main surfaces + welcome measured in real
  Chromium at 1280 and 390 touch (44px targets, contrast, focus
  walk, empty/error states). Fixed: Knowledge empty-graph line
  clipped both sides at 390px (now two lines); colour-vision
  light palettes below WCAG AA as text on soft tints (danger
  4.16:1 measured) — shades re-chosen to pass AA on ground and
  soft tint and stay apart under simulated deficiency;
  spreadsheet conditional icons hard-coded red/green, now theme
  meaning tokens so colour-vision reaches them; delete-account
  disabled button now says why in plain words, a username
  mismatch is named, an empty username can never enable it, and
  only the refused field is marked invalid; Learn gains visible
  empty-state guidance instead of placeholder-only. First load
  unchanged 454,375 / 455,000 B gz (all changed files lazy).
  Proof: new `tests/test_lane_ux_accessibility.py` 5 passed
  isolated, colour-vision palette/first-load pins 3 passed,
  responsive checker PASS chat/knowledge/settings/learn,
  Chromium re-measure clean. Residual: responsive checker's
  bare-host home sr-only file input flags 1x28 (label is the
  tap/focus target in the real app); Windows/phone/screen-reader
  proof still owed. Not perfect, not gate-passed.

- PPT re-verification lanes merged (2026-12-26, local only;
  no push, no merge to main): owner re-verified his PPT
  slide by slide and was right — many defects were still
  present. Lanes A `632376c81` (slides 1–5), B `ada5e9541`
  (6–10), C `8c8b9d290` (11–15), each off `development`
  `afcc80094`, merged serially `--no-ff` into the working
  branch. Already fixed: 1 welcome language, 2 create
  account, 5 main More, 6 actions under Thinking, 10 menu
  fade. Still present, now fixed: 3 toast green countdown
  line restored, 4 model-picker heading snap, 5 workspace
  More checkbox rows, 7/8 mouse-click bracket (keyboard
  focus only), 9 Continue preamble/close+lead-in+reopen
  joins main code, 10 code fade both ends, 11/12 many
  tabs shrink/no overflow or scrollbar/+ follows, 13
  composer Mode/Tune into More + native tooltip removed,
  14 Delete account jump links in General, 15 Colour
  vision under Accent in Appearance. Merge conflicts:
  CHANGELOG kept all lane entries; scroll-fade CSS kept
  no-model-list-top-fade plus code-block fade;
  `test_defect_a_ui.py` tab-width pin auto-merged.
  Seam: browser e2e now opens workspace-pane More for
  Mode/Tune, activates tight tabs before closing, and the
  More helper checks the pane's own panel; exact
  first-load pins re-pinned to measured 454,375 / 455,000
  B gz (625 B headroom, budget unchanged). Proof:
  affected tests isolated 125 passed; browser release
  exact CI command EXIT 0, 561 PASS, no SKIP (local
  Python 3.12, CI 3.11); PoC gate 27 changed files, no
  new validated HIGH (3 known baseline); secret-shaped
  0/2,902. `development` synced tree-equal (4,324
  commits) and the owner-approved full-history ZIP
  rebuilt from it. Residuals: Windows GUI/installer/
  Search/taskbar/mic proof and owner laptop/phone retest
  still owed; phone Colour vision sits deep in Appearance
  but is searchable. Not perfect, not gate-passed.

- PPT defect re-verification lane A, slides 1–5 (2026-12-26,
  local lane `ppt-reverify-a` off `development` `afcc80094`; no
  push/merge/ZIP): re-checked the owner's exact screens in
  Chromium desktop 1440×900 + phone 390×844 against a fresh
  mock backend. Slide 1 welcome language: already fixed
  (custom listbox inside the viewport, native select hidden).
  Slide 2 create account: already fixed (`Username *`,
  `Password *`, `Confirm password *`). Slide 3 toast: NOT
  fixed — the countdown line had been removed, popup felt
  dead; restored a 3px type-coloured line shrinking over the
  dismiss duration, pausing on hover/focus, restarting on
  dedup, hidden under reduced motion. Slide 4 model picker:
  chips were pinned, but the sticky AUTO heading covered a
  half-cut row and the top scroll-fade washed the heading
  out; open-scroll now snaps back to a whole row, rows/heading
  are tighter, menu cap 580, no top fade on the model list —
  chips hit-test clean, first row and selected row whole on
  desktop and phone. Slide 5 More menu: main menu already
  fixed (18×18 custom box); the workspace-tab menu (image14)
  rows were plain hint text with a misaligned native box —
  now the same designed row/custom checkbox everywhere in
  More. First-load 454,665 / 455,000 B gz on this lane
  (stale comments trimmed, budget unchanged).

- PPT defect re-verification lane B, slides 6-10 (2026-12-26,
  local lane `ppt-reverify-b` from `development` `afcc80094`;
  no push): slide 6 (actions under Thinking) and the message
  menu fade (slide 10) were already fixed — re-proven in the
  real UI desktop + 390px, main + Temporary. Slides 7/8 brown
  bracket was still present: `:focus-within` outlined the whole
  Thought/code block on any mouse click; now keyboard focus
  only (summary/buttons/links ring themselves). Slide 9
  Continue still split when the model wrote a multi-line
  preamble or close + lead-in + reopened fence; those now join
  the one main code block (backend + JS mirror, real prose
  after code preserved). Slide 10 code block had no scroll
  fade; it now fades only the edge hiding more lines, like
  the menu. First load 454,689/455,000 B gz.

- PPT slides 11-15 re-verification (2026-12-26, lane
  `pptc-slides11-15` from `development` `afcc80094`; local only):
  13 tabs now shrink Chrome-like (density by room per tab, icon/
  close yield to the label, no strip scrollbar; no overflow at
  1920/1366/1280/1024, + follows the last tab), chat-tab composer
  row is model | Format | More with Mode/Tune inside More and no
  native title tooltip over Send, Delete account jump link at the
  top of Settings General > Profile & password, and Colour vision
  (colour-blind) moved into Appearance > Mode under Accent.
  First-load 454,980 B gz (budget 455,000).


- Desktop splash startup (2026-12-26, local lane
  `splash-startup` from `development-one` `3d0f4f24d`; no push,
  no merge, no ZIP): small fixed splash window first (current
  logo, honest status steps, moving loading bar, no fake
  percentage, reduced-motion respected), main window hidden
  until the backend answers as Sangam, the frontend page
  serves, and the loaded page acks the title bar. Lock/orphan/
  port/backend resolution moved onto the bootstrap thread so
  the splash paints first; busy-port and second-launch-conflict
  words ride the splash instead of a modal dialog before any
  window exists. Failure/timeout (180s) shows plain words with
  Try again (Enter) / Close (Esc), the log path and its tail;
  Try again respawns a dead owned backend, keeps waiting on a
  live one, rechecks an attached one, or reloads the page.
  First-run vs normal wording and slow-start reassurance;
  second click brings the existing splash/main window to the
  front (focus request/ack), attached second window only as
  the no-ack fallback; dark-mode window background; startup
  phase timings in the startup log. Engineer additions within
  scope, recorded in CURRENT_STATE. Proof: desktop sweep
  585 passed / 1 pre-existing failure (red on the base too),
  new splash-startup tests, node --check on splash JS;
  first-load unchanged (no frontend change). Windows
  GUI/WebView2 splash paint remains owner-laptop proof only.

- Refine round 2 merged (2026-12-26, local only; no push,
  no merge to main, no ZIP): lanes E/F/G/H merged serially
  `--no-ff` into the working branch (E `790ea22d9` chat
  journeys, F `b2acf3145` automation/scheduler honesty +
  delete/slide Undo, G `0cfb8c34b` phone composer/mic/QR,
  H `407dbda70` docs truth; CHANGELOG conflicts kept both
  entries). Merge seam: stale design-slop waiver
  `border-radius:11px` removed (0 matches; 12 -> 11
  waivers), redundant toast reduce-motion rule dropped
  (the one universal `.001ms` attribute rule already
  covers it), Ollama dot colour now from PROVIDER_COLORS,
  raw `z-index:1/2` tokenised, browser e2e expectations
  updated to the intended "(needed)" labels and calm
  2px focus ring. First load 454,959 / 455,000 B gz
  (41 B headroom; merged 454,974 before seam fixes, no
  comment trim needed; exact pins re-pinned). Proof:
  browser release exact CI command EXIT 0, 561 PASS,
  0 SKIP (local Python 3.12; CI 3.11 not green until
  GitHub reruns); PoC gate whole-tree PASS, 2,648 files,
  224 known baseline / 0 new; isolated seam (refine A-G
  + H doc tests + stab10 + pin files) 156 passed / 1
  pre-existing z-index failure, fixed and subset rerun
  28 passed, fix34 7 passed; secret scan 0. Working
  branch 4,309 commits; `development` synced tree-equal
  (4,311 commits). Owner laptop/phone retest is the real
  proof; not perfect.

- Refine lane E, chat journeys polish (2026-12-26, local
  lane `refine-e-journeys` from `development-one`
  `2c1760ea1`; no push, no merge, no ZIP): welcome Tab
  cycle no longer lands on the hidden language select or
  escapes the overlay on Shift+Tab; model picker footer
  (Connect a provider) stays inside the menu on desktop
  and in short windows (menu holds its height, list
  flexes); a catalogue that is only missing Ollama is no
  longer labelled stale forever, and a genuinely stale
  catalogue rechecks quietly until fresh, so "Showing the
  last loaded models while they refresh" clears itself;
  Settings category hover no longer sticks on phones
  beside the active row; a reopened reply's bare "2.2s"
  now explains itself on hover. First load 454,772 /
  455,000 B gz (exact pins re-pinned). Chromium journeys
  desktop + 390px, mock model; owner retest still owed.
- Refine lane F, automation/workflows + artifacts/documents
  (2026-12-26, local lane `refine-f-auto` from
  `development-one` `2c1760ea1`; no push, no merge, no ZIP):
  automation Edit no longer re-points an internal "check first"
  count at unread email on save, and Edit saves keep check /
  trigger config keys the form does not show; switched-on
  automations, schedule triggers and workflows now say plainly
  when scheduled runs are off in this Sangam instead of
  promising a next run (trigger rows carry scheduler truth;
  Run now still works while switched on); automation, workflow,
  document and saved-output deletes offer Undo straight after
  deleting (restored switched off where a schedule is involved,
  workflow runs/automation history honestly do not return),
  and slide/block delete gained the same Undo; AI-drafted
  automation note names Work > Automations. First load
  unchanged 454,349 / 455,000 B gz (lazy surfaces only).
  Owner laptop retest is the real proof; not perfect.
- Refine lane G, mobile/phone + voice/mic (2026-12-26, local
  lane `refine-g-mobile` from `development-one` `2c1760ea1`;
  no push, no merge, no ZIP): phone composer meta now shrinks
  instead of pushing mic/Send off a 390px screen (usage pills
  + token warning had Send at x=630; usage pills hide on
  phones like the provider name, token warning truncates);
  workspace-tab mic sits beside Send on phones and its Mode
  select meets the 44px touch floor; QR pairing finished
  states (expired/denied/off) offer "Type a new code instead"
  instead of a dead end. First load 454,550 / 455,000 B gz.
  Owner phone retest is the real proof; not perfect.
- Refine round 2 lane H, docs truth (2026-12-26, local lane
  `refine-h-docs` from `development-one` `2c1760ea1`; no
  push): CURRENT_STATE/AGENTS/NEXT_AGENT brought to
  2026-12-26 truth — `development` is the owner-facing
  branch (pushed by the owner at `769446cbb`, 4,277
  commits; local `c3eefbe65`, 4,293; Copilot `1c8d91587`
  reconciled, CI fixes local, not green until GitHub
  reruns), defect lanes A/B/C + refine lanes A–D merged
  (HEAD `2c1760ea1`, 4,300 commits), Gate R6 local pass /
  Windows proof owed, 729/4/0 of 733, first-load
  454,349/455,000 B gz, test files 1,639 re-measured.
  README honest state, ARCHITECTURE/SECURITY dates and
  counts, and DESIGN colour-vision precedence corrected
  to current code. Owner docs contain zero
  `development-one`; no perfect claim anywhere.

- Refine lane A, chat box + Continue (2026-12-26, local lane
  `refine-a-chat` from `development-one` `0af74eacc`; no push,
  no merge, no ZIP): workspace (second/split chat tab) composer
  gains its mic beside Send, dictating into its own box with
  the send guard, recording state, placeholder and voice
  shortcut following the visible composer; Continue drops
  greeting/apology and colon-less preambles, CRLF and
  whitespace-drifted restarted files, and bare reopened fences
  to the missing remainder in the same reply (backend + JS
  mirror); kept follow-up chips stay usable after insert/queue;
  Thinking chevron only rotates, never pulses. First load
  454,754 / 455,000 B gz. Owner laptop retest is the real
  proof; not perfect.
- Refine lane B, top bar/tabs + popup/toast feel (2026-12-26,
  local lane `refine-b-topbar` from `development-one`
  `0af74eacc`; no push, no merge, no ZIP): Chrome order in
  the tab row — the list shrink-wraps, + follows the last tab
  (was stranded at the far edge of an empty strip, desktop
  x1396 with one Chat tab, now x373), tabs share one basis
  and shrink evenly (12 tabs: 65-160px uneven -> 82px each),
  close fades in on hover pointers, desktop drag spacer
  moved after +; toast countdown line removed entirely
  (owner: green line animation), pause/resume time tracked
  in JS, calmer entrance/exit; profile/tab-picker/chat-tools/
  notifications popups fade-rise in (popIn) like modals
  instead of popping dead (no backdrop blur — slop law);
  focus ring 3px bracket frame -> calm 2px (welcome Begin /
  login fields); phone top row logo only, no written name.
  First-load 454,285 / 455,000 B gz (was 454,333; exact pins
  re-pinned). Chromium geometry desktop 1440 + 390px,
  welcome->login->chat; owner laptop/phone retest owed.
- Refine lane C, Settings/model clarity (2026-12-26, local
  lane `refine-c-settings` from `development-one`
  `0af74eacc`; no push, no merge, no ZIP): provider chips
  wrap instead of hiding sideways, Connect-a-provider
  footer under the model list, provider choice in the
  workspace picker, catalogue plain "Can:" line with
  developer Details deeper and Use-this-model, honest
  key labels (needs a key */key saved not tested/could
  not check; Ollama no-key row; gateway duplicate
  removed; Azure probed + endpoint note), search leads
  with the one place (ollama/api key/gateway/export
  settings), system/image model boxes pick from
  connected models, pinned sort first in the main
  picker with pin search, unavailable default shown,
  mandatory * on routing/setup fields, settings save
  flushes on hide/close. First load 454,768 / 455,000
  B gz. Owner laptop retest is the real proof.
- Refine lane D, speed + accessibility + delete safety
  (2026-12-26, local lane `refine-d-access` from
  `development-one` `0af74eacc`; no push/merge/ZIP):
  lazy-route preload now loads first-open modules first
  with per-module import locks (first hits no longer queue
  behind ~90 unrelated imports); colour-vision palette is
  `!important` so inline custom theme tokens cannot defeat
  it, and the focus ring follows the palette; four
  keyboard focus rings that were border/background-only
  restored; delete-account now purges the per-username
  settings cache, dictation words and own pinned chat ids
  from the device (other accounts untouched). First load
  454,345 / 455,000 B gz (pins re-pinned). Chromium
  journey + isolated tests green; owner retest still owed.

- Owner defect list merged (2026-12-26, local only; no push,
  no merge to main, no ZIP): lanes A/B/C from `5f7e3dcf9`
  merged --no-ff. All 14 screenshot defects addressed:
  welcome language listbox, required asterisks, toast
  animation, model-picker chips pinned, checkbox unified,
  no mouse-click focus brackets, action bar hidden while
  generating, Continue completes the same reply/message,
  scroll fades both edges, slim tab bar with + pinned,
  composer polish, delete account, colour-vision modes.
  Merged first-load 454,333 / 455,000 B gz (exact pins
  re-pinned). Owner laptop retest is the real proof;
  not perfect, CI green only after GitHub reruns.

- Defect lane A, UI chrome (2026-12-26, local lane
  `defect-a-ui` from `development` `5f7e3dcf9`; no push,
  no merge, no ZIP): welcome language is a custom
  listbox inside the viewport (native select kept hidden
  as the form value); required-field asterisks; toast
  entrance + 3px progress line, resume unpauses it,
  reduced-motion leaves a static line; model-picker
  provider chips pinned with sticky group labels;
  custom 18px checkbox in More/Tools; no mouse-click
  outline on the message area (keyboard ring kept);
  scroll fades on both edges only where content hides,
  code blocks clean-cut; tab bar slimmed (37px strip,
  36px desktop merged row), scrollbar hidden, + pinned
  at the right end; composer format bar inset, no Send
  tooltip over the controls. First load 454,381 /
  455,000 B gz (stale CSS comments shortened to fund
  it). Chromium probe + isolated unit subset green;
  owner Windows retest still owed.
- Defect lane B, chat behaviour (2026-12-26, local lane
  `defect-b-chat` from `5f7e3dcf9`; no push/merge/ZIP):
  (6) no message/code action bar while a reply is still
  generating — one `data-generating` CSS rule covers main,
  Temporary (which built a full empty message node, hence
  copy/Speak under Thinking and "Nothing to read aloud"),
  agent, council and Continue; focus in a hiding bar moves
  to the composer. (9) Continue completes the same reply:
  a preamble ("Here is the full code:") + reopened fence +
  restarted file (past the old 2,000-char repeated-tail
  window) now drops to the missing remainder inside the
  one code block, a cut after a closing fence merges the
  reopened block into it, and close+reopen mid-continuation
  merges — backend and the lazy JS join mirror case for
  case. Saved Continue also keeps the same message id,
  labels, feedback, earlier versions and prefix
  evidence/artifacts/media instead of minting a new id and
  clearing them. First-load 454,869/455,000 B gz (trimmed,
  budget unchanged; exact pins re-pinned); secret scan
  0/2,888. Owner laptop retest still the real proof.
- Defect lane C — account + accessibility (2026-12-26,
  local branch `defect-c-account` from `5f7e3dcf9`; no
  push, no merge, no ZIP): (13) Delete account in
  Settings → Profile & password (linked from Privacy &
  Data) — password + typed username, danger confirm,
  owner-session only (paired phone/API token refused),
  CSRF + login-tier rate limit; deletes the account and
  owned data (chats/settings/keys/tokens/sessions/
  paired devices/uploads/saved memories) in one
  transaction, other accounts and legacy ownerless rows
  untouched, signs out to welcome, registration reopens
  when no account remains. (14) Colour-vision mode in
  Design your Sangam → Motion & comfort —
  deuteranopia/protanopia/tritanopia palettes as lazy
  CSS-variable overrides across all themes, AA-checked
  and simulation-separated, non-colour status cues,
  persisted per user, never reset by presets/Reset
  design. First-load 454,844/455,000 B gz (gate script),
  secret scan 0. Evidence:
  `tests/test_defect_c_account_accessibility.py` (10)
  plus affected settings/auth/theme suites and a real
  Chromium journey (register → colour vision → delete →
  welcome). Residuals: backups/exports/logs and
  ownerless hook approvals are not deleted; palette
  loads lazily at boot (no pre-paint), so a mode-on
  first paint can briefly show default status colours.

- CI verify fix (2026-12-26, local only; no push, no
  merge): owner photo CI #121 on `769446cbb` — security
  passed, verify failed after 1h41m, browser failed.
  Root cause: the SBOM test asserted byte-identical
  regeneration from the running interpreter, but the
  stored SBOM snapshots the development venv (desktop
  extras, exact pip/setuptools) while CI installs only
  requirements + requirements-dev, so it could never pass
  there. Test now asserts the direct-dependency record
  (pins/licenses/exact versions) in every environment;
  chromadb assert relaxed to its range pin. Ten stale
  first-load pins re-pinned 454,502 → measured 454,883
  (budget 455,000 unchanged). Verify job env now matches
  the isolated runner (no Ollama autostart/probe, UTF-8,
  180m timeout). Coverage gate was not the cause (last
  measured 86.39% vs gate 66). CI not green until GitHub
  reruns.

- Copilot-fix reconcile (2026-12-26, local only; owner
  approved comparing both fixes, no push, no merge):
  GitHub `development` commit `1c8d91587` merged into
  local history. Kept Chromium install in CI verify job;
  rejected README→USER_GUIDE split, docs/README shrink,
  ARCHITECTURE intro rewrite (detailed README is owner
  order; pinned doc tests). Fixed real doc-test causes:
  README layout heading colon, baseline indexed in
  scripts/README. Local development contains the GitHub
  commit, so a future owner push fast-forwards.

- PR #25 CI fixes (2026-12-26, local commits only; no push,
  no merge, no ZIP): Browser release checks and Security
  PoC gate failed on the owner's `development` push
  (`769446cbb`, 4,277 commits) / PR #25 to `main`.
  PoC gate: diff-scoped by design, but the PR diff against
  ancient `main` is effectively the whole tree (2,636
  files, 219 validated HIGH, mostly pattern false
  positives). Added a reviewed baseline
  (`scripts/security_poc_baseline.json`, 224 findings,
  keyed by file+rule+flagged-line hash, hashes only) —
  the gate still scans every changed file and fails on
  any new validated HIGH (regression tests in
  `tests/test_security_poc_gate_baseline.py`); whole-tree
  proof PASS, 224 known / 0 new. Baseline is debt to
  shrink, not a safety claim. Browser: e2e suites updated
  to the current intended UI (overflow menus, Design
  controls, renamed sections, default-off, relevance
  gates) and 3 genuine defects fixed — settings 409
  merge in `settings_store.js`, combo step numbering in
  routing, automation Edit loading the full record.
  Proof: `verify_browser_release.py --download-fixtures`
  EXIT 0, 561 PASS, no SKIP (local Python 3.12; CI
  Python 3.11/Playwright 1.64.0 unproven until GitHub
  reruns — CI not claimed green); unit seam 25 passed;
  secret scan 0/2,887; first-load 454,883/455,000 B gz.

- Clean structure + design docs (2026-12-25, docs only; no push,
  no ZIP): root `DESIGN.md` compressed from changelog-style round
  paragraphs to standing principles (calm paper/chalk Krishna
  welcome, plain-first, banned AI-slop patterns, sidebar law,
  colour roles, Paper/Ink/System/High-contrast/OLED themes,
  density, components and honest states, AA/44px/reduced-motion
  accessibility, icons, responsive weak-laptop behaviour, plus
  welcome/login, tabs/artifacts panel, Thinking display,
  truthful approval-card wording, and the phone drawer);
  `docs/DESIGN.md` kept as the token/component record with its
  dated update header and CSS line pins removed. Both files now
  state the two-file contract (root principles, docs
  tokens/components, CSS wins on any value). Token count resolved
  against the CSS on 2026-12-25: 50 overridable tokens, each
  present in `style.css`; measured claims dated. Deleted two
  proven-unreferenced files under `tests/e2e/` (a one-off UI
  probe and a dead smoke-dir helper) — zero references before
  and after deletion. No
  perfect claim; live phone/provider/screen-reader/Windows legs
  remain unproven.

- Gate R6 close-out (2026-12-25, candidate `d25def2c1`;
  no push, no ZIP, owner not asked to test): **NOT PASSED**
  as a full gate. LOCAL PASS: §1 stamp (3,069 tracked,
  1,626 test files, first-load 454,502/455,000 B gz), §2
  secret 0/2,877, §4–§6 frozen PASS Linux (fresh 8.20 s,
  browser trap zero), §7 static pass, §8 reconciled
  shards 14,383/14,270/0/113 (A–G 3,918/0, H–O 587/0,
  P1 5,850/0, P2 2,532/0, Q–S 1,098/0, T–Z 285/0; TTFT
  flake passed in-chunk), §10 sets 20+14 passed.
  WINDOWS-OWED: §3 archive, §7 execution, §11 owner
  proof, real provider/model/phone, SW cycle. Lanes
  39–46 merged records serially, seam each, `development`
  tree-equal after each. Engineer decision: no identical
  local gate loop; Windows-proof sequence ready in
  `packet0/OWNER_WINDOWS_PROOF_READY.md`, not sent.

- Gate R5 close-out merge (2026-12-25, candidate
  `2302fc8a8`; no push, no ZIP; owner not asked to test):
  Gate R5 did **not** pass as a full gate — §3 partial
  (extraction rehearsal, no delivery archive), §7 pass
  static with PowerShell 5.1 execution owed,
  usability/cosmetic/customer end-to-end gaps ledgered in
  the static record still open, §11 owner Windows proof
  not run. §0/§1/§2 pass (secret-shaped 0 in 2,869
  files), §4–§6 PASS on Linux bundle logic (fresh ready
  20.61 s/16.79 s minor, second launch 2.94–4.49 s,
  browser trap zero, old data preserved, phone-width 390
  no overflow; Windows/real provider/model/phone
  untested; no code fix), §8 reconciled shard total
  14,383 collected / 14,269 passed / 1 failed / 113
  skipped (A–G 3,919/3,918/0/1, H–O 593/587/0/6,
  P1 5,854/5,850/0/4, P2 2,633/2,531/1/101,
  Q–S 1,098/1,098/0/0, T–Z 286/285/0/1; the 1 failure is
  the named TTFT timing flake, passes isolated, recorded
  only), §10 PASS on Linux. Merged serially `--no-ff`,
  records only: lane 31 static `0a2db7f9b`, 32 §8 A–G
  `9fbe0964f`, 33 H–O `4f3e787fb`, 34 P1 `d23475a2f`,
  35 P2 `289f66815`, 36 Q–S `51604d752`, 37 T–Z
  `ea5ce4bbc`, 38 §4–§6 frozen `d53b5ecee`; light seam
  after each merge (secret rescan 0, first-load
  454,502 / 455,000 B gz); `development` synced
  tree-equal after every merge. Merging restarts the
  gate: exact next step is PRE-OWNER-GATE R6 from §1 on
  the exact merged HEAD, R5 as history only, candidate
  frozen (R6 records not merged until the gate closes).
  Still no single green full-suite run, never perfect.

- Gate R4 batch merge (2026-12-25, candidate `67e793b7b`;
  no push, no ZIP; owner not asked to test): Gate R4 did
  **not** pass — §8 Q–Z blocked awaiting the owner's yes
  (folders untouched), §11 owner Windows proof not run.
  §4–§6 PASS on Linux bundle logic (busy-port frozen
  backend hang, genuine defect, fixed; Windows GUI
  untested), §10 PASS on Linux (first-session
  backup-identity, genuine defect, fixed), §8 A–P
  reconciled 12,996 collected / 12,881 passed / 3 failed /
  112 skipped (A–G 3,917/3,916/0/1, H–M 450/444/0/6,
  N–P 8,629/8,521/3/105; failures: stale doc pin fixed,
  TTFT timing flake recorded only, catalog retry 3-vs-2
  contention — production loop deterministic, test fake
  scoped to its own endpoint). Merged serially `--no-ff`:
  lane 28 `packet0/gate-r4` `155914c2b` (seam 19 passed),
  lane 29 `packet0/gate-r4-frozen` `40ddef2a6` (seam
  9 passed), lane 30 `packet0/gate-r4-docpin` `a99ab8004`
  (seam 43 passed); secret rescan 0 and first-load
  454,502 / 455,000 B gz after each merge; `development`
  synced tree-equal after each merge. Merging restarts
  the gate: exact next step is PRE-OWNER-GATE R5 from §1
  on the new merged HEAD incl. §4–§6/§8 rerun. Still no
  single green full-suite run, never perfect.

- Suite B board/skills fix lane (2026-12-24,
  `packet0/bfix-board` `eb7ced899` from `7e9390dcd`;
  owner go-ahead 22:45 IST; no push, no ZIP; merged
  merge lane 27 `c862937f3`): last 3 reproduced Suite B
  failures fixed truthfully, 2 test files only, no
  production code changed. Lifecycle shape pins corrupted
  by the Y1 blind replace restored (plus payload key and
  plain unknown-steps message pin, bad stage name not
  echoed); skills scaffold now previews via SB-07
  dry-run and installs with the signed preview token.
  Lane: neighbouring files whole 70 passed. Merge seam
  isolated: 3 fixed nodeids + first-load budget pin
  4 passed; secret rescan 0 in 2,866 files; first-load
  454,502 / 455,000 B gz. Suite B reproduced now 17/17
  fixed (merge lanes 24–27); still no single green
  full-suite run. Gate R3 not passed; exact next step is
  the PRE-OWNER-GATE rerun from §1 (checklist §0–§12) on
  the exact merged HEAD, owner Windows proof after the
  gate only.

- Suite B registry/design-slop fix lane (2026-12-24,
  `packet0/bfix-registry` `560a417e8` from `d38753727`;
  owner approved folder 22:29 IST; no push, no ZIP; merged
  merge lane 26 `8d8c90c74`): 4 reproduced failures fixed
  truthfully. Registry regenerated via
  `scripts/build_requirement_registry.py` (stale evidence
  pointers 71 → 13, still 1,132 rows). Genuine SLOP-04:
  clipboard fallback inline style moved to
  `.clipboard-fallback` CSS class using the existing
  `--text-input-mobile` token; checker 0 FAIL / 1 deliberate
  WARN, no waiver. First-load 454,508 → 454,502 / 455,000
  B gz, 10 exact pins re-measured. Lane: 39 neighbouring
  passed, final 14 passed. Merge seam on `8d8c90c74`:
  4 fixed nodeids + first-load budget 5 passed; secret
  rescan 0 in 2,866 files. Remaining Suite B reproduced:
  3 board failures, blocked by system execution-risk flag
  awaiting owner's explicit go-ahead again. Gate not passed.

- Suite B dates fix lane (2026-12-24, `packet0/bfix-dates`
  from `development-one` `d38753727`; no push, no ZIP;
  merged merge lane 25): reproduced 7 Suite B failures isolated first, then
  fixed truthfully. (1) The Suite Y1 perf fast path in
  `extract_entities` skipped the date/money scans for
  Hinglish months ("15 sitambar 2026", "pandrah agast 2026",
  "15/agast/2026") and Rs/thousand money ("Rs 2 thousand",
  "Rs 10k", "500 Rs") — triggers are now a letter-bounded
  superset of the regex families (month names derived from
  `_MONTH_NUMBERS`), so "email"/"first" still skip the scan
  and impossible dates/bare-k stay refused. (2) The b106
  unit branch returned convert for the "kitna" ask, leaving
  its factor table dead — "100 cm meter me kitna" is the
  calculate twin `(100)/100` again; bare "5 kilo gram mein"
  stays convert. (3) `saal`/`din` were mapped but missing
  from the Hindi-convert known-unit set, swallowing "ek
  saal me kitne din hote hain" (now convert 1 year to day,
  365; month still unguessed); Devanagari twin
  "1 साल में कितने दिन" answers 365 too. The b16 guard that
  asserted the year form routes onward was superseded by
  P51B96-B and now asserts the exact convert dict.
  Isolated, unique scratch: 7 nodeids passed; whole touched
  files (b13/b15/b16/b17/b96/b106) 31 passed; related
  instant-grammar files (b9/b77/b105/b107/b109/b110/b111)
  34 passed; related entity files
  (b4/b5/b6/b7c/b10/b11/b12/b14/b18 + document artifact)
  72 passed; perf guard node 1 passed. Ruff count
  unchanged (69 pre-existing).

- Suite B settings/perf fix lane (2026-12-24,
  `packet0/bfix-settings` from `development-one`
  `d38753727`; no push, no ZIP): 3 reproduced failures
  fixed truthfully, no test weakened. (1) Stale pin:
  deeply-nested settings blob GET now also carries the
  SB-03 `revision`; the test pins its exact value.
  (2) Genuine bug: settings PUT crashed with
  `AttributeError` when the request had no `.state`
  (direct/internal callers); the paired-device check now
  reads `auth_kind` defensively, matching
  `preview_tokens`, so concurrent GET-migration vs PUT
  serialises and the PUT value survives. (3) Windows
  posix law: 9 `relative_to` uses without `.as_posix()`
  fixed in place (`test_kf08_wal_backup` manifest paths,
  `test_p51b76_f`–`test_p51b83_f` broken-link messages).
  Isolated: 3 nodeids passed; whole files + related
  settings/SB-03 + touched files 76 passed.
- KF-08 WAL backup lane (2026-12-24, `packet0/wal-backup`
  from `development-one` `db0cbb886`, owner yes 11:37 IST;
  no push, no ZIP): reproduced first — the main snapshot used
  the online-backup API (WAL rows included) but stayed in WAL
  mode, so opening it grew unmanifested `-wal`/`-shm` sidecars;
  the Chroma tree was raw-copied, so `chroma.sqlite3` alone
  lost WAL-only rows and its hashed `-shm` broke verify on
  first open; CLI restore and data-home adoption left the old
  database's `-wal` beside the restored/adopted file, which
  replayed over it and silently resurrected the old data.
  Fix: every snapshot (backup folder, Chroma SQLite files,
  CLI zip, data-home copy) is checkpointed out of WAL mode
  into one self-contained file; Chroma sidecars are not
  copied; table counts are taken before hashing; verify
  restores an older backup's `-wal` into scratch and ignores
  volatile `-shm` hashes; restore/adoption move stale
  sidecars aside with the old database (recoverable `.bak` /
  preserved-empty names). New `tests/test_kf08_wal_backup.py`
  (5 tests: red 4 failed / 1 passed before, 5 passed after,
  isolated unique scratch). Neighbours isolated:
  `test_p3_74_ops_channels_backups` 14 passed;
  backup/restore nodes of fix6/fix22/p51b120/p51b124
  12 passed / 25 deselected; sb04 data-home + KF-08 + doc
  pins 25 passed. One combined neighbour run hit the
  runner's 540 s cap from cumulative slowness (26 dots, no
  failure) and was split into the runs above.

- Suite A2 fix lane (2026-12-24, `packet0/suitefix-a2`
  from `db0cbb886`; no push, no ZIP): reran the a–m
  sections isolated (23 sections, 383 files) and
  reproduced the Suite A2 result exactly — 4,357 passed /
  5 failed / 7 skipped of 4,369. Fixed truthfully, no
  test weakened: (1) genuine redaction gaps in the Y1
  scrub fast path — plain `2fa 123456` and
  `pass phrase is …` leaked through `redact_secrets`;
  triggers now also cover `2fa`, `pwd` and spaced
  `pass phrase`, and the bare lowercase PAN shape forces
  the full scrub. (2) Settings GET shape pin now includes
  the SB-03 CAS `revision`. (3) ARCHITECTURE/runbook
  Alembic chain to measured truth: 78 revisions, single
  head `sb08share1a2` (companion pin in
  `test_docs_routes_drift` updated). (4) First-load pin:
  `formatDate`/`effectiveReplyLanguage` are live i18n
  exports again (Y1, exercised by `test_p9_i18n`), budget
  455,000 B gz unchanged. Verification isolated, unique
  scratch: the 5 fixed files + `test_docs_routes_drift`
  whole 69 passed; related `test_fix38_backend` +
  `test_p9_i18n` + `test_sb03_device_settings` whole
  20 passed. Gate still not passed; Suite B, full suite
  and owner Windows proof still owed.

- Suite Y fix lane Y1 (2026-12-24, `packet0/suitefix-y1`
  from `858e66e79`; no push, no ZIP): files `test_[n-p]*`
  only. Extracted the 311 n–p ledger entries (304 p + 7 o;
  one truncated p49 nodeid expanded to its 7 params, so 317
  collected) and reran them isolated with unique scratch on
  current HEAD: first 37 passed / 277 failed / 3 errors,
  then 220/97/0, then 269/48/0, final full rerun 316/1/0
  with the last plain-message pin fixed and re-verified
  isolated (1 passed) — all 317 collected now pass across
  the final rerun plus that single re-verification, not one
  green full-suite run. Fixes by group: ~70 deleted-record/
  doc pins re-pinned to current truth (729/4/0 of 733, 122
  entries, first-load), perf/OpenAPI pins to measured truth
  (routes 1287, public 20, paths 2382), plain-message pins
  to the exact plain sentences with raw internals absent,
  born-off + effect-ack fixtures for automations/workflows,
  frontend string/CSS pins to moved modules/sheets, deleted
  H-probes re-pinned to surviving e2e harnesses (never
  re-added), encoding fixes in sb03/sb07/sb09 tests, script
  index entries, Chromium fallback for the isolated browser
  harness. Genuine code bugs fixed: instant-command grammar
  (hear-me, percent-less, kilo→gram, year-days), grouped
  card redaction leaking its last group (aadhaar overlap),
  spreadsheet JS lone-surrogate check rejecting valid emoji
  pairs, i18n `formatDate`/`effectiveReplyLanguage` missing
  exports, telling ETag shared by two different payloads
  (fresh_count), OpenAPI operationId flipping get/head by
  set order (now deterministic), and perf: secret-scrub /
  redaction / entity-extraction fast paths for text with no
  secret/money/percent/date shape (full scrub unchanged
  otherwise). Safety law kept: delete floor asks even under
  automatic + confident typed decision, web_search ask-tier
  stripped from read-only, notify PAT post-only. First-load
  454,508 / 455,000 B gz. `ruff check tests/` clean.
  Gate still not passed; owner Windows proof still owed.

- Suite Y fix lane Y2 (2026-12-24, `packet0/suitefix-y2`
  from `858e66e79`; no push, no ZIP): the `test_[q-s]*`
  slice of the Suite Y ledger (23 entries: 16 failed +
  7 errors at `bf49e04f2`) reran isolated on current HEAD
  as 15 failed / 1 passed / 7 errors. The 7 ref4 errors
  were Playwright `TargetClosedError` from a Chromium
  singleton socket path too long under the scratch dir —
  a short scratch path launches cleanly, and 6 of 7 then
  passed unchanged (the seventh pinned the old
  "Not toggleable" wording; now "Always available").
  Fixed truthfully, no assertion weakened: plain-message
  pins (corrupt job/workflow, no-model automation, failed
  media job, unknown parameter, upload 415 file/media,
  library capability row) to the exact current plain
  sentences with raw internals asserted absent; born-off
  fixtures (`test_sg0009`, scheduler notification) enable
  their own workflow explicitly instead of expecting a
  switched-off workflow to run; stale pins to current
  truth (eager routes 1284→1287, create-hub heading
  class, SBOM 30→31 direct pins — 29 exact + chromadb and
  tokenizers range pins, test renamed `counts_31` —
  research breadth query "What is Sangam evidence", the
  stem strips the trailing `?`). One genuine bug fixed in
  code: `GET /runs/live` read `browser_cancel_requested`
  after its awaited disk reads while `browser_running`
  was snapshotted before, so a driver finishing during
  the reads cleared the cancel flag and the response
  denied an accepted cancel; both flags now snapshot
  together. Final isolated verification (unique short
  scratch): 25 passed — all 23 q–s nodeids plus
  `test_ruff_tests_tree_is_clean` and first-load
  454,969 / 455,000 B gz (unchanged, no frontend change).

- Suite Y fix lane Y3 (2026-12-24, `packet0/suitefix-y3`
  from `858e66e79`; no push, no ZIP): extracted the 7
  `test_[t-z]*` failures from SUITE_LEDGER_B (Lane Y base
  `bf49e04f2`, 324 failed / 17 errors of 9,974) and reran
  those nodeids isolated on current HEAD — 1 passed
  (`test_workflow_task_controls`), 6 failed. Fixes, none
  weakening assertions: (1) `test_teams_streaming` pin to
  the plain message "Team runs are not turned on here.";
  (2) `test_ui_polish_cluster` accent-on-tint pin to the
  derived `--accent-text` (30% accent + 70% text-primary;
  AA asserted and stronger than the old fixed
  `--accent-soft` in both themes); (3) two briefing tests
  in `test_workspace_features_cluster` to current truth —
  the briefings list ships a 201-char preview (FIX38-D),
  full digest asserted from the delivered chat message;
  (4) genuine harness bug: `tests/workspace_browser.py`
  now finds Chromium under the real home when the isolated
  runner redirects HOME (as `test_ref4_controls` already
  did), preferring the headless shell because full Chrome
  aborts on a too-long SingletonSocket path in deep
  scratch dirs — `test_thinking_visibility` both sizes
  pass. Verification isolated, unique scratch: the 5
  touched files whole — 56 passed; ruff clean on touched
  files. No production code changed; first-load unchanged
  454,969 / 455,000 B gz. Gate still not passed; other
  Suite Y lanes and owner Windows proof still owed.

- Y-known fix lane (2026-12-24, `packet0/y-known` from
  `858e66e79`; no push, no ZIP): the 3 verified Y-scope
  reds fixed, no production code changed, no test
  weakened. (1) `test_p51b104_f` docs pin `44af66385` and
  `test_p51b105_f` docs pin `43819186e` re-pinned to
  current truth — the short front-door docs no longer
  carry seam hashes/batch counts, so the same hashes are
  asserted with commit counts in HANDOVER/
  ALL_GIVEN_LINKS (dated history) plus exact
  729 Implemented / 4 Partially / 0 Not implemented of
  733 counts, CURRENT_STATE pointers, freeze and
  122-entry pins in README/docs/ARCHITECTURE/
  CURRENT_STATE. (2) `test_p51c_nonchat` disabled-workflow
  run now asserts SAFE-0 truth: 409 plain ("switched
  off, so it did not run. Switch it on first"), no run
  created, then enable-then-run 202/succeeded.
  Reproduced 3 failed isolated before the fix; after:
  the 3 tests passed isolated, and the 3 full files
  19 passed / 1 failed — sibling
  `test_automation_run_delete_undo_journey` has the same
  disabled-automation drift (expects 200, now 409),
  outside this lane's assigned 3, left red honestly for
  Suite Y. Ruff clean on the 3 changed test files. Gate
  still not passed; owner Windows proof still owed.

- Lint-zero lane (2026-12-24, `packet0/lint-zero` from
  `36225a78b`; no push, no ZIP): `ruff check tests/` driven
  988 → 0 honestly, `test_lint_tests_zero` green and not
  weakened. Before by code: I001 470, ARG005 169, E401 90,
  PLW1510 72, ARG002 37, UP031 30, E702 22, PLR0402 13,
  F401 13, PLW2901 10, PTH118/PTH120/PLW0108 8 each,
  E701 7, PLR0917/F841 5 each, B017 4, B905 3,
  E731/SIM105/C408/SIM300 2 each, PTH123/PLR0124/PLW1641/
  SIM115/SIM117/UP041 1 each. 777 fixed in code across
  421 test files (safe ruff fixes for import order,
  multiple imports, manual-from-import, yoda conditions,
  nested with, TimeoutError alias and unused imports —
  diff audited, no test semantics changed; then manual
  fixes: explicit `check=False`/`strict=False`, percent-
  format JS harnesses as string concatenation, one-line
  statements split, pathlib, loop-variable shadowing,
  unnecessary lambdas inlined except a named Playwright
  page-error handler, blind `Exception` narrowed to
  pydantic `ValidationError`, NaN self-comparison to
  `math.isnan`, one targeted `noqa: PLW1641` on an
  intentionally garbage `__eq__` double). Remaining 211
  covered by justified `tests/**` per-file-ignores in
  `pyproject.toml` (reasons written there and in
  CURRENT_STATE): ARG002 37 + ARG005 169 (test doubles /
  monkeypatched lambdas keep production parameter names
  for keyword calls) and PLR0917 5 (test helpers, as
  PLR0913). Spot verification isolated with unique
  scratch dirs: lint gate + JS-parity/desktop/chat/
  dictation/auth/clarification sections passed (69 + 5 + 2
  passed across batches); failures seen were pre-existing
  stale docs pins and one disabled-workflow drift test,
  both present at `36225a78b` and untouched by this lane.
  No production code changed; gate still not passed;
  owner Windows proof still owed.

- Suite X failure-fix lane (2026-12-24, `packet0/suitefix-x`
  from `c159b53b8`; no push, no ZIP): reran the 89 Suite X
  ledger failures isolated on current HEAD — 85 failed /
  4 passed (batch4/batch5/fix5-security already fixed by
  Lane Z; fix38 timing artifact verified passing). Fixed
  84 of the 85: 28 deleted-probe pins re-pinned to the
  surviving e2e specs (probes never re-added), 15 record
  pins (settings counts, first-load 454,969/455,000,
  README, traceability evidence pointers to surviving
  docs, restored FEATURE_INVENTORY_FAILURES.txt, SBOM +
  duplication audit regenerated), behaviour/plain drift
  pinned to current plain sentences with raw internals
  asserted absent, 4 safety tests corrected to the
  never-Always floor (delete/publish ask, never allow),
  born-off workflow/automation defaults, auth-state
  fakes, web_search ask-tier fixtures (the max-iterations
  timeout was 3x120s approval waits, not a loop bug).
  Three genuine bugs fixed in code: (1) SB-06 taint label
  broke context-manager essential classification, so the
  rolling summary was truncated away — prefix match
  restored; (2) oversized-resume "do not fit" fell
  through normalize_error to the generic message — now
  the plain context-too-long sentence; (3) five SAFE-0
  model columns had startup ALTERs but no Alembic
  revision — added `sb08share1a2` so upgrade-head matches
  create_all. Post-fix: the 89 rerun 85 passed / 4 failed
  (lint + 3 snapshot/stale-pin items fixed immediately
  after; those 3 plus summary companions re-ran 4/5 with
  alembic then fixed, neighbours
  test_alembic_chain+test_context_manager+
  test_response_events 61 passed). Sole remaining failure
  is `test_lint_tests_zero`: ruff reports 988 errors over
  tests/ (112 in a-m scope, 876 outside it) — left red
  honestly; needs a dedicated lint lane, not weakened
  pins. No frontend files changed; first-load unchanged
  454,969 B gz. Gate still not passed; owner Windows
  proof still owed.

- Docs-perfect lane (2026-12-24, owner order 00:35 IST,
  `docs/model-switch` from `d2ab71ff6`; no push, no ZIP):
  `CURRENT_STATE.md`, `NEXT_AGENT.md` and `AGENTS.md`
  rewritten short and current for a model switch — branch
  truth (`development` `c1e352812` = full history with the
  clean `development-one` tree, updated by `commit-tree`
  after every `development-one` merge, never rewritten,
  deleted or pushed; `development-one` working branch;
  `integration/full-program` history parent; `main`/archive
  historical), programme state (SAFE-0 B1+B2 merged, gate
  R2 not passed on §8/§4, secret scrub 0, known failures
  fixed, frozen proof done, candidate `d2ab71ff6`), exact
  next step (§8 suite X/Y ledger + delta on the exact HEAD,
  re-gate §1, KF-08 WAL awaiting owner yes for
  `sangam-kf08`, owner Windows proof after the gate), gates,
  test commands and honest residuals. Stale batch-history
  clutter removed from the three handover docs; history
  remains here and in `HANDOVER.md`. The honest-riders truth
  (council = one model, three lenses) is kept in all three.

- Merge lane 11: frozen-exact lane merged into
  development-one (`packet0/frozen-exact` `1c9d98683`
  `--no-ff` into `d63fa024f`, merge commit `bf05c3b73`;
  no conflicts, no push, no ZIP). Frozen exact proof:
  exact candidate `d63fa024f` built via the user route
  `desktop/build-desktop.sh`, extracted archive, clean
  env, source off path — backend cold/warm/old-data and
  second-launch attach proved, browser never invoked.
  Two small packaging defects found and fixed: (1)
  `webview.start` printed two pywebview tracebacks
  before the plain no-GUI message and spawned the
  backend first — now a Linux no-GUI preflight says it
  plainly before log/lock/spawn; (2) a frozen backend
  re-invoke without shell env wrote its DB into the
  bundle (`_internal/history`) — now `run_backend_mode`
  applies the SangamData `backend_env` itself when
  frozen. Rebuilt artifact re-proved: plain single
  line, rc=1, no data touched; direct backend
  cold/warm DB in SangamData. Windows legs untested.
  Post-merge seam tests (isolated, unique workspace
  scratch): 80 passed — frozen-proof 7, desktop
  shell/hang neighbours 50, doc pins (honest-riders +
  docs/routes drift + README-human + swarm-h docs) 23,
  before and after this docs edit. Post-merge rescan
  `scripts/preowner_gate_check.py`: 0 secret-shaped
  matches in 2,861 scanned files; first load unchanged
  454,969 B gz of 455,000 (31 B headroom); 3,053
  tracked / 1,624 test files. The merge-lane-11 HEAD
  is the new candidate and the gate restarts at §1 on
  that exact HEAD — §8 full suite owed, §4
  frozen/Windows on the exact new candidate and owner
  proof remain owed; merge lane 11 stops for re-gate;
  no gate-pass claim.

- Merge lane 10: frozen-proof lane merged into
  development-one (`packet0/frozen-proof` `067daae93`
  `--no-ff` into `8315e7d83`, merge commit `ae6d000a4`;
  no conflicts, no push, no ZIP). Frozen evidence
  incorporated: frozen Linux first-open with no GTK/Qt
  reproduced — `webview.start` `WebViewException` was
  treated as a corrupt profile, permanently marking
  profile recovery and relaunching (second backend
  spawn); now a plain actionable message, rc=1, no
  recovery mark and no relaunch, verified in the rebuilt
  frozen artifact, with backend cold/warm/old-data and
  second-launch attach proved from the extracted archive
  (lane commit `067daae93`, based on `b9dbb7bba`).
  PRE-OWNER-GATE R2 ran on `8315e7d83` (record
  `51854b23f` on `packet0/preowner-gate2`) and did
  **not** pass: §8 full suite sections X/Y owed and §4
  frozen proof owed at that time (§2 secret scan 0 and
  the 5+2 known failures fixed+re-verified, 175 targeted
  tests passed; §11 owner Windows proof not run).
  Post-merge seam tests (isolated, unique workspace
  scratch): 77 passed — frozen-proof 4, desktop
  shell/hang neighbours 50, doc pins (honest-riders +
  docs/routes drift + README-human + swarm-h docs) 23.
  Post-merge rescan `scripts/preowner_gate_check.py`:
  0 secret-shaped matches in 2,861 scanned files; first
  load unchanged 454,969 B gz of 455,000 (31 B headroom);
  3,053 tracked / 1,624 test files. The merge-lane-10
  HEAD is the new candidate and the gate restarts at §1
  on that exact HEAD — §8 full suite, §4 frozen/Windows
  on the exact candidate and owner proof remain owed;
  merge lane 10 stops for re-gate; no gate-pass claim.

- Merge lane 9: Lane Z2 known-failures fix merged into
  development-one (`packet0/known-failures2` `2f25fbddd`
  `--no-ff` into `f13636ab7`, merge commit `d34860363`;
  CHANGELOG/CURRENT_STATE conflicts resolved as a union
  of both sides; no push, no ZIP). The 2
  `test_p51b114_f` failures Lane Z left outside its five
  are fixed truthfully (shared-link check pins the SB-08
  fragment+POST contract; docs check pins batch-113/112
  seam history in HANDOVER + ALL_GIVEN_LINKS and front
  doors to current truth; no production code changed).
  Post-merge seam tests (isolated, unique workspace
  scratch): `test_p51b114_f` 3 passed; doc-pin neighbours
  (honest-riders + docs/routes drift + README-human +
  swarm-h docs) 23 passed. Post-merge rescan
  `scripts/preowner_gate_check.py`: 0 secret-shaped matches
  in 2,860 scanned files; first load unchanged 454,969 B gz
  of 455,000 (31 B headroom); 3,052 tracked / 1,623 test
  files. The PRE-OWNER-GATE verdict on `b9dbb7bba` stands —
  **not passed**; the merge-lane-9 HEAD is the new candidate
  and the gate restarts at §1 on that exact HEAD — merge
  lane 9 stops for re-gate; no gate-pass claim.

- Merge lane 8: Lane Z known-failures fix merged into
  development-one (`packet0/known-failures` `fcf969c99`
  `--no-ff` into `085ad2cf5`, merge commit `38d2582c8`;
  CHANGELOG/CURRENT_STATE prepend conflicts resolved as a
  union of both sides; no push, no ZIP). The 5 known
  pre-existing failures are fixed truthfully (stale tests
  updated to the intentional plain-word/plain-message/
  defensive-marker behaviour, p1 strengthened with an AST
  integration gate; no production code changed). The 2
  `test_p51b114_f` failures outside Lane Z's five remain,
  re-verified post-merge (1 passed + 2 failed: shared-link
  plain message, batch-113 docs hash pin) — not fixed here,
  not hidden. Post-merge seam tests (isolated, unique
  workspace scratch): the 5 fixed tests 5 passed; doc-pin
  neighbours (honest-riders + docs/routes drift +
  README-human + swarm-h docs) 23 passed. Post-merge rescan
  `scripts/preowner_gate_check.py`: 0 secret-shaped matches
  in 2,860 scanned files; first load unchanged 454,969 B gz
  of 455,000 (31 B headroom); 3,052 tracked / 1,623 test
  files. The PRE-OWNER-GATE verdict on `b9dbb7bba` stands —
  **not passed**; the merge-lane-8 HEAD is the new candidate
  and the gate restarts at §1 on that exact HEAD — merge
  lane 8 stops for re-gate; no gate-pass claim.

- Lane Z2 known-failures fix (`packet0/known-failures2` from
  `085ad2cf5`; no push, no ZIP): the 2 `test_p51b114_f`
  failures Lane Z left outside its five are fixed truthfully,
  no production code changed. The shared-link check asserted
  the old path-token form; SB-08 killed that form on purpose
  (token in the fragment, POSTed to the shell), so the test
  now pins the true contract — shell carries "This link no
  longer works.", a bad POSTed token gets the plain
  shared-link sentence, the old path form is a plain
  not-found sentence, none echo the typed token. The
  batch-113 docs check required the `31bcd7742`/`d0802e031`
  seam hashes in README and every front-door doc; the
  canonical freeze slimmed those docs and CURRENT_STATE says
  other documents link there instead of copying batch
  history, so the test now pins the seam history in HANDOVER
  + ALL_GIVEN_LINKS, pins README/docs-index/ARCHITECTURE to
  current truth (729/4, freeze, not-perfect, CURRENT_STATE
  link), and pins the seam hashes absent from the front
  doors. Test counts are in CURRENT_STATE.md.

- Merge lane 7: Lane W2 secret scrub merged into
  development-one (`packet0/secret-scrub2` `c95e1cc51`
  `--no-ff` from candidate `b9dbb7bba`, merge commit
  `d6e940673`; no push, no ZIP). The PRE-OWNER-GATE verdict
  on `b9dbb7bba` stands — **not passed** (§2 secret fixtures,
  §8 full suite, §4 frozen/Windows owed). Post-merge rescan
  `scripts/preowner_gate_check.py`: 0 secret-shaped matches
  in 2,860 scanned files; first load unchanged 454,969 B gz
  of 455,000 (31 B headroom); 3,052 tracked / 1,623 test
  files. Post-merge seam tests (isolated, unique workspace
  scratch): affected subset + preowner 53 accounted,
  52 passed, one p17 redaction timing-leg failure under
  parallel-suite load (rerun; same failure verified at base
  in Lane W2; first seam run OOM-killed at 47/53, 6-test tail
  rerun passed); doc-pin neighbours 23 passed. The
  merge-lane-7 HEAD is the new candidate and the gate
  restarts at §1 on that exact HEAD — merge lane 7 stops for
  re-gate; no gate-pass claim.

- Lane W2 secret scrub (`packet0/secret-scrub2` from candidate
  `b9dbb7bba`; no push, no ZIP): the PRE-OWNER-GATE run on
  `b9dbb7bba` failed §2 with 52 secret-shaped matches in 19
  files (openai-style 45, github-token 4, nvidia-key 3),
  classified counts-only as 52 fake fixtures, 0 real-looking.
  Every literal is now built dynamically as an obvious fake of
  the same shape and length (repeated-character body, provider
  sub-prefix and distinctness preserved), including the
  split-built counterpart input in `test_p17_perf_stress.py`.
  Rescan `scripts/preowner_gate_check.py`: 0 matches in 2,860
  scanned files; first load unchanged 454,969 B gz. Affected
  tests (isolated, unique workspace scratch): 55 targeted
  accounted, 54 passed; one p17 timing-leg failure under
  parallel-suite load on an unchanged payload, verified
  failing the same way at base `b9dbb7bba` (redaction
  assertions pass in a direct probe); doc-pin neighbours
  15 passed. Gate restarts at §1 on
  the new candidate; full suite, frozen/Windows and owner
  proof still owed — no gate-pass claim.

- Lane Z known-failures fix (`packet0/known-failures` from
  `b9dbb7bba`): the 5 known pre-existing test failures are
  fixed truthfully, no production code changed — batch4
  notebook "everything" is the plain word for full (unknown
  modes still 422); fix5 http errors replace the whole raw
  provider detail with the plain sentence (secret and
  provider wording gone, structured details still redacted);
  p1 email/payment markers classified as defensive
  scrub/guardrail patterns plus an AST gate pinning real
  integrations to the sanctioned three; batch5 tool-limit
  and skills workflow-node errors pinned as their exact
  plain sentences. The 5 tests pass isolated; neighbours
  accounted in split runs: fix5+p1+p51b122+docs-drift
  29 passed, batch5+skills-cluster 49 passed,
  batch4 13 passed, p51b114-f 1 passed + 2
  pre-existing failures outside this lane's five
  (shared-link message, docs hash pin). No push, no ZIP.

- Merge lane 6: SB-03 + SB-07 merged into development-one
  (owner approved finishing both; SAFE-0 Batches 1+2 now
  complete). Paired-phone refusals are one effect-based table
  including skill/MCP/OpenAPI/artifact-binding doors; route
  pin 1359; settings-defaults audit 182 keys/60 verdicts
  clean; first load re-measured 454,969 B gz of 455,000
  (31 B headroom), exact pins re-pinned. Post-merge tests
  (isolated, unique workspace scratch): SB-01…SB-09 102
  accounted passed after one audit seam fix; Packet0/
  preowner/honest-riders/doc/route/first-load pins 58
  accounted after one stale-pin fix; neighbours 284
  accounted with only the 5 known pre-existing failures
  (batch4 notebook, fix5 redaction, p1 marker, batch5
  tool-budget, skills node message), each rerun. Per-slice
  residuals remain listed in CURRENT_STATE.md.
  PRE-OWNER-GATE has not run — it runs next on this exact
  candidate. No push, no ZIP.

- SB-07 (SAFE-0 Batch 2, MCP/OpenAPI/skill untrusted definitions):
  per-agent MCP tools/call now evaluates the agent's approval
  policy per call (destructive tools ask every time, read-only
  agents refuse writes); artifact MCP consent can no longer be
  self-bound through generic artifact storage; MCP server
  approval covers the exact command, environment fingerprint,
  pinned download version and local code hash, unpinned downloads
  are refused, and MCP subprocesses no longer inherit Sangam's
  secrets; imported OpenAPI tools start turned off behind a
  preview that shows the exact host and effect tiers and needs
  host confirmation, and imported write/destructive tools ask in
  chat per call; skill import/install is session-only behind a
  signed preview with exact file-set verification, validated
  skill ids and no symlink/traversal bundles. No push, no ZIP.

- SB-03 (SAFE-0): paired phone is no longer full-account — blanket
  approvals, workflow/automation arming, settings authority,
  provider keys/budgets, publishing, host code execution and bulk
  export are refused with plain 403s (including via `/api/v1`);
  ordinary phone use and the owner session are unaffected.
  Settings saves now carry a revision: a stale window conflicts
  plainly instead of reverting newer settings. Settings defaults
  audited (`scripts/audit_settings_defaults.py`, 181 keys, 59
  pinned verdicts); MCP write tools now ask for approval by
  default. No push, no ZIP.

- Merge lane 5: Lane V honest-label riders
  (`packet0/honest-riders` `746905bae`) merged into
  development-one (`bf49e04f2`). Docs conflicts resolved
  keeping both lanes' evidence; test-file count re-measured
  1,621 on the merged tree; first load re-measured exactly
  454,681 B gz of 455,000 (319 headroom, 43 files), exact
  pins truthful unchanged. Seam fix: stale P20 clipboard pin
  now asserts the LAN-safe helper (no raw execCommand outside
  it). Post-merge tests (isolated, unique workspace scratch):
  honest-riders 11 passed; preowner 6 passed;
  Packet0/registry/docs-drift 25 passed; doc pins 9 passed;
  council neighbours 30 passed; SW neighbours 23 passed;
  clipboard neighbours 22 passed; first-load pins 6 passed.
  SAFE-0 remaining is SB-03 and SB-07, both still blocked
  awaiting owner yes (untouched; secretscrub untouched).
  No push, no ZIP.

- Lane V pre-owner honest-label riders (`packet0/honest-riders`
  from `b9f070a2d`; PROG-PREOWNER-02/03/04; no push, no ZIP):
  Council is now labelled what it is — one model, three lenses
  (Skeptic/Builder/Pragmatist), not a multi-model discussion —
  in the mode menu, slash list, Tune disclosure, the verdict
  itself, the deliberate response (`panel_truth`) and the docs;
  the dry-route seat distribution across several supplied
  models is labelled a hypothetical preview only, never real
  routing. Every Copy button now goes through the LAN-safe
  clipboard helper, including shown-once secrets (personal
  tokens, Sangam key, TOTP secret, recovery codes, reset token)
  that were dead on a phone paired over plain HTTP, plus a Copy
  button on distribution shown-once text. The service worker
  handshakes its shell version with the page and caches per
  shell version, so old/new frontend files cannot quietly mix;
  a mismatch offers a plain reload instead of mixing. A boot
  watchdog shows plain words and a Reload button if Sangam
  fails or hangs while starting, instead of a white screen.
  First load 454,681 B gz of 455,000 (319 headroom).

- Merge lane 4: PRE-OWNER-GATE preparation
  (`packet0/preowner-prep`) merged into development-one.
  Preparation only — the gate itself has not run and no build
  is claimed ready. SAFE-0 remaining is SB-03 and SB-07, both
  still blocked awaiting owner yes (untouched by this merge).
  Post-merge tests (isolated, unique workspace scratch):
  preowner 6 passed; Packet0/registry/docs-drift 25 passed;
  doc pins 9 passed. No push, no ZIP.

- Merge lane 3 (SAFE-0 Batch 2): SB-06, SB-08 and SB-09
  merged serially into development-one (SB-03/SB-07 still
  blocked awaiting owner yes). Seam fixes: the project list
  now shows whether project instructions are trusted
  (`instructions_trusted`, previously detail-only), and
  first-load pins re-measured at 454,823 B gz of 455,000.
  No push, no ZIP.

- SB-09 (SAFE-0 Batch 2, sandbox honesty 14a): code tools that
  were labelled "sandboxed" now tell the truth — `execute_code`
  and `run_bash` run with your account's permissions and say so;
  the approval gate is the control, and restricted Python stays
  in chat Run / programmatic tools. Every code runner (tools,
  Run file, verify gate, worktree, security runner, PoC, test
  gate) now removes secret environment variables (allowlist, so
  provider keys never reach model-written code), caps output
  while reading and says when it was cut, and stops the whole
  process group on timeout. Run file shows a plain "not
  sandboxed — only run code you trust" warning. Secret-file
  rules agree everywhere (.envrc/.npmrc/auth.json refused in
  preview, editor, Run, LSP and diffs; .env.example allowed).
  Sangam will not edit `.git/config` (a planted fsmonitor/hooks
  line would turn read-only git into code execution), and its
  own read-only git calls neutralise planted config. LSP scans
  no longer follow symlinks out of the workspace. Two recorded
  pre-existing test failures fixed truthfully (never-Always
  floor ask for scoped delete/publish; light project-list
  projection). No push, no ZIP.

- SB-08 (SAFE-0 Batch 2 egress + share): render-check browser
  blocks all network from artifact HTML; crawl validates
  external discovered URLs and browser-crawls pinned with
  private-request guard after SSRF+robots; web_search and
  extract_web_page are confirmed egress (never-Always send,
  exact query/URL approval) and honour the web-search opt-out
  everywhere; recency-only auto-search needs the new
  autoWebSearchEnabled opt-in and non-manual queries are
  minimised; untrusted fence is nonce-bound/unescapable and
  tool results are fenced for the model; ?prompt&send=1 never
  auto-sends and ?q= waits for Search; agent/note share tokens
  move to link fragment + POST (old path links dead), shared
  notes serve a share-time snapshot, agent links expire
  (30 days default) and revoke/restore clear share state.
  No push, no ZIP.

- SB-06 (SAFE-0 Batch 2, memory scope): recalled, pinned and
  observation memory now rides as taint-labelled DATA in the user
  role (JSON-framed, origin/status/source-quote provenance) —
  never elevated to system, however the record was created;
  conversation summaries and client/imported "system" messages
  are demoted the same way, and extraction never re-extracts the
  data blocks. Review-before-use is the default for
  auto-extracted memories (only an explicit stored opt-out goes
  live); on-demand LLM extraction, memory import, sweep,
  workflow memory-save and run-memory mirrors save pending with
  honest origin (no laundering to "manual"). Imported project
  instructions (and editor-member instructions) are untrusted
  data until the owner re-saves them
  (`projects.instructions_trusted`). Memory delete/edit/move and
  confirmed ops are journaled: undo restores the exact record
  including status/origin/provenance (undo cannot approve a
  pending memory); owner edits refresh provenance. Bulk memory
  export (`/memory/export`, `/memory/summary.md`) is
  session-only — a read/chat/admin-lite PAT cannot exfiltrate
  the whole store. First load 454,870 B gz of 455,000.
  No push, no ZIP.

- PRE-OWNER-GATE preparation (Lane U): added
  `docs/planning/packet0/PREOWNER_GATE.md` — the exact-candidate
  gate checklist (identity stamp, secret scan, fresh extraction,
  frozen first-open fresh + old data, second launch,
  browser-not-open, PowerShell 5.1 audit, full/reconciled test
  counting rules, known-failure ledger, rollback, backup/restore
  proof, owner Windows proof one step at a time) — and
  `scripts/preowner_gate_check.py`, which reports candidate
  HEAD/tree/file count/first-load/secret-shaped count/test-file
  count without claiming a pass, plus integrity tests (6 passed
  isolated). Preparation only: the gate has not run, and no build
  is claimed ready. No push, no ZIP.

- SB-02 (SAFE-0 Batch 1 remainder): workflow send execution-time
  approval + disabled-means-disabled. The owner's arming
  acknowledgement is persisted (`workflows.effect_ack_hash`) and
  re-verified before any send step fires — scheduled, event,
  webhook, background and sub-workflow runs included — so an
  armed workflow with a missing/stale ack sends nothing and the
  run fails naming the exact recipient/destination. Playground
  and test-node send steps need the same exact ack. A switched-off
  workflow/automation no longer runs via owner run/app/bulk/
  replay/rerun/resume/redirect/run-now or agent tools (409/plain
  refusal; switch it on first). The workflow list gained an on/off
  toggle that shows send recipients/destinations plainly for
  confirmation before arming; canvas save, playground and step
  test confirm the same way. No push, no ZIP.
- SB-04 (SAFE-0 Batch 1 remainder): data-home / restore quarantine /
  same-chat double-spend. One data home named by `SANGAM_DATA_HOME`
  (source/LAN `mainfiles`, frozen desktop `SangamData`); a mode
  switch into an empty home copies the sibling database in
  (original untouched, authority quarantined, plain
  `DATA_HOME_NOTICE.txt` + `/ops/resources` warning) instead of
  opening a silent empty Sangam; both homes populated warns
  plainly and merges nothing (merge is an owner decision). A
  swapped/restored database is detected by identity marker,
  snapshotted, and quarantined before serving: workflows/
  automations off, PATs/paired devices revoked, sessions/pairings/
  phone tokens deleted, pending approvals expired, allow_always
  back to ask, automatic agents back to default, MCP/OpenAPI
  servers off. Undo re-enable/edit-restore of send workflows and
  spending automations, and agent import/version-restore/undo,
  no longer revive send/automatic authority. Chat turns take an
  atomic per-chat claim (plus per-send-intent id) before model/
  tool spend; a concurrent duplicate is refused plainly (409)
  with the draft kept, a failed turn frees its retry. Remaining
  SAFE-0 items: see CURRENT_STATE.md. No push, no ZIP.

- SB-05 (SAFE-0 blind-approval + FO-4 + doc pins): rendered
  Markdown can no longer produce a working credential form
  (form family/media embeds/style forbidden in the sanitizer;
  surviving inputs neutralised, task-list checkboxes disabled);
  link destinations are plainly visible (host shown, title on
  hover/long-press, userinfo/punycode/http/numeric warnings;
  citations and prompt sources show their host); artifact,
  React, tool-embed and design previews cannot silently navigate
  inside Sangam chrome (CSP form/base/frame kill, guard script,
  load-watch plain notice with restore). FO-4: instant-command
  exchanges persist as real chats/messages (temporary chats stay
  labelled not saved). The 4 pre-existing doc-pin failures are
  fixed truthfully (measured IA counts, current-shape pointers,
  hang-fix anchor where history lives, dead RESUME link).
  First load 454,781 B gz of 455,000. No push, no ZIP.
- Packet 0 recount: 122 given entries re-audited same-rubric at freeze HEAD `84258f4a9` (`docs/planning/packet0/GIVEN_122_RECOUNT.md`/`.json`, totals by `scripts/count_given_recount.py`, `tests/test_packet0_recount.py` 6 passed): 122 = have 15, partial 84, missing 5, flagged 7, not-required 5, unverified 6; 117 unique projects; nested #97 30 skills / #98 10 repos separate. Retired 93/18 figures stay retired.
- Packet0 requirement registry: generated
  `docs/planning/REQUIREMENT_REGISTRY.json`/`.md` (1,132 script-counted
  rows: SG 733, GIVEN 122, REQ 240, PROG 37) with source, feasibility,
  licence route, acceptance test types, current state, evidence pointer
  and testability lint per row; `scripts/build_requirement_registry.py`
  + `tests/test_requirement_registry.py`. GIVEN states reconciled to
  the recount above during serial merge (prior dated state kept in row
  notes); REQ states remain dated records; no percent-complete claim.
  No push, no ZIP.
- Packet 0 Lane K feasibility + requirement verification:
  30-cluster matrix in `docs/planning/packet0/` (3 feasible-now,
  20 feasible-with-work, 3 blocked-flagged, 4 not-feasible),
  script-counted with integrity tests; 122-entry recount
  `678308502` independently verified (15/84/5/7/5/6, 117 unique).
- SB-01 (SAFE-0 Batch 1 slice): effect/approval kernel
  (`backend/effect_kernel.py`). Delete/publish/spend/send always
  ask — blanket allow_always/automatic no longer cover them in the
  agent policy or chat gate, and cannot be stored for floor tools.
  Workflows/automations are born switched off; arming a workflow
  with send steps needs an acknowledgement bound to the exact
  server-computed send effects; version restore quarantines
  (switched off). Disabled run-trigger public webhook no longer
  fires (owner fire stays explicit) and honours Idempotency-Key
  claim-before-effect. Paired devices cannot mint PATs or change
  security/device/blanket-approval settings. Workflow/automation
  payloads carry scheduler truth (`scheduler_enabled`,
  `effectively_enabled`). Settings PUT omission no longer resets
  safety keys. Remaining SAFE-0 items: see CURRENT_STATE.md.
- Packet0 first-open verification (Lane L): phone setup-prompt
  button no longer clipped at 390px, missing optional voice
  engines no longer print raw warnings in the start window, and a
  stale legacy settings blob is cleaned up when server settings
  exist. Recorded in
  `docs/planning/packet0/FIRSTOPEN_VERIFICATION.md`; instant
  exchanges not being persisted (FO-4) remains open.
- Corrected model attribution for instant commands and the no-model setup
  message. The workflow canvas now shows the saved version immediately.
  Constrained the tokenizer dependency to restore local memory indexing.

- Made Windows test fixtures and file reads portable across path separators and default text encodings.
- Reduced repeated work in Settings search and separated simultaneous test logs. Replaced archived report checks with current documentation and behavior tests.

- Development branch fixes. Changing Thinking visibility updates existing replies.
  Fixed Settings searches that crashed or showed unrelated controls, stale voice
  approvals after mic failure, and WebView2 discovery under bracketed paths.
  Chat and artifact tests now exercise Chromium directly.
- P51B127: notifications plain delivery errors, chat/voice nana/nani, chat probe 54/54, desktop port/TLS truth frozen, docs re-based 122 links, fix chunk9 176/0, usability 56/56, cosmetic 58/58 clean; all 8 lanes done.
- P51B126: chat/voice bua/phupha, artifacts drag/keyboard truth 35/35, docs re-based 122 links, fix chunk8 183/0, usability journey 46/46 phone drawer + Settings search intent; A/D/I blocked awaiting owner yes.
- P51B125: health/startup plain, chat/voice tau/tai, Settings save-draft kept 52/52, build/install plain next steps frozen code42; F/G/H/I blocked awaiting owner yes.
- P51B124: import/backup validate-first, chat/voice chacha/chachi, welcome truth 30/30, installer guards, media damaged refused, fix chunk7 255/0, usability 46/46, cosmetic 42/42; all 8 lanes done.
- P51B123: auth plain waits, chat/voice mama/mami, chat focus hand-off 40/40, QR identity/wifi/cert truth, cosmetic accent icons 42/42; F/G/H blocked awaiting owner yes.
- P51B122: route errors plain root, sheet damaged refused + formula plain titles, cosmetic accent words readable 96/96; B/C/D/G/H blocked awaiting owner yes.
- P51B121: errors plain root, chat/voice uncle/aunty, Settings category search, desktop plain states, export damaged refused, fix chunk6, usability 55/55 (automation never auto-enabled, delete Undo), cosmetic 48/48; all 8 lanes done.
- P51B120: provider errors plain, chat/voice sir/madam root, Design Current honesty, backup/import validate-first, usability probe 25/25, cosmetic probe 42/42; F/G blocked awaiting owner yes.
- P51B119: join parity display==saved, code Copy/Run plain, installer preserved/pin truth, sheet garbage refused, fix chunk5; B blocked awaiting owner yes.
- P51B118: first-load reclaim 450,125, chat/voice didi root, Thinking Continue in place, titlebar truth, media garbage refused, fix chunk4; all lanes done.
- P51B117: run-stream plain errors, welcome reset re-arm, QR approval/cert truth, workflow runtime plain, fix chunk3; B blocked awaiting owner yes.
- P51B116: validation plain names, chat/voice bhaiya root, start second-launch truth, design/code-agent plain states, fix chunk2; C blocked awaiting owner yes.
- P51B115: height/unit plain answers, chat/voice dost root, Settings headings/search truth, projects/workspaces plain states; D/G blocked awaiting owner yes.
- P51B114: converter/calculator plain states, chat/voice vocative root, artifacts panel focus/inert, build-script plain refusal, notes/documents plain states, collection 13,854 clean; all lanes done.
- P51B113: CalDAV plain states, chat/voice hijack roots, composer/More truth, installer plain refusal + frozen proof, reminders/tasks plain states, verification lane complete 392/392; all lanes done.
- P51B112: agent-tool plain errors, chat/voice hijack roots, palette/sidebar reset truth, desktop exact-origin/prefs truth + frozen proof, calendar plain states, verification chunk19; all lanes done.
- P51B111: validation plain sentences, chat/voice forms, sidebar/search states, workflow plain states, verification chunk18; D blocked.
- P51B110: plain not-founds + seed scrub, chat/voice forms, settings draft/save, automation plain states, verification chunk17; D blocked.
- P51B109: artifact plain 404, chat/voice forms, chat/mic plain states, titlebar plain failures, audio/video import check, verification chunk16.
- P51B108: chat/voice hijacks, welcome/auth plain states, start plain states, media plain states, verification chunk15; A blocked.
- P51B107: auth plain errors, chat/voice hijacks, build needed-files gate, skills doc plain errors, verification chunk14; C blocked.
- P51B106: API plain errors, chat/voice forms, frozen data anchoring, document export plain states, verification chunk13; C blocked.
- P51B105: REQ-D-L recheck, chat/voice forms, backup/export/import plain states, sheet union/3D; C/G blocked.
- P51B104: REQ-C recount, chat/voice forms, settings search order, sheet table refs, verification chunk12; D blocked.
- P51B103: REQ-B complete, create-surface focus/plain states, sheet spill A1#, verification chunk11; B/D blocked.
- P51B102: REQ-B chunk, phone QR plain states, sheet @ intersection, verification chunk10; B/C blocked.
- P51B101: first-load reclaim 449,082, age/daypart chat, settings honesty/keyboard, installer hardening, verification chunk9; F blocked.
- P51B100: REQ-B recheck, ratio/area/age chat, nav focus traps, splash watchdog, bare union import, verification chunk8; all lanes done.
- P51B99: #98 audited, log/ln chat, frozen port hang fix, ROWS/COLUMNS union, verification chunk7; C blocked.
- P51B98: #97 names audited, chat/voice twins, chat UI probe, build-script hardening, multi-area INDEX, verification chunk6; all lanes done.
- P51B97: REQ-A re-audit complete, first-open fixes, verification chunk5; B/D/F blocked.
- P51B96: REQ-A chunk2, Hinglish chat/voice twins, sheet 3D refs, verification chunk4; C/D blocked.
- P51B95: REQ-A re-audit + robots.txt, theme Current honesty, old .env upgrade safety, ODS quoted sheets, verification; B blocked.
- P51B94: config copy-paste, settings search plain words, no black console windows, sheet intersection/union, verification; B blocked.
- P51B93: config spaces, split/GST voice, whole-column refs, verification; C/D blocked.
- P51B92: base URLs, GST/voice, frozen python child, array constants, verification; C blocked.
- P51B91: first-load reclaim, percent/voice, settings search, frozen data, DBCS, verification.
- P51B90: rupees/UI pins/verification clusters; A/D/F blocked.
- P51B89: spoken/Speak/settings/UI pins/CELL/verification; D blocked; first-load 454,841.
- P51B88: agents/models/settings/sheet/verification; D blocked; first-load 454,745.
- P51B87: docs/OpenAPI pins, reminder defects, UI tokens/reduced-motion, sheet IS/COUNT, verification sections; D blocked; first-load 454,653.
- P51B86: 122 extraction complete, settings order, desktop/installer, sheet aggregates, collection fixed 13,190; B blocked; seam 32 passed.

## Phase 51 batch 84 (2026-12-21 night, owner retest fixes, no push)
PowerShell 5.1 build Tee-Object failure fixed; Settings duplicates removed, one deliberate place per setting, clear order/search. Probe 17/17, isolated 126+18 passed. Counts 729/4/0.

## Phase 51 batch 83 (2026-12-21, owner extended time, no push)
A/D/F merged, B/C/E blocked. Chip instant plain-first; debris first-open fixes, frozen proof; docs 911 MD, tabs 368, journeys 14/14. First-load 454,109/455,000. Counts 729/4/0.

## Phase 51 batch 82 (2026-12-21, owner testing till 22:00 IST, no push)
A/D/F merged, B/C/E blocked awaiting owner approval. Open-tab/offline-resend fixes; backend child-tree cleanup, frozen pass; docs 908 MD, tabs 368, journeys 13/14 honest. First-load 454,109/455,000. Counts 729/4/0.

## Phase 51 batch 81 (2026-12-21, owner testing till 22:00 IST, no push)
A/B/D/F merged, C+E blocked. Archive/IME fixes; bare-scale marks; hung-orphan takeover, frozen revival; docs 904 MD, tabs 368, journeys rerun 14/14. First-load 453,883/455,000. Counts 729/4/0.

## Phase 51 batch 80 (2026-12-21, owner testing till 22:00 IST, no push)
A/B/D/F merged, C+E blocked awaiting owner approval. Reply-kill + queue-full fixes; ka-fraction/marks; attached-window takeover, frozen Linux pass; docs 900 MD, tabs 368, journeys rerun 14/14. First-load 453,668/455,000. Counts 729/4/0.

## Phase 51 batch 79 (2026-12-21, owner testing till 22:00 IST, no push)
A-D/F merged, E still blocked. Draft resurrection fix; money forms; colour/disabled UI; session watchdog + backend supervisor, frozen Linux pass; docs 895 MD, journeys 14/14, tabs honest 212 under load. First-load 453,332/455,000. Counts 729/4/0.

## Phase 51 batch 78 (2026-12-21, owner testing till 22:00 IST, no push)
A-D/F merged, E still blocked. Dictation mirror parity 1327 cases; money/pauna; heading voice; hung-start watchdog + WebView2 runtime check, frozen Linux pass; docs 890 MD, tabs 368, journeys 14/14. First-load 453,157/455,000. Counts 729/4/0.

## Phase 51 batch 77 (2026-12-21, owner testing till 22:00 IST, no push)
A-D/F merged, E still blocked awaiting owner approval. Dictation maha/doubled general fix; word-money/Hindi currency/scales; RTL/UA/mic-Send measured UI; titlebar hung-renderer bypass + WebView2 profile recovery, frozen Linux pass; docs 885 MD, tabs 368, journeys 14/14. First-load 453,231/455,000. Counts 729/4/0.

## Phase 51 batch 76 (2026-12-21, ZIP delivered, owner testing till 22:00 IST, no push)
A-D/F/G merged, E security blocked awaiting owner approval (no edits). General dictation elongation fix; Hindi/scales/reminder/email plain words; measured UI list/iframe/backdrop fixes; 7 desktop hang-risk fixes + frozen Linux proof (Windows owner proof); docs/structure audit 879 MD 0 broken links + structure map; fence info-string fix, probe 17/18 snake 2/3. Seam 37 passed, first-load 453,855/455,000. Counts 729/4/0.

## Phase 51 batch 75 (2026-12-21, no ZIP — deadline 2026-12-21 18:00 IST)
A-G: hajjaaaaaaaaaaaarrrrrrrrrrrr/laakhkhaaaaaaaaaaaa/karorrrraaaaaaaaaaa/arrabbbbaaaaaaaaaaaa/kharrabbbbaaaaaaaaaaaa/neelllllaaaaaaaaaaaa/paddmmaaaaaaaaaaaaaa/shankhkhhaaaaaaaaaaaaaa dictation variants (mirror byte-checked), plain access-key words, figcaption default leak closed + first-load reclaim, garbage platform/icon shell guard, PushMonkey/LetReach/PushPrime/Subscribers/PushPro POSTs ask, 122 docs re-based, verification probe 12/14 (snake 1/3 compiles, finish=stop x3). Tabs 368 PASS 0 FAIL, journeys 14/14, frozen fresh-copy first-open re-proved. First-load 453,808/455,000 (1,192B headroom). Counts 729/4/0.

## Phase 51 batch 74 (2026-12-21, no ZIP — deadline 2026-12-21 18:00 IST)
A-G: hajjaaaaaaaaaaarrrrrrrrrrr/laakhkhaaaaaaaaaaa/karorrrraaaaaaaaaa/arrabbbbaaaaaaaaaaa/kharrabbbbaaaaaaaaaaa/neelllllaaaaaaaaaaa/paddmmaaaaaaaaaaaaa/shankhkhhaaaaaaaaaaaaa dictation variants (mirror byte-checked), plain connected-tool words, ruby/rt/rp default leak closed + first-load reclaim, garbage env/free_fn/tmp shell guard, PushAssist/Pushnami/PushOwl/FoxPush/Pushly POSTs ask, 122 docs re-based, verification probe 12/14 (snake 1/3 compiles, finish=stop x3). Tabs 368 PASS 0 FAIL, journeys 14/14, frozen fresh-copy first-open re-proved. First-load 453,800/455,000 (1,200B headroom). Counts 729/4/0.

## Phase 51 batch 73 (2026-12-21, no ZIP — deadline 2026-12-21 18:00 IST)
A-G: hajjaaaaaaaaaarrrrrrrrrr/laakhkhaaaaaaaaaa/karorrrraaaaaaaaa/arrabbbbaaaaaaaaaa/kharrabbbbaaaaaaaaaa/neelllllaaaaaaaaaa/paddmmaaaaaaaaaaaa/shankhkhhaaaaaaaaaaaa dictation variants (mirror byte-checked), plain saved-approach words, bdi/bdo default leak closed + first-load reclaim, garbage frozen shell guard, PushAlert/Batch/PushBots/Pushpad/NotifyVisitors POSTs ask, 122 docs re-based, verification probe 14/14 (snake 3/3 compiles, finish=stop x3). Tabs 368 PASS 0 FAIL, journeys 14/14, frozen fresh-copy first-open re-proved. First-load 453,788/455,000 (1,212B headroom). Counts 729/4/0.

## Phase 51 batch 72 (2026-12-21, no ZIP — deadline 2026-12-21 18:00 IST)
A-G: hajjaaaaaaaaarrrrrrrrr/laakhkhaaaaaaaaa/karorrrraaaaaaaa/arrabbbbaaaaaaaaa/kharrabbbbaaaaaaaaa/neelllllaaaaaaaaa/paddmmaaaaaaaaaaa/shankhkhhaaaaaaaaaaa dictation variants + b71 mirror backspace fix, plain figure-example words, search/hgroup default leak closed + first-load reclaim, garbage backend_env shell guard, Webpushr/Gravitec/Aimtell/Truepush/PushCrew POSTs ask, 122 docs re-based, verification probe 13/14 (snake 2/3 compiles, finish=stop x3). Tabs 368 PASS 0 FAIL, journeys 14/14 (rerun; J05 flake run1), frozen fresh-copy first-open re-proved. First-load 453,760/455,000 (1,240B headroom). Counts 729/4/0.

## Phase 51 batch 71 (2026-12-21, no ZIP — deadline 2026-12-21 18:00 IST)
A-G: hajjaaaaaaaarrrrrrrr/laakhkhaaaaaaaa/karorrrraaaaaaa/arrabbbbaaaaaaaa/kharrabbbbaaaaaaaa/neelllllaaaaaaaa/paddmmaaaaaaaaaa/shankhkhhaaaaaaaaaa dictation variants, plain speaker-message words, picture max-width default leak closed + first-load reclaim, garbage raising ready/sleep/poll shell-wait guard, PushEngage/iZooto/SendPulse/Kumulos/Notificare POSTs ask, 122 docs re-based, verification probe 13/14 (snake 2/3 compiles, finish=stop x3). Tabs 368 PASS 0 FAIL, journeys 14/14, frozen fresh-copy first-open re-proved. First-load 453,747/455,000 (1,253B headroom). Counts 729/4/0.

## Phase 51 batch 70 (2026-12-21, no ZIP — deadline 2026-12-21 18:00 IST)
A-G: hajjaaaaaaarrrrrrr/laakhkhaaaaaaa/karorrrraaaaaa/arrabbbbaaaaaaa/kharrabbbbaaaaaaa/neelllllaaaaaaa/paddmmaaaaaaaaa/shankhkhhaaaaaaaaa dictation variants + b69 mirror missing-dot fix, plain priority/not-found words, option/optgroup font default leak closed + first-load reclaim, garbage clock/progress shell-wait guard, Pushwoosh/Batch/Pusher/WonderPush/Pushpad POSTs ask, 122 docs re-based, verification probe 13/14 (snake 2/3 compiles, finish=stop x3). Tabs 368 PASS 0 FAIL, journeys 14/14, frozen fresh-copy first-open re-proved. First-load 453,734/455,000 (1,266B headroom). Counts 729/4/0.

## Phase 51 batch 69 (2026-12-21, no ZIP — deadline 2026-12-21 18:00 IST)
A-G: hajjaaaaaarrrrrr/laakhkhaaaaaa/karorrrraaaaa/arrabbbbaaaaaa/kharrabbbbaaaaaa/neelllllaaaaaa/paddmmaaaaaaaa/shankhkhhaaaaaaaa dictation variants, plain participant/music/sound words, object/embed overflow default leak closed + first-load reclaim, garbage wait_for_backend huge-timeout guard, CleverTap/MoEngage/WebEngage/Leanplum/Appcues POSTs ask, 122 docs re-based, verification probe 13/14 (snake 2/3 compiles, finish=stop x3). Tabs 368 PASS 0 FAIL, journeys 14/14, frozen fresh-copy first-open re-proved. First-load 453,721/455,000 (1,279B headroom). Counts 729/4/0.

## Phase 51 batch 68 (2026-12-21, no ZIP — deadline 2026-12-21 18:00 IST)
A-G: hajjaaaaarrrrr/laakhkhaaaaa/karorrrraaaa/arrabbbbaaaaa/kharrabbbbaaaaa/neelllllaaaaa/paddmmaaaaaaa/shankhkhhaaaaaaa dictation variants, plain alert-kind/speaking-order words, input/select/textarea font default leak closed + first-load reclaim, garbage backend_ready huge-timeout guard, Customer.io/Iterable/Braze/Loops/Vero POSTs ask, 122 docs re-based, verification probe 14/14 (snake 3/3 compiles, finish=stop x3). Tabs 368 PASS 0 FAIL, journeys 14/14, frozen fresh-copy first-open re-proved. First-load 453,708/455,000 (1,292B headroom). Counts 729/4/0.

## Phase 51 batch 67 (2026-12-21, no ZIP — deadline 2026-12-21 18:00 IST)
A-G: hajjaaaarrrr/laakhkhaaaa/karorrrraaa/arrabbbbaaaa/kharrabbbbaaaa/neelllllaaaa/paddmmaaaaaa/shankhkhhaaaaaa dictation variants, plain rewrite-style words, button font default leak closed + first-load reclaim, garbage wait-timeout nan/inf guard, Keap/ActiveCampaign/Drip/HelpScout/Front/Missive POSTs ask, 122 docs re-based, verification probe 12/14 (snake 1/3 compiles, finish=stop x3). Tabs 368 PASS 0 FAIL, journeys 14/14, frozen fresh-copy first-open re-proved. First-load 453,704/455,000 (1,296B headroom). Counts 729/4/0.

## Phase 51 batch 66 (2026-12-21, no ZIP — deadline 2026-12-21 18:00 IST)
A-G: hajjaaarrr/laakhkhaaa/karorrrraa/arrabbbbaaa/kharrabbbbaaa/neelllllaaa/paddmmaaaaa/shankhkhhaaaaa dictation variants, plain writing/files words, fieldset default leak closed + first-load reclaim, garbage stop-timeout/splash guard, Pipedrive/Insightly/Copper/Close/Smartsheet POSTs ask, 122 docs re-based, verification probe 13/14 (snake 2/3 compiles, finish=stop x3). Tabs 368 PASS 0 FAIL, journeys 14/14, frozen fresh-copy first-open re-proved. First-load 453,697/455,000 (1,303B headroom). Counts 729/4/0.

## Phase 51 batch 65 (2026-12-21, no ZIP — deadline 2026-12-21 18:00 IST)
A-G: hajjaaarr/laakhkhaa/karorrrra/arrabbbbaa/kharrabbbaa/neelllllaa/paddmmaaaa/shankhkhhaaaa dictation variants, plain security/eval/life words, dialog default leak closed + first-load reclaim, garbage dispatcher cap/throttle interval guard, Intercom/Mailchimp/ConvertKit/Klaviyo/Brevo POSTs ask, 122 docs re-based, verification probe 12/14 (snake 1/3 compiles, finish=stop x3). Tabs 368 PASS 0 FAIL, journeys 14/14, frozen fresh-copy first-open re-proved. First-load 453,681/455,000 (1,319B headroom). Counts 729/4/0.

## Phase 51 batch 64 (2026-12-21, no ZIP — deadline 2026-12-21 18:00 IST)
A-G: hajjaarr/laakhkha/karorrra/arrabbbaa/kharrabbaa/neellllaa/paddmmaaa/shankhkhhaaa dictation variants, plain deferred/ledger words, b/strong/i/em default leak closed + first-load reclaim, garbage set_desktop_pref key guard, Webflow/Ghost/Shopify/Contentful/Sanity POSTs ask, 122 docs re-based, verification probe 14/14 (snake 3/3 compiles, finish=stop x3). Tabs 368 PASS 0 FAIL, journeys 14/14, frozen fresh-copy first-open re-proved. First-load 453,675/455,000 (1,325B headroom). Counts 729/4/0.

## Phase 51 batch 63 (2026-12-21, no ZIP — deadline 2026-12-21 18:00 IST)
A-G: hajjarr/laakkhha/karorrr/arrabbaa/kharrabaa/neelllaa/paddmmaa/shankhkhhaa dictation variants, plain permission/budget words, s/del/ins default leak closed + first-load reclaim, garbage InstanceLock claim-port/set_backend_pid guard, Miro/Figma/Canva/Typeform/Calendly POSTs ask, 122 docs re-based, verification probe 14/14 (snake 3/3 compiles, finish=stop x3). Tabs 368 PASS 0 FAIL, journeys 14/14, frozen fresh-copy first-open re-proved. First-load 453,652/455,000 (1,348B headroom). Counts 729/4/0.

## Phase 51 batch 62 (2026-12-21, no ZIP — deadline 2026-12-21 18:00 IST)
A-G: hazzarr/laakhh/karorra/arrabaa/kharabbaa/neellla/padmmaa/shankkhhaa dictation variants, plain sharing/permission words, dfn/var/samp/u default leak closed + first-load reclaim, garbage InstanceLock state_dir guard, Graph/Gmail/Calendar/Zoom POSTs ask, 122 docs re-based, verification probe 14/14 (snake 3/3 compiles, finish=stop x3). Tabs 368 PASS 0 FAIL, journeys 14/14, frozen fresh-copy first-open re-proved. First-load 453,639/455,000 (1,361B headroom). Counts 729/4/0.

## Phase 51 batch 61 (2026-12-21, no ZIP — deadline 2026-12-21 18:00 IST)
A-G: hazaarr/laakhha/karorr/arraba/kharraba/padmma/shankkhha dictation variants, plain adapter words, abbr/cite/q default leak closed + first-load reclaim, garbage tasklist-csv guard, Drive/Sheets/Dropbox/Box POSTs ask, 122 docs re-based, verification probe 13/14 (snake 2/3 compiles, finish=stop x3). Tabs 368 PASS 0 FAIL, journeys 14/14, frozen fresh-copy first-open re-proved. First-load 453,616/455,000 (1,384B headroom). Counts 729/4/0.

## Phase 51 batch 60 (2026-12-21, no ZIP — deadline 2026-12-21 18:00 IST)
A-G: doubled-consonant hajaarr/arrab/kharrab/neell/shankkh dictation variants, plain durable-task words, menu/dir/address default leak closed + first-load reclaim, garbage clamp_to_screens state guard, Confluence/Bitbucket/Sentry/Datadog/PagerDuty/Amplitude/Mixpanel/Segment/LaunchDarkly/AzureDevOps POSTs ask, 122 docs re-based, verification probe 11/14 (snake 0/3 compiles, finish=stop x3). Tabs 368 PASS 0 FAIL, journeys 14/14, frozen fresh-copy first-open re-proved. First-load 453,584/455,000 (1,416B headroom). Counts 729/4/0.

## Phase 51 batch 59 (2026-12-21, no ZIP — deadline 2026-12-21 18:00 IST)
A-G: doubled-consonant hazzar/laakkha/karodd dictation variants, plain lifecycle-stage words, meter/sup/sub default leak closed + first-load reclaim, garbage start_backend popen guard, Salesforce/Zoho/Freshdesk/Intercom/HelpScout/Basecamp/Teamwork/Crisp/Drift/Freshsales POSTs ask, 122 docs re-based, verification probe 12/14 (snake 1/3 compiles, finish=stop x3). Tabs 368 PASS 0 FAIL, journeys 14/14, frozen fresh-copy first-open re-proved. First-load 453,552/455,000 (1,448B headroom). Counts 729/4/0.

## Phase 51 batch 58 (2026-12-21, no ZIP — deadline 2026-12-21 18:00 IST)
A-G: bare shaankhha/paaddma dictation variants, plain run-kind/helper words, svg default leak closed + first-load reclaim, garbage stop_backend timeout guard, Monday/Todoist/HubSpot/Zendesk/Pipedrive/Smartsheet/Wrike POSTs ask, 122 docs re-based, verification probe 13/14 (snake 2/3 compiles, finish=stop x3). Tabs 368 PASS 0 FAIL, journeys 14/14, frozen fresh-copy first-open re-proved. First-load 453,564/455,000 (1,436B headroom). Counts 729/4/0.

## Phase 51 batch 57 (2026-12-21, no ZIP — deadline 2026-12-21 18:00 IST)
A-G: remaining maha shaankhha dictation variants, plain restore-choice words, canvas/iframe/audio default leak closed (design-preview widths kept), garbage wait_for_backend guard, Linear/Jira/Trello/Asana/ClickUp/Airtable POSTs ask, 122 docs re-based, verification probe 14/14 (snake 3/3 compiles, finish=stop x3). Tabs 368 PASS 0 FAIL, journeys 14/14, frozen fresh-copy first-open re-proved. First-load 454,007/455,000 (993B headroom). Counts 729/4/0.

## Phase 51 batch 56 (2026-12-21, no ZIP — deadline 2026-12-21 18:00 IST)
A-G: shaankhhaa maha dictation variants, plain diagnose-step words, img/video default leak closed, garbage pick_port guard, GitLab/Notion publish POSTs ask, 122 docs re-based, verification probe 13/14 (snake 2/3 compiles, finish=stop x3). Tabs 368 PASS 0 FAIL, journeys 14/14, frozen fresh-copy first-open re-proved. First-load 453,949/455,000 (1,051B headroom). Counts 729/4/0.

## Phase 51 batch 55 (2026-12-21, no ZIP — deadline 2026-12-21 18:00 IST)
A-G: mahaashankhhaa dictation variants, plain decision-engine words, progress default leak closed, garbage backend-command guard, GitHub publish POSTs ask, 122 docs re-based, verification probe 11/14 (snake 0/3 compiles, finish=stop x3). Tabs 368 PASS 0 FAIL, journeys 14/14, frozen fresh-copy first-open re-proved. First-load 453,878/455,000 (1,122B headroom). Counts 729/4/0.

## Phase 51 batch 54 (2026-12-21, no ZIP — deadline 2026-12-21 18:00 IST)
A-G: neellaa/paddmaa/shankhhaa dictation, plain learnings kind/scope words, mark default leak closed, garbage data-home-root guard, Stripe account/token POSTs ask, 122 docs re-based, verification probe 13/14 (snake 2/3 compiles, finish=stop x3). Tabs 368 PASS 0 FAIL, journeys 14/14, frozen fresh-copy first-open re-proved. First-load 453,802/455,000 (1,198B headroom). Counts 729/4/0.

## Phase 51 batch 53 (2026-12-21, no ZIP — deadline 2026-12-21 18:00 IST)
A-G: araabaa/kharaabaa dictation, plain security-review language words, caption/th/td default leak closed, garbage data/key-root guard, Stripe credit/invoice/session/key POSTs ask, 122 docs re-based, verification probe 14/14 (snake 3/3 compiles, finish=stop x3). Tabs 368 PASS 0 FAIL, journeys 14/14, frozen fresh-copy first-open re-proved. First-load 453,720/455,000 (1,280B headroom). Counts 729/4/0.

## Phase 51 batch 52 (2026-12-21, no ZIP — deadline 2026-12-21 18:00 IST)
A-G: hajaaraa/hazaraa dictation, plain durable-task words, ul/ol/code/kbd/table default leak closed, garbage lan-root guard, Stripe confirmation/payment-record/portal POSTs ask, 122 docs re-based, verification probe 12/14 (snake 1/3 compiles, finish=stop x3). Tabs 368 PASS 0 FAIL, journeys 14/14, frozen fresh-copy first-open re-proved. First-load 453,645/455,000 (1,355B headroom). Counts 729/4/0.

## Phase 51 batch 51 (2026-12-21, no ZIP — deadline 2026-12-21 18:00 IST)
A-G: trailing-aa scale dictation, plain artifact words, legend/summary/pre default leak closed, garbage store-override guard, Stripe meter-event/association/payment-page POSTs ask, 122 docs re-based, verification probe 13/14 (snake 2/3 compiles, finish=stop x3). Tabs 368 PASS 0 FAIL, journeys 14/14, frozen fresh-copy first-open re-proved. First-load 453,560/455,000 (1,440B headroom). Counts 729/4/0.

## Phase 51 batch 50 (2026-12-21, no ZIP — deadline 2026-12-21 18:00 IST)
A-G: hajaar/hazara dictation, plain routing words, blockquote/hr/fieldset default leak closed, garbage sqlite-anchor guard, Stripe source/review/config POSTs ask, 122 docs re-based, verification probe 13/14 (snake 2/3 compiles, finish=stop x3). Tabs 368 PASS 0 FAIL, journeys 14/14 (Ollama restarted after runtime restart), frozen fresh-copy first-open re-proved. First-load 453,482/455,000 (1,518B headroom). Counts 729/4/0.

## Phase 51 batch 49 (2026-12-21, no ZIP — deadline 2026-12-21 18:00 IST)
A-G: mahaa shankha/shaankh dictation, plain hunt words (last raw reprs), h5/h6/figure/dl/dd/small default leak closed, garbage host/path/url guards, Stripe meter/tax/domain/feature POSTs ask, 122 docs re-based, verification probe 13/14 (snake 2/3 compiles, finish=stop x3). Tabs 368 PASS 0 FAIL, journeys 14/14 rerun (first J05 flake), frozen fresh-copy first-open re-proved. First-load 453,393/455,000 (1,607B headroom). Counts 729/4/0.

## Phase 51 batch 48 (2026-12-21, no ZIP — deadline 2026-12-21 18:00 IST)
A-G: mahaa/maha shankhaa dictation, plain hunt words, global h1/h5/h6 heading voice, garbage host guard, Stripe shipping/tax/secret/report POSTs ask, 122 docs re-based, verification probe 14/14 (snake 3/3 compiles, finish=stop x3). Tabs 368 PASS 0 FAIL, journeys 14/14 J13 clean first run, frozen fresh-copy first-open re-proved. First-load 453,265/455,000 (1,735B headroom). Counts 729/4/0.

## Phase 51 batch 47 (2026-12-21, no ZIP — deadline 2026-12-21 18:00 IST)
A-G: shaankhaa/maha-shaankhaa dictation, plain hunt words, tweak font/line/contrast CSS fallbacks, garbage icon-root guard, Stripe dispute/card/account POSTs ask, 122 docs re-based, verification probe 13/14 (snake 2/3 compiles, finish=stop x3). Tabs 368 PASS 0 FAIL, journeys 14/14 J13 clean first run, frozen fresh-copy first-open re-proved. First-load 453,232/455,000 (1,768B headroom). Counts 729/4/0.

## Phase 51 batch 46 (2026-12-21, no ZIP — deadline 2026-12-21 18:00 IST)
A-G: shankhaa/maha-shaankh dictation, plain hunt words, tweak-label-size CSS fallback, garbage bounds/root/NaN-elapsed guard, Stripe coupon/file/token POSTs ask, 122 docs re-based, verification probe 13/14 (snake 2/3 compiles, finish=stop x3). Tabs 368 PASS 0 FAIL, journeys 14/14 J13 clean first run, frozen fresh-copy first-open re-proved. First-load 453,232/455,000 (1,768B headroom). Counts 729/4/0.

## Phase 51 batch 45 (2026-12-21, no ZIP — deadline 2026-12-21 18:00 IST)
A-G: paadmaa/shaankh dictation, plain hunt words, code-gutter/chart-zero CSS fallbacks, garbage pid/elapsed guard, Stripe create POSTs ask, 122 docs re-based, verification probe 13/14 (snake 2/3 compiles, finish=stop x3). Tabs 368 PASS 0 FAIL, journeys 14/14 J13 clean first run, frozen fresh-copy first-open re-proved. First-load 453,231/455,000 (1,769B headroom). Counts 729/4/0.

## Phase 51 batch 44 (2026-12-21, no ZIP — deadline 2026-12-21 18:00 IST)
A-G: paadma/shaankha dictation, plain hunt words, undefined --text-md defined, garbage argv/port/paths guard, PayPal authorization/evidence ask, 122 docs re-based, verification probe 14/14 (snake 3/3 compiles, finish=stop x3). Tabs 368 PASS 0 FAIL, journeys 14/14 J13 clean (run3 after 0.5b flakes), frozen fresh-copy first-open re-proved. First-load 453,225/455,000 (1,775B headroom). Counts 729/4/0.

## Phase 51 batch 43 (2026-12-21, no ZIP — deadline 2026-12-21 18:00 IST)
A-G: araaba/kharaaba dictation, plain hunt words, undefined --surface vars defined + comment reclaim, garbage prefs/screens guard, PayPal capture/refund ask, 122 docs re-based, verification probe 14/14 (snake 3/3 compiles, finish=stop x3). Tabs 368 PASS 0 FAIL, journeys 14/14 J13 clean (Ollama restarted mid-seam), frozen fresh-copy first-open re-proved. First-load 453,188/455,000 (1,812B headroom). Counts 729/4/0.

## Phase 51 batch 42 (2026-12-21, no ZIP — deadline 2026-12-21 18:00 IST)
A-G: laakha/karora dictation, plain hunt words, logo-filter cross-theme flip, garbage direction/min resize guard, PayPal identity/webhook-check ask, 122 docs re-based, verification probe 13/14 (snake 2/3 compiles, finish=stop x3). Tabs 368 PASS 0 FAIL, journeys 14/14 J13 clean, frozen fresh-copy first-open re-proved. First-load 454,663/455,000 (337B headroom). Counts 729/4/0.

## Phase 51 batch 41 (2026-12-21, no ZIP — deadline 2026-12-21 18:00 IST)
A-G: hazaara/lakha/crora dictation, plain hunt words, color-scheme cross-theme flip, garbage saved-geometry first-open guard, PayPal risk/templates ask, 122 docs re-based, verification probe 13/14 (snake 2/3 compiles, finish=stop x3). Tabs 368 PASS 0 FAIL, journeys 14/14 J13 clean, frozen fresh-copy first-open re-proved. First-load 454,613/455,000 (387B headroom). Counts 729/4/0.

## Phase 51 batch 40 (2026-12-21, no ZIP — deadline 2026-12-21 18:00 IST)
A-G: araba/kharaba/neela dictation, plain hunt words, shadow-3/panel/lg cross-theme flip, garbage clamp-geometry resize guard, PayPal orders ask, 122 docs re-based, verification probe 14/14 (snake 3/3 compiles, finish=stop x3). Tabs 368 PASS 0 FAIL, journeys 14/14 J13 clean, frozen fresh-copy first-open re-proved. First-load 454,565/455,000 (435B headroom). Counts 729/4/0.

## Phase 51 batch 39 (2026-12-21, no ZIP — deadline 2026-12-21 18:00 IST)
Ollama restarted (qwen2.5:0.5b, 11499); b38 probe rerun 13/14 (snake 2/3 compiles, finish=stop x3) and journeys 14/14 J13 clean close the b38 live gap. A-G: maha shankha dictation, plain hunt words, sunken/panel/quote/shadow cross-theme flip, non-dict previous close-chain guard, PayPal payment/agreement ask, 122 docs re-based, verification probe 14/14 (snake 3/3 compiles, finish=stop x3). Tabs 368 PASS 0 FAIL, frozen fresh-copy first-open re-proved. First-load 454,515/455,000 (485B headroom). Counts 729/4/0.

## Phase 51 batch 38 (2026-12-21, no ZIP — deadline 2026-12-21 18:00 IST)
A-G: padmaa/shankha dictation, plain hunt words, tertiary/panel cross-theme flip, non-dict geometry close-chain guard, PayPal application/tracker ask, 122 docs re-based, verification probe added (not run live — Ollama down, snake/journeys unproven b38). Tabs 368 PASS 0 FAIL, frozen fresh-copy first-open re-proved. First-load 454,421/455,000 (579B headroom). Counts 729/4/0.

## Phase 51 batch 37 (2026-12-21, no ZIP — deadline 2026-12-21 18:00 IST)
A-G: araab/kharaab dictation, plain hunt words, secondary/raised cross-theme flip, non-finite geometry close-chain guard, PayPal token/referral ask, 122 docs re-based, verification probe 12/14 (snake 1/3 compiles, finish=stop x3). Tabs 368, journeys 13/14 J13 clean (J08 model stopped early), frozen fresh-copy first-open re-proved. First-load 454,382/455,000 (618B headroom). Counts 729/4/0.

## Phase 51 batch 36 (2026-12-21, no ZIP — deadline 2026-12-21 18:00 IST)
A-G: hazar/laakh dictation, plain hunt words, base/glass/composer cross-theme flip, bad-geometry close-chain guard, PayPal catalog/token ask, 122 docs re-based, verification probe 13/14 (snake 2/3 compiles, finish=stop x3). Tabs 368, journeys 14/14 J13 clean, frozen fresh-copy first-open re-proved. First-load 454,351/455,000 (649B headroom). Counts 729/4/0.

## Phase 51 batch 35 (2026-12-21, no ZIP — deadline 2026-12-21 18:00 IST)
A-G: karod/karor dictation, plain hunt words, soft-tint cross-theme flip, window-state save TypeError suppressed, PayPal webhook/vault ask, 122 docs re-based, verification probe 14/14 (snake 3/3 compiles, finish=stop x3). Tabs 368, journeys 14/14 J13 clean, frozen fresh-copy first-open re-proved. First-load 454,288/455,000 (712B headroom, reclaimed from 125B). Counts 729/4/0.

## Phase 51 batch 34 (2026-12-21, no ZIP — deadline 2026-12-21 18:00 IST)
A-G: maha-shankh split-spelling dictation, plain tick-confirm words, sunken-grounds cross-theme flip, throttle timer-cancel suppressed, PayPal dispute-message/billing-plan ask, 122 docs re-based, verification probe 13/14 x2 (snake 2/3 compiles each, finish=stop 6/6). Tabs 368, journeys 14/14 J13 clean, frozen fresh-copy first-open re-proved. First-load 454,875/455,000. Counts 729/4/0.

## Phase 51 batch 33 (2026-12-21, no ZIP — deadline 2026-12-21 18:00 IST)
Batch-32 seam verified first at bbb6f404 (tabs 368, journeys 14/14, probe 14/14 snake 3/3, frozen fresh first-open, first-load 454,836). A-G: mahaashankh dictation, plain tick-confirm words, surface cross-theme flip, throttle timer-start suppressed, PayPal dispute/vault ask, 122 docs re-based, verification probe 14/14 (snake 3/3 compiles, finish=stop x3). Tabs 368, journeys 14/14 J13 clean, frozen fresh-copy first-open re-proved. First-load 454,818/455,000. Counts 729/4/0.

## Phase 51 batch 32 (2026-12-21, no ZIP — deadline 2026-12-21 18:00 IST)
A-G: shankh dictation, plain tick-confirm words, bg-hover/active cross-theme flip, dispatcher thread-start suppressed, PayPal authorization/sale ask, 122 docs re-based, verification probe; seam fix bbb6f404 (dropped quote, models 500). Seam verified in batch 33. First-load 454,836/455,000. Counts 729/4/0.

## Phase 51 batch 31 (2026-12-21, no ZIP — deadline 2026-12-21 18:00 IST)
A-G: padma dictation, plain blank prompt/confirm words, on-danger cross-theme flip, throttle fn failure suppressed, PayPal execute/agreement ask, 122 docs re-based, verification probe 13/14 (snake 2/3 compiles, finish=stop x3). Tabs 368, journeys 14/14 J13 clean, frozen fresh-copy first-open re-proved. First-load 454,866/455,000. Counts 729/4/0.

## Phase 51 batch 30 (2026-12-21, no ZIP — deadline 2026-12-21 18:00 IST)
A-G: neel dictation, plain blank filename/filter words, info/danger-strong/reasoning cross-theme flip, throttle cancel waits in-flight, PayPal subscription/plan/refund ask, 122 docs re-based, verification probe 13/14 (snake 2/3 compiles, finish=stop x3). Tabs 368, journeys 14/14 J13 clean, frozen fresh-copy first-open re-proved. First-load 454,824/455,000. Counts 729/4/0.

## Phase 51 batch 29 (2026-12-21, no ZIP — deadline 2026-12-21 18:00 IST)
J13 fixed at root: double-cancel pool-terminate Traceback (journeys 13/14 in b28) — aiosqlite 0.22.1 + terminate guard + shielded heartbeat; journeys 14/14. A-G: plain blank words, accent cross-theme flip, dispatcher close re-check, PayPal payout/invoice ask, 122 docs re-based, verification probe 12/14 (snake 0.5b variance, finish=stop x3). Tabs 368, frozen fresh-copy first-open re-proved. First-load 454,756/455,000. Counts 729/4/0.

## Phase 51 batch 28 (2026-12-21, no ZIP — deadline 2026-12-21 18:00 IST)
A-G: kharab dictation, plain blank words, disabled/soft/control cross-theme flip, JS dispatcher close, invoice/subscription/link/WhatsApp/PayPal ask rules, 122 docs re-based, verification probe 14/14. Live 0.5b snake 3/3 stop+compiles, tabs probe exit0, journeys 13/14 (J13 traceback honest), frozen first-open re-proved. First-load 454,686/455,000. Counts 729/4/0.

## Phase 51 batch 27 (2026-12-20/21, no ZIP — deadline 2026-12-21 18:00 IST)
A-G: crore/arab dictation, plain blank words, scrollbar cross-theme flip, throttle cancel on close, payment-link/payout/email ask rules, 122 docs re-based, verification probe. Live 0.5b snake 3/3 stop+compiles, tabs 368, journeys 37/37, frozen first-open re-proved. First-load 454,621/455,000. Counts 729/4/0.

## Phase 51 batch 26 (2026-12-20, no ZIP — deadline 2026-12-21 18:00 IST)
A-G: hazaar/lakh dictation, plain blank words, border/warning cross-theme flip, JS dispatcher race, payout/SMS ask rules, 122 docs re-based, verification probe. Live 0.5b snake 3/3 stop+compiles, tabs 368, journeys 37/37, frozen first-open re-proved. First-load 454,592/455,000. Counts 729/4/0.

## Phase 51 batch 25 (2026-12-20, no ZIP — deadline 2026-12-21 18:00 IST)
Snake length-loop variance: tiny-model anti-loop sampling (repeat 1.18/256, Tune wins), stream repetition detector stops loop early as length finish for Continue, concise code steering, Continue paragraph-break fix. Auth-first reroute: shortcuts inert behind login, popovers init after login. First-load 454,515/455,000. Counts 729/4/0.

## Phase 51 batch 24 (2026-12-20, no ZIP — deadline 2026-12-21 18:00 IST)
Hang-fix regression depth (bounded JS dispatcher, trailing throttles, closing without GUI Invoke, warm stagger), dictation sau/adha, plain blank refusals, danger cross-theme, Vonage ask, 122 links re-verified. Tabs 368, journeys 37, frozen first-open proved; snake 0.5b length-loop variance honest. First-load 454,418/455,000. Counts 729/4/0.

## Phase 51 hang fix (2026-12-20 23:07 IST owner photo, no ZIP — deadline 2026-12-21 18:00 IST)
Sangam.exe white "not responding" root-caused: pywebview evaluate_js waits with no timeout (shell injections now fire-and-forget), resized/moved handler pile-up throttled, closing no longer waits on GUI thread, backend child below-normal priority + capped thread pools, desktop warm-up storm staggered after first paint, startup phase log added. Counts 729/4/0.

## Phase 51 batch 23 final (2026-12-20, ZIP tonight)
Frozen final proof, installer data fix, verification tabs368/journeys37/e2e14, chat/features/design/security depth. Seam first-load 454,413/455,000. Counts 729/4/0.

## Phase 51 batch 22 (2026-12-20, 8 agents all merged, no push/ZIP yet)
Chat speed/features/design/frozen/security/docs/installer/verification depth; J13 session-close root cause fixed. Seam first-load 454,469/455,000. Counts 729/4/0.

## Phase 51 batch 21 (2026-12-20, 8 agents all merged, no push/ZIP yet)
Desktop spec bundling fixed + frozen first-open proved; installer edge depth; verification tabs368/journeys37/e2e14/snake/Thinking/mic; chat/features/design/security/docs depth. Seam first-load 454,845/455,000. Counts 729/4/0.

## Phase 51 batch 20 (2026-12-20, 8 agents, D blocked, no push/ZIP yet)
Windows install+search built (per-user, shortcuts, Apps registration, data preserved, Windows-unproven); chat/features/design/security/docs depth; verification tabs 368 journeys 37/37 e2e 14/14 snake/Thinking/mic. D frozen blocked 5th time. Seam first-load 454,961/455,000. Counts 729/4/0.

## Phase 51 batch 19 (2026-12-20, 8 agents, A/B/C/E/F/H merged, D+G blocked, no push/ZIP yet)
Chat/features/design/security/docs depth; verification tabs 368 PASS, journeys 37/37, snake complete compiles, Thinking real, mic beside Send all widths. D frozen + G Windows installer blocked by execution-risk notice. Seam first-load 454,360/455,000. Counts 729/4/0.

## Phase 51 batch 18 (2026-12-20, 6 agents, A/B/C/E/F merged, D blocked, no push/ZIP yet)
Dictation/chips/Continue/Thinking depth; customer-journey regression + dates/sheet/instant fixes; accent grounds + pre-paint look CLS~0 probe 54/54; security twins + PAT audit; HANDOVER.md + ALL_GIVEN_LINKS.md (122 verified) + docs pointers. D desktop/frozen blocked 3rd time despite approval; spec bundling bypasses found read-only, unfixed. Seam first-load 454,769/455,000, routes 1354, JS 197. Counts 729/4/0. ZIP 23:00-24:00 IST only after proper testing.

## Phase 51 batch 17 (2026-12-20, premium perfect depth, A/B/C/E merged, D blocked again, no push/ZIP yet)
Hindi 21-99/bajkar/ratio dictation + transform chips + Continue statement joins + brand Thinking labels; slash-month/sept dates + instant percent-change/antar/darjan/units + plain states; focus-ring bypasses closed probe 58/58; message/spend/automation/deploy/delete ask twins + credential/scrub parity + PAT converge guard. D desktop/frozen blocked by execution-risk notice despite owner approval 18:46 IST, no frozen proof claimed. Seam clean, first-load 454,603/455,000 B gz, seam tests 29 passed + pin. Counts 729/4/0. ZIP planned 22:00-23:00 IST after fixing + docs/handover + frozen first-open.

## Phase 51 batch 16 (2026-12-20, premium perfect depth, A/B/C/E merged, D blocked, no push/ZIP)
Dictation sade/units/sections/trig/cardinal-dates/bata + chips + Continue bullet/Q-A/code joins + brand Thinking labels; currency-k/INR money + word-day dates + Hinglish chhoot/byaj instant + plain llama state; custom-background focus ring guarded probe 64/64; send/publish/spend/automation/delete ask twins + credential/scrub parity + PAT crew-rerun guard. D desktop/frozen blocked by execution-risk notice pending owner approval, no frozen proof claimed. Seam clean, first-load 454,141/455,000 B gz, seam tests 21 passed isolated. Counts 729/4/0.

## Phase 51 batch 15 (2026-12-20, premium perfect depth, 5 agents A-E, no push/ZIP)
Dictation durations/units/chips/Continue labelled joins + plain Thinking labels; fraction-percent/paune/and-sums/word-paise + instant twins + plain states; tab-picker reachable + focus-ring guard + fold chips probe 75/75; desktop minimized geometry + frozen bundled icon + spec secret bundling + frozen first-open proved (GUI unproven VM); campaign/publish/spend/automation/delete ask twins + credential/scrub parity. Seam clean, first-load 453,544/455,000 B gz, seam tests 61 passed isolated. Counts 729/4/0.

## Phase 51 batch 13D+14 (2026-12-20, premium perfect depth, 5 agents A-E, owner approved, no push/ZIP)
Hindi dictation/chips/Continue joins + plain Thinking labels; compound/sade/decimal-hazaar money + instant twins; fold-width Send clip fixed probe 30/30; desktop restore-failure never Done + only shipped skills bundle + frozen first-open proved (GUI unproven VM); message/publish/spend/backup-delete ask twins + credential/scrub parity. Seam clean, first-load 454,500/455,000 B gz, seam tests 30 passed isolated. Counts 729/4/0.

## Phase 51 batch 13 (2026-12-20, premium perfect depth, A/B/C/E merged, D blocked, no push/ZIP)
Dictation clock/unit/ordinal/trig forms + chips + Continue joins + plain Thinking labels; word numbers/month dates/percent-words/invoice-only across documents-Analyze-sheet + instant twins + plain no-engine states; owner current logo inner mark enlarged, PWA tile + ICO ladder measured solid-ink up, probe 9/9; email/payment ask twins + credential/scrub parity. D desktop/frozen blocked by execution-risk notice pending owner approval, no frozen proof claimed this batch. Seam clean, first-load 454,969/455,000 B gz, seam tests 55 passed isolated. Counts 729/4/0.

## Phase 51 batch 12 (2026-12-20, premium perfect depth, 5 agents A-E, no push/ZIP)
Dictation fractions/ratio/time/Hindi-Greek maths + transform chips + Continue block joins + plain Thinking labels; rupaye/paise/word money + Hindi quiet times + doctor plain; toast/drawer follow real chrome, seam-corrupted CSS restored probe 33/33; desktop rebuild preserves SangamData/.env, browser-open/screen/geometry/LAN-store fixes, frozen first-open proved; email/spend/publish/delete ask twins + credential/scrub/PAT parity. Seam clean, first-load 454,946/455,000 B gz, new tests 33 passed isolated. Counts 729/4/0.

## Phase 51 batch 11 (2026-12-20, premium perfect depth, 5 agents A-E, no push/ZIP)
Dictation fractions/letter-maths/signs/code marks + transform chips + Continue dash/list/fence joins + plain tool steps; sau fractions/rupaye/word amounts/ordinal dates + plain chunked TTS; banners fit shell (composer on-screen), RTL divider follows mouse, chatDirection whole look probe 24/24; taskbar enlarged inner logo measured, frozen stores to SangamData, small-screen min size, embedded-loopback refused; email/spend/social ask twins, credential/scrub/PAT parity, frozen first-open proved. Seam clean, first-load 454,523/455,000 B gz, new tests 27 passed isolated. Counts 729/4/0.

## Phase 51 batch 10 (2026-12-20, premium perfect depth, 5 agents A-E, no push/ZIP)
Dictation code operators/spelled maths + transform chips + Continue joins + Temporary Thinking timer + plain tool steps; Hindi fraction amounts, bank Dr/Cr, month-name dates, plain no-engine states; RTL mirror + placeholder language-lag measured probe 24/24; taskbar icon exact 100-500%, LAN browser-open refused, packaged config/private-key excluded, frozen first-open proved; email/spend/publish/delete twins ask, openssl key blocked, scrub/PAT parity. Seam clean, first-load 454,267/455,000 B gz, new tests 27 passed isolated. Counts 729/4/0.

## Phase 51 batch 9 (2026-12-20, premium perfect depth, 5 agents A-E, no push/ZIP)
Dictation comparisons/decimal/degrees/pairs + transform chips + Continue spacing + Thinking step-time; Hindi money/dates across documents-Analyze-sheet + plain media status + instant twins; customization extremes fit (interface size scales, roomy phone composer, a11y 44px floor) probe 25/25; taskbar exact 175/225/350% icon entries with enlarged detailed mark + live-DPI re-apply + 64-bit HWND; API-spelled email/spend/publish/delete ask rule + frozen first-open verified. Seam first-load 453,034 B gz, tests 26 passed isolated. Counts 729/4/0. Detail: docs/planning/phase51/P51B9-A..E.md and RESUME.md batch 9 entry.

## Phase 51 batch 8 (2026-12-20, premium perfect depth, 5 agents A-E, no push/ZIP)
Thinking duration one form + browser dictation clean + spoken maths/URL + transform chips + Continue abbreviations; Indic documents + sheet Indian-money SUM + plain voice/image status + Hindi instant twins; credential/Windows-destructive/ask-tier security + PAT status session-only + scrub parity + plain 422; measured UI toast below chrome + 320px Send fit + 12px menu floor probe 18/18; taskbar root cause fixed (pywebview smallest-icon upscale -> exact-DPI LoadImage/WM_SETICON, DIB<256), owner icon pick current detailed logo enlarged inner fill 0.95-0.97 at 16-48px, frozen first-open proved. Seam first-load 454,649 B gz, tests 65 passed isolated. Counts 729/4/0. Detail: docs/planning/phase51/P51B8-A..E.md and RESUME.md batch 8 entry.

## Phase 51 batch 7 (2026-12-20, premium perfect depth, 5 agents A-E, no push/ZIP)
Taskbar icon full DPI ladder + bolder small sizes + chalk maskable/touch icons, one brand in desktop window (no written Sangam repeat), Thinking Connected-name + Continue joins + spoken-symbol dictation + user-language chips, real calendar dates + Hindi document scoring + plain feature states, measured premium UI (centred welcome, one heading voice, phone model room, aligned design controls), security credential/deploy/email tiers + PAT cached-only + scrub parity, structure clean, frozen first-open proved. Seam conflict A/E icon resolved keeping A superset; merged tests 61 passed isolated. Counts 729/4/0. Detail: docs/planning/phase51/P51B7-A..E.md and RESUME.md batch 7 entry.

## Phase 51 batch 6 (2026-12-20, features perfect + customization + owner logo/taskbar/design corrections, no push/ZIP)
Chat/thinking/voice Hindi depth, features/Hinglish/scrub parity, whole-look display keys + truthful swatches + cropped filled logo, premium design audit (composer 96px, one sidebar grid, user prose 16px), desktop title-bar mark + no written name in top row + per-size taskbar ICO on chalk tile (16px 1->42 solid px) + plain startup errors + clean tree. Owner logo/taskbar/design-quality faults owned plainly. E errored; seam salvaged its first-load fix (base was 456,309 B gz over the 455,000 budget; merged 453,394). Seam: merges clean, isolated 222 passed/1 skipped, tabs 368 PASS, customer 37/37, frozen Linux build + backend first-open proved. Counts 729/4/0. Detail: docs/planning/phase51/P51B6-A..E.md and RESUME.md batch 6 entry.

## Phase 51 batch 5 (2026-12-20, features perfect + customization, 5 agents A-E, no push/ZIP)
Chat/thinking/voice, features, security, customization whole-look, desktop/structure/frozen depth — 36 defect groups fixed, frozen first-open probe 13/13, seam tests 36 passed + 1 skipped isolated. Counts 729/4/0. Detail: docs/planning/phase51/P51B5-A..E.md and RESUME.md batch 5 entry.

## Phase 51 batch 4 (2026-12-20, features perfect + customization depth, 5 agents A-E, no push/ZIP)
A chat: honest Connecting step (local gateway/test model/Auto), Temporary chat real reasoning+effort+length-cut honesty, Hindi Continue partial-word join, Hinglish explain chips, numbered chips stripped, dictation punctuation hugs word; mic/transparent held. B features: Hindi analyze summary/entities (danda, rupee/lakh), office integrity (control bytes/surrogate/NaN/cell limit), pptx section chunking, document edit headers/notes/inline strings, CSV -5, Hindi lang/filenames kept. C security: bash word-formation ($'..'/brace/assignment/glob), fetch-exec, Windows iwr|iex/regsvr32/rundll32/wmic/sc/netsh/Defender/robocopy tiers, credential-read twins, HTTP mutate ask, scrub parity, PAT registry-audit session-only + package URL import guard, bounded plain 422. D customization: custom fonts in whole look (saved/preset/Current), studio sync derived from LOOK_KEYS, artwork picker sync, focus lands, sliders 40px; probe 10/10 overflow 0. E desktop/structure/frozen: loopback spellings blocked, fresh-lock race, attach cap, controls on-screen clamp, empty env/MASTER_KEY, corrupt icon/logo fallback, splash queue, OS-maximize geometry; structure 3,210 tracked clean; frozen Linux bundle launched fresh SangamData register/login/code-run/restart, snake concise rerun compiles (long-form 0.5b loop honest). Seam merges clean, new tests 43 passed isolated merged. Counts 729/4/0, conference future-only. Honest: Windows GUI/WebView2, live mic Hindi, live providers, phone = owner retest; no perfect/zero-defect claim. Records docs/planning/phase51/P51B4-A..E.md.

## Phase 51 batch 3 (2026-12-20, features-working-perfect depth then customization, 5 agents A-E, no push/ZIP)
A chat: regenerate streams in place (old reply restored on stop/failure), fence-aware incomplete-code check (nested markdown/~~~), Hindi suggestion chips, dictation segment spacing + language normalisation (hindi/en-US), analyze rupees/lakh/Devanagari grouping, honest attached-file Thinking step (real outcome, never fake). B features: Hindi PDF embedded Inter+Noto Devanagari, all pages, plain refusal for unrenderable glyphs; natural document asks no silent loss; xlsx types/width, pptx slide per section, docx breaks, CSV nested JSON. C security: secret-file write approval gate (shared predicate, voice tap-only), $IFS + inline-interpreter root delete + Windows cradle/persistence + curl DELETE tiers, memory scrub parity, PAT skill-import preview session-only. D customization: dead assistantBubble choice removed (transparent law stated), reset complete, whole-look presets honest Current, duplicate-name trim, focus kept, 40px desktop controls; probe 12/12 overflow 0 CLS 0.000. E desktop/structure/frozen: current logo in title bar/splash, bridge guards, loopback-alias browser refusal, dead-backend plain message, master-key lock/atomic/0600, port/geometry/fullscreen/menu depth, frozen stores to SangamData, structure audit clean nothing provably dead; frozen Linux first-open fresh data register/login/chat/code-run/restart probe 12/13+4/4. Seam merges clean, new tests 48 passed isolated merged. Counts 729/4/0, conference future-only. Honest: Windows GUI/WebView2, live mic Hindi, live providers, phone = owner retest; PDF shaping not full OpenType; no perfect/zero-defect claim. Records docs/planning/phase51/P51B3-A..E.md.

## Phase 51 batch 2 (2026-12-20, features-working-perfect depth, 5 agents A-E, no push/ZIP)
A chat: Thinking Thought-for-Xs = time to first visible token (not writing), research step real outcome, Continue grows in place, long-reply streaming coalesce, dictation continuous+pause-restart+plain silence+translation note shown, analyze lakh/crore/Rs/day-first dates, Code Run shadowed names, edit-branch exact+order. B features: 617 GETs 0 server errors fresh user; CSV documents (BOM Hindi, formula guard), damaged-image upload refused, plain describe/secret-key/cron errors. C backend/security: bash quote-splice + Windows destructive tiers, safe mentions allowed, PAT doors session-only, enc:v1 scrub, finish reasons, approval tray cap. D UI: settings switch starts at top (Appearance CLS 0.42->0.000 post-click), Design groups 41 keys complete, saved-theme look complete. E desktop/structure/frozen: merged-row resize/menu/shortcuts/launch-race/splash depth, runtime-data ignores, structure audit clean nothing deleted, frozen Linux first-open fresh data register/login/chat/snake/code-run/restart 7/7. Seam merges clean, new tests 35 passed isolated merged. Counts 729/4/0, conference future-only. Honest: Windows GUI/mic Hindi/live providers/phone = owner retest, regenerate swap, no perfect claim. Records docs/planning/phase51/P51B2-A..E.md.

## Phase 51 (2026-12-20, features-working-perfect first, 6 agents A-F, no push/ZIP)
Owner confirmed desktop+chat working, ordered perfect like Claude/ChatGPT/Muse + Open WebUI + locally-uncensored + 122 projects, premium smooth, no AI slop/not AI-generated-looking, test entirely; Thinking like ChatGPT/Claude (real steps, local+online, never fake); voice dictation Hindi/Hinglish->clean English editable prompt, mic button restored beside Send; clean full structure. A desktop: merged 40px row drag/double-click-max/inactive-dim, geometry clamp to screens, desktop prefs (always-on-top/start-maximized/remember place) + title-bar menu, F11/Ctrl+T/W/Tab/1-9, splash plain states, 34 tests + Chromium probe. B chat: one Thinking headline (Connecting flip gone), live real steps +Xs local/online, Thought-for-Xs settle auto-collapse reopenable; mic always visible 1280/900/390/320, dictation English editable never auto-send; code-block replace/fence, code-ask false positives, analyze currency columns; real qwen2.5:0.5b snake complete compiles, 91 tests. C features: journeys docs/automation/workflow/media/design/voice/telling/night/QR no-model plain; STT translate_to_english service seam (translated/language/note, never invented), plain no-engine copy, md/txt/html docgen, Hindi filename, undo fingerprint scrub fix; 10+22 tests. D UI: 62-screen audit overflow 0, Library card wrap, empty-state actions, saved themes truly restore whole look (bg/scope/tint/code-theme/a11y/widths/wrap/labels, image URL never in theme), Design groups complete; probe 8/8, 60 tests; Appearance CLS ~0.42 recorded. E backend/security/frozen: chat approval bypass closed (run_bash/execute_code/git_commit gated), tool-event secret scrub, shell identity check, frozen tiktoken/onnx + DB folder creation; frozen Linux launch fresh data register/login/chat warm 2.5s, sandbox plain errors; 88+39 tests. F structure: audit 3,178 files zero dup>1KB, removed 3 dead scripts + header.png->webp (1.6MB), .gitignore anchored (tests/test_tools.py was silently ignored), .dockerignore nested user-data exclusion, README layout + scripts/README; 35 tests (2 pre-existing drift routes 1354/1352, JS 197/193). Seam: B+C voice union (transcribe_dictation + english_prompt + both engine kwargs), merged seam tests 105 passed isolated. Counts 729/4/0, conference future-only, flagged decisions untouched. Honest: Windows GUI/mic Hindi/live providers = owner retest, no zero-defect/perfect claim. Records docs/planning/phase51/P51-A..F.md.

## Desktop launch defects fixed + frozen proof (2026-12-20, owner Windows exe: No module named 'backend')
Root cause: spec collect_submodules("backend") ran without mainfiles/ on sys.path and bare except hid failure; uvicorn imported backend.main:app by string, invisible to PyInstaller. Fix: spec inserts mainfiles/+root into sys.path, fails plainly if backend.main not collected (508 modules), shell imports backend.main app directly, plain startup dialog + log instead of traceback, aiosqlite/sqlalchemy-dialect/greenlet hidden imports (string-loaded DB driver found by frozen launch), code-Run sandbox re-invokes exe --sangam-sandbox (was Sangam.exe -I -c argparse death). Icon regenerated from CURRENT in-app logo assets/icon-512.png (old three-node gone); stale SVG favicon.ico deleted, index/OpenSearch/sw point at assets/logo.png, cache sangam-v5; asset audit: no unreferenced non-welcome frontend assets, no duplicate frontend files. Chrome-style merged top row: real #tabStrip moved into title bar, min/max/close right end same 40px row, tabs hidden on welcome/login, geometry measured in Chromium (bar 0-40, tab 4-40, close right edge = viewport, one bar/one strip). FROZEN PROOF (Linux PyInstaller one-folder, 330 MB): --check frozen=True; backend launch welcome/index/logo 200, register 201, login 200; snake ask qwen2.5:0.5b via /api/chat/stream complete (finish stop, fence closed, 92-line code compiles, 69s); code-run pygame/broken plain errors, good code ok output 5. GUI window itself unproven in Linux VM (no GTK/QT webview backend; plain error shown) — Windows WebView2 window is owner's re-run proof, not claimed. Tabs verifier timed out at 110s/94 PASS in this run, not claimed. Shell tests pass isolated. ZIP rebuilt. No push.


## Desktop build defect fix (2026-12-20, no push)
Owner re-ran with log: exact error = PyInstaller ValueError converting icon 'mainfiles/frontend/favicon.ico' with Pillow — that file is SVG markup with an .ico name (browsers sniff it; Pillow cannot). Fix: real multi-size Windows icon desktop/Sangam.ico (16/24/32/48/64/128/256 PNG entries, same three-node mark), spec uses it + validates ICO header plainly at start + bundles it for the window, shell.py window icon uses Sangam.ico (never favicon). Web favicon unchanged. Test pins ICO magic/sizes/PNG entries + spec/shell paths (25 shell tests passed isolated). ZIP rebuilt. Windows build proof still owner's re-run. No push.
Owner Windows build left dist empty and the build window closed before the error could be read. build-desktop.bat/.ps1 are now double-click friendly: window pauses on success and failure with a plain final status, full log teed to desktop-build.log, plain preflight (Python 3.11/3.12, ~4 GB free, dist Sangam.exe not running), partial dist leftovers removed, and dist\Sangam\Sangam.exe verified fresh after packaging. Sangam.spec: plain early failure on missing bundled folders, collected data files deduped, playwright driver excluded (its Chromium is not bundled), stage markers in the log. Shell tests 24 passed; ZIP rebuilt. Windows build proof still owner's re-run; desktop-build.log is the evidence if it fails.

## After-round-50 sequence (2026-12-20, docs + cleanup + desktop + ZIP, no push)
Docs: README rewritten concise/current + docs/README.md index, honest 4 Partials/wake-not-shipped/no perfect claim. Cleanup: removed 10 byte-identical duplicate font weights (340 KB, unreferenced) + docs/interface.png (136 KB, history-only refs); .gitignore fixed (.venv-linux/.venv-*/.env.* except example/*.log.*/*.db-shm/wal/htmlcov, stray test-results: typo removed), .dockerignore excludes venv/test-results/tests/docs-planning/integration-program/dist/build. History records (docs/planning 586 files, integration-program) kept in place — 127 tests reference them; user data preserved untouched; regenerable caches/venv/node_modules excluded from ZIP not deleted from dev machine. Desktop: desktop/ PyInstaller+pywebview shell, frameless minimal title bar minimize/maximize/close, browser must not open, splash, theme-aware bar, SangamData next to exe; 24 shell tests pass, backend boot via shell path proven, GUI window unproven in Linux VM (Xvfb attempt hung, honest); Windows .exe NOT faked — one line on Windows: desktop\build-desktop.bat -> dist\Sangam\Sangam.exe. README pins re-based (45 passed incl desktop+fix20/21+shape); pre-existing docs drift remains honest: live routes 1354 vs table pin 1352 + IA frontend_js 197 vs 193. Counts 729/4/0. Next: Phase 51+ features-first then customization, after owner retest/ZIP delivery. Push only on his word.

## Fix-and-perfect round 50 (2026-12-20, LAST fix round, phases stopped, no push/ZIP yet, no new features)
27 defect groups, 5 parallel agents: A chat/customization 7 (phone More sub-popovers no longer cut inside 360px panel — panel grows upward, Tune rows wrap, orphans full width; coarse 44px floors menus/chips/selects/radio labels; task list single checkbox marker hanging indent; Thinking quiet plain text on transparent background, no purple box; kbd quiet key cap; long code language ellipsises one slim header; forced-colors Continue/Send border; composer 788x100/374x102 held, transparent rgba(0,0,0,0), overflow 0), B backend 8 (analyze/Hinglish vishleshan/yog/akshar twins lookalikes kept, length nibandh/chart/saransh detectors short guards kept, finish/continuation spellings + sequence-restart join JS aligned, Code Run pure stdlib imports + submodule drift escapes refused, scrub vin/mac/pran/abha/tin/voice parity, voice tap-only + PAT session-only doors, bash credential blocks, StrictBool 422s), C screens 4 (email toolbar wrap <1024 Compose not squeezed, Design text-spacing wrap @320, calendar today not colour-only aria-current + forced-colors outline, RTL arrows follow eye; overflow 0 all 30 tools/modes), D speed 7 (notebook graph light haul 4.5MB->318KB peak identical, eval detail 2.5MB->483KB, hunt list 2,051,205->8,605 B detail whole, pollers ETag/304 devices/ollama-pull/background-status, hash lists light, notebook summary-head N+1 batched, first-load dead trim), E customer E2E 1 (journeys 12/14 final real qwen2.5:0.5b, 2 fails 0.5b variance passed run 2 honest; draft in saved chat now reopens on reload — never lose typed prompt; transparent output measured, customization preset persists, no-model honest). Seam: merges clean; first-load merged 455,923 over budget -> seam shortened longest CSS comments -> 453,082 B gz (budget 455,000 unchanged, headroom 1,918, pins re-based); delta fix50+neighbours 37 passed merged isolated; Tabs PASS exit 0 (368 PASS, zero uncaught errors); smoke not re-run, not claimed. Suite 11,542 passed-equivalent/0 genuine/112 skipped of 11,679 (round49 11,516 + 26 new; no full rerun). Counts 729/4/0. Records docs/planning/fix50/. Rounds1-40 pushed 70536aa5, rounds41-50 local, push only on his word. SEQUENCE NEXT: docs/README + file/folder structure cleanup (remove useless safely, preserve data/records) -> FULL ZIP with .exe desktop app (custom minimal title bar minimize/maximize/close, browser must not open; Linux honesty) -> Phase 51+ features-first then customization. 4 Partials, wake word not shipped, 1B code 1B-class, composer two-row. No zero-defect claim; his retest is proof. READY FOR CLEANUP.

## Fix-and-perfect round 49 (2026-12-20, phases stopped, no push/ZIP, no new features)
32 defect groups, 5 parallel agents: A chat/customization 6 (Design-your-Sangam lanes stack 641-1200px Mode 382x231->135, landscape welcome starters clear of composer, 3 attachment chips phone composer 347->266px, long follow-up chip capped peek, preset gallery rhythm, accent/tab-bar equal grids; composer 788x100/374x102 held, transparent output held, overflow 0), B backend 8 (analyze/Hinglish batao/nikalo twins, length step-by-step/story/teach detectors short-ask cap kept, finish/usage/continuation spellings, Code Run explanation/validator agree + missing builtins, suggestion twins kept, scrub parity epf/gst/din/voter/registration/chassis/device/ip, voice tap-only + PAT voice/motion engines session-only + bash credential-upload/openssl blocks, StrictBool 422s), C screens 7 (calendar day overlap @320 fixed, connection-check buttons wrap, Design Comfortable segments not truncated, plain Studio/provider/podcast words, password maker hidden by default Show/Hide, subtitle disabled reason visible, label-in-name pickers/selects; overflow 0), D speed 6 (secret-ciphertext lists boolean in SQL, eval-dataset source_json 2,015,804->14,604 B, habit check-ins 23MB/8.6s->277KB/0.7s SQL aggregates identical answers, memory-note head read 20MB->chunked off-loop, debate poll ETag/304, first-load dead trim), E customer E2E 5 (journeys 10/10 real qwen2.5:0.5b; first send while model catalogue loads waits instead of refused + silent-cancel identity fix, instant count/currency/scale forms honest live-rate, upload no-extension plain, 422 field message plain, auto-title delete race 500->404). Seam: instant_commands.js B+E union; first-load merged 456,010 over budget -> seam shortened longest CSS comments -> 454,056 B gz (budget 455,000 unchanged, headroom 944, pins re-based); tabs verifier follows plain Studio label; delta fix49+fix43+fix21 45 passed merged isolated; Tabs PASS exit 0 (368 PASS, zero uncaught errors); smoke not re-run, not claimed. Suite 11,516 passed-equivalent/0 genuine/112 skipped of 11,653 (round48 11,482 + 34 new; no full rerun). Counts 729/4/0. Records docs/planning/fix49/. Rounds1-40 pushed 70536aa5, rounds41-49 local, push/ZIP only on his word. SEQUENCE: fixing till round 50 -> docs/README + structure cleanup -> FULL ZIP with .exe desktop app (custom minimal title bar minimize/maximize/close, browser must not open; Linux honesty) -> Phase 51+ features-first then customization. 4 Partials, wake word not shipped, 1B code 1B-class, composer two-row. No zero-defect claim; his retest is proof.

## Fix-and-perfect round 48 (2026-12-20, phases stopped, no push/ZIP, no new features)
23 defect groups, 5 parallel agents: A chat/customization 4 (Design-your-Sangam grid lanes one control/row sliders 129->224px, 320px model name 31->55px, phone More menu icons/chevrons restored, phone user bubble 88% lane; composer 788x100/374x102 held, transparent rgba(0,0,0,0)), B backend 10 (analyze/Hinglish instant twins nikalo/chhoot/pahada forms, length detectors exam/MCQ/project/teach + short-ask cap kept, finish-reason/usage spellings, continuation dedupe JS aligned, Code Run more stdlib, Hinglish suggestion chips, scrub parity license/upi/iris/tan/uan/esic/pf/blood-group, voice tap-only + PAT session-only, bash credential-exfil blocks, StrictBool 422s), C screens 2 (squeezed fields wrap usable — provider key 38-70px->242px@320 all 9, theme-name/extensions-search/image-selects/DevQA; agent/email forms take focus in viewport; overflow 0 all modes, 926 sub-tab rows audited), D speed 6 (dead-CSS trim, trigger list 2.54MB->38KB light + detail whole, integration list secret ciphertext never leaves SQLite, studio poll ETag/304, devices render fingerprint focus kept, voice approvals bounded 512), E customer E2E 1 (journeys 26/27 real qwen2.5:0.5b incl K25 customization preset persists, K27 reload-restore; K14 fail was probe gate on slow-model banner, gate fixed not re-run live honest; instant 429 plain wait wording draft kept Retry-After exposed). Seam: merges clean; first-load merged was 456,259 over budget -> seam trim dead/overridden CSS + lazy-surface CSS to surfaces.css -> 454,449 B gz (budget 455,000 unchanged, headroom 551, pins re-based); delta fix48 29 passed merged isolated; Tabs PASS exit 0 (368 PASS, zero uncaught errors); smoke not re-run, not claimed. Suite 11,482 passed-equivalent/0 genuine/112 skipped of 11,619 (round47 11,453 + 29 new; no full rerun). Counts 729/4/0. Records docs/planning/fix48/. Rounds1-40 pushed 70536aa5, rounds41-48 local, push/ZIP only on his word. SEQUENCE: fixing till round 50 -> docs/README + structure cleanup -> FULL ZIP with .exe desktop app (custom minimal title bar minimize/maximize/close, browser must not open; Linux honesty) -> Phase 51+ features-first then customization. 4 Partials, wake word not shipped, 1B code 1B-class, composer two-row, Continue-button UI click unexercised. No zero-defect claim; his retest is proof.

## Fix-and-perfect round 47 (2026-12-19/20, phases stopped, no push/ZIP, no new features)
25 defect groups, 5 parallel agents: A chat/customization 3 (segmented oval blob phone Design groups fixed, phone model name 72->87px, raw-markdown chat titles plain; composer 788x100/374x102 held, transparent rgba(0,0,0,0)), B backend 9 (analyze/Hinglish instant twins, length detectors, finish/usage, continuation dedupe, Code Run stdlib, suggestions, scrub parity pan/upi/health, bash+StrictBool), C screens 5 (stray comment killed disabled rule, forced-colors primary boundary, RTL start, named Add+disabled reasons, honest empty selects; overflow 0 all modes), D speed 6 (first-load dead CSS, monitor poll 12->1 catalogue rounds, goal-artifact list 1.09MB->34KB, gateway alias 10->1 rounds, delegated-runs fingerprint, sidebar DOM fingerprint), E customer E2E 2 (journeys 23/24 real qwen2.5:0.5b; K18 chip + K02 draft + K14 Thinking all proved; tiny-model code-ask context_length fresh-chat fix, instant forms). Seam: merges clean; first-load merged measured 454,889 B gz (budget 455,000 unchanged, headroom 111 honest thin, A/C eager offset D trim, pins re-based); tabs verifier follows plain Changed-file + transparent preview wording; delta fix47+neighbours 43 passed merged isolated; Tabs PASS exit 0 (368 PASS); smoke not re-run, not claimed. Suite 11,453 passed-equivalent/0 genuine/112 skipped of 11,590 (round46 11,421 + 32 new; no full rerun). Counts 729/4/0. Records docs/planning/fix47/. Rounds1-40 pushed 70536aa5, rounds41-47 local, push/ZIP only on his word. SEQUENCE: fixing till round 50 -> docs/README + structure cleanup -> FULL ZIP with .exe desktop app (custom minimal title bar minimize/maximize/close, browser must not open; Linux honesty) -> Phase 51+ features-first then customization. 4 Partials, wake word not shipped, 1B code 1B-class, composer two-row. No zero-defect claim; his retest is proof.

## Fix-and-perfect round 46 (2026-12-19, phases stopped, no push/ZIP, no new features)
61 defect/adaptation groups, 12 parallel agents: A K18 root-caused+fixed 3 (probe API login superseded UI session single-session design, chat mislabelled 401 as network_error; status-true errors session_expired plain sign-in guidance, http 401 parity, probe session reuse), B backend 8 (analyze/instant twins, length detectors, finish reasons, continuation partial-word, Code Run stdlib, scrub/voice/PAT/bash, StrictBool), C screens 3 (disabled fields look disabled, Caps->plain limits, phone action rows uniform), D speed 5 (first-load dead trim, approval poll fingerprints, streamed pages, light notebook, bounded registries), E E2E 7 (journeys 19/22 real qwen2.5:0.5b, transparent rgba(0,0,0,0), K22 long-ask API pass, instant gst/simplify/sdt/rectangle/bill/bmi/hinglish; K02 draft + K14 Thinking honest fails), F-K reference toolkits verified live mechanism-only calm adaptations credited A131-A136 (Design Skills 08/07, 11 UI libraries, design apps, Craftwork Part2, agentic dev tools; animated backgrounds/glow/slop rejected, paid/copyleft record-only, no branding/React), L full customization within identity NO REDESIGN 7 (Design your Sangam one place, reset ~50 keys truly, saved themes capture look, OLED save fixed, calm presets, Leaf/Plum/Clay AA accents, honest transparent preview). Seam unions surfaces/instant/notices/register renumber A131-A136, first-load merged measured 453,823 B gz (budget 455,000 unchanged), delta fix46 83 passed merged isolated, Tabs PASS exit 0 (368 PASS), smoke not re-run not claimed. Suite 11,421 passed-equivalent/0 genuine/112 skipped of 11,558 (round45 11,348 + 73 new; no full rerun). Counts 729/4/0. Records docs/planning/fix46/. Rounds1-40 pushed 70536aa5, rounds41-46 local, push/ZIP only on his word. SEQUENCE (owner 23:26-23:31 IST): deep testing/fixing till FIX ROUND 50 first; THEN update phases from Phase 50 stop with new requirements and implement Phase 51+ — engineer decision: Phase 51+ features-working-perfect FIRST, then full customization. Plan docs/planning/PHASE51-PLAN.md. 4 Partials, wake word not shipped, K18 chip click live re-run + owner retest still proof, 1B code quality 1B-class, composer two-row desktop. No zero-defect/perfect claim.

## Fix-and-perfect round 45 (2026-12-19, phases stopped, no push/ZIP, no new features)
30 defect groups, 5 parallel agents non-stop refine: A chat/output 7 (model named once not per reply, touch actions visible, slow plain reply no forever Done line, code header Copy/Run/More quiet Expand in More, table icon actions, composer one deliberate order Format->More->mic->Send, no chips unfinished code; 788x100/374x102 held), B backend/features 8 (analyze/instant twins Hinglish, length detectors Hinglish long-form, finish-reason spellings, continuation partial-line dedupe, Code Run ordinary Python super/decorators/dunders escapes refused, scrub parity, voice tap-only + PAT engine status session-only, bash env-dump/upload block + StrictBool gates), C screens 4 (invalid-field persistent plain error notes aria-describedby/errormessage, label-aware field semantics, poster keyboard scroll region, empty-pick controls disabled with reason; overflow 0), D speed 5 (detail-poll light-fingerprint 304s, /models cached body, skill-proposal light list 1.46MB->24KB, shortcuts memo, first-load dead trim), E customer E2E 6 (journeys 20/21 real qwen2.5:0.5b, transparent output rgba(0,0,0,0) measured, K18 chip drop traced pre-provider honest fail; instant percentage/profit/emi/attendance/age/bmi/salary/dice forms). Seam: first-load pin conflict A/D resolved merged measured 454,874 B gz (budget 455,000 unchanged, headroom 126 honest thin; A/C eager growth offset D trim, D test re-pinned to merged truth); delta fix45+fix21 40 passed merged isolated; Tabs PASS exit 0 (368 PASS); smoke not re-run, not claimed. Suite 11,348 passed-equivalent/0 genuine/112 skipped of 11,485 (round44 11,315 + 33 new; no full rerun). Counts 729/4/0. Records docs/planning/fix45/. Rounds1-40 pushed 70536aa5, rounds41-45 local, push/ZIP only on his word. 4 Partials, wake word not shipped, K18 long-ask pre-provider drop open, 1B code quality still 1B-class, composer two-row desktop. No zero-defect/perfect claim; his retest is proof.

## Fix-and-perfect round 44 (2026-12-19, phases stopped, no push/ZIP, no new features)
31 defect groups, 5 parallel agents non-stop refine: A chat/output 6 (phone message More overlay not in-flow 44->642px growth fixed, code More flips above composer, quiet icon actions default, incomplete code gets Continue, no chips for unfinished code, Thinking Writing line leaves at write start + elapsed 2m 5s; 788x100/374x102 held), B backend/features 8 (analyze arithmetic Q-labels/scientific/years/comma-list + CSV delimiter sniff, instant twins todo/split/interest, length detectors + finish-reason spellings + continuation dedupe frontend aligned, Code Run match/class/stdlib escapes refused, scrub parity, voice tap-only, PAT search session-only, bash env-dump block + wrong-shape 422s), C screens 5 (visible required cues 11 fields, plain .btn 40/44 tablet floor, vague verbs named, image ops plain words, disabled reasons; overflow 0 all modes), D speed 6 (first-load dead trim, background-turns preview 1,013,261->24,661 B, data-analysis SQL status, workflow history off event loop, diary/knowledge light, bounded registries), E customer E2E 6 (journeys 20/21 real qwen2.5:0.5b, transparent output measured rgba(0,0,0,0), K18 chip unproven under contention honest; analyze comma-list/stats, marks/money/cgpa/attendance/geometry/speed instant, reminder after/in due kept). Seam: instant_commands B+E union (todo list/app lookalike guard kept in both handlers), tabs verifier follows plain Search/Describe labels, first-load merged 454,293 B gz (budget 455,000 unchanged); delta fix44+neighbours 67 passed merged isolated (docs-drift 3 pre-existing stale pins untouched: routes/JS/RESUME-head); Tabs PASS exit 0 (368 PASS); smoke not re-run, not claimed. Suite 11,315 passed-equivalent/0 genuine/112 skipped of 11,452 (round43 11,281 + 34 new; no full rerun). Counts 729/4/0. Records docs/planning/fix44/. Rounds1-40 pushed 70536aa5, rounds41-44 local, push/ZIP only on his word. 4 Partials, wake word not shipped, 1B code quality still 1B-class, composer two-row desktop. No zero-defect/perfect claim; his retest is proof.

## Fix-and-perfect round 43 (2026-12-19, phases stopped, no push/ZIP, no new features)
28 defect groups, 5 parallel agents non-stop refine: A chat/output 5 (one user bubble avatar/meta defaults off, phone composer one row 374x134->374x102 Format 44px icon desktop 788x100 held, Open-code-in-Documents silently dead since FIX41 fixed + table slim header, length-limit spellings normalised never silent, suggestion chips relevant or none), B backend/features 6 (polite-prefix + timer-task + analyze natural spellings topic/label/currency/out-of instant, reminder forms, continuation fence + SSE/NVIDIA framing, scrub parity all scrubbers, voice tap-only + PAT websearch/providers/engines session-only, bash tiers), C screens 6 (code fields spellcheck off, disabled reasons, starter-JSON keyboard region, plain words, transparent previews, settings URL/JSON semantics; overflow 0), D speed 7 (first-load was over budget at HEAD -> lazy confirm/artwork/i18n/features catalogue + dead code, goals 1.02MB->45KB, notifications 304 fingerprint, workflow diff memo, text_direction exact exit, bounded jobs, quick-notes DOM), E customer E2E 4 (journeys 20/21 real qwen2.5:0.5b, K18 chip click unproven under contention draft kept+Retry honest; analyze/extreme/compare/split/interest instant forms). Seam: style.css A+C union, instant_commands E regex + B parser/out-of union (sales topic kept), first-load merged 454,606 B gz (budget 455,000 unchanged), async tab-picker focus-steal guard (tabs verifier caught it); delta fix43+p12 41 passed merged isolated; Tabs PASS exit 0 (368 PASS); smoke not re-run, not claimed. Suite 11,281 passed-equivalent/0 genuine/112 skipped of 11,418 (round42 11,245 + 36; no full rerun). Counts 729/4/0. Records docs/planning/fix43/. Rounds1-40 pushed 70536aa5, rounds41-43 local, push/ZIP only on his word. 4 Partials, wake word not shipped, 1B code quality still 1B-class, composer two-row desktop. No zero-defect/perfect claim; his retest is proof.

## Fix-and-perfect round 42 (2026-12-19, phases stopped, no push/ZIP, no new features)
28 defect groups, 5 parallel agents non-stop refine per owner round-40 test: A chat/output 6 (boxes inside transparent reply plain — blockquote/tool/citation/clarify/length/table, code language header, settled Done leaves plain replies, meta/actions one quiet row, generic suggestion chips gone, quiet composer/welcome; 788x100/374x134 held), B length/code/analyze/features 5 (shared code/long-form detector plain phrasings + Analyze/Research long-form, Continue join screen=saved, Code Run ordinary Python class/__main__/stdlib with escapes refused plain, numeric Analyze deterministic instant, image no-engine plain), C backend 6 (PAT chunked-TTS/media-jobs spend+credential-harvest doors session-only, scrub credentials/hash/value/identity/pem parity, wrong-shape 422s, voice tap-only+Hinglish decisions, telling quiet spellings+atomic repeat, undo night claim race), D screens 6 (section-strip snap vs active reveal, switch-row dead class, danger deletes plain, empty strips, placement, plain webhook/latency), E speed/E2E 5 (light lists prompts 5.52MB->36KB, drafts 1.02MB->13KB, transcripts 1.01MB->21KB, observations 1.04MB->14KB, workflow runs 4.08MB->243KB, detail whole; journeys J01-J21, J18 chip click unproven — ollama down/restart, honest). Seam: merges clean; tabs verifier follows runs ?limit, 3-action row, transparent citation contrast; delta fix42 30 passed merged isolated; Tabs PASS exit 0 (368 PASS); smoke not re-run, not claimed. Suite 11,245 passed-equivalent/0 genuine/112 skipped of 11,382 (round41 11,215 + 30; no full rerun). Counts 729/4/0. Records docs/planning/fix42/. Rounds1-40 pushed 70536aa5, rounds41-42 local, push/ZIP only on his word. 4 Partials, wake word not shipped, 1B code quality still 1B-class, composer two-row. No zero-defect/perfect claim; his retest is proof.

## Fix-and-perfect round 41 (2026-12-19, phases stopped, no push/ZIP, no new features)
Owner round-40 laptop retest 18:34-18:37 IST drove this round: chat+research working, replies stopped at length limit (snake code incomplete), suggestions confusing, analyze/features not working, code not proper, output must be transparent no white/black box. 29 defect groups, 6 parallel agents: A chat UI 5 (transparent assistant reply no card, single user bubble sized to content root cause bubble-pref row paint deleted, code toolbar 8->Copy/Run/Expand/More menu, top links -> Chat tools menu, chips plain/relevant or hidden, length notice + obvious Continue; 788x100/374x134 held, contrast 13.8-17.1:1), B small-model code 4 (tiny 512 cap -> code asks 2048, coherent Continue inside fence, local auto-continue max2, plain incomplete/Run errors), C backend 6 (PAT evaluate/render/status doors, scrub session/hash/device/vehicle labels, media stat cap, light lists), D screens 6 (transparent non-chat output, slide thumb button, sidebar F2, aria-busy settle, artwork twins, Shift+F10), E customer E2E 2 (journeys 20/20 real qwen2.5:0.5b incl every mode analyze/research, code valid+broken, chip click, length truncated flag, no-model analyze; instant labelled asks, JSON chips dropped), F feature audit 5 (tiny cap, confusing chips rewritten, Analyze visible shape, complete-code guidance, python3/input/pygame plain Run; matrix in FIX41-F.md). Seam unions: A notice+B honesty (no duplicate Continue chip), chips A strict+F code steps/E plain-sendable, B code budget kept. Delta fix41 41 new tests, merged seam run 50 passed isolated (fix41+p7-13); Tabs PASS exit 0; smoke not re-run, not claimed. Suite 11,215 passed-equivalent/0 genuine/112 skipped of 11,352 (round40 11,174 + 41; no full rerun). Counts 729/4/0. Records docs/planning/fix41/. Rounds1-40 pushed 70536aa5, round41 local, push/ZIP only on his word. 4 Partials, wake word not shipped, 1B code quality still 1B-class, composer two-row. No zero-defect/perfect claim; his retest is proof.

## Fix-and-perfect round 40 (2026-12-19, phases stopped, no push/ZIP, no new features)
23 defect groups, 5 parallel agents extra verify hour before owner test ~17:40 IST: chat/composer 4 (menu hover moves highlight, disabled hints never active, plain-key ghost/format, code-fence toggle; 788x100/374x134 held), backend/Jarvis 6 (scrub *_number parity, voice tap-only compounds + spoken EN/Hindi decisions, instant o-clock/compact/h-clock, SSE terminal-payload ends stream, bash credential-store/secret-fetch block, telling quiet-time spellings), screens/a11y 6 (diagram preview region, required marks on disabled, sheet rename F2 + focus return, slide/divider reasons + Enter reset, email autocomplete), speed/memory/security 6 (PAT multi-model/engine spend doors session-only, eval 1.73MB->22KB + quality-measurement 23.8MB->14KB + activity light lists, scrub platform keys, streamed media persist), customer E2E 1 (journeys 15/15 real qwen2.5:0.5b, inverse/labelled instant asks discount/profit/attendance/weekday/CGPA no-model). Seam: scrub union B+D; first-load 450,519 B gz merged (budget 455,000, +157); delta fix40 29 passed merged isolated; Tabs PASS exit 0 (368 PASS); smoke not re-run (round34 point, not claimed). Suite 11,174 passed-equivalent/0 genuine/112 skipped of 11,311 (round39 11,145 + 29; no full rerun). Counts 729/4/0. Records docs/planning/fix40/. Owner tests after this hour, push only on his word (rounds1-8 pushed 1f7dbebf, rounds9-40 local, no ZIP). 4 Partials, wake word not shipped, cold local reply seconds-scale, composer two-row. No zero-defect claim.

## Fix-and-perfect round 39 (2026-12-19, phases stopped, no push/ZIP, no new features)
22 defect groups, 5 parallel agents extra verify hour before owner test: chat/composer 3 (slash/@/emoji menus no longer eat Shift+Enter/Shift+Tab/Ctrl+Enter, Table keeps selected words + no blank first line, list/number prefixes skip blank lines; 788x100/374x134 held), backend/Jarvis 6 (scrub *_no identity/financial + cvv_code/biometric parity, voice tap-only compounds + spoken EN/Hindi decisions, instant o'clock/daypart/fraction-hour, SSE terminal-no-data/ping-ts/DONE., bash credential-read + delete-default-branch block, telling p.m./22h30/compact quiet times), screens/a11y 6 (duplicate accessible names suffixed 1-of-2, Advance label-in-name, disabled reasons, aria-controls wiring, plain copy, chat media CLS reserve), speed/memory/security 6 (PAT multi-model spend doors session-only, task 2.07MB->61KB/notebook 2.01MB->214KB/project 428KB->19KB light lists, scrub provider keys, motion persist streamed peak 33.6MB->142KB), customer E2E 1 (journeys 15/15 real qwen2.5:0.5b, instant marks%/date-offset/ratio/salary/fuel/time-diff). Seam: scrub union B+D; tabs verifier follows plain Source-link + Advance label-in-name; first-load 450,362 B gz merged (budget 455,000, +396); delta fix39 25 passed merged isolated; Tabs PASS exit 0 (368 PASS); smoke not re-run (round34 point, not claimed). Suite 11,145 passed-equivalent/0 genuine/112 skipped of 11,282 (round38 11,120 + 25; no full rerun). Counts 729/4/0. Records docs/planning/fix39/. Owner tests after this hour, push only on his word (rounds1-8 pushed 1f7dbebf, rounds9-39 local, no ZIP). 4 Partials, wake word not shipped, cold local reply seconds-scale, composer two-row. No zero-defect claim.

## Fix-and-perfect round 38 (2026-12-19, phases stopped, no push/ZIP, no new features)
22 defect groups, 5 parallel agents final verify before owner test: chat/composer 3 (Ctrl+I bold parity, link toggle unwrap, message More outside-press; 788x100/374x134 held), backend/Jarvis 6 (scrub parity biometric/identity/*_value, voice tap-only/spoken, instant quarter-hour/decimal/word-clock, SSE done/keep-alive, scrub fast path 880KB 10-22s->1.2s, telling quiet spellings), screens/a11y 4 (template preview scroll trap, switch 40x24 AA, aria-label generics role img/group, scrollable pre regions), speed/memory/security 6 (PAT eval/benchmark/batch/data-analysis doors, engineering list 16.13MB->931KB, briefing 1.01MB->17KB, file_write dedupe peak 32MB->0.14MB, proposals 5.39MB->27KB, scrub shapes), customer E2E 3 (journeys 17/17 real qwen2.5:0.5b, instant GST/EMI/profit/variance/age, word-count of, date crash timedelta shadow). Seam: scrub union B+D; first-load 449,966 B gz (budget 455,000, +215); delta fix38 59 passed merged isolated; Tabs PASS exit 0 (368 PASS); smoke not re-run (round34 point, not claimed). Suite 11,120 passed-equivalent/0 genuine/112 skipped of 11,257 (round37 11,061 + 59; no full rerun). Counts 729/4/0. Records docs/planning/fix38/. Owner tests ~17:00-17:30 IST, push only on his word (rounds1-8 pushed 1f7dbebf, rounds9-38 local, no ZIP). 4 Partials, wake word not shipped, cold local reply seconds-scale, composer two-row. No zero-defect claim.

## Fix-and-perfect round 37 (2026-12-19, phases stopped, no push/ZIP, no new features)
24 defect groups, 5 parallel agents verify-till-owner-test (C/E resumed after restart drain, no work lost): chat/composer 3 (stale slash/trigger menu draft corruption, trigger Home/End/page keys, Sources picker keyboard; 788x100/374x134 held), backend/Jarvis 6 (scrub parity + FIX36 maiden_name regression repaired, voice tap-only/spoken, instant bare-weekday/1h30, SSE DONE/ping, approval/undo DAG memoise + bounded preview scrub 6.7s->0.03s, telling 7:5), screens/a11y 8 (long-content spill, coarse btn width, confirm focus restore, invisible Reset stops, disabled contrast ~4.8-6:1, toast single announce, title-only info, duplicate Add task), speed/memory/security 6 (PAT debate/re-embed doors, prompt versions 10.0MB->16KB, data-analysis 4.54MB->28KB, security findings 2.23MB->20KB, notebook transforms 2.01MB->12KB + cap, scrub shapes), customer E2E 1 (journeys 17/17 real qwen2.5:0.5b, instant median/mode/interest/sort/fraction/date). Seam: scrub union B+D; tabs verifier follows toast roles; first-load 449,751 B gz (budget 455,000, +930); delta fix37 46 passed merged isolated; Tabs PASS exit 0 (368 PASS); smoke not re-run (round34 point, not claimed). Suite 11,061 passed-equivalent/0 genuine/112 skipped of 11,198 (round36 11,015 + 46; no full rerun). Counts 729/4/0. Records docs/planning/fix37/. Owner tests ~17:00-17:30 IST, push only on his word (rounds1-8 pushed 1f7dbebf, rounds9-37 local, no ZIP). 4 Partials, wake word not shipped, cold local reply seconds-scale, composer two-row. No zero-defect claim.

## Fix-and-perfect round 36 (2026-12-19, phases stopped, no push/ZIP, no new features)
20 defect groups, 5 parallel agents verify-till-owner-test: chat/composer 3 (Ctrl+Z undo preserved across emoji/format/slash/quote edits, version pager/restore focus, branch focus; 788x100/374x134 held), backend/Jarvis 6 (scrub parity ssh/provider/identity/JWT, voice tap-only + spoken forms, instant clock-before-day/compound spans/vague refused, SSE [done]/ping frames, approval preview node budget, telling quiet normalise), screens/a11y 4 (More aria-current, coarse target width 40->44, full-row disclosures, plain catalogue copy), speed/memory/security 6 (PAT HF/backup-verify/skills/code-map doors + refresh/warm shape guards, agent list 1.05MB->47KB, automation history 1.26MB->109KB, workflow history 3.07MB->1.06MB, packed-refs peak 35MB->23KB, scrub shapes), customer E2E 1 (journeys 17/17 real qwen2.5:0.5b, instant factors/volume/hypotenuse/speed/price). Seam: scrub union B+D; first-load 448,821 B gz (budget 455,000, +938); delta fix36 54 passed merged isolated; Tabs PASS exit 0 (368 PASS); smoke not re-run (round34 point, not claimed). Suite 11,015 passed-equivalent/0 genuine/112 skipped of 11,152 (round35 10,961 + 54; no full rerun). Counts 729/4/0. Records docs/planning/fix36/. Owner tests ~17:00-17:30 IST, push only on his word (rounds1-8 pushed 1f7dbebf, rounds9-36 local, no ZIP). 4 Partials, wake word not shipped, cold local reply seconds-scale, composer two-row. No zero-defect claim.

## Fix-and-perfect round 35 (2026-12-19, phases stopped, no push/ZIP, no new features)
22 defect groups, 5 parallel agents verify-till-owner-test: chat/composer 4 (typing during send-start no longer glues onto prompt, Retry/Edit-Save focus, queue strip capped scroll, Queue button honest with chip; 788x100/374x134 held), backend/Jarvis 6 (scrub parity reset/identity/DB-URL/session-cookie, voice tap-only compounds + spoken forms, instant recurrence/compound-span/24h, SSE capitalised Data/[DONE], cyclic payload depth cap + approval flood, telling quiet/DST), screens/a11y 5 (phone provider chips 21px->32+44 halo, model-name titles at 320, model search 44px, plain copy; Format pill halo verified 44), speed/memory/security 6 (PAT quota/seed/consolidate/reindex/fetch-retry session-only, workflow list 1.10MB->17KB, automation 1.59MB->34KB, pack cap peak 67.3->2.0MB off-loop, streamed hashing 33.6->0.3MB, scrub shapes), customer E2E 1 (journeys 17/17 real qwen2.5:0.5b demo path, instant geometry/percentage/BMI/profit-loss/trig). Seam: scrub union B+D; first-load 447,883 B gz (budget 455,000, +1,348); delta fix35 64 passed merged isolated; Tabs PASS exit 0 (368 PASS); smoke not re-run this round (round34: 57 PASS then hosted-media check, not claimed). Suite 10,961 passed-equivalent/0 genuine/112 skipped of 11,098 (round34 10,897 + 64; no full rerun). Counts 729/4/0. Records docs/planning/fix35/. Owner tests ~17:00-17:30 IST, push only on his word (rounds1-8 pushed 1f7dbebf, rounds9-35 local, no ZIP). 4 Partials, wake word not shipped, cold local reply seconds-scale, composer two-row. No zero-defect claim.

## Fix-and-perfect round 34 (2026-12-19, phases stopped, no push/ZIP, no new features)
24 defect groups, 5 parallel agents end-to-end: chat/composer premium 4 (leaving mid-reply refused plainly — turn was silently lost; Stop returns queue instead of sending it; tappable Queue beside Stop; preview focus survives chip rebuild; desktop 788x100 phone 374x134 held), backend/Jarvis 6 (secret-scrub parity financial/identity/*_key/*_code/auth labels, voice tap-only compounds + spoken decisions, bash auto-deny download-run/cloud-teardown/credential-read, SSE CR lines, instant noon/midnight/weeks, fallback junk shapes), screens/content/buttons/a11y 7 (dark color-scheme native controls, phone inputmodes 30+ fields, duplicate Settings headings, broken ARIA ref, plain copy/plurals, disabled reasons), speed/performance/memory/security 6 (PAT fetch/execution doors session-only, connectors N+1 13->1, notebook light lists ~1MB->40-133KB, arena two-column, scrub *_key shapes, cassette stream cap peak 2.2MB/32MB), customer E2E 1 (journeys 22/22 real qwen2.5:0.5b, white-box sample 40 GETs zero 500s, instant leap/sqrt/discount/dates/number-words/dark-mode/pi). Seam: scrub-list conflict union-resolved (B+D both kept); leave-guard narrowed to plain replies (council/agent late-result isolation preserved, tabs verifier follows duplicate-card removal); first-load measured 446,535 B gz merged (budget 455,000 unchanged, +1,660); delta fix34 69 passed merged isolated; Tabs PASS merged exit 0 (368 PASS lines); smoke not completed (57 PASS then hosted-media Format ArrowDown check fails, pre-existing point, not claimed). Suite 10,897 passed-equivalent/0 genuine/112 skipped of 11,034 (round33 10,828 + 69 new; no full rerun claimed). Counts 729/4/0. Records docs/planning/fix34/. Owner: speed fast, mobile ok round 8; UI retest pending push he instructs (rounds1-8 pushed 1f7dbebf, rounds9-34 local, no ZIP); verify till 17:00-17:30 IST then he tests. 4 Partials, wake word not shipped, cold local reply seconds-scale, composer two-row breadth. No zero-defect claim.

## Fix-and-perfect round 33 (2026-12-19, phases stopped, no push/ZIP, no new features)
26 defect groups, 5 parallel agents end-to-end: chat/composer premium 5 (instant welcome leaves, focus hand-offs chip/card/rename/tab/chat-open, rename keys stay in box; desktop 788x100 phone 374x134 held), backend/Jarvis 6 (secret-scrub parity credential links/keys, voice money/authority verbs tap-only + Hindi forms, SSE whitespace separator, pipe-to-shell/power-off/branchless force-push/DROP/reverse-shell auto-denied, question reminders fall through, dictation fillers), screens/content/buttons/a11y 6 (label-in-name More buttons, duplicate names named, Activity depth collapsed page 8,131->2,145px, plain quality criteria, document editor focus), speed/performance/memory/security 7 (DNS off event loop lag 291->19ms, 64MB preview peak 67.2->0.3MB, bounded trigger walk 27.8->2.6MB, PAT fetch doors session-only, auth queries 3->1/4->2, scrub space/is-form labels, notebook index 103->25ms), customer E2E 2 (journeys 19/19 real qwen2.5:0.5b, white-box 82 GETs zero 500s, spoken text/number tools no-model, bare-sum hijack repair). Seam: scrub-list conflict union-resolved (B+D both kept); tabs verifier follows Your agents rename; first-load measured 444,875 B gz merged (budget 455,000 unchanged, +993); delta fix33 87 passed merged isolated; Tabs PASS merged exit 0 (368 PASS lines); smoke not completed (110s timeout at 57 PASS/0 FAIL, not claimed). Suite 10,828 passed-equivalent/0 genuine/112 skipped of 10,965 (round32 10,741 + 87 new; no full rerun claimed). Counts 729/4/0. Records docs/planning/fix33/. Owner: speed fast, mobile ok round 8; UI retest pending push he instructs (rounds1-8 pushed 1f7dbebf, rounds9-33 local, no ZIP). 4 Partials, wake word not shipped, cold local reply seconds-scale, composer two-row breadth. No zero-defect claim.

## Fix-and-perfect round 32 (2026-12-19, phases stopped, no push/ZIP, no new features)
24 defect groups, 5 parallel agents end-to-end: chat/composer premium 5 (follow-up chips moved from composer to message flow — composer 788x100 desktop / 374x134 phone constant with chips landed, was 142/280px; input 15->16px reply size; edit Save disables empty; Format Escape; file chip 67->61px), backend reliability/security 6 (PAT provider auto-assign + security-run approval pre-set session-only; suffixed secret-scrub labels; dd/truncate/ln system-write + admin/publish/remove bash tiers; voice tap-only verbs; agent unknown-tool list fail-closed; learn finite position), speed/performance/memory 7 (count-only totals; light research/notes/media-history/approvals/podcast/suggestions lists, payloads MB->KB, research 114.6->4.7ms min), screens/content/buttons/a11y 4 (Agents phone spill fixed 320/390; disabled reasons linked; search targets 40/44; plain words/plurals), customer E2E 2 (journeys 18/18 real qwen2.5:0.5b; CRASH fixed — word numbers shadowed since FIX29, spoken five-plus-three/timer/reminder 500'd; greeting/theme/bare-sum/schedule/pending spoken floor). Seam: merges clean; first-load measured 443,882 B gz merged (budget 455,000 unchanged, +943); delta fix32 35 passed merged isolated; fix19 pin scoped to its block (broken by FIX31 media, 8 passed); Tabs PASS merged exit 0 (368 PASS lines); smoke not completed (100s timeout at 57 PASS/0 FAIL, not claimed). Suite 10,741 passed-equivalent/0 genuine/112 skipped of 10,878 (round31 10,706 + 35 new; no full rerun claimed). Counts 729/4/0. Records docs/planning/fix32/. Owner: speed fast, mobile ok round 8; UI retest pending push he instructs (rounds1-8 pushed 1f7dbebf, rounds9-32 local, no ZIP). 4 Partials, wake word not shipped, cold local reply seconds-scale, composer two-row breadth. No zero-defect claim.

## Fix-and-perfect round 31 (2026-12-19, phases stopped, no push/ZIP, no new features)
24 defect groups, 5 parallel agents end-to-end: chat/composer premium 4 (model/More/slash/@ menus cap to anchor space in short windows, More flips only when below has room, 431-640 menu widths 360/320; phone 374x134 held, desktop 788x100), backend reliability/security 7 (approval exactly-once/eviction fairness, PAT pipeline+crawl session-only, camelCase/PKCE secret scrub, destructive-bash dot-segment/persistence, voice tap-only verbs, agent-runtime bounds, night scrub parity), speed/performance/memory 8 (first-load mermaid-text lazy split, crew/security/media/quality light lists payloads MB->KB, spec N+1 batch, eval counts page-scoped, approval-strip extract), screens/content/buttons/a11y 4 (320/768 spills incl Templates at phone width, Activity CLS 0.051/0.071->0.010-0.017, job-line CLS, plain kind words), customer E2E 1 (journeys 17/17 real qwen2.5:0.5b; spoken calendar/tasks/goals/notes/reminder/help/urgent/date forms). Seam: merges clean; first-load measured 442,939 B gz merged (budget 455,000 unchanged, net -11,865, pin re-based; ARCH JS count 189->193 measured); delta fix31 37 new tests; Tabs PASS merged exit 0 (368 PASS lines); smoke blocked (@playwright/test missing here, not claimed). Suite 10,706 passed-equivalent/0 genuine/112 skipped of 10,843 (round30 10,669 + 37 new; no full rerun claimed). Counts 729/4/0. Records docs/planning/fix31/. Owner: speed fast, mobile ok round 8; UI retest pending push he instructs (rounds1-8 pushed 1f7dbebf, rounds9-31 local, no ZIP). 4 Partials, wake word not shipped, cold local reply seconds-scale, composer two-row breadth. No zero-defect claim.

## Fix-and-perfect round 30 (2026-12-19, phases stopped, no push/ZIP, no new features)
25 defect groups, 5 parallel agents end-to-end: chat/composer premium 5 (assistant long-token wrap 1620->788px, Send corner 401-480, aligned 36px controls 401-640 fine, chip focus preserved on upload state change, chip strip arrow walk; phone 374x134 held, desktop 788x100), backend reliability/security 7 (orphan approval owner-scope, code-graph cache lock race, agent-runtime bounds, email limit 422s, media pipeline validation, huge-offset clamps 11 routes, polish apply O(n log n) + corruption), speed/performance/memory 8 (event-trigger poll 319->10.7ms, recent runs 128->11.5ms, telling light scans, calendar tick light, pixel encode once off-loop, agent-version/workbench light lists payload 5.04MB->15KB, version prune ids-only), screens/content/buttons/a11y 4 (sidebar search ArrowDown/Escape, 44px touch rows/sliders, plain words agents/automations/settings no snake_case/jargon), customer E2E 1 (journeys 17/17 real qwen2.5:0.5b; brief-me/my-lists/voice-replies spoken forms, negative reminder refused). Seam: B/C test file name collision resolved (test_fix30_speed.py), tabs verifier plain-words locators updated; first-load measured 454,804 B gz merged (budget 455,000 unchanged); delta fix30 35 passed merged isolated; Tabs PASS merged exit 0 (368 PASS lines); smoke blocked (@playwright/test missing here, not claimed). Suite 10,669 passed-equivalent/0 genuine/112 skipped of 10,806 (round29 10,634 + 35 new; no full rerun claimed). Counts 729/4/0. Records docs/planning/fix30/. Owner: speed fast, mobile ok round 8; UI retest pending push he instructs (rounds1-8 pushed 1f7dbebf, rounds9-30 local, no ZIP). 4 Partials, wake word not shipped, cold local reply seconds-scale, composer two-row breadth. No zero-defect claim.

## Fix-and-perfect round 29 (2026-12-19, phases stopped, no push/ZIP, no new features)
27 defect groups, 5 parallel agents end-to-end: chat/composer premium 6 (Sources panel keyboard-reachable ArrowDown/Done focus returns, Format arrows enter toolbar, Mode/Tools/Tune ArrowRight drill-ins + ArrowLeft back, message actions + follow-up chips arrow walk, edit Alt+Enter newline + save focus to composer, Thinking toggle 27->32px; phone 374x134 held, desktop 788x100), backend speed/performance/memory 8 (reconcile anti-joins SQL 108.7->9.9ms, ledger mining light 276.7->14.0ms, undo list light, roster export light 32.6->2.8ms, poster resolver off loop, learnings IO off loop + one-scan strip, large b64 encodes off loop, auth user-only select), screens/content/buttons/a11y 7 (giant cards bounded Show more Reference page 25,607->11,391px Extensions 22,861->9,241px, settings narrow overlap fixed, poster labels two lines, status pills sentence-case plain, diagnostics aria-controls, plain words, card-wall intrinsic size), security/Jarvis 5 (PAT customQuickActions/banner/labelOverrides/shortcuts session-only, chmod/chown glob + find-exec + redirect/tee/cp onto system files + cryptsetup/sgdisk/pvcreate hard-denied, scrub key-label/seed/code/link-token shapes, approval-preview key siblings, voice PIN/payee/voucher tap-only), customer E2E 1 (journeys 14/14 real qwen2.5:0.5b; spoken weekday/EMI/number-words lakh-crore/rupees-split/random/round/seconds instant forms). Seam: merges clean; first-load measured 453,982 B gz merged (budget 455,000 unchanged, pin re-based); delta fix29 + ecc-enforced 58 passed merged isolated; Tabs PASS merged exit 0 (368 PASS lines); smoke blocked (@playwright/test missing here, not claimed). Suite 10,634 passed-equivalent/0 genuine/112 skipped of 10,771 (round28 10,601 + 33 new; no full rerun claimed). Counts 729/4/0. Records docs/planning/fix29/. Owner: speed fast, mobile ok round 8; UI retest pending push he instructs (rounds1-8 pushed 1f7dbebf, rounds9-29 local, no ZIP). 4 Partials, wake word not shipped, cold local reply seconds-scale, composer two-row breadth, Activity/Documents CLS 0.03-0.058. No zero-defect claim.

## Fix-and-perfect round 28 (2026-12-19, phases stopped, no push/ZIP, no new features)
28 defect groups, 5 parallel agents end-to-end: chat/composer premium 7 (slash highlight scrolls into view + list keys, menu arrows enter/walk More/message/model, conditional fades model/Mode/Tune/follow-ups, More sheet scroll cue, Alt+Enter newline not send, format Escape closes focus returns; phone 374x134 held, desktop 788x100), backend speed/performance/memory 6 (notebook context prefix fetches 179.5->14.5ms/22->3 queries byte-identical, media history SQL filter 53.7->11.6ms, data-analysis runs bounded 78.7->15.5ms, hunt list light 72.4->5.7ms, agent routing light 29.8->10.3ms, workflow list no secret haul), screens/content/buttons/a11y 8 (summary/toast targets 40, card text unclamped under text spacing, plain Tool servers/AI patterns, extension names plain, Add routine hint, sr-only headings, media title race, disabled reasons), security/Jarvis 5 (PAT pixel-rag/voice doors session-only + notify-due, dotfile/deep-parent rm + find-exec/truncate/mkfs block-tier, scrub mfa/recovery/magic-link shapes, approval-preview key siblings, voice credential compounds tap-only), customer E2E 2 (journeys 13/14 real qwen2.5:0.5b, J12 disk-full env not claimed; spoken percent/factorial/gcd/prime/leap/roman/binary instant forms; first-load lazy splits). Seam: merges clean; first-load measured 452,677 B gz merged (budget 455,000 unchanged, pin re-based, net -1,828); delta fix28 45 passed merged isolated; Tabs PASS merged exit 0 (368 PASS lines); smoke blocked (@playwright/test missing here, not claimed). Suite 10,601 passed-equivalent/0 genuine/112 skipped of 10,738 (round27 10,564 + 37 new; no full rerun claimed). Counts 729/4/0. Records docs/planning/fix28/. Owner: speed fast, mobile ok round 8; UI retest pending push he instructs (rounds1-8 pushed 1f7dbebf, rounds9-28 local, no ZIP). 4 Partials, wake word not shipped, cold local reply seconds-scale, composer two-row breadth, Activity CLS 0.05. No zero-defect claim.

## Fix-and-perfect round 27 (2026-12-19, phases stopped, no push/ZIP, no new features)
29 defect groups, 5 parallel agents end-to-end: chat/composer premium 7 (slash/@/emoji no-results hint rows Enter swallowed, whitespace token pill hidden, window drag guard missed drop attaches not leaves, message edit auto-grow 80->220px cap, More menu composer-bound, menu fade only more-below, focus returns composer; phone 374x134 unchanged, desktop 788x100), backend speed/performance/memory 6 (track-changes patience diff 1500 lines minutes->2.5ms off-loop, hunk review capped/off-loop, undo restore 3992->10 queries, telling ack-all 1001->4, reconcile 501->4, code-graph one-pass off-loop), screens/content/buttons/a11y 8 (diagrams 51->27 Tab stops, documents 25->6, sub-40 outliers to 40/44, phone 44 floor, Reference heading/plain kinds, tidy-up separation, plain words, Doctor aria-expanded/Download report), security/Jarvis 7 (PAT settings-blob internal keys session-only, PAT undo/approval/reminder/model doors, code-agent cancel closes approval, destructive-bash blacklist widened, secret scrub codes/UPI/seed/invite, approval-preview keys, voice credential tools tap-only), customer E2E 1 (journeys 15/15 real qwen2.5:0.5b; everyday sqrt/mod/GST/interest/time/date/coin instant forms). Seam: merges clean; first-load measured 454,505 B gz merged (budget 455,000 unchanged, pin re-based); tabs verifier follows plain Reference/Download report + dragleave relatedTarget. Delta fix27+fix26-backend 54 passed merged isolated; Tabs PASS merged exit 0 (368 PASS lines); smoke blocked (@playwright/test missing here, not claimed). Suite 10,564 passed-equivalent/0 genuine/112 skipped of 10,701 (round26 10,520 + 44 new; no full rerun claimed). Counts 729/4/0. Records docs/planning/fix27/. Owner: speed fast, mobile ok round 8; UI retest pending push he instructs (rounds1-8 pushed 1f7dbebf, rounds9-27 local, no ZIP). 4 Partials, wake word not shipped, cold local reply seconds-scale, composer two-row breadth. No zero-defect claim.

## Fix-and-perfect round 26 (2026-12-19, phases stopped, no push/ZIP, no new features)
27 defect groups, 5 parallel agents end-to-end: chat/composer premium 6 (stale follow-up chips cleared on new chat 142->100px, More dot corner badge no control shift, Temporary closes More menu, @ menu plain model names, message edit inside bubble 558px actions hidden, density whole-row uniform; phone 374x134 unchanged, desktop 788x100), backend speed/performance/memory 6 (RAG retrieval off event loop, persona YAML cache 83->0.4ms, tree scans prune vendored, docs-symbol links linear, skill registry race/cap, first-load LAN banner lazy), screens/content/buttons/a11y 7 (sidebar filter 40px+aria-expanded, sub-40 outliers to 40/44, one Automations home, settled panels no blank reserves, Files summaries chevron, Refresh in filter row, plain words + media code shown), security/Jarvis 7 (chat approval race, hook queue expiry, phone-approval corrupt rows fail-closed, durable claim ownership, telling ack/escalate races, PAT doors session-only, scrub OTP/PIN/GSTIN shapes), customer E2E 1 (journeys 15/15 real qwen2.5:0.5b, white-box 598 GETs zero 500; spoken add/create-note, on-weekday, power, percent-off/tip, split, what-day instant forms). Seam: merges clean; first-load measured 453,623 B gz merged (budget 455,000 unchanged, net -431). Delta fix26 48 passed merged isolated; Tabs PASS merged exit 0 (368 PASS lines; seam updated verifier for one Automations home, theme-token flake passed standalone); smoke blocked (@playwright/test missing here, not claimed). Suite 10,520 passed-equivalent/0 genuine/112 skipped of 10,657 (round25 10,472 + 48; no full rerun claimed). Counts 729/4/0. Records docs/planning/fix26/. Owner: speed fast, mobile ok round 8; UI retest pending push he instructs (rounds1-8 pushed 1f7dbebf, rounds9-26 local, no ZIP). 4 Partials, wake word not shipped, cold local reply seconds-scale, composer two-row breadth. No zero-defect claim.

## Fix-and-perfect round 25 (2026-12-19, phases stopped, no push/ZIP, no new features)
23 defect groups, 5 parallel agents end-to-end: UI 5 (model menu opens with selected row visible not clipped sliver, sidebar preview manners 600ms/plain name, rename field 173x21->32px tall, search inputs fill fields, scroll-to-latest on composer axis; phone 374x134 unchanged, desktop 788x100, contrast AA clean), backend/memory/performance 6 (mDNS compression-pointer cycle hang + unbounded peer registry capped/pruned, hook approval history unbounded->1000 + corrupt-field guards, embeddings >cache batch KeyError fixed + bounded keys, TaskGraph iterative Kahn 20k chains, night mining early-stop, sandbox/verify subprocess off event loop), security 4 (PAT notify-only fail-open reads closed + corrupt scopes fail closed, PAT owner-verdict doors session-only, prompt-search LIKE wildcards escaped, secret-scrub Wi-Fi/OTP/passcode/vendor + labelled PII forms), E2E 1 (journeys 17/17 real qwen2.5:0.5b; spoken squared/cubed/divided/product/difference/alarm/add-goal/show-my instant forms, undo journaled), screens/content/buttons/a11y 7 (voice selects 122x222 tower->576x40, checkbox labels beside box, code editor 192px->full row, email select/reader truthful, poster actions one row, section strips reveal active tab, muted text AA + plain words). Seam: merges clean; first-load measured 454,054 B gz merged (budget 455,000 unchanged; stale 450,000 stretch-target pin re-based to budget). Delta fix25 41 passed merged isolated; Tabs PASS merged exit 0 (368 PASS lines); smoke blocked (@playwright/test missing here, not claimed). Suite 10,472 passed-equivalent/0 genuine/112 skipped of 10,609 (round24 10,431 + 41; no full rerun claimed). Counts 729/4/0. Records docs/planning/fix25/. Owner: speed fast, mobile ok round 8; UI retest pending push he instructs (rounds1-8 pushed 1f7dbebf, rounds9-25 local, no ZIP). 4 Partials, wake word not shipped, cold local reply seconds-scale, composer two-row breadth. No zero-defect claim.

## Fix-and-perfect round 24 (2026-12-19, phases stopped, no push/ZIP, no new features)
25 defect groups, 5 parallel agents end-to-end: UI 5 (3+ file attach queued behind 2 upload slots no lost files, shortcuts modal scrolls all 39 rows, budget dialog one footer row 540x477->401, message-edit Cancel/Save 36px on box edge, chip/toast uniform widths; phone 374x134 unchanged, desktop 788x100), backend/content 6 (date age/overflow/garbage plain, JSON NaN/Infinity/repeated keys, CSV BOM + negative amounts numeric, XML PI, data-analysis ID/BOM/mutation/type guards, export checkbox/footnote/link/table cells, iCal cancelled/RDATE/Windows zones), speed/performance/memory 6 (tokenize 0.61->0.11ms, best_quote 226->9.3ms, hybrid_rank citations top-k only, graph rewrite quadratic->linear 389->0.05ms, json_store lock registry WeakValue 20k->0 retained, static serving cached root/one stat), security 6 (PAT MCP-agent execution + agent-config MCP/automatic doors session-only, PAT settings/prompt/privacy side doors, PAT self-confirmations, secret scrub tskey/Airtable/xprv/nsec/WIF/home codes, runs LIKE escape; unauth sweep 2,724 combos 0 5xx), E2E 2 (journeys 14/14 real qwen2.5:0.5b, clicked document/project/workflow/notebook/prompt deletes journaled undo, spoken verb-arithmetic/next-weekday/add-task/save-note instant forms). Seam: first-load pin 452,834 B gz merged (budget 455,000 unchanged). Delta fix24 39 new, merged 46 passed isolated; Tabs PASS merged exit 0; smoke blocked (@playwright/test missing here, not claimed). Suite 10,431 passed-equivalent/0 genuine/112 skipped of 10,568 (round23 10,392 + 39; no full rerun claimed). Counts 729/4/0. Records docs/planning/fix24/. Owner: speed fast, mobile ok round 8; UI retest pending push he instructs (rounds1-8 pushed 1f7dbebf, rounds9-24 local, no ZIP). 4 Partials, wake word not shipped, cold local reply seconds-scale, composer two-row breadth. No zero-defect claim.

## Fix-and-perfect round 23 (2026-12-19, phases stopped, no push/ZIP, no new features)
22 defect groups, 5 parallel agents end-to-end: UI 5 (composer menus one at a time, Sources opens on click 141ms-3.2s->23-42ms, Mode/Tools rows clamped, model menu no search jump, dialog/panel edges on grid; phone 374x134 unchanged), backend/content 5 (PDF page-range alloc, date edges, CSV/XML/split data loss, XLSX negatives/IDs, data-analysis overflow plain refusals), speed/performance/memory 6 (telling digest 12s->~0.3s + fingerprint 304, artifacts 409->8ms, RunStore/JSON-cache/fallback bounds, prompt regex quadratic fixed), security 3 (PAT MCP-bind/delegate/project-member doors session-only, knowledge search XSS, secret/PII scrub forms; unauth sweep 2,716 routes 0 5xx), E2E 3 (journeys 16/16 real qwen2.5:0.5b, spoken instant forms, agent+chat delete undo journaled). Seam: first-load pin 451,573 B gz merged (budget 455,000 unchanged), tabs locator follows undoable agent delete. Delta fix23 37 new, merged 39 passed isolated; Tabs PASS merged exit 0; smoke blocked (@playwright/test missing here, not claimed). suite 10,392 passed-equivalent/0 genuine/112 skipped of 10,529 (round22 10,355 + 37; no full rerun claimed). Counts 729/4/0. Records docs/planning/fix23/. Owner: speed fast, mobile ok round 8; UI retest pending push he instructs (rounds1-8 pushed 1f7dbebf, rounds9-23 local, no ZIP). 4 Partials, wake word not shipped, cold local reply seconds-scale, composer two-row breadth. No zero-defect claim.

## Fix-and-perfect round 22 (2026-12-19 morning, phases stopped, no push/ZIP, no new features)
19 defect groups, 5 parallel agents end-to-end: UI 4 (chat-tool field dialogs one deliberate column — instructions textarea 76->502px, Cancel/Save 147/155px tall -> 40px row, history-filter/find/compare/branch fields 40px on title edge; composer measured clean vs reference specs, phone 374x134 unchanged), backend/content 4 (everyday huge-number 500s plain refusals, unit convert non-finite/absolute-zero 422, loan EMI rounds up so balance reaches zero, websearch bounds), speed/performance/memory 6 (blind votes 519->22ms, weekly recap 427->71ms, kb 175->130ms, chosen-key light selection, settings raw-hash 304, quota 512 LRU), security 3 (CLI restore zip allowlist/staging/caps, slide colour CSS injection allowlist, voice sensitive verbs tap-only; unauth sweep 2,716 routes 0 5xx), E2E 2 (journeys 18/18 real qwen2.5:0.5b, spoken word-number timer/reminder instant floor + frontend candidate in step). Seam: first-load pin 449,999 B gz merged (budget 455,000 unchanged). Delta fix22 29 passed merged isolated; suite 10,355 passed-equivalent/0 genuine/112 skipped of 10,492 (round21 10,326 + 29; no full rerun claimed). Tabs PASS merged exit 0; smoke retry still blocked (@playwright/test module missing here, not claimed). Counts 729/4/0. Records docs/planning/fix22/. Owner: speed fast, mobile ok round 8; UI retest pending push he instructs (rounds1-8 pushed 1f7dbebf, rounds9-22 local, no ZIP). 4 Partials, wake word not shipped, cold local reply seconds-scale, composer two-row breadth. No zero-defect claim.

## Fix-and-perfect round 21 (2026-12-19 night, phases stopped, no push/ZIP, no new features)
32 defect groups, 6 parallel agents end-to-end: chat 6 (composer exact message grid 461-1249, Mode/Tools/Tune drill-in sheets no 393->520 jump, reference menu widths model 360/slash 440, Format 45->37px, quiet focus; phone 374x134 unchanged), UI 7 (one tab-strip edge y61, no orphan wraps at 1024, media/documents/settings rhythm, tab-picker 52px rows), backend 5 (gateway idempotency claim/scope/stream tombstone double-spend closed, blank-title saves, description caps, split correctness, atomic use_count), speed/memory 6 (usage 2084->126ms, overview 4915->195ms, excerpt 4071->6ms, bg-poll 121->9ms SQL/light-column), security/content 6 (fixed-host SSRF traversal, secret-scrub/PII IPv6, feed userinfo, slide tracker, plain words), E2E 2 (journeys 25/25 real qwen2.5:0.5b, stream session-close shield, QR lifecycle tests). Seam: CSS union brace restored, drill-in focus skips Back row, first-load pin 449,803 B gz merged (budget 455,000 unchanged). Delta fix21 41 passed merged isolated; suite 10,326 passed-equivalent/0 genuine/112 skipped of 10,463 (round20 10,285 + 41; no full rerun claimed). Tabs 406 PASS merged exit 0; smoke not completed (approval timed out / @playwright/test module missing here, not claimed). Counts 729/4/0. Records docs/planning/fix21/. Owner: speed fast, mobile ok round 8; UI retest pending push he instructs (rounds1-8 pushed 1f7dbebf, rounds9-21 local, no ZIP). 4 Partials, wake word not shipped, cold local reply seconds-scale, composer two-row breadth. No zero-defect claim.

## Fix-and-perfect round 20 (2026-12-19 night, phases stopped, no push/ZIP, no new features)
28 defect groups, 5 parallel agents end-to-end: UI 7 (message More inline wall -> anchored 280px popover menu, More/model menus bottom above composer not covering typed text, Sources popover composer stays 142px not 452px, sidebar search 40px rhythm, palette focus inset, token label; phone 390 composer identical 374x134), backend 6 (append-save validation no half-save, blank-text 422s, undo/night/telling truth, plain breaker words), speed/performance/memory 7 (engineering 101->2 queries, pages list ~2770->369ms, calibration ~1299->80ms, life ~1098->275ms, startup reconciles 201->1 UPDATE each, response cache 16MiB byte-bound), security/content 5 (pair-page XSS textContent, secret-scrub prose is-forms + PAN/UPI PII, docs drift Alembic 77, plain Knowledge copy; unauth sweep 1,357 clean), E2E/a11y 3 (journeys 41/41, Search-chats focus ring visible, Ctrl+P survives lazy palette load, design-guide file name). Seam: first-load pin 448,434 B gz merged (budget 455,000 unchanged), stale pins to merged truth (http generic wording, surfaces.css in a11y audit). Delta fix20 33 new, merged 68 passed isolated; suite 10,285 passed-equivalent/0 genuine/112 skipped of 10,422 (round19 10,252 + 33; no full rerun claimed). Tabs 406 PASS + smoke 155 PASS merged exit 0. Counts 729/4/0. Records docs/planning/fix20/. Owner: speed fast, mobile ok round 8; UI retest pending push he instructs (rounds1-8 pushed 1f7dbebf, rounds9-20 local, no ZIP). 4 Partials, wake word not shipped, cold local reply seconds-scale, composer two-row breadth. No zero-defect claim.

## Fix-and-perfect round 19 (2026-12-19 night, phases stopped, no push/ZIP, no new features)
30 defect groups, 5 parallel agents end-to-end: UI 8 (tab picker anchored to trigger, model menu corners, slash rows one height, sources rhythm, chat-tools header, sidebar rows 52->40px; phone 390 composer identical 374x134), backend 4 (PAT admin-lite doors session-only incl. skill execute/chain + engineering subprocess, workflow import-bundle dangerous-node guard, secret scrub QR/OAuth/recovery/TOTP forms, owner-scope memory notes + hive agents; probes 2,716 routes + owner matrix), speed/performance/memory 6 (quality-loop ~105->7.6ms, email summary 3,297->9.9ms/200, gateway store byte-bounded 16MiB, light columns; first-load 447,293 B gz merged, budget 455,000 unchanged), content/buttons/a11y 10 (non-destructive confirms no longer red, toast plain + finite duration, slash unavailable modes explain, 75 manual errors plain, ~45 plurals fixed, code line numbers AA), E2E 2 (journeys 17/17 real qwen2.5:0.5b, instant undo journaled survives reload, disconnect session-close shielded). Seam: chips absolute overlay intercepted message actions -> in flow; model status dot kept (Key linked meaning); tabs locator plain plural; first-load pin 447,293 merged. Delta fix19 33 new, merged 38 passed isolated; suite 10,252 passed-equivalent/0 genuine/112 skipped of 10,389 (round18 10,219 + 33; no full rerun claimed). Tabs 406 PASS + smoke 155 PASS merged exit 0. Counts 729/4/0. Records docs/planning/fix19/. Owner: speed fast, mobile ok round 8; UI retest pending push he instructs (rounds1-8 pushed 1f7dbebf, rounds9-19 local, no ZIP). 4 Partials, wake word not shipped, cold local reply seconds-scale, composer two-row breadth. No zero-defect claim.

## Fix-and-perfect round 18 (2026-12-19 night, phases stopped, no push/ZIP, no new features)
34 defect groups, 5 parallel agents end-to-end: UI 10 (welcome one composer edge, Thinking chevron cascade, search-row focus ring, palette selected fill, menu scroll fades, follow-up fade, sidebar empty/filter, format/toast type, chat-tools one row, two-menus-open exclusivity; phone 390 composer identical 374x134), backend 6 (NUL-path 500s plain, unusable model plain 422 + idempotency intent release, PAT execution/approval doors session-only, chat-share token scrub, email malformed-body 422, timedelta overflow 422; probes 6,016+5,789+3,000+852), speed/performance/memory 3 (welcome panel lazy-load, theme/shortcut catalogues Settings-lazy, approvals/runs/recap light columns poll ~193->~2.2ms; first-load 454,676->446,367 B gz merged, headroom 324->8,633 B, budget 455,000 unchanged, JS 186->189), content/a11y 12 (stale manifest identity Paper-light, shortcuts dialog complete 35, auth forms/plain words, streaming plain errors, keyboard file pickers, switch names, plain copy, toast duration), E2E 3 (journeys 22/22 real qwen2.5:0.5b, Hindi fraction/ausat/percent-change/Devanagari instant forms). Seam: first-load pin re-based 446,367 merged, ARCHITECTURE JS 189, smoke locator follows plain MB copy. Delta fix18 42 passed merged isolated; suite 10,219 passed-equivalent/0 genuine/112 skipped of 10,356 (round17 10,177 + 42 delta-verified; no full rerun claimed). Tabs 406 PASS + smoke 155 PASS merged exit 0. Counts 729/4/0. Records docs/planning/fix18/. Owner: speed fast, mobile ok round 8; UI retest pending push he instructs (rounds1-8 pushed 1f7dbebf, rounds9-18 local, no ZIP). 4 Partials, wake word not shipped, cold local reply seconds-scale, composer two-row breadth. No zero-defect claim.

## Fix-and-perfect round 17 (2026-12-19 night, phases stopped, no push/ZIP, no new features)
26 defect groups, 5 parallel agents end-to-end: UI 7 (welcome anchored to composer 212px void->36px gap, pill hover, More chevrons at edge, meta duration once, chips 28px, follow-ups one row, actions 13px; phone identical 374x134), backend 5 (wrong-shape 500s->422, NaN money refused, invalid model 422, safe download headers, habit race), speed/performance/memory 4 (19 indexes Alembic f17spd1a2b3c4, list/poll ~90ms->0.19ms class, bounded registries, off-loop encodes, deferred document import), content/a11y 5 (51 label-in-name fixed, row buttons named, status announced, plain copy), E2E 5 (journeys 23/23 real qwen2.5:0.5b, instant Hindi/tomorrow, send-before-ready toast). Seam: first-load 454,676/455,000 B gz merged (324B headroom thin, budget unchanged), harness locators follow renamed controls. Delta fix17 37 passed merged isolated; suite 10,177 passed-equivalent/0 genuine/112 skipped of 10,314 (round16 10,140 + 37 delta-verified; no full rerun claimed). Tabs 406 PASS + smoke 155 PASS merged exit 0. Counts 729/4/0. Records docs/planning/fix17/. Owner: speed fast, mobile ok round 8; UI retest pending push he instructs (rounds1-8 pushed 1f7dbebf, rounds9-17 local, no ZIP). 4 Partials, wake word not shipped, cold local reply seconds-scale, composer two-row breadth. No zero-defect claim.

## Fix-and-perfect round 16 (2026-12-19 night, phases stopped, no push/ZIP, no new features)
24 defect groups, 5 parallel agents end-to-end: UI 7 (one desktop content edge 315px/1080 measure everywhere, chosen 13px control type zero browser-default, 40px button rows, hint overlaps zero, mid-sentence fields stacked, More menu anchored to trigger, chat chrome; phone composer identical 374x134), backend/content/buttons 6 (memory blank/import atomic, blank names refused, task priority vocabulary, empty automation refused, calendar recurrence strict, delete parent detach+undo relink; 707 FE calls vs 1,334 routes no dead endpoint), speed/performance/memory 7 (startup light models, agent-name N+1+infinite loop, knowledge light columns, validation/decode off loop, indexes+Alembic f16spd1a2b3c4 approvals 1.18->0.02ms, bounded registries), E2E 3 (journeys 19/19; Hindi time/date/briefing instant, cube-root/square/half/double/percent instant, Hindi number words 21-99), smoke 1 (stale plain-language locators fixed, expect 15s). Seam: first-load 453,080/455,000 B gz measured merged (pin re-based), probe_fix13_uiauto syntax error fixed, tabs timeFont pin to merged truth (desktop 12/phone 11), pptx neighbour failure proven standalone-green artifact. Delta fix16 28 tests passed merged isolated; suite 10,140 passed-equivalent/0 genuine/112 skipped of 10,277 (round15 10,112 + 28 delta-verified; no full rerun claimed). Tabs 406 PASS + smoke 155 PASS on merged tree exit 0. Counts 729/4/0. Records docs/planning/fix16/. Owner: speed fast, mobile ok round 8; UI retest pending push he instructs (rounds1-8 pushed 1f7dbebf, rounds9-16 local, no ZIP). 4 Partials, wake word not shipped, cold local reply seconds-scale, composer two-row breadth choice. No zero-defect claim.

## Fix-and-perfect round 15 (2026-12-18/19 night, phases stopped, no push/ZIP, no new features)
26 defect groups, 5 parallel agents end-to-end: chatbox 4 (reference-measured premium composer: one 21px axis, 15px input, one icon scale, mic beside Send, workspace composer identical; phone 390 identical 374x134), UI 8 (settings label crush stacked below 820px page width, one control rhythm 13px/40px, tablet top bar grouped, truthful reset copy), backend 6 (PAT authority doors session-only, slot double-release, parallel session sharing, message-write races 409, bg queue cap race, voice hardening), speed/memory 5 (hunt N+1 200->2 SQL, indexing/render/keygen off event loop, light columns, bounded registries, bulk login sessions), E2E 3 (journeys 22/22; instant square-root, unit-convert, Hindi spoken sums). Seam: CSS merge conflict kept both blocks; first-load 452,471/455,000 B gz measured merged (pin re-based); tabs harness stale locators/copy updated to plain-language truth. Delta fix15 35 tests passed merged isolated; suite 10,112 passed-equivalent/0 genuine/112 skipped of 10,249 (round14 10,077 + 35 delta-verified; no full rerun claimed). Tabs 406 PASS exit 0; smoke not completed (approval timed out, not claimed). Counts 729/4/0. Records docs/planning/fix15/. Owner: speed fast, mobile ok round 8; UI retest pending push he instructs (rounds1-8 pushed 1f7dbebf, rounds9-15 local, no ZIP). 4 Partials, wake word not shipped, cold local reply seconds-scale. No zero-defect claim.

## Fix-and-perfect round 14 (2026-12-18/19 night, phases stopped, no push/ZIP, no new features)
38 defect groups, 5 parallel agents end-to-end (UI premium reference-based nothing random, content/design/buttons, backend/security, speed/performance/memory, customer E2E): UI 10 (headline: FIX13 seam left unclosed @media in style.css+surfaces.css — desktop welcome/login/media rebuild was swallowed phone-only, braces closed, desktop geometry restored measured, phone 390 identical), content 14 (36px targets, 12px text, vague buttons 14->2 surfaces, disabled-no-reason 20->0, plain copy), backend 6 (email/ICS injection, YAML alias bomb bounded everywhere, git pathspec secret bypass closed, corrupt loaders plain, loopback exact), speed 4 (undo relink 402->3 queries/200 tasks, Pillow/TTS/graph off event loop ~1-1.65s stalls, registries bounded, large b64 decode off loop), E2E 4 (saved language reset on login fixed, spoken sums/briefing instant, decimal results; journeys 23/23 real qwen2.5:0.5b). Seam: first-load measured 450,246 B gz (budget 455,000 unchanged, pin re-based). Delta fix14 39 tests passed merged isolated; suite 10,077 passed-equivalent/0 genuine/112 skipped of 10,214 (round13 10,038 + 39 delta-verified; no full rerun claimed; tabs/smoke not rerun this round, UI/content/E2E browser probes instead). Counts 729/4/0. Records docs/planning/fix14/. Owner: speed fast, mobile ok round 8; UI retest pending push he instructs (rounds1-8 pushed 1f7dbebf, rounds9-14 local, no ZIP). 4 Partials, wake word not shipped, cold local reply seconds-scale. No zero-defect claim.

## Fix-and-perfect round 13 (2026-12-18, phases stopped, no push/ZIP, no new features)
93 defect groups, reference-measured premium UI/chat-box perfection: chatbox 8, uitabs 12, uiwelcome 10, uidocs 8, uiauto 10, uimedia 8, uiset 8, chat 9, sec 8, speed 11, e2e 1. Customer journeys 28/28. Seam: first-load 462,211 -> 448,856 B gz (budget 455,000 unchanged; Settings/Knowledge/Create/Library surface CSS moved to css/surfaces.css, async print-media link flipped at boot, cascade flips relocated in original order, behaviour identical); More menu no longer clipped by composer-wrap overflow (Tune reachable again); gallery back inside .image-studio (stray </div> from UIMEDIA grouping); stale pins to merged truth (uiwelcome clamp, theme tokens 50 genuine incl. --border-control, shipped-CSS audits cover surfaces.css, fin4/design-token audits re-scanned, chat heading + tab-strip offsets tokenized same values, duplicate .new-chat-btn folded); browser harness fixtures load surfaces.css, locators follow uiauto named controls, typography/a11y/theme-token/smoke pins to merged truth, toast-aware inspector close. Tabs 406 PASS + smoke 155 PASS. Delta fix13 88 tests + extensibility 202 passed merged isolated; suite 10,038 passed-equivalent/0 genuine/112 skipped of 10,175 (round11 9,930 + fix12 20 + fix13 88 delta-verified; no full rerun claimed). Counts 729/4/0. Records docs/planning/fix13/. Owner: speed fast, mobile ok on round 8; chat-box/UI retest pending push he instructs (rounds1-8 pushed 1f7dbebf, rounds9-13 local, no ZIP). 4 Partials, wake word not shipped, cold local reply seconds-scale. No zero-defect claim.

## Fix-and-perfect round 11 (2026-12-18, phases stopped, no push, no new features)
48 defect groups: chat/voice/Jarvis 13, UI/UX/a11y 7, chat-box perfection 6 (owner laptop feedback: box-in-a-box focus, Send stranded mid-row -> corner, 14px text, phone model menu clipped off-screen, 320px wrap), speed/reliability 13, security 7, customer E2E 2. Customer E2E 35/35, unauth sweep 1,371 combos no unexpected success, field borders AA non-text 0 bad. First-load 448,374/455,000 B gz measured merged. Seam: token pins 49/40, FIX10 loaded-guard browser fixtures (routing/settings-cache/portability), toast click-through (dismiss only), smoke project-import selector. Tabs 406 + smoke 155 PASS. Delta fix11 65 passed merged; suite 9,930 passed-equivalent/0 genuine/112 skipped of 10,067 (round10 9,873 + 57 new delta-verified; no full rerun claimed). Counts 729/4/0. Records docs/planning/fix11/. Owner speed confirmed fast on laptop; chat-box/UI retest pending push he instructs (rounds1-8 pushed 1f7dbebf, rounds9-11 local). 4 Partials, wake word not shipped, cold local reply seconds-scale. No zero-defect claim.

## Fix-and-perfect round 10 (2026-12-18, phases stopped, no push, no new features)
36 defect groups: chat/voice/Jarvis 13, UI/UX/a11y 6, speed/reliability 11, security 5, customer E2E 1 (fresh-login settings reset). E2E 40/40, UI probe 12/12, unauth sweep 2,716 routes 0 5xx. First-load 447,214/455,000 B gz. Delta fix7-10 269 passed merged; suite 9,873 passed-equivalent/0 genuine/112 skipped of 10,010 (round9 9,823 + 50 new delta-verified; no full rerun claimed). Counts 729/4/0. Records docs/planning/fix10/. Owner laptop retest pending push he instructs (rounds1-8 pushed 1f7dbebf, fresh ZIP with him, rounds9-10 local). 4 Partials, wake word not shipped, cold local reply seconds-scale. No zero-defect claim.


## Fix-and-perfect round 9 (2026-12-18, phases stopped, no push)

- 56 defect groups: chat/voice 18 (warm-up id forms, model-size tags, circuit-breaker probe wedge, SSE/Ollama frames, voice-approval camelCase, recorder/barge/TTS races), Jarvis 12 (secret-scrub forms + journal/telling parity, find-delete/rm shell-guard blocks, junk bounds), UI/UX/a11y 8 (OLED black-on-black, prefers-contrast, AA syntax/semantic tokens, print, icon titles, new-tab notes), speed/reliability 12 (N+1 batches, off-loop export/bootstrap/design, approval expiry+cap, code-graph cache/ETag, bounded reads), security 4 (SMTP STARTTLS verification, PAT credential-config blocks, owner-only backups, cookie-only same-origin session), customer E2E 2 (artifact title bound, refused-WS traceback) + secret-fixture scrub unblocking push protection.
- Customer E2E 43/43; white-box 506 GET + 379 mutating routes, 0 500s.
- Seam: first-load 453,363/455,000 B gz source (1,637 B headroom), wire 320,010, pins re-based to measured truth; tabs 401-seam fixture moved to cross-origin layout; ruff tests clean; browser tabs 406 + smoke 155 PASS.
- Suite: 9,823 passed-equivalent / 0 genuine / 112 skipped of 9,960 (round-8 9,754 + 69 new, delta-verified 813 merged-tree; no full rerun claimed). Counts 729/4/0. Owner retest pending; no zero-defect claim.

## Fix-and-perfect round 8 (2026-12-18, phases stopped, no push)

- 43 defect groups: chat/voice/Jarvis 21 (temporary chat never writes outside itself, reminder-time grammar, voice-approval spellings tap-only, speech/dictation cleaning), UI/UX/a11y 11 (skip link, email drafts unstranded, field semantics, named row actions, 320px clean, CLS worst 0.031), speed/reliability/security 9 (telling/spec N+1, code-graph+skills off event loop with 304s, webhook body caps, secret-scrub key hints), customer E2E 2 (188-table registration complete, calendar own-export dedupe; journeys C01–C35, probe 37/37).
- EPICS.md: 19 journey epics, 90 stories, 761 points, acceptance criteria, LLD, honest gaps.
- Seam: first-load 454,873/455,000 B gz source (127 B headroom), wire 321,084; OpenAPI byte-identical to round-7 final; browser tabs 406 + smoke 155 PASS.
- Suite: raw 9,708/55/16/112 of 9,891 → 9,754 passed-equivalent / 0 genuine / 112 skipped (25 LAN env, 26 ENOSPC artifacts standalone-proven, 20 seam fixed). Counts 729/4/0. Owner retest pending; no zero-defect claim.

## Epics document (2026-12-18, fix round 8)
- Added `docs/planning/EPICS.md`: 19 journey epics (welcome → account → login → chat → models → Jarvis agent → voice/telling → documents → design → media → code → automation/night work → knowledge → calendar/email/life → everyday tools → mobile QR → settings/accessibility → data/gateway → reliability/security/performance), 90 user stories with acceptance criteria, Fibonacci story points (761 total, relative size of work already built), per-epic LLD notes and FIX7 J01–J34 / FIX8 C01–C35 evidence pointers; the 4 Partials (SG-0095/0184/0189/0676) and unshipped wake word placed honestly. Documentation only, counts unchanged 729/4/0, no push.

## Fix-and-perfect round 7 FINAL (2026-12-18)
- Fix-and-perfect round 7 FINAL (2026-12-18; phases stopped, no push, no new features): 102 numbered defect/fix groups total (83 milestone + UIUX 10 + submission 7 + customer 2, records docs/planning/fix7/FIX7-UIUX.md, FIX7-SUBMIT.md, FIX7-CUSTOMER.md); UIUX measured WCAG AA on all 36 screens light+dark (worst text leaf 4.65:1 light / 5.02:1 dark; placeholder + field-boundary contrast, 44px first-screen/composer targets, skip link, named landmarks, label-in-name, theme-color, plain voice words; probe 9/9); submission first-open/demo/startup stabilized (clean console, calm banner+logs, Python detection, honest README quick-start + demo script; probe 30/30); customer journeys end-to-end 48/48 (exact-name tool never narrowed away, quick-note content alias); final seam fixes (README stale push state corrected — Phase 50 pushed bf07a074 and retested, post-Phase-50 local only; ruff 21 errors in the new probes/test fixed, tests clean; tabs heap check symmetric two-batch min-of-samples, standalone 0.5MB; /auth/status definite HTTP error now reaches the saved-session retry dialog after 3 quick attempts instead of 90s still-starting, smoke fixture moved /auth/me -> /auth/status); delta verification 191 passed (test_fix7_uiux/submit/customer + auth/startup/tool-selection/deferred/screens/design-tokens/docs-drift/jarvis neighbours, isolated --cached-embeddings /dev/shm/f7d); browser tabs 406 + smoke 155 PASS (561) rerun on the merged frontend; gates green (slop 0 FAIL/1 WARN, icons clean, skills 46, reference 95, ruff tests clean, frontend 186 modules parse + link, duplication route duplicates=0); shape 1,352 endpoint rows / 111 route modules / 1,282 protected + 18 public router routes / 2,374 OpenAPI paths / 188 tables / Alembic 75 (head f7sec1a2b3c4) / 186 JS / 733 test files (727 top-level) / 30 tabs / 94 tools / 181 settings / first-load 453,064 B gz source (budget 455,000, 1,936 B headroom) / 2,024 commits incl. final commit; suite 9,752 passed-equivalent / 0 genuine / 112 skipped of 9,889 = milestone 9,731/0/112 of 9,868 + 21 new tests delta-verified on top (no full rerun claimed, no single green full run claimed); counts 729/4/0; honest remaining: owner laptop/phone/Windows retest pending after a push he instructs (nothing post-Phase-50 on his laptop, no push made), 4 Partials stay Partial (SG-0095, SG-0184, SG-0189, SG-0676), wake word not shipped, cold local-model first reply seconds-scale, QR lifecycle not exercisable in this VM, desktop-density/semantic-colour/code-palette notes in FIX7-UIUX.md; no zero-defect claim.

## Fix-and-perfect round 7 COMPLETE (2026-12-18)
- Fix-and-perfect round 7 COMPLETE (2026-12-18; phases stopped, 83 numbered defects/fix groups merged (chat/voice 33, Jarvis 19, screens 7, speed 5, reliability 4, security 12, blackbox 3) + seam fixes (advisor providers user_id NameError, undo workflow-definition RecursionError guard, doctor router include idempotent under module reload, parseSSE final-frame acceptance opt-in for chat only so agent/team truncation detection stays strict, pasted-file upload keeps placeholder name, shape/first-load/OpenAPI pins re-based to measured truth), milestone 9,731 passed-equivalent / 0 genuine / 112 skipped of 9,868 collected (24 round-robin sections over 726 top-level files + integration reconciled: raw 9,701 passed / 55 failed / 112 skipped — 25 known virtual-adapter LAN environment failures (batch6 17 + p7-qr 6 + p23-link 2), 30 seam/shape failures fixed and delta-verified; no single green full run claimed), browser tabs 406 + smoke 155 PASS (561), gates green (slop 0 FAIL/1 WARN, icons, skills 46, reference 95, ruff tests clean, frontend 186 modules parse + link, duplication route duplicates=0), shape 1,352 endpoint rows / 111 route modules / 1,282 protected + 18 public router routes / 2,374 OpenAPI paths / 188 tables / Alembic 75 (head `f7sec1a2b3c4`) / 186 JS / 730 test files (726 top-level) / 30 tabs / 94 tools / 181 settings / first-load 452,280 B gz source (319,548 B served wire; budget 455,000), counts 729/4/0, local only, no push, owner retest pending; UIUX + submission + customer-requirements batches pending merge by coordinator, who will amend final numbers).
- Seam fixes: advisor providers endpoint no longer 500s
  (benchmark owner scope), undo of a workflow definition with a
  deeply nested stored blob refuses plainly instead of crashing,
  doctor routes register once even under module reload, SSE
  final-frame acceptance is chat-only (agent/team truncated
  streams still fail honestly), pasted files upload under their
  placeholder name with extension.
- Honest remaining: owner retest pending, no push; UIUX /
  submission / customer batches pending coordinator merge;
  cold local-model first reply seconds-scale; wake word not
  shipped (SG-0676 Partial). No zero-defect claim.

## Fix-and-perfect round 7 — FIX7-JARVIS (2026-12-18)
- Jarvis/agent-harness hunt, phases stopped, no new
  features/tools/settings (94 tools), counts 729/4/0, local only,
  no push. 19 numbered defects: longest-alias open intents
  ("video and audio" pure, "start page" resolves; backend +
  frontend mirror); instant reminders with unsupported stated
  times fall through instead of saving no-time; destructive-bash
  dot/home/system-target, flag-order, git -C/force-after-branch/
  +refs-heads and device-writer bypasses (scoped paths stay
  allowed); approval reasons scrubbed; identical idempotent
  mutations batch-deduped and duplicate Undo no longer acts on
  the original; handler errors plain words; timeout messages
  name the effective bound; secret scrub code/link/signed-url/
  financial siblings in preview + journal; workflow/automation
  undo refills scrubbed secrets or refuses plainly, redacted
  placeholders refused on workflow save; workflow idempotency
  scopes bind the payload; delegation/workflow waits use
  deadlines; telling prefs salvage per-field; morning-report
  signature over title/detail and told-count honesty; local
  models never billable by case/catalog price and negative
  estimates cannot slip under a hard cap. Record
  `docs/planning/fix7/FIX7-JARVIS.md`.

## Fix-and-perfect round 6 — FIX6-CHAT (2026-12-18)
- Chat/voice/composer hunt, no new features, counts 729/4/0, 27
  numbered defects: multi-tab draft merge (baseline + versions +
  tombstones — stale tabs no longer erase/revert/resurrect other
  tabs' drafts, same-chat conflicts keep both tabs' words,
  workspace drafts keyed by workspace+chat, pending prompts kept
  per tab, storage-event live refresh); streaming channels flush
  in arrival order, pre-start provider errors surface, non-string
  deltas dropped, flush finalizes honestly; IME guards (composer
  Escape, slash/trigger 229, format toolbar, voice Escape/dialog/
  edit, hotkey repeat); queued upload-send cancellable; /spec and
  pure-open queue behind streaming and never strand attachments;
  parallel attachment uploads + duplicate skip; paste threshold
  clamped; regenerate validates before removing the reply; edit
  preserves exact text; currency is not maths, tilde fences are
  code, stream paint preserves table/code scroll; speech cleaning
  omits unclosed fences/HTML/markers; voice approval second tap
  finishes, dictate-once transcribing says so, hotkey no longer
  retargets, barge grace restarts each reply; local-model plain
  error instructions survive guidance; mobile keyboard resizes
  layout; warm-on-select latch expires. Record
  `docs/planning/fix6/FIX6-CHAT.md`. Local only, no push.
## Fix-and-perfect round 6 — FIX6-JARVIS (2026-12-18)
- Jarvis/agent-harness hunt, phases stopped, no new
  features/tools/settings (94 tools), counts 729/4/0, local only,
  no push. 18 numbered defects: pending needs-you/urgent telling
  retention bounded safely (365-day both-stamps + 5,000 cap,
  live sources re-create on collect) and deleted-notification
  tellings resolve; night long-dedupe-key requeue, overlong
  title/task/model refused not truncated, morning-report
  signature over items not counts, negative stored cap no longer
  widens the night budget, junk limits; secret scrub key siblings
  (cvv/jwt/salt/passphrase/pin/card_number/connection_string/
  short auth) + JSON Authorization-Token + journal labels;
  undo descriptor deduped/test-node honesty; destructive-bash
  variants (/home, ${HOME}, cwd itself, system roots, push -f/
  +refspec, chmod/chown roots, quoted dd, tee device); approval
  tray lock; diary/git-commit batch dedupe; instant reminder
  leading/invalid times and note-about filler; ai_assist edit
  oversize refusal; delegation wait junk + exact agent lookup
  beyond newest 200. Record `docs/planning/fix6/FIX6-JARVIS.md`;
  tests `tests/test_fix6_jarvis.py` (17 reproduced failing on
  base first).
## Fix-and-perfect round 6 — FIX6-SCREENS (2026-12-18)
- Filled-account CLS hunt, phases stopped, no new
  features/tools/settings, counts 729/4/0, local only, no push.
  Record `docs/planning/fix6/FIX6-SCREENS.md`.
- Baseline filled slow-API: Home 0.333 desktop / 0.123 mobile,
  Workflows mobile 0.307, Automations desktop 0.163; filled
  warm all-36 also exposed Files 0.166 and Projects
  0.105/0.263. Root cause: reserves shaped for the empty
  account.
- Remembered settled-shape skeletons (Home, My prompts,
  automations, workflows, agents, projects), Home first page
  capped (5 notes / 6 activity / 5 needs), project list capped
  at 6, fixed project-select widths, My-prompts heading kept,
  icon box + font preload + tab-weight, Knowledge Export
  pinned, welcome/telling/composer/activity/image/security/
  skills reserves, 44px touch rows, 16px touch fields, plain
  words.
- After: filled slow warm 31/31 PASS, worst 0.017 (Automations
  desktop), Home 0.002/0.012, Workflows mobile 0.002, Files
  0.015/0.003, Projects 0.012/0.003; fresh all-36 worst 0.024
  desktop / 0.015 mobile before the last reserves. Static pins
  + neighbours 55 passed, slop 0 FAIL/1 WARN, icons clean.
- Honest remaining: first-ever filled open still shifts
  (nothing remembered yet), tab strip shifts ~12-14px on
  programmatic open, CLS reduced not zero, owner retest
  pending. No zero-defect claim.
## Fix-and-perfect round 6 — FIX6-SPEED (2026-12-18)
- Startup import CPU −0.28 s interleaved A/B (2.735 s vs 3.011 s
  median): tool machinery, skills registry/router and
  security_guardrails defer out of `import backend.main`
  (938 vs 972 modules), warmed in background / loaded at use.
- `GET /models` cached per user (hashed-key fingerprint, 30 s
  fresh, 120 s labelled stale-while-revalidate, single-flight);
  `GET /providers` reachability cached 30 s the same way. A key
  change re-probes live at once.
- Local model warms earlier: backend startup preloads the saved
  default local model, picker-open re-warms, 10-minute idle
  re-warm, failed preload retries without the 60 s block.
  qwen2.5:0.5b here (contended): cold TTFT 14.51 s, warm
  0.22–1.00 s; preload moves the cold load off the first message.
- Telling strip no longer polls in a hidden tab. Phases stopped,
  no new features/tools/settings, counts 729/4/0, local only.
  Record `docs/planning/fix6/FIX6-SPEED.md`.
## Fix-and-perfect round 6 — FIX6-REL reliability (2026-12-18)
- Phases stopped, no new features/tools/settings, counts 729/4/0,
  local only, no push. Record `docs/planning/fix6/FIX6-REL.md`.
- ToolPermission gains a DB unique index on (user, tool) with
  safest-first dedupe on both upgrade paths (startup
  `_dedupe_tool_permissions` before `create_all`; Alembic
  `f6rel1a2b3c4`, 74 revisions single head) — an old database
  with duplicates upgrades keeping deny over allow, never dying
  on the new index.
- Very large foreign chat import commits per conversation instead
  of holding one write transaction for the whole file; a storage
  failure answers plain saved-progress and releases the
  idempotency intent so importing the same file again resumes
  (fingerprint dedupe, never duplicates). Single-transcript and
  project-snapshot imports get the same plain nothing-saved retry.
- Backups build in a `.partial` folder with an atomic manifest,
  renamed only when complete; stale partials are pruned, one
  un-deletable folder no longer sinks a verified backup, and
  crash-orphaned `running` backup rows reconcile on startup.
- Automation lease with an implausibly future heartbeat is
  claimable instead of refusing every run forever.
- Tests: `tests/test_fix6_reliability.py` 8 new (all failing
  before); neighbours green (Alembic chain, FIX5 reliability,
  backup ops, foreign import, permission matrix, export/import).
  Honest remaining in the record; owner retest pending, no
  zero-defect claim.
## Fix-and-perfect round 6 — FIX6-SEC (2026-12-18)
- Phases stopped, no new features/tools/settings, counts
  729/4/0, local only, no push. Record
  `docs/planning/fix6/FIX6-SEC.md`. Closes the three FIX5
  security remainders as far as the real app allows.
- Whole-app Host validation: DNS-rebinding names refused plain
  400 (websocket 4400) before CSRF/LAN gate/static/routing;
  loopback, LAN/private/Tailscale IP, single-label hostname,
  `.local`/`.lan`/`.home`/`.ts.net` shapes pass with no
  configuration (QR pairing untouched); custom public hostnames
  via `SANGAM_ALLOWED_HOSTS` / extra origins, bare `*` dropped.
- CSP tightened from one shared builder: cdnjs and
  `unsafe-eval` removed (libraries vendored; no eval/new
  Function anywhere, regression-pinned), bare `ws:` replaced
  with loopback + operator-origin ws twins, media/worker/
  manifest/frame pinned. `unsafe-inline` stays proven
  load-bearing for sandboxed srcdoc artifact previews.
  Loopback-only /docs+/redoc get a docs-only CSP (blank before);
  Permissions-Policy now on the document with
  `microphone=(self)`; X-XSS-Protection `1; mode=block` → `0`;
  wildcard ALLOWED_ORIGINS dropped.
- Session cookie SameSite Lax → Strict (login + pairing claim),
  logout deletion matches set attributes, not-encrypted banner
  loopback shapes completed; plain-http LAN cookie honestly
  remains clear-text (Secure requires TLS; banner + LAN TLS are
  the answer). First-account registration race closed.
- Tests: new `test_fix6_security.py` 12 passed; affected
  subsets 7 + 56 + 99 + 48 + 28 passed (isolated
  `/dev/shm/f6sec`); no full-suite claim.
## Fix-and-perfect round 6 — FIX6-BB white/black-box sweep (2026-12-18)
- Phases stopped, no new features/tools/settings, counts 729/4/0,
  local only, no push. Record `docs/planning/fix6/FIX6-BB.md`.
- White box: unauthenticated 2,716 ops 0 5xx; authenticated GET
  982 (only deliberate Ollama-unreachable 503); query fuzz 1,638;
  path fuzz 1,212; schema-mutation fuzz 13,422 over all mutating
  ops 0 5xx; sentinel password/key never leaked (masked read-back
  only); owner scoping clean across chats/notebooks/artifacts/
  automations/workflows/projects (cross-user 404, no list leaks).
- Black box: 216 opens (fresh+filled, desktop 1280, mobile
  360/390/430, all 36 destinations) 0 flagged, journeys 9/9.
  QR pairing lifecycle PASS end-to-end with simulated LAN
  (honest virtual-adapter 409 verified first; claim exactly once,
  revoke → 401). Real mini local model (`qwen2.5:0.5b`) chat
  A-to-Z PASS incl. persistence, early-close health, plain
  bad-model error; timings load-polluted, no speed claim.
- Defects fixed (3): worktree-list non-repo 500 → plain 422
  (BB6-1); hive inbox/outbox 500 on over-long/traversal agent id
  → plain-name guard, 404/422 (BB6-2); SPA fallback bare 500 on
  over-long path → index/404 (BB6-3). Regression
  `tests/test_fix6_blackbox.py` 5 passed, neighbours 34 passed
  isolated. No zero-defect claim; owner retest pending.

## Fix-and-perfect round 5 COMPLETE — seam + milestone (2026-12-18)
- Seven hunts merged (chat/voice 45, Jarvis 36, screens 11 groups,
  speed 5, reliability 6, security 10, blackbox 1 = 114 numbered
  defects/fix groups), phases stopped, no new features/tools/
  settings, counts 729/4/0, local only, no push. Records
  `docs/planning/fix5/*.md`.
- Seam fixes (4 genuine): stream idle cap 300s sat below the
  declared 330s tool bound, now 360s (supersedes the reliability
  section's 300s figure below); dropped-event sequence advance
  poisoned by foreign far-ahead events, now contiguous-only;
  citation update reverted in the final reply, now replaces the
  saved copy; role=status lines without id/data-* were
  skeletonised and lost their live region, now any
  status/aria-live line keeps plain words.
- Milestone 9,554 passed-equivalent / 0 genuine / 112 skipped of
  9,691 collected (24 round-robin sections over 710 top-level
  files + integration 42/42 reconciled: raw 9,487 passed / 83
  failed / 9 errors / 112 skipped — 25 known virtual-adapter LAN
  failures, 58 seam/shape failures fixed and delta-verified, 9
  disk-full split-run errors proven green standalone; no single
  green full run claimed). Tabs 406 PASS, smoke 155 PASS. Gates
  green (slop 0 FAIL/1 deliberate WARN, duplication 0, 186/186
  modules parse+link, icons, skills 46+index, reference 95,
  ruff tests).
- Shape 1,352 endpoint rows / 111 route modules / 1,282 protected
  + 18 public router routes / 2,374 OpenAPI paths / 188 tables /
  Alembic 73 (head `f5sec1a2b3c4`) / 186 JS / 716 test files
  (710 top-level) / 30 tabs / 94 tools / 181 settings / 178
  icons / 46 skills / first-load 441,750 B gz source (314,746 B
  served wire; budget 455,000).
- Honest remaining: owner retest pending, cold local-model first
  reply still seconds-scale, CLS reduced not zero, wake word not
  shipped (SG-0676 Partial; SG-0095/SG-0184/SG-0189 stay
  Partial), live legs unexercised, no whole-app Host validation,
  plain-http LAN cookie in clear, CSP still allows
  unsafe-inline/unsafe-eval + cdnjs. No zero-defect claim.

## Fix-and-perfect round 5 — FIX5-CHAT-VOICE (2026-12-18)
- Chat/voice hunt, no new features, counts 729/4/0, 45 numbered
  defects: first token paints immediately (no double-rAF TTFT),
  terminal stream event is final, dropped events advance sequence,
  temporary chat paints in place with a Thinking chip and never
  feeds its own error text back to the model, no 600 ms settle,
  Stop never stamps the previous reply, exact Continue join,
  clarification spent by newer turns, draft-safe instant/surface/
  spec, Retry keeps its error, precise error guidance, queue
  labels ellipsised, More closes on composer tap and repositions
  on resize, budget resend latest-turn only, artifact paints
  coalesce, citations dedupe, agent/council replies spoken;
  Speak reads markdown (code omitted), Save reusable, version
  pager keeps code actions, grapheme avatar initials, edit hint;
  voice: TTS speed reaches the server engine, chunk prefetch,
  browser TTS settles + resume watchdog, barge-in covers TTS
  fetching, approvals never talk over reply/recording, stop
  un-sticks transcribing, dictate-once listens fresh, vanished
  dictation target never auto-sends, plain clean-for-speech,
  5-minute recording cap + recorder-error settle, plain mic
  errors, word-boundary captions, auto-speak never over dictation;
  mobile composer 150→134px probe-measured.
  Tests: test_fix5_chat_voice 44 (all failed on baseline).
  Record: `docs/planning/fix5/CHAT-VOICE.md`. Owner retest
  pending, no push.

## Fix-and-perfect round 5 — FIX5-JARVIS (2026-12-18)
- Jarvis hunt, no new features/tools/settings (94 tools), counts
  729/4/0, phases stopped, no push: sensitive-setting Allow-gate
  repaired-arg bypass, destructive-bash variants/false positives,
  unknown dynamic tools ask, batch dedupe for spend/publish/queue/
  run/undo, executor timeout honours declared waits, subprocess
  kill on cancel, publish never-expires and speak truncation
  refused, workflow ai_assist secret scrub + secret-edit refusal,
  test-step write honesty, target-bound workflow idempotency;
  edit_file empty old_text, read_file secret/cap, list_files
  containment, generate_image off event loop, schema
  additionalProperties/enum, literal LIKE search, list_agents
  query-before-limit, no-op mutations stop journaling/resetting
  schedules, delete undo honesty, night queue/report honesty;
  surface/setting spellings + frontend mirror, show-me/open-up
  grammar, instant reminder roll-forward; telling
  recurring occurrences, exact-due reminder re-tell, corrupt-prefs
  off-switch salvage; night past/far start bounds, dedupe
  model/start mismatch, report junk cap, snapshot retention.
  36 numbered defects. Tests: test_fix5_jarvis 20 new. Record:
  `docs/planning/fix5/JARVIS.md`. Owner retest pending.

## Fix-and-perfect round 5 — FIX5-SCREENS CLS + place-keeping (2026-12-18)
- Screens hunt, phases stopped, no new features, counts 729/4/0:
  root cause of most remaining CLS was the surface enhancer running
  60 ms after each render, after paint (duplicate title visible,
  prose uncollapsed, one-line Loading, then restructure: Email
  0.068, Night 0.057 from that one pass) — it now enhances in the
  MutationObserver microtask before paint. Inline skeleton 3→2
  lines; dedicated aria-live status lines keep plain words; Files
  mount reserves settled height instead of 110dvh; Knowledge
  mobile stats row, Image availability row, Diagrams picker/
  fixed-height preview/Tweaks, and auth slow-start card reserves.
  Worst-screen CLS now <0.05 both viewports normal (worst Files
  desktop 0.023, Activity mobile 0.020; Files 0.023/0.003,
  Workflows 0/0.002, Activity 0.012/0.020, Night 0/0.002,
  Security 0.005/0.006) and slow-API 700 ms (worst 0.018).
  Per-section scroll save/restore, document title names the
  section, caret place per tab (tool fields + composer), Security
  error no longer leaks raw server detail. Probe
  `tests/e2e/probe_fix5_screens.py` 70/70 PASS (32/32 slow-API
  CLS-only); static pins + neighbours 71 passed; slop gate
  0 FAIL/1 WARN; modules 186/186. Record
  `docs/planning/fix5/SCREENS.md`. Owner retest pending, no push.

## Fix-and-perfect round 5 — FIX5-SPEED (2026-12-18)
- Speed hunt, no new features, counts 729/4/0: served JS/CSS are
  now whitespace-compacted by the same lexers that strip comments
  (line numbers, ASI, template/string/regex content and CSS
  descendant selectors preserved; twins byte-identical), first-load
  served wire 325,270 -> 313,229 B gz (-3.7%, raw -95,038 B),
  all-JS served 2,169,804 -> 2,125,162 B gz, source-graph 436,626 B
  gz (budget 455,000 unchanged). Local-model warm-up starts in
  parallel with the catalogue probe (saved default model) instead
  of after it, `GET /models/ollama` answers from Ollama alone
  instead of probing every linked provider before scheduling the
  preload, and a tiny plain chat no longer pays an uncached
  /api/show fetch before its first token. Tiny-context shrink
  measured (warm TTFT ctx2048 1.18 s vs ctx4096 1.09 s contended)
  and not taken. Tests: test_fix5_speed 7 new; fix5+fix4+fix3 15
  passed, p51+p9+p11+opt8 41 passed (isolated). Record:
  `docs/planning/fix5/SPEED.md`. Owner retest pending, no push.

## Fix-and-perfect round 5 — FIX5-REL reliability (2026-12-18)
- Reliability hunt on branch `fix5-rel`, phases stopped, no new
  features, counts 729/4/0, local only, no push: provider hang now
  ends at a 300 s route-level idle cap on both chat streams (plain
  stopped-sending words, partial text kept, provider closed);
  night item/budget caps are atomic across sessions/processes
  (DB reserve before queue count and run claim, caps re-read
  fresh); telling retention bounded (acknowledged 90 days /
  5,000 per user, stale pending info 90 days, pending
  needs-you/urgent never pruned unseen); locked write fails at an
  8 s busy timeout (was 30 s) with plain 503 + Retry-After,
  nothing half-saved; allow_always semantics fixed (chat honours
  stored deny/ask for every tool, sensitive settings still ask
  under a set_setting grant, duplicate permission rows resolve
  safest-first and heal on write); unbounded lock dicts (night
  cap, artifact KV, executor mutation) drain on release. Tests:
  test_fix5_reliability 14 new failing-first; neighbours green
  (62 + 31 + 30 across chat/voice, telling, night, permissions,
  fix4 reliability/jarvis, executor, artifact KV). Record:
  `docs/planning/fix5/RELIABILITY.md`. Owner retest pending, no
  zero-defect claim.

## Fix-and-perfect round 5 — FIX5-SEC security hunt (2026-12-18)
- Security hunt, no new features/tools/functions/settings, counts
  729/4/0, phases stopped, no push: workflow `webhook_secret`
  Fernet-encrypted at rest (`enc:v1:`, String(255)) and agent
  `share_token` SHA-256 hashed (`sha256:`, String(80)) — schema
  decision recorded (keep column names, widen, prefix; Alembic
  `f5sec1a2b3c4`, 73 revisions; startup sweep + first-use
  upgrade keep legacy signed webhooks/share links working;
  create fails closed without MASTER_KEY, unshown mints store
  none; share link shown once); shared-agent card moved to the
  public router (it required sign-in, so recipients could not
  open it) with private headers; `/docs`+`/redoc`+`/openapi.json`
  and detailed `/health` loopback-only (peer + Host, so LAN and
  DNS-rebinding callers get 404 / plain liveness; pairing and
  phone health probes unaffected); forgot-password reset token
  shown only to a trusted-loopback caller in development (any
  LAN/rebinding caller could mint one and take the account in
  the default development install), vague uniform answer +
  timing burn otherwise, new token invalidates earlier ones;
  error-body `detail` secret-scrubbed like the envelope (it rode
  verbatim); scrub catches sshpass/mysql CLI passwords,
  `--password <value>`, long `?key=`, bare Fernet keys, age
  secret keys; shared-note page private/no-store/no-referrer
  headers; session/CSRF cookies `Secure` on LAN TLS/https, not
  only production; CSRF entry-point list covers `/api/v1` auth
  spellings. Tests: test_fix5_security 11 new; affected subsets
  75 + 123 + 4 + 13 + 84 passed (isolated `/dev/shm/f5sec`).
  Record: `docs/planning/fix5/SECURITY.md`. Owner retest
  pending, no push.

## Fix-and-perfect round 5 — FIX5-BB white/black box (2026-12-18)
- White box: unauthenticated sweep of all 2,716 API ops 0 5xx;
  authenticated GET 1,016 ops only the deliberate Ollama-unreachable
  503; malformed fuzz 5,742 requests over 1,566 mutating ops found
  1 defect; sentinel password/provider key absent from all
  responses and 111,259 log lines (stored key masked only). Black
  box fresh/filled x desktop/mobile, 216 destination opens:
  0 flagged (page errors/overflow/raw text/5xx); journeys 9/9
  (chat mock, documents, sheet starter, automations, settings,
  artifacts panel beside chat, settings-models, artifacts mobile);
  pairing no-secret/bad-secret/bad-code/LAN-off states plain.
  Defect BB5-1 fixed: devqa free-form endpoints 500'd on
  wrong-typed fields (mvp-order items as string + family) — type
  guards raise ValueError, routes return plain 422, valid payloads
  unchanged. Tests: test_fix5_blackbox 3 passed, neighbours 37
  passed. Counts 729/4/0, phases stopped, no new features, owner
  retest pending, no push. Record: `docs/planning/fix5/BLACKBOX.md`.

## Fix-and-perfect round 4 COMPLETE — seam + milestone (2026-12-18)
- Seven hunts merged (chat/voice, Jarvis, screens CLS, speed, reliability, security, blackbox), 92 numbered defects/fix groups merged (chat/voice 28, Jarvis 37, screens 7 CLS groups, speed 3, reliability 4 groups, security 12, blackbox 1), phases stopped, no new features, counts 729/4/0, local only, no push. Seam: local-model plain next-step words survive provider-error normalisation (+1 regression test), health plain-error pins, telling boundary re-base, duplication audit Alembic 72, first-load pins re-based to merged measured truth, encoding/ruff probe cleanup, tabs fixture parseSSE-cancel tolerance. Milestone 9,443 passed-equivalent / 0 genuine / 112 skipped of 9,580 collected (24 round-robin sections over 703 top-level files + integration 42/42 reconciled: raw 9,397 passed / 39 failed / 31 errors / 112 skipped of 9,579 — 25 known virtual-adapter LAN environment failures (batch6 17 + p7-qr 6 + p23-link 2), 14 seam/shape failures fixed and delta-verified, 31 disk-full split-run errors in section 7 proven green standalone in the delta set, +1 seam regression test after the raw run; no single green full run claimed); tabs 406 PASS, smoke 155 PASS, gates green. Shape 1,352 routes / 111 modules / 188 tables / Alembic 72 (head `f3undo1a2b3`) / 186 JS / 709 test files (703 top-level) / 30 tabs / 94 tools / 46 step types / 181 settings / 49 tokens / 20 artwork / 68 variants / 178 icons / 46 skills / lazy 102/1,303 / first-load 436,313 B gz source (325,270 B served wire after JS/HTML/CSS comment-strip, -20% vs round 3 wire 406,568; budget 455,000, 18,687 B headroom). Records `docs/planning/fix4/*.md`. Owner retest pending; no zero-defect claim.

## Fix-and-perfect round 4 — FIX4-RELIABILITY (2026-12-18)
- Reliability hunt, no new features, counts 729/4/0: blob bytes in
  TEXT/VARCHAR no longer 500 list/detail/export (769 String + 468
  Text tolerant, zero raw, tolerant text_factory for CAST reads);
  corrupt account-budget caps / unknown-price / unreadable ledger
  spend fail closed for paid calls (valid caps keep enforcing,
  local-free still works, re-save heals); disk-full 507, read-only/
  locked/damaged DB 503, unique-write race 409 — all plain recovery
  wording saying whether it saved; startup plain named storage
  errors; /health stops leaking the raw DB exception; provider
  timeout/network/model-not-found/unavailable/context/content/
  stream/invalid errors plain recovery instead of raw OS/provider
  text. Exactly-once agent replay, old-DB upgrade (dropped
  columns/tables, pre-pool provider_keys), corrupt settings types
  and concurrent note writes verified already correct. Tests:
  test_fix4_reliability 16 passed; affected subsets green after two
  message-narrowing seam fixes. Record:
  `docs/planning/fix4/RELIABILITY.md`. Owner retest pending, no push.
## Fix-and-perfect round 4 — FIX4-SEC security white-box (2026-12-18)
- White-box sweep (unauth surface, malformed fuzz, owner scoping,
  CSRF, SSRF variants, secret scrub, traversal, upload caps, rate
  limits), no new features, counts 729/4/0: session-cookie CSRF
  fails closed without the CSRF cookie and a fake `x-api-key`
  PAT header no longer skips CSRF beside a session cookie; login
  unknown-user timing burn; `/api/v1` alias shares strict rate
  tiers + buckets, global per-IP API ceiling, bounded limiter
  store (lockout counters never evicted), Redis refused hits no
  longer extend lockouts; scrub catches bare `sg_pat/page/embed`,
  AWS secret access key, SharedAccessKey, Pwd, empty-user DSN,
  PGP block, r8/xai/pplx; workflow webhook token hashed at rest
  (legacy rows upgrade on first use); notebook note owner check;
  budget CSV formula neutralise; drawio ENTITY refusal; media
  proxy port/userinfo validation. Tests: test_fix4_security 24
  new; auth 88, redaction/ratelimit, workflows, budgets/diagrams,
  media/notebook subsets green (LAN pairing files fail only on
  the known virtual-adapter VM check). Record:
  `docs/planning/fix4/SECURITY.md`. Owner retest pending, no push.

## Fix-and-perfect round 3 COMPLETE — seam + milestone (2026-12-18)
- Five hunts merged (chat/perf/white-black-box/reliability/screens-smooth), 41 numbered defects, phases stopped, no new features, counts 729/4/0, local only, no push. Seam: secret scrub keeps JSON structure (quote + escape backslash), corrupt caps fail closed as marked zero and heal, undo updated_at Alembic `f3undo1a2b3` (72), MASTER_KEY wording, Create section intent last-one-wins, 5xx-plain harness expectations, shape pins re-based to measured truth. Milestone 9,346 passed-equivalent / 0 genuine / 112 skipped of 9,483 collected (24 round-robin sections over 696 top-level files + integration 42/42 reconciled: raw 9,290 passed / 79 failed / 112 skipped of 9,481 — 25 known virtual-adapter LAN environment failures, 54 seam/shape failures fixed and delta-verified, 1 route-shadow split-run artifact proven standalone-green, +2 seam regression tests after the raw run; no single green full run claimed); tabs 406 PASS, smoke 155 PASS, probe 42/42, composer 88px desktop / 150px mobile with 44px floors. Shape 1,352 routes / 111 modules / 188 tables / Alembic 72 (head `f3undo1a2b3`) / 186 JS / 702 test files (696 top-level) / 30 tabs / 94 tools / 46 step types / 181 settings / 49 tokens / 20 artwork / 68 variants / 178 icons / 46 skills / lazy 102/1,303 / first-load 432,762 B gz source (406,568 B served wire after CSS comment-strip; budget 455,000, 22,238 B headroom). Owner retest pending; no zero-defect claim.

## Fix-and-perfect round 3 — FIX3-CHAT (2026-12-18)
- Chat/Jarvis defect hunt, no new features, counts 729/4/0:
  telling off silences queued tellings, stale reminder/calendar/
  notification tellings resolve, fresh calendar titles, budget
  single-row upgrade, backfill newest-first; night cancel CAS,
  held items no longer starve run-due, stale recovery spares
  active runs, cap lock, honest told counting; undo scrub
  key/auth, stuck-undoing recovery, note/artifact/workflow +
  setting conflict guards, night requeue caps; cache-hit
  honesty; voice transcription-token/discard-mic/speak-supersede/
  PTT/barge races, truncated-stream flush, draft account reset,
  Thinking toggle race. Tests: test_fix3_chat 16 failing-first,
  neighbours 103 passed. Record: `docs/planning/phase51/FIX3-CHAT.md`.
  Owner retest pending, no push.

## Fix-and-perfect round 3 — FIX3-WB white/black box (2026-12-18)
- Unauthenticated sweep of all 2,701 API ops: 0 5xx; authenticated
  GET 1,019 ops: only the deliberate Ollama-unreachable 503×2;
  malformed fuzz 260 ops × 5 payloads: 0 5xx; sentinel key/password
  absent from responses and logs. Black box fresh/filled ×
  desktop/mobile, 120 feature opens: 0 page errors/overflow/empty/
  5xx. One defect fixed (chat/ui area): composer controls wrapped
  to three rows (152px desktop, 222px mobile, empty 14px Format
  pill) — meta line now shares its row with Format, mobile model
  shrinks, Format keeps its label: 88px / 146px measured. Counts
  729/4/0, owner retest pending, no push. Record:
  `docs/planning/phase51/FIX3-WB.md`.

## Fix-and-perfect round 3 — FIX3-RELIABILITY (2026-12-18)
- Reliability hunt, no new features, counts 729/4/0: one corrupt
  row no longer 500s its surface (112→0 list endpoints; tolerant
  timestamp/numeric/boolean column reads, wrong-shape JSON
  guards), secret scrub closed quoted-JSON/short-value/vendor/
  signed-URL/cookie/PEM/seed-phrase gaps, lone-surrogate and
  huge-number inputs are plain 422, empty provider stream is a
  plain failed turn not a blank reply, run-events WebSocket
  checks Origin, garbage DB file fails with a plain named error.
  41 new tests. Owner retest pending, no push. Record:
  `docs/planning/phase51/FIX3-RELIABILITY.md`.
## Fix-and-perfect round 3 — FIX3-SCREENS-SMOOTH (2026-12-18)
- Screen smoothness hunt (fresh/filled/500/slow, desktop +
  mobile Chromium), no new features, counts 729/4/0: first-open
  CLS Library 0.53->0.004 desktop / 0.011 mobile, Tool servers
  0.65->0.007 mobile (loading-only reserves, scrollbar gutter,
  constant 44px coarse tab strip, Home setup banner from cached
  state); card walls content-visibility (Skills switch
  499->13ms); per-tab scroll restore + section-change top;
  document title names the open tab; composer caret restored
  after a surface opens; Settings re-open keeps typed search;
  5xx detail never reaches the screen; phone chrome 44px
  (Format pill was 14px wide); newest-message-only fadeUp.
  Probe 42/42, 12 new pins, UI suites 367 passed. Owner retest
  pending, no push. Record:
  `docs/planning/phase51/FIX3-SCREENS-SMOOTH.md`.

## Fix-and-perfect round 2 (2026-12-18)
- Chat/screens/perf/reliability defect hunts merged, no new
  features, counts 729/4/0: 15 chat defects, whole-app 44px
  floor + sliver fields + CLS reserves, notifications/models
  304 revalidation, negative-offset 500 class + secret-scrub
  gaps + corrupt chat timestamps fixed. Tabs 406 PASS, smoke
  exit 0, 46 new tests. Owner retest pending, no push.
  Records: `docs/planning/phase51/FIX2-*.md`.

## Fix-and-perfect round 2 — FIX2-CHAT (2026-12-18)
- Chat defect hunt (audit + desktop/mobile Chromium probes with
  real qwen2.5:0.5b), no new features, counts 729/4/0: More-menu
  Escape works with focus inside; send closes only its own
  workspace's More; waiting notes survive interval throttling;
  Auto/fallback Thinking steps use plain model names; workspace
  picker warms local models; expanded Thinking reasoning paints
  once per frame; ghost completion IME/caret/Escape guards;
  $/# trigger caches expire and never cache failure; unsaved
  message edits preserved; voice session stop ends listening,
  mic-start race closed, dictation auto-send only from the
  composer; telling strip re-enable/ack-queue/speak-once/
  visibility refresh; undo list sequenced with focus kept.
  Tests: test_fix2_chat 14 failing-first, neighbours 92 passed.
  Owner retest pending, no push. Record:
  `docs/planning/phase51/FIX2-CHAT.md`.

## Phase 51 COMPLETE (2026-12-17)
- Seven batches merged (Jarvis tools 90→94, UI44 + quoteStyle 181 settings, office 502 functions + 8 everyday tools, extract/RAG, auto-agent, perf/mobile first-load 426,415 B gz with JS 162→186, docs), then owner stop-phases order (2026-12-17 23:24 IST): fix-and-perfect only, no new features/count growth, no next phase dispatched. Photo defects fixed: local-model warm on select + keep-alive + tiny context + plain-chat tool-loop skip + embedding cache + trivial-turn extraction skip (Sangam warm "hi" TTFT 0.11–0.48 s measured here; owner retest pending), compact grouped composer More menu (counters out), stale failure link hidden during live reply, plain elapsed progress. Milestone 9,219 passed-equivalent / 0 genuine / 112 skipped of 9,356 (raw 9,202/38/112; 25 LAN + 2 vision disk-full environment, 11 seam fixed and delta-verified; no single green full run claimed); tabs 406 PASS + smoke 155 PASS. Shape 1,352 routes / 111 modules / 188 tables / Alembic 71 / 186 JS / 693 test files (687 top-level) / 30 tabs / 94 tools / 181 settings / 502 functions. Counts 729/4/0 (SG-0095, SG-0184, SG-0189, SG-0676). Phase 44 pushed `805c5ee4`; Phase 45–51 local only, push offer pending. No push/packaging/flagged/language/keys.

## Phase 51 (2026-12-17) — P51-JARVIS
- Automation depth + extensions status by prompt (90 → 94
  tools, no new routes/tables): `update_automation` (partial
  edit, never flips on/off, CAS-guarded, journaled undo that
  refuses over a newer edit, no undo copy when config holds a
  secret), `run_automation_now` (run once without activating,
  exactly-once idempotency claim, honest no-undo),
  `list_automation_runs` (secret-scrubbed history), and
  `list_extensions` (read-only status; toggling stays a Library
  tap). Edit/run are ask-tier + chat-gated + voice tap-only.
  Work · Automations Partial → Have, Library · Extensions
  Missing → Partial (10/14/5 of 29 sections). Visible activity
  with zero eager JS growth: generic plain-words activity label
  + summary result-card fallback; first-load 454,475 B gz
  (−35 B, budget 455,000 unchanged). Tests: test_p51_jarvis 4
  passed, neighbours 149, fixed pins + routing 21 with cached
  embeddings. Counts 729/4/0; owner retest pending, no push.
  Record: `docs/planning/phase51/P51-JARVIS.md`.

## Phase 51 (2026-12-17) — P51-UI44-CHAT
- UI round 44 chat parity: Thinking Hide never paints
  reasoning and Expand never auto-collapses at done;
  version-pager actions use the version on screen
  (server actions say use-this-version first);
  Workflow/Ask-other-models use this reply's prompt,
  not the latest; follow-up chips load after each
  reply (once per reply, malformed dropped, no stale
  or double-send); quality check/rewrite never race
  or fake-copy; empty quote/download/link and dead
  branch/regenerate/continue clicks say why;
  save-as-prompt fires once. New `quoteStyle` setting
  (181; quote marks default, plain words); mobile 44px
  floors for chips/branch rows/file-chip/floating
  actions. First-load 454,287 B gz (713 B headroom);
  counts 729/4/0; owner retest pending, no push,
  packaging gate stands.
  Record: `docs/planning/phase51/P51-UI44.md`.


## Phase 51 (2026-12-17) — P51-OFFICE-EVERYDAY
- Spreadsheet: the recorded pure-local tail closes —
  CONCATENATE (legacy scalar join), PEARSON, GAUSS,
  PHI, EUROCONVERT (21 fixed euro rates, rounding
  and triangulation verified), NUMBERSTRING (Chinese
  ordinary/formal/digit-by-digit forms) and the
  FORECAST.ETS family (AAA exponential smoothing
  fitted to the entered series, auto seasonality,
  duplicate aggregation, missing-point completion,
  monthly step, CONFINT/SEASONALITY/STAT). Spellings
  verified against LibreOffice 24.2.7.2: the ETS
  four ride `_xlfn.` in XLSX and `COM.MICROSOFT.` in
  ODS and calculate in both, GAUSS/PHI `_xlfn.`/bare,
  the legacy three bare, NUMBERSTRING `_xlfn.`
  preserved and read #NAME? there (ODS note names
  it); Sangam-exported files opened by LibreOffice
  matched. 10 functions, KNOWN_FUNCTIONS 492→502,
  both engines, 200-formula parity max relative
  difference 6.6e-9 (the ETS fit); CELL/INFO stay
  #NAME? (no faked platform identity) and the
  service-/pivot-bound names remain.
- Eight no-AI everyday tools on existing surfaces:
  clove a tree, cocoa pods to dry beans, mahua
  flowers, duck eggs, spirulina tanks, moringa
  powder, chironji kernels, camel milk — exact
  Decimal/paise, plain refusals, a missing price
  never fakes a margin, no live rate claimed.
  Record: `docs/planning/phase51/P51-OFFICE.md`.

## Phase 51 (2026-12-17) — P51-EXTRACT-RAG
- Search folding continued: 116 renamed-place pairs, 62
  food/ingredient transliterations, 51 Indian acronyms plus
  6 dropped-PSU-"Limited" edits (NPCIL/KRCL/MOIL/NALCO/
  NSDL/CDSL), 124 joined/spaced compounds; rival readings
  (Indur/Nizamabad, beer, sail/bel/gail/cwc/dst) and synonyms
  stay out, pinned. Single-term prefilter parity held;
  real-Chroma probe 80/80.
- Extraction honesty: metadata icon/apple-touch-icon/
  pingback/webmention/me/privacy/terms destinations stated,
  never fetched (stylesheet/preload/preconnect stay out);
  srcset variants with descriptor and media/type/sizes
  condition stated beside the chosen image (P50 leftover),
  image dimensions in markdown; Legislation known kind and
  AnatomicalStructure/SpecialAnnouncement facts, plus a
  structured extra-facts sweep (course/business/media/
  service/medical/game/vehicle fields, track ISRC, episode
  number/date) with private/name-only/breadcrumb shells
  still refused; string-amenity letter bug and petsAllowed
  yes/no fixed; audio transcript track, form progress/meter,
  object params and iframe sandbox/allow/loading stated
  labelled, never loaded; template stays out whole (P20
  ghost pin re-checked). No JS rendering faked.
- RAG: 91 labelled-entry labels, roman/letter labelled
  numbers, letter/roman/bracketed/number-colon-dash/
  abbreviated/time-range entry shapes; citation folding for
  the new families, normalized never exact.
- Tests: failing-first 12 failed / 2 passed, new
  `test_p51_extract` 14 passed, neighbours 710 passed,
  Ruff same 25 pre-existing findings as base, none added,
  count check exit 0 (687 test files). Counts 729/4/0;
  language held, flagged untouched, owner retest pending,
  no push, packaging gate stands, Phase 51 not claimed
  complete. Record:
  `docs/planning/phase51/P51-EXTRACT-RAG.md`.

## Phase 51 (2026-12-17) — P51-AUTO-AGENT
- Next unprotected family from the P50 record: artifact PUT
  save exactly-once + conditional expected-version CAS
  (concurrent same-expected saves land one version), glossary
  expected-version CAS, project membership `expected_include`
  and source-settings expected-value CAS, grill/diagnose
  start/answer/advance intent keys + round/phase CAS, and
  voice instant-command note/reminder/timer exactly-once
  (audit find). Stored replays secret-scrubbed; refusals burn
  no intent; legacy unguarded saves unchanged. No model spend
  in this family, so no budget reservation; email still has
  no agent send tool and AI drafts never auto-activate
  (pinned). 7 new tests + 128 neighbours passed. Counts
  729/4/0; no push/packaging. Record:
  `docs/planning/phase51/P51-AUTO-AGENT.md`.


## Phase 51 (2026-12-17) — P51-PERF-MOBILE
- First-load rescue: language packs load on demand. English
  stays eager; the other 24 packs are lazy per chosen language
  (single-flight, stale arrivals never repaint, boot waits a
  bounded 1.5 s so labels do not flash English). First-load
  454,510 → 424,878 B gz (−29,632 B, same 52 files, headroom
  490 → 30,122 B under the unchanged 455,000 budget); every
  string byte-identical, no new language work.
- Last unconditional polls revalidate: approvals inbox and
  delegated runs answer 304/0 B when unchanged (seeded inbox
  13,135 B → 0), their clients single-flight (decide refresh
  replays exactly once; locked phone stops polling), and the
  media job watcher sends the ETag its backend already offered.
  Record: `docs/planning/phase51/P51-PERF-MOBILE.md`.

## Phase 51 (2026-12-17) — P51-DOCS
- Docs accuracy vs the measured Phase 50 tree (1,352 routes /
  111 modules / 188 tables / Alembic 71 / 162 JS / 686 test files
  (680 top-level) / 30 tabs / 90 tools / 46 step types / 180
  settings / 49 tokens / 68 artwork variants / 178 icons /
  46 skills / 37 surfaces; first-load 454,510 B gz carried from
  Phase 50 close, not re-measured): TEST_EVIDENCE/UI_SIMPLIFICATION
  Phase 50 headlines no longer carry Phase 49 collected/raw/
  first-load/test-file numbers (9,150 of 9,287, raw 9,135/40/112),
  README/runbook/repo-coverage push ranges rolled to Phase 45–50
  local only (Phase 44 pushed `805c5ee4`), ARCHITECTURE §15
  heading/close chain rolled to Phase 50, docs/DESIGN Phase 50
  Updated line added (UI43, 180 settings, OLED `style.css:5392`),
  desktop-app/RESUME-pointer/coverage secondary pointers rolled,
  requirements index + build order rolled to Phase 50 and a
  Phase 50 status addendum added above the Phase 49 addendum in
  every REQ-A…REQ-L audit (dated bodies kept; landed-in-code vs
  gated/open stated per doc, wake word honestly not shipped).
  Drift pin extended; counts 729/4/0; owner retest pending, no
  push, packaging gate stands.
  Record: `docs/planning/phase51/P51-DOCS.md`.

## Phase 50 (2026-12-17) — P50-DOCS
- Docs accuracy vs the measured Phase 49 tree (1,352 routes /
  111 modules / 188 tables / Alembic 71 / 162 JS / 679 test files
  (673 top-level) / 30 tabs / 86 tools / 46 step types / 179
  settings / 49 tokens / 20 artwork / 68 variants / 178 icons /
  46 skills / 37 surfaces; first-load 452,642 B gz carried from
  Phase 49 close, not re-measured): README current pointers
  corrected (30 feature tabs incl. Night work, 86 tools, 1,352
  routes, Phase 45–49 local only), ARCHITECTURE tool-schema
  coverage 65 → 86 and §12.1 shape paragraphs reordered
  47 → 48 → 49, root DESIGN icon count 179 → 178, runbook and
  desktop-app-requirement tab/JS/route pointers rolled, and a
  Phase 49 status addendum added to every REQ-A…REQ-L audit
  (dated bodies kept; landed-in-code vs gated/open stated per
  doc, wake word honestly not shipped). Drift pin extended;
  counts 729/4/0; owner retest pending, no push, packaging gate
  stands. Record: `docs/planning/phase50/P50-DOCS.md`.
## Phase 50 (2026-12-17) — P50-OFFICE-EVERYDAY
- Spreadsheet: the modern aggregation family recorded
  since P46 — GROUPBY/PIVOTBY (group, aggregate, sort,
  filter, headers, grand/subtotals, relative_to),
  PERCENTOF and TRIMRANGE, with eta-reduced
  aggregators (SUM, PERCENTOF, ...) also reading as
  lambdas in BYROW/BYCOL/MAP. All four ride `_xlfn.`
  in XLSX and ODS, eta `_xlfn.SUM` included;
  LibreOffice 24.2.7.2 preserves the spellings both
  directions and reads them #NAME? (verified), so the
  ODS export note names them and Excel/Sangam
  calculate them. 4 functions, KNOWN_FUNCTIONS
  488→492, both engines, 60-formula parity 0 diffs;
  CELL/INFO stay #NAME? (no faked platform identity).
- Eight no-AI everyday tools on existing surfaces:
  black pepper a vine, sesame oil from seed, raisin
  drying, tamarind pulp, wool shearing, prawn pond,
  drumstick pods a tree, tendu leaf bundles — exact
  Decimal/paise, plain refusals, a missing price
  never fakes a margin, no live rate claimed.
  Record: `docs/planning/phase50/P50-OFFICE.md`.
  Counts 729/4/0.
## Phase 50 (2026-12-17) — P50-JARVIS
- Jarvis depth re-audit (86 tools / 37 surfaces / 30 tabs; Have 9 /
  Partial 14 / Missing 6 of 29 feature sections — navigation,
  settings, undo-from-chat already existed from P47–P49 and were
  not re-done) + four tools closing the highest-value gaps with
  existing backends (86 → 90 tools, no new routes/tables):
  `list_night_queue` / `cancel_night_item` (cancel by id or unique
  title, plain refusals, never chat-gated — stopping queued spend
  does not wait — journaled re-queue undo while the start is still
  ahead) and `get_telling_preferences` /
  `set_telling_preferences` (quiet hours/sources/speak-urgent/on-off
  by prompt, partial merge, same validator as Settings, chat
  approval + voice tap-only, journaled restore undo). Full wiring:
  manifest, permission matrix, agent mode, routing phrases, result
  schemas, undo specs, tool audit, activity/result cards; count
  pins 86 → 90. Tests: new `test_p50_jarvis` 4 passed, neighbours
  119 passed, fixed-pin + embedding batch 25 passed with
  `--cached-embeddings` (6 failures without it were the missing
  local embedding archive, not this change). Audit table + honest
  leftovers (security/engineering/studio/extensions/templates/
  reference still Missing; night spend caps still settings-only)
  in `docs/planning/phase50/P50-JARVIS.md`. Counts 729/4/0; owner
  retest pending, local only.
## Phase 50 (2026-12-17) — P50-UI43-CHAT
- UI round 43 + chat parity: collapsed Thinking no longer
  re-renders unseen reasoning markdown every stream frame
  (paints once on open), More menus behave like menus (one
  open, outside press closes, arrows move), empty replies
  never fake-copy/fake-save, feedback cannot double-toggle
  and always exposes aria-pressed, message edit is IME-safe
  with caret at end, auto-scroll-off still marks new reply
  text below, and load-older / routing-check / custom-action /
  lazy-panel failures say so instead of silence. New setting
  `messageActionLabels` (180: icon and word / icon only).
  Message-edit and clarify choices join the 44px mobile
  floor. First-load 454,046 B gz (< 455,000). Counts 729/4/0.
  Record: `docs/planning/phase50/P50-UI43.md`. Chat still not
  claimed fixed for Abhishek until his laptop/phone retest;
  no push.
## Phase 50 (2026-12-17) — P50-PERF
- Conditional chat-detail reload: reopening a chat re-shipped the
  whole 200-message page every time (measured 468,036 B seeded,
  no ETag); `GET /chats/{id}` (latest + older pages) now answers
  through a strong body ETag, so an unchanged reopen is 304/0 B
  and any change — including in-place feedback/label edits that
  `history_revision` cannot see — answers in full in the same
  response. Frontend keeps the last 2 opened chats account-scoped.
  Exactly-once siblings closed: artifact duplicate, artifact
  from-data and chat branch now honour one intent key per tap
  (refusals burn no intent, unkeyed legacy unchanged; diagram
  copy + branch send pending keys). Stress: 10x same-key
  duplicates mint one copy; huge inputs stay plain 422s;
  `limit=100000` clamps to the 200 page. First-load
  452,642 -> 452,999 B gz (budget 455,000 not raised). 8 new
  tests passed, neighbours 58 passed. Counts 729/4/0; owner
  phone retest pending. Detail: `docs/planning/phase50/P50-PERF.md`.
## Phase 50 (2026-12-17) — P50-AUTO
- Workflow canvas spend routes gated: playground step and
  test-node executed llm/agent/skill/image/voice/sub-workflow
  steps with no idempotency key and no budget reserve (the
  agent tool was gated, the HTTP siblings were not). Spend
  steps now reserve the worst case before the claim — corrupt
  caps fail closed keyed and unkeyed, local/free models never
  cap-refused — and keyed retries replay secret-scrubbed
  instead of spending again; pure steps keep legacy shape.
- Remaining create siblings exactly-once: artifact duplicate/
  from-data/regenerate/import-external/import-sheet, chat
  branch/import, diagram brand create claim one intent each
  (header key where the body is the file); refusals burn no
  intent, exact titles ride shown-once, stored replays are
  secret-scrubbed, unkeyed callers unchanged. Regenerate also
  CAS-claims the artifact row (no duplicate version numbers).
- Notebook last-writer-wins closed: note update honours
  expected title/content under the mutation lock (4-way
  same-expected saves land one), notebook update honours
  expected_updated_at, source context honours
  expected_context_mode — stale saves answer a plain 409.
- Automation run-now failure/replay text secret-scrubbed (a
  labelled secret in a provider error rode back raw).
  Counts 729/4/0; owner laptop/phone retest pending, no push.
  Record: `docs/planning/phase50/P50-AUTO.md`.

## Phase 49 COMPLETE (2026-12-17)
- Phase 49 COMPLETE (2026-12-17): undo coverage depth (calendar/automation/life/task/goal/project journal with conflict guards, user-click delete journaling, retention honesty, bell-panel undo list), night idea mining (suggestion-only, no model/spend/write, redacted, no-repeat) + Night work UI surface (queue/caps/morning report/cancel, honest empty states; +1 route GET /night/suggestions, tabs 29→30, Work sections 11→12, surfaces 37), wake detector lab-proven (sherpa-onnx proven in scratch, product wake word honestly still gated/not shipped, SG-0676 stays Partial), UI round 42 chat parity (copy works on LAN phone, typed draft never replaced, dead regenerate/continue explain, malformed content, audio cap, jump-button new-below, copyMessageFormat setting 179), office DBCS/width text family in both engines (488 functions; CELL/INFO stay #NAME?, no faked platform identity) + 8 everyday tools, perf startup init_db 210→11 statements + conditional chat-list reload (304/0B) + chat/artifact exactly-once creates, docs accuracy + search/extraction depth; milestone 9,078 passed-equivalent / 0 genuine / 112 skipped of 9,215 (24 round-robin sections over 673 top-level files + integration 42/42 reconciled: raw 9,016 passed / 87 failed / 112 skipped — 25 known virtual-adapter LAN environment failures (batch6 17 + p7-qr 6 + p23-link 2), 62 shape/genuine failures fixed and delta-verified 225 passed / 0 failed / 1 skipped over the 22 previously-failing non-LAN files; no single green full run claimed), browser tabs 406 PASS + smoke 155 PASS, gates green. Shape 1,352 routes / 111 modules / 188 tables / Alembic 71 / 162 JS / 679 test files (673 top-level) / 30 tabs / 86 tools / 46 step types / 179 settings / 49 tokens / 20 artwork / 68 variants / 178 icons / 46 skills / lazy 102/1,303 / first-load 452,642 B gz (budget 455,000). Counts 729/4/0. Phase 44 pushed `805c5ee4` and pulled/retested on his laptop; Phase 45–49 local only, push offer pending his answer, no further push without fresh explicit instruction. Owner retest pending (chat/undo/night/UI42 landed in code only, not claimed fixed for him); QR pairing works on real phone, mobile-quality retest pending. Desktop-app requirement recorded only, packaging gate stands; language held, flagged untouched.
- Batches undo `9546918c`, night `279612a8`, wake `82d97c33`, ui42 `145c4421`, office/everyday `272f1986`/`e4b739e7`/`63fd9743`, perf `df6f3606`, docs `7b196272`; merges `6be7459a`/`83cf0f7c`/`7b63b4b0`/`092d843d`/`58c4680f`/`19ae678c`/`04648b91`; seam `7b0e9ab4`.

## Phase 50 (2026-12-17) — P50-EXTRACT
- Search folding depth: 220 renamed-place pairs and 94 food/ingredient transliterations, 58 new Indian everyday acronyms (education/oil/fertiliser/cooperative/regulatory/defence/rail/security/medical/space/research bodies; NIC/SAC/RITES rival readings stay out) plus 8 dropped-PSU-"Limited" edits (IOCL/BPCL/HPCL/BSNL/MTNL/RVNL/HAL/MRPL, no duplicate entries), 153 joined/spaced compounds, all with single-term prefilter parity, BM25/coverage pins and citation folding (normalized, never exact; a dropped "Limited" after an organisation word folds, a bare "limited edition" still differs); extraction honesty depth: structured reservation/order/invoice/ticket/permit shells with substantive facts stated labelled (id+status-only private shells and name-only shells still refuse, status as a word never a schema.org address), grant amount, thesis degree, artwork medium/size/date/place, finance rate/fees/amount/term, plain-words service hours, exercise/diet/medical-test facts and drug strength stated, author/help/search/manifest link metadata stated and never fetched, address labelled block+inline, embeds labelled not-loaded with type, divergent formaction buttons/submit inputs stated and never submitted (plain submit button still chrome), form encoding/target and control title help stated, menu command items stated, empty shells still refuse and no JS rendering faked; 110 labelled-entry chunk families and TODO/FIXME/XXX/HACK/NOTE, #issue, [reference], section-sign, decimal-section, A1. appendix and (1) entry shapes (the P49 leftovers, clean lists only). Failing-first 15 failed / 2 passed; new file 17 passed; neighbours (P49 docs-extract + P24–P46 extract-RAG + rag + document) 598 passed / 0 failed; real-Chroma prefilter probe 77/77. Counts 729/4/0 unchanged; no route/tool/table/setting/Alembic/JS change; this batch adds one test file (Phase 50 consolidation shape 680/674, Phase 49 close stays 679/673). Phase 50 not claimed complete; owner retest pending, wake word honestly not shipped, no push/packaging, language held, flagged untouched. Record `docs/planning/phase50/P50-EXTRACT.md`.

## Phase 49 (2026-12-17) — P49-UNDO
- Undo coverage depth: calendar create/edit/delete, automation
  create/delete, life entry add/delete, task create/status,
  goal/project create now journal with real restore (soft-delete
  snapshots, same id back, automation recreated off); user-click
  deletes for calendar/automation/life/goal/task journal too
  (goal undo relinks the tasks its delete unlinked).
  Conflict-guarded: changed since / already gone / recreated /
  live automation / attached tasks refuse in plain words instead
  of overwriting newer work. Retention (newest 500 per account)
  stated in API, list_undoable and the new plain-words "Things
  you can undo" list in the notifications bell panel; pruning
  never drops an in-flight undo. Audit + honest leftovers in
  `docs/planning/phase49/P49-UNDO.md`. Counts 729/4/0; not
  live-proven on his laptop/phone, owner retest pending.
## Phase 49 (2026-12-17) — P49-NIGHT (branch `p49-night`, local, not pushed)
- Night idea mining + Night work UI (REQ-I-04/05/06 slice): deterministic local mining (no model call, no spend, no writes) suggests night-queue candidates from open tasks/goals, note marker lines and the user's own chat marker lines, ranked with plain reasons, secrets redacted, mined text quoted as data, no-repeat against queued/done/cancelled titles; a suggestion never queues or chooses a spend — he confirms with his own explicit cap through the unchanged P48 envelope. New lazy Work › Night work surface (queue list, caps, morning report, cancel, honest empty states, desktop+mobile); +1 route (`GET /night/suggestions`), +1 JS module, feature tabs 29→30, tools/tables/settings unchanged. Counts 729/4/0; owner laptop/phone retest pending, no real overnight run yet. Record: `docs/planning/phase49/P49-NIGHT.md`.
## Phase 49 (2026-12-17) — P49-WAKE
- sherpa-onnx keyword spotting evaluated with real evidence in a scratch venv (engine 2.0.4, ~49 MB installed; gigaspeech 3.3M model archive 17,626,723 B, int8 runtime ~5.5 MB, Apache-2.0 stated with GigaSpeech dataset caveat recorded; test keywords detected at RTF ~0.03 int8 in the build VM; zero false "hey Sangam" accepts on looped negative speech/silence/noise/tone at thresholds 0.25 and 0.10). Detector core shipped (`backend/voice/wake.py`: readiness + fail-closed consent gate + `WakeDetector`, optional lazy engine, nothing bundled, no audio retained/sent), proven through the shipped wrapper against the real engine/model in scratch. Product wake word still honestly NOT shipped: no always-on capture outside a browser tab, no human "hey Sangam" measurement on the owner's laptop, owner always-on-mic decision pending — settings switch stays disabled with precise reasons and consent/indicator/mute copy; SG-0676 stays Partial, counts 729/4/0. Instant depth: honest "are you listening / mic status", "wake word status", and "set a timer for N" (real, undoable). Detail: `docs/planning/phase49/P49-WAKE.md`.
## Phase 49 (2026-12-17) — P49-UI42-CHAT
- UI round 42 + chat parity: Copy works on a phone paired over
  plain-HTTP LAN (no secure-context `navigator.clipboard` there —
  message/selection/code/table/LaTeX/paragraph/rewrite/link copy
  all failed; one shared clipboard helper with fallback now
  serves every chat copy site), a typed draft is never silently
  replaced by a suggestion card, follow-up chip, floating quick
  action or custom reply action, dead Regenerate/Continue clicks
  say why, malformed message content no longer crashes the
  render, audio attachments cap at 10 and empty files are named
  up front, and the jump-to-latest button says when new reply
  text arrived below. New setting `copyMessageFormat` (179:
  Markdown as written / plain text as shown). First-load
  452,009 B gz (< 455,000). Counts 729/4/0. Record:
  `docs/planning/phase49/P49-UI42.md`. Chat still not claimed
  fixed for Abhishek until his laptop/phone retest; no push.
## Phase 49 (2026-12-17) — P49-OFFICE-EVERYDAY
- Spreadsheet: the DBCS/width text family recorded in
  P48 — LEFTB/RIGHTB/MIDB/LENB/FINDB/SEARCHB/
  REPLACEB, ASC and JIS (pre-2007, bare in XLSX and
  ODS, verified calculating in LibreOffice 24.2.7.2;
  byte-width table extracted whole-BMP by probe),
  BAHTTEXT (Thai baht words; bare reads #NAME? in
  LibreOffice, `_xlfn.` in XLSX and COM.MICROSOFT.
  in ODS calculate there, verified) and PHONETIC
  (cell text itself, Excel's no-stored-reading
  answer; preserved in files, LibreOffice reads it
  #NAME? and the ODS export note names it) — 11
  functions, KNOWN_FUNCTIONS 477→488, both engines,
  60-formula parity 0 differences. CELL/INFO stay
  #NAME? (no faked platform identity). Eight no-AI
  everyday tools (onion storage, groundnut oil,
  arecanut, cardamom drying, cotton ginning,
  buffalo milk, vanilla curing, saffron) on existing
  surfaces, exact Decimal/paise, Chromium probe
  13/13. Counts 729/4/0. Detail:
  `docs/planning/phase49/P49-OFFICE.md`.
## Phase 49 (2026-12-17) — P49-PERF-MOBILE
- Startup: existing-database `init_db` 210 → 11 statements
  (one sqlite_master scan replaces create_all checkfirst's 184
  PRAGMAs, the CREATE IF NOT EXISTS set and the FTS opt-out
  DROP churn; anything missing still runs the exact old DDL —
  interleaved medians ~115–195 ms → ~15–60 ms on the throttled
  VM, statement count is the exact claim).
- Mobile: sidebar chat-list reload revalidates by ETag
  (unchanged → 304/0 B instead of the whole 100-row body,
  pagination cursor rides both answers).
- Exactly-once siblings closed: chat create and artifact
  create (diagram saves ride it) accept an idempotency key —
  double-tap/lost response replays instead of duplicating;
  refusals burn no intent; unkeyed callers unchanged. Frontend
  intent keys use the secure-context fallback for the LAN phone.
- Stress: 10 simultaneous same-key creates mint one row;
  150-chat history stays a bounded 100-row page. First-load
  450,075 → 450,292 B gz (budget 455,000 not raised). Counts
  729/4/0. Detail: `docs/planning/phase49/P49-PERF.md`.
## Phase 49 (2026-12-17) — P49-DOCS-EXTRACT
- Docs accuracy vs measured Phase 48 tree (5 stale groups fixed, drift-pinned): ARCHITECTURE dated Phase 47 paragraph corrected back to 177 settings / 160 JS (Phase 48 consolidation had rolled them to 178/161), `docs/DESIGN.md` OLED body line 5384 → 5388 (measured; light/dark 150/220, surface-page 130) with Phase 47/48 Updated lines re-ordered and a P49 re-read line added, RESUME superseded pointer moved from Phase 45 to the Phase 48 COMPLETE section with measured Phase 48 shape, requirements index audit-date note added (REQ-C 65 tools / 1,329 routes dated Phase 45; 86 / 1,351 at Phase 48; build order already refreshed in Phase 48, not redone).
- Search/extraction depth: 180 renamed-place pairs and 77 food transliterations, 87 Indian everyday acronyms (transport/metro/electricity/research/defence bodies; SAIL/BEST/DEAL/DARE/BRO rival readings stay out; NIMHANS one-word Neurosciences now accepted), 120 joined/spaced compounds (bhel puri deliberately not claimed — BHEL rival), all with single-term prefilter parity, BM25/coverage pins and citation folding (normalized, never exact); noscript fallback beside article text stated labelled with JavaScript notices filtered (empty shells still refuse, no JS rendering faked), figure table beside image kept, inline open dialog labelled; 139 labelled-entry chunk families and bank-statement 1/1/2026 / Jan 1st 2026 / 2026 Jan 01 / Thu, 01 Jan 2026 entry shapes. Failing-first 9 failed / 2 passed; new file 11 passed; neighbours (docs drift + P24–P46 extract-RAG + rag + document) 584 passed / 0 failed; real-Chroma prefilter probe 32/32. Counts 729/4/0 unchanged; no route/tool/table/setting/Alembic/JS change; this batch adds one test file (Phase 49 consolidation shape 672/666, Phase 48 close stays 671/665). Phase 49 not claimed complete; owner retest pending, wake word honestly not shipped, no push/packaging, language held, flagged untouched. Record `docs/planning/phase49/P49-DOCS.md`.

## Phase 48 COMPLETE (2026-12-17)
- Phase 48 COMPLETE (2026-12-17): undo journal (persistent journal with real restore, soft-delete and file snapshots; list_undoable/undo_action tools 78→80, +3 routes), delegation x4 (list_agents/delegate_to_agent/get_delegation/cancel_delegation, →84), night queue + morning report (queue_for_night/night_report, →86 tools, +7 routes, night_items/night_reports, Alembic p48night1a2b3, explicit per-item/per-night caps, exactly-once runner, quiet-hours hold; nothing auto-activates/publishes/sends, no vendor-quota claim), wake-word feasibility verdict honestly not shipped (disabled setting + push-to-talk, SG-0676 stays Partial) + instant no-model commands + per-mode egress table (+2 voice routes), UI round 41 chat parity (Thinking Expand choice no longer overwritten by auto-collapse — the P1 fix, homeRecentChats setting 178, telling conditional poll), office reference-inspection HYPERLINK/AREAS/ISFORMULA/FORMULATEXT/SHEET/SHEETS in both engines (477 functions; CELL/INFO stay #NAME?, no faked platform identity) + 8 everyday tools, perf startup one-scan column upgrade (201→2 statements) + telling read-only conditional poll; milestone 9,002 passed-equivalent / 0 genuine / 112 skipped of 9,139 (24 round-robin sections over 665 top-level files + integration 42/42 reconciled: raw 8,892 passed / 93 failed / 112 skipped — 25 known virtual-adapter LAN environment failures (batch6 17 + p7-qr 6 + p23-link 2), 1 split-run artifact standalone-green, 62 shape pins + 5 genuine fixed and delta-verified 260 passed / 0 failed / 1 skipped over the 24 previously-failing non-LAN files; no single green full run claimed), browser tabs 406 PASS + smoke 155 PASS, gates green. Shape 1,351 routes / 111 modules / 188 tables / Alembic 71 / 161 JS / 671 test files (665 top-level) / 29 tabs / 86 tools / 46 step types / 178 settings / 49 tokens / 20 artwork / 68 variants / 178 icons / 46 skills / lazy 102/1,303 / first-load 450,075 B gz (budget 455,000). Counts 729/4/0. Phase 44 pushed `805c5ee4` and pulled/retested on his laptop; Phase 45–48 local only, push offer pending his answer, no further push without fresh explicit instruction. Owner retest pending (chat not claimed fixed for him, undo/delegation/night/instant-commands/UI41 landed in code only); QR pairing works on real phone, mobile-quality retest pending. Desktop-app requirement recorded only, packaging gate stands; language held, flagged untouched.
- Batches undo `e9c5f1f0`, delegate `73031a8b`, night `03f6a25a`, wake `cee17a8c`, ui41 `9f361680`, office/everyday `9918fdeb`/`62234953`/`42cec423`, perf `f8534626`; merges `fccad5f2`/`548da8de`/`2f34a659`/`5e500c80`/`890aa835`/`189688c4`; seams `f0ca8d17`/`eb991000`/`c3cd5132`.

## Phase 47 COMPLETE (2026-12-17)
- Phase 47 COMPLETE (2026-12-17): Jarvis core slices landed in code — workflow graph tools for the agent (get/create/update/enable/delete/run/test-node, tools 65→72), capability manifest + open_surface/list_surface_actions/get_setting/set_setting/switch_model with deterministic pre-routing, visible execution and Open/Undo cards (→77), proactive telling engine (telling_events queue, quiet hours, collectors, what_needs_me, digest/strip, spoken-once; →78 tools, +8 routes, Alembic p47tell1a2b3), voice = chat (same registry/tools/approval gate, captions, barge-in, dictation anywhere, spoken approval with sensitive tap-only; /voice/ask labelled small utility; +2 routes; wake word and SG-0676 honestly still open), REQ-L Open Ultron extraction (116 given links), UI round 40 chat parity + mobile latency (177 settings), spreadsheet BESSELI/J/K/Y, DELTA, GESTEP, FREQUENCY, REPLACE, EXPAND, ENCODEURL both engines (471 functions), 8 everyday tools, formula parse cache (~28% large-sheet recalc measured); milestone 8,900 passed-equivalent / 0 genuine / 112 skipped of 9,037 (24 round-robin sections over 657 top-level files + integration 42/42 reconciled: raw 8,796 passed / 87 failed / 112 skipped — 25 known virtual-adapter LAN environment failures (batch6 17 + p7-qr 6 + p23-link 2), 62 seam failures fixed and delta-verified; no single green full run claimed), browser tabs 406 PASS + smoke 155 PASS fresh-DB desktop+mobile zero page errors, real local model qwen2.5:0.5b streaming probe (cold TTFT 4.30s, 64 incremental chunks over 7.51s; warm TTFT 0.23s), gates green (slop 0 FAIL/1 deliberate WARN, modules 160/160, icons clean, skills 46, reference 95, ruff tests clean). Shape 1,339 routes / 111 modules / 185 tables / Alembic 69 / 160 JS / 663 test files (657 top-level) / 29 tabs / 78 tools / 46 step types / 177 settings / 49 tokens / 20 artwork / 68 variants / 178 icons / 46 skills / lazy 102/1,291 / first-load 448,426 B gz (budget 455,000). Counts 729/4/0. Phase 44 pushed `805c5ee4` and pulled/retested on his laptop (chat answered; experience defects found there drove Phase 46); Phase 45–47 local only, no further push without fresh explicit instruction. Chat not claimed fixed for him until his laptop retest, and workflow/surface/telling/voice are landed in code with his retest pending; QR pairing works on real phone, mobile-quality retest pending. Desktop-app requirement recorded only, packaging gate stands; language held, flagged untouched.
- Batches workflow `7d965214`/`4d4de689`, surface `3b9d24f8`/`95671a00`, telling `1218b0e8`/`07410d9f`/`cd87ccad`, voice `fe08577b`/`d2c12fc6`/`a6bc5fac`, req-l `81cef2b6`, ui40 `2c46aebe`/`0c9408c7`/`de2e8985`, office/perf `2641988d`/`adea8c6b`/`70190c48`/`d764a6f4`; merges `f9034fa2`/`ab4e62d0`/`639640c9`/`93541843`/`1a16b6b2`/`788a6a3f`/`dedc070b`; seams `b2a775fa`/`cc81cfee`/`2a16090f` + browser harness pins.

## Phase 46 COMPLETE (2026-12-17)
- Chat experience priority #1 (real token streaming on every provider path — the 64 KiB httpx buffering root cause fixed, one expandable Thinking/activity panel showing actual work, no double animation, calm one-box composer with Mode/Tools/Tune behind More, 820px column, honest ChatGPT/Claude/Muse benchmark), spreadsheet SUMX trio/RANDARRAY/ARRAYTOTEXT/VALUETOTEXT/NUMBERVALUE both engines (461 functions), renamed-place/food/acronym/compound search + structured/metadata extraction honesty, project/task/member/plan/pack/glossary/handoff/grill exactly-once, UI round 39 Design/Poster/Data honesty + design-preview-width setting (176 settings), bamboo/scrap/steel-utensil/kulfi/mushroom/sapling/purifier/umbrella no-AI tools, reminder dedup + trigger fingerprints off event loop, docs accuracy, and the Jarvis requirements programme (REQ-A..REQ-K, 114 given links verified).
- Milestone 8,796 passed-equivalent / 0 genuine / 112 skipped of 8,933 (24 round-robin sections over 649 top-level files + integration 42/42 reconciled: raw 8,779 passed / 42 failed / 112 skipped — 25 known virtual-adapter LAN environment failures (batch6 17 + p7-qr 6 + p23-link 2), 17 seam failures fixed and delta-verified; no single green full run claimed), browser tabs 406 PASS + smoke 155 PASS fresh-DB desktop+mobile zero page errors, gates green (slop 0 FAIL/1 deliberate WARN, arch exit 0, modules 157/157, icons clean, skills 46, reference 95, ruff tests clean).
- Shape 1,329 routes / 111 modules / 184 tables / Alembic 68 / 157 JS / 655 test files (649 top-level) / 29 tabs / 65 tools / 46 step types / 176 settings / 49 tokens / 20 artwork / 68 variants / 178 icons / 46 skills / lazy 102/1,281 / first-load 444,427 B gz (budget 455,000). Counts 729/4/0. Phase 44 pushed `805c5ee4` and pulled/retested on his laptop (chat answered; experience defects found there drove this phase); Phase 45–46 local only, no further push without fresh explicit instruction. Chat not claimed fixed for him until his laptop retest; QR pairing works on real phone, mobile-quality retest pending. Desktop-app requirement recorded only, packaging gate stands; language held, flagged untouched.

## Phase 46 (2026-12-17) — P46-CHAT
- Chat streaming fixed at the root: provider replies were
  buffered whole (`aiter_bytes(chunk_size=65536)` — httpx holds
  bytes until 64 KiB/EOF) and arrived all at once; now tokens
  stream as generated on every provider path incl. local/Ollama
  and Auto fallback, structured-fallback prose streams with a
  directive holdback, SSE declares no-buffering, frontend paints
  per animation frame. Measured with qwen2.5:0.5b: before, all
  deltas in one instant; after, first token then deltas spread
  over generation; Chromium DOM grew in 11 samples, 0 page
  errors.
- One expandable Thinking/activity panel (Claude/ChatGPT
  pattern): single pulsing dot, no typing dots, live honest
  steps (model, routing, fallback, search, tools) plus provider
  reasoning when given — never invented; expand/collapse
  remembered; settles to "Done — Xs".
- Calm chat: counters out of the header into the composer's
  More ("Usage this hour"), ghost toolbar, tighter column
  (820 px) and rhythm, failure link only after a real failure,
  one-box composer (88 px) with quiet model picker and
  Mode/Tools/Tune behind More, avatar photo URL fixed with
  initials fallback. Honest ChatGPT/Claude/Muse benchmark and
  Jarvis two-way requirement recorded in
  `docs/planning/phase46/P46-CHAT.md`. Counts 729/4/0.
## Phase 46 (2026-12-17)
- Spreadsheet: the recorded tail — SUMX2MY2/
  SUMX2PY2/SUMXMY2, NUMBERVALUE (explicit decimal/
  group separators; Excel wins on empty text,
  separator first character and omitted separators),
  ARRAYTOTEXT/VALUETOTEXT (concise/strict, errors
  as code text) and volatile RANDARRAY — 7
  functions, KNOWN_FUNCTIONS 454→461, both engines;
  SUMX*/NUMBERVALUE LibreOffice-verified both
  directions, the other three preserved through
  LibreOffice conversion (it reads them #NAME?).
  Detail: `docs/planning/phase46/P46-OFFICE.md`.
## Phase 46 (2026-12-17)
- P46-EXTRACT-RAG: search folds eighty-six renamed places
  (Roma/Munchen/Kobenhavn/Salonika/Elisabethville/
  Singapura/Hankow/Pusan/Jodhpore/Haora/Dorjiling/
  Mogadiscio…), thirty-five food transliterations
  (suji/moong/tanduri/khakhra/hummous…), eighty-six Indian
  acronyms (CPCB/NGT/CSIR/GSI/IIIT/DGCA/NCLAT/CBI/PMGSY/
  BCCI…) and 123 joined compounds (schoolbus/timetable/
  storeroom/doorbell/pavbhaji/dalmakhani/garammasala…),
  prefilter-spelled both ways (real-Chroma probe 46/46).
  Extraction states recipe fat/video, movie/TV/book/course/
  event/product/software/dataset/video/audio/music/game/
  service/organisation/person/review/claim fields as
  published (links stated, never fetched; family/body/
  gender/tax facts stay unstated), FAQ/QA author/date/
  upvotes provenance, ItemList published positions/order,
  HowTo section/tip/direction/supply cost, open-dialog and
  download filename/language/type honesty, and DC/
  scholarly metadata identity (PMID/PMCID, DC audience/
  provenance/coverage, PRISM/EPrints spellings, official
  address, expiration). Labelled-entry (100 labels) and
  bank-statement (2026.01.01/01-01-2026/weekday/ordinal)
  chunks repeat their heading; citations fold the new
  spellings normalized, never exact. Counts 729/4/0
  unchanged; detail:
  docs/planning/phase46/P46-EXTRACT-RAG.md.
## Phase 46 (2026-12-17)
- Automation/agent: project create, snapshot import (key in
  the `X-Idempotency-Key` header), task, member grant,
  plan-item create and pack-to-chat exactly-once (one claimed
  intent, pre-effect refusals, exact text shown once, stored
  replays secret-scrubbed); glossary save, handoff and grill
  finish no longer append duplicate versions per retry, and
  concurrent saves serialise into unique sequential versions
  on one artifact; a produce that refuses while holding the
  project write lock now rolls back instead of deadlocking
  the claim release for 60 s and wedging the intent at
  `running`; membership/task writes lock the project row
  against deletion races. No model spend lives in this
  family, so no budget reservation is taken. Detail:
  `docs/planning/phase46/P46-AUTO-AGENT.md`.
## Phase 46 (2026-12-17)
- UI round 39 (Design/Poster/Data unseen-state honesty):
  failed guide checks, preview refreshes, saved-poster and
  picture refreshes keep what is shown, labelled "may be out
  of date", instead of wiping to fake-empty/fake-clean;
  malformed guide/poster/data/stats rows render plainly;
  poster save/open/download and data run/insert never claim
  success on an empty answer; a picture decoded after the
  page changed no longer lands on the new poster; Load cannot
  race a starting data run; edited brief/operations label the
  shown preview/results as the earlier words'. New setting
  "Design preview opens at" (176 settings). Mobile:
  Design/Poster/Data controls, Data checkbox labels and
  Poster/Design summaries floored at 44px on coarse pointers.
  Detail: `docs/planning/phase46/P46-UI39.md`.
## Phase 46 (2026-12-17)
- Creative/everyday no-AI: bamboo baskets from poles, a
  scrap (raddi) sale by weight (paper/plastic/iron), steel
  utensils bought by weight, a kulfi batch from mix,
  mushroom bags at the entered harvest, saplings with
  guards at the entered survive rate, purifier service
  over a year and umbrella stock less damaged pieces —
  eight new everyday tools on the existing text/agent/UI
  surfaces, exact Decimal/paise, plain refusals, no live
  rate invented (9 new tests, neighbours 167 passed,
  Chromium probe 12/12). Detail:
  `docs/planning/phase46/P46-CREATIVE.md`.
## Phase 46 (2026-12-17)
- Performance/stress: calendar reminder re-ticks no longer run
  two SELECTs per due reminder every minute (200 due events:
  401 SELECTs/~330 ms per re-tick -> 2 SELECTs/~15 ms, batched
  dedup lookup, fired count exact); the file event-trigger
  fingerprint walk (320-403 ms, 0 event-loop ticks on a
  5,000-file tree) runs in a thread instead of freezing chat
  and phone polls every 30 s tick; email trigger fingerprint
  4 -> 2 queries without loading message bodies, calendar
  fingerprint selects only the columns it reads. First-load
  unchanged 441,347 B gz. Detail:
  `docs/planning/phase46/P46-PERF.md`.

## Phase 45 (2026-12-17)
- Seam-2 fix: Files keyboard focus is preserved across a
  reload — the inert freeze no longer drops focus to the page
  body; the same file's row (or the labelled stale row on
  failure, Retry when the pager is disabled under focus)
  regains focus once the new view lands, without stealing
  focus moved elsewhere during the load (tabs 406 PASS,
  smoke 155 PASS). Detail: `docs/planning/phase45/P45-SEAM.md`
  addendum.
- Seam fixes: OpenAPI pins re-based to the Phase 45 spec
  (notebook idempotency_key schema, +5,560 B served; paths
  2,334 / tables 184 unchanged, structural diff vs Phase 44
  verified); Files stale rows are frozen (inert) and dimmed
  while a new view loads, so actions no longer land on the
  old view during a scope/search reload (smoke Files cluster
  green again, 154 PASS; tabs stream-render p95 10.3 ms
  quiet). Detail: `docs/planning/phase45/P45-SEAM.md`.
- Spreadsheet: the engineering conversions — the
  12 base conversions (BIN2DEC…OCT2HEX, two's
  complement, places rules), CONVERT (full unit
  table with metric/binary prefixes and affine
  temperature), COMPLEX and the IM* complex family
  (IMABS…IMSQRT, IMDIV included; IMQUOTIENT/IMCOTH
  calculate in Sangam only) — 41 functions,
  KNOWN_FUNCTIONS 413→454, both engines,
  LibreOffice-verified both directions. Detail:
  `docs/planning/phase45/P45-OFFICE.md`.
- Search/extraction: renamed places continued (old Indian
  spellings Surrat/Dvaraka/Beekaneer/Oodypore/Jessulmer/
  Umritsar/Loodianah/Umballa/Paniput/Mirut/Allygurh/
  Goruckpore/Jhansee/Indoore/Bhopaul/Rutlam/Boorhanpoor/
  Reewah/Gya/Bhaugulpore/Durbhunga/Pooree/Sumbulpore/
  Dibrooghur/Madura/Velore/Sikandarabad/Nelloor/Goontoor/
  Kurnul/Cottayam/Dhulia/Bhir, Cabool/Candahar, Athina/
  Milano/Napoli/Venezia/Firenze/Torino/Genova/Lisboa/
  Sevilla/Cordova/Wien/Geneve/Bruxelles/Antwerpen/Brugge/
  Helsingfors/Christiania/Moskva/Pressburg/Bucuresti/
  Beograd/Agram/Laibach/Titograd/Leopoldville/Tananarive/
  Habana/Chuquisaca), food transliterations, Indian
  everyday acronyms (IRDAI/TRAI/NPCI/GSTN/CBDT/CBIC/CAG/
  NITI/BARC/CTET/KVS/NVS/NIOS/IGNOU/NSDL/CDSL/HUDCO/IRFC/
  NTPC/IOCL/HPCL/BPCL/NALCO/MTNL/BSNL/PGIMER/NIMHANS/ICMR/
  IISER/IISC/CIBIL/PMKISAN/PMJJBY/PMSBY/PMUY/PMFBY/NRLM/
  JJM/DMRC/MMRDA/CIDCO/MHADA/DDA/RERA/PFRDA/IBBI/NCLT/NHB/
  RVNL) and joined/spaced compounds folding; details
  collapsed/expanded honesty, table summary, image
  longdesc stated as a link never fetched, FAQ suggested
  answers labelled suggested, structured recipe/how-to/
  movie/product/review fields, labelled-entry/bank-
  statement chunk context; citation folding normalized,
  never exact. Detail:
  `docs/planning/phase45/P45-EXTRACT-RAG.md`.
- Automation/agent: notebook create, source add, saved-
  transform, note, from-chat, save-as-note, extract-section
  and transform-library seed exactly-once (one claimed intent,
  pre-effect refusals, exact text shown once, stored replays
  secret-scrubbed); the best-effort default-transform model
  spend inside source add is worst-case budget-reserved — a
  corrupt/hard-stopped cap skips the spend while the source
  still lands, and a local model is never cap-refused;
  URL-source dedupe, library seed and extract-section
  serialise instead of racing (extract of an already-extracted
  section refuses plainly), and note-index rebuilds no longer
  interleave. Detail:
  `docs/planning/phase45/P45-AUTO-AGENT.md`.
- UI round 38 (Library/Files/Code unseen-state honesty):
  failed prompt search, catalogue search, files browse and
  code tree/debt/workspace reloads keep shown content labelled
  "may be out of date" instead of wiping to fake-empty;
  malformed prompt/catalogue/file/debt/tree rows render plainly;
  prompt Cancel and debt Resolve ask before discarding typed
  words; model-help buttons disable together (no double-spend),
  git commit/PR buttons cannot double-submit, human-editor
  Open/Save/Run cannot race. New setting "Files open sorted by"
  (175 settings). Mobile: small buttons, Library/Files/Code
  controls, Code checkbox labels and Files summaries floored at
  44px on coarse pointers. Detail:
  `docs/planning/phase45/P45-UI38.md`.
- 8 new no-AI everyday tools (clay pots, notebook bundle,
  cycle repair, milk packets, invitation cards, seed
  packets, vegetable crates, soap bars) — exact Decimal/paise
  arithmetic on user-entered rates, plain refusals
  (including no live milk/vegetable price, no fair-repair
  judgement and no known sprout rate), agent exposure for
  all eight (password maker still excluded).
  Detail: `docs/planning/phase45/P45-CREATIVE-EVERYDAY.md`.
- Performance/stress: the 15 s ops poll no longer sleeps
  100 ms on the event loop (CPU measured once, then
  non-blocking since-last-poll average; snapshot in a thread —
  host_resources median 100.8 → 0.1 ms); an approved skill
  script no longer freezes the whole app for its runtime
  (subprocess off the event loop, same 60 s timeout/capture —
  0 → ~50 event-loop ticks during a 0.5 s script); calendar
  listing and the every-minute reminder loop SQL-prefilter
  instead of loading every event ever made (5,030 → 30 rows,
  ~130-260 → 9-16 ms on the fixture, identical occurrences,
  reminder exactly-once preserved). Detail:
  `docs/planning/phase45/P45-PERF-STRESS.md`.
- Docs accuracy (P45-DOCS) vs the Phase 44-close tree:
  ARCHITECTURE §12.1/§15 latest milestone Phase 43 → 44,
  catalogue row 46 → 47 entries, coverage/evidence/UI/
  runbook/frozen-audit/repo-coverage pointers, notices
  through Phase 44 + Phase 44 batches row, register
  Phase 18–44, root DESIGN UI37 rounds 17–37, docs/DESIGN
  re-read. Detail: `docs/planning/phase45/P45-DOCS.md`.
- Phase 45 COMPLETE (2026-12-17): engineering conversion
  formula parity in both engines (454 functions,
  LibreOffice round-trip), extraction/search depth,
  notebook exactly-once + budget reserve, UI round 38 +
  files-default-sort setting (175 settings) + Files
  stale-row inert/focus-restore seam fixes, 8 everyday
  tools, ops-poll/skill-run off event loop + calendar
  SQL prefilter, docs accuracy. Milestone 8,727
  passed-equivalent / 0 genuine / 112 skipped of 8,864
  reconciled in 24 sections + integration 42/42 (no
  single green full run claimed); tabs 406 + smoke 155
  PASS. Shape 1,329 routes / 111 modules / 184 tables /
  Alembic 68 / 157 JS / 648 test files (642 top-level) /
  29 tabs / 65 tools / 46 step types / 175 settings /
  49 tokens / 20 artwork / 68 variants / 179 icons /
  46 skills / lazy 102/1,281 / first-load 441,473 B gz
  (re-measured at Phase 46 P46-DOCS; the 441,347 B
  figure predated the seam CSS). Counts 729/4/0. Phase
  38 pushed `5152b7be` and pulled; Phase 39–45 local
  only in this tree; push till Phase 44 instructed 2026-12-17 and running separately, its result not claimed here.
  QR pairing works on a real phone; laptop chat +
  mobile-quality retests pending, neither claimed
  fixed/perfect. Detail: RESUME.md Phase 45 COMPLETE
  section.

## Phase 44 (2026-12-17)
- Spreadsheet: the database family (DAVERAGE/DCOUNT/
  DCOUNTA/DGET/DMAX/DMIN/DPRODUCT/DSTDEV/DSTDEVP/
  DSUM/DVAR/DVARP, with computed criteria evaluated
  per record) and the matrix family (MMULT/
  MINVERSE/MDETERM/MUNIT, spilling) — 16 functions,
  KNOWN_FUNCTIONS 397→413, both engines,
  LibreOffice-verified both directions. Detail:
  `docs/planning/phase44/P44-OFFICE.md`.
- Search/extraction: renamed places continued (Maharashtra/
  Gujarat/Rajasthan/Punjab/Haryana/Uttarakhand/Bihar/Bengal/
  Assam/Kerala/Tamil old names, Bangladesh renames, Tiflis/
  Erivan/Frunze/Stalinabad/Tsaritsyn, Kyiv/Kharkiv/Odesa/
  Lviv, old China spellings, Danzig/Breslau/Konigsberg/
  Reval/Wilno/Cracow/Praha/Warszawa), food transliterations,
  Indian everyday acronyms (IMPS/RTGS/MICR/TCS/HSN/CIN/ROC/
  MCA/UGC/AICTE/NAAC/NTA/CUET/CLAT/ICDS/NHM/NHAI/FCI/NABARD/
  SIDBI/DRDO/ONGC/BHEL/EPFO/PMAY/APY/IDV/NCB/RRB/IBPS/VPA/
  NACH/ECS) and joined/spaced compounds folding; DC/scholarly
  metadata identity (contributor/format/identifier/type,
  book/series/edition, abstract/fulltext links stated never
  fetched, report institution/patent country), multi-image
  figures, dl>div definition structure, disabled fieldset/
  option/optgroup and option value/label honesty, structured
  job/course/book/dataset/person/organisation fields,
  labelled-entry/bank-statement chunk context; citation
  folding normalized, never exact. Detail:
  `docs/planning/phase44/P44-EXTRACT-RAG.md`.
- Automation/agent: custom-agent create, import, duplicate and
  diary exactly-once (one claimed intent, pre-effect refusals,
  exact text shown once, stored replays secret-scrubbed); share
  rotate mints one token per intent and a replay cannot re-show
  or kill the shown link; knowledge-source attach, import/
  duplicate name allocation and agent version bumps serialise
  instead of racing; concurrent message annotate upserts one
  row instead of 500-ing the loser; crew worker saves no longer
  fall back to a stale last-writer-wins overwrite. Detail:
  `docs/planning/phase44/P44-AUTO-AGENT.md`.
- UI round 37: Calendar/Email/Automations unseen-state honesty
  (failed calendar navigation keeps the shown period labelled,
  malformed rows normalised everywhere, email connect retry
  retests the saved account instead of duplicating it, toolbar
  siblings disable together, automations refresh/history keep
  shown cards labelled with retry), calendar default-view
  setting (settings 173→174), mobile 44px calendar/email/
  automation targets at 360/390/430.
  Detail: `docs/planning/phase44/P44-UI37.md`.
- 8 new no-AI everyday tools (roti batch, chai cups,
  paneer batch, dung cakes, handloom sarees, ration kit,
  cooler water, dry-fruit boxes) — exact Decimal/paise
  arithmetic on user-entered rates, plain refusals
  (including no live ration price or entitlement), agent
  exposure for all eight (password maker still excluded).
  Detail: `docs/planning/phase44/P44-CREATIVE-EVERYDAY.md`.
- Performance/mobile/stress: the Runs tab's 5 s crew-detail poll
  (every worker's result + diff, re-rendered each tick) now
  revalidates by ETag — unchanged crew answers 304/0 B, the
  render and review-note drafts stay untouched, and the poll is
  single-flight on slow links. Every conditional poll answer
  (settings, approvals, plan, background turns, runs, monitor,
  data-analysis, media jobs, crew) is serialised once instead of
  twice (~a third less CPU per answer and per 304). The static
  gzip cache compresses each file exactly once under concurrent
  cold load with exact byte accounting (it double-counted
  1.9–2.9 MB per 0.85 MB held, evicting early and re-paying
  level-9 compression on warm reloads). Ops strip is
  single-flight and skips identical repaints; `max-age`/SWR
  declined again (freshness after a pull outranks one 304
  request). First-load unchanged 440,908 B gz. Detail:
  `docs/planning/phase44/P44-PERF-STRESS.md`.
- Docs accuracy (P44-DOCS) vs the Phase 43-close tree:
  ARCHITECTURE shared modules 32→33 (`settings_core.js`
  row + lazy-schema note) and extension paragraph 41→49
  theme tokens with current group counts, §12.1 Phase 42
  milestone restored in sequence, TEST_EVIDENCE head
  Phase 34→39 close-record label, repo-coverage standing
  limits (QR pairing works on a real phone; tiny local
  model live-tested; online providers/engines/Docker
  still unexercised), coverage snapshot push-clause
  de-duplicated + link-device retest truth, extension
  CONTRACT settings pipeline names the `settings_core.js`
  regeneration step, docs/DESIGN re-read. Shape
  unchanged: 1,329 `/api` routes, 111 route modules, 184
  tables, 636 test files (630 top-level), 157 frontend
  JS, 173 settings, first-load 440,908 B gz, counts
  729/4/0. Phase 38 is on GitHub (`5152b7be`) and pulled;
  Phase 39–43 local only. Detail:
  `docs/planning/phase44/P44-DOCS.md`.

## Phase 43 (2026-12-17)
- Spreadsheet: SUBTOTAL/AGGREGATE (filtered totals,
  hidden-row and nested-subtotal rules,
  ignore-errors array form), AMORDEGRC/AMORLINC
  (French depreciation, closing the P42 leftover),
  ISERR/ERROR.TYPE — 6 functions, KNOWN_FUNCTIONS
  391→397, both engines, LibreOffice-verified both
  directions; ROW/COLUMN of a range returns its
  numbers as an array and error literals parse as
  error values. Detail:
  `docs/planning/phase43/P43-OFFICE.md`.
- Search/extraction: renamed places continued (MP/
  Gujarat/Rajasthan/UP/Goa old names, Stalingrad/Batavia/
  Kampuchea/Byzantium/Edo/Canton), food transliterations,
  Indian everyday acronyms (HSRP/RAC/UAN/ESIC/CGHS/BPL/
  EWS/OBC/GSTIN/NOC/CKYC/NPA/KCC/MGNREGA/PDS/PHC/CHC/IPD/
  NICU/EEG/USG/CBC/LFT/KFT/TSH/PMJAY; longest acronym
  phrase matches first so GST cannot break GSTIN) and
  joined/spaced compounds folding; scholarly/DC metadata
  identity (arXiv/patent/report/dissertation/coverage/
  relation/source/author institution), image-map area
  links in markdown, `<menu>` list structure, checkbox/
  radio value + unlabelled state, structured course/
  product/restaurant fields, labelled-entry/bank-
  statement chunk context; citation folding normalized,
  never exact. Detail:
  `docs/planning/phase43/P43-EXTRACT-RAG.md`.

- Automation/agent: project spec create, chain converge, bug
  create/fix/verify and idea create/advance exactly-once (one
  claimed intent, pre-effect refusals, one chain mutation per
  pipeline shared with engineering routes); a verified bug can
  no longer be flipped by a later verdict; test-command output
  secret-scrubbed at the source; Windows backslash test-command
  paths split correctly; deferred-approval decisions apply
  exactly once under a lock; weaker-model draft repair for
  numeric ids, cased/hyphenated step types and string configs
  (drafts still never saved or activated). Detail:
  `docs/planning/phase43/P43-AUTO-AGENT.md`.
- UI round 36: Analytics/Setup presets/Workspace presets honesty
  (failed refresh keeps shown usage labelled, failed re-preview
  keeps the earlier preview, apply/undo refresh failure named,
  preset load retry), usage-screen default-range setting
  (settings 172→173), mobile 44px analytics controls.
  Detail: `docs/planning/phase43/P43-UI36-CUSTOM.md`.
- 8 new no-AI everyday tools (samosa batch, kite batch,
  leaf plates, broom batch, cotton wicks, jute bags,
  metro card, filter candle) — exact Decimal/paise
  arithmetic on user-entered rates, plain refusals
  (including no live metro fare), agent exposure for all
  eight (password maker still excluded). Detail:
  `docs/planning/phase43/P43-CREATIVE-EVERYDAY.md`.
- Performance/mobile/stress: the full settings schema (labels,
  descriptions, categories for 172 settings) no longer loads on
  first paint — a generated eager core (defaults, validation,
  keys, output styles) replaces it and the schema loads with
  the Settings page; first-load 452,886 -> 440,586 B gz
  (headroom 2,114 -> 14,414 B, budget unchanged, same request
  count). Phone polls (data-analysis, motion, chat background,
  approvals) are single-flight on slow links instead of stacking
  overlapping requests. Crew reruns are exactly-once per worker
  (no two agents in one worktree) and rerun spend increments
  atomically instead of overwriting from a stale row. Detail:
  `docs/planning/phase43/P43-PERF-MOBILE-STRESS.md`.
- Docs accuracy (P43-DOCS) vs the Phase 42-close tree:
  runbook head + link-device status (QR pairing works on a
  real phone; mobile-quality/laptop chat retests pending)
  and repo-coverage pointer now Phase 39–42 local only,
  README + docs/DESIGN line-spacing truth (`lineHeight`
  shipped since P38-CUSTOMIZE, no longer "no choice yet"),
  root DESIGN UI34-before-UI35 seam de-duplicated,
  coverage snapshot Phase 42 clause added. Shape
  unchanged: 1,329 `/api` routes, 111 route modules, 184
  tables, 630 test files (624 top-level), 172 settings,
  first-load 452,886 B gz, counts 729/4/0. Phase 38 is on
  GitHub (`5152b7be`) and pulled; Phase 39–42 local only.

## Phase 42 (2026-12-17)
- Spreadsheet: bond-coupon family (PRICE/YIELD,
  COUP*, DURATION/MDURATION, ACCRINT/ACCRINTM,
  ODDF*/ODDL*, PRICEDISC/YIELDDISC/PRICEMAT/
  YIELDMAT — 20 functions, KNOWN_FUNCTIONS
  371→391) — both engines, LibreOffice-verified
  both directions (ODDF* preserved there but not
  calculable; documented Excel structure used).
- Search/extraction: renamed places continued, river/food
  transliterations, network/app/medical acronyms and
  joined/spaced compounds folding; citation
  volume/issue/pages/ISSN/ISBN/publisher/section
  metadata, video chapter/description/default track
  honesty, structured vehicle/book/person/event/software/
  medical/place fields, agenda/day/diary/chat/timeline
  chunk context; citation folding normalized, never exact.
- Automation/agent: group-chat turn/redo, podcast
  create/script, typed-decision ask/photo, two-axis code
  review, media-graph run and engineering
  create/advance/chain run/review/fix/finish exactly-once
  with worst-case budget reserve before the claim and CAS
  transitions; local/free models never cap-refused through
  the single-call helper; secret-scrub siblings closed
  (group/podcast/typed/engineering error text). Detail:
  `docs/planning/phase42/P42-AUTO-AGENT.md`.
- UI round 35: Learn/Image/Budgets honesty (progress/scope
  failures named, typed milestone/vary words kept, re-run
  fires once, 0 budget cap is a cap), code-lines-wrap
  setting (172 settings), mobile 44px at 360/390/430px.
  First-load 452,886 B gz; counts 729/4/0; local only.
- 8 new no-AI everyday tools (banana dozen, papad packs,
  idli plates, panipuri plates, masala packets, rakhi
  batch, bangle sets, mango crate) — exact Decimal/paise
  arithmetic on user-entered rates, plain refusals, agent
  exposure for all eight (password maker still excluded).
- Performance/stress: web search with no provider key is
  bounded by one 10 s deadline (was 23 s worst, p50 10.4 s to
  fail), slow failures fail fast plainly for 60 s, concurrent
  identical searches share one upstream request;
  `/openapi.json` generates exactly once and repeats serve
  cached bytes/gzip with ETag/304 (schema byte-identical for this batch alone);
  data-analysis run poll and motion watcher revalidate by
  ETag.
- Docs accuracy (P42-DOCS) vs the Phase 41-close tree:
  ARCHITECTURE tree diagram (32 shared modules, 624 test
  files / 618 top-level) and §12.1 supersedes pointer,
  root DESIGN UI34 clause + message spacing, docs/DESIGN
  re-read, coverage snapshot push clause de-duplicated.
  Shape unchanged: 624 test files (618 top-level), 171
  settings, first-load 452,594 B gz, counts 729/4/0.
  Phase 38 is on GitHub (`5152b7be`) and pulled; Phase
  39–41 local only. QR pairing works on a real phone;
  laptop chat and mobile-quality retests still pending.
- Milestone: 8,563 passed-equivalent / 0 genuine / 112
  skipped of 8,700 collected, reconciled in 24 sections +
  integration (raw 8,558 passed / 30 failed / 112 skipped:
  25 known virtual-adapter LAN environment failures + 4
  seam failures fixed and delta-verified + 1 split-run
  artifact proven standalone; no single green full run
  claimed); browser tabs 406 PASS + smoke 155 PASS, gates
  green. Shape: 630 test files (624 top-level), 172
  settings, first-load 452,886 B gz; counts 729/4/0.
  Phase 38 pushed `5152b7be` and pulled; Phase 39–42
  local only, no push.

## Phase 41 (2026-12-17)

- Spreadsheet: distribution family + DOLLAR/FIXED (75
  functions, KNOWN_FUNCTIONS 296→371) — both engines,
  LibreOffice-verified both directions.
- Search/extraction: renamed places, acronyms,
  transliterations/compounds folding; extraction honesty;
  citation folding normalized, never exact.
- Automation/agent: trigger/integration/budget
  exactly-once, complete_text spend-family budget gates,
  CAS transitions.
- UI round 34: Studio/Polish/Notifications honesty,
  message-spacing setting (171 settings), mobile 44px.
- 8 new no-AI everyday tools (egg tray, tuition classes,
  coconut sale, rangoli powder, mehndi cones, agarbatti
  packs, diya batch, sugarcane juice).
- Performance: extension-registry fsync storm 168→0,
  disabled skill-pack re-enable bug fixed, startup
  deferral, ETag conditional polls, media settle
  exactly-once, crew worker merge.
- Milestone: 8,501 passed-equivalent / 0 genuine / 112 skipped of 8,640 collected (raw
  8,490/38/112: 25 virtual-LAN + 2 Ollama-environment + 11
  seam failures fixed and delta-verified); tabs 406 +
  smoke 155, gates green; counts 729/4/0.
- Final shape: 624 test files (618 top-level), 171
  settings, first-load 452,594 B gz, counts 729/4/0.
  Phase 38 is on GitHub (`5152b7be`) and pulled; Phase
  39–41 local only. QR pairing works on a real phone;
  laptop chat and mobile-quality retests still pending.

## Phase 40 (2026-12-17)

- Spreadsheet: regression family (SLOPE/INTERCEPT/
  CORREL/FORECAST/TREND/GROWTH/LINEST/LOGEST, COVAR
  family, STANDARDIZE, FISHER pair), hyperbolic and
  reciprocal trig, and the math/text tail (SQRTPI,
  FACTDOUBLE, MULTINOMIAL, SERIESSUM, COMBINA,
  PERMUTATIONA, ROMAN/ARABIC, BASE/DECIMAL, BIT*,
  UNICHAR/UNICODE) — both engines, LibreOffice-verified
  both directions, regression arrays spill.
- Search/extraction depth continued; automation/workflow
  create + AI-assist exactly-once with budget gate.
- UI round 33: Voice/Media/Teams honesty, phone floors
  completed, inspector panel width setting (170 settings).
- 8 new no-AI everyday tools; conditional polls (ETag/304)
  + hidden-tab guards, chart renderer lazy-loads.
- Milestone: 8,429 passed-equivalent / 0 genuine /
  112 skipped of 8,568 collected (raw 8,418/38/112: 25
  virtual-LAN + 2 Ollama-environment + 11 seam failures
  fixed); tabs 406 + smoke 155, gates green; counts 729/4/0.
- Whole-night A-to-Z testing: white box 1,329 operations
  0 server errors, black box 15 destinations 0 page
  errors, conditional/utilization/memory/performance/
  security/requirements measured; 3 defects fixed
  (rate limiter double-counted signed-in browser
  requests, limiter memory leak, over-long search query
  now a plain message).
- Live tiny local model (Ollama + qwen2.5:0.5b, 491 MB):
  A-to-Z 54 checks, 49 pass, rest explained; agent and
  automation runs now work on a local model, and a free
  local model is priced known-zero so a budget cap never
  refuses it.
- Final shape: 618 test files (612 top-level), 170
  settings, first-load 452,364 B gz, counts 729/4/0.
  Phase 38 is on GitHub (`5152b7be`) and pulled; Phase
  39–40 local only. QR pairing works on a real phone;
  laptop chat and mobile-quality retests still pending.

## Phase 39 (2026-12-16)

- Spreadsheet: classic financial/statistical tail
  (SKEW/KURT, DOLLARDE/FR, FVSCHEDULE, CUMIPMT,
  TBILL family and more) — both engines, LibreOffice-
  verified; IPMT type-1 first-period defect fixed.
- Search/extraction: renamed places continued,
  everyday acronyms, file-upload/link/caption/
  frontmatter honesty, structured fields stated.
- Image vary/upscale/inpaint/outpaint/edit/generate/
  rerun exactly-once with budget gate; no duplicate
  spend or attachment on retry.
- UI round 32: Email/Calendar unseen-state honesty.
  The "+" menu is the user's (Start-here/hidden),
  saved themes capture the tab bar, letter spacing,
  exact chat width; 168 settings.
- 8 new no-AI everyday tools (laundry, generator,
  tent hire, crochet, pickle, tractor, flour mill,
  borewell).
- Startup table-split deferral; email-send/ledger/
  hunt/team/crawl races claimed exactly once.
- Milestone: 8,344 passed-equivalent / 0 genuine /
  112 skipped of 8,481; tabs 406 + smoke 155; counts
  729/4/0. Phase 38 pushed 2026-12-16 (`5152b7be`) and
  pulled by the owner; Phase 39 local only.
- Late defect fixes (same evening, real laptop/phone
  evidence): Auto chat now falls back to a working/local
  model instead of dying on a dead online pick; plain
  one-line model box ('Key linked', capabilities one step
  deeper); calm composer with secondary controls behind
  More; chat history survives an upgraded database;
  background artwork everywhere (new Background shows
  setting, 169 settings). Phone: 44px touch targets,
  16px form text, calmer tab/Settings layout, artwork
  first-load −54%, warm reloads revalidate (304) instead
  of re-downloading, slower idle polling. QR pairing
  works on a real phone (2026-12-16); mobile quality and
  laptop chat retests still pending. Desktop-app
  end-stage requirement recorded; packaging gate stands.
  Delta: new tests 20 passed, neighbours 356 passed,
  tabs 406 + smoke 155, first-load 453,796 B gz, 610
  test files; counts 729/4/0.

## Phase 38 (2026-12-16)

- Spreadsheet: A-variants, MIRR/EFFECT/NOMINAL, DAYS360
  and omitted arguments — both engines, LibreOffice-
  verified.
- Search/extraction: date canonicals, renamed cities/
  festivals, finance acronyms, form phrases, cancelled
  events and structured fields stated honestly.
- Single-call actions exactly-once with budget gate
  (fit/distribution/code-graph/image/knowledge).
- UI round 31: Automations/Compare/Research unseen-state
  honesty. 8 new no-AI everyday tools (rent split, wage,
  tanker, spray, poultry, tailor, biogas, chit fund).
- Startup table-split deferral; cancel races conditional.
- Customization: see-through tab bar by default,
  line spacing/corners/heading/sidebar/message choices,
  Theme Studio 49 tokens, customizable composer with
  queue Put back, compact sidebar edge line, artifacts/
  documents/code in a side panel beside chat by default.
- Milestone: 8,267 passed-equivalent / 0 genuine / 112
  skipped of 8,404; tabs 406 + smoke 155; counts 729/4/0.
  Phase 36 pushed (`3f464983`); Phase 37–38 local only.


### Phase 38 P38-LOCAL-MODEL — local model usable again, plain errors (2026-12-16)

- Real-user defect (Abhishek, Phase 36 laptop copy): "local model
  unable to use give error". Reproduced here with a fake Ollama
  through the real no-API-key journey; four causes fixed.
- A proxy in the environment (VPN/corporate/dev tooling) silently
  hid every local engine — model list empty, chat raw connection
  error, cloud fine. Loopback now always bypasses the proxy
  (`NO_PROXY` repaired, including the bracketed `[::1]` entry that
  crashed httpx client construction).
- Ollama not running / model not downloaded now say so in plain
  words with the one next step (start Ollama, or download the model
  in Settings → Model Fit) instead of raw httpx errors.
- Auto-start finds Ollama in its standard Windows install folder
  even when PATH lacks it, and retries after a failed attempt
  instead of never.
- A free local model is never refused by a budget hard cap that
  paid calls already crossed — the no-money fallback always works.
- Counts stay 729/4/0; local only. Real Windows/Ollama retest
  pending his pull.

### Phase 38 P38-EXTRACT-RAG — date canonicals, renamed cities, form phrases, cancelled events (2026-12-16)

- Search now meets calendar dates in every spelling
  (`16/12/2026` = `16 December 2026` = `2026-12-16`,
  day-first; an impossible date matches nothing), renamed
  cities and festivals (`Bangalore`/`Bengaluru`,
  `Deepavali`/`Diwali`), unit-plural shortenings
  (`500 gms`), glued `60w`/`220v`, `kmph`/`mbps` spelled
  out, finance acronyms (`ITR`, `TDS`, `PF`, `SIP`,
  `2 BHK`), form phrases (`ph no`, `email id`, `std 10`,
  hall ticket/admit card) and compounds (`online`/
  `on line`, `upto`, `payslip`), with prefilter parity
  verified on real Chroma.
- Extraction states optgroup groupings (`Maharashtra:
  Pune, Mumbai`), `<output>` totals and del/ins edit
  dates; markdown image titles are kept as captions. A
  cancelled event now says so (status/attendance were
  dropped), offer validity/shipping, product colour/
  material/weight, job experience/education/skills,
  recipe nutrition panel, course workload/level,
  apartment bedrooms/amenities/pets, video author/views,
  software download/size and restaurant menu/reservations
  are stated as published. Headed blockquote/table and
  setext continuation chunks keep their heading.
## Unreleased — Phase 38 P38-TABBAR (2026-12-16)

- The tab bar is see-through by default: the strip (and the mobile
  topbar) blends with the paper/ink page and artwork instead of
  sitting on it as a solid bar; the active tab is a clear chip.
  43px strip and the other Phase 23 laws stand.
- Fully customizable in Settings → Appearance (Theme Studio →
  Tab bar): See-through / Solid bar / Soft colour tint, a Strength
  slider, live preview on the real strip, and Reset tab bar.
  Saved per user; the tint is capped so tab text stays WCAG AA in
  light, dark and high-contrast themes.
- Counts stay 729/4/0; local only.
## Phase 38 P38-CUSTOMIZE (2026-12-16)

- "Everything customizable" audit + gaps closed: line spacing
  (Compact–Extra roomy), corner style (Sharp/Soft/Round, hand-set
  Theme Studio corners still win), heading font, sidebar width and
  starts-open as per-user settings (was device-only), message
  times/pictures switches, separate daily-shloka switch.
- Theme Studio 41 → 49 colours (typing box, your messages, message
  box, floating panels, focus outline, scrollbar, delete button
  pair) with extended live AA contrast warnings. Settings
  135 → 143. Honest remaining-fixed list in
  `docs/planning/phase38/P38-CUSTOMIZE.md` — literal 100% not
  claimed.
## Phase 38 P38-COMPOSER — chat box fix + customizable (2026-12-16)

- Queued words are never discarded: Put back returns them to the
  message box; leaving a chat merges them into its draft.
- One send at a time while starting (no silent cancel, no
  suggestion-card double send); focus survives Send/Stop swap.
- Send is quiet and honestly named while empty, still clickable;
  send-key hint and mobile enterkeyhint match the real setting.
- Message box customizable in Settings → Chat & Composer, live,
  persisted, resettable: size, placeholder words, see-through
  (Solid/Soft/Clearer, AA at every choice), tint, spacing,
  corners, and show/hide for Attach/Sources/Mode/Tools/Tune/
  Background/Temporary/Activity/size counter. Defaults keep the
  compact 131px composer. Counts stay 729/4/0; local only.

### Phase 38 P38-OFFICE — A-variants, MIRR/EFFECT/NOMINAL, DAYS360, omitted arguments (2026-12-16)

- The A-variants calculate in the grid and on the server
  alike: AVERAGEA, MAXA, MINA, STDEVA, STDEVPA, VARA,
  VARPA — text and TRUE/FALSE count, empty cells do not,
  exactly as in Excel.
- MIRR, EFFECT and NOMINAL (EFFECT's inverse) and
  DAYS360 (US and European methods) calculate too.
- Omitted arguments work everywhere Excel allows them:
  `TEXTSPLIT(text,,";")`, `SUM(1,,2)`, `IF(TRUE,,5)` —
  an omitted slot reads 0 / FALSE / "" as the function
  asks, and an omitted LAMBDA argument reads ISOMITTED.
- Excel/ODS spellings verified by converting real files
  both ways with LibreOffice, omitted slots included.
- Counts stay 729/4/0; local only.

### Phase 38 P38-AUTO-AGENT — single-call actions run exactly once (2026-12-16)

- Benchmarking or batch-running a model, running an eval
  dataset, a visitor message on your embed widget, generating
  a guided tour or domain labels, editing/describing/captioning
  an image, asking a grounded question and saving a web page
  now run exactly once per tap: a double-click or a lost
  response retried by hand shows the original result with
  plain "not run again" words instead of spending the model
  (or your widget's daily cap) again, and a hard-stopped
  budget refuses these too.
- Stored prompts, replies, tour notes and image recipes are
  secret-scrubbed, so a model echoing a labelled credential
  persists nowhere.
- Counts stay 729/4/0; local only.
### Phase 38 P38-CREATIVE-EVERYDAY — eight no-AI everyday tools (2026-12-16)

- Room rent split by days stayed (shares add back to the
  rent to the paisa), maid/cook monthly wage less absent
  days, water tanker count and cost, spray chemical from
  the entered label dose (never a recommended one),
  poultry feed bags and cost, tailor cloth plus stitching,
  biogas from the entered yield, and chit-fund instalment,
  winner amount and dividend.
- Every rate, price, dose and yield is the user's own
  entered number; plain refusals where a tool would
  mislead (absent days above working days, a dose that
  looks like a typing slip, an auction discount as large
  as the whole chit).
### Phase 38 P38-PERF-STRESS — faster startup, cancels that stick (2026-12-16)

- Sangam opens lighter: email, ledgers, hunt campaigns, team
  pipeline and run guardrails (268 KB) no longer load before
  the first screen — measured import CPU median 1.946 -> 1.830 s
  and peak memory -1.5 MB, interleaved A/B. Same screens, same
  tables, same API.
- Cancelling a running crew now actually cancels it (the
  request was being silently lost), and a late cancel can no
  longer be overwritten by a finishing crew, agent run,
  workflow or background reply — whichever of cancel/finish
  lands first is the truth the record keeps.
- Counts stay 729/4/0; local only.


- Phase 38 P38-UI31 (2026-12-16): UI round 31 — Automations,
  Compare and Research tell the truth in unseen states: typed
  trigger/integration/plan words are never silently discarded,
  a scope list that cannot load holds the save instead of
  widening it, creates/deletes fire once, earlier-run results
  are labelled, late results cannot land on a newer run or job,
  and failed loads keep what is shown with retry in place.
  Counts 729/4/0, local only.
### Phase 38 P38-DOCS — docs accuracy vs Phase 37-close tree (2026-12-16)

- Re-measured shape confirmed (1,329 routes, 590 test files
  (584 top-level), lazy 102/1,281 (37 eager), first-load
  448,751 B gz, 1,577 commits at base, counts 729/4/0,
  reference 95, credits A1–A130); 8 stale groups fixed:
  RESUME head push state (Phase 36 pushed, remote `3f464983`;
  Phase 37 local), README Phase 37 clause, ARCHITECTURE
  §15/§12.1/shape to Phase 37, DESIGN round ranges to UI30,
  docs/* heads to Phase 37 close, notices Phase 37 row,
  register/credits/docs/DESIGN re-verified, AGENTS size.
  Drift pin rolled. Pairing not claimed, pull unconfirmed.
  See `docs/planning/phase38/P38-DOCS.md`.
### Phase 38 P38-SIDEBAR-BORDER — compact sidebar edge line (2026-12-16)

- The line between the sidebar and the main panel no longer turns
  into a thick marigold bar when the mouse touches it: the resize
  strip stays invisible, hover shows only a faint 2px pencil line,
  and the calm marigold line appears only while actually dragging
  (or keyboard-focusing) the edge. Grab area and resize cursor are
  unchanged; phones are unaffected.
- New Appearance setting "Sidebar edge line" (Soft / Hidden /
  Clear, default Soft) — persisted and resettable like every
  setting. Counts stay 729/4/0; local only.

### Phase 38 P38-ARTIFACT-PANEL — side panel beside chat (2026-12-16)

- Artifacts, documents, code and chat files opened from the
  conversation now open in a side panel beside the chat by default
  (chat stays usable, draft untouched) instead of replacing it;
  on phones the panel is a sheet over the chat with Close + Esc.
- The panel divider drags and resizes by keyboard (30–70%);
  plain Appearance settings choose side (right/left), width and
  default open mode (side panel / full tab), persisted and
  resettable, applied live. Research:
  docs/planning/phase38/P38-ARTIFACT-PANEL.md.

## Phase 37 (2026-12-16)

- Spreadsheet: dotted spellings (STDEV.S/P, RANK.EQ,
  PERCENTILE.INC/EXC…), YEARFRAC all bases, TEXTSPLIT,
  bounded ReDoS-safe REGEXTEST/EXTRACT/REPLACE, honest
  volatile RAND — both engines, LibreOffice-verified.
- Search/extraction: period adverbs, degree acronyms,
  markdown autolinks, lettered lists, form constraints and
  rating scales stated honestly; real-Chroma parity.
- Learn actions exactly-once with budget reserve before
  claim; PBL conditional transitions; secret scrubbing.
- UI round 30: Documents/Motion/change-review unseen-state
  honesty. 8 new no-AI everyday tools (tiffin, coffee,
  resin, drip, library, baggage, barcode, cron).
- Startup deferral (RSS −1.0 MB measured); durable-task
  transitions conditional exactly-once.
- Milestone: 8,202 passed-equivalent / 0 genuine / 112
  skipped of 8,314; tabs 406 + smoke 155; counts 729/4/0.

### Phase 37 P37-OFFICE — modern formula spellings, YEARFRAC, TEXTSPLIT, REGEX, RAND (2026-12-16)

- The modern dotted spellings calculate in the grid and
  on the server alike: STDEV.S, VAR.P, MODE.MULT,
  RANK.AVG, PERCENTILE.EXC, CEILING.MATH, ISO.CEILING,
  NETWORKDAYS.INTL/WORKDAY.INTL and their family, plus
  YEARFRAC (all five bases) and TEXTSPLIT with spill.
- REGEXTEST, REGEXEXTRACT and REGEXREPLACE calculate
  on a bounded engine built for Sangam: a pattern you
  type can never hang the sheet, however it is written.
- RAND and RANDBETWEEN are honestly random: a fresh
  draw every time the sheet recalculates, never a
  frozen pretend value.
- Excel/ODS spellings verified by converting real
  files both ways with LibreOffice; formulas it cannot
  calculate yet are named in the export note.
- Counts stay 729/4/0; local only.


### Phase 37 P37-EXTRACT-RAG — period adverbs, degree acronyms, markdown autolinks, lettered lists, datalist/constraints (2026-12-16)

- Search now meets period adverbs (`every day`/`daily`,
  `every week`/`weekly`, `hourly`/`per hour`), glued
  `500rs`/`rs500`/`2l`, degree and country acronyms
  (`B.Tech`, `MBA`, `USA`), address shortenings (`inst`,
  `extn`, `blk`, `flr`), compass/pincode/cannot compounds,
  `kWh`/`kilowatt hour`, cubic units and `sl no`/`ref no`,
  with prefilter parity verified on real Chroma; canonical
  prefilter spellings (`1.5 hours` -> `90 minutes`) are no
  longer starved by variant terms.
- A markdown autolink (`<https://...>`, `<help@example.com>`)
  is a link instead of vanishing; reference images keep
  their alt text and are images, and link titles are kept.
  Lettered/roman ordered lists keep their published labels
  (`A.`/`iii.`) instead of renumbering to `1.`.
- Datalist options (cap stated with its true total) and
  input required/min/max/placeholder/help are stated form
  lines; a ClaimReview rating states its scale (`2 / 5`)
  and claim source, and dropped published structured fields
  (article modified/keywords/dateline, recipe
  protein/category/cuisine/diet, book edition, course
  instructor, person alumni/knows-about, organisation
  employees/slogan, movie genre, HowTo estimated cost) are
  kept. A headed code fence's continuation chunks keep the
  fence and its language; WHATWG charset labels
  (`gb-18030`, `windows-932`, `iso-ir-100`) decode as
  browsers decode them.
- Counts stay 729/4/0; local only.
### Phase 37 P37-AUTO-AGENT — Learn runs exactly once (2026-12-16)

- Starting a lesson, outline, quiz, roundtable, slides,
  scenario, interactive activity or project — and asking
  the tutor for feedback or a milestone review — now runs
  exactly once per tap: a double-click or a lost response
  retried by hand shows the original result with plain
  "not run again" words instead of spending the model
  again, and a hard-stopped budget refuses Learn too.
- Project milestones submit and review exactly once;
  two reviews of the same milestone cannot both spend or
  overwrite each other.
- Offline eval scoring no longer creates a duplicate run
  on retry, and supplied replies are stored secret-scrubbed.

- Phase 37 P37-UI30 (2026-12-16): UI round 30 — Documents, Motion and change review tell the truth in unseen states: template picks ask before replacing typed work, renders/creates/deletes/exports fire once, results from earlier words are labelled, failed checks retry in place, and review choices are never silently reset. Counts 729/4/0, local only.

### Phase 37 P37-CREATIVE-EVERYDAY — tiffin, coffee, resin, drip, library, baggage, barcode, cron (2026-12-16)

- Eight no-AI everyday tools, all on entered numbers only:
  a monthly tiffin/mess bill with skipped meals and
  delivery; coffee-to-water ratio both ways; resin and
  hardener split by the label ratio (a price in the other
  basis is refused, never converted with a guessed
  density); drip irrigation water a plant, in all, and
  tank fills; a library late fine with grace days and a
  cap; excess baggage shown exact and whole-kg because
  airlines differ; EAN-13/ISBN check digits checked or
  worked out (a right digit proves typing, not a genuine
  product); and a cron expression explained in plain
  words, read-only, with no next run promised.
- Password maker stays out of the agent tool; counts
  729/4/0, local only.
### Phase 37 P37-PERF-STRESS — lighter startup, durable-task races (2026-12-16)
- Cold start: the everyday tools module (348 KB) no longer
  loads at startup just to register its two habit tables —
  they live in a light module now, and the learn/memory
  packages load their heavier parts on first use instead of
  at import. Import CPU median 2.254 s → 2.229 s interleaved
  (−1.1%, noisy at this size), peak memory −1.0 MB (15/15
  pairs); routes, tables (184) and the API document are
  byte-identical, and the browser still opens by itself.
- Stress: background (durable) tasks can no longer be
  clobbered by racing actions — cancelling cannot overwrite
  a finished task, finishing cannot overwrite a cancellation,
  two workers cannot both claim the same task, one failure
  cannot count twice, and a document checkpoint cannot
  overwrite a newer one.
- Counts stay 729/4/0; local only.
### Phase 37 P37-DOCS — docs accuracy vs Phase 36-close tree (2026-12-16)

- Re-measured shape confirmed (1,329 routes, 584 test files
  (578 top-level), lazy 102/1,281 (37 eager), first-load
  448,751 B gz unchanged, 1,560 commits at base, counts
  729/4/0, reference 95, credits A1–A130); 8 stale groups
  fixed: README Phase 36 clause, ARCHITECTURE §15/§12.1/shape
  to Phase 36, DESIGN round ranges to UI29, docs/* heads to
  Phase 36 close, notices Phase 36 row, register/credits/
  docs/DESIGN re-verified, AGENTS size. Drift pin rolled;
  145 passed isolated, check scripts exit 0. Pairing not
  claimed, pull unconfirmed, local only.
  See `docs/planning/phase37/P37-DOCS.md`.

- Phase 36 COMPLETE (2026-12-16): 70 everyday spreadsheet functions in both engines (LibreOffice-verified spelling), search folding/extraction honesty depth, eval exactly-once + budget gate, UI round 29 Create-tools honesty, 8 no-AI everyday tools, lazy slice 12 (102/1,281, eager 37), docs accuracy. Milestone 8,112 passed-equivalent / 0 genuine / 112 skipped of 8,249; tabs 406 + smoke 155. Counts 729/4/0, local only.

### Phase 36 P36-OFFICE — everyday formulas calculate (2026-12-16)

- Seventy everyday spreadsheet functions that showed
  `#NAME?` now calculate, in the grid and on the server
  alike: PRODUCT, STDEV, ROUNDUP, CEILING, WORKDAY,
  NETWORKDAYS, DATEDIF, XMATCH, LOOKUP, TEXTBEFORE,
  TEXTAFTER and their families (rounding, statistics,
  trig/log, clock parts, array shaping with spill).
- Excel files carry the newer names in Excel's own
  `_xlfn.` spelling and ODS files carry CEILING/FLOOR
  the way LibreOffice writes them, both verified by
  converting real files both ways; formulas LibreOffice
  cannot calculate yet are named in the export note
  instead of dropping silently.
- A named range you already had with one of these names
  (like a Fact function) keeps working exactly as
  before.
### Phase 36 P36-EXTRACT-RAG — glued units, durations, form abbreviations, markdown tables, meter/media labels (2026-12-16)

- Search now meets glued units (`500ml`/`500 millilitres`,
  `50kgs`), duration fractions (`half an hour`/`30 minutes`),
  Indian form abbreviations (`pvt`, `dist`, `txn`, `dob`,
  `c/o`, bare `a.m.`), space compounds (`grandmother`,
  `setup`/`set up`), glued trunk-0 mobiles, military times
  (`0930 hrs`) and spoken half-amounts (`one and a half
  lakh`), with prefilter parity verified on real Chroma.
- An HTML table inside a markdown document is a real table
  (caption, header, recorded in `tables` with cap totals)
  instead of glued cells; meter/progress/data values,
  video/audio and svg labels, and fieldset legends are
  stated as published; heading permalink glyphs are dropped.
- Structured floor sizes state their unit, plain-string
  place addresses and published Person/Organization contact
  facts are kept; long subsection chunks carry their parent
  headings; citations fold the new families as normalized,
  never exact.
- Counts stay 729/4/0; local only.
### Phase 36 P36-AUTO-AGENT — eval exactly-once, proposal transitions exactly-once (2026-12-16)

- Running an eval suite, evaluating a proposal (A/B),
  drafting a proposal with a model, and running an eval task
  now reserve against the global budget and claim one
  idempotency key per intent: a double-click or lost response
  re-shows the original results instead of spending every
  model call again, and a hard-stopped budget refuses before
  anything starts.
- Judge calls count toward the 200-call run cap (they could
  previously double it quietly); stored eval replies, judge
  notes and model drafts are secret-scrubbed.
- Proposal approve/reject/apply/rollback apply exactly once
  under concurrent clicks; proposals are still never
  auto-applied.
### Phase 36 P36-UI29 — UI round 29: Create tools tell the truth (2026-12-16)

- Design studio: example briefs and guide file picks ask
  before replacing typed words (and keep words typed during
  the dialog); downloading guide tokens after editing refuses
  until saved again; a failed run labels the preview as the
  previous design.
- Writing studio: reader pass, clean text, citation and
  polish fire once; results from earlier words say so;
  editing a checked draft clears stale polish suggestions
  and accepting a fix never overwrites newer words.
- Data analysis: editing the CSV blocks Run until reload;
  Run/Load stay disabled during a run; the large-run
  confirmation is tied to the exact operations; a lost run
  check retries in place; inserting results cannot duplicate.
- Verified: 161 related tests passed, Chromium probe 54/54
  desktop+mobile, first-load unchanged (lazy modules),
  counts 729/4/0, local only.
### Phase 36 P36-CREATIVE-EVERYDAY — newspaper, parking, cricket, SMS, candle, bread, slow motion, subnet (2026-12-16)
- Eight new no-AI everyday tools on the existing everyday
  text surface and agent tool, every rate/price/percent
  entered by the user and refusals in plain words:
  newspaper bill with Sunday price, missed regular days
  and delivery; parking charge with part-hour and daily
  cap; cricket current/required run rate from
  overs-and-balls notation; SMS segment count for plain
  and unicode (Hindi/emoji) messages; candle wax and
  fragrance batch; baker's percentages both ways;
  slow-motion playback time; IPv4 subnet facts explained
  read-only (changes nothing). Exact Decimal/Fraction
  arithmetic; password maker stays out of the agent tool.
  9 new tests, neighbours 136 passed, Chromium probe
  12/12 with 0 page errors. Counts stay 729/4/0; local
  only.
### Phase 36 P36-PERF-STRESS — lazy slice 12, media-job stress (2026-12-16)
- Cold start: media + media_jobs (14 routes) register lazily
  — 102 modules / 1,281 routes lazy, eager shared 51 → 37,
  eager public 0; import CPU median 2.249 s → 2.204 s
  interleaved (−2.0%, 4/7 pairs), peak RSS −0.6 MB (7/7),
  OpenAPI byte-identical, no shadowing either lazy order.
  Media helpers moved to light `backend.media_store`;
  `tools.builtin` imports the media-job executor at call time.
- Stress: media-job cancel is a conditional transition (a
  concurrent approve can no longer be clobbered while its
  executor runs); the executor claim is conditional and
  corrupt stored state degrades instead of stranding the
  job; chapters/steps/pipeline and other job inputs are
  bounded with named 422s (the text cap was bypassable
  through audiobook chapters).
### Phase 36 P36-DOCS — docs accuracy vs Phase 35-close tree (2026-12-16)

- Re-measured shape confirmed (1,329 routes, 578 test files,
  lazy 100/1,267 (51 eager), first-load 448,751 B gz unchanged,
  1,544 commits at base, counts 729/4/0, reference 95, credits
  A1–A130); 6 stale groups fixed: DESIGN round ranges to UI28,
  ARCHITECTURE §15 heading/TOC to Phase 35, §12.1 prior records
  to Phase 34/33/32, tail first-load seam resolved, notices §5
  row order, docs/DESIGN + credits re-verified. Drift pin
  extended; 145 passed isolated, check scripts exit 0. Pairing
  not claimed, pull unconfirmed, local only.
  See `docs/planning/phase36/P36-DOCS.md`.

### Phase 35 COMPLETE — milestone verification (2026-12-16)

- Seven batches merged: office `_xlpm.`/ODS names/chart
  re-link, extract spoken-year/landline/frequency search +
  form controls, compare/approval exactly-once, UI round
  28 canvas honesty, 8 everyday tools, lazy slice 11
  (100 modules / 1,267 routes, eager 51), docs accuracy.
- Verified 8,041 passed-equivalent / 0 genuine / 112
  skipped of 8,178 collected reconciled in 24 sections +
  integration (raw 8,037 / 29 / 112: 4 seam pins fixed,
  25 known LAN environment failures, pairing not
  claimed); tabs 406 PASS + smoke 155 PASS; first-load
  448,751 B gz; counts 729/4/0; local only.

### Phase 35 P35-OFFICE — Excel variable spelling, ODS hidden/dotted names, literal-title charts (2026-12-16)

- Excel files now carry LET/LAMBDA variables in Excel's
  own `_xlpm.` spelling (binder and every use, scope by
  scope; checking/highlight rule formulas too), so Excel
  reads them exactly as it writes them. ODS keeps the
  spelling LibreOffice preserves.
- A hidden named range pointing at cells stays hidden
  through ODS files too; a hidden name holding a formula
  still travels, and the export note says plainly it will
  show in LibreOffice's name lists (export as Excel to
  keep it hidden).
- A named range with a dot in its name (`My.Name`) used
  as a checking-rule choice list or a chart series now
  imports from ODS reading that name, instead of a
  sheet-qualified guess pointing nowhere; sheet-local
  dotted names still read local.
- A chart whose series title is typed words matching the
  heading row of a named table re-links to that name on
  Excel/ODS import, so repointing the name moves the
  chart; words that do not match are never guessed.
- Counts stay 729/4/0; local only.
### Phase 35 P35-EXTRACT-RAG — spoken years, landlines, frequency, form controls, metadata honesty (2026-12-16)
- Search: spoken years (twenty twenty-six/2026, nineteen
  ninety-nine/1999), STD landlines (011-4155 1234 = the bare
  subscriber number), frequency phrases (twice a day/two
  times daily, thrice, every other day/alternate days),
  night/noon spoken times (9 at night/21:00, quarter past
  noon/12:15), and bldg/hwy/ok/hrs/sq m/i.e./a/c/w-o/bare-%
  spellings meet in both directions, prefilter included.
  Biweekly and unit conversions stay unfolded (ambiguous /
  arithmetic, not spelling).
- Extraction: published form controls in content render as
  labelled lines (select options with the selected one
  stated, textarea default, visible input value; hidden and
  password values never surface, search/login chrome forms
  stay out); metadata descriptions are plain text, never
  raw HTML; structured author lists no longer glue and
  Person/Organization/JobPosting/HowTo fields (worksFor,
  website, applicants-from, step names) are stated; the
  markdown truncation warning states its true total even
  beside another cap warning; double-encoded text is stated
  as published; inline HTML in markdown converts to
  markdown (fenced code verbatim).
- Chunking/citations: a list intro chunks with its list, a
  long blockquote keeps its `>` marker on continuations, a
  tiny claim rides with the following body; citation quotes
  differing only in spoken year, landline, frequency, night
  time, ok/okay or sq m fold as presentation.
- Verified: P35 18 passed (17 failing-first on base),
  P17–P35 extract-RAG 319 passed, neighbours 353 passed
  (incl. P35), real-Chroma probe scored exactly the intended
  chunks. Counts stay 729/4/0; local only.
### Phase 35 P35-AUTO-AGENT — compare exactly-once, approval exactly-once (2026-12-16)
- Comparing models, synthesising one answer, and asking for a
  review now run exactly once per click: a double-click, a
  lost connection, or pressing Compare again after a hiccup
  shows the original replies instead of paying every model
  again, and the status line says plainly it was not run
  again. Blind comparisons keep the same hidden identities
  on a retry — never re-shuffled, never revealed early.
  A hard budget stop now also blocks compare spending before
  it starts, and fixing the budget lets the same click run.
- Approving a security run or resuming a paused media job
  now applies exactly once even if Approve is pressed twice
  at the same moment — the tool/job runs once, and the second
  press is told plainly the decision was already made.
### Phase 35 P35-UI28 — UI round 28: canvas editors tell the truth (2026-12-16)
- Poster canvas, slide editor and diagrams unseen-state honesty:
  edits made while a save is in flight stay visibly unsaved (the
  save snapshots exactly what was sent), Save/Open/Delete/
  Download/import fire one at a time with siblings disabled, and
  words typed while a poster/diagram opens or imports are kept or
  re-asked instead of silently replaced.
- Changing a slide layout keeps every block (extra words and
  shapes used to vanish), table edits never silently truncate,
  Escape cancels a text/table edit, and deleting a slide/block
  asks first (there is no undo there). Downloading diagram source
  no longer marks it saved in Sangam, and SVG/PNG export waits
  for the preview to match the words instead of shipping a stale
  picture.
- Load failures (saved posters, diagram catalogue/types/saved
  list) retry in place with focus kept; editor caps (100 layers,
  200 slides, 100 blocks) refuse early in plain words instead of
  failing at save. Chromium probe 34/34 desktop+mobile, 0 page
  errors; first-load unchanged (lazy modules, measured
  448,751 B gz < 455,000). Counts 729/4/0; local only, no push.
  See `docs/planning/phase35/P35-UI28.md`.
### Phase 35 P35-CREATIVE-EVERYDAY — auto fare, parcel, catering, fees, frame, timelapse, voiceover, chmod (2026-12-16)
- Eight new no-AI everyday tools on the existing everyday
  text surface and agent tool, every rate/price/pace entered
  by the user and refusals in plain words: auto fare from an
  entered fare chart with waiting, parcel charge by weight
  slab, catering plates with extra plates and advance
  balance, fees instalments summing exactly to the paisa,
  picture-frame moulding length and cost, timelapse frames/
  clip/storage, voiceover speaking time from an entered
  pace, and chmod permissions explained both ways
  (read-only, changes no file). Exact Decimal/Fraction
  arithmetic; password maker stays out of the agent tool.
  9 new tests, neighbours 127 passed, Chromium probe 11/11
  with 0 page errors. Counts stay 729/4/0; local only.
### Phase 35 P35-PERF-STRESS — lazy slice 11, project/security stress (2026-12-16)
- Cold start: projects + providers (47 routes) register lazily
  — 100 modules / 1,267 routes lazy, eager shared 97 → 51,
  eager public 1 → 0; import CPU median 2.350 s → 2.152 s
  interleaved (−8.4%, 5/7 pairs), peak RSS −2.3 MB (7/7),
  OpenAPI byte-identical, no shadowing either lazy order.
  Project helpers moved to light `backend.project_access`;
  `/api/health` is not the launcher readiness probe.
- Stress: browser audit call sites no longer slice JSON before
  the bounded writer (valid poc_reference again); editor
  project edits take the project row lock; concurrent member
  grants return the duplicate 409 instead of a primary-key 500.
### Phase 35 P35-DOCS — docs accuracy vs Phase 34-close tree (2026-12-16)
- Measured, not guessed: first-load re-measured 448,751 B gz
  (Phase 34 record carried the Phase 33 value 448,154; +597 from
  eager chat.js/style.css in UI round 27, still <455,000 budget);
  TEST_EVIDENCE/UI_SIMPLIFICATION Phase 33 numbers under Phase 34
  headlines corrected; ALL_IN_ONE Phase 33 lazy clause corrected
  and Phase 34 clause added; frozen-audit/repo-coverage/notices/
  register/credits/design pointers moved to Phase 34 close
  (OLED `style.css:5242`); ARCHITECTURE sheet + debate/council
  rows record P34 LAMBDA helpers/chart-name re-link and
  idempotency; drift pin extended. Counts stay 729/4/0; local
  only. Record: `docs/planning/phase35/P35-DOCS.md`.

### Phase 34 COMPLETE — milestone verification + docs consolidation (2026-12-16)

- Seven batches merged (office LAMBDA helpers + chart-name
  round-trip, extract-RAG folding/honesty, debate/council
  exactly-once + budget gate, UI round 27, gold/wage/printing/
  milk/sheet/yarn/pump/bus-pass tools, lazy slice 10, docs
  accuracy). Milestone: 7,975 passed-equivalent / 0 genuine /
  112 skipped of 8,112 collected reconciled in 24 sections +
  integration (raw 7,970/30/112; 4 seam pins fixed + 1 artifact
  delta-verified, 25 known virtual-adapter LAN failures,
  pairing not claimed); tabs 406 PASS + smoke 155 PASS.
  Counts 729/4/0; local only, no push.

### Phase 34 P34-OFFICE — LAMBDA helpers, chart name round-trip (2026-12-16)

- `MAP`, `REDUCE`, `SCAN`, `BYROW`, `BYCOL` and `MAKEARRAY`
  calculate in the grid and the backend: run a `LAMBDA` (or a
  named function like `DoubleIt`) over cells, keep a running
  total, total each row or column, or build a table from its
  row and column numbers — bounded, with honest errors
  instead of hangs. LibreOffice still cannot calculate them,
  so ODS exports say so and the spelling is preserved.
- A chart reading a named range keeps its name through Excel
  and ODS files: export writes the cells every reader plots,
  and import re-links the chart to the one name pointing at
  exactly those cells (never guessing between two names), so
  repointing the name still moves the chart after a
  round-trip, LibreOffice conversions included. A series
  that references a name directly also imports plotting the
  same cells.
- The Highlight rules, Checking rules and Named ranges
  panels now actually stay closed until opened (a CSS rule
  had kept them expanded always).
- Counts stay 729/4/0; local only.
### Phase 34 P34-EXTRACT-RAG — spoken times, amounts, phone/period/acronym folding, metadata honesty (2026-12-16)

- Search: spoken clock times (quarter to four/3:45, half past
  three/3:30 — the right minute now outranks the wrong one),
  k-amounts (5k/5000, 1.5k/1500), compound Indian amounts
  (1 lakh 50 thousand/150000), grouped mobile numbers
  (+91 98765 43210 = the bare ten digits), period phrases
  (fortnight/14 days, annual/yearly, p.a./per annum), Indian
  acronyms (GST/EMI/UPI/NEFT/IFSC/PAN/OTP/KYC meet their
  expansions; PAN the cooking word stays out), aadhar/
  Aadhaar, km/hr, m/s, litres/5 L, favourite/enrolment and
  double-encoded text (cafÃ© findable by café).
- Extraction: HTML fragments under text/plain/octet-stream
  labels extract as HTML; an invalid lang no longer poisons
  a valid fallback (en_IN → en-IN) and a modified date
  earlier than the published date is dropped with a warning;
  adjacent video/audio no longer glue; CSV ragged warnings
  say padded/widened (never "trimmed") and duplicate/blank
  headers are stated; setext markdown headings/title and
  reference links are read; a short published FAQ shell
  extracts instead of refusing as js_only; a table caption
  chunks with its table.
- Citations: date spellings (16/12/2026 = 16 Dec 2026 =
  2026-12-16, day-first), fraction glyphs (½/half),
  k-amounts and meridiem-stated spoken times fold as
  presentation; a different date/amount, or a spoken time
  with no meridiem against 15:30, still proves nothing.
- Verified: P34 18 passed (18 failing-first on base),
  P17–P34 extract-RAG 301 passed, rag/document/knowledge
  neighbours 335 passed, real-Chroma probe scored exactly
  the intended chunks. Counts stay 729/4/0; local only.
### Phase 34 P34-AUTO-AGENT — debate/council idempotency (2026-12-16)

- Debate runs (the Phase 33 leftover) and council deliberation
  now take a client idempotency key and reserve the global
  budget worst case before any model call: exactly one
  execution wins a double-click/retry/concurrent replay, a
  replay returns the original stored result (secret-scrubbed)
  from the durable run record — debate poll/report survive
  job eviction/restart, council appends its outcome-ledger
  entry exactly once and answers a still-running replay with a
  plain 409 instead of a fake verdict. Budget refusals burn no
  intent; undecidable claims fail closed (503); corrupt debate
  caps (NaN/infinite/negative cost, bool/text counts) and
  flood inputs are refused at the door. No new table, route,
  tool or migration; counts stay 729/4/0; local only.
### Phase 34 P34-UI27 — UI round 27: unseen states tell the truth (2026-12-16)

- Chat panels (side chat, ask other models, edit reply, overview,
  rewrite/drafts, background command) and Quality & checks: spend
  fires once with siblings disabled together, the risky-command
  confirmation belongs to the exact words judged (editing re-asks),
  stale answers cannot be kept under edited words, ticking five
  models is refused plainly instead of silently asking four,
  overview/starters/notifications/folders retry in place with focus
  kept, review/security results for earlier inputs are labelled or
  discarded, triage/benchmark/red-team partial failures name the
  part that failed, lists cap with showing-notes, and panel close
  returns focus to the opener.
- Verified: pins 4/4 failing-first then passing; isolated
  ui27…ui16 + chat1/chat2 = 94 passed, red-team/PoC/hunt/budget =
  94 passed; Chromium probe 40/40 PASS, 0 page errors, desktop +
  mobile; first-load unchanged 448,154 B gz (< 455,000). Counts
  stay 729/4/0; local only. Record:
  `docs/planning/phase34/P34-UI27.md`.
### Phase 34 P34-CREATIVE-EVERYDAY — gold/wage/printing/milk/sheet/yarn/pump/bus (2026-12-16)

- Eight new no-AI everyday tools on the existing everyday
  surface and agent `everyday_tool` (no new route/tool/table):
  gold price by karat from the entered 24-karat rate (making
  and tax parts paise-exact; karat above 24 refused, no live
  rate), daily-wage pay with overtime and advance (advance
  above earnings refused, no minimum wage stated), printing
  cost with copies and binding (printed sides, duplex named),
  monthly milk bill with missed days (litres or ml), sheet
  cutting into pieces (exact grid, ft/inch/cm/m, grain
  direction honoured, kerf named), yarn balls needed (dye
  lot named), pump fill time/energy/cost (head losses named,
  price without watts refused), and bus pass versus tickets
  with break-even trips (operator validity named). Every
  rate/price is the user's entered number.
- Evidence: 9 new tests (9 failing-first), P18–P34 everyday
  neighbours 118 passed, Chromium desktop+mobile probe 9/9
  with 0 page errors and 0 mobile overflow, modules 155/155,
  design-slop 0 FAIL, ruff 188 = base. Counts stay 729/4/0;
  local only.
### Phase 34 P34-PERF-STRESS — lazy slice 10, audit/KV stress (2026-12-16)

- Cold start: fit+models and run_memory+runs (51 routes) now
  register lazily as dependency-ordered pairs — the literal
  routes (`/models/hardware`, `/runs/approaches`) still beat
  their parameterised siblings on every load path. Lazy total
  98 modules / 1,220 routes, eager shared 147 → 97, public
  2 → 1, tables 184, OpenAPI byte-identical; import CPU median
  2.238 → 2.049 s interleaved (−8.4%), peak RSS −2.1 MB.
  projects stays eager honestly (eager helper importers).
- Stress: the audit writer no longer slices JSON
  `poc_reference` into invalid JSON (browser barrier/judge
  records survive long runs), ambient question answers are
  bounded valid JSON, a corrupt artifact-KV value reads as
  null instead of 500ing the artifact, and KV set/batch/bind
  serialise per artifact so concurrent writers cannot bypass
  caps, lose a binding, or collide on the unique index.
### Phase 34 P34-DOCS — docs accuracy (2026-12-16)

- Stale current-state pointers brought to Phase 33 close
  (frozen audits, repo coverage, design token references,
  third-party notices/register/credits — Phase 33 recorded as
  Sangam-original, no new credit row beyond A130).
- Plain explanation added (README Windows steps +
  `docs/OPERATOR_RUNBOOK.md` §10): GitHub pushes travel as
  snapshots, so GitHub shows far fewer commits than the build
  machine while the code is the same; the GitHub permission
  offers only Ask and Deny (no Allow setting exists), so each
  chunk of a push asks once. Windows cold-open, pull +
  `Ctrl+Shift+R` once and Link-your-phone QR states re-verified
  against the tree, unchanged.
- Counts stay 729/4/0; local only.

### Phase 33 COMPLETE — milestone verification (2026-12-16)

- Seven batches merged (office named ranges/LAMBDA, extract-RAG
  amounts/times/dispatch/date honesty, auto-agent streaming
  idempotency, UI round 26, everyday slab-bill/CGPA/steel/
  plaster/EV/recharge/grain/dilution, lazy slice 9 + bounded
  JSON, docs accuracy); merge head `7945fdf2`, seams `6afcee55`
  + `36e4446b`.
- Verified: **7,907 passed-equivalent / 0 genuine / 112 skipped
  of 8,044 collected** reconciled in 24 sections + integration
  (raw 7,900 passed / 32 failed / 112 skipped: 7 genuine seam
  failures fixed and delta-verified, 25 known virtual-adapter
  LAN environment failures, pairing not claimed); tabs 406 PASS
  + smoke 155 PASS; shape 1,329 routes / 111 modules / 184
  tables / Alembic 68 / 155 JS / 566 test files (560 top-level)
  / lazy 94 modules / 1,169 routes (147 eager shared) /
  first-load 448,154 B gz. Counts stay 729/4/0; local only.

### Phase 33 P33-OFFICE — named ranges you can manage (2026-12-16)

- The sheet gains a **Named ranges** panel: create, edit and
  delete named ranges (whole workbook or one sheet) in plain
  words, with "Use selected cells" and errors that say exactly
  what to fix. A named range can now feed a checking-rule
  dropdown list (type its name as the choices source) and a
  chart (Chart beside its name); both follow the name live.
- `LAMBDA` formulas calculate: `=LAMBDA(x,x*2)(21)` is 42, a
  name like `DoubleIt` can hold `LAMBDA(x,x*2)` and be called
  as `DoubleIt(21)`, including optional arguments and
  recursion, with honest caps instead of hangs. LibreOffice
  still cannot calculate LAMBDA, so ODS exports say so.
- Counts stay 729/4/0; local only.
### Phase 33 P33-EXTRACT-RAG — amounts, times, dispatch, date honesty (2026-12-16)

- Search: lakh/crore and compound amount phrases, compound
  ordinals (twenty-first/21st) and clock times (3 pm/15:00)
  meet their digit/other spellings via canonical tokens with
  coverage counted once and prefilter spellings; weekday,
  kmph, m², e.g., v2, 0.5/half and dozen spellings join.
- Extraction: HTML/CSV/JSON/SVG bodies mislabelled
  text/plain or octet-stream route by shape/extension (SVG
  stated text read, never rendered); invalid published/
  modified/feed/frontmatter dates are dropped instead of
  handed out (first valid candidate wins, epoch converted);
  nested-table cells, SVG chart labels, image-map area links
  and img titles survive; keywords dedupe.
- Chunking/citations: nested-list sub-items stay with their
  parent (parent line repeated on splits); citation folding
  covers ₹/Rs/rupees, grouped digits, month abbreviations,
  number words, amounts and clock times — a different
  currency/amount still proves nothing.
- Evidence: 17 new tests (16 failing-first on base), P17–P33
  extract-RAG 283 passed, wider RAG neighbours 349 + pin
  delta-verified; counts 729/4/0; local only.
### Phase 33 P33-AUTO-AGENT — streaming/team/crew-rerun idempotency (2026-12-16)

- Foreground agent, chat-agent and code-agent streaming runs, team
  run/stream/retry and crew review-notes rerun now take a client
  idempotency key (P32 durable-claim pattern): exactly one
  execution wins a double-click/retry/concurrent replay, a replay
  re-streams the original run's stored steps (secret-scrubbed)
  with a plain deduplicated marker, pre-effect refusals release
  the claim, undecidable claims fail closed (503). No new table,
  route, tool or migration.
- Siblings: team paths had no budget gate at all — they now
  reserve the global worst case and record a `kind="team"` run;
  foreground agent run fails closed on corrupt stored caps
  (P32 fixed delegate only); unbounded task/message/diff/tool-list
  floods bounded at the door; canonical labelled-secret redaction
  learns access_key/passcode/verification_code siblings; a crew
  budget refusal no longer leaves review notes half-appended.
- Evidence: new suite 17 passed (16 failed / 1 passed pre-fix);
  neighbours P32+P31+P30+teams+streaming+redaction 66 passed,
  crew/agents/usage/deep-teams 54 passed; frontend modules
  155/155 parse + link, slop 0 FAIL / 1 deliberate WARN.
  Counts unchanged 729/4/0; local only, no push.
### P33-UI26 — UI round 26 unseen states (2026-12-16)

- Workflows, Library developer Tools and Privacy overview swept for
  unseen-state honesty: describe/open-draft/bundle/graph-server/
  import/test/delete submits fire once, reloads and the runs live
  refresh never wipe typed words or focus, partial loads show what
  loaded and name what did not, failed toggles revert, validation
  marks and focuses the field, lists are capped with showing-notes
  and cut text is marked. Probe 37/37 desktop+mobile, 0 page
  errors; isolated neighbours 77 passed; first-load unchanged
  448,154 B gz. Counts 729/4/0; local only. See
  `docs/planning/phase33/P33-UI26.md`.
### Phase 33 P33-CREATIVE-EVERYDAY — slab/CGPA/steel/plaster/EV/recharge/grain/dilution tools (2026-12-16)

- Eight new no-AI everyday tools on the existing everyday
  surface (no new route/tool/table): slab-wise bill from the
  user's own slabs with fixed charge and tax (parts paise-exact
  and adding up), credit-weighted CGPA (no percentage invented),
  steel rod weight/cost (7850 kg/m³ stated), plaster cement
  bags and sand (1.33 dry factor stated, both-sides form), EV
  charging energy/time/cost (taper named, before-losses without
  efficiency), recharge cost a day and per GB, grain sale by
  quintal with deduction and transport, and a parts dilution
  mix (label ratio only, dose never decided). Every rate, price
  and ratio is entered by the user; missing honesty inputs are
  refused plainly. Also fixed `_plain_number` ignoring its
  `places` argument (3-decimal displays were truncated).
  Verified: 9 new tests (failing-first), neighbours 109 passed,
  Chromium probe 9/9 with 0 page errors, frontend 155/155,
  design-slop 0 FAIL/1 WARN, ruff 188 = base. Counts 729/4/0
  unchanged; local only.
### Phase 33 P33-PERF-STRESS — lazy slice 9, truncated-JSON blobs (2026-12-16)

- Lazy route registration extended to 94 modules / 1,169 routes
  (preferences, files, gateway_v1, agent_mcp; eager shared
  170 → 147, public 2, skills 18, tables 184, OpenAPI canonical
  byte-identical). Recorded eager reasons re-checked: preferences
  serves no startup profile fetch, files' eager helper moved to
  `backend/file_preview.py`, gateway/MCP mount on light router
  objects in `backend/protocol_routers.py` with app-root-pinned
  prefixes (the `/api/v1/*` alias tail must not load the gateway).
  Measured interleaved A/B import CPU median 2.244 → 2.215 s
  (−1.3%, 5/7 pairs), peak RSS 114.4 → 112.9 MB — honestly small,
  domain dependencies are mostly eager already.
- Persisted `*_json` columns no longer slice serialised JSON into
  invalid JSON past their caps (run steps, document/conversation
  checkpoints, tool-call journal previews silently vanished
  whole on read): bounded dumps in `backend/jsonutil.py` store
  valid JSON under the same caps, and an oversized durable-task
  payload is refused (422) instead of queueing as `{}`.
  Counts 729/4/0 unchanged; local only.

### Phase 32 COMPLETE — milestone verification (2026-12-16)

- Seven batches merged (defined names/LET/spill, spelling search +
  extraction honesty, run-now/delegate/crew idempotency, UI round
  25, rainwater/LPG/stairs/power-bank/video/typing/rent tools +
  contact sheet, lazy-route perf + settings races, docs accuracy);
  seam fixes: egress before run-done, pin re-bases, tabs harness
  memory-clear confirm.
- Milestone: raw 7,826 passed / 31 failed / 112 skipped of 7,969
  collected in 24 sections + integration; 6 genuine seam failures
  fixed and delta-verified (49 passed), 25 known virtual-adapter LAN
  environment failures (pairing not claimed) — **7,832
  passed-equivalent / 0 genuine / 112 skipped**; tabs 406 PASS +
  smoke 155 PASS; first-load 448,154 B gz. Counts 729/4/0; local only.

### Phase 31 COMPLETE — milestone verification (2026-12-16)

- Seven batches merged (office formula parity, extract/RAG depth,
  automation/agent idempotency, UI round 24, creative/everyday no-AI,
  lazy-route perf + devices/voice bounds, docs accuracy); seam fixes:
  deterministic 128 formula-depth cap in both engines, re-based CSS
  pins, pinned-stream test mock, tabs harness intent keys.
- Milestone: raw 7,754 passed / 33 failed / 112 skipped of 7,899
  collected in 24 sections + integration; 8 genuine seam failures
  fixed and delta-verified (115 passed), 25 known virtual-adapter LAN
  environment failures (pairing not claimed) — **7,762
  passed-equivalent / 0 genuine / 112 skipped**; tabs 406 PASS + smoke
  155 PASS; first-load 448,144 B gz. Counts 729/4/0; local only.

### Phase 31 P31-OFFICE — unknown-by-name formulas closed (2026-12-16)

- The P30 recorded leftovers now calculate in both engines
  (Python + JS mirror): `IFS`/`SWITCH`/`CHOOSE` (lazy),
  `OFFSET`/`INDIRECT`/`ADDRESS`/`ROWS`/`COLUMNS`/`ISREF`
  (dynamic references stay inside this workbook — another
  file, a URL or a path is `#REF!`, refused in plain words
  in rule authoring and named in export notes), `TEXT`
  number/date/time formatting, the financial family
  (`PMT`/`PV`/`FV`/`NPER`/`RATE`/`IPMT`/`PPMT`/`NPV`/`IRR`/
  `XNPV`/`XIRR`/`SLN`/`SYD`/`DDB`, bounded solvers, honest
  `#NUM!`), and the dynamic-array family (`SORT`/`SORTBY`/
  `UNIQUE`/`FILTER`/`SEQUENCE`/`TRANSPOSE`/`TAKE`/`DROP`/
  `HSTACK`/`VSTACK`/`TOCOL`/`TOROW`) with shaped array
  values, broadcast arithmetic and spill references (`AA1#`);
  a bare multi-cell array stays honest `#VALUE!` (no visual
  spill yet). XLSX spells `IFS`/`SWITCH` as `_xlfn.` and
  arrays as `_xlfn._xlws.`; ODS writes `COM.MICROSOFT.IFS`/
  `SWITCH` and names the dynamic-array limit LibreOffice
  24.2 cannot calculate. Verified against real LibreOffice
  conversions both ways; neighbours 354 passed. Counts
  729/4/0 unchanged; local only.
### P31-EXTRACT-RAG — search forms, metadata honesty, chunk context (2026-12-16)

- Search now meets the forms documents actually publish:
  line-break hyphenation (exam-\nple), regular English
  inflection (cats/cat, cities/city, running/run, John's/John),
  ordinals (1st/first) and unit/currency symbols (50%, 30°, Ω,
  ₹) — with prefilter parity and coverage counting a variant
  as one piece of evidence, never inflating a half-covered
  query past the strong-grade floor.
- Extraction metadata is honest: rel token lists read,
  javascript:/data: canonicals and images dropped, conflicting
  canonicals stated (first wins), meta-refresh targets named
  instead of silently refused, repeated authors/tags and
  Dublin Core/PRISM fields kept, og:image alt kept with its
  own image, JSON-LD @id references resolved with the content
  entity preferred over Person/WebPage neighbours, RDFa read,
  and accessible text (MathML alttext, SVG desc, open dialog,
  ruby readings, caption tracks) no longer dropped.
- Chunking keeps context: headings accrue with their
  paragraph, tables split by rows repeating the header, fenced
  code repeats its fence/language. Citation validation accepts
  presentation-only quote differences and ellipsis/range
  quotes as "normalized" — valid, never claimed verbatim.
  x-user-defined decodes with the browser PUA mapping.
  Counts 729/4/0 unchanged; local only.
### Phase 31 P31-AUTO-AGENT — duplicate-run idempotency everywhere (2026-12-16)

- App Mode, bulk, webhook (`Idempotency-Key` header), replay and
  both partial re-runs now take an idempotency key like manual
  runs already did: a double-click, a retried lost response or a
  webhook re-delivery returns the run that already started instead
  of running the flow — and spending/sending — twice. Bulk keys
  derive per input, so a retry after a mid-bulk cap refusal queues
  only the missing runs. The UI sends one intent key per action
  (kept across a lost response, rotated after success) and bulk/App
  submits gained the pending guard manual runs had.
- Budget reservations no longer leak for 24 h when setup after the
  reserve fails (agent knowledge/diary, stream disconnect or
  never-iterated stream, worktree isolation, delegate/trigger
  start); crew-start decomposition reserves before its model call,
  and crew failures of any kind settle.
- Secret scrub: access/consumer/hmac keys, verification/recovery
  codes and bank identifiers no longer ride into bundles/history.
  Weaker-model draft shapes (steps/connections, source/target
  edges, name-as-id, workflow wrapper) repair then validate —
  still never saved or activated. File paths over Windows'
  260-character limit are refused plainly on every OS.
  Counts 729/4/0 unchanged; record:
  docs/planning/phase31/P31-AUTO-AGENT.md.
### P31-UI24 — UI round 24: unseen states tell the truth (2026-12-16)

- Home no longer lies offline: failed recent-chats / needs-attention
  / provider checks say so with an in-place Try again instead of
  "Nothing yet", a hidden section, or implying a model is connected;
  the four Home legs load independently instead of blocking each
  other. Suggestions cap at 10 with a showing-note and dismissing
  keeps keyboard focus.
- Doctor: Check again button, honest "Not checked" pills instead of
  permanent warnings, plain fix words (no other-machine paths, no
  printed "undefined"), capped lists, and a header that fits phones.
- Notifications: sequenced loads (no stale list shown as current),
  failure clears the stale list and retries in place, mark-read
  keeps focus, cross-link failures toast plainly, long titles wrap.
- Inspector: no-model state named, live-runs retry + sequencing,
  proof-ledger failure visible with retry, export fires once,
  evidence lists capped with showing-notes, cut previews say so.
- Usage analytics: disabled state routes to Privacy & Data, failed
  loads and Arena retry in place, lists capped, Arena table scrolls
  on phones, missing win rate is "Unavailable" not NaN, long model
  names wrap.
- Shortcuts: capture cancels on outside click instead of hijacking
  the next keypress, focus survives save/reset/cancel, Reset all
  confirms first.
- Setup presets: load failure retries, empty state honest, busy
  controls truly disable, preview announced and capped, focus lands
  on Apply and returns after apply/undo.
  Counts 729/4/0 unchanged; local only. Record:
  `docs/planning/phase31/P31-UI24.md`.
### P31-CREATIVE-EVERYDAY — concrete/solar/appliance/field/list/numbers/music + drawing grid, no AI (2026-12-16)

- Seven new everyday text jobs on the existing surface, all
  local/deterministic/stateless with exact Decimal maths and
  plain honesty: concrete mix materials from the user's own
  ratio (1.54 dry factor and 0.035 m3/bag stated, no strength
  promised, engineer advised), solar panel yield from entered
  sun hours (no weather invented, before-losses named, load
  spare/shortfall at full sun), one appliance's units and
  running cost at the user's own bill price (units-only
  without it), seed/fertiliser field amounts from the user's
  own rate with exact acre/hectare conversion and nutrient
  percent maths (dose never decided), shopping-list total
  paise-exact line by line, plain number summary (total/
  average/middle/most common), and music scale/chord notes
  spelled by letter order with sargam names.
- Photo "Drawing grid" local edit (default 3x3, grid 4x2):
  copy-by-squares lines over the unchanged-size photo, white
  with a dark edge so they show on light and dark photos.
  Same agent tools (everyday_tool read-only, edit_photo
  approval unchanged), no new route/tool/table. Counts
  729/4/0 unchanged; local only.
### P31-PERF-STRESS — lazy slice 7, devices/voice bounds (2026-12-16)

- Cold start: distribution, polish, deferred, run-guardrails and
  workflows (121 routes, 10 of them public) now register lazily —
  84 modules / 1,037 routes lazy, eager shared routes at import
  344 -> 233, public 17 -> 7, tables 183 both ways, OpenAPI paths
  unchanged (2,334; pairing input schemas gained bounds). Every
  public path (embed script, OpenSearch, shared note, webhooks) is
  prefix-covered and first-hit pinned; no-shadow proof now covers
  both routers in both lazy orders. Interleaved import CPU median
  2.517 -> 2.450 s, peak RSS 120.7 -> 116.8 MB. Also fixed:
  `/api/tools/search`-style paths spuriously loading a lazy module
  whose segment they happened to end with.
- Devices: pairing inputs bounded + strict on the public phone
  front door (plain 422 for huge/unknown fields), the in-memory
  pairing cache prunes terminal-expired entries instead of growing
  and being linearly scanned forever, cache races under concurrent
  host/phone requests closed, pairing/device lists bounded.
- Voice engines: Kokoro/faster-whisper models load once per
  process (status probes used to re-initialise them), load
  failures retry at most every 30 s, synthesised audio is clipped
  and size-capped, engine-server responses are streamed and
  capped with wrong-shape JSON degrading plainly, and temp-file/
  upload filenames are Windows-safe. Counts 729/4/0 unchanged;
  local only. Record: docs/planning/phase31/P31-PERF-STRESS.md.
### Phase 31 P31-DOCS — docs accuracy vs verification-close tree (2026-12-16)

- Docs-only sweep against the measured `eff22c31` tree (1,329 routes,
  111 modules, 183 tables, Alembic 67, 155 JS, 548 test files (542
  top-level), 29 tabs, 65 tools, 46 step types / 47-entry catalogue,
  135 settings, 20 artwork / 68 variants, 179 icons, 46 indexed
  skills, lazy routes 79 modules / 916 routes (344 eager),
  first-load 448,144 B gz, coverage 86.39% union — each re-measured,
  not trusted): README Windows steps now tell the cold-open truth
  (wait, browser opens by itself, Ctrl+Shift+R once after a pull,
  "Link your phone" QR states in plain words, pairing not claimed);
  README version tail and ARCHITECTURE §2/§3.2/§12/§13.4/§15 current
  pointers moved from Phase 29 close to verification close (latest
  milestone Phase 30, 7,654 of 7,766); docs/* snapshot pointers,
  DESIGN UI-round ranges (23 + Q1/Q2) and the OLED token line
  (`style.css:5237`) refreshed; adapted-code range A1–A130 now runs
  through Phase 30 + verification with no new row; drift pin added to
  `tests/test_docs_routes_drift.py`. Counts 729/4/0; honest leftovers
  unchanged (Windows/phone retest pending, live legs unexercised,
  4 Partials). Full record: docs/planning/phase31/P31-DOCS.md.

### Q1-CALM — quality/access/usability refinement (2026-12-16)

- No-provider state said the same refusal five-plus times (setup
  panel, hero card, model chip, placeholder, toast, provider
  notice) and grew the composer 131px -> 167px with typing fully
  disabled. Now exactly one calm message at a time (setup panel,
  then its banner, then the welcome card), naming the non-AI paths
  that already work; composer stays 131px desktop (245px mobile,
  same as with a model), typing and draft saving always allowed,
  send explains plainly and keeps the draft.
- Agent transcript: plain activity first, developer depth one
  click deeper — tool-selection relevance scores, raw JSON tool
  arguments/results and approval arguments moved into details;
  chat tool cards no longer render open with raw JSON.
- Strip-approve "network error" root-caused and fixed: the strip
  claimed the durable approval row, the waking loop's repeat
  transition rolled back its session and expired the user row, so
  the next `user.id` read raised MissingGreenlet and tore down the
  SSE stream after the tool had run. Lost-race transitions now
  commit; both agent streams capture `user_id` up front; inline
  approve claims the record and notifies the strip, and the
  inline card closes when the strip decides (one decision, either
  surface). Counts 729/4/0 unchanged; local only.
### Q2 — quality/access/usability refinement (2026-12-16)

- Console noise gone: 87 `console.log` module-load lines (+1 debug)
  removed; genuine warnings/errors kept; a test gate keeps it clean.
  Desktop load console logs 34 -> 0 in Chromium.
- Beginner discovery: the "+" menu now opens with a plain-words
  "Start here" group (Documents, Automations, Email, Calendar, Image,
  Files — two clicks, no search or group-guessing), and Pages rows
  name the features inside them. Sidebar and grouped IA unchanged.
- Mobile composer calmer: the model name is readable on phones
  (truncated, never bare dots, plain aria-label); decorative pill
  icons step aside on narrow screens so controls wrap in 3 rows
  instead of 4 (292px -> 244px measured; desktop unchanged 131px).
  No control hidden.
- Accessibility: full sweep (6 pages + 29 feature tabs) found no
  unlabelled icon buttons/inputs and verified dialog focus
  trap/return; h2 -> h4 heading skips fixed on Work/Create/Voice/
  Poster/Library surfaces with no visual change.
### Q3-QUALITY — slow paths bounded, SSRF fetches pinned, lazy slice 6 (2026-12-15)

- `/code-graph/tour`: strict input (wrong-typed/unknown fields are a
  plain 422 fast, not coerced/ignored while the full tour runs),
  notes deadline-budgeted with partial results stated, tour build
  off the event loop. `/knowledge/reindex`: unknown parameters are
  a plain 422; each request is time-budgeted (20 s) and returns a
  resumable partial batch instead of running unbounded.
- SSRF TOCTOU residual closed as far as honestly possible:
  pixel-RAG browser render pins Chromium to the validated address
  (`--host-resolver-rules` + `--no-proxy-server`) and the driver
  aborts private-address requests at fetch time (redirects and
  subresources); yt-dlp runs behind a local validating proxy that
  resolves, refuses non-public targets, and connects to the
  validated IP (`--ignore-config`). Narrow residuals stated in
  `docs/planning/Q3-QUALITY.md`.
- Cold start: notebooks + agents route modules register lazily
  (79 modules / 916 routes; eager at import 405 → 344 routes),
  helpers moved to light modules, OpenAPI canonical JSON
  byte-identical, interleaved import CPU median 2.50 s → 2.41 s
  on the throttled VM. Counts 729/4/0 unchanged.
- Coverage: full suite in 10 sections (sysmon core, Python
  3.12) — union **86.39%** (100,319/116,118 statements);
  7,617 passed / 39 failed / 7 errors / 112 skipped, failures
  classified in `docs/planning/Q3-QUALITY.md` (none Q3-caused;
  one Q3 test-file encoding pin fixed).

### WB-STARTUP — white-box + black-box cold-open verification (2026-12-15)

- Owner signal: "unable to open perfectly" on his Windows laptop.
  Reproduced root causes, all fixed on `wb-startup`: the launcher
  waited ~8 s for a backend that needs 13–22 s cold, printed
  "Backend failed to start" and never opened the browser (now waits
  patiently with plain progress); fresh-install MASTER_KEY
  generation crashed under the system Python; `free_port` killed
  any unrelated app on 8001/5500; LAN+TLS opened the 5500 page
  against an HTTPS backend; an expired LAN certificate killed
  startup; JS/CSS had no Cache-Control so browsers served stale
  modules for days after a git pull (heuristic caching, reproduced
  in Chromium); first chat imported all of LiteLLM to price a turn
  and opened Chroma/tiktoken before the first token (now priced
  from the bundled table and warmed in the background — first chat
  0.6 s vs 5–13 s); the welcome screen gave up after ~3 s while the
  backend was still starting; a BOM'd `.env` lost MASTER_KEY;
  logging sink creation could crash backend import. P23-era DB
  upgrade verified with user data surviving (140 → 188 tables,
  login + chats intact). Counts 729/4/0 unchanged. Real Windows /
  real phone / firewall retest still pending.

### Phase 30 P30-DOCS — docs accuracy vs Phase 29 tree (2026-12-15)

- Docs-only sweep against the measured Phase 29 tree (1,329 routes,
  111 modules, 182 tables, Alembic 66, 155 JS, 534 test files (528
  top-level), 29 tabs, 65 tools, 46 step types / 47-entry catalogue,
  135 settings, 20 artwork / 68 variants, 179 icons, 46 indexed
  skills, lazy routes 72 modules / 789 routes (469 eager),
  first-load 444,790 B gz — each re-measured, not trusted):
  README endpoint pointer and ARCHITECTURE §3.2 lazy-route current
  state now name Phase 29; docs/* snapshot pointers refreshed to
  Phase 29 close (suite 7,582 passed-equivalent of 7,694); DESIGN
  records UI round 22 and the OLED token line move 5206 → 5213;
  adapted-code range A1–A130 now runs through Phase 29. Counts
  729/4/0; honest leftovers unchanged (Windows / link-device retest
  pending, live legs unexercised, 4 Partials). Full record:
  docs/planning/phase30/P30-DOCS.md.
### Phase 30 P30-CREATIVE-EVERYDAY — everyday tools, no AI (2026-12-15)

- Seven new no-AI everyday calculators on the existing text
  tool (plain labels, exact/paise-exact maths, honest limits):
  pack unit price (₹99 for 400 g vs ₹230 for 1 kg — which pack
  is cheaper per kg/litre/piece), shop margin/markup and
  break-even sales, cash change broken into Indian notes and
  coins (withdrawn ₹2,000 note never used), inverter battery
  backup hours, download time (Mbps bits vs GB bytes counted,
  MBps refused with the 8x warning), bricks for a wall with
  mortar joints, and wallpaper rolls with pattern repeat
  honoured. Plus a Newspaper dots (halftone) photo button —
  black dots on white, prints on a plain printer. No new
  route/tool/table; counts 729/4/0. Full record:
  docs/planning/phase30/P30-CREATIVE-EVERYDAY.md.
### Phase 30 P30-OFFICE — daily-driver formula parity (2026-12-15)

- Spreadsheets now calculate the everyday Excel/LibreOffice
  functions that used to show `#NAME?`: COUNTIF/SUMIF and the
  whole criteria family, VLOOKUP/HLOOKUP/INDEX/MATCH/XLOOKUP
  with IFNA, MEDIAN/LARGE/SMALL/COUNTBLANK/SUMPRODUCT,
  TEXTJOIN/SUBSTITUTE/REPT/EXACT/PROPER/VALUE, and
  EDATE/EOMONTH/WEEKDAY/DATEVALUE — in the grid and in exports,
  and highlight/checking rules may use them. ROUND now rounds
  halves up like Excel (2.5 → 3), SEARCH understands `*`/`?`
  wildcards, DATE/TIME overflow rolls instead of erroring, and
  Excel/LibreOffice file spellings for newer functions
  (`_xlfn.`, `COM.MICROSOFT.`) are written and read correctly;
  the ODS export note names XLOOKUP/MAXIFS/MINIFS, which
  LibreOffice cannot calculate from ODS yet. Verified against
  real LibreOffice conversions both ways. Full record:
  docs/planning/phase30/P30-OFFICE.md. Counts 729/4/0.
### Phase 30 P30-UI23 — UI round 23: unseen states tell the truth (2026-12-15)

- Watched folders: a folder named "Disabled notes" could never be
  disabled (state was read back from rendered text); submits and
  card actions fire once, whitespace/poll validation marks the
  field in plain words, refresh keeps focus. Everyday: notes no
  longer duplicate on double-click or lose words typed while
  saving, pin/share/undo fire once, editor drafts survive
  refresh; CalDAV sync refusals now speak instead of failing
  silently, and CalDAV/telemetry no longer wipe each other's
  typed forms. Library: failed skills/packs/discovery loads no
  longer render as "No skills registered" / "0 skills found",
  proposal errors stop claiming teams are off, MCP and prompt
  submits fire once, catalogue secrets clear after adding,
  prompt categories survive filtering. Actions & filters load
  failure offers retry and the unreadable-filters warning plus
  preview sample survive row edits. Chat import same file can be
  re-picked after a failure; revoke-all hides when nothing can
  be revoked. First-load unchanged 444,790 B gz. Full record:
  docs/planning/phase30/P30-UI23.md. Counts 729/4/0.
### Phase 30 P30-EXTRACT-RAG — unseen fold/charset/shell/chunk states (2026-12-15)

- Search: bidi/format controls no longer split words; Sinhala
  and other mark scripts stay whole; Malayalam chillu, Indic
  anusvara, Japanese kana variants, Ethiopic/Georgian/Urdu
  variant letters, Germanic digraphs (Mueller/Müller), tech
  names (cpp/C++), NBSP-grouped numbers, fractions and units
  meet in BM25 and the Chroma prefilter (real-Chroma verified).
  Rerank no longer crashes on a corrupt distance; citation
  validation honours the named chunk and refuses one-word
  quotes.
- Decoding: ISO-2022 bodies decode by signature, gbk/euc-kr/
  big5 labels use the browser superset codecs, and legacy
  bytes under a wrong legacy declaration are recovered by
  scored readings (genuine declared text untouched).
- Extraction: Nuxt devalue, Remix, SvelteKit, generic JSON
  payloads, WordPress rendered shapes and iframe srcdoc read
  as published and stated (still no JS rendering); structured
  transcripts, quotations, HowTo supplies/tools, job benefits,
  product identifiers/reviews, actors and floor size extract.
- Chunking: separator capture groups no longer pollute the
  index, empty-matching separators fall back safely, setext
  headings and long fences split correctly, and hard cuts are
  grapheme-safe. Full record:
  docs/planning/phase30/P30-EXTRACT-RAG.md. Counts 729/4/0.
### Phase 30 P30-AUTO-AGENT — budget reservations (2026-12-15)

- Run budgets (agent/project/global) no longer race: a run now
  reserves its worst-case estimate atomically before the model
  call and settles with actual usage at close, exactly once, so
  concurrent runs cannot together overshoot a hard-stop cap
  (the Phase 29 estimate-then-record leftover). Automation and
  inline-trigger runs now record their spend into the global
  ledger (they only checked it before); crew start reserves an
  estimate and crew decompose/rerun are gated for the first
  time; duplicate budget rows bind at the tightest cap; infinite
  caps are refused at save time. New `budget_reservations` table
  (183 tables, Alembic `p30auto1a2b3`); budget list shows
  in-flight reserved totals. Counts 729/4/0. Full record:
  docs/planning/phase30/P30-AUTO-AGENT.md.
### Phase 30 P30-PERF-STRESS — lazy routes 77 modules, corrupt-blob sweep (2026-12-15)

- Cold start: image, memory, gateway, compare and
  chat-perfection routes (64 routes) now register lazily like
  the P27–P29 slices — 77 modules / 855 routes lazy, 405 eager
  at import (was 469), import CPU median 3.575 → 3.380 s
  interleaved A/B, OpenAPI byte-identical to base, no
  shadowing in either lazy order, background preload and the
  `SANGAM_LAZY_ROUTES=0` kill switch unchanged.
- Corrupt stored data: all 98 `*_json` blob readers that a
  deeply nested stored value could crash with RecursionError
  now degrade the same way an unparseable blob already did
  (73 guards widened, 25 unguarded readers moved to the shared
  `loads_or` helper), AST-pinned so it cannot return.
- Bounded diffs: skill-proposal and automation-excerpt diffs
  use the patience-bounded line diff (4,000 alternating lines:
  1.37 s → 0.03 s CPU, ordinary diffs byte-identical); run
  verification reads git diff / untracked files only up to its
  500k cap instead of whole. Full record:
  docs/planning/phase30/P30-PERF-STRESS.md. Counts 729/4/0.

### Phase 29 COMPLETE — milestone verification (2026-12-15)

- Ten batches merged (docs accuracy, office custom bounds,
  extract/RAG compound-kana/charsets, atomic automation caps,
  UI round 22, everyday print/fabric/knitting/garden/tempo/tank/
  mirror, lazy routes 72 modules / 789 routes, reference
  design-guide import/lint/export credit A130, calm startup
  quality, link-device QR in every state). Milestone: 7,582 passed-equivalent / 0 genuine / 112 skipped of 7,694 collected
  reconciled in 24 sections + integration + late-batch delta;
  tabs 406 PASS, smoke 155 PASS; counts 729/4/0, local only.
  Full record: docs/planning/RESUME.md Phase 29 section.

### Phase 29 P29-QUALITY — calm startup output (2026-12-15)

- Starting Sangam no longer looks broken: the dozens of
  "already registered, overwriting" tool warnings are gone
  (builtin tools and extensions now register exactly once),
  log lines show their real numbers instead of a literal `%d`,
  the `schema` field warning is fixed with the API field name
  unchanged, and startup ends with one plain line — "Sangam is
  running — open <address> in your browser" — with the exact
  address for the start flow used (launcher frontend address, or
  the bound host/port/https for a direct run). Optional parts
  that cannot start now say so in plain words and that Sangam
  will still run. Full record:
  docs/planning/phase29/P29-QUALITY.md. Counts 729/4/0.
### Phase 29 P29-LINK-DEVICE — QR code visible in phone linking (2026-12-15)

- Real defect #2: "I can't see any QR code in phone link device
  setting." The Devices section now opens with a "Link your phone"
  card in every state: when pairing is ready the QR code, 6-digit
  code and exact address show immediately; when it is not, the card
  says why in plain words with the one next step as a button right
  there — turn on phone linking, check again after the one restart,
  connect to Wi-Fi, or turn off the encrypted-LAN requirement —
  instead of a hidden form buried in text. Turning LAN mode on in
  the page now actually unblocks pairing (it previously never
  re-checked the server), virtual-adapter-only laptops get a named
  explanation instead of a QR that cannot open, and an expired or
  completed QR is replaced by "Show a new QR" / "Phone linked".
  Pairing on a real phone still needs Abhishek's retest. Counts
  729/4/0. Full record: docs/planning/phase29/P29-LINK-DEVICE.md.

### Phase 29 P29-REF — design-guide import, lint and token export (2026-12-15)

- Bring your own design guide: in the Design tab, paste a Markdown
  style guide (or pick its file) and Sangam checks it without AI —
  tokens found with their source lines, missing sections,
  conflicting definitions, unreadable text/background contrast and
  unsafe content named in plain words. Preview saves nothing;
  saving stores it as a design system (unsafe guides are refused),
  and its tokens download as CSS variables, token JSON or a design
  guide again. Five new references were audited for this batch;
  verdicts and credits in docs/planning/phase29/P29-REF.md.
  Counts 729/4/0.

### Phase 29 P29-DOCS — docs accuracy vs Phase 28 tree (2026-12-15)

- Docs-only sweep against the measured Phase 28 tree (1,327 routes,
  111 modules, 182 tables, Alembic 66, 155 JS, 525 test files (519
  top-level), 29 tabs, 65 tools, 46 step types / 47-entry catalogue,
  135 settings, 20 artwork / 68 variants, 179 icons, 46 indexed
  skills, lazy routes 53 modules / 584 routes (674 eager),
  first-load 444,695 B gz — each re-measured, not trusted):
  ARCHITECTURE §2/§12 test-tree counts, §3.2 metadata close and
  §15 current shape now name Phase 28 (suite 7,481 passed of
  7,593); docs/* snapshot pointers refreshed to Phase 28 close;
  DESIGN records UI round 21; adapted-code range A1–A129 now runs
  through Phase 28 (no new row). Counts 729/4/0; honest leftovers
  unchanged (Windows / link-device retest pending, live legs
  unexercised, 4 Partials). Full record:
  docs/planning/phase29/P29-DOCS.md.
### Phase 29 P29-OFFICE — colour-scale and data-bar custom bounds (2026-12-15)

- Colour-scale stops (low/middle/high, 2- or 3-colour) and
  data-bar shortest/longest bounds are authorable and editable
  in the grid in plain words — lowest value, highest value, a
  number, percent of the span, percentile, or a formula typed
  with `=` — with plain refusals naming the end; imported
  custom bounds edit without flattening, and a bound Sangam
  cannot read stays uneditable. Sibling fidelity: a data bar's
  negative colour, axis and solid-vs-fading fill now round-trip
  XLSX as Excel's x14 extension (LibreOffice-verified both
  ways; the old "not in this Excel file" note is gone), axis
  and bar lengths are authorable and honoured when drawing
  (middle-axis bars grow from the centre), and ODS names the
  fading it cannot carry. Counts 729/4/0.
### Phase 29 P29-EXTRACT-RAG — compound/kana search, lying charsets, embedded state (2026-12-15)

- Knowledge/memory keyword search now folds compound spellings
  both ways (well-known/wellknown, Node.js/nodejs, e-mail/email,
  mother-in-law, snake_case, TCP/IP — the Phase 28 leftover) and
  hiragana/katakana spellings (とうきょう/トウキョウ), in BM25,
  coverage and the Chroma prefilter (real-Chroma verified).
- Decoding is honest in both directions: UTF-8 under a legacy
  Shift_JIS/GBK/EUC-KR/Big5/cp1251 declaration is read as UTF-8,
  and legacy bytes under a utf-8 or missing declaration are
  recovered by scored candidate readings instead of
  windows-1252 soup; genuine western cp1252 is untouched.
- Structured shells nested as a page's mainEntity, Book
  chapters, ClaimReview verdicts, Dataset downloads/variables,
  discussion comments, QAPage suggested answers and
  abstract+body extract as published; Next.js/initial-state
  shells publishing their article in embedded JSON extract with
  a stated warning — still no JavaScript rendering faked.
  Citation spans longer than the chunk (or bool) are no longer
  claimed. Counts 729/4/0.
### Phase 29 P29-AUTO-AGENT — atomic automation cap claims (2026-12-15)

- The Phase 28 leftover is closed: automation (non-workflow)
  `max_runs` / `max_model_runs` / `max_model_runs_per_day` slots are
  claimed with conditional UPDATEs (plus a committed `running`
  history row the daily window can see) before any check or model
  call, on the one execution path manual, scheduler and trigger
  runs share — concurrent runs can no longer both pass a cap and
  both spend. Invalid stored caps fail closed (daily/budget caps
  above the save-time maximum, a daily cap with an invalid
  timezone); cap refusals preserve the pending check change and
  task text. Budget siblings: the spend ledger accumulates as a DB
  increment and rejects non-finite amounts, an invalid stored
  hard-stop budget fails closed, and inline trigger agent tasks get
  the global budget gate. Counts 729/4/0; local only. Full record:
  docs/planning/phase29/P29-AUTO-AGENT.md.
### Phase 29 P29-UI22 — UI round 22: unseen states tell the truth (2026-12-15)

- Setup, profile/retrieval tuning, personalization, eval suites,
  and the quality loop (surfaces rounds 16–21 had not carried):
  a failed profile/personalization load no longer renders blank
  fields whose Save wipes real data (plain reason + Try again, no
  form; a failed search-provider load locks the choice instead of
  resetting it); quality criteria/measurement/collect no longer
  toast fake success after an unchecked fetch; eval Run and every
  sibling submit/button fire once (no duplicate model spend),
  >4 models and judge-without-tick mark the field with nothing
  run; setup key/Ollama fire once, empty/rejected key marks the
  field, and the suggested prompt never overwrites typed words;
  malformed variable/folder lines are named instead of vanishing,
  preview shows typed variables, my-data import asks before
  replacing settings; avatar re-render keeps unsaved edits;
  tuning validates ranges and only toasts success when accepted.
  Pins `tests/test_p29_ui22.py` (5, failing-first); Chromium probe
  40/40 desktop+mobile, 0 page errors. Counts 729/4/0, local only.
  Record: docs/planning/phase29/P29-UI22.md.
### Phase 29 P29-CREATIVE-EVERYDAY — print/curtain/knitting/garden/tempo/tank/mirror (2026-12-15)

- Six new no-AI everyday tools on existing surfaces (no new
  route/tool/table): print size & pixels at a DPI incl. A-paper,
  curtain fabric panels/length, knitting/crochet gauge, garden
  bed plants + soil litres, music tempo (bars/beats/delay ms),
  water-tank litres + fill time — exact Decimal/Fraction maths,
  assumptions named, exclusions in notes — plus mirror-half
  photo art in the image tab. Agent-drivable via `everyday_tool`
  / `edit_photo`. Counts 729/4/0, local only. Full record:
  docs/planning/phase29/P29-CREATIVE-EVERYDAY.md.
### Phase 29 P29-PERF-STRESS — lazy re-exports, bounded artifact diff, corrupt scopes (2026-12-15)

- Lazy routes 53 → 72 modules / 584 → 789 routes (469 eager at
  import, was 674): analytics, automations, connectors, crew,
  data-analysis, document-capability, extensions, learn,
  quality, routing, spec, teams, voice, image-overlays,
  memory-v2, security, code-agent, ops, chat-depth. The 80
  handler names `backend.api` re-exports from them resolve
  through module-level `__getattr__` (PEP 562), loading the
  owning module on first access; eager kill switch binds
  everything at startup as before. Import CPU median
  4.301 → 3.640 s interleaved A/B (9 pairs, new lower in
  every pair), RSS 130.9 → 124.7 MB, OpenAPI canonical JSON
  byte-identical to base, 182 tables at import, no shadowing
  in list or reversed lazy order. Kept eager with reasons:
  public-route, first-paint/core, eager-helper-imported
  (agents/notebooks/media-jobs), ordering-sensitive
  (fit/run-memory/chat-perfection), compare, skills-v2.
- Artifact version diff uses the patience-bounded line diff
  (0.22 s → 0.015 s CPU at its 1,500-line cap on alternating
  edits; ordinary diffs byte-identical).
- Corrupt PAT `scopes_json`: deeply nested stored blob
  degraded like an unparseable one in PAT auth, embed checks
  and the token list instead of 500ing (AST-pinned sweep).
  Counts 729/4/0; first-load untouched. Full record:
  docs/planning/phase29/P29-PERF-STRESS.md.

### Phase 28 COMPLETE — milestone verification (2026-12-15)

- Seven batches merged (docs accuracy, office cross-sheet/expression/
  icon-set depth, extract/RAG ligature forms, atomic daily-cap claim,
  UI round 21, everyday recipe/paint/travel/pay/tip/subtitle/passport,
  lazy routes 53 modules / 584 routes). Milestone: 7,481 passed /
  0 failed / 112 skipped of 7,593 collected reconciled in 24 sections
  + integration 42/42; tabs 406 PASS, smoke 155 PASS; counts 729/4/0,
  local only. Full record: docs/planning/RESUME.md Phase 28 section.

### Phase 28 P28-DOCS — docs accuracy vs Phase 27 tree (2026-12-15)

- Docs-only sweep against the measured Phase 27 tree (1,327 routes,
  111 modules, 182 tables, Alembic 66, 155 JS, 519 test files (513
  top-level), 29 tabs, 65 tools, 46 step types / 47-entry catalogue,
  135 settings, 20 artwork / 68 variants, 179 icons, 46 indexed
  skills, first-load 444,695 B gz — each re-measured, not trusted):
  ARCHITECTURE TOC anchor, §2 test-tree count and §15 current shape
  now name Phase 27, and §3.2 no longer says deferred route
  registration "remains not done" (P27-PERF lazy slice: 30 modules /
  271 routes, 987 eager); docs/* snapshot pointers refreshed to
  Phase 27 close (suite 7,409 passed-equivalent); DESIGN records
  UI round 20; adapted-code range A1–A129 now runs through Phase 27
  (no new row). Counts 729/4/0; honest leftovers unchanged (Windows /
  link-device retest pending, live legs unexercised, 4 Partials).
### Phase 28 P28-OFFICE — cross-sheet choices, expression bounds, newer icons (2026-12-15)

- Checking-rule choices can come from cells on another sheet
  (`Lists!A1:A5`, quoted names included; the picker and the
  check read that sheet — they used to read the same cells on
  the wrong sheet), and formula choice cells contribute their
  result. A bound typed with `=` is an expression (`=$B$1`,
  `=TODAY()`, `=TIME(17,0,0)`) in checking rules, cell-is
  highlight rules and icon thresholds; unreadable imported
  bounds never block typing. Stars/Triangles/Boxes icon sets
  author in the grid and travel in XLSX as Excel's x14
  extension (LibreOffice-verified both ways; Sangam used to
  drop them on XLSX import). Sibling fidelity: stop-if-true
  highlight rules and warn-but-allow checking rules import,
  enforce and round-trip (ODS names the stop it cannot carry),
  and LibreOffice's ODS bound spellings (`[.$B$1]`,
  `DATE(2026;1;31)`) import translated. Counts 729/4/0.
### Phase 28 P28-EXTRACT-RAG — ligature/soft-hyphen search, shells, true-total caps (2026-12-15)

- Knowledge/memory keyword search now prefetches ligature-only
  spellings (ﷲ for "الله", oﬃce for "office") and
  soft-hyphen-split words (hel­lo) — the Phase 27 leftovers —
  plus mathematical/circled letters (𝐡𝐞𝐥𝐥𝐨, Ⓗⓔⓛⓛⓞ),
  multi-letter folds (straße, æon) and two-accent words
  (dvořák, łódź), via spelling regex prefilter clauses verified
  against real Chroma.
- Structured-data shells extract for whole subtype families
  (events, organisations, places, creative works, products,
  medical kinds) and any other named type with a published
  description; site-chrome and name-only data stay refused, and
  no JavaScript rendering is faked. Event location lists keep
  every location.
- Decoding recognises BOM-less UTF-16 in non-Latin scripts and
  BOM-less UTF-32, and ignores lying single-byte declarations
  over UTF-8 bodies; duplicate query parameters no longer
  dedupe-collide. Extraction caps (text, code, lists, tables,
  feed entries, JSON, ItemList) are stated with true totals,
  and citation offsets are validated. Counts 729/4/0, local
  only. Full record: docs/planning/phase28/P28-EXTRACT-RAG.md.
### Phase 28 P28-AUTO-AGENT — daily-cap atomic claim + entry-path honesty (2026-12-15)

- The workflow daily run cap is now one atomic database claim
  (`INSERT ... SELECT` carrying today's count), closing the
  Phase 27 leftover where concurrent runs could both pass the
  count and both spend; no schema change. App Mode, bulk and
  sub-workflow runs — which bypassed the cap entirely, the child
  invisibly with no run row — claim under the same cap, bulk
  reports a mid-bulk refusal honestly, and the manual route fails
  closed on a stored invalid cap like every other path.
  Licence/payment secret names scrub from bundles/history/tray,
  more Windows file-name traps refuse plainly, and weaker-model
  drafts with id-keyed nodes / pair edges repair then validate
  (still never saved or activated). Counts 729/4/0, local only.
  Record: `docs/planning/phase28/P28-AUTO-AGENT.md`.
### Phase 28 P28-UI21 — UI round 21: unseen states tell the truth (2026-12-15)

- Approvals: Allow/Deny/Always disable as one row (contradictory
  decisions could both fire); empty answers no longer send and
  toast success; forced refreshes stop wiping picked answers,
  focus, and in-flight state.
- Group chat + podcast: create/send/redo and
  create/generate/save/render fire once (double-click billed every
  speaker/model twice); validation marks the blamed field; words
  typed while speakers reply survive; unreadable script lines and
  empty-script wipes are refused by line number; unsaved script
  edits ask before being discarded or rendered around.
- Settings security: token/Sangam-key creation, revoke, alias
  add/remove, and TOTP enrol/verify/disable fire once (a double
  create left a live secret nobody saw); alias repointing asks
  first; gateway failure no longer kills tokens/TOTP; load failure
  offers retry; shown-once secrets take focus on Copy.
- Life/everyday: add/habit and every everyday form fire once;
  habit check double-click no longer ticks then un-ticks; blank
  money rate/months/exchange no longer silently become
  0% / 12 / 0; stale format/text/QR results say so (QR Download
  saved the old code); list loads are sequence-guarded.
- Devices: partial load failures no longer render as fake empty
  ("No devices paired yet" / "No certificate yet"); confirms
  cannot stack; manual Refresh failure speaks; QR library load
  retries after failure.
- Theme: invalid accent/token values keep the typed value, marked
  and focused, instead of a re-render throwing both away; saved
  name/rename/paste validation marks the field, Enter/Escape work,
  focus returns to Rename.
- First-load unchanged at 444,695 B gz (all touched modules
  lazy); counts 729/4/0, local only. Full record:
  `docs/planning/phase28/P28-UI21.md`.
### Phase 28 P28-CREATIVE-EVERYDAY — recipe/home/travel/pay/tip/subtitle-convert/passport (2026-12-15)

- Everyday depth, no-AI first, all on existing surfaces (no new
  route/tool/table): recipe scaling with exact fractions
  ("serves 4 to 6: 200 g flour, 1/2 tsp salt"; no-quantity
  lines kept unchanged), paint litres and tile/box counts for
  a room (coverage only as entered on the tin), travel
  speed/time/distance with pace, pay conversion gross only
  (lakh/crore understood; in-hand/CTC refused plainly — tax
  and PF vary), tip + split with paise-exact shares that
  always add to the total, subtitle .srt ↔ .vtt conversion
  (words/timings exact), and passport-size photo (35×45 mm
  centre crop at 300 dpi, background unchanged, face position
  to check). Agent-drivable via `everyday_tool`/`edit_photo`;
  plain Everyday-tools and Image-tab labels. Counts 729/4/0;
  record: docs/planning/phase28/P28-CREATIVE-EVERYDAY.md.
### Phase 28 P28-PERF-STRESS — lazy routes extended, bounded diffs (2026-12-15)

- Cold start: 23 more route modules (313 routes) register lazily
  on first request + background preload — 53 modules / 584 routes
  lazy in total, eager routes at import 987 → 674, all 182 tables
  still registered at import, OpenAPI canonical JSON
  byte-identical to base. Import CPU median 4.21 → 3.63 s
  (interleaved A/B, lower in every pair), RSS ~140.3 → ~130.8 MB.
  Prefixes may carry a `*` segment for routes under a
  parameterised parent (`/projects/{id}/specs`), so core traffic
  still triggers no loads it does not use; no route is shadowed
  in any lazy load order (first-match proof, list + reversed).
- Publish diff, pipeline snapshot diff and artifact-reproduce
  summary move from difflib (quadratic on alternating edits:
  7.0 s CPU at 8k lines) to the bounded line diff; small diffs
  stay byte-identical. Crew worker diff captures `git diff` and
  untracked files only up to the 20k-char record cap instead of
  reading them whole. A deeply nested stored settings blob now
  degrades plainly on all 17 readers that missed RecursionError.
  Counts 729/4/0; record:
  docs/planning/phase28/P28-PERF-STRESS.md.

### Phase 27 complete (2026-12-15)

- Seven batches merged (docs accuracy, office rule authoring +
  indexed colours, mark-inserted Arabic/Hebrew search, automation
  daily-cap/fake-success honesty, UI round 20, exact paise money +
  fuel/electricity/marks/scan-look, lazy routes + patience diff);
  milestone 7,409 passed-equivalent / 0 genuine / 112 skipped of
  7,521 collected, tabs 406 + smoke 155 PASS, counts 729/4/0,
  local only. Full record: RESUME.md Phase 27 COMPLETE section.

### Phase 27 P27-DOCS — docs accuracy vs Phase 26 tree (2026-12-15)

- Docs-only sweep against the measured Phase 26 tree (1,327 routes,
  111 modules, 182 tables, Alembic 66, 155 JS, 513 test files (507
  top-level), 29 tabs, 65 tools, 46 step types / 47-entry catalogue,
  135 settings, 20 artwork / 68 variants, 179 icons, 46 indexed
  skills, first-load 444,695 B gz — each re-measured, not trusted):
  ARCHITECTURE §15 heading/TOC now name Phase 26, the §2 test-tree
  count is 513 (507 top-level), Phase 24-close pointers move to
  Phase 26, and the missing Phase 25 milestone total joins the §15
  history; docs/* snapshot pointers refreshed to Phase 26 close
  (suite 7,326 passed-equivalent); DESIGN records UI rounds 18–19;
  adapted-code range A1–A129 now runs through Phase 26 (no new
  row). Counts 729/4/0; honest leftovers unchanged (Windows /
  link-device retest pending, live legs unexercised, 4 Partials).
### Phase 27 P27-OFFICE — formula/icon and checking rules can be authored (2026-12-15)

- Highlight rules gain Formula-is-true (written for the first
  cell, e.g. `=MOD(ROW(),2)=0` banded rows; unknown functions
  refused by name) and Icons (17 traffic-light/arrow/flag/
  rating sets with plain thresholds). A new Checking rules
  panel authors every data-validation kind — list choices or
  choices from cells, whole/decimal/date/time/text-length
  bounds, formula — including "cannot be left empty", which
  now really blocks clearing a cell. Indexed Excel colours
  import with their colour (the file's own palette wins).
  Verified through real LibreOffice conversions both ways and
  a 24/24 browser probe. Counts 729/4/0, local only.
### Phase 27 P27-EXTRACT-RAG — marked-script search, more shells (2026-12-15)

- Knowledge/memory keyword search now prefetches vocalised
  Arabic/Hebrew documents (كِتَابٌ, שָׁלוֹם) for the unmarked
  query a user types, and the reverse — the Phase 26 leftover,
  closed with marked-form regex prefilter clauses verified
  against real Chroma. Hebrew final forms, Persian/Arabic
  keyboard variants, Arabic presentation forms, soft-hyphen
  split words and circled/subscript digits (CO₂) also fold.
- Article, Person, Organization, Movie, Music, Podcast,
  ItemList, Service, Dataset, RealEstate and Discussion pages
  that publish structured data are read from it when the
  visible page is a JavaScript shell; job salary, ratings and
  event offers are kept as published. Still no JavaScript
  rendering.
- Page decoding honours more real-world charsets
  (windows-31j, GBK-labelled, Mac Cyrillic, spaces around
  `charset=`), recognises BOM-less UTF-16, and ignores lying
  utf-16/utf-7 declarations instead of indexing soup.
- Import dedupe: percent-encoded and raw Unicode paths are one
  page; /a-b and /a/b (likewise /guide.html and /guide-html)
  no longer share a slug and silently return each other.
  Citation char offsets are claimed only when verbatim.
  Counts 729/4/0, local only.
### Phase 27 P27-AUTO-AGENT — automation/agent reliability (2026-12-15)

- Stored automation caps/check shapes that save-time validation
  refuses no longer vanish at run time: an invalid
  `max_runs`/`max_model_runs` blocks plainly instead of never
  capping, a non-object check runs nothing instead of running the
  action unconditionally, a threshold-less contains check fails
  instead of always firing, and string `"false"` check flags no
  longer fire/notify. The workflow daily run cap now binds
  scheduler, event-trigger and webhook runs too, not only manual
  runs. Rendered-empty effect steps (file list/write, memory,
  llm/agent, notify, calendar/note/task, email draft, knowledge,
  image, voice) and an all-pages-failed crawl fail plainly
  instead of fake-succeeding or crashing raw. Calendar/file event
  triggers see in-place edits (v2 fingerprints, one-time
  re-baseline on upgrade), and the poller no longer overwrites a
  corrupt stored definition. Secret scrubbing covers
  jwt/signature/salt/keystore/database-URL siblings in bundles,
  history and the approval tray; Windows file traps cover control
  characters and over-long name parts. Weaker-model AI drafts
  with trailing commas / single quotes / a JSON-string definition
  are repaired syntactically, validated, and still never saved or
  activated; an empty explain reply fails plainly. Counts
  729/4/0, local only.
### Phase 27 P27-UI20 — UI round 20 unseen states (2026-12-15)

- Email, calendar, routing/eval tasks, sharing/distribution,
  notifications, and voice studio: duplicate submits that
  created/sent/spent twice now fire once (email send opened two
  confirms and could send twice; publish double-click made two
  public links), silent failures speak in plain words,
  whitespace-only fields mark and focus the blamed box,
  notifications `aria-disabled` buttons really disable and the
  latest-50 cap is said honestly (badge "50+"), stale searches
  cannot overwrite newer ones, and focus survives delete/close.
  First-load unchanged at 444,695 B gz. Counts 729/4/0, local
  only. Record: `docs/planning/phase27/P27-UI20.md`.
### Phase 27 P27-CREATIVE-EVERYDAY — exact money, fuel, electricity, marks, scan look (2026-12-15)

- Money maths is now exact to the paise (Decimal, half-up):
  GST/discount parts add to their totals and EMI × months
  equals total paid — float rounding previously showed tax
  1.01 with total 11.17 on ₹10.15 at 10%. New no-AI everyday
  tools, all local and agent-drivable: fuel & mileage/trip
  cost (price only as entered), electricity units and
  appliance cost (slab/fixed/tax honestly excluded), marks
  percentage/average and attendance can-miss/must-attend
  counts (100% after a miss says not possible), and a scan
  look photo finish (black on white for notes/receipts).
  Counts 729/4/0, local only.
### Phase 27 P27-PERF-STRESS — lazy routes, quadratic diff (2026-12-15)

- Cold start: 30 route modules (271 routes) under
  non-first-paint prefixes now register lazily on first
  request, with background preload after startup; import CPU
  median 3.88 -> 3.29 s interleaved A/B, RSS -7.6 MB, OpenAPI
  canonical JSON byte-identical (2,330 paths), all 182 tables
  still registered at import. `SANGAM_LAZY_ROUTES=0` restores
  fully eager registration.
- Line diffs can no longer go quadratic on alternating edits
  (40k lines: extrapolated >100 s -> 0.23 s CPU; ordinary
  files byte-identical to difflib) across hunk review,
  write-file diff, everyday compare and quality preview;
  hunk review no longer reads an unbounded current file.
- Memory grouping uses an inverted index instead of all-pairs
  scanning (same groups, fuzz-pinned); corrupt design-system
  stores degrade plainly in list/critique/transform.

### Phase 26 complete (2026-12-15)

- Seven batches: test-harness fragilities fixed (in-memory DB,
  mock isolation, per-test timeout bound), highlight rules can
  be authored in the sheet grid + theme colours on import,
  deeper search folding and structured-page reading, automation
  fake-success/sentinel/spend-cap honesty, UI round 19 unseen
  states, everyday SIP/clock/fraction/warmer-cooler tools (no
  AI), first-load headroom reclaimed (444,695 B gz). Verified
  7,326 passed-equivalent / 0 genuine / 112 skipped of 7,438;
  tabs 406, smoke 155. Counts 729/4/0, local only.

### Phase 25 complete (2026-12-15)

- Seven batches: graded highlight rules (colour scales,
  data bars, icon sets, top-10, average) survive import/
  grid/print/export, spaceless-script search + structured
  shells, privacy filters fail closed, UI round 18 submit
  guards + validation focus, everyday units/ratio/Roman/
  photo finishing (no AI), measured perf + bounded regex,
  docs accuracy vs Phase 24. Verified 7,202
  passed-equivalent / 0 genuine / 112 skipped of 7,314;
  tabs 406, smoke 155. Counts 729/4/0, local only.

### Phase 25 P25-OFFICE — graded highlight rules survive import (2026-12-15)

- Colour scales, data bars, icon sets, top-10 and
  above/below-average conditional rules now survive Excel and
  ODS import, draw live in the grid (bars behind values, plain
  icon shapes, hidden values hidden), print and PDF, and export
  back to both formats — verified through real LibreOffice
  conversions in both directions. Anything a format or
  LibreOffice itself cannot show is named in the export note,
  never dropped silently.
- The status line names a sheet's highlight and checking rules
  in plain words, and new Remove highlight rules / Remove
  checking rules buttons clear imported rules (Undo restores).
  Counts 729/4/0, local only.
### Phase 25 P25-EXTRACT-RAG — spaceless-script search (2026-12-15)

- Keyword search now works for Thai, Lao, Khmer, Myanmar and Yi
  text (grapheme-cluster n-grams, no dictionary needed): a word
  inside a spaceless sentence is findable in knowledge/RAG and
  memory search, where Thai previously scored zero and
  Lao/Khmer/Myanmar vowel and subscript signs were silently
  dropped from the index terms. Chinese/Japanese/Korean, accented
  and spaced-script search are unchanged.
- A full Thai or CJK article page is no longer refused as "empty"
  — word counting understands spaceless text (an estimate, stated
  as such), so extraction, reading time and the paywall/shell
  warnings judge those pages fairly. A genuinely empty shell is
  still refused honestly; still no JavaScript rendering.
- Product, Event and JobPosting pages that publish their content
  as structured data are read from it when the visible page is a
  JavaScript shell (price, dates and place exactly as published,
  stated in warnings). Counts 729/4/0, local only.
### Phase 25 P25-AUTO-AGENT — privacy filters fail closed (2026-12-15)

- Decision made and implemented: if one of your privacy filters
  cannot run (a pattern that times out, saved filters that can no
  longer be read), Sangam now stops and sends nothing, with a plain
  message pointing at Settings → Your actions & filters — instead
  of quietly sending your message unhidden, as it did before. No
  filters, or a filter switched off, never blocks sending.
- Privacy filters now also hide text in image/audio messages,
  whose text part previously left unredacted even when the filter
  worked; the filter preview reports a timing-out pattern honestly
  instead of erroring.
- Weaker/local models drive tools more reliably: no-argument
  actions, `Create-Note`-style name spellings, and `<tool_call>`
  blocks are understood (only for tools actually offered), and
  their markup no longer leaks into the reply you see.
- Shared workflow bundles, run history/exports, and the approval
  preview no longer carry webhook URLs, database connection
  strings, session ids, or signed-URL secrets. Counts 729/4/0,
### Phase 25 P25-UI18 — UI round 18 (2026-12-15)

- Submit fires once: the writing studio's paid rewrite buttons
  and data-analysis load/run no longer double-fire on a
  double-click (duplicate model calls, duplicate datasets,
  orphaned runs); motion's Send-to-chat recovers after success
  instead of staying disabled.
- Validation tells the truth: research/debate submit no longer
  silent on a whitespace-only question/topic, and toast-only
  validation on compare, code-agent, design, motion, diagrams,
  automations, agents, library, notebook transforms, and the
  writing studio now marks and focuses the blamed field.
  First-load unchanged at 454,951 B gz. Counts 729/4/0,
  local only.
### Phase 25 P25-CREATIVE-EVERYDAY — everyday depth (2026-12-15)

- Unit converter deepened: quintal/tola/carat, cent/guntha land
  measures, metric recipe spoons, binary KiB/MiB/GiB beside
  decimal KB/MB/GB, and height as people say it ("5 ft 6 in to
  cm"). A bigha is refused plainly — its size changes by state,
  so Sangam will not guess it.
- New plain tools, all on this device with no AI: ratio /
  picture size ("1920x1080 to width 1280" keeps the shape,
  "450/600" gives 3:4 = 75%, rounded/repeating answers labelled)
  and Roman numerals both ways (1–3999, non-standard writings
  refused).
- Photo finishing gains Fix dull photo (auto contrast,
  transparency kept) and Trim plain edges (plain or clear
  margins cut to the content; nothing to trim says so).
### Phase 25 P25-PERF-STRESS — sheet-rule quadratics, scrub and regex bounds (2026-12-15)

- Duplicate/unique highlight rules no longer rescan their whole
  range for every cell (a 2,500-cell rule: 6.3 s → 0.01 s CPU),
  merged-cell lookup in fill and PDF export is built once per
  grid instead of per cell, print-area cleaning stops once the
  kept eight are found, and validation list choices read the
  filled cells instead of scanning an empty 5,000×200 rectangle.
- Sharing/exporting a workflow with thousands of template
  references no longer makes secret scrubbing quadratic
  (10,000 refs: 2.1 s → 0.03 s CPU).
- The last unbounded user-authored patterns — eval regex
  scorers and output-schema `pattern` — now run under the shared
  2-second bound (one deadline per validation, however many
  patterns the schema carries); a catastrophic pattern fails
  honestly with the reason named instead of hanging.
  Counts 729/4/0, local only.
### Phase 25 P25-DOCS — docs accuracy vs Phase 24 tree (2026-12-15)

- Docs-only sweep against the measured Phase 24 tree (1,327 routes,
  111 modules, 182 tables, Alembic 66, 155 JS, 500 test files (494
  top-level), 29 tabs, 65 tools, 46 step types, 135 settings, 20
  artwork / 68 variants, 179 icons, 46 indexed skills, first-load
  454,951 B gz — each re-measured, not trusted): README version
  story now ends at Phase 24 complete (suite 7,182
  passed-equivalent), ARCHITECTURE test-tree and Phase 23-close
  pointers corrected, docs/* snapshot notes refreshed to Phase 24
  close, DESIGN records UI round 17 validation focus, OLED token
  line reference re-read (`style.css:5206`), notices/register
  adapted-code range A1–A129 now runs through Phase 24 (no new
  row). Windows/link-device fixes still await the owner's real
  laptop/phone retest; live legs remain unexercised; the 4
  Partials stay Partial. Counts 729/4/0, i18n held, local only.

### Phase 24 complete (2026-12-15)

- Seven batches: sheet layout/rules survive import/export,
  extraction + search depth, automation/agent reliability,
  UI round 17, everyday/creative depth, measured perf +
  stress hardening, docs accuracy + Windows guidance.
  Verified 7,182 passed-equivalent / 0 genuine / 112
  skipped of 7,294; tabs 406, smoke 155. Counts 729/4/0,
  local only.

### Phase 24 P24-OFFICE — sheet layout and rules survive import (2026-12-15)

- Merged cells, hidden rows and columns, checking rules (data
  validation) and highlight rules (conditional formatting) now
  survive Excel and ODS import, show honestly in the grid, and
  export back to both formats — verified through real
  LibreOffice conversions in both directions.
- The grid gains plain Merge cells / Unmerge / Hide row / Hide
  column / Show hidden rows/columns buttons; anything hidden is
  named in the status line with the way back, checking rules are
  enforced with plain messages and a choice picker for list
  cells, and cells breaking a rule are marked.
- Exports that cannot carry layout or rules (CSV, HTML, text,
  Markdown) now say so instead of dropping them silently.
  Counts 729/4/0, local only.

### Phase 24 P24-EXTRACT-RAG — extraction + knowledge search depth (2026-12-15)

- Pages whose text sits in bare inline elements (no wrapping
  paragraph) no longer extract as empty or lose their bold/link
  words; deeply nested pages are flattened with a stated warning
  instead of refused; hidden (`class="hidden"`, opacity 0) text
  is no longer presented as content.
- One shared decoder for every ingest path: windows-1252 pages
  and files (smart quotes, café) decode correctly in knowledge
  ingest, crawling, workflow fetch and uploaded text files,
  including UTF-16 text files — previously replacement soup or
  silently deleted letters, then indexed that way.
- FAQ/Recipe/HowTo pages that publish their content as structured
  data are read from it when the visible page is a JavaScript
  shell (stated in warnings); a real no-JavaScript fallback is
  used the same way. Still no JavaScript rendering.
- Keyword search now works for Chinese/Japanese/Korean text
  (character bigrams) and folds ø/æ/ł-style letters ("soren"
  finds "Søren"). Abbreviation-dense documents no longer make
  sentence splitting quadratic, and a pathological separator
  pattern can no longer hang chunking. Counts 729/4/0, local only.

### Phase 24 P24-AUTO-AGENT — scheduler, secret and Windows file reliability (2026-12-15)

- A timezone schedule no longer fires repeatedly during the
  repeated hour when clocks go back: the next run is always a
  real future time, and a daily time fires once that day.
- Shared workflow bundles, run history and run exports no longer
  carry numeric PINs/OTPs/keys, SSH/PGP key fields, secrets used
  as field names, or a secret in the workflow name.
- File steps read Windows UTF-16/BOM text files correctly, treat
  backslash paths as folders on every computer, refuse names
  Windows cannot store as written, and write exact bytes so
  retry recognition and byte counts stay honest on Windows.
  Counts 729/4/0, local only.

### Phase 24 P24-UI17 — UI round 17: validation tells the truth (2026-12-15)

- Fixed a real duplicate-spend bug: after retrying or approving a
  pipeline job in the media studio, one Generate click could send
  two or three video/music jobs to your provider. Now it sends
  exactly one.
- When a form needs something first (image prompt, lesson topic,
  notebook name, media IDs and more), Sangam now highlights and
  moves to the exact field instead of only showing a message;
  typing clears the highlight. Starting a lesson with no topic
  now says so instead of doing nothing.
- Counts 729/4/0, local only.

### Phase 24 P24-CREATIVE-EVERYDAY — amount in words, percents, subtitle check, sketch/poster (2026-12-15)

- Everyday tools grow again, all without AI: write an amount in
  words the Indian way (lakh/crore, rupees and paise for cheques
  and invoices) with the international wording beside it; work
  out percents in plain words ("15% of 2400", "from 2400 to
  3000") with exact maths; and check subtitles before publishing
  for overlaps, long lines and too-fast reading.
- Photo finishing gains a pencil-sketch look and poster colours
  (flat levels), on this device like duotone and vignette.
  Counts 729/4/0, local only.

### Phase 24 P24-PERF-STRESS — runaway patterns and big files stay bounded (2026-12-15)

- A badly written redaction filter, code-search pattern or
  document separator can no longer hang Sangam: each runs with a
  time budget and fails with a plain message (or falls back to
  normal paragraph chunking). A filter replacement that names a
  missing group is refused when you save it, not at chat time.
- Opening a crafted spreadsheet file no longer inflates a hidden
  50 MB part just to check its type.
- Memory tidy-up planning is about 3.6x faster with identical
  decisions; model-combo ordering no longer slows down
  quadratically with many models. Counts 729/4/0, local only.

### Phase 24 P24-DOCS — docs accuracy + Windows guidance (2026-12-15)

- Docs-only sweep against the measured Phase 23 tree (1,327 routes,
  111 modules, 182 tables, Alembic 66, 155 JS, 494 test files, 29
  tabs, 65 tools, 46 step types, 135 settings, 20 artwork / 68
  variants, 179 icons, 46 indexed skills, first-load 454,951 B gz —
  each re-measured, not trusted): ARCHITECTURE §15 heading/TOC now
  name Phase 23, test-tree counts corrected to 494 (488 top-level),
  Phase 22-close pointers and docs/* snapshot notes refreshed to
  Phase 23 close (suite 7,101 passed-equivalent), runbook density
  note corrected (three wired steps), DESIGN records UI round 16 +
  sidebar toggle, notices/register adapted-code range A1–A129 now
  runs through Phase 23 (no new row).
- Windows guidance where users actually read it: README gains a
  plain "On a Windows laptop" section and the operator runbook a
  matching §9 — run via `start.bat`, link a phone (same Wi-Fi, LAN
  mode on, restart Sangam the usual way once, exact address under
  the QR for typing by hand, allow Python through the firewall on
  Private networks; real-phone retest still pending, stated
  plainly), and run tests safely (`venv\Scripts\python.exe -m
  pytest tests -v` can no longer touch live data since the QA-01
  fix). Counts 729/4/0, i18n held, local only.

### Phase 23 complete (2026-12-15)

- Ten batches: sheets keep links/notes/hidden/times/codes,
  accent search + persisted reindex resume, secret scrubbing,
  dialog focus truth, everyday/creative depth, linear-time
  checks, docs accuracy — plus Abhishek's compact composer,
  sidebar toggle, bigger logo, no duplicate title bar, slimmer
  tabs; Windows QA fixes (tests can no longer touch live data);
  link-device QR fixed (real-phone retest pending). Verified 7,101 passed-equivalent /
  0 genuine / 112 skipped of 7,213; tabs 406, smoke 155.
  Counts 729/4/0, local only.

### Phase 23 P23-UI-COMPACT — smaller chat box, sidebar toggle, no duplicate title bar (2026-12-14)

- The chat box is noticeably more compact and still grows as
  you type; your unsent draft is kept exactly as before.
- The sidebar can be closed and reopened with a clear toggle;
  Sangam remembers your choice. On phones it stays a drawer.
- The Sangam logo is a little bigger everywhere.
- The repeated page-title bar under the tabs (with its own
  cross) is gone from every page — the tab itself names the
  page and its cross closes it. "Close split" still appears
  inside the page when you split the view.
- The tab bar itself is a little slimmer, with comfortable
  tap targets kept. Counts 729/4/0, local only.
### Phase 23 P23-QA-WINDOWS — Windows laptop QA fixes (2026-12-15)

- Running the test suite directly on a real install can no longer
  touch your live database or feature-flag settings: tests are
  forced onto an in-memory database and temporary state before any
  app code loads, and the run refuses to start if anything still
  points at live data.
- The test runner now works in a downloaded copy without git, and
  never copies your history, uploads or keys into a test snapshot.
- Windows fixes: the performance tests collect again, cross-process
  flag tests use spawn, file reading is UTF-8 everywhere (no more
  cp1252 failures), path comparisons use forward slashes, and the
  design-slop gate's waivers match Windows paths again (CRLF was
  innocent — backslash paths were the cause).
- Code-graph review: ~19 s warm down to ~0.01 s (a quadratic orphan
  scan); findings identical. Cold graph build unchanged.
### Phase 23 P23-LINK-DEVICE — link a phone that actually opens (2026-12-15)

- Fixed "phone scans the QR but the page doesn't open": Sangam
  started the usual way only listened on the laptop itself, yet
  still showed a pairing QR. Now turning on LAN mode makes the
  next normal start listen on your Wi-Fi too (no special command),
  and pairing is paused with plain steps until a phone can really
  connect — including allowing Python through the Windows
  firewall on Private networks.
- The QR now carries your real Wi-Fi address, not a virtual
  adapter (VirtualBox/VMware/WSL/VPN) address your phone cannot
  reach, and never a laptop-only address. The exact address is
  shown under the QR for typing by hand, with a short
  "Phone page not opening?" checklist (same Wi-Fi, not guest
  Wi-Fi or mobile data).
- Counts 729/4/0, local only.
### Phase 23 P23-OFFICE — imported sheets keep what they say (2026-12-14)

- Opening an Excel or OpenDocument sheet now keeps cell links,
  cell notes, hidden sheets (labelled in the tab bar) and the
  time part of date-times — all of which used to vanish or come
  back visible without a word. Saving back to Excel/ODS restores
  them; verified against real LibreOffice.
- Codes with leading zeros (00123) stay exactly as written
  instead of turning into 123, while totals over them still add
  up. Text starting with +, @ or - no longer gains a stray
  apostrophe in Excel.
- CSV files saved as UTF-16 ("Unicode text"), older Windows
  encoding, or pipe-delimited now open correctly; a CSV export
  says plainly when other sheets, links or notes could not fit
  in it. Counts 729/4/0, local only.
### Phase 23 P23-RAG-EXTRACT — accented search, resume that survives closing the tab (2026-12-14)

- Searching "resume" now finds "résumé" in your files and memory,
  and "github"/"iphone" find "GitHub"/"iPhone" — two-accent and
  mixed-case words used to slip past the keyword search. Citation
  quotes keep the accented evidence word instead of cutting it.
- A paused search-index refresh now survives closing the tab:
  reopen Files and it says where it paused and offers Resume,
  with the failed-files list kept too. The saved place is tied
  to your account on this browser, never shared with another.
- A web page that only shows its real content after JavaScript
  runs is now called out honestly: extraction warns the copy may
  be incomplete instead of presenting a near-empty shell as the
  whole page. Sangam still does not run page JavaScript.
- Counts 729/4/0, local only.
### Phase 23 P23-AUTO-AGENT — automation/agent reliability (2026-12-14)

- Secrets stay out of the places you inspect: the approval tray
  preview, workflow run history, shared workflow bundles, and
  automation check history now also catch bare provider keys,
  nested credential objects, and session/private/signing key
  fields that used to slip through — while ordinary values stay
  readable so you can still judge what happened.
- Workflow steps can now read hyphenated step names and list items
  in templates (`{{nodes.my-step.output}}`,
  `{{nodes.a.items.1}}`); before, the literal placeholder text
  silently reached the step.
- A code step no longer silently ignores parts of the expression
  (keyword arguments and `**` unpacking now work, a bad one fails
  plainly), and a result that cannot be stored fails the step
  honestly instead of breaking the run record.
- "New email / new message" triggers no longer miss a message
  that arrives in the same instant another is deleted.
- 7 new tests (6 failing-first); counts 729/4/0, local only.
### Phase 23 P23-UI16 — dialogs keep keyboard focus and speak up (2026-12-14)

- Dialogs now truly keep Tab inside: clicking plain text in a
  dialog and pressing Tab used to walk the page behind it. Focus
  returns into the dialog, and a confirmation opened over another
  dialog keeps Tab until it closes.
- The search overlay (opening Sangam with a search link) traps and
  restores focus, says "Type something to search for." instead of
  silently keeping old results, and offers Try again when a
  search fails.
- Filling in prompt variables marks the missing fields (and says
  which are required) instead of only showing a message; the skill
  importer opens on its first field, explains empty or bad
  addresses, and its disabled Save draft button states why.
- Verified with 5 new tests, 67 neighbour tests, and a 26-check
  browser probe; first load stays inside budget (454,962 B gz).
  Counts 729/4/0, local only.

### Phase 23 P23-CREATIVE-EVERYDAY — units, duotone, subtitle timing, working days, readability (2026-12-14)

- Convert units in plain words ("5 km to miles", "100 c to f",
  "1 acre to sqft") in Text tools — length, weight, temperature,
  volume, area, data, speed and time, all on this device.
- Photo finishing gains Duotone (ink-and-paper poster look) and
  Vignette (gentle dark corners) beside Sepia and the watermark.
- Subtitles can be made as WebVTT for web players, and existing
  subtitles can be moved earlier or later by seconds when they
  run ahead of the voices; words are never changed.
- Dates can add working days, skipping weekends (holidays are
  not known, and it says so); word count now also estimates how
  easy the text is to read, labelled as an estimate.
- All local, no AI, no new route/tool/table; counts 729/4/0,
  language held, flagged untouched, local only.
### Phase 23 P23-PERF-STRESS — big files no longer stall checks (2026-12-14)

- Checking a large generated JavaScript file for completeness,
  listing its symbols, and scanning a long reply for robotic
  rhythm were all quadratic — a 367 KB file took about 4.5 seconds
  of CPU, and 2,000 nested functions (30 KB) over 4 seconds. All
  now run in well under a tenth of that, with identical results
  (fuzz-checked against the old code). A skill with a 20,000-item
  validation checklist likewise checks instantly instead of
  taking over 5 seconds.
- Saving hive, council and cassette files no longer lets two
  simultaneous saves overwrite each other's half-written
  temporary file, and creating hive agents at the same time can
  no longer silently lose one.
- Cold start was re-profiled and honestly left as is: what
  remains is distinct work, not repeats. Counts 729/4/0, local
  only.
### Phase 23 P23-DOCS — docs accuracy audit (2026-12-14; base `cfbe1150`)

- Docs-only sweep against the measured Phase 22 tree (1,327
  routes, 111 modules, 182 tables, Alembic 66, 155 JS, 485 test
  files, 135 schema settings, 65 agent tools, 46 step types,
  20 artwork / 68 variants, 179 icons, 46 indexed skills,
  first-load 454,972 B gz — each re-measured, not trusted):
  README gains the missing Phase 22 shape/milestone line;
  ARCHITECTURE §15 heading/TOC now name Phase 22, the test-tree
  count is 485, Phase 21-close pointers move to Phase 22, and two
  merge-duplicated paragraphs (startup imports, Alembic chain —
  one stale copy each) are de-duplicated to the current text;
  docs/* snapshot pointers refreshed to Phase 22 close (suite
  7,027 passed-equivalent); notices/register adapted-code range
  A1–A129 now runs through Phase 22 (A129 extended, no new row);
  DESIGN.md records the UI round 15 keyboard journeys and
  docs/DESIGN.md token line references were re-read exact.
  Counts 729/4/0, i18n held, local only.

### Phase 22 complete — OpenDocument whole, search index safe, lease, keyboard (2026-12-14)

- ODS export/import carries charts, saved filter and print
  areas, ODP keeps picture crop; search-index refresh is safe,
  resumable and visible in Files; the same automation cannot run
  twice across processes (durable lease, Alembic 66); slide
  blocks and Create menus work fully by keyboard; colour-vision
  check, subtitles, pattern tester, photo-details check and text
  watermark work locally with no AI.
- Milestone-verified: 7,027 passed-equivalent / 0 genuine /
  112 skipped of 7,139 collected (24 reconciled sections +
  integration 42/42; no single green full run claimed);
  browser tabs 406 + smoke 155 PASS. Shape: 1,327 routes,
  111 modules, 182 tables, Alembic 66, 155 frontend JS,
  485 test files, 65 agent tools, 46 step types, first-load
  454,972 B gzipped. Counts 729/4/0, local only.

### Phase 22 P22-OFFICE — ODS charts/filters/print areas, ODP crop (2026-12-14)

- A spreadsheet saved as OpenDocument (.ods) now keeps its charts
  (real embedded charts over the same cells, so editing numbers
  redraws them), its saved filter (with the hidden rows still
  hidden) and its print areas — the last things the ODS export
  used to leave behind. Opening an .ods file brings charts,
  filter, print areas, column widths and frozen panes back in.
- Cropped pictures in slides stay cropped in OpenDocument (.odp)
  too, with the original picture kept in the file; picture alt
  text now travels into both .odp and PowerPoint for screen
  readers.
- Verified against real LibreOffice (charts draw, filtered rows
  stay hidden, print areas page correctly, crop shows exactly
  the chosen slice) plus 6 new tests; counts 729/4/0, local only.
### Phase 22 P22-RAG-EXTRACT — search index refresh you can see and stop (2026-12-14)

- Files now has a Search index panel: how many files are
  searchable, how many still use an older split, and refresh
  buttons with progress, Stop, Resume and Retry failed. A file
  that fails keeps its old search entries — refreshing can no
  longer leave a file unsearchable.
- Refreshing uses your own chunk settings (it silently used
  fixed defaults before), can refresh only the files that need
  it, and works past the old silent 200-file cap in batches.
- Searching "CAFÉ" finds "café", and an unaccented search word
  now also finds accented text in documents.
### Phase 22 P22-AUTO-AGENT — automation/agent reliability (2026-12-14)

- The same automation can no longer run twice at once even from
  two Sangam processes sharing one database: a durable run lease
  (claim, heartbeat, stale takeover after a crash) refuses the
  duplicate honestly instead of duplicating chats or model spend.
- An approval you give at the exact moment the wait times out is
  now honoured instead of being reported as a timeout and skipped.
- A timed-out tool whose work is still running in the background
  is never retried on top of itself; identical "create" calls
  repeated anywhere in one planned batch still create only once;
  argument repair no longer guesses between two equally-matching
  options.
- Shape: two lease columns on `automations`, Alembic 66
  (`p22auto1a2b3`); no new routes/tools/tables. Counts 729/4/0,
  local only.
### Phase 22 P22-UI15 — slides and Create menus work by keyboard (2026-12-14)

- Slide blocks are no longer mouse-only: Tab to a block, arrow
  keys move it, Alt+arrows resize, Enter edits its words, and the
  block tools appear on focus. Focus stays where you were when
  slides move or re-render, a new block is focused ready to type,
  and editing no longer selects (and risks wiping) all the words.
- Create's New blank and Export menus now work like History:
  arrows open and move, Escape closes back to the button, tabbing
  away closes, and menus stay fully on a phone screen.
- Verified: 4 new failing-first pins, 59 neighbour tests, modules
  155/155, slop 0 FAIL, Chromium probe 15/15 (internal). Counts
  729/4/0, local only.
### Phase 22 P22-CREATIVE-EVERYDAY — colour vision, subtitles, pattern tester, photo check, watermark (2026-12-14)

- Colour checker now shows how a colour pair looks with common
  colour-vision differences, so red/green designs that collapse are
  caught before printing.
- Transcripts become subtitles (.srt): timed from the transcript's
  own timestamps when present, estimated — and said so — when not;
  words unchanged. Voice studio can download them directly.
- A pattern (regex) tester with a time limit, so a runaway pattern
  stops instead of hanging Sangam.
- "Check photo details" before sharing: whether location, camera
  or written details ride along (presence only, values never
  shown), plus "Add text to photo" for a name/date watermark.
- All local, no AI, no new route/tool/table; counts 729/4/0,
  language held, flagged untouched, local only.
### Phase 22 P22-PERF-STRESS — faster start, stress hardening (2026-12-14)

- Cold start builds 200 fewer field adapters (849 → 649; fields
  differing only by alias now share one) and caches path-parameter
  names; import CPU median 3.98 s → 3.91 s interleaved, OpenAPI
  byte-identical.
- Pulling phone numbers out of a huge paste no longer hangs
  (quadratic suffix scan removed, collection stops at the cap);
  the repetition checker is linear now too.
- Agent file writes and artifact saves are atomic — a disk-full
  mid-write keeps the original file — and edit failures say so
  plainly instead of crashing.
- A corrupt hive registry/message file degrades instead of
  crashing, and re-creating an agent never wipes its memory.
- Verified: 10 new failing-first tests; neighbours 172 passed.
  Counts 729/4/0, local only.
### Phase 22 P22-DOCS — docs accuracy audit (2026-12-14; base `807fb3b5`)

- Docs-only sweep against the measured Phase 21 tree (1,327
  routes, 111 modules, 182 tables, Alembic 65, 155 JS, 479 test
  files, 135 schema settings, 65 agent tools, 46 step types,
  20 artwork / 68 variants, 179 icons, 46 indexed skills,
  first-load 454,891 B gz — each re-measured, not trusted):
  README gains the missing Phase 21 shape/milestone line and
  OpenDocument export both ways (Create row + export table);
  ARCHITECTURE §15 heading/TOC now name Phase 21, the stale
  420-test-file tree count is 479, and Phase 20-close pointers
  move to Phase 21; docs/* snapshot pointers refreshed to
  Phase 21 close (suite 6,944 passed-equivalent); DESIGN.md
  loading now records the UI round 14 one-calm-announcement
  pattern and docs/DESIGN.md token line references were
  re-read exact. Counts 729/4/0, i18n held, local only.

### Phase 21 complete — OpenDocument both ways, knowledge whole, calm loading (2026-12-14)

- Sangam work saves as OpenDocument (.odt/.ods/.odp) as well as
  opening it; long documents are fully searchable (a chunking
  bug hid everything past the first part of a long paragraph);
  automations and approvals are harder to duplicate or leak;
  loading is one calm announcement instead of many; photo
  colours, rounded/fit photos, transcript tidy and contact
  extraction work locally with no AI.
- Milestone-verified: 6,944 passed-equivalent / 0 genuine /
  112 skipped of 7,056 collected (24 reconciled sections +
  integration 42/42; no single green full run claimed);
  browser tabs 406 + smoke 155 PASS. Shape: 1,327 routes,
  111 modules, 182 tables, Alembic 65, 155 frontend JS,
  479 test files, 65 agent tools, 46 step types, first-load
  454,891 B gzipped. Counts 729/4/0, local only.

### Phase 21 P21-OFFICE — OpenDocument export, formatting kept (2026-12-14)

- Sangam files now save as OpenDocument too: documents as .odt,
  spreadsheets as .ods (formulas, typed values, frozen panes),
  slides as .odp (positioned blocks, pictures, speaker notes) —
  the format LibreOffice saves, so work moves both ways. Anything
  a format cannot carry yet is stated in the export note.
- Bold, italic, code and links typed in a document now survive
  Word, web-page and OpenDocument export instead of being stripped.
- Speaker notes written in markdown slides become real speaker
  notes in PowerPoint/OpenDocument, not a visible bullet.
- A document with a Hindi (or any-script) title downloads with its
  own name instead of underscores.
- Verified against real LibreOffice (files open and formulas
  calculate) plus 13 new round-trip tests; counts 729/4/0,
  local only.
### Phase 21 P21-EXTRACT — extraction / knowledge / search depth (2026-12-14)

- Long paragraphs are no longer cut off in your knowledge:
  everything past the first chunk of a big paragraph used to be
  missing from search. Chunking now splits at sentence/word
  boundaries with overlap, in every chunk mode.
- Keyword search understands accented and non-English words
  ("cafe" finds "café"; Hindi text is searchable), citation
  quotes keep the evidence words, and knowledge search ranks
  exact filename/title matches first and applies tag/type
  filters before limiting, so matches are not crowded out.
- Reading web pages handles pages that omit closing tags
  (paragraphs, lists, tables, definitions), keeps
  details/summary headings, abbreviation expansions, dates and
  quote sources.
- Saving pages is honest: different URLs that differ only in
  their query no longer dedupe into one another, and a failed
  index says so instead of reporting success.
- Verified: 18 new failing-first tests pass; neighbours
  76 + 207 + 37 passed in sections. Counts 729/4/0, local only.
### Phase 21 P21-AUTO-AGENT — automation + agent reliability (2026-12-14; base `fd52bdd6`)

- A planned tool call that needs another call's result no longer
  runs when that call failed — it says plainly it was not run
  instead of acting blind; calls with impossible dependencies
  wait instead of proceeding during an approval.
- A weaker model reusing one tool-call id for two calls now gets
  both results back (the second no longer overwrites the first).
- Approval previews hide secrets in every spelling
  (`x-api-key`, `auth`, `cookie`, inside commands and URLs), an
  approval decision is recorded exactly once and can no longer
  be overwritten or flipped by a second decision, and the live
  approval gate never approves on a truthy "false".
- The same automation cannot run twice at the same time:
  run-now racing the schedule is refused honestly ("already
  running") instead of duplicating chats or model spend.
- Argument repair never invents NaN/infinity numbers, and Undo
  is only offered with a real id. Email still never auto-sends;
  agent-drafted automations still never turn themselves on.
- Verified: new suite 9 passed (8 failed before the fix);
  isolated neighbours 112 + 229 passed. Counts 729/4/0,
  local only.
### Phase 21 P21-UI14 — UI round 14, calm loading announcements (2026-12-14)

- Loading placeholders now share one calm pattern everywhere:
  skeleton lines for the eyes, the panel marked busy, and a
  single quiet "Loading…" for screen readers only if the wait
  is real — no pile of announcements when many sections load
  together, and fast loads stay silent. Selects that are still
  loading are properly disabled until their choices arrive.
- The workflow canvas "Connect" port works from the keyboard
  (it was swallowed by the node), selected nodes say so, and
  Shift+Enter multi-selects. Smooth scrolling now respects
  reduced-motion everywhere, and delegating without an agent
  says what to do instead of doing nothing.
- Verified: 62 targeted tests passed, frontend modules
  155/155, design-slop 0 FAIL, Chromium probe 13/13, first
  load 454,891 B gz. Counts 729/4/0, local only.
### Phase 21 P21-CREATIVE-EVERYDAY — photo colours, transcript tidy, pull-out tools (2026-12-14)

- Colours from a photo: pick a picture and Sangam lists its main
  colours with shares and readable text colours, so a poster can
  match the photo. The colour checker also shows even steps from a
  colour to its background. All on this device; the photo is not
  stored.
- Photo finishing: rounded corners (see-through PNG) and fit
  square / 16:9 without cropping anything out — the extra space is
  a blurred copy of the photo itself, honestly labelled.
- Voice: Tidy transcript removes um/uh, stutters and timestamps and
  fixes capitals, without rewriting your words. Text tools can also
  pull emails, links and phone numbers out of messy text.
- Verified: new tests 5 failing-first → passed; neighbours 51
  passed. Counts 729/4/0, local only.
### Phase 21 P21-PERF-STRESS — faster cold start, stress edges (2026-12-14)

- Cold start a little faster again: repeated route-parameter
  analysis is cached (import CPU median 3.97s → 3.86s measured
  interleaved; `SANGAM_ANALYZE_CACHE=0` restores stock FastAPI),
  with the API description byte-identical.
- Two paste-a-huge-document freezes fixed: JSON→CSV with
  thousands of distinct keys (0.60s → 0.01s) and feed reading
  with thousands of categories (0.46s → 0.03s); big feeds no
  longer build entries they will discard (20k items 0.72s →
  0.08s), caps and warnings unchanged.
- Deeply nested JSON/XML in the format tools now refuses
  honestly instead of crashing; regenerating the LAN
  certificate can no longer leave a mismatched key/cert pair
  if the disk fills mid-write, and the private key is
  owner-only from its first byte.
- Counts 729/4/0, local only.
### Phase 21 P21-DOCS — docs accuracy audit (2026-12-14; base `fd52bdd6`)

- Docs-only sweep against the measured Phase 20 tree (1,327
  routes, 111 modules, 182 tables, Alembic 65, 155 JS, 473 test
  files, 29 tabs, 65 tools, 46/47 steps, 135 settings, 20
  artwork / 68 variants, 179 icons, 46 skills, first-load
  454,520 B gz — each re-measured, not trusted): README Phase 19
  first-load corrected to 453,988 B and the missing Phase 20
  version-story paragraph added, LibreOffice formats added to
  the format table + Create highlight, skill-pack list corrected
  to the seven packs on disk; ARCHITECTURE Alembic chain
  corrected to 65 revisions / head `p19auto1a2b3` / 182-table
  metadata (was 63 / `p15perf1a2b3` / 180); ALL_IN_ONE, runbook,
  TEST_EVIDENCE, UI, studio/audit and repo-coverage pointers
  refreshed to Phase 20 close; Phase 20 shape line added above.
  Dated history untouched. Counts 729/4/0; i18n held; flagged
  untouched; local only, no push.


### Phase 20 complete — LibreOffice files, extraction depth, honest automation (2026-12-14)

- LibreOffice files open in Sangam: ODT/ODS/ODP documents,
  spreadsheets (ODS opens as an editable workbook) and
  presentations, plus Word text boxes, endnotes and comments
  kept and labelled instead of dropped.
- Reading web pages keeps every post on listing pages, states
  every cap honestly, and understands feeds, sitemaps and
  Markdown; automation schedules fire on the right days and
  impossible check values fail honestly instead of silently.
- UI round 13: copy/warning/blocked/lazy failures tell the
  truth, slide Present traps focus properly, mobile heights
  and touch targets comfortable. Colour palettes, sepia/
  invert/border photo touches, clean-for-reading voice prep,
  encode/hash/compare text tools — all local, no AI needed.
- A spreadsheet slowness that froze big sheets is fixed
  (15.2s → 0.07s), cold start is a little faster.
- Verified: 6,882 tests passed-equivalent (0 genuine
  failures, 112 skipped, reconciled in sections), browser
  checks 406 + 155 PASS. Shape: 1,327 `/api` routes, 111 route
  modules, 182 tables, Alembic 65, 155 frontend JS, 473 test
  files, 29 tabs, 65 agent tools, 46 step types / 47-entry
  catalogue, 135 settings, 20 artwork / 68 variants, 179 icons,
  46 skills, first-load 454,520 B gz. Counts 729/4/0, local only.

### Phase 20 P20-DOCS — docs accuracy audit (2026-12-14; base `2acee703`)

- Docs-only sweep against the measured Phase 19 tree (1,327
  routes, 111 modules, 182 tables, Alembic 65, 155 JS, 467 test
  files, 29 tabs, 65 tools, 46/47 steps, 135 settings, 20
  artwork / 68 variants, 179 icons, 46 skills, first-load
  453,988 B gz): corrected stale current-state claims the
  Phase 19 milestone left behind (ARCH §15 span + shape intro,
  CODEX head, runbook §6 Alembic 65/`p19auto1a2b3`, UI refresh
  line, ALL_IN_ONE Phases 3–19, DESIGN line 5213, notices +
  register A1–A129 through Phase 19 with the A128 extension,
  credits skill count); dated history untouched. The
  @leadgenman post's remaining teams stay UNVERIFIED, nothing
  invented. Evidence: isolated doc pins 147 passed / 1 skipped
  + first-load budget 1 passed, checkers exit 0. Counts
  729/4/0; i18n held; flagged untouched; local only, no push.
  Record: `docs/planning/phase20/P20-DOCS.md`.

### Phase 19 complete — plan first, office fidelity, honest feedback (2026-12-14)

- Chat Agent gained "Plan first": the agent shows its steps for
  your approval (edit, note, or skip each one) before changing
  anything, and approving a plan never pre-approves a risky
  action.
- Office files come in whole (Word/PowerPoint/CSV/Excel/PDF
  tables), everyday lists are searchable with exact counts and
  export/import, automations can no longer run twice from a
  double click or retry, large documents no longer hang, and
  copy/delete actions always tell the truth.
- Verified: 6,852 tests passed-equivalent (0 genuine failures,
  112 skipped, reconciled in sections), browser checks 406 +
  155 PASS. Counts 729/4/0, local only.

### Phase 19 P19-OFFICE — office files come in whole (2026-12-14)

- A Word document now keeps its shape when you bring it in: tables
  stay between the paragraphs around them with their rows intact,
  and headers, footers and footnotes are kept instead of dropped.
- A PowerPoint deck keeps its tables, chart numbers, grouped labels
  and speaker notes (labelled as notes).
- CSV files from Excel in other locales (semicolon, tab or pipe
  separated, older Windows encoding) read correctly, codes like
  00123 stay as written, and if a file is longer than Sangam reads,
  it says so instead of silently stopping. Excel sheets no longer
  arrive padded with hundreds of empty columns.
- Tables in a PDF are rebuilt as proper rows when their columns
  clearly line up; ordinary paragraphs are never turned into tables.
### Phase 19 P19-UI12 — UI round 12 (2026-12-14)

- Honest feedback everywhere: a share link that could not be
  copied no longer claims it was (the link is shown instead),
  copy failures answer, and turning a server off or removing it
  reports failure instead of pretending.
- Deleting a diary entry, email draft, watched folder, tool
  server, CalDAV account, or a memory now asks first and says
  plainly if it could not be done.
- Screen readers hear "Thinking…" once, not the elapsed seconds
  every second; the dictation timer and QR codes have usable
  names. On touch screens message actions are visible instead of
  invisible-but-tappable, and the settings Reset button cannot be
  tapped while invisible.
- Long lists say what they show ("Showing the first 10 of …"):
  diagnosis findings, feed entries, poster pictures, live runs,
  proof claims, generated outlines, top memories. Failed lists
  offer Try again, and the last "Request failed (NNN)" messages
  now use plain words. Counts 729/4/0, local only.
### Phase 19 P19-PERF-STRESS — large documents no longer hang (2026-12-14)

- Summarising a long document with no sentence breaks (a log dump
  or minified text) used to hang; it now finishes in well under a
  second with a bounded summary. Comparing documents with thousands
  of sections is similarly fast, and the comparison says when its
  section matching used the bounded search.
- Reports from two large documents work instead of being refused,
  key facts are capped with true counts shown, cross-file synthesis
  enforces the same size limit as everything else, and structured
  extraction with many fields is ~15x faster. Document tools no
  longer freeze the rest of Sangam while they run.
- Avatar, media, design, gateway, extension and skill-pack state
  files are written atomically, so a disk-full or crash mid-save
  cannot destroy the previous copy.
### Phase 19 P19-EVERYDAY — everyday lists you can find + get back (2026-12-14)

- Your lists & money: search your lists, sort by newest/oldest/due/
  title, and "Show more entries" past the old 100 cap with an exact
  "Showing X of Y". The note field can now be written and is shown.
  Summary counts are exact, the export is complete, and "Import my
  life data" brings an export back — added only, duplicates skipped,
  nothing deleted or replaced.
- Quick notes: "Showing X of Y notes" + "Show more notes", plus
  Export notes / Import notes for moving or restoring them. Share
  links never travel in an export; imported notes start private.
- Goals, tasks, project tasks and email drafts page with exact
  totals and Show-more buttons; task status filtering happens on
  the server. Drafts are still never auto-sent.

### Phase 19 P19-DOCS — docs accuracy audit (2026-12-14; base `cf2ca44a`)

- Docs-only sweep against the measured Phase 18 tree (1,323
  routes, 111 modules, 182 tables, Alembic 64, 155 JS, 461 test
  files, 29 tabs, 65 tools, 46 step types / 47 catalogue, 135
  settings, 20 artwork / 68 variants, 179 icons, 46 skills,
  first-load 453,383 B gz — the milestone gallery fix moved it
  from the P18-UI11 figure of 453,332 B): corrected stale
  current-state claims in README (1,323 routes, Phase 18 version
  story), ARCHITECTURE (§15 span, §12.1 461 files + Phase 18
  milestone, Phase 18 shape intro), ALL_IN_ONE snapshot,
  operator runbook + studio-audit pointers, TEST_EVIDENCE latest
  milestone, UI refresh line, docs/DESIGN OLED line ref
  (`style.css:5211`), THIRD_PARTY_NOTICES (A1–A129 through
  Phase 18 + Phase 18 native-work row), adapted-code register
  head, CODEX head pointer, RESUME first-load figures, and the
  missing Phase 18 complete entry below. History sections
  untouched. The @leadgenman post's remaining teams stay
  UNVERIFIED — no names invented (record:
  `docs/planning/phase19/P19-DOCS.md`). Counts 729/4/0; i18n
  held; flagged untouched; local only, no push.

### Phase 18 complete (2026-12-14)

- Research-plan review before anything runs, deeper structured
  web extraction (tables, metadata, feeds, document URLs),
  everyday no-AI tools (loan/EMI, GST, dates/age, text, colour
  contrast, photo shrinker), automation/agent reliability (no
  fake success), UI round 11 unseen-states pass, measured
  perf/stress hardening (document compare no longer hangs), and
  docs accuracy. Verification: 6,794 passed-equivalent / 0
  genuine / 112 skipped of 6,906 collected (reconciled in
  sections), smoke 155 PASS, tabs 406 PASS. Shape: 1,323 `/api`
  routes, 111 route modules, 182 tables, Alembic 64, 155
  frontend JS, 461 test files, 29 tabs, 65 agent tools, 46 step
  types / 47-entry catalogue, 135 settings, 20 artwork / 68
  variants, 179 icons, 46 skills, first-load 453,383 B gz.
  Counts 729/4/0, local only.

### Phase 18 P18-PLAN — plan annotation beyond code-agent (2026-12-14)

- Research plans can be reviewed before anything runs: "Review
  the plan first" shows the planned searches; edit any search,
  add a note (it joins that search), or skip it, then approve
  and run exactly that plan — or reject it and nothing is
  searched. A reviewed plan is never silently replaced by a
  planner.
- Guided lifecycle runs: the plan stage's steps can be edited,
  noted, or skipped at the build-stage approval gate on the run
  board; the build stage follows the version you approved,
  skipped steps included as do-not-do.
### Phase 18 P18-EXTRACT — structured extraction depth (2026-12-14)

- Reading a link now goes deeper, still local and provider-free:
  tables are spreadsheet-ready (caption, merged-cell expansion,
  CSV download from the Knowledge preview, header-keyed records; a
  first data row is never mistaken for a header), lists keep their
  nesting and checkboxes, links are classified
  (internal/external/email/phone), images use the largest srcset
  candidate with figure captions, headings carry anchors, code
  blocks keep their language, and metadata includes
  OpenGraph/Twitter, keywords, modified date, JSON-LD structured
  data (author/date fallbacks) and discovered feeds.
- Feed links (RSS/Atom/JSON Feed) return structured entries, and
  PDF, CSV and JSON document links are read instead of refused —
  PDF page text with document metadata (scanned/password PDFs fail
  plainly), CSV as a table, JSON as structured data. XML entity
  declarations are refused; caps (table rows, feed entries, PDF
  pages) are stated as warnings. Same SSRF-pinned, robots-
  respecting fetch; no new routes, tools or tables. Counts
  729/4/0, local only.
### Phase 18 — P18-EVERYDAY everyday tools depth (2026-12-14)

- No-AI first, all stateless (nothing stored): loan EMI with
  year-by-year balance, savings interest, GST add/remove, discount,
  currency only at a rate you enter (no live feed, never invented),
  dates/age/working-days and add-to-a-date, text tools (count, case,
  tidy lines, link name, markdown table), colour convert with WCAG
  contrast check, and a photo shrinker (resize/convert/shrink under a
  KB limit for form uploads, location/camera details removed).
  Unit converter widened (area incl. acre/sqft, speed, data with
  decimal vs binary kept apart, cooking measures). Agent
  `everyday_tool` gains read-only money/dates/text/colour actions;
  passwords and photos stay out of chat. Routes 1,317 → 1,322.
  Counts 729/4/0, language held, flagged untouched, local only.
### Phase 18 — P18-AUTO-AGENT reliability hunt (2026-12-14; base `a9fcd035`)

- Failing-first fixes: AI-drafted chat automations now deliver
  their actual message (they delivered an empty chat recorded as
  completed); truncated or filtered model replies are honest
  errors, not complete answers; a saved "deny always" choice now
  blocks the pause/ask tools too, and "ask" gates the pause;
  oversized or deeply-nested tool arguments are refused with a
  clear message instead of reaching handlers or crashing; a
  reused tool-call id for a different call executes instead of
  replaying the first call's result; background approval requests
  can actually be approved by their owner; unchecking "Notify on
  change" really stays quiet on success; Undo is no longer
  offered for failed results. Email still has no send tool.
  Counts 729/4/0, local only.
### Phase 18 P18-UI11 — UI round 11 (2026-12-14)

- Unseen-states pass (long content, many items, narrow widths,
  dark/high-contrast): keyboard focus on text fields is a real ring
  again, Windows high-contrast keeps focus and selected state
  visible, gallery actions work by keyboard and touch and the image
  itself opens by keyboard, the focus timer stops announcing every
  second, superseding a learning is an inline form (no browser
  prompt boxes), lists that cap say "showing the first N of M"
  (life entries, mind map, domain nodes, page outline, run steps,
  pinned models, gallery), a split-bill line that cannot be read is
  named instead of dropped from the total, QR download refuses a
  blank picture, copy buttons answer back, teach/habit/saved-run
  errors offer Try again, generic server errors use plain words,
  toasts pause while read, life/habit delete asks first, plan
  approval explains itself when every step is skipped, and per-item
  buttons (devices, tokens, approvals, suggestions...) are named.
### Phase 18 P18-PERF-STRESS (2026-12-14)

- Comparing two long documents no longer hangs (exact similarity for
  small pairs, fast word-based similarity for large ones, method
  stated); entity scanning no longer stalls on long text; tool
  servers (MCP) that send corrupt or very large replies no longer
  kill every pending request; rejecting a hunk, restoring files and
  merging memory notes are now crash/disk-full safe (the current
  file is never truncated by a failed write); the code-map cache is
  bounded so memory stays flat on a weak laptop.
### Phase 18 P18-DOCS — docs accuracy + reference honesty (2026-12-14; base `a9fcd035`)

- Docs-only sweep against the measured Phase 17 tree (1,317
  routes, 111 modules, 182 tables, Alembic 64, 155 JS, 455 test
  files, 29 tabs, 65 tools, 46 step types / 47 catalogue, 135
  settings, 20 artwork / 68 variants, 179 icons, 46 skills,
  first-load 452,367 B gz): corrected stale current-state claims
  in README (65 tools, 47 palette steps), ARCHITECTURE (§15 span,
  111 modules / 4 helpers, 182-table intro, Phase 17 shape
  intro, 65 result schemas), ALL_IN_ONE snapshot, operator
  runbook schema counts, TEST_EVIDENCE latest milestone, UI
  refresh lines, docs/DESIGN OLED line ref, THIRD_PARTY_NOTICES
  (179 icons, A1–A129 range, Phase 17 native-work row),
  THIRD_PARTY_CREDITS skill count (46/47), adapted-code register
  head + 95 inventoried names, CODEX head pointer, RESUME
  superseded-table pointer. History sections untouched. The
  @leadgenman post's remaining teams were re-checked and stay
  UNVERIFIED — no transcription found, other "30 skills" lists
  not imported, no names invented (record:
  `docs/planning/phase18/P18-DOCS.md`). Counts 729/4/0; i18n
  held; flagged untouched; local only, no push.

### Phase 17 complete (2026-12-14)

- Daily-driver deepening, no-AI first: inline plan annotation
  (edit/comment/skip per step before approving), structured web
  page extraction that runs locally, everyday tools (PDF
  merge/pages/rotate/shrink, JSON/CSV/XML tidy+check, password
  maker, QR maker, split-a-bill with settle-up, habits, focus
  timer), UI round 10 keyboard/plain-language pass, automation
  and agent reliability fixes (no more fake success), and
  measured performance wins (calendar, knowledge counts).
  Verification: 6,728 passed-equivalent / 0 genuine / 112 skipped
  of 6,840 collected (reconciled in sections), smoke 155 PASS,
  tabs 406 PASS. Shape: 1,317 `/api` routes, 111 route modules,
  182 tables, Alembic 64, 155 frontend JS, 455 test files, 29 tabs,
  65 agent tools, 46 step types / 47-entry catalogue, 135 settings,
  20 artwork / 68 variants, 179 icons, 46 skills, first-load
  452,367 B gz. Counts 729/4/0, local only.

### Phase 17 P17-UI10 — UI round 10 (2026-12-14)

- Every repeated list and toolbar is now one keyboard Tab stop
  with arrow-key movement: model-fit rows, sharing lists, calendar
  events/subscriptions/life entries, skill drafts, tool servers,
  poster toolbars/layers/colours/artwork, and the composer format
  bar. Published-page actions are named per page, load errors
  offer Try again, and two places that showed raw JSON now use
  plain words.
### Phase 17 — P17-AUTO-AGENT reliability hunt (2026-12-14; base `4be7255a`)

- Failing-first fixes: agent automations that error or end without
  an answer now record a failed run (never fake "completed", check
  changes retry); empty model replies are honest errors, not the
  answer "Done."; `diary_write` actually asks for approval
  (ask-tier gate was bypassed by loop interception);
  agent-created automations are always saved off as drafts
  (`enabled=true` ignored); weak-provider tool-call shapes
  (flat/function_call wrappers, dict/fenced/double-encoded
  arguments, unhashable ids, garbage planner inputs) no longer
  crash or burn the run; repeated identical refused/malformed/
  intercepted calls trip loop detection; corrupt partial-rerun
  history re-runs instead of crashing; boolean run caps are not a
  cap of 1. Email still has no send tool. New tests 14, neighbours
  green (2 scratch-disk artifacts proven standalone). Counts
  729/4/0; i18n held; local only, no push.
### Phase 17 P17-PERF-STRESS (2026-12-14)

- Calendar search no longer walks old recurring series day by day
  (200 daily series since 2016: 3.8 s -> 5 ms per search; very old
  daily series resolve to their true next date). Knowledge-base
  status reuses a mutation-guarded chunk count instead of scanning
  the whole index per call. Memory search runs one recall per page
  instead of three. Analytics aggregation extracts each row's
  numbers once.
- Stress fixes: log/error redaction no longer hangs on long
  token-like text (3.4 s -> 16 ms at 50k characters; the memory
  retain-time scan shared the pattern), and document editing refuses
  zip-bomb documents (expanding past 64 MB) with a plain message
  instead of inflating them into memory.
### Phase 17 — P17-PLAN inline plan annotation (2026-12-14)

- Code Agent Plan mode now ends with a reviewable plan: edit,
  comment on, or skip individual steps inline, then approve,
  approve with changes, or reject. The annotated plan is what the
  build run actually receives — edited steps replace the
  originals, comments ride as guidance, skipped steps are explicit
  do-not-do items. Decisions are owner-scoped, apply exactly once,
  and are recorded on the run. Routes 1,307 -> 1,308
  (`POST /api/code-agent/plan/decide`). Counts 729/4/0; local only.
### Phase 17 — P17-EXTRACT structured web extraction (2026-12-14)

- Paste a link, read the page cleanly: title, main text as
  Markdown, headings outline, links, images, tables, author/date/
  description where the page states them, word count and reading
  time — local and provider-free (stdlib parsing over Sangam's
  SSRF-pinned, robots-respecting fetcher; redirects re-validated
  per hop, 2 MB cap). Knowledge > Files > Add from URL gains
  "Read page" preview + "Save to Knowledge" (owner-scoped,
  deduped, indexed). Any model can use the read-only
  `extract_web_page` agent tool (64 tools); automations gain the
  "Read a web page" step (46 step types / 47-entry catalogue).
  Routes 1,308. Paywalled, JavaScript-only, blocked or
  robots-disallowed pages fail in plain language — never invented
  content. Counts 729/4/0; i18n held; local only, no push.
### Phase 17 — P17-CAPABILITY everyday tools (2026-12-14)

- The weekly jobs, no AI needed, on the Calendar page: PDF merge /
  keep-only-pages / rotate / shrink (stateless, honest when shrink
  cannot help), tidy-or-check JSON/CSV/XML with CSV↔JSON, password
  maker (never stored, never in chat) + QR code for any text, link
  or Wi-Fi, split-a-bill with exact settle-up, habits with streaks,
  and a focus timer. Agent gains one read-only `everyday_tool`
  (64 tools). Routes 1,315, tables 182, Alembic 64. Counts 729/4/0;
  language held; local only.
### Phase 17 — P17-DOCS-REFS docs accuracy (2026-12-14; base `4be7255a`)

- Docs-only sweep against the measured tree after the three
  Phase 16 reference batches merged: shape is 1,307 routes, 110
  modules, 180 tables, Alembic 63, 155 JS, 449 test files (447
  collectable), 29 tabs, 135 settings, 63 tools, 45 step types /
  46 catalogue, 20 artwork / 68 variants, 179 subset icons, 46
  indexed skills, first-load 452,049 B gz (the Phase 16 milestone
  entry below keeps its pre-merge 446 / 451,896 B record).
  Corrected stale current-state claims: README route count
  (1,303 -> 1,307), artwork variants (64 -> 68), five theme modes
  (OLED black; Paper default); ARCHITECTURE design-system token
  values/defaults re-read from CSS, testing counts/milestone,
  SLOP rule range; DESIGN icon count (182 -> 179); docs/DESIGN
  modes and token values/line refs. The @leadgenman post's
  remaining teams could not be verified from public sources and
  stay unrecorded rather than invented (record:
  `docs/planning/phase17/P17-DOCS-REFS.md`). Counts 729/4/0;
  i18n held; flagged untouched; local only, no push.

### Phase 16 COMPLETE (2026-12-14)

- Six batches merged locally: Tulsi at sandhya artwork (20 images /
  68 variants), Phase 15 leftovers closed (Settings fast-search
  toggles, calendar/memory paging, `edit_photo` agent tool — 63
  tools, routes 1,306), UI round 9 (data-filled lists named per
  item, roving, one primary), automation/agent reliability
  (corrupt state fails honestly, event fires retry, poison rows
  record, weak-provider garbage no longer crashes the agent loop),
  measured perf/stress wins (artifact versions, image compare,
  40 MP pixel cap everywhere, deep-JSON honest errors), and local
  no-AI video/audio editing via system ffmpeg (routes 1,307).
  Milestone verification: full isolated suite reconciled in
  sections — collect-only 6,754, raw 6,631 passed / 11 failed /
  112 skipped; 4 genuine merge-seam pins fixed (webhook deep-JSON
  400, 71 tool candidates) plus the stale Font Awesome subset
  regenerated (fa-spinner unused after chalk-flame loading) and
  the tabs harness following UI9 per-item names; 7 split-run
  artifacts proven standalone — **6,642 passed-equivalent /
  0 genuine / 112 skipped**, no single green full run claimed.
  Smoke 155 PASS, workspace tabs 406 PASS (zero uncaught browser
  errors), design-slop 0 FAIL / 1 WARN, gates green
  (`--check-arch`, frontend 155/155 parse + link, test-anatomy,
  skill checks 43, ruff `tests/` clean), fresh-DB/Chromium probe
  21/21 desktop + mobile, 0 page errors, 0 API 5xx (Tulsi picker
  applied + saved, local media-edit panel with a real audio_trim
  job succeeding). Shape: 1,307 routes, 110 modules, 180 tables,
  Alembic 63, 155 JS, 446 test files (444 collectable), 29 tabs,
  Settings 12x33, 135 settings, 63 tools, 45 step types/46
  catalogue, 20 artwork/68 variants, first-load 451,896 B gz.
  Counts 729/4/0; i18n held; flagged untouched; local only, no
  push.

### Phase 16 — P16-ART Tulsi at sandhya (2026-12-14)

- New empty chalk scene (Tulsi plant, lit diya, fireflies; no God
  figure) joins the background set through the responsive artwork
  pipeline: 20 images / 68 variants, mirrored in the Settings
  picture picker, chat-background options and poster artwork;
  empty scenes stay the default theme, Devotional secondary,
  lazy-loaded only (0 image bytes in first load). Counts 729/4/0;
  local only, no push.
### Phase 16 — P16-REF skills-post audit (2026-12-14; base `52b43d73`)

- Audited the 9 named projects from the @leadgenman post against
  live GitHub (stars corrected, licences verified) and Sangam.
  Landed the genuine gaps: discussions-focus research now ranks
  real Hacker News + Reddit threads by engagement inside a stated
  30-day window (keyless, cross-source merged, plain-language
  momentum); generated-page check warns on machine-made tells
  (eyebrow label above most headings, one coloured word per
  headline, a form with nowhere to send — WARN only, never gates);
  paste a program's help text to draft a skill for it (draft only,
  publish gate unchanged, program never run to discover it); three
  engineering skills (verify-before-done, doubt-check, source-check).
  Deferred with reasons: inline plan annotation, structured web
  extraction, live network/perf inspection. No new routes (pin
  1307). Record: `docs/planning/phase16/P16-REF-SKILLS.md`.
  Counts 729/4/0; i18n held; flagged untouched; local only, no push.
### Phase 16 — P16-REF2 reference batch (2026-12-14; base `52b43d73`)

- Ten repos from a social post verified live (stars/licence/what
  they do) and judged against Sangam in
  `docs/planning/phase16/P16-REF2.md`. Genuine gaps built, no new
  routes (pin 1307): save-from-link as an observable media job via
  a downloader already installed on this computer (external binary
  only, never bundled; honest "not installed" degradation; only
  save media you have the right to save); dictation cleanup with
  spoken punctuation, filler removal and your-words, plus
  dictate-into-the-focused-field inside Sangam; diagram catalogue
  13 -> 25 types with shadow/emoji lint; wider natural-rewrite
  pattern families (still readability only, no detector claim);
  storyboard-to-video deterministic local render. Voice cloning
  stays flagged and was not built; local-model and
  company-of-agents verdicts recorded as already-has. Counts
  729/4/0; i18n held; local only, no push.

### Phase 16 — P16-REF3 icon design reference (2026-12-14; base `52b43d73`)

- Jaksenc/icon-design (MIT agent skill, 741 stars) used as a
  builder skill: its host-first discipline adapted, not its
  greenfield stroke set — Sangam keeps the vendored Font Awesome
  subset. New icon family contract in DESIGN.md ("Icons": one
  weight per row, one canonical name per concept, size/colour
  from text tokens, named-or-hidden) enforced by the native
  `scripts/audit_icons.py`. Baseline audit found 222 findings,
  all fixed: 217 decorative glyphs gained `aria-hidden`, alias
  names canonicalised (`fa-times`→`fa-xmark`,
  `fa-history`→`fa-clock-rotate-left`), inline icon size/colour
  moved to token CSS, glyphs no longer squeeze in flex rows.
  Subset regenerated — the manifest was stale at base
  (`fa-spinner` kept unused, P14 pin red); solid subset font
  16,456→16,336 B. First load 451,907→452,049 B gz (budget
  <455,000). Credit in THIRD_PARTY_NOTICES.md §5; no branding in
  UI. Record: `docs/planning/phase16/P16-REF3-ICONS.md`.
  Counts 729/4/0; i18n held; flagged untouched; local only, no
  push.

### Phase 16 — P16-LEFTOVERS (2026-12-14; base `1f35f0e8`)

- Phase 15 recorded leftovers closed: files/email fast search is a
  Settings toggle per surface (plain language, measured disk cost,
  applied on save; env var still works and wins when set); calendar
  search pages past 1,000 matching series with exact pageable total;
  Settings memory list pages past the first 30 (store-level scan,
  exact total, Load more); new `edit_photo` agent tool for local
  photo finishing (ask-tier, visible activity, original kept, real
  undo via new owner-only `DELETE /media/{id}`; email still has no
  send tool). Routes 1,305 -> 1,306, settings 133 -> 135, tools
  62 -> 63. Record: `docs/planning/phase16/P16-LEFTOVERS.md`.
  Counts 729/4/0; i18n held; flagged untouched; local only, no push.
### Phase 16 — UI round 9: the data-filled lists (2026-12-14)

- Lists that only exist with data (automations, email drafts, quick
  notes, notebooks, watched folders, calendar lists, model-fit rows,
  tool servers, saved themes, memory, distribution) now name every
  action per item, rove as one Tab stop where they are walls, and
  never repeat the primary button per card (Run now / Send /
  Approve & connect demoted; confirm dialogs still gate). Load
  errors offer Try again in plain words; loading lines announce.
  Attachment remove gained a name and a 32px hit area. The shared
  roving helper no longer bails when a list renders hidden. P15
  flame-loader CSS made token-clean (2 design-token tests were red
  at base). Probe 13/13, targeted 87 passed, slop 0 FAIL/1 WARN.
  Counts 729/4/0; i18n held; local only, no push.
### Phase 16 — P16-AUTO-AGENT reliability hunt (2026-12-14; base `1f35f0e8`)

- Corrupt state / lost events / poison rows / weak models, each
  pinned failing-first: background workflow executor now fails a
  run honestly on corrupt stored definition/input/checkpoint (or a
  deleted workflow) instead of leaving it `running` until restart;
  one corrupt event-triggered flow no longer starves the poll, and
  a fire that raises before any run row exists restores the
  fingerprint so the next poll retries instead of losing the event;
  an automation with a non-string stored model records its failure
  and advances instead of re-crashing every tick with no history;
  a weak provider returning no choices / parts-shaped content no
  longer crashes the agent loop. Email still has no send tool.
  Record: `docs/planning/phase16/P16-AUTO-AGENT.md`.
  Counts 729/4/0; local only, no push.
### Phase 16 — P16-PERF-STRESS (2026-12-14; base `1f35f0e8`, not merged)

- Measured scale wins + honest edges: artifact version list no
  longer loads every version's content to report its size
  (154 -> 36 ms at 300 x ~119 KB); image compare counts via
  histogram (709 -> 7 ms at 12 MP); the 40 MP weak-laptop pixel
  cap now covers upscale (input + output), border-mask, feather,
  remove-background and compare (a 337 KB PNG can declare
  108 MP); knowledge-base status scans off the event loop and an
  unreachable index is an honest 503 instead of fabricated zeros;
  deeply nested JSON gets honest 400/parse-error/422 on the
  workflow webhook, MCP endpoints and eval JSONL import instead
  of a 500; analytics fallback history is a bounded window.
  SQLite durability stays FULL by default;
  `SANGAM_DB_SYNCHRONOUS=normal` is an explicit weak-laptop
  opt-in. Record: `docs/planning/phase16/P16-PERF-STRESS.md`.
  Counts 729/4/0; first-load 451,191 B gz unchanged; local only.
### Phase 16 — P16-CAPABILITY local video/audio editing (2026-12-14)

- Daily-driver editing with no AI, no key, no cost: the system
  ffmpeg (verified 8.1.2 here) now powers a `local_edit` media-job
  kind — video trim (exact or fast keyframe), join mixed clips,
  GIF, extract sound, mute, speed, shrink for sharing, poster
  picture; audio trim, join with gap, clean up a voice recording
  (rumble/hiss/loudness, plainly labelled not-AI), even volume,
  cut end silence, speed, volume+fades. Plain-language panel in
  the Media tab, results render as video/picture/audio with a
  download link, MOV/MKV/FLAC uploads accepted, and a missing
  ffmpeg degrades plainly (capabilities route + 422, no fake job).
  Closes the recorded "video trim/concat + voice quality
  provider/device-bound" leftover for machines with ffmpeg.

### Phase 15 COMPLETE (2026-12-14)

- Seven batches + design-reference batch landed locally: document
  change review with tracked Word export, automation/agent bounded
  idempotency, UI round 8 roving card walls, opt-in files/email FTS
  on measured disk cost, DNS-rebinding pinning, older-things-findable
  search/paging, local creative finishing, semantic `DESIGN.md`,
  calm chalk-flame loading, local pixel art. Verification:
  6,601 passed-equivalent / 0 genuine / 112 skipped of 6,713
  collected (reconciled sections + delta proofs; no single green
  full run claimed), smoke 155, tabs 406, slop 0 FAIL/1 WARN,
  gates green, fresh-DB/Chromium probe 17/17 desktop+mobile.
  Shape: 1,305 routes, 110 modules, 180 tables, Alembic 63,
  155 JS, 440 test files (438 collectable), first-load 451,191 B gz.
  Counts 729/4/0; i18n held; flagged untouched; local only, no push.

### Phase 15 — design references adapted (2026-12-14)

- Three references Abhishek sent were evaluated live (licence/terms
  recorded) and adapted idea-level with credit A123–A125, no names
  or branding in the UI: root `DESIGN.md` semantic visual-language
  guide agents read before UI work; local pixel-art photo edit
  (grid 32/64/128, palette 8/16/32 colours, transparency kept, no
  AI/provider) with an Image studio button; calm hand-drawn
  chalk-arc + diya-flame loading mark, same small flame in buttons
  and file chips, staggered skeleton lines — generic spinners gone,
  reduced motion freezes the mark. Record:
  `docs/planning/phase15/P15-DESIGN-REFS.md`. Counts 729/4/0;
  i18n held; flagged untouched; local only, no push.

### Phase 15 — P15-OFFICE track-changes-lite (2026-12-13; base `d799a663`)

- Review changes between saved document versions: readable
  Added/Removed/Changed cards with word-level marks, keep or undo
  each change (or all), reviewed text lands as a draft with undo —
  saving makes a new version, history never rewritten. Word export
  can mark the same changes as real tracked changes (w:ins/w:del)
  for Accept/Reject in Word. Documents/specs only; routes
  1,303 -> 1,305. Document editor gains a live word count.
  Record: `docs/planning/phase15/P15-OFFICE.md`. Counts 729/4/0;
  i18n held; flagged untouched; local only, no push.

### Phase 15 — P15-AUTO-AGENT bounded idempotency (2026-12-13; base `d799a663`)

- Automation retries/resumes no longer duplicate internal saves:
  note/calendar/task/email-draft/inbox-notify/memory/file-append
  steps carry a stable intent key (logical run + step + rendered
  payload; resume inherits the original run's scope), so an effect
  that already landed is recognised, while a new run or edited step
  creates anew. External HTTP/webhook steps send a stable
  `Idempotency-Key` header. History notes say plainly which case
  applies; model/voice spend and pushes stay honestly
  unpreventable. Email still has no send tool.
- Agent-live: identical create calls in one model batch run once;
  the duplicate reports the first result instead of creating a
  second thing (a duplicate after a failure still runs).
- Record: `docs/planning/phase15/P15-AUTO-AGENT.md`. Counts
  729/4/0; i18n held; flagged untouched; local only, no push.

### Phase 15 — P15-UI8 UI round 8 (2026-12-13; branch `p15-ui8`, base `d799a663`)

- Repeated card walls are one Tab stop with arrow keys and named
  per item: Library skill cards, agent/workflow/repo/routine
  template grids, saved-prompt and static-template cards, agent
  card actions, pack pin controls (shared `syncRovingTabStops`).
  Prompt load error gains Try again; skill Preview accessible
  name follows Hide state. Probe 18/18, pins 9, targeted 82
  passed, frontend 155/155, slop 0 FAIL/1 WARN. Counts 729/4/0,
  i18n held, local only. Record `docs/planning/phase15/P15-UI8.md`.

### Phase 15 — P15-PERF (2026-12-13; branch `p15-perf`)

- Files/email full-text search decided on measured disk cost:
  always-on content FTS would add +51 MB on a realistic seeded DB
  (500 files/5,000 emails) and +235 MB at large scale
  (3,000/20,000), so it is opt-in per surface instead —
  `SANGAM_FILES_FTS=1` / `SANGAM_EMAIL_FTS=1` build the derived
  index at startup, default off drops it; search results are
  identical either way (exact LIKE verification). Metadata-only
  FTS measured and not landed (cannot speed combined searches).
- Always-on: email folder counts via covering index
  `ix_email_messages_user_folder_seen` (Alembic 63, head
  `p15perf1a2b3`; ~77 -> ~5 ms at 20,000 emails), knowledge
  document search no longer loads extracted text for the fuzzy
  pool/results (frontmatter candidates only), email list defers
  body/headers columns. Counts 729/4/0; i18n held; local only.

### Phase 15 — P15-STRESS DNS-rebinding pinning (2026-12-13; base `d799a663`)

- Server-side fetches of user-supplied URLs now connect to the
  validated IP address directly (single DNS resolution, original
  hostname in `Host` + TLS SNI/certificate check) — the
  DNS-rebinding window carried since Phase 13 is closed for
  ingest, crawl, workflow http/crawl/notify, calendar feeds, and
  OpenAPI tool servers. Artifact external import no longer
  follows redirects onto unvalidated hosts. CalDAV/telemetry
  re-validate at use time. Provider-returned image/media download
  URLs are capped and, off-origin, public-only pinned. Skill
  import and pack-feed reads bounded. Counts 729/4/0; i18n held;
  local only, no push.

### Phase 15 — P15-CAPABILITY older things stay findable (2026-12-13; base `d799a663`)

- Saved-diagram picker: search by name/words inside + Load more
  (was 50 most recent only), honest showing/no-match/error states.
- Memory edit in Settings can move a memory into a chosen visible
  chat (chat picker + chat search; backend already validated).
- Research history pages past 50 (`limit`/`offset`, exact
  `total`/`has_more`) with Load older research.
- Notes attach picker: search + Load more; `/notes?q=` wildcards
  are literal (`%` no longer matches every note), offset paging.
- Projects and goals/tasks gain search (`q=` name/title +
  instructions/description, wildcards literal) with search boxes.
- Calendar search pages past 50 matches; total is exact (was
  capped at 200 fetched rows).
- No new routes (1,303), counts 729/4/0, i18n held, flagged
  untouched, local only, no push. Record:
  `docs/planning/phase15/P15-CAPABILITY.md`.

### Phase 15 — P15-CREATIVE local creative finishing (2026-12-13)

- Photo editing without AI: brighter, more contrast, vivid colour,
  sharpen, blur a little, square crop, smaller JPG (also ±% and
  convert to PNG/WebP by instruction); phone photos turned upright
  (EXIF), clear areas flatten on white, 40MP safety bound.
- Voice studio: download the spoken audio; transcript editable with
  Copy and Download (.txt). Subtitles download as .srt/.vtt/.ass.
- Poster: Ctrl+D duplicates a layer. Code editor: saving refuses to
  overwrite a file changed since you opened it.
- Counts 729/4/0; language held; flagged decisions untouched; local
  only, no push.

### Phase 14 — COMPLETE (2026-12-13)

- Office: slides table block + picture crop, document footnotes
  exported honestly (real Word footnotes, linked HTML notes);
  track-changes-lite deferred with recorded reason.
- Automation/agent: resume-after-edit no longer reuses stale
  checkpoint results; retry duplication labelled; weaker-model
  repair depth. Email still has no send tool.
- Capability: diagram save-as-new (artifact duplicate, routes
  1,302 -> 1,303), research/files/memory leftovers, draft search.
- Stress: global request-body cap tiers (8 MiB ordinary / 40 MiB
  large / multipart upload+1 MiB, plain 413), share-token log
  redaction, bounded provider lines, nested-JSON 422.
- UI round 7: right primary per screen, Extensions tab stops cut,
  plain first lines. Perf: Font Awesome fonts 299,320 -> 23,820 B,
  chat-search no-match 204 -> 2.3 ms at 60k messages.
- Docs accuracy audit (16 stale claims, SangamQR/Nayuki credit).
- Milestone: suite reconciled 6,517 passed / 16 failed / 112
  skipped of 6,645 collected; 11 artifacts proven standalone,
  5 genuine fixed (P14-FIX/P14-FIX-2) -> 6,533 passed-equivalent;
  smoke 155, tabs 406, fresh-DB 31/31, Chromium 22/22 desktop +
  mobile, slop 0 FAIL/1 WARN. Counts 729/4/0; i18n held; flagged
  untouched; local only, no push.

### Phase 14 — P14-DOCS docs accuracy audit (2026-12-13; base `0f97c889`)

- Every present-tense count/claim re-measured against the tree at
  the Phase 13 base (`scripts/count_docs_numbers.py --check-arch`
  exit 0; FEATURE_TRACEABILITY.json verified 729/4/0): 1,302
  `/api` routes, 110 route modules, 180 tables, 62 Alembic
  revisions (head `p13perf1a2b3`), 426 test files (424
  collectable), 155 frontend JS, 29 feature tabs, Work 11 /
  Create 10 / Knowledge 12 / Library 5, Settings 12x33, 133 schema
  settings, 62 agent tools, 45 automation step types (46-entry
  catalogue), 19 artwork images / 64 variants, first-load
  447,656 B gz (budget <455,000 B), 41 theme tokens, 22 scheduled
  languages (12 + English full, 10 core; held). Numbers pinned to
  base; Phase 14 batches landing in parallel are consolidated by
  the coordinator, not claimed here.
- Stale claims fixed (16): README palette step count, route count
  and Phase 13 version-story clause; ARCHITECTURE catalogue row,
  section 13.3 table count, section 15 heading; capability-map
  snapshot note + Phase 13 addendum; operator-runbook counts and
  Alembic head; AGENTS RESUME line count; register A122 step
  count; CODEX_PROGRESS head Phase 6 -> Phase 13 complete.
- Credits completeness: the original SangamQR encoder
  (`js/vendor/qrcode.min.js`) was uncredited — Nayuki's QR Code
  generator (MIT, reference tables only, no code copied) now
  credited in THIRD_PARTY_NOTICES.md sections 1+5 and the
  adapted-code register section 1; notices section 5 gains the
  Phase 13 A122-extension row. Dependency table verified
  pin-for-pin against requirements.txt (30 direct, 29 exact +
  chromadb range); per-skill credits 43 tracked skills (44th
  SKILL.md is the template scaffold). No dead relative links or
  reference-project branding in product docs.
- Verification: doc-pin tests 66 passed / 1 skipped (isolated
  runner). Historical sections left historical. Counts stay
  729/4/0; i18n held; flagged decisions untouched; local only.

> **Final state (programme complete): 729 Implemented / 4 Partially implemented / 0 Not implemented out of 733.**
> The 298-partials programme closed 2026-12-06 (close-out entry first, below). The 4 remaining Partial rows are SG-0095 (stays by re-decision), SG-0184 and SG-0189 (live-provider runs only), and SG-0676 (live real-time voice engine BLOCKED). Entries below are newest-first; the undated pre-programme sections sit under their own dated heading near the end.

### Phase 14 — P14-OFFICE slides table/crop + document footnotes (2026-12-13; branch `p14-office`)

- Slides gain a **table block** (Add table, double-click to type,
  add/remove rows and columns) that exports as a native PowerPoint
  table, a drawn PDF/handout grid, a Word table, and a Markdown
  table that re-opens as a table; pictures gain **crop** sliders
  exported as native PowerPoint crop and clipped PDF pictures.
- Document **footnotes** (`[^label]`) now export honestly: real
  Word footnotes, linked HTML notes, numbered PDF/text notes and
  a PowerPoint Notes slide; Markdown keeps the native syntax.
  Track-changes-lite deferred with a recorded reason. Counts stay
  729/4/0; local only.

### Phase 14 — P14-AUTO-AGENT automation/agent reliability (2026-12-13; base `0f97c889`)

- **Resume after edit no longer reuses stale results:** resuming a
  paused/failed automation after editing a step silently reused the
  old step's output (and downstream results built on it). Changed
  checkpoint steps and everything downstream now re-run, with a
  plain-language note in run history; unchanged steps still reuse.
- **Retry honesty:** a retried step that may already have saved or
  sent something now says the effect may exist twice.
- **Weaker-model tool repair:** arguments wrapped as a JSON string,
  lists/objects with trailing commas or single quotes, and
  namespaced tool names (`functions.create_note`) are now handled
  or answered with the exact name to retry. Email still has no
  send tool. Counts stay 729/4/0; local only.
### Phase 14 — P14-UI7 UI perfection round 7 (2026-12-13; branch `p14-ui7`)

- The right button leads: Security's main action is step-1 "Add
  target" (not "Check scope"); view-first screens (Activity, Saved
  outputs, Skills) no longer shout a Search/Run-checks primary;
  Multi-step media has one primary. Extensions drops from 94 to 6
  keyboard Tab stops (developer Tools panel collapsed, card links
  roving and named). Plain first lines on Tool servers, Activity
  ("This computer · processor …") and Data; crew vs team explained
  where each starts; "Settings saved." no longer shows before any
  change; template buttons name their template; sliders and tabs
  meet the 32px comfort floor. Counts stay 729/4/0; i18n held;
  local only.
### Phase 14 — P14-PERF font subsets + search clause shape (2026-12-13; base `0f97c889`)

- **Font Awesome fonts subset to the icons the UI names:**
  fa-solid 156,496 -> 16,456 B on first paint, fa-brands
  117,372 -> 1,552 B, fa-regular 25,452 -> 5,812 B (total
  299,320 -> 23,820 B). Subset faces are unicode-range scoped, so
  message-HTML/custom-CSS icons outside the subset still render
  via the lazy full sheet and full fonts exactly as before.
  First-load text wire 447,656 -> 448,553 B gz (budget <455,000 B).
- **Chat/project search clause shape fixed:** the trigram-FTS leg
  was a correlated EXISTS re-running MATCH per chat row (seeded
  5,000 chats / 60,000 messages: no-match 204 ms CPU); it now
  materialises candidates once as an IN subquery (2.3 ms
  no-match, 2.5 ms rare match), semantics identical, and project
  search shares the predicate instead of scanning message bodies.
  Files/email FTS measured but not landed (+172 MB disk cost).
  Counts stay 729/4/0; i18n held; flagged untouched; local only.
### Phase 14 — P14-STRESS body cap + edge hunt (2026-12-13; branch `p14-stress`)

- **Global request-body cap** (recorded P12/P13 leftover): ordinary
  routes 8 MiB, recorded large tier 40 MiB (imports, chat, gateway,
  artifact/poster content, base64 media), multipart uploads at the
  upload cap + overhead; honest plain-language 413, chunked bodies
  counted while streaming, bad Content-Length fails closed.
- Share-link tokens in URL paths are redacted from logs, and the
  redacting filter now covers uvicorn's access log; provider stream
  lines are bounded before buffering; deeply nested JSON is an
  honest 422 instead of a 500. Counts stay 729/4/0; language held;
  local only.
### Phase 14 — P14-CAPABILITY capability leftovers (2026-12-13; base `0f97c889`)

- Diagram save-as-new without a new diagram entity (decided: a saved
  diagram already is a versioned artifact): artifact duplicate
  endpoint + named Save/Save-as-new/Open/Copy in the Diagrams tab.
  Research search matches report/learnings/sources; files gain
  name Z-to-A sort; memory edit changes kind/scope with the create
  privacy rules; email drafts gain search. Routes 1,302 -> 1,303.
  Counts stay 729/4/0; language held; flagged untouched; local only.

### Phase 13 — Milestone verification (2026-12-13; complete)

- **P13-MILESTONE:** full-suite verification in reconciled sections
  (6,590 tests: raw 6,462 passed / 16 failed / 112 skipped; 12
  split-run artifacts proven standalone; 4 genuine failures fixed —
  chat export keeps insertion order for same-timestamp messages
  under the new covering index, the QA node catalogue gains the
  Run-another-workflow step, index/audit pins re-based) -> 6,478
  passed-equivalent / 0 genuine remaining. Smoke 155 PASS,
  workspace tabs 406 PASS, fresh-DB 31/31, Chromium sweep 14/14
  desktop + 3/3 mobile with 0 page errors. **Phase 13 complete.**
  Counts stay 729/4/0; i18n held; flagged decisions untouched;
  local only.
### Phase 13 — P13-DOCS docs accuracy audit (2026-12-13; base `0e00e50c`)

- Every present-tense count/claim re-measured against the tree at base
  `0e00e50c` (`scripts/count_docs_numbers.py --check-arch` exit 0;
  FEATURE_TRACEABILITY.json verified 729/4/0): 1,300 `/api` routes,
  110 route modules, 180 tables, 61 Alembic revisions, 420 test files
  (418 collectable), 155 frontend JS, 29 feature tabs, Work 11 /
  Create 10 / Knowledge 12 / Library 5, Settings 12x33, 133 schema
  settings, 62 agent tools, 44 automation step types (45-entry palette
  catalogue), 19 artwork images / 64 variants, first-load 447,330 B gz
  (budget <455,000 B), 41 theme tokens, 22 scheduled languages
  (12 + English full, 10 core; held). Numbers pinned to base; later
  Phase 13 batches re-consolidated by the coordinator at close-out.
- Stale claims fixed (14): README palette step count, Phase 11
  "landing" -> Phase 11+12 complete, poster latin-only limit ->
  bundled Devanagari; ARCHITECTURE test-file counts (403 -> 420),
  section 15 heading/TOC, Phase 10 "in progress" -> complete, current
  shape snapshot Phase 11 -> Phase 12, section 12 latest milestone;
  capability map destination name (Home -> Overview), poster limit,
  automation wording, Phase 12 addendum; DESIGN finish gate ten ->
  thirteen items; RESUME head Phase 7 -> Phase 12 complete; AGENTS
  RESUME line count.
- Credits completeness: Font Awesome Free 6.5.1 (vendored
  `assets/fontawesome/`, generated 182-icon subset) was missing from
  THIRD_PARTY_NOTICES.md section 1 and the adapted-code register
  section 1 — both now credit it (CC BY 4.0 / SIL OFL 1.1 / MIT);
  register also now names the Inter/Sora/JetBrains Mono and Noto
  Devanagari fonts; notices direct-dependency count corrected
  29/28 -> 30/29 exact pins and the missing playwright 1.64.0 row
  added to section 2. No reference-project branding found in
  product-facing docs (README, capability map, DESIGN, runbook,
  SECURITY); names remain only in credits/register/planning records.
  No dead relative links in product docs.
- Verification: docs-drift + coverage + cluster-D + palette + perf
  gate tests 25 passed / 1 skipped (isolated runner). Historical
  sections left historical. Counts stay 729/4/0; i18n held; flagged
  decisions untouched; local only.
### Phase 13 — Office depth (2026-12-13; complete)

- **P13-OFFICE:** spreadsheet charts can compare exactly the columns
  you pick ("Only columns", e.g. B and D — neighbours or not; a pie
  still uses one column, older charts keep their meaning, Excel
  round-trips the picks), the saved row filter can cover several
  columns at once (a row must match every filter; print/PDF hide
  filtered rows and say so, exports keep every row), a sheet can
  have several print areas (each prints as its own table), and the
  sheet gains Find & Replace for typed values — formulas are never
  changed. Deleting a chart's or print area's first row/column no
  longer collapses it.
### Phase 13 — P13-PERF: history indexes + chat-search FTS (2026-12-13)

- **P13-PERF:** long chat lists, long histories and chat search are
  faster at scale, with search results exactly as before. The chat
  list ordering and the per-chat history page/summary now use
  covering indexes (existing databases upgrade in place at startup),
  and message search narrows candidates through a derived trigram
  full-text index before verifying with the same substring check as
  before — seeded at 5,000 chats / 60,000 messages, search drops
  from ~54–91 ms to ~2–3 ms and the history summary from ~9.6 ms to
  ~1.4 ms. The derived index costs disk space (about 1.7x the
  message text); `SANGAM_CHAT_FTS=0` removes it and restores the
  previous search path. Counts stay 729/4/0.
### Phase 13 — P13-AUTO-AGENT: automation + agent reliability (2026-12-13)

- **Missed runs are honest:** if Sangam was off when a scheduled
  automation or workflow was due, it runs once when Sangam returns
  and the run history says plainly how many later scheduled runs
  were skipped (they are not burst-run late).
- **Step debugging:** when a step's template names something that
  does not exist (`{{input.typo}}`), the run history now names the
  empty reference instead of the step silently succeeding with
  blank text.
- **Run another workflow:** a new step runs one of your other saved
  workflows inside a flow, so a shared flow lives in one place.
  A disabled workflow stays off, and a workflow cannot run itself
  in a circle.
- **Weaker models:** argument repair now unwraps
  `{"arguments": {...}}`, treats `"null"` for an optional setting
  as "not provided", and chart row minimums are enforced.
### Phase 13 — Capability daily-driver gaps (2026-12-13; P13-CAPABILITY batch)

- **P13-CAPABILITY:** files can be sorted (newest/oldest/name/largest/
  smallest — was newest only); past research can be searched by
  question and a research job deleted (asks first); an email draft
  can be copied to reuse it (the copy is a fresh draft, nothing is
  sent, reply threading is dropped); calendar search shows a
  repeating event's next time (or its last, when finished) instead
  of the day the series started; a memory can be edited in place in
  Settings, and editing now runs the same safety check as saving
  (secret-shaped text refused, private numbers hidden, blank
  refused). All of it works with no AI and no provider. Routes
  1,300 → 1,302. Counts stay 729/4/0; language held; flagged
  decisions untouched; local only.
### Phase 13 — Refine more (2026-12-13; complete)

- **P13-UI6:** UI perfection round 6. One clear main action per
  screen again (the surface layer no longer re-promotes buttons that
  were deliberately made quiet — Automations, Media, Agents); long
  repeated controls are one Tab stop with arrow keys (calendar month
  grid, Library switches, Settings navigation); Knowledge says "Tool
  servers" in one plain name; connection screens speak plainly and
  honestly ("Opening Sangam", "Could not reach Sangam" — no
  "backend", no unproven "secure connection"); Settings shortcuts
  name themselves ("Usage (most used)"); agent cards read "Asks
  before changes · Version 1"; Show details / calendar arrows /
  colour pickers meet the 32px comfort floor.
### Phase 13 — stress/edge/recovery (2026-12-13; complete)

- **P13-STRESS:** behaviour changes — a spreadsheet with two sheets
  sharing a maximum-length name no longer hangs; abusive email
  (deeply nested or thousands of parts) is skipped and counted in
  the sync result (`skipped_malformed`) instead of stalling sync,
  and huge recipient lists parse instantly; automation extract
  patterns are time-bounded and validated at save; exported
  workflow bundles and run history no longer leak Cookie headers,
  URL passwords, prefixed secret names, bare provider keys or
  private-key blocks (template references still survive); rendered
  template expansion and loop output refuse honestly past
  8M/16M characters;
  run-history input snapshots actually truncate; workspace
  `file_read` reports truncation and `file_write` is atomic (a
  failed write keeps the previous file); URL fetching refuses
  CGNAT addresses, invalid ports and control characters; calendar
  end-of-time/infinite recurrence values and EXDATE floods refuse
  honestly; backup verification reports corrupt manifests and
  disk-full instead of crashing; duplicate slide/block ids are
  renamed so edits hit the right block; skill-package archives
  refuse zip bombs before extraction.

### Phase 12 — Daily-driver depth: office, automation, poster, UI round 5, performance, stress, capability (2026-12-13; complete)

- **P12-OFFICE:** spreadsheet charts can compare every number column
  (multi-series bar/line with legend, gaps never plotted as zero;
  pie stays single-series and older charts keep their meaning;
  native Excel multi-series round-trip), the row filter and print
  area now save with the sheet (print/PDF hide filtered rows and say
  so, exports keep every row), documents gain a Contents list with
  jump links in the editor and HTML export.
- **P12-AUTO-AGENT:** Pause/Cancel now interrupt a running automation
  step promptly instead of waiting for it to finish; the interrupted
  step is marked honestly and may run again on resume (it may
  already have done something, and the run history says so).
  Cancelling a paused or waiting run works; scheduled/webhook runs
  are visible and cancellable; email/chat triggers fire on new
  events, not deletes; weaker-model argument repair understands
  hyphen/camelCase spellings.
- **P12-DESIGN:** Hindi/₹ poster text renders from bundled Noto
  Devanagari fonts (SIL OFL) in the editor and PNG/JPG downloads —
  no system font needed; other Indian scripts still use a system
  font. Layers snap with guide lines while dragging, Place on page
  buttons, and Fit words to the box in one tap.
- **P12-UI5:** a long chat history is one Tab stop (arrow keys move,
  Home/End jump), rows are a comfortable 36 px, off-screen rows and
  messages render lazily for weak laptops, saved-output/file names
  truncate calmly, the offline banner on this computer tells the
  truth (online providers unreachable, local work fine), and capped
  counts read "100+ … in view" instead of pretending to be totals.
- **P12-PERF:** first load ships a Font Awesome subset (182 icons;
  the full sheet loads only if a message uses other icons) —
  447,330 B gzipped measured at the milestone, pinned under a
  455 KB budget; search scoring (BM25) ~1.9x faster with identical
  scores.
- **P12-STRESS:** behaviour changes — diagram import/export, document
  extraction, calendar import/subscription, settings data-import
  and distribution import now refuse honestly past their caps
  instead of hanging, truncating silently, or deleting past-cap
  synced events; a file that is not an iCalendar refuses by name;
  corrupt deep-nested JSON degrades instead of crashing; long-history
  data export streams; calendar import/export errors show a toast
  and the file picker resets.
- **P12-CAPABILITY:** quick notes can be read in full, edited,
  searched (including old notes) and delete-undone; calendar search
  across all time, "+N more" opens the day, Duplicate event; email
  search understands `from:`/`subject:`/`unseen` and friends, Load
  more, Unread-only, bulk mark read/unread (sending still always
  asks first); files upload several at once with per-file results
  and a Kind filter; human coding warns on unsaved changes and
  refuses to overwrite a large file with its truncated preview.
- **P12-MILESTONE:** full-suite verification in reconciled sections
  (6,523 tests: raw 6,385 passed / 26 failed / 112 skipped; 14
  split-run artifacts proven standalone; 12 genuine failures fixed,
  plus the sweep-found non-iCalendar refusal) -> 6,411
  passed-equivalent / 0 genuine remaining. Smoke 154/0/1, workspace
  tabs 368, fresh-DB 31/31, Chromium sweep 11/11 desktop + 6/6
  mobile with 0 page errors. **Phase 12 complete.** Counts stay
  729/4/0; i18n held; flagged decisions untouched; local only.

### Phase 11 — Artwork, palette, office/poster depth, reliability, performance, UI round 4 (2026-12-13; complete)

- **P11-ART:** Shiv ji, Ganesh ji, Maa Durga, Maa Lakshmi and Vishnu
  Bhagawan chalk artwork join the Devotional secondary set (19 images,
  64 responsive variants; empty scenes stay the default, artwork loads
  only when chosen).
- **P11-PALETTE:** automation step palette rebuilt calm — grouped
  (Start/Do/Think (AI)/Decide/Data/Send), collapsible, plain-language
  search with beginner synonyms, recently used, keyboard navigation,
  drag-to-canvas; all 45 steps reachable.
- **P11-OFFICE:** spreadsheet charts (bar/line/pie, native Excel charts),
  freeze panes, sort with formulas following, filter, print view and
  print-ready PDF, budget/marks/inventory templates; slide section/
  quote/comparison/picture layouts, Sangam artwork insert, PDF handout
  with speaker notes, lesson/project templates; document letter/leave/
  notice/resume templates, insert tools, print page setup.
- **P11-DESIGN:** poster downloads use the real vendored fonts, wrap and
  line-spacing controls, festival/birthday/sale/minimal starter layouts,
  3x size and JPG download; the agent can start from a layout by name.
- **P11-STRESS-DOCS:** poster/sheet/export hangs, corruption and
  formula-injection fixed. Behaviour change: XLSX import now refuses
  honestly (too many sheets / cells past the caps) instead of silently
  importing a subset; very sparse sheets refuse rectangle exports past
  250,000 cells and point at Excel.
- **P11-AUTO-AGENT:** timed-out steps fail honestly by name; flows that
  finish only through error handling report "finished, but some steps
  failed" (`succeeded_with_errors`); re-runs and scheduler retries are
  idempotent; trigger fingerprints no longer fire on reads/midnight;
  weaker-model argument repair deepened; approval audit complete.
- **P11-PERF:** database connection pooling (health 10.93 -> 1.83 ms;
  `SANGAM_DB_POOL=0` restores the old behaviour), code highlighting loads
  only when a code block appears, first load 507,125 -> 462,045 B
  gzipped (pinned under a 480 KB budget).
- **P11-UI4:** welcome/login is truly modal for keyboard users, God
  artwork framed by focal point in picker and backgrounds, plain-first
  copy (Knowledge, palette, templates, Overview starts), one primary
  action per screen, 11px label floor.
- **P11-MILESTONE:** full-suite verification in reconciled sections
  (6,447 tests: raw 6,315 passed / 20 failed / 112 skipped; 12 split-run
  artifacts proven standalone; 8 genuine failures fixed) -> 6,335
  passed-equivalent / 0 genuine remaining. Smoke 154/0/1, workspace
  tabs 368, fresh-DB 32/32, Chromium sweep 13/13 desktop + 8/8 mobile
  with 0 page errors. **Phase 11 complete.** Counts stay 729/4/0; i18n
  held; flagged decisions untouched; local only.

### Phase 10 — Existence depth + automation/agent depth + cold start (2026-12-13; complete)

Wave 1 merged shape (HEAD `13fd0ac4`, measured): 1,300 `/api` routes,
110 route modules, 180 tables, 61 Alembic revisions, 403 test files,
155 frontend JS modules, 29 feature tabs, Create 10 sub-views,
62 agent tools, 44 automation step types. Per-batch route counts below
are branch-base counts. Counts stay 729/4/0; i18n held; flagged
decisions (voice cloning/FaceSwap/own-app analytics/OS tweaking) not built.

- **P10-MILESTONE:** full-suite verification in reconciled sections
  (6,361 tests: raw 6,214 passed / 28 failed / 7 errors / 112
  skipped; 13 split-run artifacts proven standalone; 15 genuine
  failures + 7 errors fixed — agent tool stickiness so the loop
  guardrail sees repeated calls, gateway caller-tools pass-through
  for Responses/Gemini/Ollama inbound, complete 44-type node
  catalogue, measured pin re-bases, harness fixes) → 6,249
  passed-equivalent / 0 genuine remaining. Smoke 154/0/1, workspace
  tabs 368, fresh-DB 31/31, Chromium sweep 51/51 desktop + 8/8
  mobile with 0 page errors. **Phase 10 complete.** Counts stay
  729/4/0; i18n held; flagged decisions untouched; local only.

- **P10-STRESS:** stress/edge + everything-functional sweep over the new surfaces — formula bombs (`=9^9^9`, concat doubling, deep nesting) are honest `#VALUE!` cells in both engines; XLSX zip bombs and oversized CSVs refused without silent truncation; poster PNG layer-pixel budget; markdown-deck/PPTX and PDF-image export bounds; workflow bundle scrubbing covers URL/header/JSON-body credentials; agent artifact create/update validates sheet/slides/poster like HTTP and locks before versioning; tool-schema bounds enforced; directive flood capped. Two-account owner probes + save-concurrency verified; headless sweep clicked 154 controls with 0 page errors. Counts stay 729/4/0.
### Phase 10 — UI perfection round 3 (2026-12-13; complete)

- **P10-UI:** fresh-eyes audit of every surface (desktop + mobile, empty + filled + error + keyboard). Fixed a missing CSS brace that had trapped Calendar/Email styles inside a mobile query since Phase 7 (desktop calendar grid collapsed), overlapping Automations header/empty text, centred briefing checkboxes, duplicate sub-tab headings, and too-small tap targets; plain names first on Saved outputs and Extensions (exact names kept), poster/sheet intros de-duplicated, poster canvas first on phones. Counts stay 729/4/0.

### Phase 10 — Existence depth (2026-12-13; complete)

- **P10-SHEET:** spreadsheet grid + formulas — editable grid in Create › Documents (keyboard navigation, copy/paste, fill handle and fill down/right, insert/delete rows and columns with formulas following, column widths), a safe formula engine (SUM/AVERAGE/MIN/MAX/COUNT/IF/ROUND and more, cross-sheet references, honest error values, no code evaluation), number/currency (₹)/percent/date formats, multiple sheets, undo, and CSV/Excel import + export round-trip (Excel keeps real formulas). Older CSV spreadsheets open as workbooks. Works fully without AI. Counts stay 729/4/0.
- **P10-AGENT:** agent-live coverage + reliability — 48→62 tools (all artifact types incl. spreadsheet/slides/chart/react/figure, get/update/delete existing work, automation on/off, projects/goals/tasks; +2 routes DELETE goal/task for real Undo, 1,296 routes); approval-gate consistency (every delete + automation on/off waits for Allow, like publish/spend; email still no send tool); weaker-model robustness (malformed directive/argument repair, compact fallback instruction, one bounded repair round, retry-teaching validation errors, id-tools offered with list companion); undo descriptor for every mutating tool (delete/restore/honest cannot-undo) + elapsed progress on long runs; tool-necessity eval +16 cases (94). Mock/fixture evidence only, no live-provider claim. Counts 729/4/0.
- **P10-AUTO:** automation builder depth — 10 new steps (clean up a list, date/time, list/add-to file, my calendar, find notes, my inbox, email draft that never sends, add/list tasks; 44 engine types), retry with exponential backoff + attempt history, continue-on-error and rescue-path wires (only if it fails / only if it works), run-history step inspection + re-run from a step, 16 plain-language templates (category + works-without-AI label; templates/imports start paused), export scrubbing literal credentials and plain-JSON import. Hand-building needs no AI; AI drafting still never auto-activates. Routes 1294→1295. Counts stay 729/4/0.
- **P10-SLIDES (`c2ffc0d5`):** drag slide editor — slide list (add/duplicate/delete/drag-reorder), 16:9 canvas with draggable/resizable text, picture and shape blocks, 6 layouts, paper/chalkboard/plain looks, speaker notes, Present mode (keyboard + fullscreen). Deck is validated JSON in the existing owner-scoped slides artifact (old markdown decks convert on open); PowerPoint/PDF export is positioned with notes, other formats use the deck's markdown form. Fully usable without AI.
- **P10-DESIGN:** Create → Poster — make a poster by hand, no AI needed: poster/social/print sizes + custom, text/shape/picture layers (your files or Sangam chalk artwork), drag/resize/turn, layer list, undo/redo, starter layouts, save/load with version history, download PNG (1×/2×) or SVG. The agent can create posters too, editable by hand afterwards.
- **P10-PERF:** cold start — shared pydantic TypeAdapter per distinct route-field definition (2,836 fields, 817 distinct; auth header field was rebuilt 1,179×) + typed-signature cache, guarded with kill switch; import CPU 5.35→4.32 s (−19%), RSS −4.8 MB, spawn-to-health 6.34→5.52 s, OpenAPI byte-identical, routes unchanged.
- **P10-DOCS:** docs accuracy audit after Wave 1 — every current number re-measured (1,300 routes / 110 modules / 180 tables / 29 tabs / Create 10 / 155 JS / 403 test files / 62 tools / 44 step types) and stale claims fixed across README, ARCHITECTURE (incl. the interleaved §15 snapshot paragraphs), capability map (row 84 reclassified shipped, counts 60/22/3, Phase 10 addendum), runbook and design docs; i18n packs corrected to 12 scheduled + English full / 10 core (held); flagged decisions stated as not-built-awaiting-owner, not exclusions; A122 extension credited in THIRD_PARTY_NOTICES. No dead links found; `docs/interface.png` is unreferenced. Counts stay 729/4/0.

### Phase 9 — Refine more (2026-12-12/13; complete)

- **P9-FUNC (`4cbb8dcc`):** everything-functional sweep — dead controls fixed.
- **P9-DOCS:** documentation accuracy audit vs measured tree (1,289 routes, 109 route modules, 180 tables, 61 Alembic, 146 frontend modules, 27 feature tabs, Settings 12×31); README gateway/QR/calendar-email coverage, plain-language labels, TLS-by-default correction, stale counts fixed.

- **P9-FIX (`ab7c859f`+`3f698d34`):** milestone genuine failures fixed (streaming fakes, lint, tabs harness); delta smoke 155, tabs 406, fresh-DB 31/31.
- **P9-AGENT-LIVE (`d20e0528`):** agent does everything live, any model — 48 tools, visible activity, result cards/undo, approval gate.
- **P9-AUTO (`079b85e7`):** n8n-class automation builder — palette, triggers/actions/logic/notify, pin/test-step/inspection, AI drafting never auto-activated.
- **P9-EXIST (`f989b0ea`):** documents/diagrams/automation without AI — export PDF/Word/Excel/PowerPoint, spreadsheet/slides, diagram builder, human coding.
- **P9-FLOW (`fad54941`):** pure welcome first → click → login/sign-up → home.
- **P9-WELCOME (`58db0a63`):** chalk Krishna Gita welcome, paper theme, empty-scene backgrounds default, devotional secondary, responsive artwork pipeline.
- **P9-I18N (`b10d6c10`):** all 22 scheduled languages — 12 + English full core catalogue, 10 core packs (further i18n held by owner).
- **P9-DOCS (`a9d5d81c`):** documentation accuracy vs measured tree.
- **P9-FUNC (`4cbb8dcc`):** 2,290 controls swept; dead controls fixed.
- **P9-PERF (`3383ddb8`):** route-match cache, pure-ASGI middleware, static gzip/ETag incl. phone/LAN path, pricing cache; health 18.5→0.75 ms CPU/req, first-load wire −72%, gateway turn 709→96 ms.
- **P9-BACKEND (`463f663a`):** debate-stop owner gate, CalDAV origin pin, gotify column migration fix, streaming body caps, bounded in-memory stores, N+1 fixes.
- **P9-STRESS (`bc388e29`):** settings data-loss + corrupt-blob fail-closed, CalDAV/feed mass-delete guards, media credential/SSRF fixes, per-row degradation, gateway lease fix.
- **P9-UI (`66dc702c`):** invisible Attach button fixed (+ icon pin test), hit areas, plain-language copy, Settings primary-action fix; 58-surface Chromium audit.

### Phase 8 — Close the gaps + UI perfection (2026-12-12; complete)

- **P8-FIX-3 (`adf0c700`):** design/CSS drift, /api/version dedup, smoke 154 + tabs 368 restored.
- **P8-FIX-2 (`70de3f02`):** recall ladder, project-memory boundary, export/websearch/upload fixes.
- **P8-FIX-1 (`521728f8`):** milestone fixes — tool registration/routing (necessity 1.0), provider drift, ruff clean. Verified merged 60 passed.
- **P8-AGENT-2 (`a6113644`):** specialist roster, council lenses, agent share/diary, ask_user tool, skill graph, 35 shortcuts, two-axis review. Routes 1274→1289; Alembic 61; verified merged 8 passed.
- **P8-CONN-2 (`305b3e54`):** OAuth Drive/Slack/Notion/M365/GitHub backends, session affinity, artifact MCP bindings, dictionary, media history, query mode, URL seeder. Routes 1263→1274; verified merged 8 passed.
- **P8-EVAL-2 (`091729d6`):** temperature fitting, skill CI gate, corpus import, visual benchmark, template gallery, LoRA registry. Routes 1250→1263; Alembic 60; verified merged 15 passed.
- **P8-CODE-2 (`d8d7e49c`):** accept-edits/auto modes, browser panes, batch plans, code-graph depth, deploy/SSH shapes, 8 external coding CLIs. Routes 1243→1250; verified merged 12 passed.
- **P8-CONN-1 (`9866cb24`):** GitHub + feed knowledge sync (failure keeps old mirror), Responses/Ollama/Gemini gateway inbound on the one Sangam key, idempotency replay. Routes 1240→1243; Alembic 59.
- **P8-CHAT-2 (`8ffab25f`):** background command to chat with approval tiers, conversation overview, locked chats, rewrite styles/drafts, daily brief, timezone scheduling, per-automation budgets, email server search. Routes 1230→1240; Alembic 58; verified merged 15 passed.
- **P8-MISC-1 (`ab354d02`):** engine depth + ComfyUI/A1111 drivers, CLI/REPL/doctor, TS SDK, LSP/ACP + extension source, grounded-only answers, seed forwarding, ghost-text/next-edit. Routes 1215→1230; verified merged 15 passed.
- **P8-RESEARCH-1 (`c7fbc06e`):** research focus/clarify/double-check, defensive SARIF/OWASP/scope exports, learner progress. Routes 1206→1215; Alembic 57; verified merged 14 passed.
- **P8-MEDIA-1 (`0862f230`):** video/music provider adapters with honest unavailable state, voice speed/language/notes, image remove-background/multi-reference/compare. Routes 1202→1206; verified merged 10 passed.
- **P8-DESIGN-1 (`5afaed93`):** canvas-first Diagrams/Design/Workflows/Code, z-index token scale, preset previews + design-token download, word-count target, more notebook studio outputs. Verified merged 18 passed.
- **P8-LIFE-1 (`c7f14552`):** private life entries (reminders/money/lists), workflow versions/bundle/bulk/note node, publish diff/kill-switch/RTL, wider core-word language packs wired to UI + reply language. Routes 1185→1202; Alembic 56.
- **P8-MEM-1 (`6e2ac53a`):** scoped project/personal/chat memory with quotes and review-before-use quarantine, memory summary/audit/check/sweep, stronger secret defense, RAG chunk modes + quote citations + query modes + reindex. Routes 1177→1185; verified merged 7 passed.
- **P8-EXT-1 (`d1a7b915`):** Anthropic Messages inbound on the one Sangam key + reasoning replay, declarative reply actions/redact filters (no arbitrary code), signed webhook channel, notebook/note packages, watched web-page sync, Ollama copy/create, Azure deployments, Exa/Serper search, sandboxed tool HTML embeds. Routes 1172→1177; verified merged 13 passed + drift 2 passed.
- **P8-AGENT-1 (`6b3e6a43`):** agent skill bindings, read-only permission tier, config version history/restore, bundle export/import (no code installed), suggest-only routing, per-agent run quality, delegate goal/checklist. Routes 1163→1172; Alembic 55; verified merged 6 passed.
- **P8-EVAL-1 (`0c2b0553`):** eval suites — versioned cases, 13 scorers + blind judge, models×cases runs, regression gate, calibration (kappa), improvement proposals with A/B oracle and exact rollback, never auto-applied. Routes 1135→1163; Alembic 54; verified merged 9 passed + drift 2 passed.
- **P8-GAP-2 (`6dd0dd22`):** CalDAV two-way sync with conflict honesty, opt-in OTEL/Langfuse metadata export, quick notes + share note + activity feed, MCP Apps shape, prompt/skill proposals with rollback, podcast music bed/MP3, folder-default knowledge, voice/image defaults. Routes 1120→1135; Alembic 53; verified merged 6 passed + drift 2 passed.
- **P8-UI-2 (`b5fbd9b3`):** inside-tab perfection — shared surface layer: one-line explanations + Show details, one main button per panel, duplicate titles removed, designed empty/loading states, calm panel system, mobile task-first. Verified 50-surface Chromium before/after (hint prose −25%, primary above fold 22→39/50), frontend 142/142, slop 0 FAIL.
- **P8-CODE-1 (`310b106f`):** code-agent depth — typed git tools, Ask/Plan/Bypass modes, workspace explorer/preview/diff with secret guard, worktree task isolation, monorepo scope, review guarantee gate, commit/PR helpers. Routes 1109→1120; verified merged 14 passed + drift 2 passed, Chromium probe 4/4.
- **P8-CHAT-1 (`31dcf378`):** chat perfection — formatting toolbar, reply versions/edit/restore, side chat, multi-model tabs, txt/PDF/folder export, URL params, citation paragraphs, run-code-block, shortcuts, sampling defaults, avatar photo. Routes 1099→1109; verified merged 20 passed.
- **P8-PREF-1 (`9416748b`):** Personalization page — variables, task wording, folder defaults, button words, sanitized custom CSS, Urdu RTL foundation, browser voice settings, search provider choice, engine homes, my-data export/import, opt-in coarse location. Routes 1093→1099; verified merged 12 passed.
- **P8-BIG-1 (`3e13c6b3`):** tool-server catalogue with exact-command approval and encrypted secrets, canvas beside chat, delegate-a-task background agents, stronger code-agent test guarantee, browser search suggestions from own chats, agent-run egress recording. Routes 1082→1093; Alembic 52. Verified merged 26 passed + Chromium probe 7/7.
- **P8-UI-1 (`97722915`):** plain-language shell (Activity, Quality & checks, Appearance, Saved outputs, Tool servers; old terms remain searchable), grouped Work navigation (6 + More), current-workspace-first feature picker with All features search/expander, palette workspace hints, shared Show-details progressive disclosure, comfortable 40/44px navigation targets. No destination removed; ids/deep links preserved. Verified: isolated 16 passed, frontend 138/138, slop 0 FAIL, Chromium probe 18/18. Counts unchanged **729/4/0**, local only, no packaging/push.

### Phase 7 — Full extraction of the big ones (2026-12-12; P7-1…P7-18 + P7-11b + P7-UI-1/2 landed, P7-19 surfaces verified)

- **Goal:** Abhishek — "install only Sangam, use everything; no other software needed for any feature" (2026-12-12). Full ideas from open-webui, odysseus, OmniRoute, locally-uncensored, LibreChat, AnythingLLM, Dify and ComfyUI (scoped to graph-authoring UX), plus the big chat products (ChatGPT/Codex/Claude/Gemini/Grok/Copilot) as feature research; same-feature variants compared and the best picked or combined. Single-person shape; mobile via QR pairing on the same network; UI inside tabs/sub-tabs treated as a first-class workstream. Base `cd5181ab`, counts unchanged **729/4/0**, local only, no push. Credits in `THIRD_PARTY_NOTICES.md` + ADAPTED_CODE_REGISTER.md; no names/branding in product.
- **P7-1 (`7375b7f3`):** foreign chat import (ChatGPT/Claude/Gemini exports with preview, visible branch only), temporary no-save chat, message queue during streaming.
- **P7-2 (`aeb8cf87`) + P7-2b (`abe37d9b`):** scoped personal API tokens (hashed, revocable) + TOTP 2FA with recovery codes; mobile QR pairing — same-origin frontend, LanGate, request-bound host approval, cookie device token.
- **P7-3 (`db4b06cd`):** budget enforcement (soft/hard daily+monthly caps on sends, worst-case preflight) + all-modality usage ledger with p95/cache/savings analytics and CSV export.
- **P7-4 (`924d8f7c`):** ONE SANGAM KEY — inbound OpenAI-compatible `/v1` gateway (`/v1/models`, `/v1/chat/completions`, `/v1/embeddings`) over Sangam models/agents/combos/aliases, PAT-auth and budget-checked; add provider/local keys once inside Sangam, use one Sangam key + base URL in other tools.
- **P7-5 (`a72b937a`) + P7-6 (`b39d996b`):** multi-key pool per provider with per-connection cooldown, per-model lockout and terminal states; selectable `auto/cheap|fast|coding|thrifty` models, combo strategies, model aliases, live quota telemetry (honest "unknown").
- **P7-7 (`d3f84cce`):** lossless-only context/tool-output compression (opt-in, fidelity-measured, raw-retrieve marker), exact-match response cache, prompt-cache affinity, context-relay handoff on fallback. Lossy engines skipped.
- **P7-8 (`5c11634d`) + P7-9 (`98cd3559`):** calendar core (events, DST-correct recurrence, reminders, iCal import/subscribe/export, model tools); email (IMAP inbox, triage, reply drafts, explicit confirmed send — never auto-sends).
- **P7-10 (`0e73a841`):** programmable automations — check-first actions, model only on change, expiry, weekday/weekend schedules, run history with state diffs.
- **P7-11 (`2de4a3b6`) + P7-12 (`f5a77f65`):** artifact KV storage + JS bridge, attach-note-to-chat, note AI-rewrite, prompt `{{variables}}`; sandboxed programmatic tool calling + OpenAPI tool-server import.
- **P7-13 (`4dc69177`):** background turns with steer/cancel/queue, conversation fork tree, context meter, manual compaction, follow-up suggestions, deferred tool search.
- **P7-14 (`e7371835`):** personal distribution — published pages, embed widgets (token-gated, revocable), export/import packages, annotation → dataset → approved eval loop.
- **P7-15 (`e496c958`) + P7-16 (`6ede22c9`):** graph canvas over the workflow engine (port-drag, typed forms, subgraphs, templates, playground, user-run graph-server lane); local engines — 10-engine fingerprint-verified detection, model linking, fit marks, HF quant inspect/download, llama.cpp lifecycle. No bundled engines.
- **P7-17 (`bceac74e`):** polish cluster — notify ingress/topic-push, OpenSearch description + focus search, conversational group chat, multi-speaker podcast studio.
- **P7-UI-1 (`4ff9e8cc`) + P7-UI-2 (`73c9ec51`):** panel-hierarchy composition system, prose cut, density wired; Knowledge grouped (12 → 6 + More), Create de-nested, Settings decomposed, card catalogues.
- **P7-11b (`034e1d0c`):** Open WebUI depth — 64 new preference keys (110 total), composer triggers, ghost completion, system-model title/tags, profile/password, retrieval tuning. Checklist 209 rows (28 HAS / 98 WEAKER / 72 LACKS / 11 SKIP); ~54 closed/upgraded, ~116 WEAKER/LACKS remain as the next queue (rich-text input, multi-model tabs, edit assistant, side chat, citation panel, browser STT/TTS, DB download/import, …). Sampling defaults not stream-wired; avatar emoji/initials only.
- **P7-18 (`4120a6a0`):** new ideas — Proof Ledger, Egress Ledger (chat turns recorded; other network paths catalogued, not recorded), calibrated abstention (RAG + memory-write gates), self-improvement loop (threshold proposals only). Alembic `p718a1b2c3d4`.
- **P7-19 part B surfaces milestone (this commit):** smoke 154 PASS / 0 FAIL / 1 SKIP, workspace tabs 368 PASS (zero uncaught browser errors), design slop 0 FAIL / 1 WARN, frontend 137/137 parse+link, fresh-DB walkthrough 30/30, isolated gates/Alembic/drift/preferences/ledgers 47 passed. Genuine fixes: privacy wiring collision, auto-title overwriting custom/placeholder titles, unknown `/api/*` 405→404, relative unauthenticated fetches, library "undefined" counts, malformed chat-list poisoning, mobile composer crowding, slop invariants 21 FAIL→0.
- **Docs final:** measured counts — 1082 `/api` routes (0 stale), 101 route modules, 162 tables, 51 Alembic revisions (single head `p718a1b2c3d4`), 364 test files, 137 frontend JS modules, 27 feature tabs, Work 10 / Create 9 / Settings 12 categories × 29 custom sections; drift pins moved honestly with the rows.
- **State:** Phase 7 batches landed and surfaces verified; no Phase 7 full-suite total claimed here (part A separate). Remaining WEAKER/LACKS + deferred items are the next queue. White-box/black-box, click-to-run and push remain gated. The 4 Partials stay Partial.

### Phase 6 — Refine deeper (2026-12-11; complete)

- **Directive:** Abhishek chose "Keep refining more first" (2026-12-11 ~22:22 IST) over starting white-box/black-box. White-box/black-box, click-to-run and push were NOT started; all stay gated. Base `77d7bcb7`, counts unchanged **729/4/0**, local only, no push.
- **P6-A backend quality (`7f12b47c`):** `api.py` F811 re-export shadowing fixed — colliding handler names keep their historically surviving unqualified binding and gain qualified aliases (`runs_get_run`, `security_list_runs`, `data_analysis_create_run`, …); 4 dead `import httpx` leftovers removed; ruff backlog (3,179 → 3,169) classified and deliberately kept (relative-import/lazy-import convention, complexity metrics, style — no mass churn).
- **P6-B accessibility + UX micro-polish (`d3583f4f`):** focus-ring contrast above 3:1 in both themes; graph-node (26 px), sidebar hint-link (27 px) and desktop tab-close (24 px) hit areas; 16 px checkboxes/radios; no opacity-dimmed operable text; automation controls named with their item; auth errors tied to fields with focus management; profile popup labelled dialog + arrows; mode-popover arrows; specific loading/error live regions on Agents/Automations lists; high-contrast token set completed; Theme Studio accent-vs-ground contrast warning. Probe 37/37, 0 page errors; neighbours 255 passed; frontend 124/124.
- **P6-C stress/edge resilience (`6e4e3e64`):** memory-recall ladder term-prefilters its pool (exact-term memory findable at 10,001 rows when the semantic rung is down, owner-isolated); malformed provider streams fail honestly (EOF frame flush, 4 MiB frame cap, named `RuntimeError` for mistyped Anthropic/Ollama/NVIDIA frames); corrupt non-dict settings blob reads LAN-off (fail-closed) instead of 500; upload disk-full/not-writable is an honest 507 with no partial file/row. Scale measured: 20k-message chat page ~700–800 ms warm; 2,000-project list unbounded by contract (recorded limit).
- **P6-D performance margins (`d0c87a4a`), measured:** launcher `pandas` import Windows-only (launch import ~1.04 s → ~0.09 s, idle RSS ~67 MB → ~18 MB off Windows); `tiktoken` deferred to first token count (fresh backend import loads none; first turn pays ~0.05 s once). Idle RSS / first-load wire re-measured, no change needed; long cache headers for unversioned vendor/fonts rejected.
- **P6-F naming (`a24ffa06`):** `APP_NAME` default and current-facing naming aligned to Sangam (still configurable; LICENSE copyright untouched).
- **P6-G milestone verification (`5e10fdb7`):** reconciled suite (341 test files, 12 sections + integration) raw 5,652 passed / 4 failed / 112 skipped → 3 split-run artifacts proven standalone + genuine drift fixed (probe ruff E702; profile dialog `aria-modal`) → **5,656 passed-equivalent / 0 real failures / 112 skipped** (no single green run claimed); smoke 154/0/1, tabs 368/0, gates 7, frontend 124/124, slop 0 FAIL, fresh-DB 30/30, accessibility probe 37/37.
- **State:** Phase 6 complete; ready for white-box/black-box verification on Abhishek's approval. The 4 Partials stay Partial.
- **P6-E documentation accuracy:** systematic audit of all 123 tracked Markdown files; current-facing drift fixed (README naming UniversalAI → Sangam, stale route-module/table/test-file/tab counts, §3.4 completed to 88 modules, §13.3 regenerated at 133 tables, notifications-inbox frontend now exists), historical logs left historical. The `APP_NAME` code default was then aligned to `Sangam` in P6-F (still configurable).

### Phase 5 — Refine & Optimize, everything perfect (2026-12-11)

- **Directive:** Abhishek — "Before white box and black box, refine optimize make everything perfectly." White-box/black-box verification itself was NOT run; it stays gated on his approval. Base `1b49b51d`, counts unchanged **729/4/0**, local only, no push.
- **P5-C backend refine/security (`ff9eb7d8`):** engineering/spec pipelines were unowned — now owner-scoped (nullable `user_id`, Alembic `f5c0a1b2c3d4`, legacy rows ownerless-readable per precedent, wrong-owner 404); agent-runtime in-memory stores (compaction branches, steering queues, approval tray) owner-stamped/filtered with caps; code-graph HTML export XSS and SVG overlay injection closed; `providers.__all__` TypeError fixed; genuine ruff slice + dead code removed.
- **P5-A interface refine (`d7b0d512`):** data-filled sweep at 1280px/390px with keyboard/Esc/error states, 0 page errors, no P0; fixed Settings mobile overflow, code file-tree long-filename overflow, unnamed library/voice switches, mobile tab-strip height (74→50px, 44px hit area kept), form labels, card wrapping, composer focus ring. Probe 14/14.
- **P5-B optimize (`a8f7cab4`), measured:** shared SSL context — `/api/models` 194→16 ms, `/api/providers` 195→23 ms (median, seeded); selective JSON gzip (chat list 22,185 B → ~1,046 B wire; SSE untouched); font dedup −340 KB duplicate payload, first-load wire −30%; static keep-alive + TCP_NODELAY 117→15 ms.
- **P5-D milestone verification (`d352df27`):** reconciled suite 5,603 passed / 10 failed / 6 errors / 112 skipped → 3 artifacts proven + 13 genuine drift fixed → **5,619 passed-equivalent / 0 real failures / 112 skipped** (no single green run claimed); smoke 154/0/1, tabs 368/0, gates 7, frontend 124/124, slop 0 FAIL, fresh-DB 30/30. One product fix: failed continuation/regeneration no longer restores the pending prompt ahead of an unsent draft.
- **State:** ready for white-box/black-box verification on Abhishek's approval. The 4 Partials stay Partial.

### Phase 4 follow-on P4-G8 — `.chromadb` fixture cleanup (2026-12-11)

- **Fixture memories removed from the real store:** inspection showed all 38 embeddings in `mainfiles/.chromadb` were bench/e2e fixture data (no real user data); backed up outside the repo and deleted — the store recreates empty on first real memory/RAG use. Guard added: `TEST_MODE=1` backends without `CHROMA_DB_PATH` now use a temp-dir store, so probes can no longer pollute the real one. Memory CRUD verified clean on a scratch store; focused isolated tests green. Counts unchanged **729/4/0**. Local only, no push.

### Phase 4 follow-on P4-G7 — cold start (2026-12-11)

- **Startup import deferrals:** tenacity, PIL, and numpy moved to function-local imports at their single use sites (skill retry, OpenRouter image decode, voice VAD); a fresh backend import loads none of them. Spawn-to-first-`/health` median ~5.15 s → ~4.80 s on this machine (load variance ±0.5 s; typically under the 5 s target, not guaranteed under load — remaining cost is 904-route registration breadth). Focused isolated tests 55 passed. Counts unchanged **729/4/0**. Local only, no push.

### Phase 4 follow-on P4-G6 — G-01 composer-draft preservation (2026-12-11)

- **Never lose the typed prompt (D-G01-1…4, delegated by Abhishek 2026-12-11):** Chat draft recovery is now default-on in account/API-scoped `localStorage` (legacy `sessionStorage` migrates; explicit Privacy opt-out deletes the snapshot; sign-out removes recoverable text). The exact typed text is held as a pending submitted draft before the composer clears and is cleared only on a successful/completed turn; provider/network failure and reload mid-turn restore it to the composer, partial replies keep Continue recovery, and newer typed text is never overwritten. Client-side only — the server no-save contract for failed turns is unchanged. Verification: real-Chromium probe 10/10 PASS, 0 page errors; focused isolated tests 26 passed + failed-turn no-save pin 2 passed; frontend 124/124; slop 0 FAIL / 1 WARN. Counts unchanged **729/4/0**. Local only, no push.

### Phase 3 Wave 1 (2026-12-09) — Reference-project adoptions P3-1…P3-4 (13 projects)

### Phase 3 — Ethical-SKIP override adoptions P3-5…P3-7 (2026-12-10, 3 projects)

- **P3-5 — Red-team guardrail probing (jailbreaks #86, ADAPT):** Dev & QA gains a Red-team section that runs 12 first-principles probes (instruction-hierarchy conflict, persona lock, policy override, workspace-instruction injection) against Sangam's own guardrails and reports a score; probes test Sangam itself, no bypass tool, no prompt text copied.
- **P3-6 — Writing Studio (Turnitout-Humanizer #70, ADAPT):** Create gains a Writing Studio — invisible-character purge with count, BibTeX citation generation, tone rewrite, and a code-comment rewriter that refuses (422) if non-comment code changes. An ordinary writing aid; no detector-evasion mechanism.
- **P3-7 — Defensive security review (reverse-skill #77, ADAPT):** Dev & QA gains a Security review section — a 43-case skill-router regression benchmark and a stdlib code scanner (secrets, injection sinks, unsafe deserialization, path traversal) with severity + redacted evidence. No exploit content.
- **Coordinator notes (P3-5/6/7 merge, 2026-12-10):** three workers built in separate worktrees and were cherry-picked by hash; a service restart wiped `/tmp` mid-run and deleted the worktree dirs, but all three commits survived as repo objects. Merged verification 113 passed / 1 skipped; routes 609 → 617; frontend modules 113 parse + link; slop 0 FAIL. Counts unchanged (729 Implemented / 4 Partially / 0 Not implemented). Local only, no push.

### Phase 3 Wave 2 — Research pipeline + local speech engines P3-8…P3-9 (2026-12-10, 4 projects)

- **P3-8 — Research pipeline upgrade (gpt-researcher #64, crawl4ai #25, awesome-mcp-servers #68, ADAPT):** planner → sub-questions → parallel execution agents → publisher with per-source tracking, BM25 context filter with kept/dropped counts, per-run cost ledger on the report, deep-research mode (depth ≤ 3, breadth ≤ 5 caps), schema-based crawl extraction, deep-crawl resume from a persisted frontier, claim-confidence scoring, and a research-source plugin registry.
- **P3-9 — Local speech engines (VoiceStudio #11, ADAPT):** voice settings gain an Engine section — a local speech engine over a local HTTP API (TTS/STT), with detection and an honest unreachable state. The engine stays a separate user-run service (AGPL-3.0, no code vendored). SG-0676 stays Partially — real-time full-duplex still needs a separate loop and no real engine is installed here.
- **Coordinator notes (P3-8/9 merge, 2026-12-10):** two workers in separate worktrees, cherry-picked by hash (only conflict: the drift pin). The P3-8 worker created two tables via `create_all` only; the coordinator added Alembic revision `eb6226b27b00` after `test_upgrade_head_matches_create_all` failed on the merged tree. Merged verification 120 passed / 1 skipped; routes 617 → 620; tables 89 → 91; frontend modules 113 parse + link; slop 0 FAIL. Counts unchanged (729 Implemented / 4 Partially / 0 Not implemented). Local only, no push.

### Phase 3 Wave 2 continued — Diagram import/export + live run board P3-10…P3-11 (2026-12-10, 2 projects)

- **P3-10 — Diagram import + export (diagram-design #36, ADAPT):** import Mermaid (flowchart/sequence), PlantUML (class/sequence), draw.io XML and Excalidraw JSON into the typed diagram IR, with line-numbered fatal errors and layout verification on every import; standalone SVG export and 2× PNG export; a 5-type chooser listing only the types the IR renders.
- **P3-11 — Live run board (OpenMontage #23, ADAPT):** a board inside Runs derived from the run's recorded steps — stages light up as work progresses, stage cards show provider/cost/quality, approval gates (Approve / Approve with edits / Reject) reuse the permission inbox, timestamped replay scrubs the run, and a pre-run estimate shows cost plus the scored provider decision log. No video pipelines; mechanism only.
- **Coordinator notes (P3-10/11 merge, 2026-12-10):** two workers in separate worktrees, cherry-picked by hash (only conflict: the drift pin). The probe caught and fixed a pre-existing `runs.js` history-render race. The coordinator re-based the FIN-4 pins +12 after P3-11's style.css insertion (waived literals verified identical at their new lines). Merged verification 132 passed / 1 skipped; routes 620 → 626; frontend modules 113 parse + link; slop 0 FAIL. Counts unchanged (729 Implemented / 4 Partially / 0 Not implemented). Local only, no push.

### Phase 3 Wave 2 continued — Spec workflow + agent templates P3-12…P3-13 (2026-12-10, 2 projects)

- **P3-12 — Spec-driven workflow (spec-kit #14, ADAPT):** a user-facing, per-project spec workflow — constitution → spec → clarify → plan → tasks published as versioned spec artifacts, a convergence loop that re-runs the project's stored checks until the report says converged (round cap 3, stall detection), a bug-fix flow (assess → fix → verify with recorded verdicts), and idea assessment ending in go / needs-clarification / kill. No CLI or slash-command syntax imported.
- **P3-13 — Agent persona templates + team rosters (agency-agents #38, ADAPT):** a curated catalogue of 20 agent templates across engineering, testing, security and research (persona-file shape: identity, personality, mission, workflows, deliverables, success metrics), 4 ready-made team templates in runbook shape, and portable JSON roster export/import with a dry-run preview. All template wording is original Sangam wording.
- **Coordinator notes (P3-12/13 merge, 2026-12-10):** two workers in separate worktrees, cherry-picked by hash (only conflict: the drift pin). Two new route modules land in ARCHITECTURE.md §3.4 (65 modules). Merged verification 95 passed / 1 skipped (the single failure was the expected drift set-equality for the 20 pending §13.2 rows, fixed by the consolidation); routes 626 → 646; frontend modules 113 parse + link; slop 0 FAIL. Counts unchanged (729 Implemented / 4 Partially / 0 Not implemented). Local only, no push.

### Phase 3 Wave 2 continued — PoC-validated security review P3-14 (2026-12-10, 1 project)

- **P3-14 — PoC-validated security review (strix #61, ADAPT):** Dev & QA gains a security-review run mode that demonstrates each finding with a runnable PoC in a sandbox and reports only validated ones — with CVSS + OWASP classification, reproduction steps and a suggested fix patch (never auto-applied) — plus a recon → exploit → validate → report team template and a diff-scoped CI gate for Sangam's own repo. Defensive only: targets are the user's own code, and user code is never executed by the PoCs. Honest limit recorded: validation is pattern-level, not a reachability proof — the gate "validates" 9 HIGH false positives in `legacy_adoption.py` on the real tree, so it stays diff-scoped until a future batch adds reachability-aware validation or a triaged baseline.
- **Coordinator notes (P3-14 merge, 2026-12-10):** one worker, two commits cherry-picked by hash, no conflicts. Merged verification 106 passed / 1 skipped (the single failure was the expected drift set-equality for the 2 pending §13.2 rows, fixed by the consolidation); routes 646 → 648; frontend modules 113 parse + link; slop 0 FAIL. Counts unchanged (729 Implemented / 4 Partially / 0 Not implemented). Local only, no push.

### Phase 3 Wave 2 continued — Learnings + crew mode P3-15…P3-16 (2026-12-10, 2 projects)

- **P3-15 — Learnings-as-files + blast radius + decision guard (Trail-Code #39, ADOPT P0):** recorded decisions, ruled-out approaches and gotchas are saved as Markdown learning files (per-user / per-project / per-team) and injected into the next run's context; after any agent edit the blast radius from the code graph is shown; before a run's changes are finalised, a deterministic decision check flags any contradiction with a recorded learning (quoting who decided it and why) and requires an explicit override.
- **P3-16 — Crew mode (orca #6, ADAPT):** a coordinator run decomposes a task and spawns one worker run per sub-task, each in its own git worktree of the target repo, with results merged back into the coordinator's chat with per-worker attribution; line-anchored review notes on worker diffs feed back into the agent loop. Workers run sequentially by design (the budget gate must see what earlier workers spent); parallel fan-out is a follow-up.
- **Coordinator notes (P3-15/16 merge, 2026-12-10):** two workers in separate worktrees, cherry-picked by hash (conflicts: `code_agent.py` signature — all three new params kept — and the drift pin). The P3-16 worker created its `crew_runs` table via `create_all` only; the coordinator added Alembic revision `c9d4e5f6a7b8`. Merged verification 81 passed / 1 skipped (4 failures, all resolved pre-consolidation: drift set-equality, duplication audit, 2 tabs-refine pins); routes 648 → 664; tables 91 → 92; frontend modules 114 parse + link; slop 0 FAIL. Counts unchanged (729 Implemented / 4 Partially / 0 Not implemented). Local only, no push.

### Phase 4 — Perfect (2026-12-11, milestone verified)

- **Plan:** Abhishek's directive (2026-12-10 ~23:52 IST) "Build perfectly the sangam from interface to backend everything", with the design directive (2026-12-11 ~00:10 IST, D-P4-4): design authority #92 ui-ux-pro-max-skill + #93 ux-ui-agent-skills alongside the P-01…P-24 playbook; must NOT look AI-generated; NO over-engineering — judge/refine the existing 41 tokens + Theme Studio, no design-system rebuild. Counts unchanged: **729 Implemented / 4 Partially implemented (SG-0095, SG-0184, SG-0189, SG-0676) / 0 Not implemented of 733**.
- **Phase A interface review:** real Chromium, fresh + data-filled accounts, 113 internal screenshots, 0 page errors — **0 P0 / 18 P1 / 40 P2 = 58 findings**.
- **Phase B backend audit** (read-only first, D-P4-2): **0 P0 / 5 P1 / 16 P2 = 21 findings**. Re-measurement vs Phase 2B baselines: cold start 37.0→8.1 s, warm 12.6→10.1 s, RSS 338/363→203/280 MB, recall/RAG 700–1220 ms → MEM 5.7–105 ms / RAG 11.5–27.7 ms, code-map wedge fixed, no regression >20%. Checked clean: Alembic chain, FK integrity, owner scoping (except diagram brands), redaction, injection, layering.
- **P4-A1 `31b6be26` — UI P1:** graph-label ellipsis + de-overlap, tab-strip fade on the real scroller, media-jobs Recent root-cause fix + Retry buttons, mobile composer wrap (supersedes D-POL-2); 5 genuine bugs; probe 7/7, mutants 6/6.
- **P4-B1 `c0e270f0` — backend P1:** mock-provider registry reset (the P3-16 split-run artifact's root cause fixed in product code), honest 502s with minted ids, all 8 notebook models moved to `models.py`; 10 new tests.
- **P4-A2 `e2933892` — UI P1:** borderless-input fix at the shared level, 17 duplicate in-page titles removed, grouped tab model, labels, Model catalog settings section (custom sections 21→22).
- **P4-B2 `6064aa66` — backend P2:** dead code (incl. 48 dead frontend exports), lint slice (backend ruff 3180→3052; F401/F841/B904 zeroed), redaction hardening, DiagramBrand owner scoping (Alembic `eb984e7e7884`, 33 revisions, 128-table metadata); 16 new tests, mutants 7/7.
- **P4-A4 `ffbf2212` + P4-A4-F1 `bf68bf00` — UI P2 remainder + R-45 wrap pin** (D-P4-F1); probe 47/47.
- **P4-A3 `6c9972a9` — UI P2 copy / empty states / pagination / forms;** probe 43/43. Its under-load tabs gap closed at the milestone (406 PASS / 0 FAIL on a quiet machine).
- **P4-B2-F1 `0f81eeff`** — dead `$$` import dropped, not restored (D-P4-F2).
- **Decisions recorded:** D-P4-1…D-P4-8 (incl. D-P4-5 Phase E competitive bar; D-P4-6 complete extraction from all 93 projects as Phase F; D-P4-7 no Rust/TypeScript rewrite — optimize Python + JS first; D-P4-8 licensing discipline — AGPL/GPL ideas only, reimplement, never paste) plus the batch families D-P4-A1-1…4, D-P4-A2-1…4/6/7, D-P4-A3-1…11, D-P4-A4-1…3, D-P4-B1-1…4, D-P4-B2-1…5, D-P4-F1/F2 — full text in RESUME.md "Phase 4 — Perfect" and CODEX_PROGRESS.md §39. TOOLKIT credits #92/#93: THIRD_PARTY_NOTICES.md §5, ADAPTED_CODE_REGISTER.md A99/A100; no names/branding in Sangam.
- **Milestone verification (2026-12-11, final tree):** full isolated suite reconciled in sections (317 files exactly once, no single full run claimed) **5,397 passed / 16 failed / 112 skipped** — 6 proven split-run artifacts standalone (P3-16 contamination ×5, TTFT load flake ×1), 10 genuine pin/doc-drift failures fixed in `6207549a` and re-proven — effective **5,413 passed / 0 real failures / 112 skipped**. App smoke **155 PASS / 0 FAIL / 0 SKIP**; workspace tabs **406 PASS / 0 FAIL**; design-slop **0 FAIL / 1 WARN** (SLOP-07 deliberate); gates **7 passed**; frontend modules **122/122 parse + link**; fresh-DB walkthrough **30/30**; adversarial probe **41/41** after fixing a genuine cancel race it caught (`84a7f8f7`, with regression test). First-load browser probe (the outstanding P-B16 gap, Phase 2B survey method): **2.07 MB / 82 resources / DOMContentLoaded 692 ms** vs Phase 2B baseline **6.37 MB / 63 requests / DCL 2.4 s** — bytes −67%, DCL −71%; mermaid/KaTeX lazy until on-demand render; 0 CDN attempts; 0 console errors.
- **Deliberately left:** password floor (D-P4-B2-1), compare_routes ruff bulk, cross-route import, I001 misorderings, Roomy density stored-but-unconsumed, M-P60 /api retirement (v1.1.0 candidate), multi-tab flag staleness; 4 Partial rows stay Partial. **Still needs Abhishek:** final white-box verification approval; click-to-run Stage 1 vs Stage 2 pick; reload-after-failure prompt-loss decision; main-repo `.chromadb` fixture-memory cleanup decision (not cleaned without asking). **Next:** Phase E competitive bar, then Phase D (#90 → #19 → #91), then Phase F complete extraction — none started by this milestone. Local only, no push.

### Phase 4 P4-G5 — explicit-selection RAG exemption (2026-12-11)

- Files the user explicitly attaches or picks are never withheld by the corrective retrieval grade; ambient weak evidence still gets the honest insufficient-evidence refusal. Closes the last 4 genuine milestone failures. Counts unchanged (729/4/0). Local only, no push.

### Phase 4 P4-G4 — final milestone verification (2026-12-11)

- Full suite reconciled across the whole Phase 4 tree: 5,570 passed-equivalent / 4 real failures / 112 skipped; 14 drift items fixed, 12 split-run artifacts proven standalone, 4 notebook-picker retrieval failures filed for the next batch. Smoke, tabs, gates, fresh-DB all green. Counts unchanged (729/4/0). Local only, no push.

### Phase 4 P4-G3 — recall scaling + quota chips (2026-12-11)

- Memory recall at 5,000 memories: 477.5 → 65–68 ms warm median with identical results. Provider quota chips now show only configured/used providers and stay one row on mobile. Counts unchanged (729/4/0). Local only, no push.

### Phase 4 P4-G2 — evidence batch (2026-12-11, no code change)

- Post-fix full re-sweep closed all 58 interface findings on positive evidence (0 page errors across 140 captures); first-interaction 981 ms to usable input, 1.813 MB first load; per-turn memory flat after warm-up; egress audit found zero unconfigured outbound traffic. Two findings filed for the next batch (mobile quota chips, recall scaling at 10×). Counts unchanged (729/4/0). Local only, no push.

### Phase 4 P4-G1 — source scoping, passage citations, offline line (2026-12-11)

- Chat questions can tick which watched folders they may draw from (unticked folders' files are excluded from retrieval entirely); citations now open the exact passage, highlighted in context; the composer shows one honest line naming unreachable providers while local options keep working. Counts unchanged (729/4/0). Local only, no push.

### Phase F P3-76 — deep-extraction second passes (2026-12-11)

- Watched sources gain folder/git/wiki kinds, opt-in auto-poll and a stale check; blind comparison streams over SSE with a bounded, auditable routing policy; local-engine Cookbook (LM Studio / vLLM) with honest unavailable states; workflow App Mode forms and fingerprint-based partial re-execution; audio and image-op recipes; owner-scoped WebSocket run events with poll fallback; teach-first LLM labels with deterministic fallback, concept callouts, 120-stop tours, Deep Interactive exercises and a per-owner teaching profile. Phase F complete extraction discharged. Counts unchanged (729/4/0). Local only, no push.

### Phase F P3-75 — #37 awesome-llm-apps candidates (2026-12-11)

- Fourth Phase F complete-extraction batch (Apache-2.0 collection — adapted with credit A107; no names/branding in Sangam). All 15 shortlisted candidates surveyed live first. Counts unchanged: **729 Implemented / 4 Partially / 0 Not implemented of 733**. No new table or migration; 14 new routes.
- **RAG quality:** the chat attached-files path now grades retrieval and retries once with a rewrite (the knowledge route already did); still-weak evidence produces an explicit insufficient-evidence refusal instead of fake grounding, and citations are validated as exact quotes. **RAG Failure Diagnostics** classifies retrieval/ranking/chunking/generation failures deterministically with evidence numbers.
- **Review tools:** LLM Panel (anonymised shuffled rebuttals regrouped by finding, contested points named), Scope Creep Detector (diff vs stated intent → keep/split/justify), Commit Archaeologist (why a file exists, from read-only local git history), Dependency Doctor + Upgrade Advisor (manifest checks + upgrade verdict), Release Radar brief (impact ranking, patch-noise filtering; live fetching deliberately left), hash-chained audit trail (tamper-evident; the source's invented trust scores confirmed SKIP).
- **Skills and projects:** Self-Improving Skills as proposal-only (binary-criteria scoring, diff shown, apply requires explicit approval through the versioned save — no silent overwrite); Project Graveyard stalled-work audit with one finish-it recommendation; First Reader report-only pass in Writing Studio, labelled simulated.
- **Measured, not claimed:** compact table serialisation −57.2% tokens on a uniform 100-row table (irregular data refused, JSON kept); anomaly-keeping log compaction 324 tokens with the fatal needle kept, where plain truncation used 3209 tokens and lost it. Dashboard Canvas renders a validated spec as one script-free HTML artifact — no second canvas.
- **Verification:** 17 new tests, neighbours green (115 + 79 + 63); browser probe 5/5 PASS, 0 page errors; mutants caught; frontend 123/123 parse + link; design-slop 0 FAIL. **Next:** deep-extraction second passes. Local only, no push.

### Phase F P3-74 — #55 coolify mechanisms (2026-12-11)

- Third Phase F complete-extraction batch (Apache-2.0 source — adapted with credit A106; no names/branding in Sangam). Counts unchanged: **729 Implemented / 4 Partially / 0 Not implemented of 733**. One migration (35 revisions, 133 tables); 11 new routes. This batch also discharges the #83 Gotify second pass — multi-channel notifications built once.
- **Scheduled backups that prove themselves:** a backup job type in the trigger layer snapshots SQLite (online backup) + Chroma with a sha256 manifest and per-table row counts, copies to a folder you choose (no S3 — local-first), prunes by retention (marked backup folders only), and verifies every backup by restoring it into scratch — integrity check, row-count compare, hash check. A backup that cannot be restored counts as a failed backup, and success/failure are notification events.
- **Telegram, Discord, Slack and email channels** join Gotify, all on the same model: encrypted secret, masked reads, per-event toggles off by default, send-test, delivery log. Seven events grouped runs / backups / scheduled tasks / system, chosen per channel. Failure hygiene: a channel auto-disables after 3 consecutive failed deliveries (reason shown; saving or a successful test re-enables it), repeat failure notifications are suppressed externally (the in-app record always stands), and a scheduled task auto-disables after 10 consecutive failures. Verified against a local stub server — no real-service delivery is claimed without real credentials. Pushover deliberately skipped.
- **Ops resource strip** on Runs: host CPU/memory/disk + database health beside the live board, honest "unavailable" when a metric cannot be read. PR-preview analogue deliberately skipped (no deployment target; artifact preview already exists).
- **Verification:** 14 new tests (backup round-trip, tamper detection), neighbours 47 + 128 passed; browser probe 7/7 PASS, 0 page errors (one genuine re-render bug found and fixed); mutants caught; frontend 123/123 parse + link; design-slop 0 FAIL. **Next:** #37 candidates. Local only, no push.

### Phase F P3-73 — #54 rea mechanisms (2026-12-11)

- Second Phase F complete-extraction batch (MIT source — adapted with credit A105; no names/branding in Sangam). **Ethical boundary held: no reverse-engineering capability taken** — the borrowings are the output contract and the catalog. Counts unchanged: **729 Implemented / 4 Partially / 0 Not implemented of 733**. No new table or migration; 4 new routes.
- **Evidence + limitations contract:** a typed record (claim / basis / confidence observed|derived|inferred / authority / limitations / unknowns) enforced wherever answers are produced — an uncited observed/derived claim is refused, limitations are always required, an inferred claim requires its unknowns. Research reports always append a computed "Limitations and unknowns" section; code-graph evidence carries the validated contract; `POST /api/evidence/validate` is the agent-answer gate. (The source's own field names could not be confirmed live, so Sangam's own names are used and that is stated.)
- **Generated tool catalog** in Library Reference — generated on-read from the live registry, result schemas, prompts and contracts with a content fingerprint, so it cannot rot. **Verification template:** "verified" requires the original, the method, and a check count of at least 1, else refused. **Practice fixtures:** verified browser recordings become reproducible eval fixtures with zero model calls; unverified recordings are refused.
- **Readiness doctor:** voice-engine checks with exact remediation, a tool check, and a readiness summary — and the Doctor UI now actually calls the endpoint (it never did). **Backup-before-install:** skill install backs up the full existing directory before replacing it, and the dry-run plan shows what will be replaced and where the backup goes.
- **Verification:** 12 new tests, neighbours 90 passed / 0 failed; browser probe 8/8 PASS, 0 page errors; mutants 3/3 killed; frontend 123/123 parse + link; design-slop 0 FAIL. **Next:** #55 coolify. Local only, no push.

### Phase F P3-72 — #53 coucou mechanisms (2026-12-11)

- First Phase F complete-extraction batch (MIT source — adapted with credit A104; the source's name/character/sounds do not enter Sangam). Counts unchanged: **729 Implemented / 4 Partially / 0 Not implemented of 733**. No new table or migration; 14 new routes.
- **Approval strip:** pending approvals and parked questions are visible under the tab strip wherever you are, polled live — Allow, Deny, or Always (approve + store a per-tool always-allow rule; stage gates and questions are refused, never blanket-approved; revoke in the Approvals view). Multi-choice questions (up to 4) are answered inline, exactly once, and resume the waiting run.
- **Nine repo-agent templates** (Night Shift, PR Reviewer, CI Fixer, Issue Triage, Deps & Security, Ship Log, Release Prep, Memory Gardener, Prod Watch) with the rule enforced: output always waits for your click. PR Triage and Weekly Recap ship as Monday routine templates, created disabled; there is no live PR queue (the GitHub connector exposes no such capability — recorded in the template, which works from local/pasted data).
- **Repeated-task miner + memory-effectiveness ranking:** deterministic clustering over your own messages and run titles proposes skills (never auto-creates); memories are ranked by access/recency/importance with the basis disclosed.
- **Weekly recap:** read-only 7-day aggregation over run logs, delivered by the Monday routine. **Team lead report:** one consolidated report per team run. **4-step agent builder** over the existing template schema.
- **Voice:** hold-to-talk in the composer (no OS-global hotkey in a web app — stated in the UI), on-device dictation stats, notetaker with honest capture limits and delete-after-transcribe. Parakeet was evaluated and not shipped (no runtime on this machine, no measured comparison possible); SG-0676 stays Partial. Project galaxy deliberately skipped (the teach-first graph is already clearer); plan-usage pill renders nothing when no quota is known — never an invented number.
- **Verification:** 13 new tests, neighbours 162 passed; browser probe 8/8 PASS, 0 page errors; mutants 4/4 killed; frontend 123/123 parse + link; design-slop 0 FAIL. **Next:** #54 rea, #55 coolify. Local only, no push.

### Phase D P3-71 — #91 hachi mechanisms (2026-12-11) — Phase D complete

- Third and last Phase D batch (Apache-2.0 source — adapted with credit A103; no names/branding in Sangam). Counts unchanged: **729 Implemented / 4 Partially / 0 Not implemented of 733**. No new table or migration; 1 new route.
- **Executable skill assertions:** a skill can declare deterministic checks in its frontmatter (parameter non-empty, comparisons, membership, tool available — a closed DSL, no eval); the executor checks them before dependencies and before the model — a failure refuses the run with the assertions named and the model is never called. Invalid syntax fails authoring checks and fails closed at runtime.
- **Versioned skill saves:** every save over an existing skill archives the prior content and appends a changelog entry (sequence, time, prior/new hashes, note, line delta) — no silent overwrite remains; history survives install. `GET /api/skills/{name}/changelog` reads it back.
- **Worst-case cost refusal:** hard-stop run budgets now refuse **before** the model call when spent + worst-case estimate would cross the cap (real model prices; an unknown price stays unknown, never invented); warn-only budgets warn. Previously refusal only happened after the ledger had already crossed.
- **Already had, recorded:** the routing index (progressive injection with a character budget), permission tiers enforced in code, and the append-only memory gardener already exist — verified, not rebuilt. Node-level skill-body loading, mid-loop budget re-checks, and a changelog UI deliberately left.
- **Verification:** 9 new tests, neighbours 242 + 94 passed; deterministic cost test (cap 100 → 429 before the provider); browser probe 14/14 PASS, 0 page errors; mutants caught; design-slop 0 FAIL. **Phase D complete** (#90, #19, #91). **Next:** Phase F complete extraction. Local only, no push.

### Phase D P3-70 — #19 archify mechanisms (2026-12-11)

- Second Phase D batch (Apache-2.0 source — adapted with credit A102; no names/branding in Sangam). Counts unchanged: **729 Implemented / 4 Partially / 0 Not implemented of 733**. No new table or migration; 3 new routes.
- **Architecture Diagnosis:** deterministic, model-free analysis over the code graph — dependency cycles with `file:line` edges, fan-in/out and instability, most-coupled pairs with evidence, symbol/file hotspots, and layer breaks with source lines (layers overridable; unlayered files listed, never guessed). Limitations are counted from the graph stats, and the response embeds a one-page explainer: conclusion first, every claim cited to `file:line`, an uncited claim refused. Knowledge panel included.
- **Diagram story:** dependency-first steps over the architecture diagram (cycle breaks recorded), narration, markdown, and Manim scene code that passes the motion pipeline's own validators — with an honest 1920×1080 engine-required block instead of a fake video.
- **PR walkthrough marked on the diagram:** impact-ordered steps over a diff, each naming its diagram component, marks beside the unchanged validated diagram; new files stepped with an honest note.
- **Already had, recorded:** the 10 diagram types (13-type catalogue + 5-type typed IR + import/export already cover them); tour/renderer, explain-change, and cited research already exist — only the missing formats were built.
- **Verification:** 13 new tests, neighbours 152 passed / 4 skipped; browser probe 5/5 PASS, 0 page errors; mutants caught; frontend 122/122 parse + link; design-slop 0 FAIL. **Next:** #91 hachi. Local only, no push.

### Phase D P3-69 — #90 locally-uncensored mechanisms (2026-12-11)

- First Phase D batch (AGPL-3.0 source — ideas only, reimplemented in Sangam's own code; credit A101; no names/branding in Sangam). Counts unchanged: **729 Implemented / 4 Partially / 0 Not implemented of 733**. No new routes, table, or migration.
- **Hunk-by-hunk diff review:** run detail now shows per-file hunks computed from the pre-run snapshot; accept or reject each hunk — reject splices only that hunk back to pre-run bytes, a stale hunk is refused (409) rather than blind-spliced, and every decision is recorded on the run. (Rewind to before the run shipped in P4-E1.)
- **Scheduled watchers — cron fixed:** 5-field cron expressions previously fired hourly whatever they said (`0 9 * * 1` included) and invalid expressions were accepted; now real next-fire computation (lists/ranges/steps, UTC) with strict validation, inherited by workflows.
- **Model fit-marking:** the Models catalog marks local models with whether they fit this machine and the estimated size; remote models stay unmarked.
- **Character builder:** Agent Hub gains a character builder (identity/personality/style/greeting/example) composed into the system prompt for review before save.
- **Already had / not built, recorded:** voice interruption already works (mic-start stops speech); full-duplex voice stays SG-0676 Partial, not faked. Computer control deliberately not built (native per-OS drivers, no display session in the server deployment, high-privilege surface) — revisit with click-to-run.
- **Verification:** 11 new tests, neighbours 55 passed; browser probe 8/8 PASS, 0 page errors; mutants caught; frontend 122/122 parse + link; design-slop 0 FAIL. **Next:** #19 archify, then #91 hachi. Local only, no push.

### Phase 4 Phase E — Competitive bar fixes P4-E1…E4 (2026-12-11)

- **Bar:** Abhishek (voice note, 2026-12-11 ~10:03 IST) set the perfection bar competitive — Sangam one-vs-all against Claude, ChatGPT, Codex, Copilot and the rest (D-P4-5). The comparison (live-fetched competitor sources + Sangam's measured numbers) scored 1 WINS / 4 PARITY / 2 LOSES by area: Sangam wins offline/local-first, loses chat experience and code agent; ranked gaps G-01…G-18. Then D-P4-9 (2026-12-11 ~10:18 IST, "Skip this unnecessary think, focused on sangam"): build first, no new analysis documents, fixes in priority order. Counts unchanged: **729 Implemented / 4 Partially / 0 Not implemented of 733**.
- **P4-E1 `da46fc00` (G-04, P0) — code-agent file-restore rewind:** every file a run touches is snapshotted before its first edit (hash + pre-run bytes in the run record, caps 1 MiB/file, 10 MiB/run, git-aware but not git-dependent); run detail gains "Restore to before this run" (Files only / Conversation only / Files and conversation, two-click confirm), conversation half reusing the P3-59 checkpoint — which plain code-agent runs now actually save (probe-found gap, D-P4-E1-7). Alembic `c41e9f2a7b08` (34 revisions, single head; metadata 128 → 130 tables). Probe 7/7 PASS, 0 page errors; 8 new tests; neighbours 151 passed; mutants caught. Shell edits are not snapshotted — the restore response says so honestly.
- **P4-E2 `d6a2e248` (G-07 + G-02, P0) — fused retrieval path:** one fused scorer (semantic + keyword + entity, RRF + rerank, query-term coverage) orders every served record; the FTS/keyword ladder is fused into the same ordering, not a third path. Baseline correction: the comparison's "recall@1 0/12" was a measurement artifact; re-measured on the same fixture, live recall went **10/12 → 12/12, MRR 0.917 → 1.000**. Chat now signals degraded memory recall (`"memory"` in `degraded_parts`) so an ungrounded reply never passes as grounded. 145 tests passed; mutants caught.
- **P4-E3 `008e9821` (G-05, P1) — code-agent test gate:** after edits, the workspace's declared test command runs (discovery: `package.json` → `Makefile` → `pyproject.toml`; never invented), failures feed back for one fix turn + re-run, still failing → `error` with no `done`, no declared command → honest `untested`. Probe-found bug fixed: the mock provider's deterministic tool-call id made the exactly-once journal replay a stored write instead of executing the fix turn. Probe 5/5 PASS; 17 new tests, neighbours 66 passed; mutants M1…M7 caught.
- **P4-E4 `92493ba6` (G-13, P1) — startup profile:** router warm-up moved off the blocking path (`/health` registers first), lazy `openai` SDK import. **Cold < 5 s target NOT met, reported honestly:** best cold 7.98 s (import ball ~6 s + spawn + route materialisation); lifespan 6.39/6.31 s → 1.25/1.40 s; spawn→first-`/health` 14.2/12.7 s → 8.0/8.2 s; warm < cold now holds. Tests 5 + 172 + 168 passed; mutants caught.
- **Merged-tree verification:** new-batch files + alembic chain + recall benchmark 48 passed; agent-engine neighbours 47 passed; frontend 122/122 parse + link; design-slop 0 FAIL / 1 WARN. **Still needs Abhishek:** G-01 composer-draft decision (pinned no-save contract), final white-box verification approval, click-to-run Stage 1 vs Stage 2 pick. **Next:** Phase D (#90 → #19 → #91), then Phase F complete extraction. Local only, no push.

### Phase 3 — Close-out (2026-12-10, complete)

- **Final state:** Phase 3 complete (close-out), HEAD `93e85f0f` (P3-63-68-F1). Batches P3-1 → P3-68 plus follow-ups P3-63-F1, P3-63-F2, P3-65-F1 and P3-63-68-F1 (persistent team-run criteria form, typed decision in the run-detail gate panel, hunt-learn approach/outcome fields with real error surfacing). Credits A1–A98. Of 89 reference projects: **73 verified and credited** (ADOPT 4/4, ADAPT 62/65, TOOLKIT 7/9), 13 surveyed but never implemented, 3 dead (404). Counts unchanged (729 Implemented / 4 Partially / 0 Not implemented). Local only, no push.
- **Ledger reconciliation:** the per-project table (ledger §1) was reconciled row by row against the batch files and the credits register — every stale "survey-pending" row now carries its final verdict, status, landing commit and credit, including the two pre-Phase-3 stabilisation credits (#9 codebase-memory-mcp, A6; #42 council-of-high-intelligence, A17). The §4 survey totals were corrected (ADOPT 3→4, ADAPT 67→65, TOOLKIT 8→9, SKIP 8, DEAD 3), and the running "projects verified" figures (77 at §37) were corrected to the distinct reconciled count of 71 Phase-3 projects (+2 pre-Phase-3 = 73).
- **Close-out fixes (`20c7cde5` re-baseline + result schema + frontend races, `959cfa53` layering, `2a757c1c` credits):** toolkit audit — 0 new credits, A45/strix extended (its TOOLKIT note discharged: Sangam's own gate run against its own tree "validated" 9 HIGH pattern-level findings in `legacy_adoption.py`, recorded false positives; gate stays diff-scoped); re-baseline — test-only pin fixes across 13 test/probe files; `render_motion_scene` result-schema fix (builtin-tool scope 12 → 13); 3 frontend race fixes (palette Ctrl+P listener before the flags fetch; Knowledge membership options swapped atomically; Remove-button enablement across mid-flight re-renders); `ProviderRoleDefault` moved from `providers_routes.py` to `models.py` (SG-0131 layering guard now green, no schema change).
- **Deliberately left:** dead repos #2/#19/#22; #37 pointer never mined; #43 quickemu builder use only; ADAPT P2 #53/#54/#55 never implemented; remaining SKIPs #34/#60/#75/#18; SG-0676 stays Partial (VoiceStudio is TTS/STT only); reload-after-failure prompt loss; smoke run-7 observations noted, not investigated; palette race residual; nested duplicate "Usage" regions wart (full list with reasons: ledger §38).
- **Still needs Abhishek:** final white-box verification approval (now to cover data-filled states AND the P3-67/68 surfaces) and the click-to-run Stage 1 vs Stage 2 pick. **Milestone verification (final tree, HEAD `93e85f0f` + close-out fixes):** full isolated suite reconciled **5,383 passed / 112 skipped / 3 failed — all 3 proven split-run artifacts** / **0 real failures** (total 5,498 = collect-only); smoke **155 PASS**, workspace tabs **406 PASS**, slop **0 FAIL / 1 pre-existing WARN**, gates **7 passed**.

### Phase 3 Wave 2 continued — multi-agent pentest orchestration + typed decisions P3-67…P3-68 (2026-12-10, 2 projects)

- **P3-67 — Multi-agent pentest orchestration: durable hunt campaigns, 7-Question Gate, chain building, three-mode RAG fallback, dry-run gate (H-mmer/pentest-agents #30, ADAPT P2, patterns only, MIT per pyproject.toml):** Dev & QA gains a Hunt campaign panel — a durable stage machine (new → sync → brain-init → analyze → surface → hunt → validate → chain → report → dupcheck → submit → learn) over the P3-7 scanner and P3-14 PoC validation, with a persistent endpoint "brain", the source's actual 7-Question Gate (verified from `.claude/agents/validator.md`; first NO kills), analytic A→B chains over validated findings only (never executed), dupcheck against campaign history and the P3-7 findings table, a learn stage that feeds P3-64 run-memory, and a binding dry-run gate for destructive campaign ops. Knowledge RAG gains a named three-mode fallback (semantic → SQLite FTS → local keyword) with the serving mode recorded on every result. Defensive framing only, scope-gated: no scope record, no campaign; third-party targets without allowlist proof are refused. No payloads, no exploit content. 60 new tests passed; browser probe NOT run (generic subagents cannot drive a live browser).
- **P3-68 — Typed decisions with calibrated abstention + confidence-threshold routing (mohit67890/imajev #84, ADAPT P2, pattern only, Apache-2.0):** a typed-decision primitive (choice / yes-no / score, probability distribution + `unknown_probability` + `abstained`) with a confidence threshold (default 0.90, Settings → Agents & Safety): at/above the threshold the agent acts, below or abstained it routes to the human with the probabilities shown — every routing recorded on the run. One gate is wired end-to-end: the destructive-command ask tier consults a typed decision through a real `GateNode` (a policy ask is never overridden by confidence). Plus a photo-vs-record check (reference + target image) and an honest calibration report (accuracy null until a user verdict exists). The local Ollama adapter ships disabled (`not-evaluated` — nothing listens on 127.0.0.1:11434, no weights downloaded, no bench numbers quoted as Sangam's). 42 new tests passed; browser probe NOT run (generic subagents cannot drive a live browser).
- **Coordinator notes (P3-67/68 merge, 2026-12-10):** two workers in separate persistent worktrees, both cherry-picked clean onto `99fde16b` (base had moved 1 commit past `b07a2c8c` with the P3-65-F1 probe follow-up) as `8d97ac9c` (P3-67) and `13c33831` (P3-68) — the only conflict was the drift pin, resolved to 846 with both workers' route lists kept. Coordinator fixes: Alembic revision `9f3a7c2e1b84` (all 8 tables, NOT NULL flags matched `create_all` first draft); alembic-chain builder now imports both new modules; ARCHITECTURE.md §13.2 +21 rows, drift pins 825 → 846; DUPLICATION_AUDIT.md regenerated (32 revisions). Merged verification: neighbours 502 passed / 11 failed — 10 gotify failures proven the pre-existing MASTER_KEY split-ordering artifact (gotify alone re-run 15 passed / 0 failed) and 1 drift set-equality, fixed by this consolidation; re-run of the fixed set 183 passed / 0 failed; skill files 65 passed; `--check-arch` exit 0 (84 modules, 32 revisions, 129 tables, 846 rows); frontend modules ALL 122 PARSE + LINK; slop 0 FAIL. Browser probes outstanding for both batches — the parent must probe the Dev & QA hunt-campaign UI and the Runs UI routed-to-human card with probabilities. Counts unchanged (729 Implemented / 4 Partially / 0 Not implemented). Local only, no push.

### Phase 3 Wave 2 continued — teams-first orchestration + Gotify push notifications P3-65…P3-66 (2026-12-10, 2 projects)

- **P3-65 — Teams-first orchestration: staged team pipeline, structured-verdict reviewers, persistent (Ralph) mode, goal artifacts, pre-flight danger scan (Yeachan-Heo/oh-my-claudecode #62, ADAPT P2, patterns only, MIT):** a team run mode (plan → spec → execute → verify → fix loop over the existing team dispatch) whose reviewer roles emit structured verdicts — validated on write, stored as rows and as run steps so the P3-63 quality loop can cite them as scored evidence; a persistent mode that finishes `done` only when every behaviour-contract criterion's verify text appears in the trace; durable goal/checkpoint/evidence artifacts with `done`-without-evidence coerced to `unverified`; a pre-flight danger scan reusing the shell-guard patterns (`block` without confirmation → 409); skill-extraction proposals that are draft-only until approved. No tmux/CLI machinery, no deep interview, no provider advisor; no production-target scan signals (no pattern exists in the guard modules). 25 new tests passed; browser probe NOT run (generic subagents cannot drive a live browser).
- **P3-66 — Gotify push notifications: opt-in channel, per-event toggles, delivery log (gotify/server #83, ADAPT P2, pattern only):** a "Push notifications" channel in Settings → General — server URL + Fernet-encrypted application token, per-event toggles (run finished, run failed, agent needs input, scheduled task done), a test action reporting the real outcome, and a delivery-attempt log (last 100/user, token never stored). Delivery is wired at the `record_notification` seam after the in-app record; a failed delivery never breaks the run or the in-app notification. In-app stays the default; Gotify sends nothing until configured and toggled on. No gotify code reused — a small outbound REST client written fresh; no in-Sangam server, no WebSocket receiving, no Telegram/Discord/Slack. 15 new tests passed; browser probe NOT run (generic subagents cannot drive a live browser).
- **Coordinator notes (P3-65/66 merge, 2026-12-10):** two workers in separate persistent worktrees, both cherry-picked clean onto `7a7820c3` (no conflicts; shared files auto-merged, both routers and both lazy-import entries verified present). Coordinator fixes: Alembic revision `b7c2e4f9a1d3` (all 7 tables, NOT NULL flags matched `create_all` first draft); alembic-chain builder now imports both new modules; ARCHITECTURE.md §13.2 +18 rows, drift pins 807 → 825; DUPLICATION_AUDIT.md regenerated (31 revisions). Merged verification: neighbours 267 passed / 15 failed — all 15 proven the pre-existing MASTER_KEY split-ordering artifact (re-run of the two affected files 26 passed / 0 failed); skill files 30 passed; `--check-arch` exit 0 (82 modules, 31 revisions, 121 tables, 825 rows); frontend modules ALL 122 PARSE + LINK; slop 0 FAIL. Browser probes outstanding for both batches — the parent must probe the real Runs UI and the real Settings UI. Counts unchanged (729 Implemented / 4 Partially / 0 Not implemented). Local only, no push.

### Phase 3 Wave 2 continued — agent quality loop + run-memory P3-63…P3-64 (2026-12-10, 2 projects)

- **P3-63 — Agent quality loop: capability graph, trace scoring, versioned eval dataset, compare-models, improve measurement (overmind-core/overmind #46, ADAPT P2, AGPL-3.0 ideas only):** deterministic pure-function scoring (8 criterion types; every score carries its basis; no-evidence checks never pass), capability graph derived from recorded runs (per-user — `AgentRun` has no project column), versioned append-only eval datasets with redacted entries, compare-models re-scoring of recorded calls, before/after prompt measurement pinned to a dataset version; 13 owner-scoped routes, Runs UI section. No overmind code read, copied, or embedded; no fine-tuning or training infra.
- **P3-64 — Run-memory: successful-approaches store, two-level summariser, reflector, embedding-consistency guard (vxcontrol/pentagi #73, ADAPT P2, memory pattern only):** approaches learned only from runs that finished `done`, mirrored into the existing Chroma vector memory and retrievable by task goal with source run shown; extractive-first turn→run summaries with an honest LLM degradation; once-per-run reflector whose note is labelled a suggestion; embedding-model change blocks vector retrieval until a re-embed is recorded. D-P64-1 re-verification done first: PentAGI's reflector is in-loop recovery and its summarizer is chain compaction — Sangam's versions are adaptations, not copies. No pentesting capability, tool, or workflow taken.
- **Coordinator notes (P3-63/64 merge, 2026-12-10):** two workers in separate persistent worktrees, P3-64 cherry-picked clean, P3-63 conflicted only on `database.py` (both added lazy-import entries — resolved to keep all three modules). Coordinator fixes: Alembic revision `a84862adbab8` (all 7 tables, NOT NULL flags matched `create_all` first draft); first draft's `down_revision` was wrong (`fa40fdcf16c8` from alphabetical `ls` — real head `556d81008694`, fixed); alembic-chain builder now imports the three new modules; ARCHITECTURE.md §13.2 +18 rows, drift pins 789 → 807; DUPLICATION_AUDIT.md regenerated (30 revisions). Merged verification: neighbours 243 passed / 0 failed; `--check-arch` exit 0 (80 modules, 30 revisions, 114 tables, 807 rows); frontend modules ALL 122 PARSE + LINK; skills 43; slop 0 FAIL. The pre-existing `test_tool_result_schemas` failure was re-proven at base `3dfa036e`. Browser probes outstanding for both batches (generic subagents cannot drive a live browser) — the parent must probe the real Runs UI. Counts unchanged (729 Implemented / 4 Partially / 0 Not implemented). Local only, no push.

### Phase 3 Wave 2 continued — interactive classroom + teach-first graph P3-61…P3-62 (2026-12-10, 2 projects)

- **P3-61 — Multi-agent interactive classroom → Learn/teaching surface (THU-MAIC/OpenMAIC #8, ADAPT P2):** classmates + roundtable (fixed Sceptic / Applier / Questioner, max 3 rounds), project-based learning with milestones (owner-scoped `pbl_sessions` table), slides (teacher-emitted deck, capped at 10, strictly parsed), @-mention lesson scoping (unknown scope → honest 400, never silent fall-back), and one deterministic guided-scenario type. 19 new tests passed; browser probe NOT run (generic subagents cannot drive a live browser). Commit `289d2773`.
- **P3-62 — Teach-first interactive knowledge graph (Egonex-AI/Understand-Anything #71, ADAPT P1):** guided dependency-ordered tours stored as Library documents, domain/business view with evidence per domain, detail-level switch (overview / standard / deep), graph-reviewer integrity check, and a mind-map view for Knowledge collections. Deterministic-structure / LLM-semantics split kept as the architectural rule. Diff impact already existed and was not rebuilt. 24 new tests passed; browser probe NOT run. Commit `15ebb8b7`.
- **Coordinator notes (P3-61/62 merge, 2026-12-10):** two workers in separate persistent worktrees, both cherry-picked clean (no conflicts; only shared file `style.css`, hunks disjoint). Coordinator fixes: Alembic revision `556d81008694` (`pbl_sessions`, NOT NULL flags corrected to match `create_all`); ARCHITECTURE.md §13.2 +14 rows, drift pins 775 → 789; stale P3-58 test pin fixed (proven failing at base `621d4b73`); DUPLICATION_AUDIT.md regenerated (29 revisions); CODEX §33 heading "hash-fix PENDING" corrected to `621d4b73`. Merged verification: neighbours 249 passed / 1 skipped / 2 failed (both fixed pre-consolidation); re-run of the fixed set 74 passed / 1 skipped / 0 failed; skill files 30 passed; `--check-arch` exit 0 (78 modules, 29 revisions, 107 tables, 789 rows); frontend modules 121 parse + link; skills 43; slop 0 FAIL. Counts unchanged (729 Implemented / 4 Partially / 0 Not implemented). Local only, no push.

### Phase 3 Wave 2 continued — layering + durable store + behaviour contract P3-59…P3-60 (2026-12-10, 2 projects)

- **P3-59 — Agent-loop layering + durable run/task store + skill-pack package model (earendil-works/pi #10, ADAPT P1, follow-through on P3-21):** P3-21 already built all three layering seams; this batch fixes the one real seam bug — with a restricted `tool_registry` injected, `run_agent` offered the model tools from the DEFAULT registry that the loop contract then refuses; offered schemas are now built from the injected registry, behaviour-preserving when default. Durable conversation checkpoints (`durable_conversations` table, Alembic `def0ef6cba38`): the loop transcript persists per turn when `persist_conversation` is on (opt-in, default False) and a later run resumes from it via `initial_messages`. A durable-task worker executes queued `agent`-kind tasks via `run_agent` with the run id linked for crash-resume (`document`/`general` kinds honestly report `unsupported_kind`). Skill-pack archive install with SHA-256 manifest verification (refuses on mismatch) + `packages-lock.json` and uninstall; a per-tool audit against pi's four built-ins (13 registered, 10 keep / 3 flag, no deletions). Verified: 28 new tests passed; behaviour probe PASS, byte-identical to the `0cc3eeb8` baseline after scrubbing. Commit `db314adb`.
- **P3-60 — Karpathy behaviour contract for the agent loop (multica-ai/andrej-karpathy-skills #66, ADAPT P0 + TOOLKIT):** the four principles in Sangam's own words appended to the code-agent system prompt only, a run-completion contract parsed from the final answer into a recorded `behaviour_contract` step (`Assumptions:` / `Success criteria:` / `Changed lines:`, readable via `GET /runs/{id}`; honestly incomplete when the model states nothing), a deterministic surgical-changes diff check surfaced as a `review` step (never an auto-revert), a `behaviour-contract` registry skill (index 42 → 43), and a lite path for trivial tasks. No Karpathy branding in Sangam. Verified: 19 new tests passed; probe PASS 3/3 (route code-agent run, route review run with diff, scripted-adapter run with a complete contract). Commit `e7c584a5`.
- **Coordinator notes (P3-59/60 merge, 2026-12-10):** two workers in separate persistent worktrees, both cherry-picked clean (no conflicts; shared file `code_agent.py` only, hunks disjoint). Coordinator fixes: Alembic revision `def0ef6cba38` (`durable_conversations`); alembic-chain test builder now imports `durable_conversations` (lazy-import trap, D-STAB6-5 precedent); ruff I001 import order in `code_agent.py`; stale skill-count pins fixed (provenance 42 → 43, `PACK_SKILLS` 37 → 38) + the missing `behaviour-contract` credits row; DUPLICATION_AUDIT.md regenerated (28 revisions). Merged verification 565 passed / 38 skipped / 0 failed; probes re-run on the merged tree (P3-59 PASS with a baseline comparison showing only the added contract step; P3-60 PASS 3/3); `--check-arch` exit 0 (78 modules, 28 revisions, 106 tables, 775 rows); frontend modules 121 parse + link; skills 43; slop 0 FAIL. Counts unchanged (729 Implemented / 4 Partially / 0 Not implemented). Local only, no push.

### Phase 3 Wave 2 continued — skill suggestions + Concise replies P3-57…P3-58 (2026-12-10, 2 projects)

- **P3-57 — Stack detection → skill suggestion/install + audited-registry security model (midudev/autoskills #47, ADAPT P1):** when a project/workspace is opened, Sangam detects its stack from manifests/config files and suggests the matching skills from **Sangam's own registry** (one-click install, dry-run preview, suggest-only by default). The audited-registry security model is adopted wholesale: deterministic ingest review (injection/supply-chain + banned-calls AST scan → `clean`/`flagged`, recorded), SHA-256 registry manifest, `skills-lock.json` pinning with `bundle_hash` + `audit`; pack enable now refuses (409) a pack whose skills mismatch the manifest, and the Library Skills tab gains a click-triggered "Stack suggestions" panel plus "Audit: clean/flagged" on skill cards. Verified: 26 new tests passed; browser probe PASS, all 4 checks, 0 page errors (seeded React+TS+Tailwind/FastAPI workspace detects all 5 techs; tampered `tdd` reports mismatch and install refused 409; Library UI Detect stack + Install lands `data-analysis`). Commit `e0cdf1e2`.
- **P3-58 — Concise-output style pack, "Concise replies" (ayghri/i-have-adhd #1, ADAPT P2):** the 10-rule action-first output discipline adapted as a per-user style pack (off by default): system-prompt overlay + reply post-processor (list cap 5 with an explicit `+N more` marker, opener stripping) + a one-line state strip above the reply (`Project: … · Next task: … · Last decision: …`) rendered from existing session state, never model-generated, persisted so reloads keep it. One decision point (`concise_replies_active`) now drives overlay, strip, and post-processor alike, including the per-chat Tune override. The skill's name and ADHD framing are NOT used in Sangam. Verified: 12 new tests passed; browser probe PASS, 0 page errors (strip renders when on; persisted reply capped 5 + "+2 more" after reload; off → no strip; Tune override with setting off → strip again). Commit `3f4093b1`.
- **Coordinator notes (P3-57/58 merge, 2026-12-10):** two workers in separate persistent worktrees, both cherry-picked clean. No Alembic revision (JSON-file stores; no new storage). DUPLICATION_AUDIT.md regenerated. ARCHITECTURE.md §13.2 gained 4 rows; no §3.4 change (no new route module). Stale skill-count pins fixed (pre-existing at baseline): provenance totals 39 → 42, `PACK_SKILLS` 34 → 37, plus the 3 missing THIRD_PARTY_CREDITS.md per-skill rows (`diagnosing-bugs`, `glossary`, `ponytail`). Merged verification 235 passed / 1 skipped (the single failure was the drift set-equality for the 4 pending §13.2 rows, fixed by the consolidation); routes 771 → 775; tables 105; frontend modules 121 parse + link; skills 42; slop 0 FAIL. Counts unchanged (729 Implemented / 4 Partially / 0 Not implemented). Local only, no push.

### Phase 3 Wave 2 continued — render route + reuse ladder P3-55…P3-56 (2026-12-10, 2 projects)

- **P3-55 — Render-gate server route (Leonxlnx/taste-skill #29, follow-up to P3-53):** closes the recorded open follow-up — `POST /api/artifacts/{id}/render-check` (owner-only, 422 for non-HTML, 503 when no Chromium is available) runs the P3-53 checker server-side (one headless-Chromium session across widths/rounds, snapshot collector ported verbatim from the probe) and returns the per-width/per-rule report + verdict; the latest verdict is stored and surfaced on `GET /artifacts/{id}` only when it matches the current version; the artifact detail shows a "Render check" button with a per-width/per-rule table, and "not converged" is displayed honestly, never as a pass. Verified: 13 unit tests passed (33 with P3-53's file); browser probe PROBE OK (HTML starter via UI passes 30/30; planted artifact reports not-converged with all five rules named). Commit `13dcb582`.
- **P3-56 — Reuse ladder + review/audit/debt (DietrichGebert/ponytail #41, ADAPT P0 + TOOLKIT):** the ladder as a deterministic code-agent run mode + registry skill (modes off/lite/full/ultra; the chosen rung is yielded first as a recorded `reuse_ladder` step; the pre-check only decides rungs 1–2 deterministically and says so honestly when undecided; the ladder never cuts validation/error handling/security/accessibility), `/ponytail-review` / `/ponytail-audit` as run modes reusing the P3-4 machinery (structured findings ranked critical > major > minor, audit adds top-3 actions), and `/ponytail-debt` (read-only `shortcut:` scan + Debt ledger with a Resolve button prefilling the fix task). Verified: 23 new tests passed; browser probe PASS, all 4 checks, 0 page errors (ladder-lite run records rung 2; review renders the structured step; debt ledger lists the planted comment and Resolve prefills the fix task). Commit `f24f1c63`.
- **Coordinator notes (P3-55/56 merge, 2026-12-10):** two workers in separate persistent worktrees, both cherry-picked clean. No Alembic revision (json_store verdicts; existing stores). DUPLICATION_AUDIT.md + SBOM.json regenerated (the P3-55 playwright pin had left the SBOM stale — 30 direct, 148 installed, GPL-family none). ARCHITECTURE.md §13.2 gained 2 rows; no §3.4 change (no new route module). **P3-53 open follow-up CLOSED.** Merged verification 256 passed / 1 skipped (the two failures were the drift set-equality for the 2 pending §13.2 rows and the SBOM staleness, both fixed by the consolidation); routes 769 → 771; tables 105; frontend modules 121 parse + link; skills 41 → 42; slop 0 FAIL. Counts unchanged (729 Implemented / 4 Partially / 0 Not implemented). Local only, no push.

### Phase 3 Wave 2 continued — render gate + failure-mode skills P3-53…P3-54 (2026-12-10, 2 projects)

- **P3-53 — Render checker + finish gate (Leonxlnx/taste-skill #29, ADAPT P0 + TOOLKIT):** the enforcement machinery the 24-rule playbook was missing — a pure render checker (six rules at 1440/1024/820/768/390: empty visuals, broken shaders, contrast drops, misaligned columns, placeholder text, invented data; per-width/per-rule PASS/WARN/FAIL; FAIL gates the finish, WARN doesn't; invented-data without ground truth is recorded as skipped, never guessed) and a finish gate with a hard 3-round cap (after 3 rounds, or a no-progress fixer, or an unfixable FAIL, the verdict is "not-converged", never a silent pass). Verified: 20 unit tests passed (planted violations fire at all 5 widths per rule; clean page 30/30 PASS); browser probe exit 0, "PROBE OK" (UI-generated HTML starter passes 30/30; planted all-six-violations artifact reports "not-converged" naming all six rules; fixing fixer passes on round 2). Commit `8f4be825`.
- **P3-54 — Grill + glossary + diagnosing-bugs + handoff (mattpocock/skills #58, ADAPT P1 + TOOLKIT):** the four failure-mode fixes as Sangam run modes — a grill step (one question per round over 7 design branches, hard cap 10 rounds, producing GLOSSARY.md + ADR notes as versioned project artifacts), a per-project GLOSSARY.md (versioned artifact, editable in the Projects UI, loaded by the agent loop every turn), a diagnosing-bugs run mode (strict phase order reproduce → minimise → hypothesise → instrument → fix → regression-test; fix before red is 409, completion needs a passing regression step), and handoff (structured doc with a resume prompt for a fresh run). Verified: 26 new tests passed; browser probe PASS, 0 page errors, two consecutive green runs (grill → artifacts v1; glossary edited → v2; diagnose with refused non-red advance, then red → fix → regression → complete; handoff resume prompt verified via API). Commit `9b31360c`.
- **Coordinator notes (P3-53/54 merge, 2026-12-10):** two workers in separate persistent worktrees, both cherry-picked clean. No Alembic revision (library + probe code; existing artifact rows). DUPLICATION_AUDIT.md regenerated. ARCHITECTURE.md §3.4 gained the `failure_modes_routes.py` row (the check flagged it missing; header count 77 → 78); §13.2 gained 11 rows. A missed skill-count pin was fixed (P3-22 test asserted 39, index has 41). **Open follow-up recorded:** P3-53's render gate has no server-side route yet (library + probe-proven loop only) — a route belongs in a later batch. Merged verification 277 passed / 1 skipped (the single failure was the drift set-equality for the 11 pending §13.2 rows, fixed by the consolidation); routes 758 → 769; tables 105; frontend modules 121 parse + link; skills 39 → 41; slop 0 FAIL. Counts unchanged (729 Implemented / 4 Partially / 0 Not implemented). Local only, no push.

### Phase 3 Wave 2 continued — spec workflow + Agent Skills P3-51…P3-52 (2026-12-10, 2 projects)

- **P3-51 — Per-project spec workflow (github/spec-kit #14, ADAPT):** the user-facing form of the P3-12 chain rows — named versioned artifacts for the workflow outputs (convergence reports as `Spec: <title> — converge-report`, one artifact per spec, new version per round; bug records as `Bugs/<bug-id> — <title>`; decided ideas as `Ideas/<idea-id> — <title>`), a `/spec` command in workspace chat (slash-menu + send-time intercept, opens the Spec workflow panel with the chat's project selected and title prefilled), and panel wiring with "artifact saved" notes. Verified: 5 new tests passed; neighbours 107 passed, 0 failed; browser probe 16/16 passed (chat → panel prefilled → spec created → convergence Converged → bug verified → idea `go` → API cross-check confirms 7 spec-type artifacts). Commit `9a80b6ea`.
- **P3-52 — Agent Skills spec + document skills (anthropics/skills #57, ADOPT P0 + TOOLKIT):** the audit found Sangam already conformed on most of the spec, so the batch was gap-filling — one native Agent Skills format (`SKILL.md` + frontmatter exactly `name` + `description`, `template-skill` scaffold in Library, standalone conformance verdict), the four document skills ported (docx/pdf/pptx/xlsx, each verified by real-parser round-trip) with `docgen.edit_document()` run-merging find/replace (PDF edit refused with a regenerate-instead message, documented, not faked), and a genuine fix: installed skills are now visible without a server restart (`reload_registry()` on install/update). Verified: 30 new tests passed; neighbours 329 passed; live-server probe all 200s (template/scaffold/conformance/generate/edit; docx + xlsx downloads parse back; scaffold → install → GET 200 with no restart). Commit `7340ad24`.
- **Coordinator notes (P3-51/52 merge, 2026-12-10):** two workers in separate persistent worktrees, both cherry-picked clean. No Alembic revision (artifact store + skills store only). DUPLICATION_AUDIT.md regenerated. ARCHITECTURE.md §13.2 gained 4 skills rows; no §3.4 change (no new route module). Merged verification 178 passed / 1 skipped (the single failure was the drift set-equality for the 4 pending §13.2 rows, fixed by the consolidation); routes 754 → 758; tables 105; frontend modules 121 parse + link; slop 0 FAIL. Counts unchanged (729 Implemented / 4 Partially / 0 Not implemented). Local only, no push.

### Phase 3 Wave 2 continued — deep research + pack project P3-49…P3-50 (2026-12-10, 2 projects)

- **P3-49 — Deep-research pipeline upgrade (assafelovic/gpt-researcher #64, ADOPT):** the audit found P3-8 had already landed all four stages, so this batch was the honest-cost rebuild plus real gaps — it removed the hardcoded list-price table that invented a $ nobody reported and the always-`"mock"` model label: the cost ledger now stores provider-reported cost/tokens verbatim or `cost_usd=None` / `cost_basis="unknown"` ("Tokens counted locally; no price claimed."), the planner stashes the model id that actually planned, and reports render "cost not reported by the provider" (never `$0.00`). Plus a deep-tree total cap (`HARD_MAX_DEEP_NODES = 40` — depth/breadth caps alone still allowed ~248 searches), a measured benchmark proving the filter reduces prompt tokens reaching the report call, and a refreshed probe. Verified: 9 new tests, P3-49 + P3-8: 34 passed; neighbours 308 passed; browser probes all checks passed, 0 page errors (standard run 1,797 tokens, deep-dial run 2,546 tokens, both with per-question findings + cited report). Commit `5e976f61`.
- **P3-50 — "Pack project" repo export (yamadashy/repomix #67, ADOPT):** the P3-1 "Pack for AI" feature, renamed and deepened — strict secret failure (names every offending file, nothing rendered, secret values never echoed; lenient redaction stays the unit-level default), splitting (`max_tokens_per_part`, default 100,000 tokens; each part its own Markdown/XML with a "Part i of N" header; single-part packs keep the exact P3-1 shape), include globs + per-file inclusion levels with reasons, a root `.gitignore` consumed as pack config, and a new "Copy to chat" action (one user message per part carrying the pack; strict 422 creates no chat). Verified: 35 tests passed (19 P3-1 + 16 new); neighbours 77 + 31 passed; browser probe all 5 checks PASS, 0 page errors (preview 2 files · 31 exact tokens, secret refusal naming `files/config.py`, redact retry, copy-to-chat verified in the opened chat and its export). Commit `1445d0a9`.
- **Coordinator notes (P3-49/50 merge, 2026-12-10):** two workers in separate persistent worktrees, both cherry-picked clean. No Alembic revision (pipeline code only; existing stores). DUPLICATION_AUDIT.md regenerated. ARCHITECTURE.md §13.2 gained the pack-to-chat row and the two P3-1 pack rows were renamed "Pack for AI" → "Pack project"; no §3.4 change (no new route module). Merged verification 244 passed / 1 skipped (the single failure was the drift set-equality for the 1 pending §13.2 row, fixed by the consolidation); routes 753 → 754; tables 105; frontend modules 121 parse + link; slop 0 FAIL. Counts unchanged (729 Implemented / 4 Partially / 0 Not implemented). Local only, no push.

### Phase 3 Wave 2 continued — testing checklist + scorers P3-47…P3-48 (2026-12-10, 2 projects)

- **P3-47 — JS testing best-practices checklist (goldbergyoni/javascript-testing-best-practices #51, TOOLKIT):** the guide applied to the frontend suite — a selector audit converted 227 occurrences across 15 distinct selectors in 10 files to stable `data-test-id` hooks (bare-class selectors 387 → 273); a forward-looking anatomy gate (`scripts/check_test_anatomy.py`, wired blocking into `quality.sh`) enforces 3-part test names + AAA structure on new frontend tests, with an allowlist pin of 6 pre-existing violations; and a sample-based mutation-testing pass (`scripts/mutation_sample.py`, 5 modules × 2 mutants, report-only in v1) scored **10/10 caught (100%)**. Verified: 11 new tests passed; touched probes PASS in real Chromium (P3-10, P3-46, P3-28, P3-34, P3-26; workspace tabs 24 PASS, 2 pre-existing SKIP); neighbours 87 passed, 0 failed. The batch also fixed 3 genuine issues the work exposed (a missing More-button hook, a malformed feedback-button attribute, two test gaps found by surviving mutants). Commit `38c24aa5`.
- **P3-48 — Pluggable scorers + artifact reproduce manifest (p-e-w/heretic #78, TOOLKIT note; design reference only, AGPL-3.0, no code copied):** Sangam's eval gates restructured as pluggable output scorers with a single-method interface — refusal-rate, slop-heuristics and baseline-distance drift (an honest Jaccard substitute; KL explicitly not computed without a reference distribution) — co-reported by a registry, with the P3-5 red-team corpus now driven through it (gate pass/fail unchanged, 12/12). Every generated artifact now stores a reproduce manifest (prompt, model, seed, params, source version + deterministic rebuild inputs) and a Reproduce action re-runs the recipe, reporting `match` only on a byte-identical rebuild, otherwise `differs` — model-only recipes report `differs` ("needs a live provider"), never a match. Verified: 30 new tests passed; neighbours 219 passed; browser probe PASS, 0 page errors (chart generated via UI, Reproduce reports "Match — the rebuild is byte-identical to v1."). Commit `672455da`.
- **Coordinator notes (P3-47/48 merge, 2026-12-10):** two workers in separate persistent worktrees, both cherry-picked clean. No Alembic revision (scripts + hooks only; manifests in the existing locked json_store — the DB-native `reproduce` column is a recorded coordinator decision in D-P48-3, not done here). DUPLICATION_AUDIT.md regenerated. ARCHITECTURE.md §13.2 gained the reproduce row; no §3.4 change (no new route module). Merged verification 135 passed / 1 skipped (the single failure was the drift set-equality for the 1 pending §13.2 row, fixed by the consolidation); routes 752 → 753; tables 105; frontend modules 121 parse + link; slop 0 FAIL. Counts unchanged (729 Implemented / 4 Partially / 0 Not implemented). Local only, no push.

### Phase 3 Wave 2 continued — setup presets + tweaks panel P3-45…P3-46 (2026-12-10, 2 projects)

- **P3-45 — Declarative setup presets (ChrisTitusTech/winutil #16, ADAPT narrow):** three built-in presets — Researcher, Coder, Writer — each a declarative JSON listing exactly what it changes (tools, default prompts, agent defaults, settings). Preview shows the real diff against live state before anything changes; Apply is one reversible action with a full prior-value snapshot; Undo restores state exactly (user-edited prompt/agent rows are kept and reported). In-app only — no OS tweaks, no software installs. Verified: 16 new tests passed (preview == apply, apply→undo exact full-state restore, 409 on wrong-preset undo, no provider-key rows); neighbours 68 passed; browser probe ALL 5 CHECKS PASSED, 0 page errors (apply via UI → hub shows "Researcher" → undo restores everything exactly). Commit `3459108c`.
- **P3-46 — Manifest-driven tweaks panel (nexu-io/open-design #5, TOOLKIT):** a collapsible Tweaks panel beside rendered surfaces, driven by a strict-JSON manifest of bounded adjustments — diagram viewer (node spacing, edge curvature, label size, theme accent) and artifact preview (font scale, line width, contrast). Changes apply live, Reset restores exact defaults, Save persists explicitly (never automatic), out-of-range values are clamped, and the underlying diagram/artifact data is never touched. Verified: 26 pytest + 10 node unit tests passed (defaults reproduce the untouched render byte-for-byte); browser probe PASS, 0 page errors, with measured render changes (Mermaid gap 41.7 → 66.7px, label 14 → 21px, stroke colour changed; Reset restores all exactly; Save persists across reload; sources byte-identical after every tweak). Commit `0ebb5114`.
- **Coordinator notes (P3-45/46 merge, 2026-12-10):** two workers in separate persistent worktrees, both cherry-picked clean. No Alembic revision (snapshots in a per-user JSON file store, tweaks in the existing settings store). DUPLICATION_AUDIT.md regenerated. ARCHITECTURE.md §3.4 gained the `setup_presets_routes.py` row (the check flagged it missing; header count 76 → 77); §4.2 `settings_custom_sections` 19 → 20, frontend modules 119 → 121. Merged verification 155 passed / 1 skipped (the two failures were the drift set-equality for the 4 pending §13.2 rows and the IA-count pin, both fixed by the consolidation); routes 748 → 752; tables 105; frontend modules 121 parse + link; slop 0 FAIL. Counts unchanged (729 Implemented / 4 Partially / 0 Not implemented). Local only, no push.

### Phase 3 Wave 2 continued — run verification + slop extensions P3-43…P3-44 (2026-12-10, 2 projects)

- **P3-43 — Post-run verification + self-build rule (Dodaios/Dodaios #59, ADAPT):** runs gain independent verification — after a worker run finishes, a check that reads the diff (never the run's own claims) flags deleted/skipped tests, silenced lint rules and weakened gates, checks GitHub CI where reachable, and attaches a pass/fail verdict to the run before it is reported done (`POST /runs/{run_id}/verify`, 422 when no diff exists — no vacuous verdicts). Plus the self-build rule: when the same user correction recurs twice, exactly one trial helper is proposed (routine / memory note / saved prompt) — nothing is created until Apply, and Undo reverses it idempotently. Verified: 37 new tests passed (deleted-test FAIL naming the test; CI-failure forces FAIL, unreachable CI never blocks; helper never auto-applied); neighbours 230 passed; browser probe PASS, all 4 checks, 0 page errors. Commit `7b929683`.
- **P3-44 — Design-slop extensions + named review passes (pbakaus/impeccable #28, TOOLKIT, follow-through):** the gap audit found most of the specified extensions already built, so only the genuine gaps landed: a tinted-surface contrast pass in the finish gate (322 tinted elements sampled across probed surfaces, 0 failures on the tree), a diagram density advisory above 9 nodes (advisory only — a 12-node clean diagram stays valid), the `--report-unused-ignores` stale-waiver flag name, and `harden` / `clarify` / `onboard` as named, repeatable review passes (new `scripts/review_passes.py`, finish gate ten → thirteen items). `overdrive` (shaders/spring physics) rejected by settled decision, not built. Verified: 28 new tests passed; probe 25 pass lines, 0 failures, 0 page errors; full `verify_responsive.py` exit 0 (31 surface checks). Commit `bc78ef9e`.
- **Coordinator notes (P3-43/44 merge, 2026-12-10):** two workers in separate persistent worktrees, both cherry-picked clean. No Alembic revision (verdicts in `steps_json`, helpers in a JSON file store, P3-44 scripts only). DUPLICATION_AUDIT.md regenerated. ARCHITECTURE.md §3.4 gained the `selfbuild_routes.py` row (the check flagged it missing; header count 74 → 76). Merged verification 282 passed / 1 skipped (the single failure was the drift set-equality for the 5 pending §13.2 rows, fixed by the consolidation); routes 743 → 748; tables 105; frontend modules 119 parse + link; slop 0 FAIL. Counts unchanged (729 Implemented / 4 Partially / 0 Not implemented). Local only, no push.

### Phase 3 Wave 2 continued — motion explainer + replay cache P3-41…P3-42 (2026-12-10, 2 projects)

- **P3-41 — Motion explainer studio (academa-labs/manimgx #74, ADAPT):** Create gains a Motion studio — the agent writes a Manim-style Python scene from a research result or concept, renders it to MP4, and returns the video in chat with storyboard frames for review (render → storyboard → revise loop). Engine verdict, checked before building: manimgx is NOT installable here (needs Python ≥ 3.13; only 3.12.3 exists; no GPU), so Manim CE 0.22.1 is the engine that renders — proven with a real 720p30 h264 MP4 in a scratch venv; `Tex` scenes fail honestly (no `latex` binary), templates are `Text`-only. Scenes pass an AST gate (manim/math/random/numpy only) and render in a separate interpreter via `SANGAM_MOTION_ENGINE_PYTHON`; the manimgx engine raises an honest `EngineUnavailable`. Verified: 28 new tests passed with the real engine (Fourier 7.5 s, h264, 4 storyboard frames with timestamps matching declared `t` ±0.06 s); neighbours green; browser probe PASS, 0 page errors. Commit `fbff7a12`.
- **P3-42 — Verified-action replay cache for browser automation (tester-army/e2e #49, TOOLKIT, pattern adaptation):** the browser-run recorder stores verified action sequences as JSON and replays them with zero model calls — waking the agent only when a step's target no longer matches, healing a stale step via a recorded fallback locator, or failing instead of healing in strict mode (the `--strict-cache` analogue). The replay report says which steps replayed, healed, or woke the agent, and an honesty checker asserts the report before it is returned. Proving flow: the Theme Studio accent flow, recorded once and replayed 5/5 with 0 model calls; renaming the control healed via the a11y fallback (non-strict) and failed with the stale step named (strict). Verified: 35 new tests passed (clean replay with a raising model stub never called; mutants on the verifier, the healer, and the honesty checker all caught); neighbours 135 passed; browser probe PASS, all 4 checks, 0 page errors. Commit `7e9082e3`.
- **Coordinator notes (P3-41/42 merge, 2026-12-10):** two workers in separate persistent worktrees, both cherry-picked clean. No Alembic revision (both batches store state in JSON, not DB rows). DUPLICATION_AUDIT.md regenerated (shared names 20). ARCHITECTURE.md §3.4 gained the `motion_routes.py` row (the check flagged it missing); §4.2 re-pinned (Create 10 sub-views — the row was stale since P3-6 — 119 JS files). Merged verification 210 passed / 6 skipped (the 2 failures were the drift set-equality for the 2 pending §13.2 rows and the stale duplication audit, both fixed by the consolidation; the 5 skipped are P3-41 engine-dependent tests that skip without `SANGAM_MOTION_ENGINE_PYTHON` in the isolated env — the worker verified all 28 with the real engine in its worktree); routes 741 → 743; tables 105; frontend modules 119 parse + link; slop 0 FAIL. Counts unchanged (729 Implemented / 4 Partially / 0 Not implemented). Local only, no push.

### Phase 3 Wave 2 continued — graph enrichers + research depth dial P3-39…P3-40 (2026-12-10, 2 projects)

- **P3-39 — Pluggable graph enrichers (flowsint/flowsint #76, ADAPT, pattern only):** the Knowledge graph gains an "Expand" menu — six typed enrichers keyed by node type (file imports, file dependents, symbol callers, symbol callees, entity relations, entity web sources), each returning only a delta of new nodes/edges, every one citing its source, pure additions that never rewrite or delete existing graph content. Verified: 23 new tests passed (real temp-repo graph; stub-search web nodes citing query+URL); neighbours 84 + 78 passed; browser probe PASS, 0 page errors ("Show imports" added `file:b_helper.py`, "Find callers" added `code:z_late.py#late_caller`). Commit `58672491`.
- **P3-40 — Research depth dial + domain-scoped search + answer widgets (ItzCrazyKns/Vane #82, ADAPT):** research and chat search gain a Speed / Balanced / Deep dial — a segmented control with the mapping shown as hint text (speed: breadth 2, depth 1, 3 results/query, 4 pages, 500 words, summary report; balanced: 4/2/5/10/2000, full report; deep: 6/3/8/20/5000, full report) — plus an optional domain allow-list enforced at fetch time (invalid domains 422 naming the bad entry; out-of-scope URLs are never fetched) and a deterministic local calculation widget rendered inline in answers (6*7=42, 15% of 240=36, no model call). Weather/stock widgets deliberately left: no live data source exists, so any figure would be fabricated. Verified: 42 new tests passed (Speed vs Deep through the real pipeline; the `notexample.com` suffix trap never fetched; 13 invalid-domain shapes 422); neighbours green; browser probe PASS, 0 page errors. Commit `a4514b22`.
- **Coordinator notes (P3-39/40 merge, 2026-12-10):** two workers in separate persistent worktrees, both cherry-picked clean. P3-40 added its `research_jobs.depth_mode` + `research_jobs.domains_json` columns with no Alembic revision; the coordinator added revision `7e8617793f56` (server defaults `'balanced'` / `'[]'` backfill existing rows). DUPLICATION_AUDIT.md regenerated (27 revisions). Merged verification 290 passed / 3 skipped (the 2 failures were the drift set-equality for the 2 pending §13.2 rows and the stale duplication audit, both fixed by the consolidation); routes 739 → 741; tables 105; frontend modules 118 parse + link; slop 0 FAIL. Counts unchanged (729 Implemented / 4 Partially / 0 Not implemented). Local only, no push.

### Phase 3 Wave 2 continued — enforced loop + KB sync P3-37…P3-38 (2026-12-10, 2 projects)

- **P3-37 — ECC enforced-loop mechanisms (affaan-m/ECC #17, ADAPT):** the agent loop gains a fresh-context review stage (a NEW reviewer run that sees only the task + changed files + build output; a `block` verdict keeps the run from ever being marked done), a deterministic quote-backed remember step that writes lessons into the learnings store (opt-in, no model call, no invented lessons), an AgentShield-style pre-flight scan (secrets / destructive paths / permission overreach, reusing Sangam's own scanners), and measured progressive skill disclosure — 3,702 → 1,523 chars on the real 5-skill registry (58.9% saved, ≈544 tokens). Verified: 24 new tests passed (incl. mutants on the verdict, the pre-flight gate, and the extractor); neighbours 302 passed; browser probe PASS, 0 page errors. Commit `2df2208f`.
- **P3-38 — Knowledge Base incremental sync, watched folders (open-webui/open-webui #13, ADAPT, KB sync only):** mirror a local folder into Knowledge — stored path + SHA-256 scan, re-ingest only added/changed files via the existing Chroma pipeline, delete removed files so their content stops being retrievable, per-source sync status (last sync, added/changed/removed/unchanged/skipped, errors), new Knowledge sub-tab "Watched folders" with Sync now + enable/disable. Local folders inside the workspace root only; caps 1000 files / 25 MB per file / 200 MB per sync. Verified: 14 new tests passed (real Chroma; modify-one-file re-ingests exactly that file; unchanged tree is a 0-re-ingest no-op); neighbours 89 passed; browser probe PASS, 0 page errors. Commit `4d775a16`.
- **Coordinator notes (P3-37/38 merge, 2026-12-10):** two workers in separate persistent worktrees, each cherry-picked clean except the drift pin (resolved to the combined 739). P3-38 created its `watched_folders` + `watched_files` tables via `create_all` only; the coordinator added Alembic revision `4eb30d0e4a56`. Tabs-refine/IA pins re-based (knowledge_sections 11 → 12, frontend_js_files 117 → 118); ARCHITECTURE.md §4.2 re-pinned (12 Knowledge tabs, 118 JS files — the module-validation line was stale since P3-15/16 and is now current); DUPLICATION_AUDIT.md regenerated (26 revisions, shared names 19). Merged verification 300 passed / 2 skipped (the 5 failures were the drift set-equality for the 8 pending §13.2 rows, the IA counts pin, the 2 tabs-refine pins, and the stale duplication audit, all fixed by the consolidation); routes 731 → 739; tables 103 → 105; frontend modules 118 parse + link; slop 0 FAIL. Counts unchanged (729 Implemented / 4 Partially / 0 Not implemented). Local only, no push.

### Phase 3 Wave 2 continued — blind compare/cookbook + artifact recipes P3-35…P3-36 (2026-12-10, 2 projects)

- **P3-35 — Blind model comparison + hardware-aware local-model cookbook (odysseus-dev/odysseus #69, ADAPT):** blind compare is now genuinely blind — the server shuffles two models into letter slots and keeps the mapping, so no model/provider identity reaches the response or the DOM (the shipped SG-0712 client-side blind mode leaked real ids in `data-model` attributes and SSE frames — replaced); pick a winner to reveal identities, with the pick stored as a per-account routing preference signal, plus blind synthesis and blind win rates. The Fit page gains a Cookbook section: recommended local models with fit status and one-click Download + Serve & test via Ollama (unreachable Ollama is an honest 503). Verified: 11 new tests passed (incl. mutants on the scrub + name mapping); neighbours 106 passed; browser probe PASS, 4/4 checks, 0 page errors. Commit `5e678f93`.
- **P3-36 — Artifact recipe (provenance) + re-run / vary (Comfy-Org/ComfyUI #79, ADAPT):** every generated image now records its recipe (prompt, model, seed, parameters, source run) as metadata on the media sidecar, shown in the Image-tab gallery detail with Re-run (exact re-execution, new artifact linked to the original) and Vary (edit prompt/seed/parameters, then execute); `sangam.media` v1 export/import round-trips the recipe, and transcript export carries it. No recipe → 409, never invented. Verified: 14 new tests passed (seed asserted equal to 42 through the real save path); neighbours 146 passed; browser probe PASS, 0 page errors. Commit `48f8ead9`.
- **Coordinator notes (P3-35/36 merge, 2026-12-10):** two workers in separate persistent worktrees, both cherry-picked clean by hash. P3-35 created its `blind_preferences` table via `create_all` only; the coordinator added Alembic revision `1e3d4665890e`. FIN-4 pins re-based +17 (P3-36's 17 token-only CSS lines) — this time the insertion sat before two token ranges, so the ranges moved too ((1590,1596)→(1607,1613), (1714,1731)→(1731,1748)); DUPLICATION_AUDIT.md regenerated (25 revisions). Merged verification 216 passed / 2 skipped (the 5 failures were the drift set-equality for the 4 pending §13.2 rows, the stale duplication audit, and the 3 FIN-4 pins, all fixed by the consolidation); routes 727 → 731; tables 102 → 103; frontend modules 117 parse + link; slop 0 FAIL. Counts unchanged (729 Implemented / 4 Partially / 0 Not implemented). Local only, no push.

### Phase 3 Wave 2 continued — agent MCP server + tool selection P3-33…P3-34 (2026-12-10, 2 projects)

- **P3-33 — Expose a Sangam agent as an MCP server (langflow-ai/langflow #26, ADAPT):** any custom agent can now be served as MCP tools — `POST /mcp/agents/{agent_id}` (Streamable HTTP: initialize + `tools/list` + `tools/call`), gated by the agent's own TurnContract so only its allowed tools are ever listed or callable, every call journaled as an `agent-mcp` run, same Sangam auth as the API, per-agent toggle (default off) in the Agents UI with a copyable Claude Desktop-style client config. Verified: 9 new tests passed (incl. out-of-contract call refused with no run and no journal entry); neighbours 58 passed; browser probe PASS, 0 page errors (real MCP round-trip from the probe, journal row confirmed in sqlite). Commit `950b6ae0`.
- **P3-34 — Per-turn tool selection + pinned facts + server-side routing rules (Mintplex-Labs/anything-llm #80, ADAPT):** the agent loop now selects only the relevant tools per turn (local embedding match, cap 5, deterministic, selection + scores recorded on the run step); pinned facts — user-added facts the chat always applies, managed in Knowledge > Pinned facts; routing rules are now actually applied server-side (previously the editor existed but nothing enforced them), first match wins with a visible "why this model" note and fall-through on cooled providers. Measured locally: 39.6% fewer estimated tokens on a real code-agent turn (872 → 527), 78.2% on a synthetic 20-tool turn — the source's "up to 80%" claim was never quoted. Verified: 19 new tests passed; neighbours 184 + 192 passed; browser probe PASS, 0 page errors. Commit `b5eb5281`.
- **Coordinator notes (P3-33/34 merge, 2026-12-10):** two workers in separate persistent worktrees, both cherry-picked clean by hash. P3-33 added a model column (`CustomAgent.mcp_enabled`) with no Alembic revision; the coordinator added revision `f8e251db9b43` — column adds break the mirror too, not just new tables. DUPLICATION_AUDIT.md regenerated (24 revisions). Merged verification 293 passed / 2 skipped (the 2 failures were the alembic chain and the stale duplication audit, both fixed by the consolidation); routes 727 (unchanged — P3-33's route is outside `/api`, P3-34 added none); tables 102; frontend modules 117 parse + link; slop 0 FAIL. Counts unchanged (729 Implemented / 4 Partially / 0 Not implemented). Local only, no push.

### Phase 3 Wave 2 continued — team mailbox/board/monitor + prompt IDE P3-31…P3-32 (2026-12-10, 2 projects)

- **P3-31 — Team mailbox + kanban board + live per-agent monitor (HarnessMD/munder-difflin #21, ADAPT):** teams gain an inter-agent mailbox (inbox/outbox per agent, owner-scoped, run-linked), a kanban board (to do / doing / blocked / done — moves update the underlying task and are refused with a reason when they cannot hold), and a live per-agent monitor (state, tokens, context %, model) with switch-model + restart through the existing team/crew seams. The survey's guardrails slice was verified already built by P3-3 and not rebuilt. Verified: 13 new tests passed; neighbours (P3-3 + P3-13 + P3-16) 131 passed; browser probe PASS, all 5 checks, 0 page errors. Also fixed a latent P3-16 bug the monitor exposed: crew `AgentRun` rows recorded 0 tokens. Commit `526f16ea`.
- **P3-32 — Prompt IDE workbench + LLMOps annotations (langgenius/dify #24, ADAPT):** a prompt workbench (author/version a prompt — old versions stay byte-identical — run it against 2–3 models side by side through the existing compare seam, per-leg tokens/time, saved runs reopenable) plus thumbs-up/down + note annotations on run outputs feeding a filterable rated-trace dataset. Token counts are estimates (≈chars/4), labelled as such — the compare seam reports no provider usage. Verified: 13 new tests passed (incl. a mutant check on the token estimator); neighbours 9 + 27 + 8 passed; browser probe PASS, all 3 checks, 0 page errors. Commit `5e82cbc9`.
- **Coordinator notes (P3-31/32 merge, 2026-12-10):** two workers in separate persistent worktrees, both cherry-picked clean by hash. Neither worker had moved the drift live pin — the coordinator moved it 705 → 727 in consolidation. Two Alembic revisions added (`23dbe707698b` for the P3-31 tables, `3f72993c8d16` for the P3-32 tables); FIN-4 pins re-based +17 (P3-31's 17 token-only CSS lines); DUPLICATION_AUDIT.md regenerated (23 revisions); frontend_js_files pin 116 → 117. Merged verification 233 passed / 1 skipped (the 5 failures were the 2 drift pins, the stale duplication audit, and the 2 FIN-4 pins, all fixed by the consolidation); routes 705 → 727; tables 96 → 102; frontend modules 117 parse + link; slop 0 FAIL. Counts unchanged (729 Implemented / 4 Partially / 0 Not implemented). Local only, no push.

### Phase 3 Wave 2 continued — automation integrations + record-replay noise filters P3-29…P3-30 (2026-12-10, 2 projects)

- **P3-29 — Automation integrations registry (OpenHands/OpenHands #4, ADAPT):** triggered runs now post their results back — per-account Slack / GitHub / webhook-out integrations (secrets Fernet-encrypted, never returned), a bounded 8-key result payload (no message text, no secrets), one attempt row per (integration, run), bounded retries (3, then recorded failed — a failed post never fails the run), and a "Result integrations" section in Automations. Verified: 11 new tests passed; neighbours (P3-29 + P3-3) 113 passed; browser probe PASS, 0 page errors (exactly one `run_finished` post with exactly the 8 documented keys; dead endpoint retried exactly 3 times, run still succeeds). Also fixed a latent P3-3 bug the hook exposed: a failing automation 500'd the fire route (MissingGreenlet on the expired trigger row). Commit `8d9b8e4c`.
- **P3-30 — Record-replay noise filters + Keploy evaluation (keploy/keploy #50, TOOLKIT):** `replay_diff` now takes explicit, named, opt-in-per-call ignore lists (default strict — nothing ignored; presets `REPLAY_NOISE_TIMESTAMPS` / `REPLAY_NOISE_IDS` / `REPLAY_NOISE_COMMON`; auditable echo of what was actually stripped), replacing a hardcoded silent regex that ignored `token`/`csrf` and every `*_id` on every call. Verified: 18 new tests passed; neighbours 48 passed; combined 68 passed, 0 failed. The Keploy eBPF record plane itself was honestly evaluated as NOT runnable in this environment (no binary, no Docker, container denies bpffs mounts) — no run claimed, blocker recorded. Commit `5c203973`.
- **Coordinator notes (P3-29/30 merge, 2026-12-10):** two workers in separate persistent worktrees, both cherry-picked clean by hash. The P3-29 worker created its 2 new tables via `create_all` only; the coordinator added Alembic revision `64b856af8c73`. DUPLICATION_AUDIT.md regenerated (21 revisions, shared names 18). Merged verification 127 passed / 1 skipped (the 2 failures were the expected drift set-equality for the 7 pending §13.2 rows and the stale duplication audit, both fixed by the consolidation); routes 698 → 705; tables 94 → 96; frontend modules 116 parse + link; slop 0 FAIL. Counts unchanged (729 Implemented / 4 Partially / 0 Not implemented). Local only, no push.

### Phase 3 Wave 2 continued — pixel RAG + notebook picker P3-27…P3-28 (2026-12-10, 2 projects)

- **P3-27 — Pixel-native RAG, stage 1 (StarTrail-org/PixelRAG #87, ADAPT):** a "read page as screenshot" tool for the research pipeline — render a URL/PDF page to tiles with the headless browser Sangam already drives and hand the tiles to the configured vision-capable model, gated behind a `pixelRagEnabled` setting (default off, text RAG stays the default); any failure degrades to text RAG, and the caption endpoint fills the P3-25 image-caption slot (`awaiting_vision_model` when no model is configured — never faked). Verified: 31 new tests passed; neighbours 95 + 136 + 64 passed; browser probe PASS, 0 page errors (real Chromium render: 3 tiles, 1280×1926). Honest caveat: no vision model actually read a tile here (the mock provider cannot do vision) — the live tile read needs a configured vision-capable model. Commit `07845ceb`.
- **P3-28 — Notebook source picker + content transformations + provider auto-assign defaults (lfnovo/open-notebook #31, ADAPT):** chat gains a Sources picker — per-source include/exclude for the current notebook, enforced before retrieval and before the extracted-text fallback; notebooks gain a built-in transform library (Summarise, Extract timeline, FAQ, Key claims) with one-click run saving a note; provider settings gain Auto-assign (test the key, then assign language/embedding role defaults on success only). Podcast generation was deliberately NOT built (gated on TTS, SG-0676 blocked). Verified: 12 new tests passed; neighbours 73 passed; browser probe PASS, 0 page errors (excluding source B leaves only alpha.txt cited; one-click Summarise saves a 269-char note). Commit `5b8ed077`.
- **Coordinator notes (P3-27/28 merge, 2026-12-10):** two workers in separate persistent worktrees, cherry-picked by hash (P3-27 clean; P3-28 conflicted only on the drift pin → combined 698). The P3-28 worker created its `provider_role_defaults` table via `create_all` only; the coordinator added Alembic revision `249ad16e97c4`. A genuine SLOP-04 violation P3-28 introduced (hardcoded `gap:8px` inline style) was tokenised on the merged tree (`var(--space-4)`); the P3-27 caption §13.2 row's path prefix was corrected (`/api/image/caption`); DUPLICATION_AUDIT.md regenerated (20 revisions). Merged verification 94 passed / 1 skipped (the single failure was the expected drift set-equality for the 7 pending §13.2 rows, fixed by the consolidation); routes 691 → 698; tables 93 → 94; frontend modules 116 parse + link; slop 0 FAIL. Counts unchanged (729 Implemented / 4 Partially / 0 Not implemented). Local only, no push.

### Phase 3 Wave 2 continued — multimodal RAG + quota-aware routing P3-25…P3-26 (2026-12-10, 2 projects)

- **P3-25 — Multimodal RAG (HKUDS/RAG-Anything #88, ADAPT):** Knowledge ingestion now records structure, not just chunks — `belongs_to` chains (document → section → element) tag every chunk, tables get a deterministic structured interpretation (headers, min/max/mean, trend sentences), equations keep their LaTeX as first-class nodes, and images get a node with an honest `caption_status: "awaiting_vision_model"` (never faked); retrieval ranks by content-type relevance ("show me the chart" ranks the visual element first) and returns elements with their section context. Verified: 23 new tests passed; neighbours 263 + 86 passed; browser probe PASS, 0 page errors. Commit `1d17ad9a`.
- **P3-26 — Quota-aware provider routing (OmniRoute #12, ADAPT):** the router now has a resilience layer — per-provider health + quota state with cooldowns, an ordered fallback chain (user combos first, then same-model cross-provider matches, cap 4) with automatic retry-on-429/5xx, the original error preserved when all providers fail, and a usage ledger (tokens + cost per provider/model, fallback count) in Settings → Usage; the chat shows "Switched to … — … it hit its rate limit." when a fallback fires. Token compression was explicitly NOT adopted (unverified claim). Verified: 19 new tests passed; neighbours 227 passed; browser probe 4/4 PASS, 0 page errors. Commit `4f4339b2`.
- **Coordinator notes (P3-25/26 merge, 2026-12-10):** two workers in separate persistent worktrees, cherry-picked by hash (P3-25 clean; P3-26 conflicted only on the drift pin → combined 691). No FIN-4 re-base needed (the P3-26 style.css change is a 1-line modification). Merged verification 93 passed / 1 skipped (the single failure was the expected drift set-equality for the 3 pending §13.2 rows, fixed by the consolidation); routes 688 → 691; frontend modules 116 parse + link; slop 0 FAIL. Counts unchanged (729 Implemented / 4 Partially / 0 Not implemented). Local only, no push.

### Phase 3 Wave 2 continued — isometric figures + image overlays P3-23…P3-24 (2026-12-10, 2 projects)

- **P3-23 — SVG isometric explainer figures (wheresyryan22/anatomy #89, ADAPT):** an "explain as a figure" mode in chat/research — the agent invents a physical object whose working *is* the concept and emits a self-contained interactive isometric SVG (four-tone shading, back-to-front paint order, framed card with title, hint and live readout, pointer/keyboard interaction) in Sangam tokens, with a geometric self-audit (no part intersections, readout matches the model) enforced by a save-time gate; ships with a built-in pin-tumbler lock figure (a cache key as a lock) and a `/figure` composer scaffold. WebGL/3D modes were rejected by settled decision. Verified: 41 new tests passed; neighbours 114 passed; browser probe 8/8 PASS, 0 page errors (keyboard solves the lock 4/4 TURNS HIT, pointer drag moves pins, theme re-tints). Commit `1fd72f3c`.
- **P3-24 — Annotated SVG overlays on images (sketchvlm #85, ADAPT):** the image viewer gains a non-destructive annotation layer — the agent (or a reviewer) adds labelled arrows, outlines and markers over an image, grounded in a coordinate grid shown to the model, with a toggle, per-stroke labels, a review mode, stepwise one-stroke-per-turn sessions, and standalone annotated-SVG re-render; source pixels are never modified. The source has no licence, so the mechanism was reimplemented from first principles with nothing copied. Verified: 22 new tests passed; neighbours 228 passed; browser probe 5/5 PASS, 0 page errors. Honest gap: no provider call yet uses the gridded image as vision input. Commit `ec58c73e`.
- **Coordinator notes (P3-23/24 merge, 2026-12-10):** two workers in separate persistent worktrees, cherry-picked by hash (P3-23 clean; P3-24 conflicted only on the drift pin → combined 688). FIN-4 pins were re-based (+21 after old line 1097, +175 after old line 2178, every waived literal verified at its new line), the frontend_js_files pin 115 → 116 (P3-24 overlays.js), and DUPLICATION_AUDIT.md regenerated (70 modules). Merged verification 114 passed / 1 skipped (the single failure was the expected drift set-equality for the 11 pending §13.2 rows, fixed by the consolidation); routes 677 → 688; frontend modules 116 parse + link; slop 0 FAIL. Counts unchanged (729 Implemented / 4 Partially / 0 Not implemented). Local only, no push.

### Phase 3 Wave 2 continued — pi layering + scientific skill pack P3-21…P3-22 (2026-12-10, 2 projects)

- **P3-21 — pi agent-harness layering (earendil-works/pi #10, ADAPT):** the agent loop is now split into explicit seams behind the existing API — a provider adapter (unified LLM API), a loop core (per-turn contract: offered tools = allowed ∩ registered), and a tool registry — with no behaviour or public-API change; plus a durable task queue (`/api/durable-tasks/*`: enqueue/claim/complete/fail/cancel/retry, startup reconcile of stale claims, document section checkpoints in the same row) and a shareable package model (skills + templates + themes, name + strict semver). Verified: 38 new tests passed; neighbours 208 + 151 + 147 passed; browser probe PASS, 0 page errors. New Alembic revision `96c79842448d` (`durable_tasks` table). Commit `a372c118`.
- **P3-22 — Scientific skill pack (K-Dense-AI/scientific-agent-skills #7, ADAPT):** `science-essentials` grows 5 → 15 skills (statistical analysis, network analysis, publication figures, large-scale processing, EDA, hypothesis generation, scientific brainstorming, evidence-traceable writing, citation management, document processing), each carrying its own validation checklist the agent loop must run before declaring the step done; the research pipeline now gates report saving on the evidence-traceable-writing checklist (failed gate → 422, report not saved), with checklist read/validate endpoints (`GET /api/skills/{name}/checklist`, `POST /api/skills/{name}/checklist/validate`) and a repo-wide skill-checks runner + CI step. All skill text is original Sangam wording; the other 167 domain skills were not imported. Verified: 20 new tests passed; neighbours 100 + 172 passed; routing benchmark 53/53. Commit `8fd38ac2`.
- **Coordinator notes (P3-21/22 merge, 2026-12-10):** two workers in separate persistent worktrees, cherry-picked by hash (P3-21 clean; P3-22 conflicted only on the drift pin → combined 677). The P3-21 worker created its `durable_tasks` table via `create_all` only; the coordinator added Alembic revision `96c79842448d`. The auto-merged skill index was stale and was regenerated (39 skills, 7 packages); the P3-21 bundled-packs pin was re-based to the P3-22 pack.yaml and DUPLICATION_AUDIT.md regenerated (19 revisions). Merged verification 109 passed / 1 skipped (the single failure was the expected drift set-equality for the 8 pending §13.2 rows, fixed by the consolidation); routes 669 → 677; tables 92 → 93; frontend modules 114 parse + link; slop 0 FAIL. Counts unchanged (729 Implemented / 4 Partially / 0 Not implemented). Local only, no push.

### Phase 3 Wave 2 continued — Model advisor + writing polish P3-19…P3-20 (2026-12-10, 2 projects)

- **P3-19 — Model advisor (llmfit #32, ADAPT):** the existing Model Fit advisor now scores the configured providers' models against this machine — GPU inventory (nvidia-smi, rocm-smi, lspci fallback, Apple Silicon unified VRAM), four-dimension fit/speed/quality/context scoring for local Ollama models with a measured-benchmark override, cloud models marked remote with no invented score, plus a scriptable recommend-JSON (`GET /api/models/recommend`) and a provider-scoring endpoint (`GET /api/models/advisor/providers`). Advisory only — routing is unchanged. Honest hardware on this machine: 4 CPUs, 8.39 GB RAM, no GPU, Ollama unreachable, so scores rest on catalogue maths + stored benchmarks, never invented measurements. Verified: 19 new tests passed; neighbours 76 + 64 passed; browser probe PASS, 0 page errors. Commit `c4a71426`.
- **P3-20 — Writing polish (harper #48, ADAPT):** the Writing Studio gains a fifth panel — an opt-in offline grammar check that returns suggestions with spans and replacements (fix vs review), with per-suggestion Accept/Reject, Accept-all-fixes, and span-verified application that skips mismatches with a reason instead of applying blind. The diagnostics + code-action shape is adapted from Harper over a first-principles local rule engine; no Harper code, WASM blob, or language server is vendored or called. Verified: 15 new tests passed; neighbours 177 passed; browser probe 4/4 PASS, 0 page errors. Commit `2c6f84f6`.
- **Coordinator notes (P3-19/20 merge, 2026-12-10):** two workers in separate persistent worktrees, cherry-picked by hash (P3-19 clean; P3-20 conflicted only on the drift pin → combined 669; coordinator fix `eaabdd89` restored the dropped P3-19 drift comment and removed a stale 667 pin assert). Merged verification 85 passed / 1 skipped (the single failure was the expected drift set-equality for the 4 pending §13.2 rows, fixed by the consolidation); routes 665 → 669; frontend modules 114 parse + link; slop 0 FAIL. Counts unchanged (729 Implemented / 4 Partially / 0 Not implemented). Local only, no push.

### Phase 3 Wave 2 continued — Browser judge + structural notes P3-17…P3-18 (2026-12-10, 2 projects)

- **P3-17 — Browser post-run judge + secret redaction + ultrafast mode (browser-use #27, ADAPT):** every browser run is judged after it finishes (success / failure reason / prompt-injection-detected / bot-block-detected / gotchas, stored with the run and shown on the Security page); secrets typed during a run appear only as `<secret:name>` in traces, audit rows and UI; and `click`/`type`/`submit` can address elements by accessibility role+name. Honest limit: no live-model verification was possible here (the mock provider never returns a JSON verdict) — the model-verdict path is proven by unit tests with an injected completer only.
- **P3-18 — Structural retrieval + link-preserving note ops + guarded writes (iwe #33, ADAPT):** RAG retrieval can expand a hit with its parents, children and backlinks (labelled structural, bounded); renaming a note or extracting a section previews the plan first and updates all references; agent edits to notes carry a declared touch budget that aborts the edit on mismatch with nothing written.
- **Coordinator notes (P3-17/18 merge, 2026-12-10):** two workers in separate worktrees, cherry-picked by hash, no conflicts. Merged verification 143 passed / 1 skipped (the single failure was the expected drift set-equality for the 1 pending §13.2 row, fixed by the consolidation); routes 664 → 665; frontend modules 114 parse + link; slop 0 FAIL. Counts unchanged (729 Implemented / 4 Partially / 0 Not implemented). Local only, no push.

- **P3-1 — "Pack for AI" export (repomix #67, ADOPT):** export a project's linked files, documents, notes and webpages as a single AI-friendly Markdown or XML file, with per-file token counts (cl100k_base), gitignore-style ignore rules and secret scrubbing (credential files excluded and named, keys/tokens redacted, whole PEM blocks redacted). Preview totals before exporting; download or copy to clipboard. Work › Projects. Verified: 19 new tests passed; 43 affected export/import tests passed; browser probe 16/16 PASS with a real packed file inspected. Commit `4c3cf1eb`.
- **P3-2 — Memory upgrade (mem0 #35 + Hindsight #45 + MemPalace #3 + Graphify #15, ADAPT):** ADD-only memory log (corrections append new records, old rows never rewritten, supersession demotes in retrieval); deterministic entity linking at write time; standing answers (mental models) maintained in the background and readable as a plain DB read at boot; background observation consolidation (evidence quotes + proof counts, refined not overwritten); Memory Defense scan on the new retain path; a reproducible recall benchmark harness (`scripts/recall_benchmark.py`, fixture + live modes — v2 fixture: fused recall@3 12/12, MRR 0.958; live `recall()`: recall@3 12/12, MRR 0.917; vector-only baseline MRR 0.493); graph edge provenance tags (`extracted`/`inferred`) and weakest-hop path queries. New Alembic revision `b7c8d9e0f1a2`. Verified: 23 new tests passed; 167 affected memory/RAG tests passed (1 alembic failure was P3-3's then-unrevised tables, closed by P3-3's revision). Commits `b12f6521` + `d1ea6f25`.
- **P3-3 — Run guardrails + resumable runs + triggers (#81/#21/#40/#44/#63, ADAPT):** runs now checkpoint progress/steps/outputs and reconcile to `interrupted` on startup after a reload, with Resume (re-issued as a new linked run) and Cancel in the Runs tab; per-agent/project/global token and spend budgets with hard stops; a loop/spend circuit breaker and a three-tier shell guard (block / ask / allow) in the agent loop; cron/webhook/API triggers with concurrency + catch-up policies, off by default and listed in Automations; a durable permission inbox ("Needs you") and a tool-call journal for exactly-once execution. Alembic revision `d62db729d582` mirrors the four new tables (`run_budgets`, `run_triggers`, `tool_call_journal`, `run_resume_links`). Verified: 102 new tests passed (101 + 1 coordinator regression test); affected run/agent suites 105 passed on the disentangled tree; frontend 112/112 parse + link. Browser probe PASS, all 4 checks (`tests/e2e/probe_p3_3_guardrails.py`, exit 0): SIGKILL mid-run → `interrupted` with checkpointed steps kept + Resume as a new linked run; trigger Fire-now records `last_fired_at` and runs; `shutdown -h now` blocked before execution with the block visible in the UI; "Needs you" inbox renders and a Deny is recorded. No page errors. Commits `bf8a777e` + `c7f9d1b5`.
- **P3-4 — Agent-run lifecycle (superpowers #56 ADOPT, ponytail #41 ADAPT):** agent runs gain an opt-in guided lifecycle (clarify, design, plan, build, test, review, finish) with per-stage outputs recorded on the run and shown in Runs history; the code agent now works reuse-first (check existing code, libraries and dependencies before writing new code); review and audit run modes; and a per-run cost/reuse band (cost, tokens, agent time, reuse rate, test status) on run details. Plain chat and agent turns are unchanged. Verified: 17 new tests passed; affected suites 216 passed on the P3-4-only worktree; browser probe PASS (real lifecycle run in the UI: 14 stage lines, 57 rendered steps, band renders, no page errors). Commits `62dd4930` + `8977fcd7`.
- **Coordinator notes (Wave 1 disentangle, 2026-12-09):** P3-3 and P3-4 were built in parallel with interleaved edits in 5 shared backend files + `runs.js`; the coordinator disentangled them with a filtered P3-4 patch (`/tmp/p34_mine.patch` + a frontend patch for `runs.js`/`runlog.js`/`code-agent.js`/`agent_runtime/__init__.py`) and committed P3-4 first, then P3-3, verifying each tree separately. One genuine P3-3 bug found in the disentangle: `check_budget` did `(await db.execute(...)).scalars().first()`, which a bare AsyncMock db cannot satisfy — it broke the pre-existing `test_code_agent_stream_discloses_recipient_first` (SG-0139). Fixed with a `_guardrail_rows` helper that tolerates async `scalars()`/`all()` and fails open (no row = no constraint) with a warning log; pinned by a new regression test. Counts unchanged (729 Implemented / 4 Partially / 0 Not implemented). Local only, no push.
- Credits: THIRD_PARTY_NOTICES.md §5 + ADAPTED_CODE_REGISTER.md rows A22–A33 (repomix, mem0, Hindsight, MemPalace, Graphify, LibreChat, munder-difflin, gstack, paperclip, invisible_dots, superpowers, ponytail); no names/branding in Sangam. Living ledger: `~/workspace/sangam-phase3/LEDGER.md`.

### Self-review polish round, Phase B (2026-12-09) — 57 findings, all 5 P0 + all 33 P1 fixed

- Base `c485ab73` (v1.0.0). Phase A reviewed every surface in a real browser (57 findings R-01…R-57: 5 P0, 33 P1, 19 P2); Phase B fixed all 5 P0s, all 33 P1s (31 fully; R-36 left by decision, R-08/R-22 partial — see below), and 17 of 19 P2s (R-47 decided no-change, R-50 not-a-bug). Counts unchanged (729 Implemented / 4 Partially / 0 Not implemented). Local only, no push.
- Headline fixes: one base `.btn` + input rule clears 19 white native buttons and the white inputs (R-01/R-06/R-07/R-30); stacked `.field-stack` forms everywhere (R-03/R-05/R-01b/R-37b); one research form kept, the inline duplicate deleted (R-04); Library palette sections gain the tab strip (R-13); pipeline create form above the jobs list (R-20); one-router tab model — every feature entry through `openToolTab` (R-23); fade + thin-scrollbar scroll cues (R-22/R-26/R-41); Usage blank page fixed at its root cause (flag-off host left hidden) with an in-place enable button, probed with real usage data (R-02); one model label only (R-24); Features rows are switch toggles (R-31); Runs home is one compact cross-link row (R-12); Overview bottom fill settled by 3 throwaway variants, variant B kept — one combined empty state + Explore Sangam row (R-27/R-27b); New chat in the open mobile drawer (R-44); mobile composer controls are one scrollable row (R-45).
- Genuine bugs found while fixing: `renderVoiceSettings` referenced two bare identifiers (`voiceId`, `voiceAutoSpeak`) and threw on every render — the Voice subsection could never render (R-38/R-38b root cause, pre-existing on base); GET `/api/about` returned an empty changelog whenever CHANGELOG.md was missing from the server tree — it now reports `changelog_available` and the About page says so (R-56; the review harness also copies CHANGELOG.md into its snapshot now).
- Resolved as not-a-bug, with a probe: R-50 (Overview tab "missing" after the eight-tab palette sequence) — the tab survives in the DOM and re-activates; at the review's strip width it had simply scrolled out of view. R-36 (duplicated H1/H2 titles) stays: the in-page H2 is the pinned accessible page title (9 test sites pin it); only the duplicated description lines were deleted.
- Left / partial, with reasons: R-36 (P1) — the in-page H2 stays (pinned accessible page title, 9 test sites); only the duplicated description lines were deleted. R-08 partial — the JSON-editor fade was not added (a fade on an editable field would hide typed text; the scrollbar already signals more content). R-22 partial — tab-strip ‹ › buttons not built (D-POL-7: fade mask + thin scrollbar only). R-47 (P2) — decided no-change (D-TAB-13: Agents › Runs is a labelled filtered view, not a duplicate). R-50 (P2) — not-a-bug, proven by probe (see above). R-12b — verified already aligned (`align-items:end` on the filter row), no change needed.
- Verification: workspace-tabs `main()` **406 PASS** (was 404; + R-50 probe + Usage probe), app smoke **155 PASS**, responsive **31 PASS**, polish + finish-gate pytest **39 passed**, design-slop **0 FAIL / 1 WARN** (pre-existing SLOP-07), real-Chromium before/after 55 shots (`*-polish-*.png`), 0 page errors, 0 horizontal overflow. Smoke flake note: the pristine base fails the smoke at the same assertion ("Reviewed source notes · done · 2 sources", 126 PASS) — pre-existing environment flake, not a polish regression. New pins in `tests/test_polish_round.py` (33 tests) fail on the base worktree without the batch; the R-50 + Usage probes live in `tests/e2e/verify_workspace_tabs.py`.
- Credits: THIRD_PARTY_NOTICES.md §5 + ADAPTED_CODE_REGISTER.md rows A7/A8/A16/A19 extended; NEW A20 (anthropics/skills frontend-design) + A21 (mattpocock/skills prototype); no A22. REFERENCE_INVENTORY.json updated (4 entries reviewed 2026-12-09, anthropics-skills added).

### Phase 2D batch FIN-9, final pass (2026-12-08) — Docs (all 106 files: re-pinned to the finished product)

- Inventory re-verified: `git ls-files "*.md"` = **106**, identical file set to Pass 1. Final disposition table (106 rows) in `~/workspace/sangam-final/logs/fin9/disposition-final.md`: FROZEN untouched 28, UPDATE done 11, UPDATE-done-by-FIN-1/2/3-verified 3, VERIFY passed 59, VERIFY + dated note 3, VERIFY + regen fix 1, VERIFY + fix 1.
- Counts re-pinned from the actual tree: **245 test files** (240 + `test_saved_themes.py`, `test_fin4_hardcoded_values.py`, `test_fin5_error_wording.py`, `test_fin5_search_ranking.py`, `test_lint_tests_zero.py`), **112 frontend JS modules** parse + link, 24 tabs, Settings 12 × 19, Knowledge 11 sections, 589 endpoint rows, 59 route modules, 82 tables, 14 Alembic revisions. ARCHITECTURE §4.3/§4.5/§12, DESIGN.md, README theme paragraph, OPERATOR_RUNBOOK (§0 v1.0.0 row + new §8 theme troubleshooting), TEST_EVIDENCE (§1 FIN-2…FIN-7 evidence) updated; ADAPTED_CODE_REGISTER A8 29 → 30 surfaces; DUPLICATION_AUDIT regenerated 15 → 16 shared names (FIN-2's `saved_themes.js`); EXPORT_DOWNLOAD_SURFACES M-P41 note; UI_USABILITY_AUDIT FIN-5/6 dated addendum; design-taste 1.1.0 → 1.2.0 + review-checklist 1.2.0 → 1.3.0 (eight-item gate) with the gate-test pin moved in lockstep.
- Two planned customisations did **not** land in Phase 2D and are recorded as carried open items, not silently dropped: the Roomy density step (plan D-FIN-6 — no `roomy` string exists in the tree) and the line-height choice (D-FIN-2-7). Found while re-pinning: the density setting is stored and applied as `body[data-density]` but no stylesheet rule reads the attribute, so comfortable/compact change no spacing today — recorded honestly in ARCHITECTURE/DESIGN.md/OPERATOR_RUNBOOK §8; adding the rules is later product work.
- Verified: `count_docs_numbers.py --check-arch` exit 0 (before + after); design-slop 0 FAIL / 1 WARN (pre-existing SLOP-07); Pass-1 docs set **168 passed / 1 skipped** (was 167/1; +1 is FIN-2's new gate test). Expanded 12-file run 233 passed / 1 skipped / **4 failed** — all four are `test_fin4_hardcoded_values.py` line pins, proven pre-existing on pristine `b5ec4f11` (FIN-2's Studio CSS + FIN-3's swatch rules shifted the pinned lines and added 6 hex literals; recomputed pins recorded in RESUME.md + the disposition table for the owning batch). Counts unchanged (729 Implemented / 4 Partially / 0 Not implemented). No push attempted.
### Phase 2D batch FIN-3 (2026-12-08) — Accent freedom (free picker + swatches + accent in saved themes)

- Settings › Appearance gains a dedicated **Accent section**: a free colour picker plus a hex/rgb text input for the accent, with Amber, Blue and Teal as one-click swatches — no new setting, the picker writes the `--accent` token, so FIN-1's auto-derivation (`--accent-soft`, `--on-accent`) and WCAG AA guard apply unchanged, and the section shows the derived values with their measured contrast ratio live. The `--accent` row leaves the token list (40 text inputs / 31 colour pickers now; the token set stays 41). A swatch selects the preset and clears only the custom accent override, so the preset's per-theme light/dark shades apply; a user's explicit `--accent-soft` survives a swatch click. Writing an unchanged token map no longer dispatches or re-renders (previously, moving focus from the accent field into a token field re-fired the accent handler and rebuilt the field mid-fill).
- Saved themes now capture the accent too: an optional `accent` field (the preset name active at save time) travels through create, apply, duplicate, export and import. Existing saved themes without the field keep working — applying one leaves the current preset untouched, never resets it, no migration, no data loss. A custom accent is already captured via `tokens['--accent']` and wins over the preset, as before. An invalid `accent` value is refused with a named error.
- Verified: isolated runner **219 passed**; design-slop 0 FAIL / 1 WARN (pre-existing SLOP-07); finish gate 8 items green; all 112 frontend modules parse + link; browser check `verify_theme_tokens` **20 PASS**; real-Chromium probe (20 rows, 56 screenshots, 0 page errors) across a 10-colour sweep — worst derived pair **5.19:1**, extremes pure yellow 19.56:1, pure cyan 16.75:1, near-white 20.82:1, near-black 20.87:1. High-contrast mode still ignores the accent presets (`#8bdcff`); a legacy saved theme applies with its preset intact. Counts unchanged (729 Implemented / 4 Partially / 0 Not implemented). No push attempted.
### Phase 2D batch FIN-6 (2026-12-08) — Fix sweep II (smoke Tune + run_browser refs + chat-history-ordering call)

- Test-only batch, `tests/e2e/verify_app_smoke.py` only, no product code touched: the full app smoke is green end to end — **154 PASS, exit 0**, twice in a row (runs 8 and 9b; run 9's first attempt was killed at 114 PASS by a runtime restart, not a test failure). Seven fixes, each found and proven by a failing run: Tune preset-status assertions scoped to `.tune-presets` (two legitimate `role="status"` live regions — REF-4 divergence note + preset-save confirmation); the three `run_browser` picker refs repaired by driving the same exported setters the Settings › Privacy & Data checkboxes call, with the checkbox wiring proven once through the real UI; the split-pane Alpha send-body assertion corrected to temperature 0.7 (REF-4 M-P33 reset semantics); the Settings-search catalog hold now continues ALL held requests (an orphaned fetch could leave Provider API keys on "Loading…" forever); the mobile block's first-run-wizard steps guarded on the wizard's presence (REF-3 removes it once a provider is ready); the two stale "My documents" grid clicks re-routed (second editor via Work › Artifacts → "Open in Documents"; copy editor re-opened by re-mounting its Documents view for the artifact) — REF-9 D-REF-17 removed that grid and these blocks were never reached after REF-9 because Tune blocked the smoke.
- Chat-history ordering closed as already fixed (REF-15 `f211a9e1`): standalone 9/9 and workspace-tabs `main()` **349 PASS, exit 0** on the 2D base. Focused `--continue-retry-only` 5/5. Gate tests **27 passed, 1 skipped**. One line-3827 model-tool-switch failure (run 5) never reproduced in five runs reaching the point — recorded as an unreproduced intermittent with the diagnostic evidence, no speculative fix. Deliberately left: the duplicate providers fetch per Settings render (minor inefficiency), the latent `loadSettings()` no-emit staleness note, Phase 2B leftovers, 4 partials stay. Counts unchanged (729 Implemented / 4 Partially / 0 Not implemented). **FIN-6 unblocks FIN-10's smoke evidence.** No push attempted.
### Phase 2D batch FIN-5 (2026-12-08) — Fix sweep I

- All 9 scoped fix-sweep items landed, plus OQ-4 and the FIN-4-flagged Flowchart-template bug (D-FIN-5-J): template click now previews/confirms (`Create from template "X"?` with type, title and the first ~400 chars of real content); chat export is one palette entry with a Markdown/JSON format-choice dialog matching the share dialog; the Filters button is disabled on a zero-chat account with an honest empty state in the dialog; the model picker shows the display name only (slug `mock/smoke-test` gone from the option line, search-by-slug kept); the inbox gains a "View briefing deliveries" cross-link to Agents › Automations; error wording is unified on "Could not …" (9 stragglers converted, pinned by a grep test); the notifications bell badge hides at 0 (root cause: `.notif-badge`'s `display:flex` beat `[hidden]`); search has one ranking — label match quality (exact > starts-with > contains > content-only) — in `/knowledge/search` and the palette merged list, scope labels kept; OQ-4 settled KEEP ("Studio" stays). The shipped Flowchart template (and all 13 catalogue templates) now renders its live SVG preview: `renderMermaidSvg` allows exactly `%%{init …}%%` directives (Mermaid itself denies directive overrides of `securityLevel`/`startOnLoad`/`maxTextSize`, verified in the vendored build, and the DOMPurify output pass stays; frontmatter and non-init directives still rejected) and fills the `__ACCENT__`/`__FONT__` brand slots with the guide defaults in the render copy only, so brand application is unchanged.
- Verified: affected pytest 12 files **95 passed / 1 skipped** (new tests proven non-vacuous on stashed baseline); 5 new browser checks PASS plus 8 neighbour checks PASS (1 SKIP, pinned-CDN fixture); real-Chromium before/after screenshots — after 60 shots, before 54 shots + 6 skipped (no cross-link on baseline), 0 page errors, 1280/768/390 × dark/light; design-slop 0 FAIL / 1 WARN (pre-existing SLOP-07), modules 111 PARSE + LINK, counts exit 0. Deliberately left: M-P56 hero clip stays carried (verified not-a-bug); the Flowchart's edge labels render as white-on-black chips — pre-existing (DOMPurify strips the SVG `<style>` block, Mermaid's edge-label fill is class-based), not caused by this fix, sanitizer allow-list change left for a later batch. Counts unchanged (729 Implemented / 4 Partially / 0 Not implemented). No push attempted.
### Phase 2D batch FIN-7 (2026-12-08) — Lint: ruff tests/ to zero

- `ruff check tests/` driven **498 → 0** ("All checks passed!", no warnings): F401+I001 4, SIM117 44 (custom nested-`with` merger), PLW0108 41, ARG002 179 (patch mocks renamed, pure-value fixture params removed, 33 `noqa`s for side-effect fixtures and keyword-bound fake params — each grounded in a backend call-site scan), ARG005 150 (all renames), B023 38 (default-arg binding — closes the OPT-9 "can be a live bug" leftover), PLR0917 21 (19 made keyword-only after proving callers pass those params by keyword; 2 `noqa`s for SQLAlchemy listeners), PLW2901 8 (loop-target rename), TRY002 3 (`Exception` → `RuntimeError`), PTH207 1 (`glob.glob` → `Path.glob`), B904 1 (`from exc`), PLW0603 1 (`noqa`), PLR0912 6 + PLR0911 1 (`noqa`s on e2e dispatch scripts). No rules weakened, no blanket ignores, no new per-file-ignores; two invalid `# noqa: unreachable` directives fixed.
- The zero is pinned: `scripts/quality.sh` gains a `ruff check tests/` step, and a new gate test `tests/test_lint_tests_zero.py` asserts it (with a non-vacuity check that ruff still flags a real violation). Verified both ways — clean tree passes, an injected violation fails the gate.
- Backend stays **2,894 → 2,894** (scoped follow-up only): the in-scope files (FIN-1's `schema_migration.py`, FIN-8's `feature_flags.py`) hold 19 errors with 0 safely auto-fixable, so nothing was hand-edited there. Verified via the isolated runner: chunk 1 **185 passed / 106 skipped / 0 failed**; chunk 2 (after fixing a B023-fixer bug in 2 `test_models.py` lambdas — binding placed before `*args` so the FakeClient `url` positional bound to it — now keyword-only after `*args`) **46 + 88 + 282 + 91 passed / 0 failed** across the re-run, 2b, 2c and remainder splits. Counts unchanged (729 Implemented / 4 Partially / 0 Not implemented). No push attempted.
### Phase 2D batch FIN-9, Pass 1 (2026-12-08) — Docs (all 106 files: inventory + FIN-2/FIN-3-independent updates)

- Inventory re-verified: `git ls-files "*.md"` = **106** (root 8, docs/ 8 + audit 2 + connectors 1 + extensions 1, planning 19, integration-program 19, mainfiles/backend 42, mainfiles/config 5, tests/e2e 1). Disposition table (106 rows) in `~/workspace/sangam-final/logs/fin9/disposition-pass1.md`: VERIFY-family 64, FROZEN untouched 28, UPDATE-family 14.
- README version story corrected ("stabilisation under way" was stale — 2B/2C complete, 2D is the final pass) + theme customisation paragraph (4 modes, 3 fixed accents, 41 tokens, derivation + AA guard; Studio/free picker named as FIN-2/FIN-3 pending, not claimed). DESIGN.md token section rewritten from the FIN-1 41-token set + derivation/guard; "29 surfaces" → 30; font scale 9–24px → 9–32px. ARCHITECTURE.md §4.3 13 → 41 tokens, §4.5 rewritten from `style.css` (old values/accent/font-size claims predated batch 13), §12 239 → 240 test files + REF-15 suite line (3,631/108/0).
- OPERATOR_RUNBOOK §7 corrected from FIN-8 evidence (no token burn on decide failure; 0/200 lost update). TEST_EVIDENCE §1 gains REF-15 + FIN-1/FIN-8 evidence, §5 29 → 30. Dated notes (not rewrites) on COMPARISON_MATRIX (SG-0045 picker closed Dec-6; 323 → 348/468), UI_USABILITY_AUDIT and UI_SIMPLIFICATION (Oct-29 closures, superseded counts). EXPORT_DOWNLOAD_SURFACES confirm mechanism fixed (canonical overlay, REF-9). ROLLBACK_PLAN push state → Dec-7 4th push head `83eef064`, sync record 31 entries. ADAPTED_CODE_REGISTER A1–A18 confirmed, no A19 (FIN-1/FIN-8 report no new adoption); `library.js:123` → `:129` (register A5 + REFERENCE_ASSESSMENT). `docs/extensions/CONTRACT.md` verified against the code, not redone. UI_FINISH_GATE item 8 NOT added (FIN-2's). Design-taste 1.1.0 + review-checklist 1.2.0 gain the FIN-1 theme rules; gate-test version pin moves with the bump (D-FIN9-1).
- Verified: isolated runner **167 passed / 1 skipped** (finish-gate, agent-skills, cluster-D records, docs-routes drift, design tokens, extensibility settings); `count_docs_numbers.py --check-arch` exit 0; design-slop 0 FAIL / 1 WARN (pre-existing SLOP-07). Counts unchanged (729 Implemented / 4 Partially / 0 Not implemented). No push attempted. Final pass (after FIN-2/FIN-3 land): count re-pins, FIN-2/FIN-3-dependent UPDATEs, §5/A19+ if adopted, gate item 8, M-P41 re-check after FIN-5, full VERIFY re-check, final disposition table.
### Phase 2D batch FIN-4 (2026-12-08) — Hardcoded-value pass

- Every hardcoded colour outside the token definitions is now tokenised or waived with a recorded reason (decisions D-FIN-4-1…D-FIN-4-9, RESUME.md): the file-chip glyph (`color:#fff` → `var(--text-primary)`) and the knowledge-graph selected ring (`stroke:#fff` → `var(--text-primary)`) are tokenised; the diagram SVG palette, HTML/React preview frames, QR wrap, gallery overlay and modal scrims are waived as deliberate fixed palettes (rendered documents, scan-critical quiet zone, scrims that must darken in both themes). The SLOP-07 card-radius split is re-confirmed deliberate (`--radius-10` 14 sites / `--radius-12` 11 sites, D-STAB10-3 stands). Waivers 13 → 11 (the two stale SLOP-01 waivers go with their literals).
- Measured, not eyeballed: the white chip glyph was 1.74–4.38:1 on the 12 `FILE_ICON_MAP` data colours (5/12 fail WCAG 3:1 non-text); the tokenised glyph is 3.84–9.64:1 in light mode. The white graph ring was 1.04:1 on the light canvas (invisible outer half); the tokenised ring is 16.09:1 there and 4.25–7.83:1 against every node fill. Named deliberate changes: dark-mode glyph and ring `#FFFFFF` → `#ECE8DF` (imperceptible); contrast mode is byte-identical (`--text-primary` is `#fff` there).
- Verified in real Chromium before/after (mock provider, fresh DB): computed-style probes for all 11 hex lines + 8 numeric scrims in dark/light/contrast — 24/27 keys identical in dark and light, 27/27 in contrast, only the two tokenised rules changing to the predicted values; 26 screenshots (chat chip, selected graph node, diagram preview at 1280/768/390); 0 page errors. New `tests/test_fin4_hardcoded_values.py` (9 tests: per-literal pins, rgb() audit pin, contrast assertions, radius pin) — 35 passed with neighbours via the isolated runner; non-vacuous (3 fail on the stashed baseline; mutating a waived literal + a scrim fails the 2 pin tests). Design-slop **0 FAIL, 1 WARN** (SLOP-07). Counts unchanged (729 Implemented / 4 Partially / 0 Not implemented). No push attempted.
- Deliberately left: the two-value modal-scrim variance (`rgba(10,10,12,.6)` ×4 vs `rgba(0,0,0,.55)` ×2) is recorded for FIN-1 as a future `--modal-scrim` token candidate, not unified here; the luminance-aware per-chip glyph colour (JS) is noted as the fuller fix for the file-chip icon and left for its own decision; the shipped Flowchart template cannot preview (its `%%{init...}%%` block is rejected by `renderMermaidSvg` — pre-existing at base, not FIN-4 scope; the diagram evidence uses a minimal source instead). No full suite (FIN-10's job).
### Phase 2D batch FIN-1 (2026-12-08) — Theme foundation (token set 13 → 41 + accent derivation + AA guard)

- Overridable theme tokens expand from 13 to **41**, grouped: Accent 3, Surfaces 7 (`--bg-base/surface/elevated/elevated-2/elevated-3/hover/active`), Text 4, Borders 3, Semantic 10 (5 base + 5 softs), Code chrome 5 (all `--code-block-*`), Corner radius 9 (`--radius-xs/sm/md/lg/xl/4/10/12/pill`). `shared/theme_tokens.js` and `backend/schema_migration.py::_THEME_TOKENS` move in lockstep, pinned by a new drift test; the server 422s unknown tokens and wrong-kind values exactly as the UI refuses them. Syntax palette stays preset-linked; type/spacing/layout tokens stay internal.
- Accent auto-derivation: an overridden `--accent` derives `--accent-soft` (HSL lightness shifted 10 points away from the theme background, clamped [5%, 95%]) and `--on-accent` (`#FFFFFF` or `#000000`, whichever contrasts higher) unless explicitly overridden — explicit values always win, opaque accents only. The WCAG AA guard is by construction: the better of black/white always clears 4.5:1 (worst case 4.58:1). Measured in real Chromium: `#96501A` → `#6B3912` / `#FFFFFF`, `#D99A62` → `#E3B48B` / `#000000`; probe accents 5.19:1 (light) and 8.32:1 (dark). The old code left the theme's `--on-accent` in place, which failed AA in contrast mode (3.29:1) — closed.
- Length cap 64px → 999px on both sides: `--radius-pill`'s own theme value is 999px, so the old cap refused the pill token's own default. Old `customThemeTokens` maps migrate forward unchanged (same key, shape and rules). `docs/extensions/CONTRACT.md` now lists the 41 tokens, the validation rules and the derivation + guard.
- Verified: isolated runner **155 passed** (new node derivation tests + drift + validator + API tests); gate tests 19 passed; design-slop 0 FAIL / 1 WARN (pre-existing SLOP-07); modules 111 PARSE + LINK; counts exit 0; browser check `verify_theme_tokens` 5 PASS (41 inputs, derived values, in-page contrast ≥ 4.5, explicit-wins, save); non-vacuous on the stashed baseline (40 unit/drift failures, browser exit 1); 36 before/after screenshots (3 themes × 3 widths). Counts unchanged (729 Implemented / 4 Partially / 0 Not implemented). No push attempted.
### Phase 2D batch FIN-2 (2026-12-08) — Theme Studio UI (visual editor, saved themes, import/export, reset)

- Settings › Appearance is rebuilt as the **Theme Studio**: the old text-input-only token section is retired (same `customThemeTokens` keys underneath — no data migration, existing overrides keep working). Every overridable token (41, grouped per FIN-1) now has a real colour picker (swatch + hex field, the precise path) or, for radii, a px number input + slider; labels are plain language (the old `--bg-elevated-2` labels are gone). A preview strip shows the live theme on a button, card, chat bubble, code block and badge. Named saved themes (per-account, up to 50, unique names): create from current settings, rename, delete, apply, duplicate. Import/export JSON (`{"kind":"sangam-theme","version":1,"name","theme","tokens"}`) via download + copy-to-clipboard and file-or-paste import, with the same server-side validation that 422s invalid maps; an unknown/extra key is refused with a named error, never silently dropped. Reset ladder, every reset labelled with what it restores: one token, one group, whole theme to its preset (confirm), everything to defaults (confirm; saved themes are kept as user data). No arbitrary CSS injection, no per-surface themes, syntax palette stays preset-linked.
- New `savedThemes` setting (JSON string, `{"version":1,"themes":[...]}`; each theme `{id, name, theme, tokens}` — the stored mode is captured at creation, so applying a saved theme restores the mode too; `accentColor` is not captured — FIN-3 owns accent freedom). Shared module `shared/saved_themes.js` + Python mirror in `backend/schema_migration.py::validate_saved_themes`, pinned by a drift test over 17 JSON strings; invalid stored values reset via the existing `migrate_settings` path. Frontend JS 111 → **112** modules (ARCHITECTURE.md + drift pin re-pinned together).
- Finish gate gains **item 8, Theme contrast check**: `checkThemeContrastPairs()` in `shared/saved_themes.js` measures each saved theme's effective accent/on-accent and text/background pairs against WCAG AA (4.5:1); the Studio runs it live on every render and warns on an explicit low-contrast pair instead of rejecting it (derived pairs always clear AA by construction — worst case 4.58:1 over a 216-point sweep). The other 7 items still pass.
- Verified: isolated runner **214 passed** (new `test_saved_themes.py` + drift + validator + gate + slop + docs + API tests); gate tests 21 passed (8 items); design-slop 0 FAIL / 1 WARN (pre-existing SLOP-07); modules 112 PARSE + LINK; counts exit 0; browser check `verify_theme_tokens` **14 PASS** (5 existing + 9 new: 32 pickers / 9 sliders / 5-part preview, picker live-apply, saved-theme create/apply, duplicate-name refusal, import refusal + acceptance, live contrast warning, per-group reset, whole-theme reset after confirming); responsive `settings.page` PASS at 1280/768/390 (460 text elements sampled, 0 failures); before/after probe 18 rows + **54 screenshots** (3 themes × 3 widths × plain/picker/saved/warning) with computed-style ratios — derived accent pairs 5.19:1 (light), 8.32:1 (dark), 5.19:1 (contrast); text pairs 14.90 / 13.78 / 16.84:1; explicit 1.00:1 pair warns live. Non-vacuous: new tests fail on the stashed baseline (collection ImportError; gate 2 failed on the baseline doc); ruff on touched files 22 errors, identical to baseline (0 new — 3 new complexity errors found in-batch were refactored away, not waived). Counts unchanged (729 Implemented / 4 Partially / 0 Not implemented). No push attempted.
- Deliberately left: line-height choice (plan §2.1 "if trivial, else carried" — needs a new setting + density interplay; FIN-9 records it); the review-checklist SKILL.md "seven items" line (FIN-9's docs scope — the gate doc itself says eight); `accentColor` capture in saved themes (FIN-3's scope). Two findings fixed in-batch: the module checker caught a duplicated validation block in the editor (2 modules failed to link — fixed, 112/112 parse + link); the screenshot review caught the preview badge pairing accent-soft background with accent text (unreadable dark-on-dark in the light theme — badge now uses accent/on-accent, D-FIN-2-9). One forced consequence: the Studio's CSS insertion shifted the line-pinned `color:#fff` slop waiver 2306 → 2330 (same waiver, new line).
### Phase 2D batch FIN-8 (2026-12-08) — Leftovers probe (JSON-store race, token-burn, multi-tab flags)

- Re-probed all three Phase 2B leftovers with evidence, fixing one and carrying one. The OPT-9 locked atomic JSON stores are closed: the 200-enqueue repro loses **0 of 200** (threads and cross-process), while the old load-mutate-persist control loses 169–170 of 200. The phone-token burn on a failed queue decide is closed: empty-queue and stale-head decide failures both release the token and it is reusable, single-use stays intact, and a concurrent double-consume has exactly one winner.
- Fixed: `feature_flags.json` was the one JSON store OPT-9 never covered — a plain `write_text` plus a forever-cached in-memory map, so two processes toggling different flags lost one (repro: 3/3 runs lose `voice`). `set_override` now goes through `json_store.atomic_update` and `_load` re-reads when the file's stat changes, so a reader process also sees another process's toggles. Two new cross-process regression tests fail on the stashed baseline and pass with the fix.
- Carried as a feature: multi-tab feature-flag cache staleness. Flags are not settings keys, so OPT-7's settings sync never touches them, and `shared/features.js` has no cross-tab listener; the rail and the feature-gated inits run once, so a focus-triggered refetch alone would leave them stale until reload — the real fix needs a cross-tab signal plus re-render/re-init of the gated surfaces. The backend half (a reader process seeing another process's toggles) is closed by this batch's `_load` fix.
- Deliberately left: reload-after-failure loses the prompt (untouched — a product decision for Abhishek, plan §3.2); other single-writer JSON files with no concurrent-writer evidence. Counts unchanged (729 Implemented / 4 Partially / 0 Not implemented). No push attempted.
### Phase 2C batch REF-15 (2026-12-08) — Final deep verification (Phase 2C close-out)

- Final deep verification of the whole refined product: full backend suite reconciled **3631 passed / 108 skipped / 0 unreconciled failures** (splits S1r 481/1/0, S2 677/1/0, S3 701/44/1, S4 591/39/0, S5 700/23/0, S6r 481/0/0; S3's one failure is the known OPT-3 workflow timing split artifact, re-proven 3/3 standalone — no single green full run claimed). Workspace-tabs `main()` **349 PASS, exit 0**. Full app smoke **103 PASS**, then the known pre-existing Tune "Saved Pane settings." failure, identical at base. Fresh-DB walkthrough **30/30**, adversarial probe **41/41**, offline CDN probe **11/11**, `devices.spec.ts` **1 passed**. New-user walkthrough 15/15, no-provider first-run 9/9, leftovers probe 11/11, all 0 page errors.
- Two decisions settled by delegation (recorded in RESUME.md before changing): D-REF-2 amendment — the "Deep research" split was structural, so Knowledge's two research tabs merged into one **Research** tab (form on top, jobs below; sections 12 → 11, `deep-research` kept as an invisible alias); D-REF-21 — the palette's duplicate "Open Extensions" entries (registry action vs SG-0175 builtin) resolved by removing the builtin, registry action stays.
- Also fixed in-batch, each with a catching check: M-P57 closed (Compare-conversations dialog now says "No model call; nothing is generated here."); `projects.js` source-options reload race; `verify_knowledge_state` (REF-6/REF-8 export timeout does not reproduce at base or final tree — closed as not reproduced) and `verify_chat_history_ordering` (Send needs a workspace model); smoke `--zoom-only` flow; `devices.spec.ts` picker + pairing form; full-smoke nav assertions; workspace-tabs dialog-listener leak (D-STAB2-15 class) + four REF-9-stale media checks; devqa/br2 route-handler recording races. M-P45 settled by real browser check (Approvals UI works 8/8; hooks/phone issuance backend-only).
- Deliberately left (phase final list): M-P31, M-P41, M-P43 (clip not reproduced), M-P51, M-P53, M-P55, M-P56 part, M-P19 ranking part, M-P60, the smoke Tune failure, three `run_browser` picker-checkbox refs (owner: future smoke-file batch), Phase 2B leftovers unchanged, 4 partials stay. Gates green: design-slop 0 FAIL / 1 WARN (pre-existing SLOP-07), vendor 71 files, modules 111 PARSE + LINK, counts exit 0, gate tests 27 passed / 1 skipped. Counts unchanged (729 Implemented / 4 Partially / 0 Not implemented). **Phase 2C complete (REF-1…REF-15).** No push attempted.
### Phase 2C batch REF-14 (2026-12-08) — Docs + counts (IA map)

- Docs now describe the app that exists: `ARCHITECTURE.md` §4.2's rail diagram is redrawn from `core/nav.js` (Overview first, then Work, Create, Knowledge, Library, Settings at the bottom; Chat in the pinned tab, not on the rail) and gains a canonical information-architecture map — the six rail destinations, the 24 feature tabs by destination, the destination sections, and the Knowledge/Library one-line subtitles. `docs/OPERATOR_RUNBOOK.md` points at it.
- Every count the merged batches changed is re-pinned from a recount on disk, not from notes: frontend JS 107 → **111** (1 `app.js` + 3 `core/` + 79 `features/` + 21 `shared/` + 7 `vendor/`; REF-8's `shared/search.js` + REF-9's `shared/confirm.js` on top of the 109 the plan counted); test files 236 → **239**; responsive surfaces 29 → **30** (REF-10's `create.data`); the §4.3 module total 50 → **111**. Verified true at base and already correct, so untouched: the route table 589 (live routes == §13.2 rows) and the duplication audit 15 shared top-level names. Settings is **12 categories × 19 custom sections** (was 10 × 18 at plan time — REF-5 added the `usage` + `writing` categories and the `eval-tasks` section). `scripts/count_docs_numbers.py` now counts the IA numbers too (rail destinations, Work/Create/Knowledge sections, Settings categories/sections), and a new pin test in `tests/test_docs_routes_drift.py` fails if any of them moves without the doc moving with it (proven non-vacuous by a mutated pin).
- Old-label sweep: "Runs centre" → Runs, "Activity Tray" → Runs (the tray was retired; `tray/` and `skills/` rows deleted from the §4.3 table — neither directory exists), "Saved memories" → Memories, "Models & Routing" was already renamed by REF-1, "Design Studio"/"Voice Studio"/"Media Studio" → Design/Voice/Pipeline, README's tab list now names Runs, Pipeline, Data and MCP Servers and its export table points at Work → Artifacts. The §4.3 table also gains the seven feature areas it never listed (`compare/`, `media/`, `notifications/`, `runs/`, `setup/`, `work/`, `workflows/`).
- Docs audit: all 21 commit hashes cited in the REF-1…REF-13 RESUME entries exist; the REF-7/REF-10 drift pins (589 routes, 15 names) re-verified true at this base. Three genuine mismatches fixed: the REF-1 screenshot total was 39 in RESUME/CODEX, 40 on disk (19 before + 21 after); REF-9's note said the JS-count doc pin was 109, it was 107; CODEX cited the REF-10 after-screenshots as `{00..22}`, they are `{01..22}` plus the tour pair. CHANGELOG gains the five missing Phase 2C entries (REF-1, REF-2, REF-3, REF-6, REF-7). The plan file (`~/workspace/sangam-refine/plan.md`) now marks REF-1…REF-13 done and records the master items no batch closed (template preview/confirm, chat-export merge, Filters clip, loading/error wording, search-ranking unification, notifications-vs-briefings, model-picker IDs, chat top buttons) as open for REF-15.
- Verified: affected checks via the isolated runner only — `test_docs_routes_drift.py`, `test_cluster_d_records.py`, `test_stab10_design_slop.py`, `test_stab10_ui_finish_gate.py` — **27 passed, 1 skipped**; design-slop **0 FAIL, 1 WARN** (pre-existing SLOP-07); `check_frontend_modules.mjs` ALL 111 PARSE + LINK; `count_docs_numbers.py --check-arch` exit 0. Counts unchanged (729 Implemented / 4 Partially / 0 Not implemented). No push attempted.
### Phase 2C batch REF-9 (2026-12-08) — One list / one empty state / one confirmation

- One delete confirmation everywhere: a new shared helper (`js/shared/confirm.js`) renders the styled overlay previously used only for chat delete — focus-trapped, scroll-locked, Cancel/Escape/backdrop dismiss — and every user-facing delete, discard and workspace close now goes through it. No native `window.confirm()` remains in the frontend. The wording is one family everywhere ("This … will be permanently removed." for deletes, "Discard …" for drafts, "Close …" for workspaces).
- One canonical list per thing: saved artifacts live only in Work › Artifacts (Runs and Documents now link there instead of mirroring the list); media jobs are created and tracked in one surface, Create › Media jobs, with Create/Track tabs (a new job switches to Track so it is seen tracking); workflow runs live per workflow in the Workflows tab; run history stays in Runs. Each link lands in the canonical home showing the same state. Work › Artifacts is now a real destination section (it previously fell back to Agents).
- One empty state per list: every empty list names the job, the one action that fills it, and where that action lives — Runs ("No run history yet…" with Run-your-first-agent / Create-your-first-workflow buttons), Artifacts, Media jobs ("…create one in the Create tab." with a button that switches there), per-workflow runs, and Agents ("No custom agents yet" with a "Create an agent" button). The stacked double empty state in Runs is gone.
- Verified with real-Chromium before/after screenshots and populated fixtures (same item once, in its canonical home, same state via links), three new non-vacuous browser checks, the converted delete/close checks, design-slop 0 FAIL, and the UI finish gate 6 passed. Counts unchanged (729 Implemented / 4 Partially / 0 Not implemented). No push attempted.
- Deliberately left: the template-click preview/confirm step, merging the two chat-export entries, the Filters dialog clip, loading/error wording unification, and search-ranking unification. Two checks that expected a "Remember open workspaces" toggle in the "+" picker were repaired test-only (REF-4 moved that toggle to Settings › Privacy & Data); a pre-existing chat-history ordering failure was reproduced identically on the pristine test file and left for its owning batch.
### Phase 2C batch REF-8 (2026-12-08) — One search (user-facing)

- One search rule for the four overlapping searches, in the UI only: a shared module (`js/shared/search.js`) sets the 2-character minimum ("Type at least 2 characters to search."), the one empty-state wording (`No results for "q".`), and the palette dedupe. Scope labels on all seven entry points (D-REF-18): the palette global search is now "Search everything" (was "Search saved content"), Knowledge is "Search knowledge (memories, documents, chats)", Files gains a "Search files" placeholder, the sidebar keeps "Search chats…", and Settings search, the model selector and the Library filters keep their scopes. The palette shows the same document once (same chat by id across its chat and Knowledge sources; same document by normalised title stem, artifact row winning so the survivor opens the editable workspace) instead of twice with different labels and actions.
- Verified with real-Chromium before/after screenshots and a fixed query run through all four searches (seed: file "Ref8TestDoc.txt" + artifact "Ref8TestDoc"; before: 2 palette rows and four different empty wordings; after: 1 row and one wording everywhere), a new non-vacuous browser check (`verify_ref8_one_search`), 40 affected tests passed via the isolated runner, design-slop 0 FAIL. Counts unchanged (729 Implemented / 4 Partially / 0 Not implemented). No push attempted.
- Deliberately left: search-ranking unification (REF-11 backend work — the rankings stay, labelled by scope); the loading-state wordings; two pre-existing failures reproduced identically at the pristine base (app-smoke Tune "Saved Pane settings." step, 103 PASS both runs; `verify_knowledge_state` "Export saved memories" timeout).
### Phase 2C batch REF-10 (2026-12-08) — One navigation model

- One tab model now: clicking a rail item, destination sub-tab, palette action or slash command for a surface that is already open focuses the existing tab (and its section) instead of opening a second tab. Overview is a visible rail entry, first, and the first-run "Look around first" tour lands on it instead of the disabled composer. Data analysis is promoted to its own feature tab (`create.data`; registry 23 → 24). Closing a tab says what it does — both close controls name the tab and explain it closes the view (reopen from the rail, the + menu, or the palette), with one toast per close. The Inspector gets a visible sidebar button, Ctrl+K on an already-empty chat says so instead of silently resetting, the "+" picker lists new-chat, then pages, then features, and the palette gains an "Open <title>" action for every feature tab.
- Verified by real-Chromium before/after walkthrough (before: the tab strip grows to 8 tabs by re-clicking the same surfaces; after: it stays at 7), a new non-vacuous browser check (`verify_ref10_one_navigation`), 26 affected tests passed via the isolated runner, design-slop 0 FAIL, responsive `create.data` clean at three widths, and the smoke `--zoom-only` run 11 PASS. Counts unchanged (729 Implemented / 4 Partially / 0 Not implemented). No push attempted.
- Deliberately left: no Inspector button on the crowded mobile topbar (palette action is the mobile path); a closed tab's state is stated, not preserved; a destination tab still opens alongside its feature tab. Pre-existing failures proven identical at the base commit and left alone: the workspace-tabs full run aborts at its 28th check (`verify_chat_history_ordering`, Send button state) and the smoke Tune "Saved Pane settings." step. Pre-existing drift fixed in passing: the duplication-audit pin (16 → 15) and the routes-drift pin (588 → 589, adding REF-3's missing `POST /api/settings/providers/{id}/key/test` row), plus three stale assertions that had kept the smoke `--zoom-only` run from executing since REF-4.
### Phase 2C batch REF-5 (2026-12-08) — Settings de-maze

- Settings has a "Most used" group at the top of its sidebar now — Provider API keys, Doctor, Usage, Model Fit, Shortcuts, Evaluation tasks, Writing cleanup — each a first-class entry that lands focus on its section in two clicks from Chat, with the same six deep links in the command palette (Usage keeps its existing "Open Usage analytics" action). Usage is its own Settings entry instead of a section of Agents & Safety, and Writing is its own entry holding the five output/writing settings plus the Writing cleanup preview (moved out of Voice & Output).
- Evaluation tasks move out of Routing rules into their own Settings section (Providers & routing); the Routes tab keeps a labelled link, and the Home suggestion for an unapproved eval task now opens the eval section — with its Approve button — instead of opening Agents. Profile "Account Settings" stops being a stub toast and opens Settings at Privacy & Data → Data overview; "Preferences" still opens Settings (General). The page-level reset is now labelled "Reset all settings" (button and confirm dialog), and per-token/per-action resets name their target in their titles. Deep links also land correctly now: sections that load asynchronously no longer push the target below the fold after the scroll.
- Verified by real-Chromium before/after walkthrough (33/37 before — the 4 gaps are the new things correctly absent — 61/61 after, 0 page errors), 177 affected tests passed via the isolated runner, design-slop 0 FAIL, responsive Settings page clean at three widths, and `fit.spec.ts` 2 passed (which also fixed that spec's pre-existing broken Settings picker selector). Counts unchanged (729 Implemented / 4 Partially / 0 Not implemented). No push attempted.
### Phase 2C batch REF-13 (2026-12-08) — Composer + Create clarity

- Composer strip controls now explain themselves in plain language: model picker, mode, Tools, Tune and Runs each carry a one-line `title`; the mode menu's navigating modes name their destination (Code → Work › Code, Write → Create › Documents, Create → the Create hub, Image Studio → Create › Image); web search shows a persistent one-shot indicator ("Tools · Web once" while on, with the rule stated in the button title and popover); an empty draft reads "~0 tokens — nothing typed yet". Council is labelled "Council (multi-model discussion)" in the mode menu and slash list, with help text stating it is a one-off, not a team.
- Create's eight making-surfaces each get a one-line job statement under the tablist; Create › Studio is renamed Pipeline (tab, feature registry, in-page pointer; id `create.studio` unchanged); Diagram starter now creates a Diagram artifact instead of navigating to the Diagrams tab; "+ New" is "+ New blank" (blank vs pre-filled templates distinguished); template clicks toast the type name ("Document created", "Diagram created", …) under the "My documents" heading; the editor shows a Markdown/flowchart hint instead of raw source with no guidance; delete is a labelled red "Delete" button. Verified by real-Chromium before/after screenshots (mock + no-provider builds, 0 page errors), isolated-runner affected tests 17 passed, design-slop 0 FAIL, and the code-document (3 PASS) and auto-search (2 PASS) e2e slices. Counts unchanged (729 Implemented / 4 Partially / 0 Not implemented). No push attempted.
### Phase 2C batch REF-12 — Goals, minimally (2026-12-08, M-P10 / D-REF-11)

- Goals are findable now: Agents › Tasks carries a Goals list/create section on the existing `/goals` API — list goals (status, "N open of M tasks", description), create a goal (title + optional description), select a goal to see only its tasks, and every task row links its goal to that goal. No backend change, no new destination, no goal analytics. Verified with real-browser before/after screenshots (fresh DB, mock provider), a 7-PASS browser check (non-vacuous on the stashed baseline), 33 affected tests passed via the isolated runner, responsive `work.agents` clean at three widths, design-slop 0 FAIL. Counts unchanged (729 Implemented / 4 Partially / 0 Not implemented). No push attempted.
- Deliberately left: goal edit/delete/status, creating a task under a goal, the sub-goal tree UI, and goal analytics — beyond the minimal surface, deferred as new Goals capabilities.
### Phase 2C batch REF-11 (2026-12-08) — backend dedup (M-P46…M-P52)

- The five duplicated backend pairs now share one implementation each, with every existing path still resolving: one extraction core for `POST /memory/extract` and `POST /memory/entities/extract` (both shapes unchanged); one file-serve helper behind preview/view/download with the decided gate table documented in one place (view is `visible_to`, download is owner-only — gates themselves unchanged); one upload validator for `POST /files` and `POST /media/upload` (same file, same verdict; strict Content-Length handling and unified 415 wording on both); the `/providers` vs `/providers/status` and `/models` vs `/models/catalogue` distinctions labelled in docstrings/OpenAPI, with an additive `note` on `/providers/status` and a strengthened note on the catalogue (no path or list-shape change); and one transcript serialiser shared by chat export and project export, so project-export messages now carry `id/model/created_at/file_ids/media` and match chat-export messages dict-for-dict.
- The upload unification also fixed a dead check: the magic-byte helper could never return an instance, so neither pipeline actually sniffed content — a text file named `.png` was accepted by `/files` while `/media/upload` rejected it. The sniff now runs (source-text extensions accepted on any `text/*` detection, empty files exempt), so the fake PNG is 415 on both and real `.md`/`.py` uploads pass. A hand-made ID3 header with zero bytes (not a real mp3) now 415s on media upload — libmagic reports `application/octet-stream` for it; real mp3s are unaffected.
- Verification: live route table re-proved before and after (1,188 method+path entries, byte-identical; the survey's 565-vs-559 gap was a counting difference, not a shrinkage); live probes before/after on a real server (43 → 46 probes, unchanged endpoints identical); 17 new tests proving one implementation per pair by patching the shared helper; affected suite 358 passed with 2 pre-existing failures (provider-key deletion tests fail with `MASTER_KEY not set`, reproduced identically at the base commit with the same selection — a cross-file test-collection interaction, out of scope here). Counts unchanged (729 Implemented / 4 Partially / 0 Not implemented). No push attempted.
- Deliberately left: search-ranking unification and the notifications-vs-briefings cross-link (owning batches); the `/api` + `/api/v1` alias untouched.
### Phase 2C batch REF-4 (2026-12-08) — Controls that tell the truth

- `showThinking` is now a 3-way select (Show / Collapse / Hide, default Collapse) on the same store as the Tune popover's Thinking block control — the Settings row and the popover stay in sync both directions. A stored legacy boolean migrates to Collapse (behaviour-preserving: the boolean never had an effect, the live default was always Collapse); the API rejects booleans with 422.
- The theme toggle now cycles all four themes (Dark → Light → System → High contrast) with a toast naming the new theme, instead of destroying a stored System or High-contrast setting by writing only light/dark. The palette's duplicate toggle now calls the same code.
- Library → Extensions capability rows are read-only status plus a link ("Managed in Settings → Features") for the five flag-backed capabilities; Memory and Response quality show "Always on" / "Not toggleable" (they have no flag and run unconditionally). Enforcement is unchanged (`feature_flags` only).
- No more schema-rendered JSON rows for `customShortcuts`, `customThemeTokens`, or the per-run cost cap — the friendly editors are canonical; routing rules and model combos keep the single collapsed "Advanced: edit as JSON" block, and searching "cost cap" lands on the Routes control. The cost-cap pointer in Routes now says where the cap actually lives.
- Tune now names per-turn divergences from Settings defaults in place ("Differs from Settings defaults: …") and its button is "Reset to defaults" (restoring the Settings defaults, not provider defaults) on both the pinned popover and the per-chat-tab panel. The "+" picker no longer offers workspace/draft toggles — "Remember open workspaces" lives in Settings › Privacy & Data › Data retention alongside the draft-recovery toggles.
- New tests: 10 in `tests/test_ref4_controls.py` (incl. the old System-loss path is gone, and toggle-setting-then-observe both directions), all passing via the isolated runner; neighbour suites 85 passed; design-slop checker 0 FAIL. Counts unchanged (729 Implemented / 4 Partially / 0 Not implemented). No push attempted.

### Phase 2C batch REF-7 (2026-12-08) — One skills list

- Library › Skills is one list now: each skill once, under its display name, with one control set (enable + Preview + details/scan/checks in one card); packs collapse their members (members are text with status, never re-listed as cards); Extensions skill rows are links to the Skills list ("View in Skills") instead of toggles. Skill cards state in one line what turning a skill on changes. Verified live: 5 skill cards (each id exactly once), 7 pack cards, 12 cards total (was 53); Extensions 12 skill rows, 12 links, 0 toggles. Two amendments recorded before implementing: the pack toggle calls the real `POST /skills/packs/{pack}/enable|disable` (the extensions toggle loaded nothing), and the individual skill toggle is kept with an honest effect line — no backend code consults the per-skill flag, so building a real per-skill off switch would be a new capability (deliberately left for a future batch). Verified by real-Chromium before/after screenshots and a live probe (pack toggle loads 9 engineering skills, toggle off restores 5), `skills.spec.ts` 4 passed, design-slop 0 FAIL. Counts unchanged (729 Implemented / 4 Partially / 0 Not implemented). No push attempted.
- Deliberately left: no real per-skill off switch (see above); `tool:*` / provider / MCP Extensions rows untouched; the two pre-existing audit failures (589 live routes vs pinned 588; duplication audit 15 vs pinned 16) — fixed by REF-10, not this batch.

### Phase 2C batch REF-6 (2026-12-08) — Knowledge gets a tablist

- Knowledge is a tablist now, like Work/Create: Graph, Memories, Learn, Notebooks, Files, Research, Projects, Tools, Deep research, Reference catalogue, Workspace pack, Crawl — 12 tabs via the shared section-tabs helper, nothing removed (the old "Memory & Research" section split across them; Reference catalogue unwrapped from its collapsed block). The MCP pointer section is a one-line link to Library › MCP Servers; graph zoom buttons have visible text labels; the Export/code-graph toggle has a one-line explanation; the clean-up confirm loses its jargon. Verified: find-without-scrolling 12/12, deep links (`study` → Learn, `crawl` → Crawl) and the `knowledge.files` feature tab all land visibly, real-Chromium before/after screenshots with 0 page errors, design-slop 0 FAIL. Counts unchanged (729 Implemented / 4 Partially / 0 Not implemented). No push attempted.
- Deliberately left: a pre-existing `projects.js` options-reload race (flaky, untouched) and the pre-existing smoke Tune "Saved Pane settings." failure, both proven identical at base.

### Phase 2C batch REF-3 (2026-12-08) — First-run honesty

- First run tells the truth now: the composer disables in place with its own explanation ("Chat can't answer yet — connect a provider or start Ollama") whenever no model is available, instead of failing on send; the wizard re-evaluates provider-readiness whenever the chat view is shown and leaves once the user has a working answer; one persisted dismissal (the banner × is the wizard dismissal, never returns after reload); a provider key that fails its test is never persisted — new `POST /settings/providers/{id}/key/test` (test-before-save), and the key step links each provider's keys/signup page and explains what a key is, that it is stored encrypted locally, and that use may incur charges. Password rules are shown on the account form before submit; the local-model failure text names Settings → Model Fit and Doctor with working deep links. Verified against a no-provider build (not the mock): real-browser walkthrough 23/23, endpoint tests 9 passed, affected suites 116 passed, design-slop 0 FAIL. Counts unchanged (729 Implemented / 4 Partially / 0 Not implemented). No push attempted.
- Deliberately left: "Look around first" still landed on the (disabled) composer — OQ-1 was undecided then; settled by REF-10 (Overview rail entry, tour lands there). Real-key save against a live provider was not exercised (no live key in this environment).

### Phase 2C batch REF-2 (2026-12-08) — One Runs home

- Runs is the single run-history home: Agents › Runs is a labelled filtered view of Runs ("Agent runs — filtered view of Runs", same `GET /runs?kind=agent` endpoint the Runs tab reads, so state cannot drift); the Inspector live-runs section is labelled the same way with an "Open Runs" button; Home recent-jobs cards link to Runs; the Runs panel's copy no longer claims finished runs live under Security. Verified by real-Chromium before/after walkthrough with populated runs (after 23/23: both probe runs in Runs history with their states, Agents › Runs shows the agent run only), 35 affected tests passed, design-slop 0 FAIL. Counts unchanged (729 Implemented / 4 Partially / 0 Not implemented). No push attempted.
- Deliberately left: the Runs tab's own Live/History/Media/Workflow sections are untouched (media/workflow canonicalisation is REF-9's); the Inspector "Active runs" local-jobs section is untouched.

### Phase 2C batch REF-1 (2026-12-08) — Canonical names (labels only)

- One name per thing, labels only — no layout moves, no renderer changes, no behaviour change: Runs (was Activity / Runs centre), "Start a research report" (was "Deep research" on the Knowledge form), Memories (was "Saved memories"), "Council (multi-model discussion)" with one-off help, Settings category "Providers & routing" (was "Models & Routing"), Prompts sections ("Document templates" / "Prompt templates", slash `/templates` labelled "Prompts"), template toasts use the created type's label ("Document created"), Pipeline (was Studio; Voice / Design / Image likewise), Learn (was "Study"), and one-line Knowledge/Library subtitles under the shell heading. All ids, routes and `LEGACY_MAP` entries unchanged and still resolving. Verified by real-Chromium before/after walkthrough (19/19 before, 20/20 after; 40 screenshots), affected tests 82 passed via the isolated runner, design-slop 0 FAIL, app smoke 154 PASS + 1 pre-existing SKIP. Counts unchanged (729 Implemented / 4 Partially / 0 Not implemented). No push attempted.
- Deliberately left: the backend "Saved memories…" API error string, generic lowercase "saved memories" prose, "Activity Tray" in code comments, and the old labels in historical docs — the last of those is REF-14's sweep (this batch).

### Phase 2B batch OPT-10 (2026-12-08) — final deep verification

- Full isolated suite reconciled in sixths + integration: **3,595 passed / 108 skipped / 0 unreconciled failures** (3,703 collected; +63 vs OPT-5). The 6 in-split failures (3 slop + 1 duplication audit + 1 loop-yield + 1 executor warning) were all genuine regressions fixed in-batch and re-proven in clean re-runs; no single green full run is claimed. The batch-sum expectation was 3,704 — one net test removed by an in-batch edit, no failure involved.
- Five genuine OPT-7/OPT-8 regressions found by verification and fixed narrowly: the design-slop gate broke because OPT-7's notifications CSS moved the waived `color:#fff` line and added 4 more hardcoded badge values (the badge now uses design tokens — the hardcoded white was also a real dark-theme contrast bug on light-red `--danger`); the committed duplication audit was stale at 15 shared module-scope names (OPT-7's `notifications.js` `renderList` is the 16th); the loop-yield test's 400k-item fixture now renders below its 1.0 s discrimination floor (fixture → 1M items, test-only); Alembic's `env.py` `fileConfig` was disabling every already-created logger (`disable_existing_loggers=False`); and the e2e scripts carried stale OPT-7 locators (Files searchbox `Filename` → `Search files`, empty-files status, mock model label `Local test model`) while the smoke script's direct analytics API toggles left the OPT-8 shared features cache stale (they now seed it from the toggle response, as the UI toggle does). One real product bug in the same area: the notifications panel claimed `role="dialog"` without `aria-modal`, but it is a non-modal popover (click-outside/Escape close, no focus trap) — it is now `role="region"`.
- End-to-end verification in real Chromium: app smoke **155 PASS, exit 0**; workspace tabs **169/169** checks via the fault-tolerant driver (`main()` still stalls in the inline Library section — pre-existing); fresh-DB walkthrough **30/30**; adversarial probe **41/41** (wrong-owner → 404, malformed → 422, unauthenticated → 401). Performance re-measured on the same fixtures as the plan baselines and OPT-1..OPT-4/OPT-8 claims: in-process chat send 13 statements / 114.5 ms, live TTFT 136.4 ms, recall 10.0 ms, 25k-history revision 48.17 ms, stream turn 246.65 ms, frontend first load 60 requests / 786,882 B static and 80 requests / 866,199 B full-stack with 1× `/api/features`, 0 CDN requests, 9.54 MB heap — every earlier claim holds. Coverage tooling re-proven on a subset (8 passed); no full re-measurement attempted — the Oct-7 66.27% baseline stays labelled dated.
- Docs audit fixed: `ARCHITECTURE.md` §12.1 (236 test files, OPT-10 numbers; coverage date corrected Oct-9 → Oct-7), `TEST_EVIDENCE.md` (§1 current numbers, §4 gains the Alembic logger-disable artifact), `OPERATOR_RUNBOOK.md` (the missing "how to start the app" row), and this entry. Counts unchanged (729 Implemented / 4 Partially / 0 Not implemented). No push attempted.
- Deliberately left: the real-Chromium `BROWSER_STEPS.md` checks for OPT-1..OPT-9 (need a browser-capable run); the 490 ruff `tests/` remainder; full coverage re-measurement (infeasible on this machine); cross-tab feature-flag cache sync (in-tab toggle path is correct).

### Phase 2B batch OPT-5 (2026-12-08) — functional fixes I (F-OPT5/F-OPT3/F-OPT4)

- Unknown models now fail fast instead of failing mid-stream: `POST /api/chat/stream` returns HTTP 400 (standard error envelope, before any chat is created or SSE starts) when the resolved `provider_id` is not routable — the 11 static registry providers plus the test-only `mock`. Previously the route fell through to litellm for unknown prefixes (`nope::nope` → HTTP 200 with SSE error events). The gate lives in the route, not in `llm._resolve_model` (whose on-the-fly fallback for new models from known providers is pinned by `test_resolve_handles_missing_curated`). Provider failures after streaming starts still surface as SSE `error` + `failed_turn` on the open 200 stream, and a failed turn still saves nothing (the designed contract, pinned by `test_clarification.py`) — recovery is `last-failed-turn` + in-session retry with `retry_attempt_id`, verified to work without retyping, with a model switch, and without duplicating.
- Agent and Code Agent runs are now recorded in run history: new `mainfiles/backend/run_history.py` (`begin_run` creates the `AgentRun` row with status `running` + a live-plane `RUNNING` record at stream start; `finish_run` closes it as `done`/`error`/`cancelled` with steps, tokens and cost from the run's CostMeter snapshot; `close_run` is the shielded terminal call the stream `finally` blocks make) is wired into `POST /agents/{id}/run`, `POST /code-agent/run` and `POST /agent/run`, so a run that fails mid-way is visible too and the Agents hub Runs tab's "All runs live in one place: Activity" claim is now true. Rows show up in the Activity list/search/kind-filter/detail exactly like manually recorded runs. `POST /runs` (manual ledger) and research auto-record are untouched; no migration (status is a free string), no new endpoints.
- A phone approval token is no longer burned by a failed queue decision: new `PhoneApprovalStore.release()` un-marks a used token, and `phone_consume` releases it when `queue.decide()` fails before returning the 400 — the same token then works once an approval is queued, while single-use after a successful consume still holds (replay still answers "token already used").
- The batch first also persisted the user turn before generation, but neighbour verification caught that breaking deliberately pinned behaviour — four `test_clarification.py` tests assert a failed turn saves nothing, and a fifth pins the concurrent-turn revision serialisation the early persist neuters — so that half was reverted outright (D-OPT5-1 REVISED in `docs/planning/RESUME.md`); the 400 stands. A reload after a failed turn still loses the prompt — deliberately left as a future product decision, not a silent override. A second in-batch catch: mock-model chat turns fail in a shared pytest process because the mock provider registers into the provider registry only once, at first use — the new chat-turn tests stub `llm.stream_response_events` instead (the `test_clarification.py` pattern); the agent-loop tests keep the real mock.
- New tests: 18 in `tests/test_opt5_functional_fixes.py`. Full suite reconciled in sixths + integration: **3,528 passed / 108 skipped / 0 unreconciled failures** (3,640 collected; +18 vs OPT-4; the 4 in-split failures all re-proven standalone 4/4). Ruff: 320 → 318 findings on touched files vs HEAD (zero new findings). Live probe (real uvicorn + HTTP) 10/10. Counts unchanged (729 Implemented / 4 Partially / 0 Not implemented). No push attempted.

### Phase 2B batch OPT-6 (2026-12-08) — research + workflow honesty (F-OPT7/H5)

- Research works again in this environment: DuckDuckGo search now falls back from the Lite POST (`lite.duckduckgo.com/lite/`) to the HTML endpoint (`html.duckduckgo.com/html/`, `result__a` anchors with `uddg` redirect decoding and `result__snippet` cells) when Lite hangs, fails, or returns no parseable results; Lite stays primary and no claim is made that it is dead. A per-process 10-minute cooldown skips Lite after a Lite failure so a research job's searches pay the dead-wait once. Search failures are diagnosable now: the error chains the underlying cause (`from exc`) and names host + kind + status per endpoint attempted (e.g. `Web search request failed (lite.duckduckgo.com: ConnectError; html.duckduckgo.com: ConnectError).`), and the query is never leaked into the message (the raw exception string embeds the request URL). Measured live: a research job that failed every run after ~8 s with a bare message now completes `done` with 8 sources / 8 learnings in 8.5–14.4 s.
- The search client is proxy- and TLS-safe in this sandbox: it is built with `trust_env=False` and an explicit proxy from `https_proxy`/`http_proxy` (httpx 0.27.2 cannot parse this VM's `no_proxy` entries `[::1]`/`[fd8b:…]` and raised `InvalidURL` at client construction), and it honours the standard CA-bundle env vars (`SSL_CERT_FILE`, `REQUESTS_CA_BUNDLE`, `CURL_CA_BUNDLE`) as the TLS trust store — httpx's certifi-only default ignored them while the egress proxy terminates TLS with its own CA, so every search failed `CERTIFICATE_VERIFY_FAILED`. The search headers are now a full browser navigation set (Accept / Accept-Language / Connection / Upgrade-Insecure-Requests / Sec-Fetch-*); DuckDuckGo's HTML endpoint answered httpx's minimal headers with its bot-check page (0 results) and returns real results with them (33 KB, 10 results). Accept-Encoding deliberately omits `br` (httpx cannot decode brotli — the package is not installed). The User-Agent string is unchanged, so the committed search cassette still matches. Bot-check pages are retried, not mistaken for "no results": an endpoint that answers only the challenge page (`id="challenge-form"`) is retried up to 3 attempts (backoff 1 s, 2 s; transport errors raise immediately), and an all-challenge failure reports `bot-check page (3 attempts)` per host; the old "no results" message fires only when every endpoint returns a clean empty page. Measured flakiness from this sandbox: the HTML endpoint challenge-paged 2 of 5 consecutive requests, Lite 3 of 3 — the failure mode varies by hour.
- Workflow Pause is honest now: `pause_run` and `cancel_run` re-read the run after recording the flag and committing; if the run already finished, they return 409 `run already finished (<status>) — the pause/cancel arrived too late` and clear the now-stale flag, instead of a 202 that looked like success (the `run.pause_requested` event stays in the audit trail). The executor and the API pause/resume/cancel semantics are unchanged. A second defect found by the live probe is fixed too: the `loop` node rendered its template per item in a tight synchronous loop (200k items ≈ 1.5 s of CPU) with no await, starving the event loop so pause requests could not even be processed until the run had effectively finished — the probe's double-pause run succeeded instead of pausing. The loop now yields (`await asyncio.sleep(0)`) every 1000 items; after the fix the same double-pause run pauses (both 202, 2 completed / 1 pending). The alleged double pause POST is refuted as a systematic defect (single binding site, one fetch, pending guard + disabled buttons, re-render kills old listeners) and hardened by deferring the 3 s live-refresh timer while a control action is pending.
- The Workflows intro copy now lists the real node types — `Typed DAG nodes (16): text, transform, retrieve, memory_save, http_fetch, llm, agent, tool, code, condition, loop, crawl, extract, prompt_transform, human_input, skill. The code node runs restricted expressions only — no arbitrary code execution.` — and the canvas palette gains the two missing types (`human_input`, `skill`). Run export is new and minimal: `GET /workflows/{workflow_id}/runs/{run_id}/export` returns one JSON document (`sangam-workflow-run/1`: `workflow, run, definition, input, outputs, node_results, summary, blocked, events`) as an attachment, with an Export button on every run row.
- New tests: 27 in `tests/test_opt6_research_workflows.py` (DDG HTML parser, lite→html fallback + cooldown, both-endpoints-fail diagnosability, anomaly retries, proxy/TLS/header client rules, run export, intro copy + palette, late-pause/cancel 409 with a gated harness, double-pause idempotency, loop-node yield at engine and HTTP level — the engine test fails on the pre-fix loop and passes with it). Neighbour suites via the isolated runner: 195 passed, 1 skipped. Ruff: zero new findings vs HEAD on the touched files. Counts unchanged (729 Implemented / 4 Partially / 0 Not implemented). No push attempted.
- Deliberately left: no global httpx/proxy fix (other `AsyncClient()` sites still use default `trust_env` — a server started with proxy vars still hits `InvalidURL` there; deep-research page fetch degrades to snippet fallback); no new search provider (Mojeek returns 403 here; Bing not used); no CSV/PDF run export; no change to pause/resume/cancel API semantics or the executor's cooperative-pause model (the residual microsecond window between re-read and response cannot be zero); the pause response still serialises the whole workflow definition, so a Pause click on a workflow with a huge inline definition takes ~1–2 s to *respond* even though the pause flag is set when the request starts.
### Phase 2B batch OPT-7 (2026-12-08) — files + surfaces polish

- Rendered file previews: new `GET /api/files/{id}/view` serves PDF and images (png/jpg/jpeg/gif/webp) inline; every other type answers 400 and is never served inline (stored-XSS guard — no html/txt inline). The Files UI renders pdf → `<iframe>`, image → `<img>`, anything else → extracted text in `<pre>`. Images are now accepted as file uploads (`ALLOWED_UPLOAD_EXTENSIONS` + `ALLOWED_MIME_TYPES`); the `[OCR not available…]` placeholder is never stored or indexed as extracted text. `.zip` uploads are still rejected, but the 415 now names the accepted types and says archives are not supported as files (no archive viewer — unzipping is a new feature, deliberately left).
- Rename + move, API + UI: `PATCH /files/{id}` renames an owned upload (extension must stay the same, the disk file is renamed too, a no-op returns the current row; wrong owner or missing row → 404) and `POST /files/{id}/move` moves it between the caller's own projects (`project_id: null` unlinks it from all of them; a target owned by another account → 404). The Files UI gains per-row Rename (inline input) and Move (project select), owner-only.
- Content search: `GET /files?q=` now matches the filename OR the extracted file text (same response shape), and the UI search box is labelled `Search files` with the hint `Searches filenames and file text.` — the silent empty result is gone. The survey's project-search observation did NOT reproduce: `GET /projects/{id}/search?q=<word>` already content-searches project files (`extracted_text.icontains`), proven live on the survey's exact steps, so nothing was changed there.
- Model labels are honest: the mock model now reads `MOCK · LOCAL TEST MODEL` with the connection pulse `Local test model only` (green dot) instead of `STATUS UNAVAILABLE` under `No reachable providers`; the provider-status empty state reads `No live providers linked.` The `/providers` contract is unchanged. Verification caught a real bug here: the pulse rendered when the provider list resolved, before the model catalog loaded, so "No reachable providers" stuck — it is now re-rendered after `setModels`.
- Theme applies live: a real `#themeToggle` button now exists in the sidebar footer and the mobile topbar (click flips dark → light → dark immediately), and `refreshSettingsFromServer()` polls `/user/settings` (focus + `visibilitychange` + `storage` + 30 s while visible) so an out-of-band theme PUT applies without a reload. The dead `#themeOptions` reference in `app.js` was removed (no renderer exists; Settings appearance is schema-driven).
- Notifications UI: a bell with an unread badge in the sidebar footer (+ mobile topbar) opens a popup panel (profile-popup pattern) listing notifications with per-item mark-read, Reconcile, and an empty state. No new backend endpoint.
- Analytics 204 honesty: `POST /analytics/chat-stream` still returns 204 when an event is stored, but now returns `200 {"recorded": false, "reason": "not_opted_in"}` when the caller is not opted in (and `"record_failed"` on a record failure) — it never implies "recorded" when nothing was stored. The test asserting 204-before-opt-in was the bug and is updated.
- Browser runs (by-design, D-OPT7-8): live security/browser runs DO appear in Activity's Live list via the runstore mirror (confirmed live); durable history deliberately excludes them — Security is their durable list and the audit table is authoritative, so no fork into AgentRun history. The Live-runs empty state now says so.
- New tests: 8 in `tests/test_opt7_files_surfaces.py` (png upload+view, pdf view, txt 400, zip 415, content search, rename incl. disk rename + download, move, analytics honesty) + the batch-8 analytics contract update. Neighbour suites via the isolated runner: **172 passed, 7 subtests passed, 0 failed**; `ARCHITECTURE.md` §13.2 gains the 3 new endpoint rows and the drift-test pin moves 584 → 587. Counts unchanged (729 Implemented / 4 Partially / 0 Not implemented). No push attempted.
- Deliberately left: zip/archive upload + viewer; markdown/HTML rendered preview; image OCR text when tesseract is absent; no full-suite run in this batch (OPT-10 owns the reconciled full suite after all merges); the real-Chromium check still needs a browser-capable run — exact steps in `~/workspace/sangam-optimise/opt7/BROWSER_STEPS.md`; Playwright + API-level verification is complete.
### Phase 2B batch OPT-8 (2026-12-08) — frontend performance

- First load is ~8× lighter on the wire: new stdlib-only `scripts/serve_frontend.py` serves `mainfiles/frontend/` with gzip (brotli when the module is installed — it is not in the project venv, so gzip is the mechanism; mermaid 2.94 MB → 0.88 MB gzipped, style.css 231 KB → 41 KB), `Vary: Accept-Encoding`, `no-store` on `index.html`, `Last-Modified`/304 revalidation preserved, already-compressed assets (PNG, WOFF2) untouched. `start.py` launches it instead of plain `python -m http.server`. No FastAPI `GZipMiddleware`: the frontend is served by a separate static process, API payloads are small JSON, and gzip + SSE streaming is a real flushing risk.
- Mermaid (2.9 MB) and KaTeX (277 KB + fonts) no longer load on first load: `shared/markdown.js` gains `ensureMermaid()` / `ensureKaTeX()` (one shared in-flight promise each, failure clears the promise so a retry can re-attempt, SRI kept on the dynamic KaTeX script, KaTeX CSS injected on first math use). `renderMermaidSvg` awaits the loader; `enhanceMath` upgrades equations in place once KaTeX lands (source text stays visible, and stays as the fallback if the load fails); the Diagrams editor drops the "Mermaid is not loaded yet (CDN)" dead-end. `auto-render.min.js` was dead weight (no `renderMathInElement` caller anywhere) and leaves `index.html`; the vendored file stays so the manifest hash still validates. Same-origin dynamic injection is allowed by the page CSP (`script-src 'self'`).
- `assets/logo.png` 1024×1024 1,438,013 B → 256×256 20,490 B (Pillow resize + optimize, same file, same look — the mark is displayed at most 68 px; RGBA transparency preserved; the grey-gradient background would band under palette quantization, so resize + optimize only).
- `GET /api/features` fires once at startup instead of 7×: new `js/shared/features.js` `getFeatures()` shares one in-flight request plus a resolved cache (generation-guarded against stale resurrection) across all 11 GET call sites; toggle POSTs seed the cache from their response; the analytics check keeps its AbortSignal semantics by racing the shared promise. Side-effect fix: the old `tabs.js` cache was never invalidated (`invalidateFeatureCache` had zero callers), so toggling a feature needed a reload before tab gating saw it.
- Code-split was measured, not guessed: tab renderers were already lazy; the 7 post-auth modules (~145 KB raw) stay eager because they gate first-paint composer controls; `data_chart.js` stays statically imported (making it async would risk the Save-chart row for ~1%). The real split is the 3.2 MB of vendor libs behind first use.
- Measured in real Chromium (Playwright, CDNs blocked, same probe before/after): static-only 63 requests / 6,373,777 B, heap 15.35 MB → 60 requests / 784,718 B, heap 9.54 MB; full-stack (backend up, logged in) 87 requests / 6,550,778 B, 7× `/api/features`, heap 17.36 MB → 78 requests / 861,763 B, 1× `/api/features`, heap 9.54 MB, 0 console errors; the −9 requests are exactly −4 vendor, −6 features, +1 `features.js`. A plain-text chat fetches no vendor lib; mermaid/KaTeX render on demand. DCL is not claimed as a win (1,296 ms before vs 1,619–2,085 ms after across runs on this contended VM — the survey's identical-code run was 2,407 ms; transfer bytes, request count, and heap are the hard metrics). Fonts are now ~half the first load (~430 KB of 862 KB, woff2 already compressed) — subsetting is out of scope.
- New tests: 18 in `tests/test_opt8_frontend_perf.py` (live gzip server: sizes, no-store index, 304, PNG untouched, small files identity; lazy tags/loaders; logo 256×256 RGBA; single `/api/features` call site; shared-getter use by all 12 callers; `start.py` wiring). Updated `tests/test_stab8_vendor_libs.py` (eager vendor refs 8 → 4 + lazy contract), `tests/test_startup.py` (frontend served by `serve_frontend.py`), and the `verify_rich_chat_replies` e2e check (see below). Neighbours: 101 passed / 1 failed (the `test_startup` assertion on the old `http.server` contract, updated in-batch) → 28/28 on re-run, 28/28 again after the rebase. All 9 tab surfaces load in the browser sweep (Work, Create, Knowledge, Library, Settings, Home, Chat, picker → Agents, picker → New Chat tab), 0 console errors, 0 failed requests. The two mermaid/math e2e checks pass (11 PASS). Ruff: zero findings on the new/changed Python files; `start.py` has 11 pre-existing findings, unchanged (HEAD 11, worktree 11). Counts unchanged (729 Implemented / 4 Partially / 0 Not implemented). No push attempted.
- One real behaviour change caught by verification and fixed in-batch: `verify_rich_chat_replies` simulates "mermaid unavailable" by nulling `window.mermaid` and expects the preview to fail — with lazy loading the loader re-fetches the lib and the preview succeeds instead. The check now simulates the failure the way it really happens (blocking the `mermaid.min.js` fetch), and the retry-in-place half still passes. The first `test_startup` fix attempt also caught a real test bug of mine (`assertIn` on a list of path elements — the element is a full path, not the bare name).
### Phase 2B batch OPT-9 (2026-12-08) — leftovers (ruff, JSON-store race, pins, P2-5/P2-6, B904, scan_text, keyboard gap)

- Ruff `tests/` remainder falls from 1,386 to 490 errors (167 files, +772/−1,121) with safe fixes only: the `--fix` pass (import sorting, unused-import removal, pyupgrade) plus small hand-reviewed manual classes — E741/E712/E722/B007 renames and truthiness fixes, B905 (`strict=False`), 22 pathlib conversions, 35 ignored-return cleanups, 7 `contextlib.suppress` conversions, B017 pinned to pydantic `ValidationError` (proven by construction), 3 Playwright-callback lambdas converted to named defs, 18 `subprocess.run` calls given explicit `check=False` (every site inspects the result itself — one even asserts `returncode == 1` — so `check=True` would be wrong), and 7 dead redefinitions deleted after human reads (a fully-subsumed duplicate class block in `test_document.py`, a stale contradictory `test_show_first_words_flagged`, a byte-identical duplicate test; collection of the three files is 203 tests before and after). The 490 that remain are all recorded LEAVE with reasons: ARG002/ARG005 (required signatures), SIM117/PLW0108/B023/PLR0917/PLR0912 (per-site judgement), PLW2901 (deliberate in-place normalisation), TRY002 (test doubles), PLW0603 (required `global rag` rebind), PLR0911. No new per-file-ignores, no blanket noqa. Verified: plain collection 3,633 tests, 0 errors; auto-fix validation 637 passed across the 15 most-touched files; manual phase 798 passed, 7 skipped, 0 failed across 34 affected files.
- The JSON-store concurrent-writer race is fixed: new `mainfiles/backend/json_store.py` (per-path lock + `fcntl.flock` on a `<path>.lock` sidecar + read-modify-write inside the lock, unique tmp + fsync + `os.replace` + dir fsync) now backs `ApprovalQueue`, `PhoneApprovalStore`, and `deep_routes._breaker_level` (the worst of the three — plain `read_text` + `write_text`). The old pattern lost 158–172 of 200 enqueues under a concurrent workload; the fix loses 0, proven by 8 new regression tests (`tests/test_opt9_json_store_race.py`, threads × processes). Public signatures unchanged; OPT-5's phone token ordering untouched.
- Startup extension failures are now visible instead of log-only: every skipped registration is recorded in `main.py::EXTENSION_REGISTRATION_SKIPPED` and surfaced in `/health` as `extensions.skipped` (name + truncated error; a skipped extension does not flip health to degraded — startup still never fails on a broken extension). Two new tests force a registration failure and check it appears by name while startup stays healthy.
- Pinned and recorded: `defense.scan_text` keeps its 16-char `password:` minimum (short passwords in notes are a deliberate storage choice with no in-app password-manager alternative; the guard exists for machine-credential pastes) with a pin test (14-char allow, 16-char block); ARCHITECTURE.md §13.2's endpoint pin is verified at 584 live routes == 584 rows and is now script-checkable via an `endpoint_rows` count in `scripts/count_docs_numbers.py`; ARCHITECTURE.md §6.9 documents which ownership layer to use (P2-5 recorded, not unified — per-domain claim modules, SQL scope helpers, and `permission_policy` answer different questions); `scripts/audit_duplication.py` ruff errors fixed; the vote-endpoint 409 raise is now `from None` (B904). `quality.sh` was already fixed in batch 14 (proxy-var unset) — re-verified, no edit.
- Analytics Activity chart is labelled for assistive tech: the `.abar-chart` container has `role="img"` plus a computed `aria-label` summary ("Activity chart, N days, M requests in total, most on YYYY-MM-DD with K"); the bars stay non-tabbable (14 tab stops would be noise) and the details/summary table stays the full text alternative; the browser check is extended. Real-Chromium verification is pending a browser-capable run (steps + probe in `~/workspace/sangam-optimise/opt9/`).
- Coverage tooling proven on a subset (`test_opt9_json_store_race.py --cov=mainfiles/backend`, 8 passed; `json_store.py` 88%, `phone_approval.py` 87% on the subset) — no full re-measurement attempted; the Oct-7 66.27% baseline stays labelled dated. Re-verified at close: mutmut still not installed, 9 PNG baselines still local-only, diagram validation present, non-DB `json.loads` sites still 133. Counts unchanged (729 Implemented / 4 Partially / 0 Not implemented). No push attempted.
- Rebase note: `integration/full-program` was still at `0dc7a44` at final check, so there was nothing to rebase onto (OPT-5 still uncommitted in the main tree; OPT-6/7/8 committed but unmerged). The item-3 refactor of `deep_routes.py` / `phone_approval.py` must be three-way merged against OPT-5's phone token-ordering changes at merge time, keeping both, then re-run the race tests plus `test_deep_teams.py` and `test_stab14_phone_roundtrip.py`.

### Phase 2B batch OPT-4 (2026-12-07) — recall/RAG cost + grade recalibration (F-OPT6)

- Recall/RAG no longer pay ChromaDB's per-call embedding cost: new `mainfiles/backend/embeddings.py` holds one process-wide tuned `ONNXMiniLM_L6_V2` subclass (session created once — the stock `DefaultEmbeddingFunction` rebuilt it per call, ~290 ms — dynamic batch-max padding instead of fixed 256 tokens, `intra_op_num_threads=2`, per-text LRU cache of 1024 entries; env `SANGAM_EMBED_THREADS` / `SANGAM_EMBED_CACHE_SIZE`, 0 disables the cache). Queries pass precomputed vectors (`query_embeddings=`), saves/indexing pass `add(..., embeddings=...)`, in `memory/retrieval.py::recall`, `memory/store.py::save_memory`, and `rag.py::index_document` / `retrieve_relevant_chunks` / `retrieve_hybrid_chunks`. The vectors are the same model and math (max |stock − tuned| = 6.3e-09), so top-k results are unchanged on the survey fixtures. If the tuned embedding fails or a collection rejects the precomputed vector for any reason, the call falls back to the stock `query_texts` / plain `add` path — the collection's own embedding function is authoritative, and a failure of the fallback propagates exactly as before (a custom EF passed to `get_collection` was proven unworkable first: ChromaDB 1.5.9 raises an embedding-function conflict for every existing default-EF collection, so the bypass needs no migration or reindex).
- Touches leave the recall read path (deferred, not removed): `recall()` stages due records via `store.queue_touch()` (the batch-4 throttle — first recall, else ≥1 h — factored into pure `_touch_due()`) and one batched `col.update` flushes them 5 s after the turn, off the `memory_recall_ms` stage and past TTFT. `touch_memory` stays the immediate-write API; `flush_pending_touches()` is awaitable. The access signal is preserved (`scoring.access_boost` and the `should_prune` "never recalled" guard still feed on it); a process exit inside the 5 s window loses that hour's touches (best-effort by design).
- Retrieval grades are recalibrated with a keyword-overlap floor: `grade_results(results, threshold, query)` now requires `strong` to have top score ≥ threshold AND the top-scored result covering a strict majority (> 0.5) of the query's content terms (`hybrid_retrieval.query_term_coverage`). The hybrid score's keyword component is BM25 max-normalised per call, so one generic shared term maxed it and "zebra-striped quantum widgets" graded `strong` (0.6365) on an unrelated teal-widgets doc; with the floor it grades `weak` (coverage 0.25) while on-topic queries (`teal widgets` 0.7312, `photosynthesis` 0.6861, `red foxes` 0.7876) still grade `strong` with identical scores and top files. The floor changes only the grade label — ranking, returned results, and retry inputs are untouched; stopwords-only queries skip the floor; the `llm_grade` override path is untouched.
- Measured on the survey fixtures (same bench scripts, 500 memories + 300 chunks, 8 memory + 4 RAG queries, 3-run median; same-day BEFORE at HEAD `e568968`): recall medians 326–427 ms → 7.4–139.2 ms cold (4.3–96.3 ms cache-on), RAG 374–400 ms → 10.5–17.0 ms cold (6.4–12.0 ms cache-on); steady-state recall mean 398.2 → 9.4 ms (42×); `index_document` 484.3 → 4.9 ms per 2-chunk doc; live server first-text 466 → 52 ms plain, 823 → 57 ms file-attached, recall stage 427.1 → 10.8 / 400.7 → 7.8 ms, retrieval 384.8 → 1.9 ms. The cache saves only ~3.5 ms per repeated query — the session/padding bypass is the win, and cold numbers are reported alongside cache-on (never the cached number alone). Three survey diagnoses were corrected by measurement first: the "630–760 ms embedding call" is session recreation + fixed padding, not the ONNX run (raw tuned forward ~3.5 ms); the "zero-overlap" zebra query shares one term (`widgets`); the 687 ms first-touch spike did not reproduce (single `update` 4–17 ms steady).
- New tests: 15 in `tests/test_opt4_recall_rag.py` (tuned-vs-stock identity + cache, fast path + TypeError/embed-failure/dimension-mismatch fallbacks, recall skips embedding when no memories, no write on the recall read path + one batched flush, grade matrix). Full suite reconciled in sixths + integration: **3,510 passed / 108 skipped / 0 unreconciled failures** (3,622 collected; +15 vs OPT-3 = the 15 new tests; the 4 in-split failures — workflow pause/resume + the 3 known artifacts — all re-proven standalone 3/3). Ruff: zero new findings vs HEAD on the 7 pre-existing touched files, new files clean. Counts unchanged (729 Implemented / 4 Partially / 0 Not implemented). No push attempted.
- Deliberately left: the deferred touch flush is best-effort (5 s window loss); no cross-encoder reranker; no reindex/migration; the grade floor is label-only (`weak` answers still shown with citations); the real-Chromium check still needs a browser-capable run — exact steps in `~/workspace/sangam-optimise/opt4/BROWSER_STEPS.md`; API-level verification is complete. Two real regressions were caught by verification and fixed in-batch: a 2-dim test collection with a patched `_embed` broke `recall` until the fallback was widened from TypeError-only to any rejection of the precomputed vector (D-OPT4-1 amended, +2 regression tests), and `test_recall_touches_access_stats` asserted the old immediate-touch contract (updated to the deferred contract).

### Phase 2B batch OPT-3 (2026-12-07) — startup + hot paths

- Startup is roughly twice as fast to import and half the memory: `import backend.main` 5.77–6.33 s → 2.84–3.05 s and idle RSS 339.6 MB → ~171 MB. litellm is deferred inside `providers/{anthropic,gemini,litellm_fallback}.py` (function-level import at the single `acompletion` site + PEP 562 `__getattr__`, so the existing `backend.providers.<module>.litellm.acompletion` patches keep working), chromadb is deferred in `rag.py` / `memory/store.py`, and the format libraries (pandas, openpyxl, docx, pptx, pypdf, pytesseract/PIL) are deferred in `document.py` via `__getattr__` + an explicit `_lazy()` helper — `__getattr__` alone does not serve bare global lookups inside functions, and the helper preserves the module's patchable surface (`OCR_AVAILABLE, PdfReader, PdfReadError, Image`-as-module, `Presentation, DocxDocument, pytesseract, pd, openpyxl`). Warm start (spawn → first `/health`) 14.80 s → 8.22 / 9.09 / 5.32 s across three post-fix runs; cold start 17.12 s → 13.08 / 24.30 / 14.15 s — cold-start variance is large, so the cold headline is not over-claimed.
- The first request after startup no longer pays the ~1.8 s FastAPI route materialisation: lifespan warms every `_IncludedRouter` (`effective_candidates()` + `effective_low_priority_routes()`, best-effort behind `hasattr` guards; lifespan 0.21 s → 2.07 s — the work moves, it is not removed). `/health` never blocks on Ollama: a background refresher task probes immediately and every 30 s and caches the status; `/health` serves the last-known value (initial `"unknown"`), same response shape. Two survey diagnoses were disproved by measurement: fresh-DB lifespan 10.94 s does not reproduce (init_db steps ~0.15 s) and the first-`/health` 1.8 s is not the Ollama probe (probe alone 70.7 ms) — it is FastAPI 0.141.1 lazy `_IncludedRouter` materialisation of ~580 routes.
- Chat turns read `user_preferences` once instead of six times: new `get_user_preference()` in `api_routes/common.py` caches on `request.state` keyed by user_id (`None` cached too) and returns a detached shallow copy — the first version used `db.expunge`, which silently broke a caller mutating the held row (caught by the S1 sixth run, fixed the same session). Chat send 17 → 13 statements, 147.4 → 124.6 ms median in-process; steady-state live TTFT/full turn are unchanged or better (run 3: TTFT median 188.3 ms vs 232.4 baseline, full turn 369.1 ms vs 401.1). Project import is one Core executemany instead of 2,000 ORM appends: in-process 193.1 → 57.0 ms (3.4×), live 672.4 → 245.1 ms (run 3); export unchanged; same rows, ids, ordering, and response.
- The lazy litellm import removed a hidden side effect that would have hung the first chat turn: importing litellm sets `TIKTOKEN_CACHE_DIR` to its bundled tokenizers dir, which ships the cl100k_base BPE every model uses. `context_manager._ensure_tiktoken_cache_dir()` now restores that pointer without importing litellm (via `importlib.util.find_spec`), called first inside `_get_encoding_for_model`. Proven live: run 3 ran with proxies stripped and no `TIKTOKEN_CACHE_DIR` set, and the first turn completed (4.2 s) instead of hanging on the unbounded BPE download. The first turn after restart is still slow in every post-fix run (2.5–4.2 s vs 1.5 s baseline) because the deferred imports land there — the expected lazy-loading trade. No API contract, response shape, or default changed; code-graph (OPT-1), agent loop (OPT-2), and recall/RAG (OPT-4) untouched.
- New tests: 5 in `tests/test_opt3_startup_hot_paths.py` (prefs read once per turn; import/export round-trip identical; startup serves `/health` within budget; app import defers heavy libs in a fresh subprocess; context manager uses bundled BPE without importing litellm). Full suite reconciled in sixths + integration: **3,494 passed / 108 skipped / 0 unreconciled failures** (3,607 collected; the 5 in-split failures all re-proven standalone — workflow pause/resume 3/3, code-graph drift 1/1, the 3 known artifacts 3/3). Counts unchanged (729 Implemented / 4 Partially / 0 Not implemented). No push attempted.
- Deliberately left: fresh-DB table creation unchanged (measured 0.15 s); no FastAPI downgrade; no route-count reduction; the tiktoken BPE download itself (unbounded, no timeout) remains the fallback when no cache and no litellm bundle exist; the real-Chromium check still needs a browser-capable run — exact steps in `~/workspace/sangam-optimise/opt3/BROWSER_STEPS.md`; API-level verification is complete. One verification-only note: the first after-probe run hung on the BPE download because the `/tmp/data-gym-cache` present at baseline had vanished (no VM reboot, cause unknown); the S5 first run also failed with "database or disk is full" because `/dev/shm` (794 MB tmpfs) filled with a leftover sixth snapshot — cleaned, re-run clean.

### Phase 2B batch OPT-2 (2026-12-07) — mock provider through the agent loop (F-OPT2)

- Agent runs, Code Agent runs, and Design Studio generation now work with the mock provider: `_llm_with_tools` branches first — when the resolved provider is `mock` and `TEST_MODE=1` + `SANGAM_MOCK_PROVIDER=1` are on (exactly the chat path's guard), it delegates to the new `MockProvider.complete_with_tools` and returns a duck-typed litellm `ModelResponse`; `_resolve_model` still raises for the mock when the flags are off, so the mock stays unreachable in production, and the live-provider path (key resolution order, litellm call, error shape) is byte-for-byte untouched.
- The mock's tool behaviour is scripted and deterministic (priority order): after a tool observation it returns a final answer (runs terminate in at most 2 model calls); an explicit JSON directive `{"tool": ..., "arguments": {...}}` in the task is emitted verbatim; the Design Studio task shape `Save the entry page at <path>` emits `write_file` with a canned responsive HTML page embedding the brief; verb heuristics cover `list_files` / `read_file` / `write_file` / `code_map` (arguments parsed from the task); otherwise a final text answer echoing the task. A tool is emitted only if the run offers it; `web_search` is deliberately not a heuristic (the live search path is dead in this environment — F-OPT7). Usage is reported as unknown (`usage=None`), never a fabricated estimate.
- Measured live on the survey fixtures (fresh server, mock on): agent run with a `list_files` tool call 0.03 s; code-agent write 0.47 s (approval parks, `POST /agent/approve/{id}` releases it, file on disk with diff, read-back confirms content); design generation 0.54 s (`designs/opt2-design/index.html`, preview fetch 200); cancel-mid-run (socket close while parked → re-run succeeds immediately; abandoned approval row ends `timeout` after the 120 s window); live-provider model with no key still fails with the exact old error in 0.01 s. Before: all three mock surfaces failed in ~0.02 s with `No API key configured for provider 'mock'`.
- New tests: 18 in `tests/test_opt2_mock_agent_loop.py` (policy units, `_llm_with_tools` routing incl. flags-off and live-path-unchanged, end-to-end loop with the real tool executor incl. approval-park-and-release and design generation). Full suite reconciled in sixths + integration: **3,491 passed / 108 skipped / 0 unreconciled failures** (3,602 collected; the 3 in-split failures are the known split-run artifacts, re-proven standalone 2/2 + 9/9). Counts unchanged (729 Implemented / 4 Partially / 0 Not implemented). No push attempted.
- Deliberately left: no server-side pause/resume endpoint for agent runs (cancel is the client-side SSE abort, pause is the approval park — an abandoned parked run resolves as `timeout` after 120 s, never hangs); no run-history recording for agent/code runs (F-OPT3, OPT-5); no research/search fix (F-OPT7, OPT-6); the UI model pre-check untouched (it passes the mock); the real-Chromium check (agent run, code-agent approve, design generate, Stop) still needs a browser-capable run — script + exact manual steps in `~/workspace/sangam-optimise/opt2/` (`browser_check.py`, `README.md`); API-level verification is complete.

### Phase 2B batch OPT-1 (2026-12-07) — code graph off the event loop (F-OPT1)

- Cold code-graph build no longer blocks the event loop: `ensure_fresh_graph_async()` serves a cached fresh graph at once, serves a stale graph at once while a single-flight background rebuild runs, and builds a cold graph in `asyncio.to_thread` (concurrent cold callers share one build; a cold call waits for an already-running background build instead of starting a second). All route call sites converted (`code_graph_routes.py`, `code_map_handler`, `POST /code-agent/code-map`, `/knowledge/code-map/change-impact` + `/analysis`, `/knowledge/code-map/refresh` via threadpool, `gather_edit_context_for_root` in the executor). Sync `ensure_fresh_graph()` semantics unchanged. Startup warms the graph in a background thread (off when `TEST_MODE=1`); build state + progress is `GET /code-graph/status`.
- Vendored/minified files are never indexed (the graph maps Sangam's own code): any `vendor/` directory pruned, `*.min.*` files, files over 1 MiB, and files with a line over 100,000 chars skipped (thresholds ~6x/100x above the largest/longest first-party source — 160 KB / 1,024 chars); skips counted in `stats`, never silent; extractor version bumped to `codegraph-v3` so the cache namespace changes.
- Chat render no longer fetches the 7.3 MB graph export: new `GET /code-graph/files` returns only the file list (~16 KB), `building` + empty list while the graph builds; `ensureKnownWorkspaceFiles()` fetches it instead of the export. `/code-graph/export` stays for the Knowledge graph viewer. §13.2 endpoint pin moves 582 → 584.
- Measured on the survey fixtures (same live server harness, contended VM): cold code-map 90.75 s → 10.70 s without warm-up (single 7.9 s build, loop free) and 0.17 s with startup warm-up; concurrent chat-history GET during a build 90.42 s → 0.03 s; first chat-render file list 0.06 s / 163 bytes while building, 0.01 s / 15,764 bytes ready (was a 102 s, 7.3 MB export fetch); warm code-map 0.13 s, warm export 0.47 s. Graph now 434 files / 5,364 symbols / 21,565 edges (was 441 / 11,441 / 32,768 — the difference is vendored third-party code); export 7,372,723 → 4,658,348 bytes.
- New tests: 10 in `tests/test_opt1_code_graph_off_loop.py` (vendor/minified/oversize/long-line exclusion + threshold grounding, cold build does not block the loop, stale-served-while-rebuilding, background single-flight + failure, code-map handler non-blocking, `/code-graph/files` lightweight/building-first, frontend fetch target). Full suite reconciled in sixths + integration: **3,472 passed / 108 skipped / 0 unreconciled failures** (3,584 collected; in-split 3,430 + INT 42; the 4 in-split failures are the 3 known split-run artifacts re-proven standalone 2/2 + 9/9 plus the §13.2 pin, fixed in-batch and re-proven 1/1). Counts unchanged (729 Implemented / 4 Partially / 0 Not implemented). No push attempted.
- Caught while verifying: a `threading.Lock` self-deadlock in the background-build coordinator (`request_background_build` read status while holding the lock) — found by the new single-flight test hanging, fixed with `RLock`. Ruff: new test file clean; `code_graph.py` 8 → 6 errors (complexity `noqa` per repo convention); `+3 TID252` in `code_graph_routes.py` (same tolerated relative-import pattern as the 19 already there; the `mainfiles/` lint pile of 2,906 stays with the dedicated OPT-9 batch).
- Deliberately left: the JS extractor's per-character masking cost is untouched (extraction is diffuse — slowest file 0.70 s, top-12 share 1.99 s of 6.95 s — no single-file win; the 7.9 s cold build is the floor without a scanner rewrite); no on-disk graph cache (in-process cache + warm-up is enough at seconds-scale); no 202-"building" response for code-map (the post-skip cold build is seconds-scale and off-loop, so the 200 contract is preserved); the real-browser chat-render check still needs a browser-capable run (HTTP-level verification done: file-list + chat GET timings above).

### Stabilisation batch 14 (2026-12-07) — deep verification (FINAL)

- Deep verification of the whole stabilised product, not just green counts: full `verify_app_smoke.py` now **155 PASS, exit 0** and full `verify_workspace_tabs.py` **377 PASS, 0 FAIL** in real Chromium against an isolated backend; fresh-DB walkthrough 30/30 and adversarial probe 41/41 (wrong-owner 404 everywhere, malformed JSON → 422, cancelled runs, offline provider, empty/error states). Four genuine regressions found by the verification itself and fixed in-batch, each with a regression test proven non-vacuous on a stashed baseline: (1) phone/hook store was stateless per call — HTTP issue→consume now shares one file store between the CLI and the server (`SANGAM_HOOK_QUEUE_PATH` / `SANGAM_PHONE_APPROVAL_PATH`, defaults under `mainfiles/history/`), proven live cross-process and by 4 new tests; (2) invalid `MASTER_KEY` answered 500 — now 503 with a pinned envelope naming the key, and `run_smoke.sh` generates a valid Fernet key per run; (3) an oversized continuation crashed the stream error path with an unbound `refusal_kind`/`finish_reason` (`NameError`, silent stream end, orphan chat never cleaned up) — both variables are now initialised at the top of `event_generator`; (4) the Projects tab rendered Open/Remove for every linked source twice (unified Knowledge list + per-kind lists) — both actions now live in the unified list only, per-kind rows keep the title as text plus Source settings and add forms; the duplicate About version line in Settings was removed the same way (the About section is the single home for version info). Batch-13 handover closed: `quality.sh` plain-`pytest tests/` collects clean (3,573 tests, 0 errors — proxy env vars unset + `tests/fixtures` excluded from collection); §13.2 route count pinned at 582; ruff on `tests/` re-measured at 1,386 errors, 0 new from this batch, recorded for a dedicated lint batch. Counts unchanged (729 Implemented / 4 Partially / 0 Not implemented of 733); no traceability changes. Full isolated suite reconciled in sixths + integration: 3,462 passed / 108 skipped / 0 unreconciled failures (3,573 collected; the 3 in-split failures are the known split-run artifacts, re-proven standalone). Coverage re-measurement against the 66% CI gate proved infeasible in one run on this machine (~11 tests/min under the isolated runner with `--cov`, ~2.6 s/test under plain pytest — a full tree would take ~2.6–5.5 h); the last measured whole-tree baseline stays the dated Oct-9 66.27%, and the 66% gate stands for CI (see RESUME.md). No push; work stays local.

### 2026-12-06 — 298-partials programme (programme close-out)

- Programme close-out (SG-0134, SG-0159, SG-0605, SG-0606, SG-0619): the 298-partials programme is complete — 294 of 298 Partially implemented rows flipped, final counts 729 Implemented / 4 Partially implemented / 0 Not implemented out of 733. SG-0134: every Implemented row now names an executed acceptance test (726) or carries an explicit recorded reason (3: SG-0120/0121/0138 are process rules with no runtime acceptance test), 0 unresolved — the acceptance-test coverage map (`docs/planning/ACCEPTANCE_TEST_COVERAGE.md`) and feature inventory (`docs/planning/FEATURE_INVENTORY.md`) are regenerated at the final counts and verified to agree with traceability exactly. SG-0159: the benchmark re-run at HEAD under the 512 MiB process address-space cap passes streaming 25,000 messages (p50 1,185 ms, peak RSS 320 MiB) and buffered 10,000 (peak RSS 363 MiB, passed on re-run after one flaky MemoryError at the cap); buffered 25,000 exceeds the cap (MemoryError, re-confirmed) and the production history route streams in 64 KiB chunks; physical low-memory hardware and larger browser cases stay BLOCKED. SG-0605/0606: the complete feature→specification mapping and implemented/partial identification at the final counts, with the 4 remaining Partial rows mapped to their dispositions (SG-0095 stays by re-decision; SG-0184/0189 need a live provider account; SG-0676 needs a live real-time voice engine). SG-0619: the final implementation report (`docs/planning/FINAL_IMPLEMENTATION_REPORT.md`) — counts progression 435/298/0 → 729/4/0, per-batch table with commits and suite evidence, blocked list, deliberate residuals, follow-ups — generated from git log + traceability counts + RESUME/CODEX, every number cited to its source. Full isolated suite reconciled in quarters + integration 3,280 passed / 108 skipped / 0 failed (3,276 + 4 new structural tests). No push; work stays local.

### Stabilisation batch 12 (2026-12-07) — toolkit: memory / diagram / council

- Memory recall gains a pure-function temporal factor (`memory/retrieval.py::score_memory_candidates` + `temporal_factors`): near-duplicate fact groups (content-word Jaccard ≥ 0.25) rank the newest instance current and demote older members ×0.5 for current/neutral queries, never for past-intent queries; a member is demoted only when ≥ 60 s older than the group's newest (records created within the same minute are effectively simultaneous — this guard was added after the full suite caught a real regression in the batch-4 recall fixture, pinned by a new test). Fixture eval (`tests/data/memory_recall_eval.json`, 10 memories / 7 queries, no model calls): baseline recall@3 7/7, recall@5 7/7, top-1 4/7, MRR 0.786 → shipped 7/7, 7/7, 6/7, 0.929, no recall regression. The entity signal as a parallel third fused rank was tried and REJECTED on the fixtures (0.5/0.3/0.2 blend MRR 0.762, worse than baseline; a third RRF rank is vacuous since the rerank blend ignores RRF scores) — the pre-existing additive entity boost stays. Batch-4 bounds untouched (register A15).
- Diagram IR validation gains 8 fixes in `diagram_ir.py`: architecture `unpinned-measured` parity, `self-loop`, duplicate sequence-message / workflow-transition ids, typed-id format checks, `bad-evidence-ref` shape validation, measured overlap (WxH px + suggested move), `clipped` vs canvas (default 800×600), `low-contrast` (WCAG ≥ 3.0); non-numeric coordinates now report `off-grid` instead of raising. `/diagrams/verify` gains optional `canvas` and `background` params (register A16).
- Science skills gain five Sangam-native sections: Fisher design principles ("Design before collecting") + units/uncertainty reporting in `data-analysis`; PRISMA-style reconciled screening counts + DOI-record triangulation in `science-lit-review`; structured paper critique in `literature-review` (register A14 extended).
- Council gains `duo` / `triad` modes (`council_mode.py::deliberate(mode=...)`): duo = exactly 2 lenses, triad = exactly 3; a 1–1 duo tie is broken only by a pre-locked domain seat (verdict says so, minority report preserved), otherwise the tie stands; triad verdicts carry "Strongest argument per option" extracted deterministically from Round-2 "strengthen" sentences. `POST /api/teams/council/deliberate` gains `mode` (unknown mode or a panel size mismatching the mode → 422). Quick mode deliberately left (register A17).
- New tests: 32 in 4 files (non-vacuous: R4 stash → collection error, plus the same-minute test fails with the gap set to 0 s; R5 10/11 fail on baseline; R9 4/5 fail on baseline; R10 stash → collection error). Counts unchanged (729 Implemented / 4 Partially / 0 Not implemented of 733); no traceability changes. Full isolated suite reconciled in sixths + integration: 3,452 passed / 108 skipped / 3 failed — the 3 are the known split-run artifacts, re-proven standalone (`test_api.py` + `test_skill_discovery.py` 65/65) — reconciling exactly with the batch-11 baseline (standalone-pass 3,423 + 32 new tests = 3,455 = 3,452 in-split + 3 artifacts). One real regression caught by the first S2 run (batch-4 recall prefilter test) was fixed in-batch with the 60 s minimum-gap guard.

### Stabilisation batch 11 (2026-12-07) — toolkit sweep + test selection + audits

- Change-aware test selector `scripts/select-affected-tests.py` (stdlib + `backend.code_graph`): changed files → affected tests via `impact_analysis` callers, importers, and JS/CSS/docs/scripts rule mappings; deterministic sorted output, `--json` with per-test reasons and an explicit unmapped list, `--graph` cache validated with `check_freshness`. Demonstrated on the batch-10 diff (8 tests incl. both stab10 tests) and a synthetic set (exactly the 14 calling/referencing tests); two cached runs byte-identical. It supplements, never replaces, full-suite verification. The codebase-memory-mcp tool itself was trialled for real (v0.12.1, SHA-256-verified, indexed Sangam in 19 s) and REJECTED as dev tooling — its Smart CI returns `run_all` for Python and its impact query is unusable on the diverged history; only the selection idea was adopted (register A6).
- Skill-spec conformance audit (agentskills.io spec): `skills/verify.py` gains a `spec-identifier` check (Sangam's `id` is the spec's `name`; a present `id` must satisfy the spec name rule and equal the parent dir) plus `compatibility` (1–500) and `metadata` (str→str) checks; all 24 pack descriptions now carry a grounded "Use when …" clause (register A11). One batch-caused failure caught by the suite and fixed: curated-preview staging used a random temp dir name, so the new check failed every well-formed skill — `importer.py:_materialize` now stages into a skill-named subdir (also fixing the scan's skill name), pinned by 2 new tests.
- JS testing-best-practices audit: stdlib-only seeded property test for `jsonutil.loads_or` (round-trip / never-raises / type-mismatch; non-vacuous by mutant) and `pyproject.toml` `tests/**` per-file-ignores gain PLC0415 + E402 (`ruff check tests/` 4,272 → 1,376 re-measured; the remainder is recorded for a dedicated lint batch, not fixed here) (register A12).
- Science-skills gap audit: candidate-labeling discipline into `science-lit-review` and a "Challenge the conclusion" checklist into `data-analysis`, as Sangam-native skill text (register A14).
- Repomix local audit procedure `scripts/repomix_audit.sh` (repomix@1.19.0 pinned, packs to /tmp) + `scripts/sweep_dead_code.py` (register A13); fresh sweep: 4 dead top-level definitions deleted with proof (`code_graph_queries._lexical_score`, `providers/registry._get_settings`, `ratelimit_redis.RateLimitResult` + its dataclass import, `api_routes/devqa_routes._payload`), plus one dead helper in the batch's own new selector; duplication audit re-run with no diff. Full re-sweep of all 89 reference projects dispositioned (5 adopted this batch, 2 batch-10 re-confirmed, 3 deferred to batch 12, 3 already adapted, 10 duplicates, 55 product/scope, 3 AGPL, 8 dead URLs).
- New tests: 29 in 6 files (non-vacuous: 15 fail on the stashed baseline plus the selector collection error; the `loads_or` property test is proven by mutant). Counts unchanged (729 Implemented / 4 Partially / 0 Not implemented of 733); no traceability changes. Full isolated suite reconciled in sixths + integration: 3,419 passed / 108 skipped / 4 failed — the 4 are the known split-run artifacts, re-proven standalone (`test_api.py` 56/56 + `test_skill_discovery.py` 9/9; `test_sg0654_browser_progress` 7/7) — reconciling exactly with the batch-10 baseline (standalone-pass 3,394 + 29 new = 3,423 = 3,419 in-split + 4 artifacts).

### Stabilisation batch 10 (2026-12-07) — UI polish + gates

- 768px pass + 390px check in real Chromium: new `tests/e2e/verify_responsive.py` renders 29 surfaces plus the project-delete dialog at 1280/768/390 (dark + fresh light render) and checks overflow, out-of-viewport elements, 24px tap targets, WCAG AA contrast, missing content, and dialog fit — 30/30 PASS. Five layout breaks fixed: Agents Hub run-mode select sticking out to 433px at 390px, image-gen row overflowing to 543px, bare security selects 22px tall, native file inputs 21px tall, chat citation link 23px tall. Token adoption: four new radius tokens (`--radius-4/10/12/pill`) with 52 value-identical adoptions (before/after computed-style probe: `.msg-agent-badge` 999px and `.clarification-card` 10px identical); send/stop and edit buttons now use the `.hidden` class; 27 `flex:1` inline styles become `.flex-1`; seven fixed-width inline styles become named classes. New deterministic design-slop checker `scripts/design-slop-check.py` (rules SLOP-01…SLOP-07, exit 0/2/1, `--json`, stale-waiver detection, 13 waivers; 0 FAIL, 1 documented WARN) and the seven-item UI finish gate (`docs/planning/UI_FINISH_GATE.md`, enforced in `tests/test_stab10_ui_finish_gate.py`; `review-checklist` skill 1.1.0). Contrast fixes from the checker: home-card button text (ratio 1.42), dark/light `--text-tertiary`, dark `--danger` family, provider-tag text as a 50% color-mix toward `--text-primary`. One neighbour-caught regression fixed in-batch: the `.hidden` conversion had missed the workspace stop button's inline `display:none`, so Stop never appeared (fixed in the product and in the `verify_workspace_tabs.py` fixture, plus one pinned tertiary colour updated to the new token value). New tests: 17 (non-vacuous: slop checker exits 2 with 81 FAIL on the baseline; responsive checker fails with the 7 real breaks; 5 of 17 new tests fail on the baseline). Counts unchanged (729 Implemented / 4 Partially / 0 Not implemented of 733); no traceability changes. Full isolated suite reconciled in sixths + integration: 3,391 passed / 108 skipped / 3 failed — the 3 are the known split-run artifacts, re-proven standalone (`test_api.py` 56/56, `test_skill_discovery.py` 9/9) — reconciling exactly with the batch-9 baseline (3,374 + 17 new tests = 3,391). Full `verify_workspace_tabs.py`: 377 PASS, zero uncaught browser errors. (A runtime restart killed the first sixths loop mid-sixth-5; sixths 5+6 were re-run fresh on a regenerated split verified identical.)

### Stabilisation batch 9 (2026-12-07) — dead-code removal + small fixes

- Deleted 20 dead top-level definitions (22 files, 16 insertions / 177 deletions), each verified by two independent sweeps (repo-wide word-grep + Repomix 1.19.0 pack) to have zero callers: the `get_rate_limit_middleware` factory (live `RateLimitMiddleware` stays), `try_acquire_upload`, `stop_mdns`, `utcnow_iso`, `get_request_id`, `cassette_dir` (+ orphaned `ENV_DIR`), `get_template` (+ orphaned `_CATALOGUE_BY_ID`), `provenance_owner_matches`, `clear_override`, `get_config_summary`, `reset_fallback_chain`, `filter_inaccessible` + `get_inaccessible_count` (+ now-unused `Any` import), `classify_test`, `model_capabilities_from_flags`, `list_templates`, `latest_package`, `wordlist_size`, `slow_tool_promotion`, `join_chunk_gaps`, `list_aliases`. Two survey-flagged names were KEPT after correction: `HookApprovalRow` / `PhoneApprovalTokenRow` are live since batch 6 (startup registration, Alembic `668a2ccbe121`, batch-6 table tests). Reduced motion is now one `@media` block with the winning `.001ms` values (iteration-count 1, `scroll-behavior: auto`, sidebar/scrim `transition: none`); the live `body[data-reduce-motion]` attribute rule the survey missed was harmonised from `0.01ms` to the same `.001ms`. `security.py` comment fixed: Fernet is AES-128-CBC with HMAC-SHA256, not AES-128-GCM. New tests: 7 in `tests/test_stab9_dead_code.py` (non-vacuous: 5 of 7 fail on the stashed baseline). Verified in real Chromium (computed styles, 12/12 — before/after probe shows the media mechanism unchanged and the attribute mechanism moving 0.01ms → 0.001ms, both effectively zero). Counts unchanged (729 Implemented / 4 Partially / 0 Not implemented of 733); no traceability changes. Full isolated suite reconciled in sixths + integration: 3,374 passed / 108 skipped / 3 failed — the 3 are the known split-run artifacts, re-proven standalone (`test_api.py` 56/56, `test_skill_discovery.py` 9/9) — reconciling exactly with the batch-8 baseline (3,478 + 7 new tests = 3,485). Full `verify_workspace_tabs.py`: 377 PASS, zero uncaught browser errors (first run aborted on a stream-frame timing check, p95Gap 83.4ms vs ≤50ms; re-run clean with no code change — a timing flake, no streaming code touched).

### Stabilisation batch 8 (2026-12-07) — vendor the CDN libraries for offline first load

- All five rendering libraries are vendored verbatim under `mainfiles/frontend/js/vendor/` (71 files, 4.5 MB) and `index.html` points at local paths — no CDN origin remains in the shipped frontend: marked 15.0.7, DOMPurify 3.2.4, highlight.js 11.11.0 (+ 4 theme CSS files: github-dark/github at 11.11.0, atom-one-dark/nord at 11.9.0), KaTeX 0.16.9 (JS + CSS + 60 font files), Mermaid 10.6.1. `markdown.js` drops both CDN origins from the injected CSP (`script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; font-src 'self' data:`); the service worker drops its CDN patterns and bumps its cache to `sangam-v3`. New `scripts/vendor_manifest.json` (SHA-256 per file) + `scripts/vendor_frontend_libs.py` (`--check` / `--download` / `--refresh`); new tests: 9 in `tests/test_stab8_vendor_libs.py` (non-vacuous: all 9 fail on the stashed baseline). Verified in real Chromium with the CDNs DNS-blocked (direct fetches fail, control fetch succeeds): before, all 8 CDN requests fail and markdown renders as escaped plaintext; after, 10/10 checks pass — highlighting, KaTeX math, Mermaid SVG on Preview click, and DOMPurify stripping live `onerror`/`script`/`javascript:` payloads, with zero CDN requests. Found and fixed in this batch: highlight.js ships no top-level `dracula.min.css` at either version (only `base16/dracula`), so the old `dracula` theme entry never worked and is removed; the duplication-audit scanner now excludes `js/vendor/` (minified bundles reuse single-letter names); the isolated-test runner now copies the vendor tree + manifest into its snapshot (S6 first failed 5 new tests on files missing from the snapshot); a batch-7 leftover in `verify_workspace_tabs.py` (stale 'The preview file is missing' expectation, proven on the baseline) now pins the batch-7 404 wording. The `main.py` server CSP keeps `cdnjs` deliberately — it also governs user-authored design previews. Binary-file note for a future push: the 60 KaTeX fonts (`js/vendor/katex/fonts/`, 1.0 MB) are not pushable via the connector snapshot route (UTF-8 only) and must be restored with `vendor_frontend_libs.py --download`. Counts unchanged (729 Implemented / 4 Partially / 0 Not implemented of 733); no traceability changes. Full isolated suite reconciled in sixths + integration: 3,367 passed / 108 skipped / 3 failed — the 3 are the known split-run artifacts, re-proven standalone (`test_api.py` 56/56, `test_skill_discovery.py` 9/9) — reconciling exactly with the batch-7 baseline (3,469 + 9 new tests = 3,478). Full `verify_workspace_tabs.py`: 377 PASS, zero uncaught browser errors.

### Stabilisation batch 7 (2026-12-07) — one error shape + one owner-denial policy

- One error shape (D-STAB7-2/D-STAB7-3): `http_error_body` is now the single error constructor (the 500 middleware path and the validation handler are rewired onto it); validation `detail` is the string `"Request validation failed"` with the field-error list at `error.details.errors`; dict details honour `message`/`error` → `error.message` and string `code` → `error.code` (file-delete 503 now carries code `file_cleanup_pending`; security-report 422 keeps `error.details.unvalidated`). Whole-response failures that were bare-200 `{"error": ...}` bodies are now HTTP errors: `/compare/synthesize` and `/chat/repair-structured-output` transport failures → 502, code-graph query errors → 400/404/422 at the route boundary (ambiguous symbol 422 with `candidates`, not found 404, invalid regex / bad direction 400), non-integer `depth` on `/code-graph/trace` → 400 instead of 500. Per-leg/per-item errors stay 200 inside their items.
- One owner-denial policy (D-STAB7-4): wrong-owner now answers 404 with the missing-object message at all 8 sites (files/chats/generated-media/media/memory/design claims, design serve, chat delete) — a wrong-owner id is indistinguishable from a missing id. Kept exceptions: ownerless-legacy chat delete stays 403 "Chat is legacy; claim it before deleting it"; permission denials where the caller already knows the object exists; the agent-tool "Design belongs to another account" string. Frontend: `design-studio.js` 403 branches → 404 with "Design not found. It may belong to another account…" wording.
- New tests: 27 in `tests/test_stab7_error_shape.py` (20 fail on the stashed baseline — non-vacuous). Old-contract tests updated, including two the full suite caught (`test_auth` weak-password message, `test_batch13_writing_council_graph` code-graph impact 404). Counts unchanged (729 Implemented / 4 Partially / 0 Not implemented of 733); no traceability changes. Full isolated suite reconciled in sixths + integration: 3,356 passed / 108 skipped / 5 failed — 3 proven split-run artifacts re-proven standalone in this batch (`test_api.py` 56/56, `test_skill_discovery.py` 9/9) and 2 batch-caused test updates re-proven (171 passed), reconciling exactly with the batch-6 baseline (3,442 + 27 new tests = 3,469).

### Stabilisation batch 6 (2026-12-06) — robustness

- Guarded every unguarded `json.loads` on database-stored JSON (45 sites) behind the new `backend/jsonutil.py::loads_or` helper: corrupt/legacy rows now degrade to an empty default on read/list views, fail that one read with a named 422 where the corrupt blob is the content, or fail the run with a named error — a corrupt attachment listing never kills an SSE stream mid-response, and a corrupt workflow definition raises `WorkflowError` instead of a 500.
- Malformed (non-numeric) or negative `Content-Length` on uploads now returns 400 before any body bytes are read; oversize stays 413.
- `hook_approvals` and `phone_approval_tokens` are now created at startup and by new Alembic revision `668a2ccbe121` (single head; 82 tables) — the tables their modules declare are no longer missing on a fresh database.
- Counts unchanged (729 Implemented / 4 Partially / 0 Not implemented of 733); no traceability changes.

### 2026-12-06 — Stabilisation batch 5 (chat history pagination, P1-2)

- Chat history is paged (D-STAB5-1–D-STAB5-7). `GET /chats/{id}` takes `limit` (default 200, clamped 1–200 by the `PaginationParams` rule) and an exclusive `before=<message_id>` cursor — no `before` returns the latest page, chronological within the page; `message_count` is the total, `history_revision` the full-history revision, `has_more` whether older messages exist. Limit/offset was rejected: offset counts from the oldest message while the chat view needs the latest page, and a cursor does not shift under concurrent appends. There is no `limit=all` escape — a whole-history read pages with cursors, or uses the streaming JSON export. The history revision is now one aggregate query (`SELECT COUNT(*), group_concat(id, char(0) ORDER BY id) FROM messages WHERE chat_id = ?`, SQLite 3.45.1 aggregate `ORDER BY` probed deterministic) instead of loading every message id into Python — the digest is byte-identical to the old id-list hash (same canonical string), still changes exactly on add/delete and never on in-place edits (regenerate, feedback, tool-call retry never changed it either — there is no `Message.updated_at`), and the scan ran up to 3× per stream turn (start, `advance_chat_history`, after save). The frontend opens on the latest page with an explicit "Load older messages" button (scroll position preserved across prepends, verified in Chromium); Find searches loaded messages only and says so; comparison pages through the whole history deliberately. Measured on 1,000/25,000-message fixtures (`test-results/stab5-bench.py`, before/after JSONs): revision read 17.2/221.9 ms → 8.8/44.2 ms, traced peak 275 KB/5.8 MB → 50 KB/674 KB; history read 201/3,931 ms → 64/105 ms for the tail page, traced peak 3.1/72 MB → 0.8 MB, response 0.53/13.2 MB → 0.11 MB; stream turn on the 25k chat 807.6 ms → 262.4 ms. Two findings from verification: the survey's `max(updated_at)` suggestion is unavailable (no such column) and the stream path never re-read full history for context (payload only), so the stream win is the revision cost alone. One batch-caused neighbour failure was found and fixed in the batch: `test_get_chat_not_found` calls `get_chat` positionally, so the new query params moved after `db`/`current_user` in the signature. One test pinned the deliberately-replaced contract and was updated with reasoning: `test_db_hot_paths_query_profile` part (c) asserted the GET returns all 1,000 messages — it now pins the page (200, `has_more`, total 1,000) plus a full paged walk (5 statements, ~22 ms; walk ~96–124 ms), with a warm-up GET first because the first call to the route costs ~1,030 ms even on the stashed baseline (1,081 ms) while steady state is ~21–26 ms — the pre-existing first-call warm-up, not a batch regression. Non-vacuous: 8 of the 12 new tests fail on the stashed baseline. Counts unchanged: 729 Implemented / 4 Partially implemented / 0 Not implemented out of 733. Full isolated suite reconciled in sixths + integration: 3,309 passed / 108 skipped / 3 failed, all 3 the known split-run artifacts re-proven standalone in this batch (`test_api.py` 54/54, `test_skill_discovery.py` 9/9), reconciling exactly with the batch-4 baseline (3,408 + 12 new tests = 3,420).

### 2026-12-06 — Stabilisation batch 4 (memory recall + RAG retrieval performance, P1-1 + P1-9)

- Memory recall and RAG hybrid retrieval are bounded by term relevance instead of the 500-row pull (D-STAB4-1–D-STAB4-6). `recall` now skips the ONNX embedding when the calling account has no in-scope memories — a cheap scoped existence probe (`collection.get`, ids only, limit 1, same `where` as the query) runs before the embedding, after the existing whole-collection `count() == 0` check (kept first). The keyword pool is fetched through a `where_document` prefilter (`hybrid_retrieval.keyword_where_document`, at most 32 non-stopword terms × 3 case variants: lowercase, Capitalised, UPPER), so full documents are fetched only for records BM25 can score > 0; a stopwords-only query skips the pool fetch, and a prefilter that matches nothing falls back to the unfiltered scoped pool. The 500 cap stays only as the degenerate-case bound — a small-multiple cap was rejected because Chroma `get` returns insertion order, so it would keep the oldest rows and silently drop keyword-only hits in newer rows. `retrieve_hybrid_chunks` gets the same prefilter; the vector-only stream path (`retrieve_relevant_chunks`, already capped at `min(top_k, 50)`) is unchanged — the survey's claim that the hybrid path runs on the stream path was wrong; its live caller is the workflow retrieve node. `touch_memory` is throttled, not removed: first recall always touches (preserving the `should_prune` "never recalled" guard), later touches at most once an hour (`TOUCH_MIN_INTERVAL_SECONDS = 3600`, judged from the record's own fetched metadata), so steady-state recall performs no Chroma writes; `access_count` / `last_accessed` are hour-granular, not per-turn exact. Measured on a 300-alice + 200-bob memory / 300-chunk fixture (`test-results/stab4-bench.py`, before/after JSONs): empty-account recall 343.7 ms → 0.9 ms median; pool rows fetched 300 → 6 (rare-term query) / 3 (`github`); pool fetch 15–19 ms → 2.5–4.1 ms; steady-state repeated recall 400.7 ms → 375.0 ms mean with the top record's `access_count` going 10 → 1; populated-account recall and hybrid RAG stay embedding-dominated (~300–400 ms) and flat within run-to-run jitter. Recall quality is unchanged: before/after top_k identical on all 8 memory + 4 RAG fixture queries (run1 and run3), including adversarial mixed-case plants (`GitHub`, `iPhone`) — the vector side is case-insensitive and rescues them. Known limits recorded in code + ARCHITECTURE.md: ChromaDB 1.5.9 `$contains` is case-sensitive (`PRAGMA case_sensitive_like = ON`), so a mixed-case-only occurrence can be missed by the keyword side when it is also outside the vector pool; each `$contains` is a fulltext-table scan, so prefilter cost grows with total collection size. Two neighbour failures in this batch were proven unrelated to the change: `test_generation_concurrency_429_and_release` passes standalone (split-run artifact), and `test_ttft_and_stage_timings_on_real_stream_route`'s ~2.28 s median under load was ambient CPU load from a concurrent background probe — re-run on the fixed code gives median 297.6 ms vs baseline 291.6 ms, and both fail only the `first_text_ms` ±100 ms agreement check (the known TTFT timing flake). Counts unchanged: 729 Implemented / 4 Partially implemented / 0 Not implemented out of 733. Full isolated suite reconciled in sixths + integration: 3,296 passed / 108 skipped / 4 failed, all 4 proven split-run artifacts standalone (`test_api.py` 54/54, `test_skill_discovery.py` 9/9, `test_db_hot_paths_query_profile` 1/1), reconciling exactly with the batch-3 baseline (3,394 + 14 new tests = 3,408).

### 2026-12-06 — Stabilisation batch 3 (secret redaction unification, P0-3 + P1-7)

- One canonical secret-pattern set (D-STAB3-1/D-STAB3-2): `llm.sanitize_error` drops its private 10-pattern list — which missed GitHub/AWS/Slack/Hugging Face/GitLab tokens, JWTs and private keys, and whose Bearer pattern never matched (a raw string with a doubled backslash) — and delegates to `response_events.redact_secrets`; the opt-in `hooks.redact_sensitive_hook` drops its 4-pattern list and does the same (dict-key masking unchanged). The two generic 40+-char catch-alls are dropped, not narrowed: a bare long base64/hex run is not attributable to a credential, and redacting it destroyed diagnostic value — git SHAs, SHA-256 and content hashes now survive, pinned by test. `memory/defense.py` mirrors the full canonical coverage as named `block` entries and now masks block matches in `redacted_text`, so a scan report cannot itself leak the secret. `contracts` keeps its own parity-guarded list deliberately (different `[REDACTED]` marker contract for the error envelope); `cassette.py` key-name matching stays separate by purpose. Honest narrowing, verified in code: the eval/compare routes were already shielded by `normalize_error`'s canonical redaction — the live leak was `chat_stream_routes.py:1970` (`sanitize_error(str(exc))` on the raw exception). Non-vacuous: on the stashed baseline the 5 new/changed tests all fail, and a per-shape probe proves the old code leaked 10/18 fake-secret shapes through `sanitize_error`, 12/18 through the hook, allowed 13/18 through `defense.scan_text`, and over-redacted all three hash shapes. Counts unchanged: 729 Implemented / 4 Partially implemented / 0 Not implemented out of 733. Full isolated suite reconciled in sixths + integration: 3,283 passed / 108 skipped / 3 failed, all 3 the known split-run artifacts re-proven standalone in this batch (`test_api.py` 54/54, `test_skill_discovery.py` 9/9), reconciling exactly with the batch-2 baseline (3,391 + 3 new tests).

### 2026-12-06 — Stabilisation batch 2 (P0 verify_workspace_tabs hang fix)

- The `verify_workspace_tabs.py` P0 hang is fixed (survey P0-2/P2-7): the inline Library race block now resolves fetches by URL instead of by index — `/prompts` first, then the two `/extensions` latest-first (the reverse-order test) — and each await is raced against a 30 s in-page timeout, so a future regression fails loudly instead of hanging forever (Playwright 1.64.0's Python `page.evaluate` takes no timeout option). The `\/` SyntaxWarning is fixed with a raw string. Fifteen further latent full-file failures were fixed as the full runs exposed them (team-catalog URL-keyed stub, council fixture capabilities, scoped Add-task locator, Compare enable-wait, bare-unroute fix, inline extensions-503 unroute, Hub model-list wait, exact Knowledge-sources heading, leaked dialog listener removed, heap SKIP guard, palette clock check in its own browser context, double ArrowRight to Teams, restoration `boot(clear=True)`, stream-frames gap-only retry). Two production fixes: the deletion dialog's hidden form was visible before its review loaded (`style.css` now scopes the rule with `:not([hidden])`, which had left the submit permanently disabled), and `tabs.js` `mountTab` bails when `#toolViewBody` is missing, like its neighbours (the suggestion Open path's fire-and-forget mount threw an unhandled rejection on shell-less pages). Full file: exit 0, 377 PASS, no SyntaxWarning, zero uncaught browser errors; non-vacuous (old index-based stub fails with 'templates section load timed out'). Counts unchanged: 729 Implemented / 4 Partially implemented / 0 Not implemented out of 733. Full isolated suite reconciled in sixths + integration: 3,280 passed / 108 skipped / 3 failed, all 3 proven split-run artifacts standalone (`test_api.py` 54/54, `test_skill_discovery.py` 9/9), reconciling exactly with the batch-1 baseline 3,283/108/0.

### 2026-12-06 — Stabilisation batch 1 (P0 Alembic chain repair)

- Alembic chain repaired (survey P0-1/P1-8): the duplicate revision `d4e5f6a7b8c9` (arena + message-media-json) and the fork at `e5f6a7b8c9d0` are linearized — arena re-issued as `fa40fdcf16c8`, agent_runs re-parented to `f6a7b8c9d0e1`, provider-keys re-parented to the new arena id — so `alembic heads` reports exactly 1 head (`ee0d4b2b6eb5`) and `alembic history` succeeds. The rename is safe: no database ever recorded a revision (empty `alembic_version`). New catch-up revision `ee0d4b2b6eb5` (autogenerated, hand-fixed to batch mode for SQLite) closes the ~67-table gap: `alembic upgrade head` on an empty DB now produces exactly the `create_all` schema (80 tables; table/column sets, NOT NULL/PK flags, indexes, FKs all match; a second `--autogenerate` is empty). Schema story decided (D-STAB1-1): startup `create_all` + ALTERs stays the live path, the Alembic chain is the verified mirror enforced by new `tests/test_alembic_chain.py` (3 tests, non-vacuous on the stashed baseline). Also fixed: `provider_keys` DDL to a table-level FK (migration only for `updated_at NOT NULL`; the live rebuild keeps it nullable — old DBs may carry NULLs), and the live-path gap `messages.response_time` added to `_add_missing_columns`. `DUPLICATION_AUDIT.md` §3 corrected (the chain exists; its revision count is now computed live). Counts unchanged: 729 Implemented / 4 Partially implemented / 0 Not implemented out of 733. Full isolated suite reconciled in quarters + integration: 3,283 passed / 108 skipped / 0 failed (baseline 3,280 + 3 new tests).

### 2026-12-05 — 298-partials programme (P0 clusters A–D)

- Cluster A (SG-0009/0010/0017/0021/0022/0028/0031/0032/0034): UI checks — 7 rows Implemented (SG-0010, SG-0031 stay Partial). Counts 442 Implemented / 291 Partially implemented.
- Cluster B (SG-0033/SG-0086): accessibility implementation portion — both rows Implemented; the physical screen-reader pass stays blocked. Counts 444 / 289.
- Cluster C (SG-0040/0041/0042/0043/0054): provider capability fixture/local portion — 5 rows Implemented (SG-0045 stays Partial: Agents Hub run-panel model picker still open); live hosted-provider acceptance stays blocked. Counts 449 / 284.
- Cluster D (SG-0113–0119 / SG-0122 / SG-0129 / SG-0130 / SG-0132 / SG-0134 / SG-0137): docs/process + licensing — 12 rows Implemented (SG-0134 stays Partial at the time of this entry — superseded by the programme close-out at the top of this file: SG-0134 is Implemented now). Reference inventory reviewed (17 reviewed / 47 mentioned-only / 30 not-reviewed); comparison matrix and reference assessment written ("Muse" recorded as unidentified); THIRD_PARTY_NOTICES.md created as the canonical notices file with a full dependency/license audit (SBOM: 26 pinned as then counted, 148 installed, no GPL-family — corrected 2026-12-07, batch 13: the generator missed bracketed extras, the true count is 28 ==-pinned + 1 range-pinned = 29); adapted-code register (copied code paths: none); fresh integration-program report with the deleted-reports retention ruling (12 paths recoverable from git history); five-state feature inventory (Implemented 444 / Partial 272 / Missing 0 / Broken 0 / Not Verified 17); duplication audit (0 live-route duplicates, 0 same-file frontend duplicates, compose `redis` identical in both files); rollback plan with a rehearsed provider_keys migration rollback. Counts 461 Implemented / 272 Partially implemented / 0 Not implemented out of 733.
- P1 provider adapters + capability routing (SG-0431/0432/0435/0436/0439/0440/0442, SG-0463/0466/0467, SG-0469/0481, SG-0470/0485): provider adapter LiteLLM/native-path coverage with fake models only, Claude cross-turn continuation on the native Messages path, LM Studio/vLLM local-server harness probes, a mode-by-mode capability-selection matrix with the Phase 6 hint wired in as tiebreaker, and one-tap Chat escalation chips ("Open in Code Agent", "Open as artifact") via a new route-level `suggestion` SSE event — 14 rows Implemented (SG-0441 stays Partial: live-only, no locally-closable item). Live hosted-provider acceptance stays blocked for the adapter rows. Counts 475 Implemented / 258 Partially implemented / 0 Not implemented out of 733.
- P1 resilience (SG-0402/0403/0425/0426/0429): per-provider retry/backoff/timeout contracts in one place (`providers/resilience.py` — `RETRY_POLICIES`, `PROVIDER_RETRY_CONTRACTS` and `PROVIDER_TIMEOUTS` for all 11 providers; `normalize_error` consults the contract, 408 and transient error codes are retryable, 429 `Retry-After` waits are surfaced not silently waited); the model-catalog fetch now retries transient failures; every adapter reads its stream timeout from the table (timeouts are per-read/idle, never total stream budgets); media jobs and knowledge crawls gain owner-only cancel endpoints that stop after the current unit of work, keep partial results and report `cancelled`; Chat Stop is proven in the browser check to abort the in-flight stream request. Live provider behaviour stays blocked. Counts 480 Implemented / 253 Partially implemented / 0 Not implemented out of 733.
- P1 security theme (SG-0110, SG-0139, SG-0142–SG-0146, SG-0148–SG-0150, SG-0152, SG-0239, SG-0498, SG-0276, SG-0285, SG-0365, SG-0499, SG-0543, SG-0582, SG-0648, SG-0653, SG-0658, SG-0659): one redaction vocabulary with secrets + machine-pattern PII applied at the logging boundary (stdlib filter + loguru patcher) instead of two call sites; skill-run results/errors redacted and `skill.run` / `code_agent.approval` audit rows added; attached-file, web-search and project-source text scanned and wrapped in untrusted delimiters before reaching the model; reasoning dropped from legacy string streams (kept only as separate events); browser scope enforced twice (driver re-check after every navigate/click + Python result-URL re-validation) with profile cleanup at run end; Teams results and code/chat-agent streams disclose the recipient model/provider before dispatch; a shell-wide offline banner appears when the browser goes offline; `create_app()` drops wildcard entries from `SANGAM_EXTRA_ORIGINS`. Enforcement matrix and deployment review written (`docs/planning/SECURITY_ENFORCEMENT_MATRIX_2026-12-05.md`, `docs/planning/SECURITY_DEPLOYMENT_REVIEW_2026-12-05.md`). 20 rows Implemented (SG-0139 stays Partial: automations/media jobs/Learn/deep deliberation/memory extraction still lack per-call recipient records; SG-0648/SG-0658 stay Partial: real-browser-driver containment verification is blocked — no playwright-core in this environment). Live hosted-provider acceptance and model-level injection resistance stay blocked. Counts 500 Implemented / 233 Partially implemented / 0 Not implemented out of 733.
- P1 model-output-quality eval harness (SG-0206/0231/0232/0242/0243/0244/0245/0250/0251/0252/0256/0257/0263/0299): a bounded, fixture-only eval battery for the 14 model-output-quality rows — 11 new request-side intent signals (assumption check, error detection, error explanation, debugging, refactoring, change explanation, minimal edit, implementation summary, preservation, separated explanation, comparison) with prompt additions, a content-driven comparison-table layout, and a new `response_intelligence/output_eval.py` module of deterministic checkers over fixture replies (good fixture must pass, degraded fixture must fail the same checker; refactoring/preservation checkers execute the fixture code against its own assertions). Also fixed: `analyze_request()` built prompt additions before applying constraints, so no structure instruction (numbered steps / bullet points / comparison table) ever reached the model — constraints are now applied first. The harness is test-time only; no reply is gated in production. All 14 rows Implemented on their bounded definitions; live-model quality stays blocked for every row. Counts 514 Implemented / 219 Partially implemented / 0 Not implemented out of 733.
- P1 data-analysis workspace (SG-0701/0702/0703/0704/0706/0707/0708/0709/0710): a Data section inside the Create hub over owner-scoped pasted-CSV datasets — declarative cleaning ops (trim, dedup, drop-empty, fill-missing, normalise-numbers), per-column statistics with Pearson correlation and calculation verification (recompute-and-compare), a deterministic bar/line chart recommender through the existing chart renderer, stepwise background runs with live artifact updates (1 s polling), a preview + confirm gate for large datasets, reruns that return the identical result hash, downloadable Markdown reports and transformed-dataset CSVs, and "Insert results into a document" via the artifacts API. No arbitrary Python runs: execution is declarative ops plus a whitelisted expression subset (column names, arithmetic, comparisons, abs/min/max/round only — no imports, attributes, file access or dunders), with full arbitrary execution recorded out of scope (blocked on a containment proof — no Docker in this environment). All 9 rows Implemented (SG-0705 charts was already Implemented). Counts 523 Implemented / 210 Partially implemented / 0 Not implemented out of 733.

### 2026-12-06 — 298-partials programme (P2 extensibility)

- P2 extensibility (SG-0172, SG-0175): the extension contract is now versioned and documented — `backend/extensions/contract.py` v1.0.0 (`CONTRACT_VERSION` + `PUBLIC_SURFACE` allowlist: `backend.extensions`, `backend.contracts`, `backend.tools.schemas`, `backend.tools.registry`, `backend.skills.registry`, `backend.feature_flags`; everything else under `backend.*` is internal), the worked example extension (`backend/extensions/examples/hello_extension.py`, a read-only greeting tool registered through the public surface only), an AST guard test that fails on any hidden internal import, the contract doc (`docs/extensions/CONTRACT.md`), and the additive `contract_version` field on `GET /extensions`. No marketplace, no dynamic loading from untrusted sources. Custom shortcuts: 11 rebindable actions (`shared/shortcuts.js`, canonical bindings, browser-reserved denylist, duplicate rejection) with a click-to-capture section in Settings > General, persisted per account as the `customShortcuts` setting (server-side content validation 422s invalid maps); the help modal shows the effective bindings. Command palette extensions: `features/palette/contributions.js` (`registerPaletteCommand`), with the built-in "Open Extensions" command contributed from outside `palette.js`. Theme tokens: 13 overridable tokens (`shared/theme_tokens.js`, 12 colors + `--radius-md`) with a Theme tokens section in Settings > Appearance; overrides apply live as inline custom properties (a hex `--accent` derives `--accent-rgb` so the focus ring follows). Escape and Ctrl+Enter send are not rebindable. Both rows Implemented. Counts 676 Implemented / 57 Partially implemented / 0 Not implemented out of 733.

### 2026-12-06 — 298-partials programme (P0 leftovers)

- P0 leftovers (SG-0031, SG-0045): the last two closable P0 partials — both Implemented (SG-0134 is a programme-close row and stays untouched). SG-0031: the type and spacing scales are now defined and migrated — role-named font-size tokens (`--text-micro` 9px through `--text-hero` 32px, plus fluid `--text-prose` / `--text-prose-h1…h6` holding the unchanged clamps) and a 2px spacing grid (`--space-px` 1px + `--space-N` = N×2px), which redefines `--space-1/2/3` from 4/8/12px to 2/4/6px; every font-size literal and literal padding/gap/margin value in the stylesheet and inline JS styles is migrated, guarded by five new tests in `tests/test_design_tokens.py` that fail on any new literal outside the token definitions, and a browser check pins the new computed values. SG-0045: the Agents Hub run panel gains a Model picker (the caller's owner-scoped models from `GET /models`, tool-less models disabled with a reason when the run needs tools, stale saved models shown as unavailable, empty catalog and partial-catalog states disclosed) plus a pre-check that blocks starting a run with no model, a stale model, or a tool-less model for a tool-needing run — the backend 422 stays the safety net; `AgentRunIn` gains an optional `model` override (override wins, else the agent's saved model, else the default). Live Agent tool-call acceptance on a hosted model stays blocked (no keys in this environment). Also fixed during verification: the run panel's spurious "Discard the unsaved Agent task?" confirm (it tested attribute presence, which stays true after the draft clears — it now tests the draft value), and two stale neighbour pins (the ink-paper check's pre-contrast-fix accent, the typography check's 14.5px message size now 14px per the recorded rounding). Counts 678 Implemented / 55 Partially implemented / 0 Not implemented out of 733.

### 2026-12-06 — 298-partials programme (validation + compute cluster)

- Validation + compute cluster (SG-0227, SG-0230, SG-0348, SG-0393, SG-0475): all 5 rows Implemented. SG-0227: deterministic difficulty assessment (`compute_allocation.py`, from the existing intent/classifier + prompt-side signals) picks a bounded reasoning effort per provider in the chat stream route when the caller sent none — the allowed list is the cap, DeepSeek auto never takes "max", explicit choices always win, and the allocation is recorded in `generation_details` as `compute_allocation`; a Q1 failure exposed that an explicit effort nulled by per-provider validation was being silently replaced by an auto effort — now auto-allocation runs only for genuinely unspecified turns. SG-0230: deterministic comparative analysis (`compare_analysis.py`, pure — stats, shared/unique claims, numeric/verdict disagreements, cited-URL comparison) behind `POST /api/compare/analyze` and an "Analyse the replies" button in Compare. SG-0348: requested-shape validation in the chat stream route (JSON/table/lists/code block) with exact mismatches in `generation_details`, an `output_validation` SSE event on failure, an Inspector row, and `POST /api/chat/repair-structured-output` for one bounded repair re-run that never fabricates a fix. SG-0393: a JSON Schema per builtin tool's result (all 12), validated in the executor — malformed results are flagged with a warning and the raw result, never crashing the turn. SG-0475: a general deterministic JSON Schema subset validator as a shared utility plus `POST /api/output/validate` (schema validated first, 422 on invalid schema). Live-model quality stays blocked where it needs live accounts. Counts 683 Implemented / 50 Partially implemented / 0 Not implemented out of 733.

### 2026-12-06 — 298-partials programme (skills discovery + provenance)

- Skills discovery + provenance (SG-0099, SG-0109): both rows Implemented. SG-0099: the app now discovers the supported skills already present in the repository — new `skills/discovery.py` scans the config + pack sources reusing the registry's own parser, and `GET /skills/discover` returns all 29 parseable skills with status loaded (5 config skills) / discovered (24 pack skills, packs disabled) / unparseable (0) plus the provenance license per skill; the Library Skills tab renders the discovered set with status badges, pack Enable buttons and licenses. Discovery never auto-enables packs and never changes registry loading. The cooking workspace is IDENTIFIED as `D:/projects/cooking` (66 cloned repositories, recorded in the Oct 2026 research docs), correcting the earlier "no path is recorded anywhere" claim — it is not present in this checkout, so 0 of its skills can be scanned here, reported explicitly as absent with the reason, and the same discovery path scans a `cooking/` directory if one ever appears. SG-0109: the per-skill license review is complete — new `skills/provenance.py` derives one record per discovered skill (source, author, license, attribution), published at `GET /skills/provenance`, in `THIRD_PARTY_CREDITS.md` (per-skill table, all 29), and as the license on each discovered-skill card. All 29 skills carry MIT (Sangam project LICENSE): no `license:` frontmatter is declared in any SKILL.md and the adapted-code register records no third-party source copied into `mainfiles/`; attribution is the MIT notice in LICENSE with no separate in-app display required. Author is UNKNOWN for every skill (none recorded anywhere); upstream inspiration is recorded separately — `agent-loop` ← `earendil-works/pi` and `spec-driven` ← `github/the spec chain`, inspiration only, upstream licenses UNKNOWN (not legally assessed). Nothing is guessed. Counts 688 Implemented / 45 Partially implemented / 0 Not implemented out of 733.

### 2026-12-06 — 298-partials programme (voice cluster)

- Voice cluster (SG-0678, SG-0683, SG-0684, SG-0685; SG-0676 stays Partial): 4 rows Implemented. SG-0678: deterministic local voice activity detection — new `voice/vad.py` segments a recorded PCM WAV by frame RMS energy (20 ms frames, adaptive threshold, 100 ms minimum speech, 200 ms gap merge) behind `POST /voice/vad` (non-WAV is a 422); no VAD library or live engine, speaker separation out of scope. SG-0683: recording/meeting summarization — `POST /voice/summarize` transcribes through the existing staged STT engine then summarizes with the existing deterministic extractive summarizer (verbatim sentences), and `POST /voice/summarize-text` runs the same summarizer over a transcript that already exists; the live-model narrative slice stays blocked. SG-0684: audio-language detection — engine-reported language first (`transcribe_with_language`: faster-whisper `info.language`, OpenAI verbose-JSON `language`), otherwise a local stopword detector over the transcript (en/fr/de/es/it/pt/nl, inverse-frequency-weighted, unknown below threshold, never from filename or MIME type) behind `POST /voice/detect-language`. SG-0685: voice interaction with tools and web search — `POST /voice/ask` transcribes, runs a read-only tool (`web_search` or `calculate_arithmetic`) through the same shared guarded `ToolExecutor` the chat/agent path uses, composes a short answer from the real tool result, and speaks it back via existing TTS (base64 WAV; `speak=false` returns text only); any other tool is a 422 and is never executed. SG-0676 stays Partial: real-time two-way conversation needs a live real-time voice engine (streaming duplex audio model / realtime WebSocket API + key) — none is installed, none is reachable, no key exists here. No frontend in this batch; a Voice Studio UI for the new endpoints is a later batch. Counts 703 Implemented / 30 Partially implemented / 0 Not implemented out of 733.

### 2026-12-06 — 298-partials programme (provider-capability stragglers)

- Provider-capability stragglers (SG-0223, SG-0236, SG-0397, SG-0441, SG-0541): all 5 rows Implemented, all proven against a local mock provider server through the real adapter paths (real HTTP, no httpx patching). SG-0223: split tool-argument deltas accumulate per index through the DeepSeek native path, the Together LiteLLM fallthrough, Anthropic native `input_json_delta` and Ollama NDJSON, and the facade emits TOOL_START/INPUT_DELTA/END per call and executes the tools (real calculator). SG-0236: per-shape reasoning semantics — DeepSeek `reasoning_content` separate from text and never leaking into the `.text` channel, Anthropic summarized thinking requested with `thinking_delta` → reasoning and redacted thinking yielding none, Groq reasoning suppressed with `x_groq` usage kept, Mistral thinking blocks → reasoning, Gemini compat reasoning separate. SG-0397: new `probe_provider_key` classifies a key per the provider's real auth-error shape (OpenAI `error.code`, Anthropic `error.type`, Google `error.status`) as valid / invalid_key / unreachable / error, and the model refresh probes when the catalog fetch returns zero models, returning success=false with `key_invalid: true` on a rejected key (new optional `RefreshModelsOut` field) instead of a silent empty success. SG-0441: re-audit found one locally-closable item — the facade dropped DeepSeek usage sent as a separate chunk after the finish chunk; adding `deepseek` to `usage_may_follow_finish` fixes it, proven by a mock-server finish-then-usage wire shape with USAGE emitted before MESSAGE_END (the Dec 5 fixture-verified adapter surface stands). SG-0541: exhaustive per-provider configuration validation — new `providers/config_validation.py::validate_provider_configuration` (registered ids, auth availability, model ownership by prefix, per-provider capability flags/limits from the existing model helpers, max_tokens vs known max output, reasoning effort vs supported efforts, tools/vision vs known flags; catalog-driven providers reported unknown with a warning, never invented) with a completeness test covering all 11 static registry ids, wired into `PUT /settings/providers/{id}/key` (same 404/400, blank-key 422 stays first). No new endpoint. Live hosted-provider acceptance stays blocked for every row. Counts 716 Implemented / 17 Partially implemented / 0 Not implemented out of 733.

### 2026-12-06 — 298-partials programme (accessibility audit)

- Accessibility audit (SG-0579, SG-0728): both rows Implemented — the complete accessibility audit against a defined checklist (keyboard operability incl. focus order/visibility/traps, labels/names, ARIA roles/states/live regions, contrast, reduced-motion, zoom/reflow at 200%, touch targets, error identification), with a per-surface before/after table in RESUME.md. Six failures found and fixed: the Agents Hub card Delete and Create editor Delete buttons were icon-only with no accessible name (both now carry item-named `aria-label`s); the streaming assistant article was a polite live region re-rendered per token, and the same `aria-live` sat on static user/assistant content that mounts in bulk on history restore (reply content is never a live region now — generation progress and completion are announced once, by status: the chat phase status announces `Done — Ns`, and agent mode gains a sr-only status announcing completion, failure, and approval requests, never claiming `finished` while an approval is pending); agent-mode run progress had no live region at all (code agent and Design Studio already announced through their own status elements, and Design Studio's decided mid-run silence is unchanged); the toast container's `aria-atomic="true"` re-announced every visible toast (now `false`, only the added toast announces) and error toasts are now assertive `role="alert"` while info/success stay polite; the chat-history search input (18px) and token counter (22px) are now 24px targets. One documented exception: the 10px sidebar resize separator stays thin by design (a 24px hit strip would steal pointer hits from the adjacent chat list / main content) and is fully keyboard-operable instead (arrows/Home/End, `aria-valuenow`). "Visual acceptance" is defined as the WCAG AA contrast checks passing unchanged + the visual-baseline record standing + the audit table with no 200%/320px regression. New regression checks `verify_accessibility_audit` (real-shell sweep + keyboard walk to Send in 18 stops) and `verify_accessibility_tree_main_flows` (accessible-tree assertions via `get_by_role` on the real module renders), 12 PASS lines, both failing on the stashed frontend baseline. The physical screen-reader pass stays BLOCKED (out of reach in this environment) and is not claimed. No new endpoint; no Python tests added. Counts 718 Implemented / 15 Partially implemented / 0 Not implemented out of 733.

### 2026-12-06 — 298-partials programme (vision + multimodal cluster)

- Vision + multimodal cluster (SG-0688, SG-0689, SG-0692, SG-0694, SG-0695, SG-0696, SG-0697, SG-0699): all 8 rows Implemented, all on deterministic local analysis — no live vision/generation provider is involved anywhere. SG-0688: `POST /image/analyze` reports structural facts about an uploaded image (Pillow: format, dimensions, brightness, contrast, dominant colours, colourfulness estimate, EXIF subset; unreadable bytes are a 422, never a fabricated analysis). SG-0689: screenshot UI analysis via a deterministic DOM inventory (tag counts, heading outline, buttons, links, forms with label association, image alt coverage, landmarks) from an optional `dom_html` snapshot. SG-0692: instruction-driven local editing — engine-free Pillow ops (rotate/flip/grayscale/crop/resize) behind `POST /image/edit` for a small mapped instruction vocabulary; anything else is a 422. SG-0694: diagram/chart/document-image interpretation through the existing deterministic paths (diagram docs validate, chart CSVs preview). SG-0695: multimodal messages gain an explicit per-model capability record — `POST /routing/multimodal` reports per-part support, routability and missing flags (video has no model flag and is reported unsupported with the local frame-analysis reason). SG-0696: mp4 uploads as media kind `video`, and the new `video_frames` media job builds a timestamped frame inventory (ffprobe probe + ffmpeg seeks, frames saved as image media attachments). SG-0697: the new `video_summary` media job adds the audio-track transcript (staged STT) plus a deterministic extractive summary, with the frames preserved even when no STT engine exists. SG-0699: `POST /routing/select` gains `required_capabilities` and the presets gain `vision` and `multimodal`. Open-ended visual interpretation, OCR, semantic frame content, general instruction-driven editing and live-model narrative summaries stay blocked on a live vision/generation provider. No frontend in this batch. Counts 711 Implemented / 22 Partially implemented / 0 Not implemented out of 733.

### 2026-12-06 — 298-partials programme (connector programme)

- Connector programme (SG-0660, SG-0661, SG-0662, SG-0664, SG-0665, SG-0667, SG-0669, SG-0670, SG-0671, SG-0672, SG-0673): the "separate acceptance" per connector is now defined and proven against mock connectors through the real code paths — all 11 rows Implemented. New `backend/connector_service.py` (connection, capability + permission gating, audit, source attribution) behind new routes: `POST /connectors` (install from a validated manifest, 409/422), `GET /connectors/search` (multi-app, permission-aware, source-attributed, per-connector failures in `errors`), `GET /connectors/{name}/search`, `GET /connectors/{name}/items/{item_id}`, `POST /connectors/{name}/actions`, `PUT /connectors/{name}/permissions` (granted set stored per user in the encrypted token JSON; revoked permission is a 403 and the backend is never invoked), `GET /connectors/{name}/health` (healthy/degraded/unavailable), `GET /connectors/{name}/audit` (owner-scoped `connector.*` rows); `GET /connectors` gains source/capabilities/permissions/granted permissions/backend. OAuth is proven against a local mock OAuth server over real HTTP (no httpx patching). Connector capabilities become `connector_<name>_<search|read|action>` tools in the global registry, executed by the same `ToolExecutor` as builtins/MCP, registered on connect and unregistered on disconnect. Custom-connector framework: `ConnectorManifest` + `validate_manifest` + `docs/connectors/CUSTOM_CONNECTOR.md`; no marketplace, no dynamic loading. Live external-service acceptance (real Gmail/Drive/GitHub accounts) stays blocked for every row. No frontend in this batch. Counts 699 Implemented / 34 Partially implemented / 0 Not implemented out of 733.

### 2026-12-06 — 298-partials programme (safety + notifications audit)

- Safety + notifications audit (SG-0384, SG-0647, SG-0139): all 3 rows Implemented. SG-0384: every destructive surface in the app audited (decisions D-SN-1–D-SN-5) — confirmations added where they were missing (share revoke in both triggers, provider-key delete, single-device revoke via the existing in-app dialog) and an explicit per-surface reason recorded where none is needed (reversible same-screen toggles, re-authorizable disconnects, link-only detaches, in-flight stops that keep completed work, API-only routes with backend guards, `POST /memory/forget` whose `confirm: true` body field is the contract); a browser check proves cancel sends no request and confirm sends it on all three new surfaces. SG-0647: at-least-once inbox recording with dedup keys for scheduled tasks — a `notifications` table + `backend/notifications.py` (`record_notification` with savepoint-guarded insert-or-ignore, one `notification.recorded` audit row per genuinely new row) wired into `execute_automation` (success and failure, same commit as the run's terminal state), workflow runs (`run_workflow_row`, background execution, scheduler-loop exception path with slot-keyed dedup, startup reconciliation of interrupted runs), plus `GET /notifications`, `POST /notifications/{id}/read`, `POST /notifications/reconcile` (owner-scoped; reconciliation backfills terminal runs and pre-batch automations and is a no-op on re-run); live external delivery stays out of scope — the inbox + audit record is the guarantee. SG-0139: per-call recipient records for the five remaining entry points — automations (model resolved before running, also fixing the latent empty-model ValueError; `recipient` or `null` + `recipient_note` on the result, `automation.run` audit row), media jobs (engine recipient in `result_json` on every terminal path, per-stage + deduped `recipients` for pipelines), Learn (lesson/feedback/outline/quiz responses carry `recipient`; grade makes no provider call), deep (council returns `recipient`; debate jobs record `recipient` at creation and 422 with no model configured), memory extraction (`recipient` on both on-demand routes, `memory.extract` audit row on the background chat path); the shared `recipient_for_model` helper normalises legacy `ollama:<model>` to `ollama::<model>`, and voice/image engines map local vs `openai` vs `openai-compatible` by base host. Enforcement-matrix audit table updated; ARCHITECTURE.md §13.2 gains the notifications endpoints + recipient notes. Also fixed during verification: the `complete_text` patch seam (recipients resolve only after the patchable call, with no `max_tokens` kwarg), the MissingGreenlet failure-path in `execute_automation` (scalars captured before the try, row re-loaded after rollback), the debate fail-fast tests seeded with a default model, and a settings leak in a recipient test (a directly assigned `VOICE_OPENAI_BASE_URL` made the OpenAI engine "available" for later tests in the process — now monkeypatched). Live hosted-provider acceptance stays blocked. Counts 686 Implemented / 47 Partially implemented / 0 Not implemented out of 733.

### 2026-12-06 — 298-partials programme (browser-behaviour residuals)

- P1 browser-behaviour residuals (SG-0648, SG-0649, SG-0652, SG-0655, SG-0656): containment re-verified with real-driver probes (29/29, incl. cookie separation across profiles and browser state landing in the profile dir — the stale "no playwright-core is installed" decision text corrected; OS-level Chromium sandbox stays off in this environment, named explicitly as a deployment-environment property); navigate → click → structured extract proven against real pages with the shipped driver; the download UI lands on the existing owner-checked list/serve endpoints (per-run Downloads on the Security page, Downloads toggle on the Runs-centre live browser row; the driver stays download-by-design); pause/resume for browser runs — pause stops after the current action holding state (`POST .../browser/pause`, in-process flag + on-disk `pause.requested` marker, cleanup skipped while paused), resume continues the remaining plan in the same profile dir (`POST .../browser/resume`, optional `actions` appended after the remaining plan as bounded steering at a pause boundary — live mid-run injection is out of scope, cancel wins over pause, a fresh POST supersedes a paused session, abandon drops the session with an audit row, and a resumed list with a consequential action still needs a matching review); the barrier handoff UI shows the barrier type, blocked URL and next steps (credentials via the existing review flow, never auto-filled, or abandon) fed by `GET .../browser/barrier` from the latest `browser.barrier_detected` audit row. Also fixed the stale `verify_rich_chat_replies` "More message actions" locator (scoped to the assistant message; fails on the reverted baseline with a strict-mode violation). All 5 rows Implemented. Counts 674 Implemented / 59 Partially implemented / 0 Not implemented out of 733.


## v1.0.0 (2026-12-08) — Stable version

> **Stable release.** `APP_VERSION = "1.0.0"` (`mainfiles/backend/config.py`); `GET /api/about` reports it; the README badge + version story match. No bump: this phase adds no features and breaks no API — the stable release is v1.0.0 + Phase 2D. Counts: **729 Implemented / 4 Partially implemented / 0 Not implemented out of 733** (the 4 stay Partial: SG-0095 by re-decision, SG-0184 + SG-0189 live-provider runs only, SG-0676 live real-time voice engine BLOCKED).

- **Implementation programme (Dec 2026):** 298 Partial rows closed to 729/4/0 — chat, agents, teams, code, research, knowledge, creation, voice, images, diagrams, workflows, QA, security, and the API-first platform surfaces (voice activity detection, recording summarisation, audio-language detection, voice-to-tool answers, image analysis/editing, connector platform, notifications inbox, skills discovery, compare analysis, structured-output repair, output validation). Full endpoint list: `ARCHITECTURE.md` §13.2 (589 rows, 59 route modules).
- **Stabilisation + optimisation + refinement (Phase 2, 2B, 2C):** cold/warm start, recall/RAG and frontend-load optimisation; one name per thing, one Runs home, honest first-run, de-mazed Settings (12 × 19), one search, one navigation model; full reconciled suite 3,631 passed / 108 skipped / 0 unreconciled at REF-15 (no single green full run claimed — splits reconciled, artifacts re-proven standalone).
- **Phase 2D (this release):** full theme customisation — 41 overridable tokens, free accent picker with WCAG AA auto-derivation + guard, visual Theme Studio (colour pickers, preview strip, named saved themes, import/export, reset ladder), 8-item UI finish gate (theme contrast check); fix sweeps (template preview, one chat-export entry, Filters gating, model-picker display names, inbox → briefings link, unified "Could not …" errors, bell badge at 0, one search ranking, Flowchart template preview, full smoke green 154 PASS); ruff `tests/` 498 → 0; JSON-store race + phone-token burn closed (0/200 lost); all 106 docs re-pinned to the finished product (FIN-9 final pass).
- **Sidebar cleanup (2026-12-09, D-SB-1…D-SB-11; v1.0.0 addendum, no version bump):** 17 sidebar rows → 12 — footer Search-everything / Theme / Inspector rows removed (surviving paths: palette `Ctrl+P` / `Ctrl+Shift+F`, `Ctrl+Shift+T`, `Ctrl+Shift+I`); Archived pill → "Show archived" checkbox in the Filters dialog; Filters → funnel icon-button docked in the Search-chats field (FIN-5 zero-chat gating + `(n)` count kept); Settings moved rail → footer (rail now 5 destinations, `NAV_BOTTOM` deleted); New chat keeps its accent fill, loses the `Ctrl K` chip; history empty state reworded ("No conversations yet." + inline "Start a new chat" action); profile row gains a hairline separator; Notifications untouched (sole desktop entry, FIN-5 badge as-is); Settings left nav gains a divider + "All settings" label between Most-used and categories. One genuine pre-existing bug found + fixed in-batch: the Filters dialog's fields rendered as one horizontal flex row overflowing left (the file-preview button-row rule outranked its grid rule), so the leftmost fields were unreachable by mouse — a higher-specificity grid override restores the vertical stack. Verified: app smoke 154 PASS, workspace-tabs `main()` green, design-slop 0 FAIL / 1 WARN (pre-existing SLOP-07), finish gate green incl. item 8, 8 real-Chromium after-screenshots (`~/workspace/sangam-final/screenshots/11-…-clean.png` … `18-theme-studio-ink-clean.png`, originals kept as the before-record). Counts stay 729/4/0.
- **Sidebar minimal (2026-12-09, D-SB-12…D-SB-21; v1.0.0 addendum, no version bump):** 12 rows → 3 things — New chat, the Search-chats field (Filters funnel docked), the profile row. Rail nav (Overview/Work/Create/Knowledge/Library), footer Settings, Notifications bell and the collapse button are gone; the brand is plain non-interactive branding and the 60 px collapsed-rail mode goes with the collapse button (width still adjusts via the `#sidebarResize` separator). Every removed destination keeps a verified surviving path: the five destinations via palette "Open …" (`Ctrl+P`) + workspace tabs; Settings via palette (`Ctrl+,`) AND profile Preferences AND profile Account Settings; notifications via a NEW palette action "Open notifications" (built in-batch — it had no desktop path); the profile popup also gains Usage and Keyboard shortcuts rows, making it the single drawer for secondary things. History keeps its chat list; the "Start a new chat" inline link is gone (plain "No conversations yet."). Mobile drawer matches (same three items + its close button). Four genuine findings fixed in-batch, none waived: (1) `window.sangamApp.openShortcuts` was never assigned (pre-existing — the guarded assignment ran at page load, before the namespace exists), so the palette/profile shortcuts entries were dead no-ops; the opener is hoisted to module level and named in the namespace literal. (2) The drawer first focused `#newChatBtn`, which is `display:none` on mobile — focus now lands on the first visible control. (3) The collapse button's mobile role was drawer-close ("Close menu") — deleting it left the drawer with no visible close control, caught by the 200%-zoom smoke block; restored as a dedicated mobile-only `#sidebarDrawerClose` button (D-SB-21), focused on open. (4) The SLOP-03 `border-radius:13px` waiver went stale (it waived the collapsed new-chat button's radius) and is removed (waivers 11 → 10). Verified: focused probe **19 PASS**, 0 page errors, 0 failed local requests (`~/workspace/sangam-final/logs/sidebar-minimal/verify-minimal-2.log`, script `screenshots/verify-minimal.py`); app smoke **155 PASS, exit 0** (log `logs/sidebar-minimal/smoke-full-5.log`); workspace-tabs `main()` **404 PASS, exit 0**, "zero uncaught browser errors" (log `logs/sidebar-minimal/workspace-tabs-main-2.log`); ref4 controls **10 passed**; gate set **44 passed, 1 skipped** (`test-results/isolated-pytest-sidebar-minimal-3.log`, incl. item-8 theme-contrast); design-slop **0 FAIL / 1 WARN** (pre-existing SLOP-07); `count_docs_numbers.py --check-arch` exit 0; frontend modules **ALL 112 PARSE + LINK**; ruff on touched test files 0 (5 pre-existing errors in untouched `scripts/design-slop-check.py`, identical on base `bf50748f`, left alone); 2 real-Chromium after-screenshots (`21-overview-minimal.png`, `22-mobile-minimal.png`, internal record only, none shown to the user). Counts stay 729/4/0.
- **Refine other tabs (2026-12-09, D-TAB-1…D-TAB-17; v1.0.0 addendum, no version bump):** the same clean/minimal treatment as the sidebar, now for every other tab. Overview "Suggested next steps" → "Needs attention" (its empty state already said so). Knowledge reordered content-first — Graph, Memories, Files, Research, Projects, Notebooks, Learn, Memory tools, Workspace pack, Crawl (11 → 10 sections) — with 'Tools' renamed 'Memory tools' and the "Include code graph" toggle moved from the page header into the Graph panel. The Reference catalogue moves Knowledge → Library as a 5th tab "Reference" (new feature tab `library.reference`, 24 → 25 feature tabs; palette "Open Reference"; backend route `/knowledge/catalogue` unchanged). Dev & QA loses the "Security scope check" pointer section, gains per-starter "Copy definition" buttons (copy JSON → paste into Create workflow; no create-from-template endpoint exists), "Notifications" → "Webhook notifications", and a "See prompts in Library" link replacing the read-only prompt-templates list. The tab strip scrolls the active tab into view. Create (8 subviews), Agents (7), Settings (12 × 19) audited and kept; sidebar untouched. Two genuine findings fixed in-batch, none waived: (1) the Library subtitle was hardcoded a second time in `renderToolPanes()`, bypassing `TOOL_DEFS` — the old text survived while the registry said the new one; the subtitle is now derived from `TOOL_DEFS[dest]?.desc`, pinned by a static test. (2) The duplication audit's shared module-scope name count dropped 16 → 15 when knowledge.js's `loadCatalogue` was deleted (diagrams.js keeps its own) — `DUPLICATION_AUDIT.md` regenerated (OPT-10 precedent). Two test-only fixes: the smoke browser-zoom check and `verify_library_recovery` both assumed Prompts was the last picker/Library item — End now lands on Reference. Verified: focused probe **18 PASS**, 0 page errors, 0 failed local requests (`~/workspace/sangam-final/logs/tabs-refine/verify-tabs.log`, script `screenshots/verify-tabs.py`); app smoke **155 PASS, exit 0** (log `logs/tabs-refine/smoke-full-2.log` — run 1 failed at 148 PASS on the picker End expectation, fixed); workspace-tabs `main()` **404 PASS, exit 0**, "zero uncaught browser errors" (log `logs/tabs-refine/workspace-tabs-main-2.log` — run 1 failed at 388 PASS on the recovery End expectation, fixed; standalone `verify_library_recovery` re-proven PASS); gate set **47 passed** (`test-results/isolated-pytest-tabs-refine-gates.log`, incl. item-8 theme-contrast; the cluster_d duplication-audit test failed once on the stale 16 count, fixed by the regeneration); design-slop **0 FAIL / 1 WARN** (pre-existing SLOP-07); `count_docs_numbers.py --check-arch` exit 0; frontend modules **ALL 112 PARSE + LINK**; ruff on touched test files 0; 8 real-Chromium after-screenshots (`31-overview-refined.png` … `38-reference-refined.png`, internal record only, none shown to the user). Counts stay 729/4/0.
- **Deliberately left (recorded, not hidden):** `/api` + `/api/v1` retirement (breaking change — candidate for v1.1.0); ruff `mainfiles/backend/` 2,894 errors (scoped follow-up, first batch of the next phase; FIN-10 re-measured 2,890); backend coverage re-measured by FIN-10 at **79.46%** (35,626 / 44,837 statements — the Oct-7 66.27% dated label is replaced; largest gaps in security/projects/chat-stream routes, growth stays a follow-up); reload-after-failure loses the prompt (product decision for Abhishek — the fix breaks pinned tests, the no-save contract stands); multi-tab feature-flag cache staleness (needs cross-tab sync, a feature); 60 KaTeX fonts + 9 visual-baseline PNGs local-only (need a regular git push or web upload); Roomy density step + line-height choice (planned customisations that did not land — carried open items); density setting stored-but-unconsumed (no stylesheet rule reads `body[data-density]` yet); the 4 `test_fin4_hardcoded_values.py` line pins stale after the FIN-2/FIN-3 merges (recomputed values recorded in RESUME.md — mechanical fix for the owning batch); ±1 test-count discrepancy (3,704 predicted vs 3,703 actual at OPT-10 — one net test removed in-batch).
- **Verified by FIN-10 (2026-12-08, final tree, branch `fin-10-final-verification`):** full reconciled suite **3,735 passed / 108 skipped / 75 subtests / 3,848 collected, 0 unreconciled** (sixths + integration; 5 in-split failures all re-proven standalone 3/3, known split-ordering/timing families; no single green full run claimed); app smoke **154 PASS**, workspace-tabs `main()` **366 PASS**, fresh-DB walkthrough 30/30, adversarial 41/41, offline CDN 11/11, new-user 15/15, no-provider 23/23, theme re-proof 8/8; gates green (design-slop 0 FAIL / 1 WARN, gate set 28 passed / 1 skipped incl. item 8, responsive 31 checks, modules 112/112, counts exit 0); backend coverage re-measured **79.46%** (35,626 / 44,837 statements — up from the Oct-7 66.27% dated figure); one genuine regression found + fixed in-batch (FIN-7's ruff PLW0108 auto-fix broke both e2e scripts — `_route_collector` fix + catching test). The release is fully verified on the final tree.

## Pre-programme history (undated sections, before 2026-12-03)

The sections below are undated pre-programme entries, kept as written. They predate the Dec-5/Dec-6 programme batches above; do not read them as current state.

#### Release checks

- P1 document/artifact capability (SG-0316–SG-0328, SG-0335–SG-0345, SG-0376): a deterministic provider-free document engine — extractive summarization, schema-driven structured extraction, document comparison, assembled reports, cross-file synthesis with per-file citations, and section/page segmentation with `filename · p.N · §Section` citations — behind `POST /api/documents/summarize|extract-structured|compare|report|synthesize` and `GET /api/documents/{id}/segments`; follow-up file reuse is now provider-independent within one conversation (bounded to the 10 most recent attachments, owner-scoped, provenance-recorded); large documents to 2,000,000 characters in 200,000-character chunks (422 + bounded preview over the limit). React artifacts execute sandboxed through a bundled dependency-free mini-React runtime (one App component, JSX, useState, onClick, map, conditionals — no imports, fetch, effects or CDN); chart artifacts from structured rows and from completed data-analysis runs; deterministic regeneration across all 7 artifact types with version guards; external binary import with an SSRF guard stored as an owner-scoped upload. All 15 still-Partial rows Implemented (the other 10 rows in scope were already Implemented). Counts 538 Implemented / 195 Partially implemented / 0 Not implemented out of 733.
- P1 workflow-tasks (SG-0634–SG-0645): workflow runs are cross-workspace background tasks — `POST /workflows/{id}/run`, replay and resume return 202 and execute in the background, with node results persisted after every node so live status is readable from any surface (`GET /workflows/{id}/runs/{run_id}`, `GET /api/workflow-runs` with a `?status=` filter) and the Workflows tab polls a running run; pause/cancel take effect at the next node boundary and keep completed outputs, resume reuses the checkpoint's succeeded nodes, and redirect resumes a paused run with a new input patch for the remaining nodes. Runs left `running` at shutdown are marked `interrupted` on startup and resume from their checkpoint; every lifecycle transition and human decision is recorded in a `WorkflowRunEvent` audit trail (`GET .../runs/{run_id}/events`), and each run carries a derived summary of completed/failed/skipped/awaiting steps plus the blocked node when it waits for input. A full permission matrix tiers every built-in tool (mutating tools ask, read-only tools allowed, deny reserved to the blacklist) with persisted per-tool ask / allow-always / deny-always choices (`GET/PUT /api/permissions/tools`), enforced in the agent loop with blacklist-denial precedence. All 10 still-Partial rows Implemented (the other 2 rows in scope were already Implemented). Counts 548 Implemented / 185 Partially implemented / 0 Not implemented out of 733.
- P1 browser-behaviour (SG-0650–SG-0652, SG-0654–SG-0658): form fill + submit now goes through a review-then-confirm step — the caller reviews the fill plan (password-field values redacted) via `POST /security/runs/{run_id}/browser/review` and the browser run requires a matching review bound by plan hash for any form submit, purchase, or message send, audited as `browser.submit_confirmed`; `extract` accepts a `fields` schema and returns structured records (missing fields null); the Runs centre live view shows the current step (`Step N/M: action`) from a per-action progress channel; download-only runs are cancellable and cancelled state is queryable from the run record (`browser_cancelled`); the driver stops between actions on a login/CAPTCHA barrier and reports navigate HTTP status; scope is port-aware (a bare host pattern admits only the scheme default port, a pinned `host:port` pattern only its port — a deliberate fail-closed change); containment verified against a real browser (no `file://` access, no cross-profile storage, no out-of-scope network) — the Chromium sandbox stays off in this environment (recorded boundary: it cannot be enabled here). 5 rows Implemented (SG-0652, SG-0655, SG-0656 stay Partial with narrowed remainders: no download UI, no pause/resume or steering, no handoff UI). Counts 553 Implemented / 180 Partially implemented / 0 Not implemented out of 733.
- P1 response-quality / chat-behaviour (SG-0488, SG-0489, SG-0492, SG-0493, SG-0494, SG-0495, SG-0496, SG-0497, SG-0500, SG-0501, SG-0503, SG-0505): the eval harness grows nine deterministic fixture-only checkers — citation grounding (cite only retrieved ids) and citation accuracy (the citing sentence must share a content word with its source), uncertainty communication (hedge when thin, direct when solid), facts-vs-recommendations separation, minimal disclaimers (at most one), no-repetition, output consistency (every expected fact in both replies, same layout), format preservation (JSON, table, numbered list, bullet list, code block), and evidence status (conflicts named and flagged, thin evidence labelled provisional) — each pinned by good/degraded fixture pairs, with five new request-side guidance signals; the calculator now verifies integer powers and exact modulo as well as the four basic operations, and capability routing detects arithmetic anywhere in the message (with a date guard, so "March 3/4" does not route); tool results are semantically validated in the executor (calculator results recomputed, search results checked for completeness and query relevance, file results matched to the requested path) so an invalid result is an error, never a good answer; research curation ranks by credibility and recency as well as retrieved text, and research reports carry an automatic Evidence status section for conflicting sources or thin evidence. All 12 rows Implemented on their bounded definitions; live-model factuality and output quality stay blocked for every row. Counts 565 Implemented / 168 Partially implemented / 0 Not implemented out of 733.
- P1 UI-polish / streaming / performance (SG-0507, SG-0508, SG-0509, SG-0510, SG-0511, SG-0520, SG-0522, SG-0523, SG-0524, SG-0525, SG-0526, SG-0527, SG-0529): the type scale, 760px reading width (90 CPL at desktop), spacing scale and per-message consistency are pinned by browser checks; response actions stay always-visible by design (quiet 12px tertiary styling, at most 4 primary actions per complete message, tail behind the More menu, keyboard-operable with Escape/focus-return); streaming deltas are coalesced through a requestAnimationFrame flush (200 deltas → 1 DOM update, 60-frame p95 gap 16.8ms) and smooth scrolling reaches the bottom monotonically while the per-token path stays instant; lazy tabs mount once with a `role="status"` Loading state and `aria-busy`, re-show in under 100ms with no loader, and a failed load shows an error with a Retry button that recovers; long replies render with no overflow and wide tables scroll inside the column (no auto-collapse); rendering parity holds across Chat/Library/Settings/tool-view at 320/390/768/1280 in both themes. Contrast is WCAG AA in both themes (worst 4.60:1 light, 5.60:1 dark) after fixing the light default accent (#B8651B 3.79:1 → #96501A 5.38:1), the citation hover (1.08:1 → `bg-hover`), the clarify hover (now on-accent text) and small accent text on low-alpha tints (now the darker accent-soft step); the physical screen-reader pass stays blocked. All 13 rows Implemented. Counts 578 Implemented / 155 Partially implemented / 0 Not implemented out of 733.
- P1 performance cluster (SG-0210, SG-0212, SG-0546, SG-0552, SG-0554, SG-0555, SG-0556, SG-0558, SG-0559, SG-0560, SG-0580): measured bounds instead of asserted ones — TTFT median ~100ms / p95 ~150ms on the real `/api/chat/stream` route with the deterministic provider fixture (43ms median in the real app with the mock provider) after profiling found ~720ms of ~905ms was ONNX embedding inference from memory recall on every turn, even with zero saved memories (recall now skips the query on an empty collection; `first_text_ms` is measured from route entry so it includes route setup); the generation indicator paints 97–114ms after Send (budget ≤ 250ms — the routing round-trip runs first by design, so an aborted send never flashes a false "Generating" state); 500 streamed deltas render with p95 frame gap 33.3ms and a stable leading node; first paint 10.6ms after the first delta, per-flush render p95 1.4ms, a ~95KB reply in ~1s; file processing profiled (1MB text 1.5ms, csv 18.5ms, xlsx 15.0ms, docx 14.3ms, pptx 5.2ms, all RSS deltas under 4MB); all tool-output and log bounds consolidated in one table (`backend/resource_limits.py`, 26 entries) and all size limits in the same table; in-flight concurrency capped per-user 4 / global 16 generations and per-user 2 / global 8 uploads with fast 429 + `Retry-After` (never silently queued); the 1000-message history load is a single indexed query (~30ms, `EXPLAIN QUERY PLAN` proves `ix_messages_chat_history`); every chat turn records stage timings (`retrieval_ms`, `memory_recall_ms`, `context_build_ms`, generation first-text/total, `tool_execution_ms`, `persistence_ms`) in the streamed `generation_details` event, and the stored record is re-serialised after persistence so stored == streamed; the stream controller gains `destroy()` + `getRenderStats()` and 20 repeated generations grow the JS heap by −1.8MB after settle. Live-production TTFT stays blocked for SG-0210/SG-0546 (no live provider accounts here). All 11 rows Implemented. Counts 589 Implemented / 144 Partially implemented / 0 Not implemented out of 733.
- P1 agent-behaviour (SG-0264, SG-0265, SG-0268, SG-0269, SG-0273, SG-0277, SG-0278, SG-0282, SG-0284): tool necessity is now measured, not asserted — a 58-case labelled eval drives the real capability pipeline and scores need accuracy 58/58, tool-selection accuracy 53/53 and 0 false positives on the no-tool slice (baseline 52/58, 39/53, 8 false positives), after fixes for explicit edit/write requests, filename-implied file context, "weather" as current information, and the direct-answer branch ordering; the fall-through now offers no tools instead of all 12, while tools outside the 12-builtin vocabulary pass through (the heuristic cannot judge them — suppressing a custom tool broke the provider E2E tests). Model tool calls now run through `ToolExecutor.execute_planned` (parallel within a group, sequential across declared `reads` dependencies); Chat tool retries are bounded (max 2, read-only tools + transient failures only, never mutating tools); `cancel_all()` genuinely interrupts in-flight tools (it previously iterated a task set nothing populated); semantic validation covers all 12 builtin tools; and each unavailable integration (web search, image generation, code map) degrades with a tailored message while the turn continues as ordinary chat. All 9 rows Implemented. Counts 598 Implemented / 135 Partially implemented / 0 Not implemented out of 733.
- P1 research-behaviour (SG-0286, SG-0287, SG-0291, SG-0292, SG-0293, SG-0294, SG-0295): ordinary Chat now searches the web automatically when the request needs current information — a deterministic detector (`response_intelligence/current_info.py`) with recency/explicit-search triggers and negation/file-scope/history suppressors, measured by a 48-case labelled eval (48/48, 0 false positives); the auto-search is disclosed by a `web_search_auto` SSE event and a note on the reply, and the `webSearchEnabled` setting opts out (audio turns never auto-search). Research ranking is explicit and inspectable: relevance up to +0.15 (the weight is 0.15, not 0.25 — the larger term saturated the 1.0 cap and erased the other dimensions, caught by the eval: 7/13 pairs at 0.25, 13/13 at 0.15), credibility (explicit field, else .gov/.edu/.ac.* domain), recency and primary-source preference, with `compare_sources` naming the best source per dimension and per-source rank reasons; research reports gain an integrated Synthesis section that cites all sources of each claim group in recombined prose (measured copy: longest verbatim run 1 word, ratios ≤ 0.09 — the stitched-quotes baseline fails the same check). All 7 rows Implemented on their bounded definitions; live web-search results and live-model synthesis quality stay blocked. Counts 605 Implemented / 128 Partially implemented / 0 Not implemented out of 733.
- P1 chat-behaviour (SG-0351, SG-0352, SG-0353, SG-0356, SG-0363, SG-0477, SG-0502): deictic follow-ups ("Explain that", "the previous one") resolve against the most recent substantive prior user turn through a deterministic resolver (`response_intelligence/reference_resolution.py`) — the expansion ` [referring to: {topic}]` is appended to the provider-bound message only, the stored message keeps the original words, and clarification options name the antecedent; a 24-case labelled eval scores 24/24 with 0 false expansions. The rolling summary is injected as an essential `[Conversation summary so far]` system message only when the transcript overflows the context budget, so decisions in dropped turns stay in context. The route reads formality/expertise from the settings blob (legacy preference columns as fallback) so Settings preferences actually reach the provider, and stored memory is injected only when authorized, with another account's memory never reaching the prompt (route-level test with the real recall path). Feedback buttons render only when the message has an id — interrupted replies render none instead of posting to `/messages/null/feedback` — proven by a browser matrix over all six persisted reply shapes. Completed streams are classified before saving: content-filter, reasoning-only, empty-length and bare-empty streams save an explanatory notice with a `generation_details.refusal` flag instead of a blank reply, and provider refusal text is preserved verbatim. All 7 rows Implemented on their bounded definitions; live-model quality stays blocked for every row. Counts 612 Implemented / 121 Partially implemented / 0 Not implemented out of 733.
- P1 skills cluster (SG-0101, SG-0102, SG-0103, SG-0107, SG-0108, SG-0111): skills now have a unified update + removal flow — `POST /skills/{name}/update` (403 when the installed hash mismatches the lock, 409 when the source names a different skill) and `DELETE /skills/{name}` (409 for bundled pack skills and while another installed skill depends on it, naming the dependents) — and both invalidate pending approval-gated runs, so a reviewed script never executes after its skill changed. Tool acceptance is now cross-runtime: a skill's declared `allowed_tools` are checked against the tools the runtime offers (the 12 pinned builtin names plus live registry names), the executor refuses before any model call naming the missing tools, and `run_skill_checks` fails a skill whose declared tools the runtime cannot offer. Workflows gain a `skill` node with typed inputs (validated against the skill's declared schema) and typed outputs (a coercion failure fails the node with a dead letter). Six agent task templates (code review, research, debugging, testing, docs, project planning) map to bundled skills with typed inputs and budgets — including a fix for the `build_prompt` bug where `{{param}}` placeholders rendered as literal `{param}`, so typed inputs never reached the model — and a new bundled `docs-writing` skill. The executor now enforces its limits: dependency depth 5 (including cycle termination), 4 concurrent model calls, 3 retry attempts, 20 chain steps. Failure recovery is proven: a failing script run leaves the skill directory and lock hash byte-identical and recovers through the update endpoint, and a failing chain step records its error without a partial result while a corrected re-run succeeds. All 6 rows Implemented on their bounded definitions; live-model quality stays blocked for SG-0103/SG-0107. Counts 618 Implemented / 115 Partially implemented / 0 Not implemented out of 733.
- P1 code-behaviour (SG-0246, SG-0248, SG-0249, SG-0260, SG-0262): generated code files are now assessed for completeness (`response_intelligence/completeness.py` — parses in its language, no truncation/placeholder marker) and the code-document save returns the assessment while always saving verbatim, with a UI warning for incomplete files and a "Reply truncated" Inspector row for `length`-finished replies; multi-file project understanding is proven on a realistic 13-file fixture project (Python package + JS app + TS types, cross-file calls resolved with confidence, ambiguous calls dropped + counted, never guessed — including the fix for JS explicit-extension imports never resolving); generated file mentions in replies render as links to the actual file in Knowledge (shared Markdown renderer, registry from the code graph, never inside code fences) and click through to the file's first symbol; free-form Chat now gathers context (outline, imports, importers, callers, freshness) before any file edit, prefixed onto the mutating tool result — gather, never refuse; per-ecosystem coverage (Python + JavaScript/TypeScript only) is recorded in ARCHITECTURE.md with the honest gaps (no JS `extends` edges, TS types without members/calls, JSX ignored). All 5 rows Implemented on their bounded definitions; live-model quality stays blocked for every row. Counts 623 Implemented / 110 Partially implemented / 0 Not implemented out of 733.
- P1 research-verification (SG-0300, SG-0301, SG-0302, SG-0303): date-aware ranking now works end-to-end — search results carry a publication date (Tavily `published_date`, Brave `page_age`; DuckDuckGo Lite supplies none, so the default provider degrades to credibility-only) through to the ranked sources, and the ranking eval proves a fresh authoritative source outranks a stale weak one; research jobs spend a depth level only while the retrieved evidence is insufficient (fewer than 2 sources or 40 words), stop as soon as it suffices, and record each round's assessment on the job — thin evidence after depth still completes, labelled provisional in the report; report claims are checked semantically (a cited source must share at least two content words with the claim — the threshold is two because one shared word let a pasta recipe "support" a Mars claim via "water"), with unsupported claims flagged in Evidence status and returned as `claim_support`, never dropped; ordinary provider replies are checked for invented URL citations against the turn's retrieved web results, flagged in `generation_details` plus a `citation_grounding` SSE event and an Inspector row, never rewritten or blocked. All 4 rows Implemented on their bounded definitions; live web-search results and their dates, live-model claim quality, and live-provider citation behaviour stay blocked. Counts 627 Implemented / 106 Partially implemented / 0 Not implemented out of 733.
- P1 continue-retry (SG-0369, SG-0378, SG-0379, SG-0388): an interrupted Chat reply now survives a reload — with the opt-in "Recover Chat drafts on reload" preference, the interrupted turn is snapshotted to sessionStorage (same version-1 snapshot as drafts) and restored on conversation open / new-chat view, then continues from the partial reply (text replies only; the stream route still never persists on disconnect/error, so no orphaned messages); a failed read-only tool call in a saved reply offers a Retry button that re-runs just that tool in place via a new owner-scoped endpoint (mutating tools are never re-run; the provider layer records `retryable` on failed tool results from the registry); failed or cancelled media jobs retry as a new job with the same kind+input while the original stays as the record, with Retry buttons in the Media jobs and Studio pipeline lists; failed research jobs re-run to done once search recovers; Compare retries one failed leg on its own (single-model stream accepted for the retry; the non-streaming comparison still requires at least two) and the vote affordances re-evaluate when the leg succeeds. All 4 rows Implemented on their bounded definitions; provider-specific continuation, live-model tool/generation behaviour and live web-search results stay blocked. Counts 631 Implemented / 102 Partially implemented / 0 Not implemented out of 733.
- P1 multi-model-eval + routing-cost-eval (SG-0712, SG-0713, SG-0714, SG-0715, SG-0716, SG-0718): Compare gains a blind mode (per-run shuffle into Model A/B/C/D slots; identities hidden until the Arena vote, which posts the real ids and reveals the mapping), ensemble synthesis (`POST /compare/synthesize` — one synthesis-model call over the already-streamed replies, with per-model attribution; a failed synthesis returns null + error, never a stitched fallback), and independent review (`POST /compare/review` — a second model critiques a reply; verdict parsed deterministically from the `Verdict:` first line, unparseable → uncertain). Routing selection is now latency- and cost-aware (`backend/model_routing.py` + `POST /routing/select`): capability-match count first, then recorded per-model latency (`GET /routing/performance` from the user's own analytics events) and estimated cost (LiteLLM table, unknown stays unknown), with a per-run cost cap (`routingCostCapUsd` setting, 0 = no limit) that excludes over-cap models and refuses when none fit — the cap governs selection only. Named presets per task (`GET /routing/presets`): coding (tools+reasoning, latency), research (citations+documents, latency), writing (structured_output, cost), learning (largest context, then cost); capability needs are a soft score, never a hard filter. Evaluation tasks (`EvalTask`/`EvalResult`) are created unapproved and only run after an explicit approve (run refuses 409 otherwise); runs score deterministically (expected-contains + no-repetition + minimal-disclaimers; empty reply scores 0) and aggregate per-model pass rate / average score in the Routes tab. All 6 rows Implemented on their bounded definitions; live synthesis/review/preset/latency quality stays blocked. Counts 637 Implemented / 96 Partially implemented / 0 Not implemented out of 733.
- P1 export/import (SG-0097, SG-0168, SG-0169, SG-0171): every export/download surface is now inventoried (`docs/planning/EXPORT_DOWNLOAD_SURFACES.md`) and proven non-overwriting by construction — browser downloads (the browser owns file collisions), versioned artifact/document saves with a 409 guard on stale `expected_version`, review-dialog settings import, create-new project/chat/memory/artifact imports — with a browser check (`verify_export_download_surfaces`) covering chat export, project export (including its pre-export sharing confirm), original-file download and the artifact signed-download wiring; in-place edit saves are recorded out of scope. Project portability is proven by a round-trip test (project v2 export from one instance imports into a clean instance with content equality) and a CLI whole-DB backup/restore round-trip (`cli.backup_zip` → `cli.restore_zip`, row/value + byte equality, `integrity_check`); the HTTP whole-DB backup stays removed (404) by the Phase 5 ownership decision. Versioned migration utilities are new (`mainfiles/backend/schema_migration.py` + `python -m cli migrate-project`): project snapshots v1→v2 and settings v0→v1 (drops unknown keys, resets invalid values to schema defaults, stamps `settingsVersion: 1`; unknown versions refused, never guessed), with the Python settings table drift-pinned against the frontend `settings_schema.js`. The settings upgrade path runs on read: `GET /user/settings` migrates a stored legacy blob once and persists it (additive `migrated`/`migration` fields), a corrupt blob still serves `{}` and a newer-than-build blob serves `{}` untouched; `PUT /user/settings` validates every known key (422 listing the bad keys, nothing stored) and drops unknown keys with a `dropped_keys` report. All 4 rows Implemented; SG-0172–SG-0175 are untouched (SG-0171 closes only the config/settings upgrade path) and the single-owner-legacy rules are unchanged. Counts 641 Implemented / 92 Partially implemented / 0 Not implemented out of 733.
- P1 remaining UI-polish (SG-0010, SG-0161, SG-0233, SG-0255, SG-0258, SG-0259, SG-0372, SG-0373, SG-0382, SG-0385): debate jobs and Ollama pulls are owner-scoped server-side (`user_id` at creation; other accounts get 404 on job/report/pull GET; pull dedup per-owner); frontend callers now exist for Knowledge crawls (approval-gated form, POST `/knowledge/crawl`) and Teams debates (personas + polling), and the Engineering advance close warning is proven by browser check. New shared terminal viewer (`mainfiles/frontend/js/shared/terminal.js`: ANSI strip, error highlight, search, Copy visible, Clear, 2000-line cap) wired into Code Agent with a per-SSE-step phase line; Engineering advance status line; usability audit recorded (`docs/planning/UI_USABILITY_AUDIT_2026-12-05.md`: 23 nav destinations, duplicated-actions survey with one fix — Save renamed "Save as Markdown file"); visual baseline 9/9 PASS at 0.00% after a reviewed regeneration (light-desktop 1.02% was pre-existing D-UI-11 accent drift); feedback-state matrix and thumbs-down acceptance proven by new browser checks; thumbs-up acceptance is the existing `verify_chat_feedback_matrix`. All 10 rows Implemented; live debate execution stays unclaimed (needs a live provider). Counts 651 Implemented / 82 Partially implemented / 0 Not implemented out of 733.
- P1 workspace-features (SG-0720, SG-0722, SG-0724, SG-0732, SG-0733): custom agents gain per-assistant knowledge sources — attach caller-owned files, projects, or notebooks (`GET/POST/DELETE /agents/{id}/knowledge-sources`, idempotent re-attach, other accounts 404), resolved to bounded excerpts (8000 total / 2000 per source, ownership re-checked at build time) and prepended to the run's system prompt; a personal prompt library (`SavedPrompt` + `POST/GET /prompts` with `?q=`/`?category=`, `GET/PUT/DELETE /prompts/{id}`, `POST /prompts/{id}/use`) with "Save as prompt" in the user-message More menu and a "My prompts" Library section (search, category filter, Use in chat / Copy / Edit / Delete); scheduled briefings — a new Automation action `briefing` delivering a deterministic monitored-updates digest (open tasks, workflow runs needing attention, new files, new chats; no model call) as a `Briefing: <name>` chat plus a `BriefingDelivery` row, listed under `GET /automations/{id}/briefings`; live project membership — `ProjectMember` with viewer/editor roles (viewer reads; editor renames and edits instructions/default model only; all other writes owner-only), members added by username, `GET /projects?shared=1` for shared-with-me, owner stays the single owner and RAG visibility is not widened for members; proactive suggestions — `GET /suggestions`, a read-only computed view of the caller's own unfinished work (workflow runs needing attention, unapproved eval tasks, open tasks; workflow > eval > task), rendered as Home "Suggested next steps" with client-side dismissal. A neighbour run caught a batch-caused regression — the membership pre-load defeated the project write lock so concurrent edits both returned 200 — fixed with a post-lock refresh. All 5 rows Implemented; live slices stay blocked (live agent run with knowledge, model-written briefing narrative). Counts 656 Implemented / 77 Partially implemented / 0 Not implemented out of 733.
- The browser release command and CI job cover streaming, workspace restoration, tabs, attachments and provider switching. Failed or skipped checks fail the gate.
- Chat has reviewed visual baselines at desktop, tablet and mobile widths in dark, light and high contrast.
- The sign-in screen keeps the saved session through temporary startup errors and offers keyboard retry. A session that the server rejects still returns to sign-in.

#### Model discovery, Chat and History

- OpenRouter uses advertised Tune controls. Ollama reads installed-model metadata and supports a native chart tool round.
- DeepSeek Flash and Pro publish their thinking and generation limits in Tune. Chat reserves reply space for the selected thinking mode.
- DeepSeek Flash can describe uploaded images. Earlier image attachments stay scoped to compatible conversations with the same provider.
- Model lists retain earlier entries after an incomplete provider refresh and label them Last listed.
- Local and hosted model lists refresh concurrently. Mistral uses published context limits and hides archived and non-chat entries.
- Mistral Small 4, Medium 3.5 and Large 4 use their model-specific Tune controls and stream native thinking and reply text. At temperature zero, top-p uses 1 or Auto.
- Groq GPT-OSS 20B and 120B use model-specific Tune controls and native text replies. Usage comes from the provider stream.
- Chat no longer offers reasoning-effort choices for a model that only advertises reasoning without listing its effort levels, and the server drops any such unmapped effort before sending it to the provider, so Think is unavailable for those models instead of sending a made-up effort. Models with published effort choices are unaffected.
- Chat respects the reduced-motion preference (or the in-app reduce-motion setting) while a reply streams: the chat view jumps to the latest message instantly instead of smooth-scrolling, and scrolling up mid-reply is honoured immediately instead of being pulled back down. The in-app reduce-motion setting also freezes looping CSS animations (stream cursor, skeleton shimmer) instead of letting them keep iterating.
- Media, Files, Design Studio and Compare keep working at 200% zoom with no page-level horizontal overflow and their primary controls reachable by keyboard, joining Chat, Projects, Library, Research, Analytics, the Runs centre, Settings and Knowledge.
- Agent and Council are only offered for models that support tool calling, and switching to a model that does not returns the composer to Chat; the server also refuses an Agent run for such a model before it starts. Tune in Agent and Council now states the fixed settings that actually run instead of saying the mode uses its own settings, and the Default max steps setting now controls how many tool steps an Agent run takes (up to 15).
- The model selector now shows every capability the catalog knows about a model — image and audio replies, WAV input, structured output, documents and citations, alongside reasoning, vision and tool calling — so a model picked in Chat no longer hides capabilities the app already knows.
- Compare now says on the tab that replies are capped at 500 tokens for a fair comparison, instead of leaving the cap undisclosed.
- Chat explains when Think or Research is unavailable. Additional Chat supports keyboard commands for those modes and for opening Code while keeping its draft.
- Chat distinguishes a provider rate limit from an API quota or billing limit and shows a supplied retry delay. Compare also keeps upstream account details out of these messages.
- A browser run in flight can be cancelled from the Runs centre: the Cancel button stops the run after the current action, keeps the partial results and screenshots, and reports the run as cancelled while the run itself stays executed; a later browser run starts a fresh action list.
- Chat previews the data categories sent to the selected provider. A model change during routing keeps the draft and attachment.
- Tool selection uses the submitted message, and models can invoke only tools offered for the reply.
- Both Chat composers can restrict the next reply to available calculator and chart tools with web search controlled separately. Draft recovery, retry and regeneration keep both choices.
- History combines project, date, model, tag and source filters with retry for project choices.
- History keeps the last confirmed results when a refresh fails and offers a keyboard-accessible retry for both the main list and filtered searches.
- History can load older conversations in the main list, archives and filtered searches after the first 100 results.
- Streaming code keeps its selection and horizontal reading position. Final formatting preserves focus and scroll.
- The Settings reset-all confirm dialog now traps Tab focus inside it and returns focus to Reset all when it closes, whether dismissed or confirmed.
- Scrolling triggered from Agents, Automations, Knowledge, Library and Settings now jumps instantly instead of animating when reduced motion is preferred (system setting or the in-app reduce-motion setting); chat streaming scroll is unchanged.
- Design Studio announces a finished or failed design ("Design ready" / "Design failed: …") to screen readers, without announcing each step along the way.
- The Runs centre announces live-run changes to screen readers: a run that needs attention, finishes, fails, or is cancelled is announced once with its name and status, while routine list refreshes stay silent.
- Wide inline equations in rich replies scroll by keyboard at narrow widths and carry an equation-specific name, and each Copy LaTeX button names its own equation and copies that equation's source.
- Bar charts now match line charts: a Highlight bar control, a persistent highlighted bar, a spoken selection, and a data filter with a count announcement. Markdown tables whose first column is a label gain row headers; numeric or date-like first columns stay plain data. Compare and Analytics leaderboards mark their column and model headers.
- Mermaid diagrams now offer the same keyboard-accessible text view as saved flow diagrams: a "Read diagram" disclosure in rich replies and in the Diagrams workspace, built from the same source as the preview so the two stay in sync. Flowcharts list nodes (decision nodes marked) and labeled connections; sequence, class, state, ER, Gantt, pie, git-graph, user-journey, mindmap, timeline, quadrant, Sankey, requirement, C4 and xy-chart diagrams each list their own structured content (participants and messages, classes and relationships, states and transitions, entities and cardinality, tasks, slices with shares, ordered history, nested topics, periods, points, flows, requirements and elements, x-axis categories and series), capped at 500 items / 800 links with unparseable lines skipped, so nothing is invented. The `info` diagram and any source with no parsed view keep the source view, whose text is a focusable named scroll region. A diagram author's `accDescr` description is now shown verbatim at the top of the text view, in single-line and multi-line form, so the author's own accessible description reaches keyboard and screen-reader users; diagrams with no parsed view still show the raw description line in the source view.
- Citation excerpts are now keyboard-accessible everywhere they are rendered: the Inspector shows each cited excerpt behind a "Preview source" disclosure, and the Compare conversations dialog shows the differing citations' excerpts in the difference evidence; Chat, Research and Knowledge already exposed them, and a citation with no excerpt text shows no disclosure.
- The Knowledge graph canvas is now keyboard-navigable as well as its "Read graph" text view: Tab enters the graph at one node (roving tabindex, a single Tab stop), Left and Right arrows move between connected nodes, Up and Down arrows walk all nodes in order so isolated nodes are reachable, Home and End jump to the ends, Enter selects a node exactly as clicking does, Escape closes the detail, and closing returns focus to the node circle for a canvas selection. Focus also shows the same tooltip as hovering. Edge lines stay mouse-only, covered by the text view's Connections list.
- Images in Markdown replies no longer load remote URLs on render: stored images and small embedded images load directly, while any other image shows a button naming the image and where it comes from, and loads only when the user chooses it; an image with no usable address becomes plain text instead, and every image carries its description as keyboard-readable text (or says it has no description). A stored image that cannot be found reports that as text instead of a broken image.
- At 200% zoom, Library, Research, Analytics, the Runs centre, Settings and Knowledge keep working without sideways scrolling, with their main controls reachable by keyboard; Knowledge graph labels that would run off the right edge now draw to the left of their node instead of being cut off.
- In the Library, arrow keys now switch sections as well as moving between them: the section whose tab receives focus is shown at once, since its content is already loaded. Work, Agents, Code Agent and Create keep the previous two-step behaviour (arrow to move, Enter or Space to open), because their sections load on demand and Create can ask before discarding an unsaved document.
- Web pages ingested into Knowledge, pages found by a deep crawl, notebook URL sources and files/webpages restored by a project import now belong to the account that created them: another account can no longer read, download or delete them, and the owner can delete an ingested page (which has no original file to remove) instead of hitting a cleanup error. Deleting a URL-ingested page also removes the owner's notebook sources that were backed by it, so no dangling source is left behind. Older ownerless uploads are unchanged and stay readable as before.
- Live hosted-provider acceptance now has an opt-in procedure instead of fixture-only claims: an audit document records per-requirement verdicts and grounded probe models for SG-0040–SG-0054, and an opt-in test harness can prove catalog, temperature-0, and reasoning-effort acceptance against a real provider when its key is provided. Nothing about Chat behaviour changes, and no live provider claim is made — acceptance stays blocked until a live account per provider is available.
- Streamed chart controls, source previews and tool details keep their state when the reply finishes. Tool activity shows each call's input and outcome.
- A streamed Thinking section now stays visible after the reply finishes, keeping its open or closed state, keyboard focus and its finalised tables and equations, instead of disappearing when the reply finalised. The Natural rewrite panel now formats its rewritten text the same way as a finished reply (row headers and scroll regions for tables, focusable scroll regions for wide equations), while the original reply stays unchanged. Reasoning is still shown only in the current session — it is not saved with the conversation, so a reload has no Thinking section to show.
- A Research cited report with long unbroken lines is now a focusable, named scroll region ("Scrollable cited report"): Tab reaches it from the opened report section and arrow keys scroll it at narrow widths, instead of the lines running past the viewport with no keyboard path to them.
- The Knowledge graph now offers a keyboard path: a "Read graph" disclosure under the graph lists every node and connection, with a button per node that selects it and opens its details and a button per connection that opens its provenance detail, and closing a detail returns focus to the button that opened it. The zoom buttons now have accessible names. The graph drawing itself is now keyboard-navigable too (see above).
- The Analytics Activity chart now offers a keyboard path: a "Read activity" disclosure under the bars lists every day and its request count in a table, built from the same data as the bars and rebuilt with them on refresh, so the two stay in sync. The visual bars are unchanged.
- Inspector shows an interrupted reply’s status, keeps completed reply timing consistent after reload, and returns keyboard focus to the selected reply’s More button.
- Opted-in Usage shows observed Chat stream gaps and counts visible reply updates that take at least 16 ms.
- Usage counts delayed next-frame callbacks during visible Chat replies.
- Prompt actions share a compact keyboard-accessible More control. The composer resizes when a draft wraps in a narrower pane.
- Fenced Chat code opens as an editable Document with its original language. Conversation comparison moves keyboard focus to the first changed or added message.
- History validates and serializes saved replies in batches, reducing the data held at once for large conversations.
- Conversation comparison previews the first changed message's attachments and opens saved evidence in its own tab.
- New conversations and branches belong to the signed-in account, including project restores. New chat and message timestamps use their creation time.
- Chat saves tool-generated images with the reply and offers an attachment tab for reopening and downloading them.
- Saved conversations export as Markdown or portable JSON. JSON includes message roles, dates and attachment references.
- The command palette restores Sangam JSON transcripts in new private Chat tabs and preserves drafts in existing tabs.
- Chat opens saved files, images and audio in dedicated tabs that can sit beside Chat. Opted-in workspaces restore these tabs for the same account.
- Generated charts and source artifacts keep their original saved revision when reopened from a conversation or branch.
- Documents opens a saved revision read-only and compares its source with another saved revision.
- Documents History supports keyboard navigation. A source restore can be staged, undone and saved as a new version.
- The Inspector shows an account's last failed regeneration alongside the original saved reply.
- The Inspector also retains the latest failed first turn or follow-up. The failed prompt stays out of the saved conversation.
- Chat and Projects reopen the same saved reply document. Documents created from reply text or fenced code keep their edits and original revision across reloads and new conversation branches.
- Supported image and audio output from Chat saves scoped attachments that reopen and download from their own tabs. Branches share the same stored media.
- Chat offers image replies for eligible OpenRouter models and spoken WAV replies for OpenAI GPT Audio 1.5. Each reply requires an explicit format choice. Eligible OpenRouter models also accept pasted or uploaded reference images.
- Inspector displays an OpenRouter media reply's reported cost when the provider supplies it.
- Spoken replies can load a player beside their transcript. Chat also lets users correct an uploaded audio transcript before sending it.
- OpenAI GPT Audio 1.5 can receive an original PCM WAV after explicit confirmation. Sangam saves the reply and transcript without storing the source recording.
- Project conversation sharing previews the exact text-only snapshot before publication. Published links expire, and Privacy & Data lists active links and lets the owner revoke them.
- A saved message in an owned project can also publish a text-only snapshot with its own link and revoke control.
- Files and saved Chat attachments can download the original bytes of new owner-scoped uploads. Files can also delete an owned upload and retry incomplete storage or search cleanup.
- Projects previews affected items before deletion and requires the current project name. The owner's conversations stay private in History, original files remain available, and project plan items, source links and public links are removed.
- Settings imports preview the preferences that will change and require a fresh review when those preferences change elsewhere. Settings exports retain the existing JSON format.
- New saved memories are scoped to the account. Rolling summaries use the latest 20 messages, preserve newer saved changes and honor the conversation’s saved-memory setting.
- Closing a Chat tab during a submitted save asks whether to leave it running. A completed save keeps focus in the remaining workspace after close.
- Large conversation responses stream in bounded JSON chunks.
- Deleting a chat also removes your notebook sources that pointed at that chat, so they no longer show a stale "Chat not found" note in notebook retrieve; notebook sources another account added for the same chat are untouched.

#### Workspace reliability

- Code and Design apply the signed-in account's approval preferences, including optional review before reading a local file. Pending agent and skill approvals belong to their originating account. Skill approvals keep the reviewed script and arguments.
- A change to a reviewed Skill script invalidates the prior approval, including after reinstalling a new version.
- Expired tool reviews close their own controls. Keyboard focus stays on a retry or moves to the decision result. New audit rows store argument field names and counts, and redact known credential patterns in decision reasons.
- Design can preview phone, tablet and desktop widths without reloading the prototype. The workspace stacks its controls and preview in narrow panes.
- Design reports missing preview files in the workspace and lets users retry by keyboard. A failed refresh keeps the last loaded preview visible.
- Sandboxed Design previews display linked local stylesheets, classic scripts and images, including image and font references inside stylesheets. They also work when the session cookie is unavailable. Download HTML saves the exact original file.
- Documents and Artifacts flow diagrams have a keyboard-accessible text view of their nodes and connections.
- Design restores the account's last completed preview, keeps preview files out of the browser cache and downloads the original HTML. A local frontend on a different port can open the signed-in preview after login.
- Generated Design projects belong to the account that created them: previews, downloads, and linked assets are served only to that account, and a Code Agent write or read of another account's design is denied. Designs created before ownership stay readable by any signed-in account until the first account claims one explicitly or generates into it, and the Design workspace says plainly when a design belongs to another account. A real claim is also recorded in the audit log (`design.claim`), so no design claim is silent; re-claiming your own design writes no second entry.
- A read-only inventory now reports how many legacy uploads, attachments, generated media and Design projects have a known, inferable or unknown owner, and a reversible migration plan is recorded for them; no historic file or record is changed by the inventory.
- Security allowlist, run and scope-check inputs show an unsaved-change indicator on their tab and warn before closing; a successful save clears only its own form, and a failed save keeps the typed text. A Media tab warns before closing while its job is still running after submission, and closing never cancels that job; a Workflows tab warns while a run request is in flight.
- A security browser run now stops when it hits a login, CAPTCHA, or access-denied page instead of carrying on: the run reports the barrier and hands off to the user, and the event is recorded in the run audit. The driver now also stops between actions as soon as a barrier page appears (no further action runs), and a 401/403 navigate response is treated as access-denied directly. It never tries to log in, bypass the challenge, or retry past it.
- A security browser run can now download authorized files: every navigate and download address is checked against the allowlist before anything runs, downloads are saved server-side under the run (25 MB per file, documents/images/audio only — no executables, scripts, or archives), and saved files are listed and served only to the account that owns the run. Scope is port-aware: a bare host pattern admits only the scheme default port, a pinned `host:port` pattern only its port.
- While a security browser run is in flight, the Runs centre shows a live badge, the current step (`Step N/M: action`), and the latest browser screenshot, refreshed by its normal poll. The live view shows only that a browser run is running, which mode it is in, which step it is on, and screenshots as they appear — never the page text, typed text, or current address. Screenshots are visible only to the account that owns the run.
- A Media tab announces when a job succeeds, fails, or awaits approval, naming the job and its kind in both the status region and a toast, and a list refresh keeps keyboard focus on the same job.
- A Media Studio tab warns before closing while a pipeline job runs after submit, and keeps the warning until the job succeeds, fails, or waits for approval; confirming the close leaves the server-side job running. Setup cards and the workflow canvas now follow the dark theme instead of rendering white.

- Artifacts and Activity keep the previous artifact results if a search or refresh fails. Their artifact lists and previews can retry by keyboard.
- Activity confirms bulk pruning and named artifact deletion. A failed prune keeps the open preview, and closing during a submitted delete warns that the request can continue.
- Devices settings keep a pairing-name draft and live pairing code during Settings navigation, and warn before closing while a device request is pending.
- Automations waits for the refreshed list before closing a saved form, preventing a fast reopen from showing the previous message.
- Code protects pending spec builds and symbol lookups, retains the last result through a failed retry, and previews each task brief before staging it.
- Research names the search service before submission and stops if its destination or the account's search setting changes. Search failures keep raw request URLs out of user-visible errors.
- Settings identifies the recipient of a test search and keeps previous results when a new attempt fails or the query changes.
- Doctor previews the exact diagnostic JSON before copy or download. The report contains version numbers, check results and provider counts.

#### Files and writing preview

- Files export keeps stable pages when older upload records use a different timestamp precision from current uploads.
- Files uses stable cursors for Next and Previous. A failed page read keeps the current file list visible and can retry the same page.

- Knowledge bundles record which sections are included, unavailable or partial. Successful upload pages remain in the bundle if a later page fails, and a saved-memory store failure reports an error.
- The standalone saved-memory download includes all visible records, including inventories over 200 entries. An interrupted download can be retried from the same control.
- Knowledge export keeps its place when uploads are added or removed during pagination. New uploads record their own creation times.
- Image and audio uploads belong to the signed-in account. Media jobs check the owner's access before transcribing and keep generated audio in that account.
- A legacy upload with no recorded owner can now be claimed by a signed-in account: after the claim it is visible, previewable, downloadable (when its original bytes exist) and deletable only by the claimer, and the claim is recorded in the audit log as well as on the row. A row already owned by another account is refused and unchanged.
- A legacy media file with no recorded owner can now be claimed by a signed-in account: after the claim it is served only to the claimer, and the claim is recorded in the audit log as well as in the media sidecar. A sidecar already owned by another account is refused and unchanged; media with no sidecar cannot be claimed.
- A legacy chat-generated image or audio blob with no recorded owner can now be claimed by a signed-in account, but only when that account owns every chat referencing it: after the claim its bytes serve only to the claimer, and the claim is recorded in the audit log as well as in a new ownership record (the blob itself is never altered). A blob referenced by another account's chat, or by chats of different owners, is refused and stays legacy; an unreferenced blob, or one referenced only by an ownerless chat, cannot be claimed.
- A legacy chat with no recorded owner can now be claimed by a signed-in account: after the claim a chat with no project is listed, read and deleted only by the claimer, and its messages and attachments inherit the chat owner for access; a chat effectively owned by another account — directly, or via its project — is refused and unchanged, and an ownerless chat in the claimer's own project records the claimer as its direct owner. The claim is recorded in the audit log as well as on the row, and a chat-generated-media blob referenced only by the newly claimed chat becomes claimable afterwards. This completes the Phase 2 claim endpoints; the next steps are inferable auto-adoption (dry-run first), quarantine, and enforcement.
- Inferable legacy ownership can now be adopted by an operator, dry-run first: a read-only report lists exactly which legacy uploads, chats and chat-generated-media blobs would be adopted and by whom (with the foreign-key chain for each row), and adoption is a separate explicit step that writes an audit record for every row before setting its owner in a single transaction, with a rollback that restores exactly those rows to ownerless. Rows whose owner cannot be inferred unambiguously — linked to projects of different owners, referenced by chats of different owners, unreferenced, or already effectively owned — are listed as excluded and never adopted. Adoption runs only as an operator command against a copy of the database; there is no web endpoint for it. This completes Phase 3; the next steps are quarantine of unknown rows and enforcement.
- Unknown legacy rows are now quarantined, not deleted: a read-only operator retention review lists exactly the inventory-unknown rows with their retention clock (creation time plus the operator-set retention period) and eligibility, and removal is a separate explicit per-row action (reviewed report + confirmation + matching retention period) that deletes exactly that row in one transaction with an audit record written first. Quarantined rows stay legacy-readable, are not hidden, and keep their (absent) owner. Removable: ownerless uploads, chats (with their own messages), ownerless media sidecars with a timestamp, and ownerless design rows with a creation timestamp (row plus its design directory under the review's designs directory, removed after the commit; a row whose directory is already missing still succeeds). Never removable here: messages (with their chat), generated-media blobs (prune-only, no timestamp), disk directories with no design row (no timestamp, no row — removable only once the operator sets a review date for them, see below), and anything with no timestamp. Removal runs only as an operator command against a copy of the database; there is no web endpoint for it. This completes Phase 4; the next step is enforcement.
- Quarantine removal of an ownerless upload or chat now also deletes the notebook sources backed by it (file sources via their file reference, URL-ingested sources via their stored file id, chat sources via their chat reference), in the same transaction, so no dangling source is left behind — including sources another account added, since the operator command has no signed-in account to scope to. Sources pointing at other files or chats, and the notebooks themselves, are untouched. The count of removed sources is reported with the removal result.
- Deleting a file no longer leaves a dead attachment behind: the file's reference is removed from every message that mentioned it, on both delete paths (your own file delete and the operator's quarantine removal), including messages in another account's chats — the message text itself is untouched, only the broken attachment button goes away. Project links to the deleted file are removed the same way. A message left with no attachments stays valid, and attachments that pointed at files deleted before this change still show the file as unavailable instead of breaking the conversation.
- Enforcement is now the last completed migration phase: legacy original files stay un-downloadable and un-deletable by every account while remaining listable and previewable; the system-backup download endpoint is removed (it exported the whole database plus uploads to any authenticated user, bypassing per-file ownership — backup is now the operator command-line backup only); and media serving now defaults to owner-required, so a legacy media file is no longer served to any account that merely knows its address, while it stays reachable through a message that references it, in chat pipelines, and in its owner's own media jobs. Owned and claimed media are unchanged. No legacy row is deleted, quarantined or re-owned by enforcement. This completes Phase 5 and the migration plan; the affected requirements stay partially implemented (the single-owner-legacy end state is now decided — see below — and the remaining items are the deliberate residuals).
- A legacy chat can no longer be deleted by any account that can see it: deleting a chat now requires being its effective owner — directly, or via its project — so a chat owned by another account returns a refusal instead of being deleted, and an ownerless chat with no project must be claimed first. A successful delete is recorded in the audit log. Reading, renaming and claiming a legacy chat are unchanged.
- Retrieval no longer returns passages from a legacy file with no recorded owner to an account with no link to it: a file's passages are retrievable only by its owner, or — while it stays ownerless — by an account linked to it through one of their projects or a chat they can see. An unlinked legacy file stays listable and previewable, and a legacy file used in your own project or chat keeps working in retrieval.
- Exports no longer silently hand ownership to the importer: chat and project exports now record who owned the content, so importing a chat or conversation that belonged to no one (or to someone else) brings it in ownerless instead of making it yours — an ownerless chat in your project stays visible to you and can be claimed — and a legacy file excerpt in an imported project stays ownerless while a legacy document, note or web page is left out with a warning rather than re-owned. Old exports without that record still import as yours, as before. Saved-memory exports no longer include memories with no recorded owner, and memories can now be imported (legacy ones stay legacy, another account's are refused) and a legacy memory can be claimed, like a legacy file or chat.
- Provider API keys are now per-account instead of shared: each signed-in account stores, lists and deletes only its own keys, and chat, agents, teams, workflows and model listing all use the signed-in account's key. When an account has no key of its own, the operator's environment key is used as an explicit fallback. Keys saved before this change have no recorded owner: they are never used for anyone, appear in Settings only as "Legacy key — re-enter to use" with no part of the key shown, can be removed by any signed-in account, and are replaced by an owned key when an account re-enters the key. Saving or deleting a key is recorded in the audit log. OAuth-connected services and the Smart gateway follow the same per-account rule.
- The single-owner question for legacy content is now decided: the end state is that every legacy row ends up owned by exactly one account — through claiming it, operator adoption of inferable rows, or quarantine removal — while a row nobody has claimed stays readable by the accounts that legitimately use it, and merely opening or previewing it never claims it for the reader. Ownerless forever is the accepted outcome only where single ownership is impossible or meaningless: generated-media blobs referenced by chats of different owners, legacy provider keys (never used for anyone), disk files and design folders with no database record, and inert search-index leftovers. Retrieval keeps the owner-or-linked rule: a legacy file you use in your own project or a chat you can see keeps working in retrieval. Importing a project still leaves out legacy documents, notes and web pages with a warning instead of re-owning them or hiding them in a place no account can open.
- A disk file with no record in the quarantine review (media bytes with no sidecar, a malformed sidecar, or a sidecar with no creation date) can now be given a review date by the operator: the new set-review-date command records an effective creation date in an operator-side dates file, the review then applies the normal retention period to it, and removal follows the usual reviewed, confirmed per-row path with an audit record written first. The date can be changed or cleared (clear-review-date), future dates are refused, and no date is ever guessed from the file's modification time. Generated-media blobs stay out of scope.
- Deleting a file no longer leaves a dead reference on its crawl pages: each page that pointed at the deleted file now shows no indexed document instead of an id that no longer exists, on both delete paths (your own file delete and the operator's quarantine removal) — the crawl page itself (its address and title) is kept. Notes saved from a chat keep their link to that chat after the chat is deleted, and transform results and insights keep their link to the source they were made from after that source is deleted, since those links are a record of where the content came from, not something to follow. A workflow that lists a deleted file still runs: it simply returns passages from the files that still exist. References that pointed at files deleted before this change are left as they were.
- Files stored under uploads with no database record are no longer invisible to the quarantine review: the operator review and the ownership inventory now list them as uploads (a file that belongs to a listed or owned file record is never listed as one, and folders under uploads — media files and design-system files — keep their own handling), and the operator can give one a review date with set-review-date so it becomes removable through the usual reviewed, confirmed per-row path, deleting only the file itself. No date is ever guessed from the file's modification time.
- A design folder with no database record can now be given a review date by the operator, the same way as a record-less file: set-review-date records an effective creation date, the review then applies the normal retention period, and removal deletes the whole folder through the usual reviewed, confirmed per-row path with an audit record written first and no database row to delete. If the folder gains a database record in between — for example, someone claims it — the folder follows that record's own retention clock instead. A folder that is a link to another folder is never removed through the link. No date is ever guessed from the folder's modification time.
- Deleting a file no longer leaves its search-index passages behind: your own file delete already removes them, and fails with a retryable error instead of deleting the file if the search store is unavailable; the operator's quarantine removal reports that the passages are still there (the operator tool cannot reach the search store) and names the new prune-orphan-chunks command that removes passages whose file no longer exists, including passages left behind by earlier removals. Passages of files that still exist, and of files waiting for a retried delete, are never touched. Deleting a chat never removed any file's passages and still does not.
- Image Studio, image edits, media jobs and media graphs store their generated images in the submitting account.

- Files can upload documents, filter by project, and add or remove project links. File search and extracted text previews offer keyboard retry.
- Files keeps a selected upload pointed at its chosen destination while the file list is filtered. Projects preserves upload, new conversation and snapshot drafts until the user submits or discards them.
- Settings writing preview keeps pasted text across workspace switches and shows results for the latest check.
- Chat and Inspector distinguish files and other supplied context from numbered citations. Overlapping replies keep separate source records.
- Model Fit retries the same Ollama download after a status error and asks before deleting a model. Local benchmark selections use the Ollama provider, while remote benchmarks need explicit consent.
- Saved-content search retains available results and retries sources that timed out or failed.
- Settings presets report submitted changes and show any failure beside the controls.

#### Study, Teams and Library

- Study generates lessons from edited outlines. Topic, answer, outline and quiz drafts belong to their originating workspace. Suggested answers are available through an explicit reveal control.
- Study can prepare narration for the visible lesson or scene. The inline player supports pause and replay. Suggested answers stay out of the narration request, and the lesson remains readable when audio is unavailable.
- Study can also narrate selected text within the visible lesson, including shorter selections from passages that exceed the voice limit.
- Study warns before closing during submitted narration preparation. Temporary player sessions leave memory after playback or expiry.
- Study scenes keep the introduction, later sections and fenced code. Returning to the full lesson warns about unfinished answers.
- Teams keeps a specialist retry tied to its original task and warns before closing while the request is pending. The account that started the run owns specialist cancellation.
- Study and Teams render rich Markdown and let users scroll wide tables with the keyboard. Teams keeps partial specialist output through failures and replaces it when a retry succeeds.
- Skill Import keeps text after a failed browser save and preserves newer edits when a URL or file finishes loading.
- Library keeps unsaved skill and pack versions across section switches. Pack controls and skill details load independently of recommendations.

#### Routing, connected services and model comparison

- Routing rules can be edited and reordered with the keyboard. The new priority applies immediately while Settings saves it.
- The unused enhanced provider-routing prototype's LiteLLM fallback, stream wrappers, event conversion and saved-config reload are fixed, and the prototype now defaults to disabled; it is still not connected to Chat, so Chat routing behaviour is unchanged.
- Connected Services offers retryable loading and disconnect actions. Gateway configuration keeps later endpoint and key edits when a submitted save finishes.
- Compare preserves the prompt after an interrupted stream and makes model provider labels visible in the pickers. A submitted Arena vote can retry as the same vote.
- Compare lists which providers receive the prompt and retains earlier model entries after a partial refresh.
- Documents and Compare show Markdown tables and code samples with keyboard scrolling. Markdown diagram previews can be retried, expanded and collapsed.
- Conversation actions support arrow-key navigation. Restoring an archived conversation cancels the older history search before refreshing the list.

#### Upgrade notes

- The existing Files API accepts an optional `project_id` filter for projects owned by the signed-in account.
- Saved reply evidence can carry a `prompt_context` purpose in the existing citations field. Earlier saved file and memory evidence remains readable.
- The canonical provider error event can include `retry_after_seconds` when the upstream response supplies a usable delay.
- Model catalog records can include the provider's display name in `provider_label`.

- The lesson API accepts an optional `outline` array. Existing lesson requests can continue to send the topic and an optional model.
- The Arena vote API accepts an optional 32-character hexadecimal retry key. It scopes that key to the signed-in account and uses the existing vote ID column. Saved votes from older clients still appear in that account's leaderboard.
- Routing priority uses the existing order of the saved `routingRules` array. The first enabled rule with a matching keyword selects the model.
- Earlier implementation and schema notes are linked from the [current state](docs/planning/CURRENT_STATE.md) and [architecture reference](ARCHITECTURE.md).
- P1 response-quality closable stragglers (SG-0178, SG-0183): adaptive technical depth now rests on a deterministic per-conversation proficiency signal — `infer_proficiency` scores an explicit self-stated level (decides outright, most recent wins), terminology density, and prior topic depth (code fences, long questions, repeated topics, detail triggers) from the current chat's own user turns only, nothing stored across chats or accounts; expert maps to high depth and beginner to low depth, only when no explicit trigger fired, intermediate leaves depth automatic — measured by a 17-case labelled eval (17/17, 0 false confident calls on the ambiguous slice). Corrective follow-ups ("fix it", "that's wrong", "step 2 is wrong") now resolve deterministically to one unit of the previous assistant reply (fenced code block, numbered step, or paragraph); a bare correction resolves only against a single-unit reply, an ordinal resolves to the named unit, and an ambiguous correction is flagged (`[corrective reference unresolved: … — ask the user which part they mean …]`) instead of guessed — measured by a 20-case labelled eval (20/20, 0 false resolutions). The chat stream applies the corrective expansion first (precedence over the deictic expander) and the stored message keeps the original text. A route-level test caught the first flag wording ("unclear") tripping the clarification gate, so the flag says "unresolved" and no appended note may carry an ambiguity trigger. All 2 rows Implemented; live-provider depth adaptation and correction behaviour stay blocked. Counts 658 Implemented / 75 Partially implemented / 0 Not implemented out of 733.
- Docs/process + backward-compat (SG-0173, SG-0174, SG-0602): the app now has an About surface — `GET /api/about` (version, changelog parsed live from the repo-root CHANGELOG.md, allowlisted in-repo documents served by `GET /api/about/doc/{name}`, and a support note naming the in-app documentation plus the project repository; no support e-mail or status URL exists, so none is claimed) with a Settings > General About section that renders it and opens documents in-app. Anonymous performance telemetry is now transparent and default-off: the persisted path was already gated on the analytics flag plus per-user opt-in, and the in-memory provider ledger is now gated the same way (one shared `is_telemetry_opted_in` helper, resolved once per chat stream); `analyticsOptIn` moved to Privacy & Data with a precise description and a disclosure block stating exactly what is collected (provider, model, latency, token counts, cost, success, redacted error category, bounded stream counts) and what is never collected (message text, identity, file contents, provider keys); `GET /analytics/my-events` lets each account inspect its own recorded events — nothing is ever sent anywhere. Backward compatibility is now pinned: the error envelope, pagination block, settings v0→v1 and snapshot v1→v2 migrations, and the `/version`, `/api/about` and settings GET shapes are covered by `tests/test_backward_compat.py`, and the policy (additive-only evolution; deliberate Phase 5 exceptions — HTTP backup removed, legacy originals refused) is documented in ARCHITECTURE.md §13.2. All 3 rows Implemented. Counts 661 Implemented / 72 Partially implemented / 0 Not implemented out of 733.
- Workspace-completeness (SG-0088, SG-0092, SG-0093): the Code workspace now has a unified Files tree — the signed-in account's uploads and code artifacts in one searchable place (upload preview on click, artifact open into Documents; no raw server-workspace listing, so another account's files never appear) — and agent file edits surface a capped unified diff in the run log (the terminal viewer from SG-0255 is unchanged and still shows raw command output). The Agents page gains a Tasks sub-view (the account's tasks with a status filter, per-row status advance, and a new-task form creating into a project), and run history in Activity now filters by task type (agent / code-agent / team) alongside title search and pagination. Projects gain project tasks on the existing task model (owner creates, members read, other accounts get the not-found answer; deleting a project detaches its tasks instead of deleting them) and a unified Knowledge list (conversations, files, documents, notes and webpages in one place, with Open and Remove). All 3 rows Implemented; live-model code execution and live-agent execution stay blocked. Counts 664 Implemented / 69 Partially implemented / 0 Not implemented out of 733.
- Ownership-residual (SG-0094, SG-0095, SG-0147): third-party links in rendered chat Markdown now open in a new tab instead of replacing Chat — the shared renderer retargets only external http(s) links to `target="_blank"` with `rel="noopener noreferrer"` (same-origin, fragment and mailto links untouched), proven by browser checks for the final and streaming renderers including a click that opens a popup while the app page stays put; wider generated formats are closed by enumeration (chat generates only images and audio, all already opening in dedicated tabs — no video generation exists). Other accounts' `kind="chat"` notebook sources surviving an HTTP chat delete are affirmed deliberate (the row is the other account's notebook data, and deleting it would be cross-account deletion without a gate), chat-generated-media blobs stay prune-only (no timestamp, no retention clock; deletion offered via the referencing chat), and legacy-upload cleanup is closed by the earlier claim/adoption/quarantine paths, re-verified here. SG-0095 stays Partial: legacy installation data (ownerless rows deliberately legacy-readable) and deployment-level isolation (inter-deployment isolation and DB-level enforcement) are re-decided as deliberate non-goals. SG-0094 and SG-0147 Implemented (live hosted acceptance stays blocked for SG-0094). Counts 666 Implemented / 67 Partially implemented / 0 Not implemented out of 733.
- Code-quality (SG-0590, SG-0591, SG-0592): every HTTP error now carries the pinned error envelope alongside the legacy `detail` key — one central `HTTPException` handler plus a request-validation 422 handler in `create_app()` (status, headers and `detail` preserved; machine code from a shared status map; validation details carry only `loc`/`msg`/`type`, never submitted values), with the CSRF 403 and the rate-limit 429 migrated to the same shape (the 500 path already returned it). Shared configuration now has one home per value: `Settings` gains the HTTP fetch/connect/probe timeouts (15.0/8.0/2.0 s, env-overridable) with a `http_fetch_timeout()` helper used by all seven fetch sites and six probe sites, and `tools/charts.py` owns the chart row cap (20) imported by data analysis and artifact capability. Duplication falls from 35 blocks / 458 lines to 23 / 281 (−39%): the provider `ProviderConfig` table is stated once in the registry (the facade attaches classes to it), `ALLOWED_MIME_TYPES` lives in `api_routes/common.py`, the reflection parser lives in `reflection.py`, and token hashing lives in a new leaf `backend/token_hash.py`. Two failures found by testing were batch-caused and fixed in the batch: a missing import in the workflow `http_fetch` node (unbound local) and one test asserting exact bare-`detail` equality (updated to the decided envelope shape — the only such assertion in the suite). All 3 rows Implemented. Counts 669 Implemented / 64 Partially implemented / 0 Not implemented out of 733.
- Live-model response-quality stragglers audit (SG-0184, SG-0185, SG-0186, SG-0187, SG-0189, SG-0192, SG-0305, SG-0362): audited by execution before deciding — 6 rows flipped, 2 stay Partial with exact live-provider blockers. SG-0187: confident non-English detection (existing voice stopword detector, 7 European languages, unknown-never-guessed) now drives a reply-in-that-language prompt line, measured by an 18-case labelled eval (18/18, 0 false non-English calls). SG-0186/SG-0362: quoted/coined terms (double-quoted spans, capital-initial single-quoted spans, "call … <CapitalizedWord>" coinages) from the current message and history now drive a generic preserve-terms prompt line (terms never echoed into the prompt), with a verbatim-preservation checker including a two-reply consistency pair. SG-0185: long explicit no-preamble requests now route to the concise line (requests *for* an introduction do not fire). SG-0192: detailed answers gain a headings prompt line plus a heading checker (≥300 words needs a heading). SG-0305: the chat stream route now runs the uncertainty checker on the actual reply when the request expressed uncertainty, storing the result in `generation_details` with an SSE event and Inspector row on failure — never a gate or rewrite (a route test caught the post-processor prepending its own hedge to flat ambiguous replies, so the flag measures the delivered reply). SG-0184 and SG-0189 stay Partial: automatic format choice has no non-arbitrary ground truth (a 2-step how-to fails the ≥3-step checker), and "difficult question" has no non-arbitrary local definition. Counts 724 Implemented / 9 Partially implemented / 0 Not implemented out of 733.

### Phase 19 (2026-12-14)

- Chat Agent gains opt-in "Plan first": the agent shows numbered
  steps for your approval — edit, add notes, skip, or reject —
  before changing anything. Tool approvals still ask during the run.
- Automations are harder to run twice by accident: the same
  idempotency key can no longer start two runs at once, resuming a
  paused run twice no longer executes its remaining steps twice,
  and a failed scheduled run no longer marks an unrelated running
  run as failed.
- A saved "never allow" choice for delete/publish/spend tools in
  chat is now honoured instead of asking again.
- Agent tool calls that reuse one call id each run once, and a
  tool reporting failure is no longer shown as success.

### Phase 18 (2026-12-14)

- Research plans can be reviewed and approved or rejected before
  they run; the approved plan is the one that runs.
- Web extraction is deeper: spreadsheet-ready tables, page
  metadata, feeds, classified links, and document URLs (feeds,
  PDF, CSV, JSON) handled directly.
- Everyday tools grow, all without AI: loan/EMI, GST, discount,
  currency at your own rate, dates and age, text tools, colour
  contrast checker, and a photo shrinker that strips location
  metadata.
- Automations and the agent no longer report fake success: empty
  or cut-off work is recorded as the failure it is.
- UI round 11: keyboard access, honest truncation notes, plain
  error wording, calmer toasts.
- Large document compare no longer hangs; extraction and the MCP
  pump are hardened against pathological input.
