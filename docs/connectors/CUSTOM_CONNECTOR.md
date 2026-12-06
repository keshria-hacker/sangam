# Custom connectors (SG-0672)

A connector plugs an external application into Sangam: OAuth connect,
read/search, authorized actions, per-connector permissions, health, and
audit — all through the same service (`backend/connector_service.py`)
and the same tool interface (`connector_<name>_<search|read|action>`).

## The manifest

Install a connector by POSTing a manifest to `POST /connectors`
(authenticated). The manifest is validated before anything is
registered; an invalid manifest is refused with every reason named
(422), and re-installing a registered name is a 409.

```json
{
  "name": "mocknotes",
  "label": "Mock Notes",
  "authorize_url": "https://notes.example/oauth/authorize",
  "token_url": "https://notes.example/oauth/token",
  "scopes": ["read"],
  "permissions": ["read", "write"],
  "capabilities": ["search", "read", "action"],
  "client_id_env": "OAUTH_MOCKNOTES_CLIENT_ID",
  "client_secret_env": "OAUTH_MOCKNOTES_CLIENT_SECRET"
}
```

| Field | Rule |
| --- | --- |
| `name` | `^[a-z][a-z0-9_-]{0,23}$` — lowercase, max 24 chars, so `oauth:<name>` and the `connector` audit run_id stay inside the 32-char `run_id` column |
| `label` | Non-empty string, shown in the connector list |
| `authorize_url`, `token_url` | `http(s)` URLs |
| `scopes` | List of non-empty strings (the OAuth scopes sent at authorize time) |
| `permissions` | Non-empty list drawn from `read`, `write` — the permissions this connector may ever be granted |
| `capabilities` | Non-empty list drawn from `search`, `read`, `action` — what the connector can serve |
| `client_id_env`, `client_secret_env` | Empty or `^[A-Z][A-Z0-9_]*$` — env vars holding the OAuth client credentials |

Validation is `validate_manifest` / `manifest_to_definition` in
`backend/connectors.py`; the worked example is the mock connector in
`tests/test_connector_acceptance.py`.

## Permissions

The permission vocabulary is `read` (search and read) and `write`
(actions). Connecting grants the definition's full declared set,
stored per user in the encrypted token JSON under `"permissions"`.
Narrow it with `PUT /connectors/{name}/permissions` — the new set must
be a subset of the declared permissions, otherwise 422 and nothing is
stored. Enforcement is server-side in `connector_service.py`, before
any backend call: a missing permission is a 403, the backend is never
invoked, and the denial is audited (`connector.permission_denied`).

## Capabilities

| Capability | Route | Permission |
| --- | --- | --- |
| `search` | `GET /connectors/{name}/search?q=` | `read` |
| `read` | `GET /connectors/{name}/items/{item_id}` | `read` |
| `action` | `POST /connectors/{name}/actions` (`{action, item_id}`) | `write` |

Every result carries `source` naming the connector that produced it.
`GET /connectors/search?q=` searches all the caller's connected
`read`-granted connectors; a connector that is disconnected, revoked,
or failing contributes nothing (failures are listed under `errors`).

A connector whose definition declares no capabilities (the built-in
GitHub/Google definitions — no data-plane backend is wired for them)
answers 422 on the capability routes rather than pretending to work.
Live external-service acceptance (real Gmail/Drive/GitHub accounts)
stays BLOCKED: the harness proves the paths against mock connectors
only.

## Health and audit

`GET /connectors/{name}/health` reports `healthy` / `degraded` /
`unavailable` with per-check detail (`configured`, `connected`,
`token_present`, `backend_reachable`). No network probe is made to a
real provider; `backend_reachable` is the local mock backend's ping
when one is registered, else null.

Every connector operation writes one owner-scoped `SecurityAudit` row
(`run_id = oauth:<name>`, action `connector.<search|read|action|
permission_denied|permissions_changed>`), listed per connector at
`GET /connectors/{name}/audit` for the acting account only. Summaries
name the connector and item/action; they never carry token or payload
content.

## Unified tool interface

On connect, the connector's capabilities become tools named
`connector_<name>_<search|read|action>` in the global tool registry —
the same registry, `ToolDefinition` schema, and `ToolExecutor` path as
built-in and MCP tools. Disconnect unregisters them. A tool call that
lacks the permission fails through the service's 403 path and surfaces
as an executor error result.

## Boundaries

- No marketplace: installation is registration of a manifest the
  operator supplies. Nothing is fetched from anywhere.
- No dynamic loading: a manifest carries no code and loads none.
- No live-provider wiring in this batch: built-in connectors declare
  permissions but no capabilities until a backend is wired for them.
- No frontend in this batch: the HTTP routes are the acceptance
  surface.
