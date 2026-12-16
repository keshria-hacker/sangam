# P29-QUALITY — calm, honest startup output (Phase 29)

Branch `p29-quality`, base `7fc43bcd`. Counts unchanged: 729 / 4 / 0.
Language held, flagged decisions untouched, no push/packaging/
white-box/black-box. No route/tool/table change: 65 agent tools
before and after, API field names unchanged.

## The defect (Abhishek's laptop photo, 2026-12-15)

Sangam was running (`Application startup complete`, uvicorn https
:8001, `GET /api/auth/status` 200) but the startup window looked
broken, so he concluded it was "unable to run":

- dozens of `Tool 'create_project' already registered, overwriting`
  lines (likewise `list_goals_tasks`, `create_goal`, `edit_photo`,
  `extract_web_page`, `everyday_tool`, …);
- literal `Registered %d skill packs`, `Included routers warmed: %d`;
- `UserWarning: Field name "schema" in "OutputValidateIn" shadows an
  attribute in parent "BaseModel"`;
- no plain line saying Sangam is running and which address to open.

## Root causes and fixes

1. **Duplicate registrations.** `backend/tools/builtin.py`
   auto-registers all 65 builtin tools on import, and
   `initialize_extensions()` then called `register_builtin_tools()`
   again unconditionally — every tool warned and overwrote itself.
   The extension registry had the same shape: every startup sync
   (tools, skills, capability manifests, skill packs) re-registered
   identical manifests with a warning. Fixed at the source, not
   silenced: `register_builtin_tools()` registers only missing
   tools (repeat call = no-op, cleared registry = restored, a tool
   the user disabled stays disabled — the old overwrite silently
   re-enabled it); `ToolRegistry.register` treats re-registering
   the same definition object as a no-op and warns in plain words
   only for a *different* definition under an existing name
   (dynamic sources — MCP, connectors, OpenAPI imports — already
   unregister first); `ExtensionRegistry.register` is idempotent
   for an identical manifest and updates a genuinely changed one
   quietly. Per-item registration lines moved INFO → DEBUG; the
   summary counts carry the signal.
2. **Broken `%d` formatting.** `main.py` logs through loguru
   (`{}` formatting) but six startup lines used stdlib `%d` style,
   so the literal `%d` printed and the number was dropped. All six
   converted (`Skill packs ready: 7`, interrupted-run counts,
   router warm-up at DEBUG). A test scans every loguru-importing
   module for `%`-style logger calls so siblings cannot return.
   (Stdlib-logger modules keep correct `%` style.)
3. **`schema` shadow warnings.** `OutputValidateIn`, `ExtractIn`
   (document capability) and `RegenerateIn` renamed the attribute
   to `json_schema` with `alias="schema"` +
   `populate_by_name=True`: clients still send/receive `schema`,
   OpenAPI property name unchanged, no warning.
4. **One clear banner.** Lifespan end prints (not logs — the log
   redactor rightly redacts IPv4 in log records, and a logged
   banner came out as `http://[REDACTED]:8001` in the first real
   capture): `Sangam is running — open <address> in your browser.
   Keep this window open while you use Sangam; press Ctrl+C here
   to stop it.` The address respects the actual start flow: the
   launcher (`start.py`, so `start.bat` too) now passes
   `SANGAM_OPEN_URL` (the frontend address it auto-opens,
   `http://127.0.0.1:5500`) plus `SANGAM_BOUND_PORT`; direct
   uvicorn runs fall back to bound host/port/TLS
   (`SANGAM_BOUND_HOST`/`SANGAM_TLS`, wildcard shown as
   `127.0.0.1`). The launcher's pre-start lines no longer print
   two port addresses; optional-part startup warnings now say in
   plain words that Sangam will still run, detail last.

## Evidence

- Failing-first: `tests/test_p29_quality.py` (12 tests) — 11/11
  failed on the base tree (the 12th, banner-print pin, added with
  the redaction finding), 12/12 pass after.
- Neighbours (isolated runner, scratch `/dev/shm/s29qual`):
  extensions, extension contract, startup, opt3/opt9 startup,
  output validation, validation cluster, document/artifact
  capability, tool result schemas/validation, link-device,
  mobile QR, opt8 frontend — 164 passed in the combined run
  (8 setup errors in `test_p7_2b_mobile_qr` from `/dev/shm`
  filling mid-run), then that file + link-device rerun clean:
  24 passed.
- Real startup capture, fresh DB in scratch, uvicorn on
  `127.0.0.1:18001`, `-W always`, killed after probe. Whole
  startup is now: uvicorn's two INFO lines, `Skill packs ready:
  7`, the banner with the exact address, `Application startup
  complete`, probe `GET /api/auth/status` → 200, clean shutdown
  (`Sangam has stopped.`). Asserted: no `already registered`, no
  literal `%d`, no schema `UserWarning`, banner present with
  address. The only warnings left under `-W always` are
  third-party `websockets` deprecations (not shown in a normal
  run). Uvicorn's own `Uvicorn running on http://[REDACTED]:…`
  line is the standing log-redaction policy (D-S3) and was not
  weakened; the banner above it carries the real address.

## Leftovers / honest notes

- Windows retest still pending: the banner/launcher changes are
  platform-neutral Python and the address logic is unit-pinned,
  but Abhishek's laptop (Phase 23 copy) is the real confirmation.
- Counts stay 729/4/0; the 4 Partials stay Partial.
