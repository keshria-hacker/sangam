# FIX19-CONTENT — content / buttons / usability / accessibility

Base `e8478332` (729/4/0), branch `fix19-content`, worktree
`~/workspace/sangam-fix19-content`. Phases stopped, no new features,
no push/ZIP, language expansion held (English source copy only).
Mobile protected: coarse-pointer rules unchanged except the busy
dimming below; desktop geometry unchanged. First load **447,133 B
gz** vs base 446,367 (+766; toast normalisation, plural helper,
noscript, busy-state CSS — budget 455,000 unchanged, 7,867 headroom).

## Defect groups fixed (10)

1. **Non-destructive confirms were red** — `showConfirmDialog`
   defaults `danger=true`; Import (life data, notes), Download
   (model file), Restore version (agent, workflow), Share by link,
   Send email and Use reviewed text all rendered a red danger
   button for a safe action. Each now opts out (Share is red only
   when stopping sharing). Executable audit in the test pins the
   safe-label set against the default.
2. **Toast handed an Error object** — chat's web-page save passed
   the Error itself as the message: reading time became NaN (the
   toast dismissed itself at once) and the text read
   "ApiError: …". Toasts now normalise Error objects and raw
   "HTTP 500"/generic strings to plain words centrally, duration is
   always finite, focus moving inside a toast no longer re-arms
   dismissal under the reader, and evicting the focused toast
   (4-toast cap) returns focus instead of dropping it to `<body>`.
   Copy is plain: "Web page added to Knowledge", not "ingest URL".
3. **Busy buttons looked enabled** — busy state uses
   `aria-disabled` (focus is kept) but only two screens styled it;
   everywhere else the button looked ready and silently ignored
   clicks. One global dimmed/`cursor:wait` rule, with unavailable
   menu options keeping readable styling.
4. **Slash menu hid unavailable modes** — `/think`, `/agent`,
   `/research`, `/council` simply vanished when the current model
   could not run them, so they looked broken. They now stay in the
   menu with the plain reason ("Choose a model with adjustable
   reasoning."), `aria-disabled`, Enter/click explains via toast
   and keeps draft + menu, and the highlight lands on the first
   command that can actually run. Hint now says Enter **or Tab**
   (Tab always worked; the hint lied by omission) in both menus.
5. **Trigger hint rows inserted nonsense** — `$` with no skills
   offered a selectable "$skill" row that inserted "Use the skill
   skill: "; `#` offered "#https://…" which inserted
   "[knowledge: url]". Hint rows are now `aria-disabled` and do
   not run; `@chat`/`@file` descriptions say honestly that they add
   the word and you type which one you mean; "ingest" → "save this
   web page".
6. **Manual API errors bypassed plain wording** — 75 sites checked
   `res.ok` by hand and threw the raw detail or "HTTP 500" /
   "Export failed (HTTP 500)", past the plain-wording map the
   central client (and, since fix18, streaming) uses. A 5xx detail
   or bare status code could reach a toast/status line verbatim.
   `plainApiMessage` is exported and every manual site routes
   through it; authored 4xx detail still wins. Audit test: no
   `throw new Error(...HTTP ${...})` remains, every user imports it.
7. **Lazy "(s)" plurals on beginner surfaces** — ~45 counts read
   "file(s)/note(s)/model(s)/device(s)…" across email, model fit,
   notebooks, watched folders, media, night queue, settings
   (devices, profile, security, budgets, distribution,
   personalisation), teams, voice studio, workflows, library,
   polish, spreadsheet notes, code-agent commit and knowledge
   packing. One `plural()` helper in `shared/utils.js`
   ("1 file" / "3 files", locale-formatted), verb agreement where
   the sentence needed it ("1 cell does not match").
8. **Search overlay** — focus buttons showed raw lowercase values
   ("all", "docs"); now plain labels (All, Documents…). The status
   line named the search provider (developer depth in a beginner
   line) and zero web results had no empty state; both fixed.
9. **No-JavaScript blank shell** — with JS off, Sangam was an inert
   blank page. A plain `<noscript>` message now says what to do.
10. **Code line numbers below AA** — tertiary text at 0.6 opacity
    measured 2.66:1 (light) / 3.46:1 (dark) on the code ground;
    opacity removed → 6.31:1 / 7.48:1. Main text/semantic tokens
    re-measured on their darkest grounds in both themes: all
    ≥4.77:1, no change needed. Touch targets re-audited: the 44px
    coarse floor already covers primary/small/icon/composer/tab/
    summary controls; no change made.

## Tests

- `tests/test_fix19_content.py` — 9 passed (executable confirm-
  danger and manual-error audits, node-run `plural()` and
  `plainApiMessage()` behaviour, first-load ≤ budget).
- Affected suites in one isolated run: fix18/fix17/fix14 content,
  streaming, fix13-uiauto, p16-ui-round9, p6b-accessibility —
  56 passed, 2 failed. The 2 failures are the pre-existing
  `test_p6b_accessibility` pair already recorded in FIX18-CONTENT
  (rules it reads from `style.css` moved/renamed before fix18);
  not caused here, left for the seam.
- `node --check` clean on every changed JS file (44 files).

## Honest remaining

- Developer-depth surfaces still use "(s)" plurals (runs, eval
  suites, quality, devqa, knowledge graph diagnosis, engineering)
  and terms like dataset/endpoint where the audience is technical;
  beginner surfaces were swept. ~55 such sites remain.
- Authored backend 4xx detail still reaches the reader verbatim by
  design (it is usually specific and plain); a badly worded server
  detail would still show. 5xx/generic wording is now plain on
  every path found.
- `@chat`/`@file`/`#folder` insert visible text tokens the model
  reads; there is no resolved reference picker behind them. The
  copy now says so, but a real picker is a feature, not a fix.
- Toast dedup refresh does not re-announce to screen readers.
- Not verified on Abhishek's laptop/phone; local tests only.
