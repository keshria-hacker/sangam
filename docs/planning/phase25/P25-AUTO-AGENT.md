# P25-AUTO-AGENT — inlet-filter decision + automation/agent hunt (Phase 25)

Branch `phase25/auto`, base `728c9ff1`. Counts unchanged: 729 / 4 / 0.
Language held, flagged decisions untouched, no push/packaging.
No new routes/tools/tables/Alembic (head stays 66). One lazy-loaded
Settings hint added (not first-load). Email still has NO agent send
tool (pinned in the new suite); AI-drafted automations still never
auto-activate; delete / publish / spend still wait for approval.
P24/P23 records were read first; nothing below repeats their fixes.

Failing-first: `tests/test_p25_auto_agent.py` (15 tests; 10 failed
pre-fix, no-filter/working-filter/email-guard passed).

## Decision: inlet (privacy) filters fail CLOSED

Recorded leftover from Phase 24: "inlet-filter timeout still sends
unredacted (fail-closed is a product decision)". Decided on the
merits: **fail closed**.

Reasoning:

- The Settings promise is "hide text before your messages are sent
  to a model" / "filters only guard what leaves this machine". A
  filter exists precisely because that text must not leave. Sending
  it unredacted when the filter times out breaks the promise in
  exactly the case the owner was protecting against — and did so
  silently, so the owner would never know to stop trusting it.
- The failure modes are owner-fixable and visible: a pattern that
  times out on a long message, a stored list that no longer
  validates (e.g. saved before the P24 guards), a corrupt settings
  blob. A blocked send names the place to fix it
  (Settings → Your actions & filters), spends nothing, and loses
  nothing — the typed prompt is preserved by the chat UI's
  failed-turn handling, and automation/agent runs record the plain
  refusal in history.
- Fail-open's only benefit was availability: chat keeps working
  with a broken filter. But availability bought with a silent
  privacy leak is the wrong trade for a feature whose whole job is
  privacy, and the owner can restore availability in one visit to
  Settings (fix or switch the filter off — a switched-off filter
  never blocks, and no filters at all passes straight through).
- The block message echoes neither the pattern (a literal pattern
  IS the secret it hides) nor the message text, because the error
  can land in run history, gateway responses, and logs.

Implementation: the send path (`llm._efficiency_prepare`, both
stream paths, so chat/gateway/agents/automations alike) reads
filters strictly (`load_filters_strict`: unreadable blob, unreadable
or non-list filter list, or a stored filter that no longer
validates all raise) and any failure to read or run them raises
`FilterBlockedError` with the plain message. Chat surfaces it as a
terminal ERROR event (budget-refusal shape, no provider call); the
gateway maps it to a 400 `privacy_filter_blocked`; other callers get
the plain exception. The Settings screen keeps its tolerant read so
the owner can repair there, but now says when saved filters are
unreadable (`filters_unreadable`) instead of showing "No filters
yet" while sends are blocked; the section copy states the
fail-closed promise. Filter preview is honest too: a timing-out
pattern is a 422 naming the filter (was a 500), and corrupt saved
filters preview as an error, not "nothing to hide".

## Findings fixed

- **Filters never looked inside `content_parts` / list content.**
  Providers put those shapes on the wire INSTEAD of the plain
  string for image/audio messages, so the text part — the part
  that actually leaves — rode along unredacted even when the
  filter worked. Text parts now redact copy-on-write; image/audio
  parts pass untouched. Assistant/tool history stays as recorded
  (established boundary, see leftovers).
- **Weaker-model directives dropped or leaked markup.** A
  no-argument directive (or `arguments: null`) was dropped;
  `Create-Note` / `create note` name variants were dropped; a
  `{"tool_call": {...}}` wrapper was dropped; `<tool_call>` tags
  and an empty `tool` fence leaked into the text shown to the
  user. All repair now — syntactically only: a name variant maps
  only when it unambiguously names one offered tool (ambiguous or
  unoffered never executes), prose JSON that merely names a tool
  is not a call, and schema validation still gates execution. An
  unrepairable `<tool_call>` attempt also gets the bounded repair
  round, like a sangam-tool fence.
- **Secret scrubbing missed credential-bearing URLs and session
  ids.** A `webhook_url` (the URL itself is the credential — anyone
  holding it can post as the owner), a `dsn` / `connection_string`,
  `sessionid=` / `csrf_token=` values, and signed-URL query secrets
  (`?sig=` / `?key=` / `?signature=`) rode into shared bundles, run
  history/exports, and the approval tray preview. They scrub now
  (webhook/DSN named in `scrubbed` for refill; ordinary URLs like
  `?theme=dark` stay readable).

## Evidence

- New file: 15 passed. Pre-fix: 10 failed / 3 passed (the
  gateway/settings pins were added with the fix).
- Isolated (`run_isolated_tests.py --cached-embeddings
  --scratch-dir /dev/shm/p25-auto`): new + P23/P24 auto/agent +
  P8-EXT-1 + P24 perf/stress + P9/P10 agent-live **88 passed**;
  earlier in the batch, new + P20–P24 auto/agent + P8-EXT-1 +
  P24 perf/stress **93 passed**, P10-auto + P1 security + batch10
  agent skills **51 passed**, and P7-4 gateway showed
  **2 `/dev/shm`-full artifacts** (database-or-disk-full in
  fixture setup while sibling batches shared the tmpfs; both pass
  standalone, 2 passed).
- Ruff: new test file clean; touched backend files at their
  pre-existing backlog counts.

## Honest leftovers

- A stored filter saved before the P24 validation guards (e.g. a
  catastrophic pattern) now blocks sends until the owner fixes or
  switches it off in Settings — intended, and the block message
  plus the Settings hint say so, but it is a behaviour change a
  returning owner will notice.
- Filters guard user-role content only. Tool results appended
  mid-run (a file the agent read, containing text a filter would
  hide) and assistant history still go to the provider as
  recorded; extending the filter there is a separate product
  decision (it would also redact data the model legitimately
  needs), not silently assumed here.
- A pattern spanning two text parts of one message does not match
  across the part boundary; each part is filtered on its own.
- A webhook URL blanked from a bundle must be refilled by the
  importer even when it was a harmless plain endpoint — safe and
  named in `scrubbed`, like the P23 credential-object choice.
- Live legs unexercised (no keys/devices): a real provider chat
  hitting the block, a paired device reading the tray, a weak
  local model emitting `<tool_call>` tags end to end.
- Carried: mutation-lock table growth (P20); a timed-out sync
  handler's thread may still apply its effect (P22).
