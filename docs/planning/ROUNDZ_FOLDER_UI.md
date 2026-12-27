# Round Z — chosen folders + diff preview (real API)

Local only. Backend: `mainfiles/backend/folder_grants.py` +
`api_routes/folder_grants_routes.py` (RZ-A), UI:
`js/features/settings/folder_grants.js` +
`js/shared/file_diff_preview.js` (RZ-B), judge fixes RZ-E, re-judge fixes RZ-F, final-judge
fixes RZ-G.
This document describes the API as built; there is no assumed
shape left.

## What the person sees

- Settings → Agents & Safety → **Folders on this computer**
  (lazy module): type/paste a full folder path (a browser
  cannot reliably hand Sangam a native folder picker),
  **Check folder** for validation feedback, choose **Read
  only** (default) or **Read + write**, **Add this folder**,
  list of current grants with mode + missing-folder note,
  **Remove** with a plain confirm. Safety words on the page
  (RZ-F, scoped honestly): the file tools can only use the
  workspace + added folders, and a file-tool write in an
  added folder always asks with a preview, never "Always";
  command and code tools are **not confined** to added
  folders — they run with the owner's own permissions and
  the approval settings are the only control (under
  Always/automatic an ordinary shell write can run without
  asking; recognised deleting/publishing/sending commands
  still ask every time, but a program/script under "Always"
  can itself delete/send — RZ-G, no absolute claim); a
  paired phone cannot add or widen access; removing a
  folder cuts file-tool access at once (undo included) and
  deletes nothing.
- Code page: read-only "Folders on this computer" summary —
  widening lives in Settings only.
- Approvals (strip + inline run log): a file write/edit
  approval names the folder and file and shows the
  server-built unified diff before Allow/Deny. No preview
  available (secret-shaped file, large/binary file, folder
  not shared) says so plainly. The UI never offers "Always"
  for file write/delete, and the backend refuses it too,
  judging the actual call (any argument spelling/wrapper).
  A shared-folder write is tap-only: voice alone cannot
  decide it.

## Folder-grant API (owner session only)

Paired phones and personal API tokens are refused on every
route (403 plain words; also refused at the auth floor).

- `GET /folder-grants?include_revoked=false` →
  `{ "grants": [grant], "workspace_root": str }`
- `POST /folder-grants/validate`
  `{ "path": str, "permission": "read" | "write" }` →
  `{ "ok": true, "path", "exists": true, "is_dir": true,
  "writable": bool, "warnings": [] }`, or 422 plain words.
- `POST /folder-grants`
  `{ "path": str, "permission": "read" | "write",
  "label"?: str }` → 201 `{ "grant", "undo_journal_id",
  "message" }`. Adding a folder that is already shared
  **updates** it (permission/label, revives a revoked grant)
  and answers 200 with the same shape — never a duplicate,
  never a 409.
- `PATCH /folder-grants/{id}` `{ "permission"?, "label"? }` →
  `{ "grant", "undo_journal_id" }`; 404 for another
  account's grant.
- `DELETE /folder-grants/{id}` → revoke (idempotent) →
  `{ "ok": true, "grant", "undo_journal_id", "message" }`.
  There is no `/revoke` fallback route.

`grant = { "id", "path", "label",
"permission": "read" | "write", "exists": bool,
"revoked": bool, "created_at", "updated_at" }` — `exists`
is checked live so a moved/renamed folder is named as such.

Grant-path refusals (422, plain words): relative path,
missing folder, a file, the filesystem root, Sangam's data
home or anything containing/inside it, the Sangam install
folder **or any folder inside it**, system folders, the home
folder itself, and Sangam's own workspace (already usable).
Every change is written to the undo journal in the same
transaction; restore quarantine revokes every grant.

## Approval preview contract

Both approval paths send the same server-built field, built
at the gate (before-content read then, bounded):

- chat tray item and code-agent inbox row / run-log step:
  `file_change = { "path", "folder",
  "mode": "workspace" | "read" | "read_write",
  "diff", "is_new", "truncated",
  "outside_workspace": bool, "note" }`
- `diff` is a unified diff capped at 8,000 chars
  (`truncated` says when it was cut). A secret-shaped target
  (`.env`, keys, `.git/hooks/*`, …) contributes **no**
  contents: `diff` is empty and `note` says contents are not
  shown and undo will not be available. A target outside any
  grant (or in a read-only grant) previews the path with the
  plain refusal as `note` and no invented diff.
- The inbox row also stores `floor_kind` (the never-Always
  kind judged from the actual arguments, or `"none"` when
  judged off-floor); argument values themselves are never
  stored on the row. A legacy pending row with neither
  `floor_kind` nor `file_change` fails closed for
  write/edit/`run_bash`: no "Always" offered, tap-only.
- Recorded run-log steps carry `file_change` (RZ-F); secret
  write content is redacted from the stored step args, and
  replay scrubbing does the same for legacy steps. Older
  steps without `file_change` fall back to a diff built from
  the step's tool args — never for a secret-shaped path, and
  never over a server preview that withholds contents; a
  content-only overwrite fallback is labelled "new text
  only", never shown as an all-additions diff.
- Wrapper spellings the executor repair accepts (trailing
  commas, Python-literal `{'path': …}`) preview and judge
  the same as strict JSON; missing/unreadable content
  previews honestly with no diff (a number coerces to text,
  as repair does), never a fake delete-everything diff.
- The shell floor judges the word the shell forms
  (`r''m`, `r"m"`, `r\m`, `$'\x72m'`, spliced
  `g''it pu''sh` / `cu''rl -d …`), not only the typed
  spelling.
- Nested grants: the longest matching folder governs, for
  the file tools and for undo — a revoked/read-only inner
  folder inside a writable outer one refuses both.

## Honest limits

- Path entry, not a native picker (browser limit, stated in
  UI).
- Resolution is check-then-use: a folder swapped for a
  symlink between check and write (another program racing
  Sangam) is not defended. The file could likewise change
  between preview and the approved write; the write is
  journalled for undo.
- A hard link inside a granted folder pointing outside it
  cannot be told apart from an ordinary file by path
  resolution: reading it reads the outside contents
  (secret-shaped names stay refused). Documented, not faked.
- `run_bash`/`execute_code` are not confined by grants;
  they run with the owner's own permissions under their
  approval policy (stated in the folder UI words).
- First load untouched: both UI modules are lazy
  (Settings/Code/approvals), CSS in the deferred
  `surfaces.css`.
