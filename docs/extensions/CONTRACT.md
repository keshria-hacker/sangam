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
  key-for-key) + `PUT /user/settings` validation. Since Phase 43 the
  full schema loads lazily with the Settings page; first load uses the
  generated eager slice `shared/settings_core.js`, so after adding a
  setting run `node scripts/generate_settings_core.mjs` (never edit
  `settings_core.js` by hand — a test pins the two identical).

## Theme tokens

The overridable CSS custom properties are the allowlist in
`mainfiles/frontend/js/shared/theme_tokens.js` (**49 tokens**, grouped:
Accent 3, Surfaces 11, Text 4, Borders 5, Semantic 12, Code chrome 5,
Corner radius 9; expanded from 41 in Phase 38 P38-CUSTOMIZE). Since FIN-2 they are edited in Settings >
Appearance > Theme Studio — a visual editor with colour pickers, a
preview strip, named saved themes and import/export — not the old
text-input-only section; overrides still apply as inline custom
properties on the document root. Every other custom property in
`style.css` is internal — including the syntax-highlight palette
(`--hljs-*`, which stays linked to the code theme), the type/spacing/layout
scales, shadows, and the derived `--accent-rgb` variant
(`--danger-strong` / `--on-danger` are overridable since Phase 38).

| Group | Tokens |
| --- | --- |
| Accent | `--accent`, `--accent-soft`, `--on-accent` |
| Surfaces | `--bg-base`, `--bg-surface`, `--bg-elevated`, `--bg-elevated-2`, `--bg-elevated-3`, `--bg-hover`, `--bg-active`, `--input-bg`, `--user-bubble`, `--composer-bg`, `--glass-bg` |
| Text | `--text-primary`, `--text-secondary`, `--text-tertiary`, `--text-disabled` |
| Borders | `--border`, `--border-strong`, `--border-soft`, `--focus-ring`, `--scrollbar` |
| Semantic | `--success`, `--success-soft`, `--warning`, `--warning-soft`, `--danger`, `--danger-soft`, `--danger-strong`, `--on-danger`, `--info`, `--info-soft`, `--reasoning`, `--reasoning-soft` |
| Code chrome | `--code-block-bg`, `--code-block-border-hover`, `--code-block-header-bg`, `--code-block-header-border`, `--code-block-btn-hover-bg` |
| Corner radius | `--radius-xs`, `--radius-sm`, `--radius-md`, `--radius-lg`, `--radius-xl`, `--radius-4`, `--radius-10`, `--radius-12`, `--radius-pill` |

**Validation rules** (identical in the frontend module and in
`backend/schema_migration.py::validate_custom_theme_tokens`, which 422s
an invalid map; the drift test
`tests/test_extensibility_settings.py::test_theme_token_table_matches_js`
pins the token set key-for-key, so the two sides cannot diverge):

- Colors: `#rgb` / `#rrggbb` / `#rrggbbaa` / `rgb()` / `rgba()` / `hsl()` /
  `hsla()`. Named colors are not accepted. Unknown token names are refused.
- Lengths (radius tokens only): `px` or `rem`, 0–999 px. (Was 0–64 px
  before FIN-1: `--radius-pill`'s own theme value is 999px, so the cap
  had to move for the pill token to accept its own default.)
- A token given the wrong kind of value (e.g. a length for `--accent`) is
  refused.

**Accent auto-derivation + contrast guard.** When `--accent` is
overridden and `--accent-soft` / `--on-accent` are not explicitly
overridden, they are derived from the accent: `--accent-soft` shifts HSL
lightness 10 points away from the theme background (darker in light
themes, lighter in dark ones), same hue/saturation, clamped to [5%, 95%];
`--on-accent` is `#FFFFFF` or `#000000`, whichever has the higher WCAG
2.1 contrast ratio against the accent — the better of the two always
clears AA (4.5:1; worst case 4.58:1). An explicit `--accent-soft` /
`--on-accent` override always wins over the derived value, and derivation
applies only to fully-opaque accents. A parseable `--accent` also derives
`--accent-rgb` (used by the focus ring). Explicit `--on-accent` overrides
are accepted as-is — the guard guarantees derived pairs, it does not
second-guess an explicit user choice. Old `customThemeTokens` maps migrate
forward unchanged: the original 13 tokens keep their names, kinds and
rules, and the new tokens are purely additive.

**Saved themes + import/export (FIN-2, FIN-3).** A saved theme is
`{ id, name, theme, tokens }` — `tokens` is a token map validated by
the rules above, `theme` is the stored mode captured at creation —
plus the optional `accent` field (FIN-3, D-FIN-3-4): the `accentColor`
preset name (`amber` / `blue` / `teal`) active when the theme was
saved. A theme without `accent` (every FIN-2 theme) is valid and
applying it leaves the current accent preset untouched; a custom
accent needs no extra field — it already lives in `tokens['--accent']`
and wins over the preset on apply. Saved themes live in the
`savedThemes` setting (JSON string,
`{"version":1,"themes":[...]}`, at most 50, names unique
case-insensitively), validated server-side by
`backend/schema_migration.py::validate_saved_themes`, which 422s an
invalid store; the drift test `tests/test_saved_themes.py` pins the
frontend and server validators. Import/export uses the envelope
`{"kind":"sangam-theme","version":1,"name","theme","tokens"}` — an
unknown or extra field is refused with a named error, never silently
dropped — and the envelope may also carry the optional `accent`
preset name, carried through import and export exactly like the
saved-theme field. The Studio also probes every saved theme's effective
accent/on-accent and text/background pairs against WCAG AA (4.5:1)
and warns live on an explicit low-contrast pair; it never rejects an
explicit value.

## Custom shortcuts

The rebindable keyboard actions are the allowlist in
`mainfiles/frontend/js/shared/shortcuts.js` (11 actions). A user
rebinds them in Settings > General > Shortcuts; the binding language
and its rules (modifiers, reserved bindings, duplicates) are
documented there and mirrored server-side in
`backend/schema_migration.py`, which 422s an invalid map.
