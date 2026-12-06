# Sangam extension contract

Version: **1.0.0** (see `mainfiles/backend/extensions/contract.py` — the
code is the source of truth; this document explains it).

## What an extension is

An extension is anything the platform can list, enable, and disable
through one surface: tools, skills, providers, capabilities, and MCP
servers. Each carries an `ExtensionManifest` (strict `MAJOR.MINOR.PATCH`
version, kind, description, entrypoint) and is projected into the
unified `ExtensionRegistry` (`backend/extensions/registry.py`), listed
by `GET /api/extensions`, toggled by
`POST /api/extensions/{name}/enable|disable`, and shown in Library >
Extensions. The server declares the contract version it speaks on
`GET /api/extensions` as the additive `contract_version` field.

Extensions are shipped source, loaded by import. There is no plugin
marketplace and no dynamic code loading from untrusted sources.

## The public surface (stable)

An extension may import only from these roots. Within a major contract
version they only ever grow additively — a name listed here keeps
working with the same meaning.

| Import root | Stable capability |
| --- | --- |
| `backend.extensions` | `ExtensionManifest`, `ExtensionKind`, `ExtensionRegistry`, `initialize_extensions`, `is_initialized`, `CONTRACT_VERSION`, `PUBLIC_SURFACE` |
| `backend.contracts` | `CapabilityManifest`, `capability_manifest_from_extension`, `error_envelope`, `paginate`, `PaginationParams` |
| `backend.tools.schemas` | `ToolDefinition` |
| `backend.tools.registry` | `ToolRegistry`, `registry` |
| `backend.skills.registry` | `SkillDefinition`, `get_registry` |
| `backend.feature_flags` | `is_enabled`, `effective_flags` (read-only queries) |

## What is internal

Everything else under `backend.*` is internal and may change or
disappear without notice. An extension that imports from anywhere else
is using a hidden internal import. The guard test
`tests/test_extension_contract.py` AST-scans the shipped example and
fails the suite if a hidden import appears — write your extension the
same way and run that test against it.

## Versioning policy

`CONTRACT_VERSION` follows strict `MAJOR.MINOR.PATCH` (the same rule as
extension manifests). Additive additions bump MINOR; a removal or a
meaning change bumps MAJOR and is recorded here with the migration
note. An extension declares the contract it was written against by
using the manifest version of the contract release it targets; the
running server's version is visible on `GET /api/extensions`.

## Writing an extension

The worked example is
`mainfiles/backend/extensions/examples/hello_extension.py` — a minimal
read-only tool (`hello_extension`, `safety_level="safe"`,
`read_only=True`, handler is a pure function, no I/O, no network):

1. Define a `ToolDefinition` (name, description, parameters, handler).
2. Provide a register function that takes the registries it needs and
   registers through the public surface only:
   `tool_registry.register(tool)` then
   `extension_registry.register_tool_definition(tool)`.
3. Import only from the public surface above. Run
   `tests/test_extension_contract.py` — it fails on a hidden import.
4. Registering the tool means `initialize_extensions()` projects it
   into the extension registry, so it appears in `GET /api/extensions`
   and Library > Extensions with enable/disable working.

## Frontend contribution points

The contract also covers two frontend extension points (no backend
change needed):

- **Command palette** — `mainfiles/frontend/js/features/palette/contributions.js`:
  `registerPaletteCommand({ id, label, hint?, run })`. The palette
  appends contributed commands after its built-ins. The built-in
  "Open Extensions" command is contributed this way from
  `features/palette/builtin_contributions.js` — add a command by
  registering it, never by editing `palette.js`.
- **Settings sections** — a settings surface is a `render*Section(container)`
  function wired through `CUSTOM_SECTIONS` in
  `features/settings/settings_page.js` (see the Shortcuts and Theme
  tokens sections). A new setting itself goes through the typed
  settings pipeline: `shared/settings_schema.js` (source of truth) +
  the `SETTINGS_TABLE` mirror in `backend/schema_migration.py` (the
  drift test `test_settings_table_matches_schema_js` pins them
  key-for-key) + `PUT /user/settings` validation.

## Theme tokens

The overridable CSS custom properties are the allowlist in
`mainfiles/frontend/js/shared/theme_tokens.js` (13 tokens: 12 colors
plus `--radius-md`). An advanced user overrides them in Settings >
Appearance > Theme tokens; overrides apply as inline custom properties
on the document root. Every other custom property in `style.css` is
internal.

## Custom shortcuts

The rebindable keyboard actions are the allowlist in
`mainfiles/frontend/js/shared/shortcuts.js` (11 actions). A user
rebinds them in Settings > General > Shortcuts; the binding language
and its rules (modifiers, reserved bindings, duplicates) are
documented there and mirrored server-side in
`backend/schema_migration.py`, which 422s an invalid map.
