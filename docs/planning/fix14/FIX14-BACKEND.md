# FIX14 hunt — BACKEND/CODE correctness + security

Branch `fix14-backend`, base `0fc7bf11` (FIX13 final), worktree
`~/workspace/sangam-fix14-backend`. Phases stopped, no new
features/tools/settings/routes/tables, no push/ZIP, `.venv-linux`
never staged, no frontend change. Flagged decisions (voice
cloning/FaceSwap/analytics/OS tweaking) untouched, language held,
4 Partials honest. Email still never auto-sends; automations
never auto-activate.

## Defects fixed (6 groups, 4 commits)

1. **Email header injection / plain errors** (`email_inbox.py`,
   `d4209ef8`): a CRLF subject, display name, attachment filename
   or content type saved happily, then `EmailMessage` raised a
   bare `ValueError` at send time — a 500 for header injection
   the stdlib refuses. Corrupt recipient rows and lone-surrogate
   bodies did the same. Header text is now collapsed to one line
   at normalise time (draft subject, account from-name,
   attachment name, reply subject/In-Reply-To/References) and
   re-cleaned/re-validated in `build_mime` for legacy rows;
   content types must be a plain `type/subtype` token; any
   remaining stdlib refusal becomes a plain `EmailError` (422).
2. **ICS line injection** (`calendar_events.py`, same commit): a
   bare CR in title/description/location was not escaped, so
   `"Real\rSUMMARY:Fake"` exported a second SUMMARY and
   `"x\rBEGIN:VEVENT…"` injected a whole event into the export
   and CalDAV pushes (verified round-trip through our own
   parser). CR/CRLF now escape to `\n`; UID is escaped; a corrupt
   TZID exports as UTC instead of breaking out of the DTSTART
   line or crashing; folding tolerates lone surrogates.
3. **YAML alias expansion** (new `yaml_safety.py`;
   `openapi_tools.py`, `cassette.py`, `persona_registry.py`,
   `skills/{package,packs,provenance,discovery,registry,
   conformance,verify}.py`, `059a325b`): `yaml.safe_load` has no
   expansion budget — a ~15 KB spec/manifest with nested aliases
   expanded to a 100 MB+ structure (probe-verified). Every
   `safe_load` site now uses `safe_load_bounded`, which composes
   the node tree and counts nodes/scalar chars *as expanded*
   (100k nodes / 8M chars; self-referential anchors count until
   refused), plus capped file reads for manifests/cassettes.
   Legitimate anchors still load. Malformed OpenAPI shapes
   (non-list `parameters`, non-list `schemes`, deeply nested
   JSON) are plain refusals/skips instead of TypeError/
   RecursionError 500s.
4. **Corrupt skill/pack/persona files crashed loaders** (same
   commit): list frontmatter (`AttributeError`), non-UTF-8
   pack.yaml/SKILL.md/persona (`UnicodeDecodeError`), and
   unterminated frontmatter (split `ValueError`) each bricked a
   catalogue load. All now skip/refuse plainly; pack
   skills/templates/themes must be lists (a string no longer
   iterates into per-character entries).
5. **Git pathspec magic bypassed the secret-file refusal**
   (`code_workspace.py`, `crew.py`, `run_verification.py`,
   `77037515`): whole-repo and `"*.env"` diffs returned `.env`
   contents verbatim, and `commit_paths(["*.env"])` staged and
   committed it (basename check saw `*.env`); `commit_paths(["."])`
   committed every changed secret file. User paths now ride as
   `:(literal)` pathspecs (status/diff/log/commit/verification),
   every diff carries `:(exclude,glob,icase)` secret excludes
   mirroring `SECRET_NAME_RE`, and commit checks the expanded
   candidate set (working tree + staged) for secret-like files
   before staging anything. Crew and run-verification diffs also
   skip secret-like untracked files and never follow a symlink
   out of the worktree (an untracked link rendered its target).
   Secret file *names* still list in status/tree; contents
   never render. Review gate still blocks on the status finding.
6. **Import surrogates + connector manifest** (`foreign_chat_import.py`,
   `connectors.py`, `6b5158fd`): a foreign export carrying lone
   surrogates (`\ud800`) crashed the fingerprint hash; they now
   import as U+FFFD. The connector manifest loopback check
   accepted `127.0.0.1.evil.example` as loopback (token exchange
   refused it later, but the authorize redirect still went
   there) — exact loopback only now, matching
   `resolve_configured_url`. `authorize_url` merges params into
   a URL already carrying a query/fragment instead of appending
   `?…` after it (provider never saw state/client_id).

Checked and found OK (no change): SSRF pinning core and public
share surfaces (chat/agent/note/artifact), PAT authority,
approval/budget/KV claim races (already atomic/locked),
owner-scope on `db.get` routes (parent-scoped), workflow export
scrub key/text lists, gateway error scrubbing, OAuth state
single-use, media-fetch proxy pinning, everyday XML/JSON
recursion guards.

## Tests

`tests/test_fix14_backend.py` — 9 tests (email CRLF battery +
corrupt recipient, ICS CR/TZID round-trip, YAML bomb + legit
anchor + recursive anchor, malformed OpenAPI shapes, corrupt
skill/pack/persona battery, git diff/commit pathspec bypass on
a real repo, crew/verification secret+symlink, import
surrogates, connector manifest/authorize URL).

Isolated runner, exactly as assigned
(`--cached-embeddings --scratch-dir /dev/shm/sangam-fix14-backend`):
fix14 suite 9 passed; related suites all green — email +
calendar + OpenAPI tools + foreign import 21 passed;
code-workspace + crew + skill packs/registry/discovery/
provenance 52 passed; connector acceptance + skills 33 passed.

## Residuals / honest limits

- No zero-defect claim; owner laptop/phone retest is the real
  proof. Nothing here ran on his devices.
- `resolve_url` still resolves DNS synchronously on the event
  loop in several async callers (slow-DNS hostname can stall the
  app for the resolver timeout). Recorded, not fixed here:
  making every caller threadpool the resolve is a wider seam
  change than this hunt's scope.
- Notify webhook/ntfy/Discord/Slack targets remain
  owner-configured URLs by design (own-server channels); no
  SSRF change made there.
- A directory commit that would include a secret-like changed
  file is now refused whole (list files explicitly) — deliberate
  guardrail behaviour change, named in the error.
- No push. Parent integration (seam) still required.
