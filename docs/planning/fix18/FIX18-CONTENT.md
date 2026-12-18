# FIX18-CONTENT — content / copy / accessibility / usability

Base `8ba9f8bb` (2193 commits, 729/4/0), branch `fix18-content`,
worktree `~/workspace/sangam-fix18-content`. Phases stopped, no new
features, no push/ZIP, language expansion held (English source copy
only; existing packs keep their translations until a language round).
Mobile/speed protected: first-load **454,611 B gz** vs the fix17 seam
pin 454,676 (−65; head-comment compression in `index.html` paid for
the added rows/handlers). Desktop geometry unchanged except the
coarse-pointer switch floor.

## Defect groups fixed (12)

1. **Stale identity** — PWA manifest still sold a "Universal AI Chat
   Platform" for "every LLM provider" with a #121315 splash against
   the Paper-light default. Name/description now match the title/meta
   ("your all-in-one AI workspace"); theme/background `#F3EDE0`.
   Same stale phrase removed from `app.js`/`style.css` headers.
2. **Shortcuts dialog incomplete/misleading** — 6 of 35 rebindable
   actions missing (search-everything Ctrl+Shift+F, shortcuts-help
   Ctrl+/, Alt+2…5 collapsed into the Alt+1 row so rebinding them
   never showed); send row claimed only Ctrl+Enter. All 35 rows now
   present (executable audit vs `SHORTCUT_ACTIONS`), send row says
   Enter also sends on wide screens by default.
3. **Auth steps** — forgot/reset were not forms: Enter in a field did
   nothing; the modal dialog kept the sign-in accessible name on
   those steps; loading sub-line claimed a "secure connection" even
   on plain http; sign-in description was a jargon fragment ("Your
   providers and conversations, on this device."); welcome hint said
   "Tap anywhere" on desktop. Enter now submits the step, dialog
   name follows the step heading, copy is plain and true.
4. **Streaming errors bypassed plain wording** — `streamChatCompletion`
   threw the raw detail/status text, so a 5xx detail or "Internal
   Server Error" could reach the reader; the non-streaming path
   already humanised. One shared `plainApiMessage` now serves both;
   raw detail stays on `error.detail`.
5. **Keyboard-unreachable file pickers** — 8 import labels (calendar
   .ics, life data, spreadsheet, design guide, notes, distribution
   package, devqa file, workflow bundle) wrapped a `hidden` file
   input: mouse-only. Inputs are now focusable `sr-only` with a
   `:focus-within` ring on the label. Coarse-pointer switch target
   raised to 44px height (was 40×23).
6. **Switch names contradicted state** — checkbox switches flipped
   Enable/Disable in their accessible name while also reporting
   checked ("Disable X, checked"). Names are now stable subjects
   ("Trigger X on", "X skill pack on"); checked carries on/off.
   Automations terminology unified: "New connection" opened a "New
   integration" form — all user copy now says connection; "Last
   fired/Next fire" → "Last run/Next run"; "(unnamed …)" → "Untitled …".
7. **Distribution confirms/plain copy** — Revoke link/everything/
   widget confirms had a default "Delete" button; now each button
   names its action. Intro and "Annotation evals" → plain words
   ("Test sets from your ratings", dataset kept one step deeper);
   "page(s)/widget(s)" → real plurals.
8. **Silent status lines** — avatar-photo note and voice-engine
   status updated with no live region; both `role="status"` now.
   Surface prose toggle kept a "Show details" name while open
   (label-in-name broke on expand) — name flips with the visible
   words; a derived name for a number field no longer says "… text".
9. **Setup misreported state** — theme select fell back to Ink-dark
   on a Paper-light install and omitted High contrast/OLED, so it
   lied about the current theme; provider fallback showed lowercase
   ids ("openai"); "private AI workspace… under two minutes" was an
   unverifiable claim; Enter in the API-key field did nothing;
   "local model(s)". All fixed; Enter tests+saves the key.
10. **Table headers** — team monitor and render-check tables had
    unscoped `<th>` and an unnamed actions column; `scope="col/row"`
    plus an sr-only "Actions" header.
11. **Beginner plurals/units** — chat/life/chat-panels copy used
    note(s)/file(s)/notification(s)/version(s)… and KiB/MiB/PCM;
    now real plurals and KB/MB/WAV. Knowledge-sources count/scope was
    title-only; the accessible name now carries it.
12. **Toast reading time** — every toast vanished in 4.2s, long
    errors included. Default duration now scales with text length
    (4.2s floor, 12s cap); caller-set durations unchanged.

Stale pins updated to the new copy: `test_p6b_accessibility`
(switch/connection names, "Loading connections…" — already the copy
at HEAD), `test_fix13_uiauto`, `test_p16_ui_round9`.

## Tests

- `tests/test_fix18_content.py` — 13 passed (incl. executable
  shortcuts-coverage and file-picker audits, first-load ≤ pin).
- Affected suites: fix17-content, fix14-content, fix15-ui, fix16-ui,
  p9-welcome, p9-flow, fix8-uiux, p7-14-distribution, p8-ui2-surface,
  fix13-uiwelcome, fix13-uiauto, p16-ui-round9, streaming — passed
  in the same isolated runs (70 + 43 passed across two runs).
- `node --check` clean on every changed JS file.

## Honest remaining

- Pre-existing failures at HEAD, not caused here, left for the seam:
  `test_p6b_accessibility` ×2 (rules it reads from `style.css` moved
  to `surfaces.css`/renamed before this round) and
  `test_fix16_smoke::test_smoke_locators_use_current_plain_labels`
  (smoke harness still locates 'Generate with OpenRouter').
- Developer-depth surfaces still use "(s)" plurals (code-agent,
  spreadsheet notes, model-fit) and terms like dataset/endpoint
  where the audience is technical; beginner surfaces were swept.
- `data-i18n-aria="knowledge_sources"` can still overwrite the
  count-carrying name when a language pack applies; the count
  returns on the next scope sync.
- Welcome tap-hint English source changed; existing language packs
  still carry the old "tap anywhere" translation (language held).
- Contrast tokens audited: secondary/semantic text ≥4.5:1 on the
  grounds they sit on in both themes; disabled text is below that
  by design (exempt, and not used for information). No change made.
- Not verified on Abhishek's laptop/phone; local tests only.
