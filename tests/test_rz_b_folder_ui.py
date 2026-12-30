"""Round Z Lane B: chosen-folder UI + diff preview (frontend only).

Lane A owns the backend; these tests pin the UI contract and the
assumed API seam (docs/planning/ROUNDZ_FOLDER_UI.md): plain path
entry with validation feedback, read-only vs read+write, grant
list + revoke, safety words (write/delete always ask, never
Always, phone cannot widen), diff preview before approval, lazy
loading so first-load stays within budget.
"""
import gzip
import json
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"
GRANTS = FE / "js/features/settings/folder_grants.js"
DIFF = FE / "js/shared/file_diff_preview.js"


def _read(path):
    return path.read_text(encoding="utf-8")


def _node_harness():
    script = """
globalThis.document = { addEventListener() {}, cookie: '',
  activeElement: null, querySelector: () => null };
globalThis.window = globalThis;
globalThis.localStorage = { getItem: () => null, setItem() {} };
globalThis.location = { hostname: '127.0.0.1', port: '8001', href: 'http://127.0.0.1:8001/' };
const diff = await import(process.argv[1]);
const grants = await import(process.argv[2]);
const out = {};
out.diff = diff.buildUnifiedDiff('a\\nb\\nc\\n', 'a\\nB\\nc\\nd\\n', 'x.py');
out.counts = diff.diffCounts(out.diff);
out.canAlwaysWrite = diff.canAlwaysAllow('write_file', true);
out.canAlwaysDelete = diff.canAlwaysAllow('mcp.delete_file', true);
out.canAlwaysOther = diff.canAlwaysAllow('web_search', true);
out.change = diff.extractFileChange({ tool: 'edit_file',
  file_change: { path: '/home/you/proj/app.py', folder: '/home/you/proj',
    mode: 'read_write', old_text: 'x = 1\\n', new_text: 'x = 2\\n' } });
out.preview = diff.fileChangePreviewHtml({ tool: 'write_file',
  tool_args: { path: 'C:\\\\Users\\\\you\\\\proj\\\\<script>.py',
    content: 'print(1)\\n' } });
out.noPreview = diff.fileChangePreviewHtml({ tool: 'delete_file',
  subject: '/home/you/proj/old.py' });
out.notFile = diff.fileChangePreviewHtml({ tool: 'web_search' });
out.paths = [
  grants.validateFolderPathInput(''),
  grants.validateFolderPathInput('relative/path'),
  grants.validateFolderPathInput('/'),
  grants.validateFolderPathInput('C:\\\\'),
  grants.validateFolderPathInput('~'),
  grants.validateFolderPathInput('C:\\\\Users\\\\you\\\\My project'),
  grants.validateFolderPathInput('/home/you/my-project'),
  grants.validateFolderPathInput('\\\\\\\\server\\\\share\\\\proj'),
];
out.grants = grants.normalizeGrants({ folders: [
  { grant_id: 7, folder_path: '/a/b', access: 'read_only' },
  { id: 'g2', path: '/c/d', writable: true },
  { id: 'g3', path: '/e/f', mode: 'read-write', missing: true },
  { nope: true },
]});
out.errors = [403, 404, 409, 0].map(
  (status) => grants.plainFolderError({ status, message: 'raw_code' }));
console.log(JSON.stringify(out));
"""
    proc = subprocess.run(
        ["node", "--input-type=module", "-e", script,
         DIFF.as_uri(), GRANTS.as_uri()],
        capture_output=True, text=True, timeout=60, cwd=ROOT, check=False)
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout)


def test_diff_preview_and_never_always():
    out = _node_harness()
    assert "--- before: x.py" in out["diff"]
    assert "-b" in out["diff"] and "+B" in out["diff"] and "+d" in out["diff"]
    assert out["counts"] == {"added": 2, "removed": 1}
    # Write/delete never offer Always, even if the backend flag lies.
    assert out["canAlwaysWrite"] is False
    assert out["canAlwaysDelete"] is False
    assert out["canAlwaysOther"] is True
    change = out["change"]
    assert change["folder"] == "/home/you/proj"
    assert change["path"].endswith("app.py")
    assert "-x = 1" in change["diff"] and "+x = 2" in change["diff"]
    # Folder + file named, path escaped, no raw script tag.
    assert "Folder:" in out["preview"] and "File:" in out["preview"]
    assert "<script>" not in out["preview"]
    assert "no “Always”" in out["preview"]
    # No diff available: say so plainly, never a blind Allow.
    assert "could not show a" in out["noPreview"]
    assert "Deny" in out["noPreview"]
    assert out["notFile"] == ""


def test_folder_path_validation_plain_feedback():
    out = _node_harness()
    ok = [row["ok"] for row in out["paths"]]
    assert ok == [False, False, False, False, False, True, True, True]
    assert "full path" in out["paths"][1]["message"]
    assert "whole drive" in out["paths"][2]["message"]
    grants = out["grants"]
    assert [g["mode"] for g in grants] == ["read", "read_write", "read_write"]
    assert grants[0]["id"] == "7" and grants[2]["exists"] is False
    assert "paired phone cannot widen" in out["errors"][0]
    assert "not available" in out["errors"][1]
    assert "already added" in out["errors"][2]
    assert all("raw_code" not in e for e in out["errors"])


def test_settings_section_and_safety_words():
    grants = _read(GRANTS)
    for needle in (
        "Folders on this computer", "Read only", "Read + write",
        "Check folder", "Add this folder", "Remove",
        "always ask", "no “Always”", "paired phone cannot",
        "Copy as path", "/folder-grants",
        "data-folder-path", 'role="status"',
    ):
        assert needle in grants, needle
    page = _read(FE / "js/features/settings/settings_page.js")
    assert "id: 'folder-grants', category: 'agents'" in page
    assert "import('./folder_grants.js')" in page  # lazy section


def test_approval_surfaces_show_diff_before_decision():
    strip = _read(FE / "js/features/approvals/strip.js")
    assert "fileChangePreviewHtml(item)" in strip
    assert "canAlwaysAllow(item.tool, item.can_always)" in strip
    runlog = _read(FE / "js/shared/runlog.js")
    assert "fileChangePreviewHtml(step)" in runlog
    code = _read(FE / "js/features/code-agent/code-agent.js")
    assert "data-ca-folder-grants" in code
    assert "renderFolderGrantsSummary" in code


def test_lazy_and_first_load_budget():
    import_re = re.compile(
        r"(?:^|\n)\s*import\s+(?:[^'\"]*?\sfrom\s*)?['\"](\.[^'\"]+)['\"]"
        r"|export\s+[^'\"]*?\sfrom\s*['\"](\.[^'\"]+)['\"]")
    seen, stack = set(), [FE / "js/app.js"]
    while stack:
        path = stack.pop()
        if path in seen or not path.is_file():
            continue
        seen.add(path)
        for match in import_re.finditer(_read(path)):
            stack.append((path.parent / (match.group(1)
                                         or match.group(2))).resolve())
    names = {p.name for p in seen}
    assert "folder_grants.js" not in names
    assert "file_diff_preview.js" not in names
    files = list(seen) + [FE / rel for rel in (
        "index.html", "css/style.css", "assets/fonts/fonts.css",
        "assets/fontawesome/css-subset.min.css", "js/vendor/marked.min.js",
        "js/vendor/purify.min.js",
        "js/vendor/highlight/github-dark.min.css", "manifest.json")]
    source_gz = sum(len(gzip.compress(p.read_bytes(), 9, mtime=0))
                    for p in files)
    assert source_gz <= 455_000, source_gz
