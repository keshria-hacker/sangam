# Round Z Lane B — chosen-folder UI + diff preview (seam contract)

Local only, lane branch `roundz-b` off `800c33d1b`. Lane A owns the
backend; Lane B built the UI against the assumed API below and reads
it defensively. Align the seam to this shape, or tell Lane B the
real shape — the UI fallbacks are listed so either side can move.

## What the person sees

- Settings → Agents & Safety → **Folders on this computer**
  (`js/features/settings/folder_grants.js`, lazy): type/paste a full
  folder path (a browser cannot reliably hand Sangam a native
  folder picker), **Check folder** for validation feedback, choose
  **Read only** (default) or **Read + write**, **Add this folder**,
  list of current grants with mode + missing-folder note, **Remove**
  with a plain confirm. Safety words on the page: only added
  folders are open; write/delete always ask with a preview, never
  "Always"; a paired phone cannot add or widen access; removing a
  folder cuts access at once and deletes nothing.
- Code page: read-only "Folders on this computer" summary (which
  folders, which mode) — widening lives in Settings only.
- Approvals (strip + inline run log,
  `js/shared/file_diff_preview.js`, lazy): a file write/edit/delete
  approval names the folder and file and shows a plain unified
  diff (`--- before` / `+++ after` / `@@` / `-` / `+`, counts,
  truncated note) before Allow/Deny. No preview available says so
  plainly and suggests Deny if unsure. The UI never offers
  "Always" for file write/delete, even if `can_always` is true.

## Assumed Lane A API (align here)

Base: `GET/POST /code-agent/folder-grants` (fallbacks tried only on
404: `/agent/folder-grants`, `/user/folder-grants`).

- `GET /code-agent/folder-grants` →
  `{ "grants": [{ "id", "path", "mode": "read"|"read_write",
  "label"?, "exists"?, "created_at"? }] }`
  (UI also accepts a bare array, `folders`/`items`/`data`,
  `grant_id`, `folder_path`/`root`, `access`/`permission`,
  `writable: bool`, `missing: bool`.)
- `POST /code-agent/folder-grants/validate` `{ "path", "mode" }` →
  `{ "ok", "path" (normalised), "exists", "is_dir", "writable",
  "warnings": [], "message"? }`. If this route 404s the UI says it
  cannot check first and lets the add validate on the server.
- `POST /code-agent/folder-grants` `{ "path", "mode" }` → created
  grant. On 422 the UI retries once with
  `{ "path", "access": "read_only"|"read_write" }`.
  Errors the UI words plainly: 403 (phone cannot widen), 404 (not
  in this build), 409 (already added), 400/422 (authored plain
  `detail` shown if short).
- `DELETE /code-agent/folder-grants/{id}` (fallback on 404/405:
  `POST /code-agent/folder-grants/{id}/revoke`).

Approval payload (strip item / run step), all optional:
`file_change: { path, folder, grant_id, mode, diff, old_text,
new_text, is_new, is_delete, truncated }`, or `diff` /
`summary.diff` unified-diff text, or `tool_args: { path, content,
old_text, new_text, folder }`. Lane A should send `file_change`
with a server-built `diff` (bounded) so the preview is exact even
when content is large; the UI builds a diff itself only as a
fallback and caps display at 20,000 chars / 400 lines.

## Honest limits

- Path entry, not a native picker (browser limit, stated in UI).
- Until Lane A lands, the section loads and explains plainly that
  folder access is not available in this copy yet; nothing breaks.
- First load untouched: both modules are lazy (Settings/Code/
  approvals), CSS in the deferred `surfaces.css`.
