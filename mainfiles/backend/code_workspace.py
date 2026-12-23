"""code_workspace.py — Phase 8 P8-CODE-1: typed git, workspace explorer,
monorepo scoping, deterministic review gate, commit/PR helpers.

Everything here is argv-only git (never shell), path-contained to a
caller-supplied workspace root (symlink-safe via resolve), and honest:
a non-git workspace, a missing gh CLI, or an empty diff is reported as
such, never dressed up as success. Secret-like files are listed in the
tree (so the user sees they exist) but never previewed or diffed.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from .child_process import run_capped_sync, scrubbed_child_env
from .permission_policy import is_secret_file_path
from .python_child import no_window_kwargs, script_argv

IGNORE_DIRS = {".git", ".venv", ".venv-linux", "node_modules", "__pycache__",
               ".chromadb", ".pytest_cache", ".mypy_cache", ".ruff_cache",
               "dist", "build", ".next", ".turbo", ".tmp_code_exec"}
MAX_TREE_ENTRIES = 600
MAX_PREVIEW_CHARS = 60000
MAX_DIFF_CHARS = 60000
_REF_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,120}$")


class WorkspaceError(ValueError):
    """Caller-actionable workspace/git failure (routes map to 4xx)."""


def resolve_contained(root: Path, rel: str) -> Path:
    """Resolve ``rel`` inside ``root``; raise on escape (incl. symlinks)."""
    root = Path(root).resolve()
    rel = (rel or "").strip()
    if "\x00" in rel:
        # FIX18-BACKEND: Path.resolve() raises a bare ValueError on a
        # NUL byte — every workspace route 500'd on path="a\0b".
        raise WorkspaceError("That file name cannot be used here. Choose a file inside the workspace.")
    if rel in ("", "."):
        return root
    if Path(rel).is_absolute():
        raise WorkspaceError("Choose a file inside the workspace, not a full path on this computer.")
    target = (root / rel).resolve()
    if target != root and root not in target.parents:
        raise WorkspaceError("That place is outside the workspace. Choose a file inside the workspace.")
    return target


def rel_of(root: Path, target: Path) -> str:
    return target.resolve().relative_to(Path(root).resolve()).as_posix()


def is_secret_name(name: str) -> bool:
    """SAFE-0 14a .env parity: one predicate everywhere.

    The old local regex refused ``.env``/``.env.example`` in the
    workspace preview while ``read_file`` allowed the example, and
    it read ``.envrc``/``.npmrc``/``.git-credentials``/``auth.json``
    whole while ``read_file`` refused them. Delegating to
    :func:`is_secret_file_path` makes preview, write, Run, LSP,
    diff and commit agree with ``read_file``; pass a relative path
    (not just a basename) where one is known so location-based
    secrets (``.kube/config``, ``.git/config``) are caught too.
    """
    return is_secret_file_path(str(name or ""))


# FIX14-BACKEND: git pathspec magic/globs bypassed the secret-file
# refusal — a whole-repo or "*.env" diff returned .env contents
# verbatim, and commit_paths(["*.env"]) staged+committed it (the
# basename check saw "*.env", not ".env"). User paths now ride as
# :(literal) pathspecs, and every diff carries exclude pathspecs
# mirroring SECRET_NAME_RE so secret contents never render, even
# in a whole-repo diff. Names still list in status/tree.
SECRET_PATHSPEC_EXCLUDES = tuple(
    f":(exclude,glob,icase)**/{pattern}" for pattern in (
        ".env", ".env.*", ".envrc", ".npmrc", ".netrc", ".pypirc",
        ".git-credentials", ".vault-token", "auth.json",
        "service-account.json", "service_account.json",
        "*.pem", "*.key", "*.p12", "*.pfx", "*.kdbx", "*.jks",
        "*.keystore", "id_rsa*", "id_ed25519*", "id_ecdsa*",
        "id_dsa*", "terraform.tfstate", "terraform.tfstate.*",
        "*.tfvars", "*credentials*", "*secret*"))


def literal_pathspec(path: str) -> str:
    return f":(literal){path}"


# SAFE-0 14a read-git neutralisation: a cloned/planted repo's
# .git/config must not turn Sangam's allow-tier status/diff/log
# into code execution. `-c` overrides beat local/system config for
# every execution vector git consults on read paths: fsmonitor
# (status), pager, external diff + textconv drivers, hooks,
# credential helpers, ssh/proxy commands, protocol helpers and
# include files. Identity (user.name/email) is untouched so commit
# still works; hooks still run for an explicit commit (mode="write",
# ask-tier, documented on the tool) and credential/ssh helpers
# still work for an explicit owner push (mode="push").
_GIT_NEUTRALISE_ALWAYS = (
    "core.fsmonitor=", "core.pager=cat", "pager.log=cat",
    "pager.diff=cat", "pager.status=cat", "diff.external=",
    "core.gitProxy=", "protocol.ext.allow=never",
    "core.attributesFile=", "core.excludesFile=",
)
_GIT_NEUTRALISE_READ = (
    # hooksPath must name a non-directory: empty resets to the
    # default .git/hooks. include.path is deliberately NOT
    # overridden (empty breaks git: "relative config includes must
    # come from files"); an included file can only set config
    # values, and every execution key above is -c-overridden anyway.
    f"core.hooksPath={os.devnull}", "credential.helper=",
    "core.sshCommand=", "merge.default=",
)
_GIT_OUTPUT_CAP_BYTES = 4 * 1024 * 1024


def _git(root: Path, args: list[str], timeout: float = 60.0,
         mode: str = "read") -> subprocess.CompletedProcess:
    overrides = list(_GIT_NEUTRALISE_ALWAYS)
    if mode == "read":
        overrides += _GIT_NEUTRALISE_READ
    argv = ["git", "--no-pager"]
    if mode == "read":
        # A read must not even refresh/write the index.
        argv.append("--no-optional-locks")
    for override in overrides:
        argv += ["-c", override]
    argv += ["-C", str(root), *args]
    env = scrubbed_child_env({
        "GIT_TERMINAL_PROMPT": "0", "GIT_PAGER": "cat",
        "PAGER": "cat", "GIT_EXTERNAL_DIFF": "",
        "GIT_CONFIG_NOSYSTEM": "0",
    })
    try:
        result = run_capped_sync(
            argv, env=env, timeout=timeout,
            cap_bytes=_GIT_OUTPUT_CAP_BYTES)
    except OSError as exc:
        raise WorkspaceError("Sangam could not read this workspace just now. Try again in a moment.") from exc
    if result.timed_out:
        raise WorkspaceError("Sangam could not read this workspace just now. Try again in a moment.")
    return subprocess.CompletedProcess(
        argv, result.returncode or 0,
        stdout=result.stdout_text(), stderr=result.stderr_text())


def is_git_repo(root: Path) -> bool:
    try:
        return _git(root, ["rev-parse", "--is-inside-work-tree"]).stdout.strip() == "true"
    except WorkspaceError:
        return False


def _require_repo(root: Path) -> None:
    if not is_git_repo(root):
        raise WorkspaceError("This workspace is not set up for saving versions yet, so version history is not available here.")


def _check_ref(ref: str) -> str:
    ref = (ref or "").strip()
    if not _REF_RE.match(ref) or ".." in ref or ref.endswith("/"):
        raise WorkspaceError("That branch name cannot be used. Choose an existing branch.")
    return ref


# ---------------------------------------------------------------- explorer
def workspace_tree(root: Path, scope: str = "", max_depth: int = 4) -> dict[str, Any]:
    """Bounded tree of the (scoped) workspace with git status overlay."""
    base = resolve_contained(root, scope)
    if not base.is_dir():
        raise WorkspaceError("That folder could not be found in the workspace. Choose a folder that exists.")
    status: dict[str, str] = {}
    if is_git_repo(root):
        try:
            status = {f["path"]: f["state"] for f in git_status(root, scope)["files"]}
        except WorkspaceError:
            status = {}
    entries: list[dict[str, Any]] = []
    truncated = False

    # FIX33-D: scandir DirEntry caches type/stat from the directory
    # read (Path.is_dir/is_file/stat paid a syscall each, per entry),
    # and the relative path is tracked lexically down the walk —
    # rel_of() re-resolved root+child (a stat chain) for every one
    # of up to 600 entries. Symlinks keep the resolved rel_of path,
    # exactly as before; non-symlink children of a resolved base
    # resolve to their lexical path.
    base_rel = "" if base == Path(root).resolve() else rel_of(root, base)

    def walk(directory: Path, depth: int, prefix: str) -> None:
        nonlocal truncated
        if truncated or depth > max_depth:
            return
        try:
            with os.scandir(directory) as it:
                children = sorted(
                    it, key=lambda e: (not e.is_dir(), e.name.lower()))
        except OSError:
            return
        for child in children:
            if len(entries) >= MAX_TREE_ENTRIES:
                truncated = True
                return
            if child.name in IGNORE_DIRS:
                continue
            is_link = child.is_symlink()
            rel = (rel_of(root, Path(child.path)) if is_link
                   else f"{prefix}/{child.name}" if prefix
                   else child.name)
            is_dir = child.is_dir() and not is_link
            entries.append({
                "path": rel, "name": child.name, "depth": depth,
                "type": "directory" if is_dir else "file",
                "size": child.stat().st_size if child.is_file() else None,
                "git": status.get(rel, ""),
                "secret": is_secret_name(rel),
            })
            if is_dir:
                walk(Path(child.path), depth + 1, rel)

    walk(base, 0, base_rel)
    return {"scope": scope or ".", "entries": entries, "truncated": truncated,
            "is_git": is_git_repo(root)}


def file_preview(root: Path, rel: str) -> dict[str, Any]:
    target = resolve_contained(root, rel)
    if is_secret_name(rel):
        raise WorkspaceError("Files that may hold passwords or keys are never shown here.")
    if not target.is_file():
        raise WorkspaceError("That file could not be found in the workspace. Choose a file that exists.")
    # Hash only files small enough to edit here anyway (write cap is
    # 500k chars); a huge file previews truncated and cannot be saved
    # over from the editor, so it needs no stale-save proof.
    size = target.stat().st_size
    # FIX33-D: a huge file was read WHOLE then sliced to the
    # preview cap (read_bytes()[:cap] — a 64 MB log cost 67 MB
    # peak to show 60k chars; a 2 GB model file would OOM the
    # editor preview). Read only the cap; small files still read
    # whole for the stale-save hash. The capped read also closes
    # the stat-then-grow race.
    read_cap = 2_000_001 if size <= 2_000_000 else MAX_PREVIEW_CHARS * 2
    with target.open("rb") as fh:
        data = fh.read(read_cap)
    # Grew past the hash cap between stat and read: no hash, as
    # for any huge file; the preview slice is already in hand.
    full = data if size <= 2_000_000 and len(data) <= 2_000_000 else None
    raw = data[: MAX_PREVIEW_CHARS * 2]
    if b"\x00" in raw[:8192]:
        return {"path": rel, "binary": True, "content": "",
                "size": size}
    text = raw.decode("utf-8", "replace")
    return {"path": rel, "binary": False,
            "content": text[:MAX_PREVIEW_CHARS],
            "truncated": len(text) > MAX_PREVIEW_CHARS,
            "size": size,
            "lines": text.count("\n") + (1 if text else 0),
            # P15-CREATIVE: lets the editor prove the file has not
            # changed since it was opened before overwriting it.
            "sha256": (hashlib.sha256(full).hexdigest()
                       if full is not None else None)}


# ---------------------------------------------------------------- typed git
def git_status(root: Path, scope: str = "") -> dict[str, Any]:
    _require_repo(root)
    if scope:
        resolve_contained(root, scope)
    args = ["status", "--porcelain=v2", "--branch"]
    if scope:
        args += ["--", literal_pathspec(scope)]
    proc = _git(root, args)
    if proc.returncode != 0:
        raise WorkspaceError("Sangam could not check what changed in this workspace just now. Try again in a moment.")
    branch, upstream, ahead, behind = "", "", 0, 0
    files: list[dict[str, Any]] = []
    for line in proc.stdout.splitlines():
        if line.startswith("# branch.head "):
            branch = line.removeprefix("# branch.head ").strip()
        elif line.startswith("# branch.upstream "):
            upstream = line.removeprefix("# branch.upstream ").strip()
        elif line.startswith("# branch.ab "):
            m = re.search(r"\+(\d+) -(\d+)", line)
            if m:
                ahead, behind = int(m.group(1)), int(m.group(2))
        elif line.startswith("? "):
            files.append({"path": line[2:], "state": "untracked",
                          "index": "?", "worktree": "?"})
        elif line.startswith("! "):
            continue
        elif line[:2] in ("1 ", "2 ", "u "):
            parts = line.split(" ", 8 if line[0] == "1" else 9)
            xy = parts[1] if len(parts) > 1 else ".."
            path = parts[-1].split("\t")[-1]
            state = ("conflicted" if line[0] == "u" else
                     "staged" if xy[0] not in ".?" and xy[1] == "." else
                     "modified" if xy[1] not in ".?" else "staged")
            files.append({"path": path, "state": state,
                          "index": xy[0], "worktree": xy[1]})
    return {"branch": branch, "upstream": upstream, "ahead": ahead,
            "behind": behind, "clean": not files, "files": files,
            "scope": scope or "."}


def git_diff(root: Path, scope: str = "", staged: bool = False,
             path: str = "") -> dict[str, Any]:
    _require_repo(root)
    pathspec = path or scope
    if pathspec:
        resolve_contained(root, pathspec)
        if path and is_secret_name(path):
            raise WorkspaceError("Files that may hold passwords or keys are never shown here.")
    args = ["diff", "--no-ext-diff", "--no-textconv", "--stat=200", "--patch"]
    if staged:
        args.append("--cached")
    args += ["--", literal_pathspec(pathspec) if pathspec else ".",
             *SECRET_PATHSPEC_EXCLUDES]
    proc = _git(root, args)
    if proc.returncode != 0:
        raise WorkspaceError("Sangam could not show the changes just now. Try again in a moment.")
    diff = proc.stdout
    # Untracked single file: show it as a new-file diff (git diff is empty).
    if path and not diff.strip():
        st = git_status(root)
        if any(f["path"] == path and f["state"] == "untracked"
               for f in st["files"]):
            preview = file_preview(root, path)
            if not preview["binary"]:
                body = "\n".join("+" + ln for ln in
                                 preview["content"].splitlines())
                diff = f"--- /dev/null\n+++ b/{path} (new file)\n{body}\n"
    return {"diff": diff[:MAX_DIFF_CHARS],
            "truncated": len(diff) > MAX_DIFF_CHARS,
            "staged": staged, "path": path or scope or ".",
            "empty": not diff.strip()}


def git_log(root: Path, limit: int = 20, scope: str = "") -> dict[str, Any]:
    _require_repo(root)
    if scope:
        resolve_contained(root, scope)
    limit = max(1, min(int(limit or 20), 100))
    fmt = "%H%x1f%h%x1f%an%x1f%aI%x1f%s"
    args = ["log", f"-{limit}", f"--format={fmt}"]
    if scope:
        args += ["--", literal_pathspec(scope)]
    proc = _git(root, args)
    if proc.returncode != 0:
        raise WorkspaceError("Sangam could not show the version history just now. Try again in a moment.")
    commits = []
    for line in proc.stdout.splitlines():
        parts = line.split("\x1f")
        if len(parts) == 5:
            commits.append({"sha": parts[0], "short": parts[1],
                            "author": parts[2], "date": parts[3],
                            "subject": parts[4]})
    return {"commits": commits, "scope": scope or "."}


def git_branches(root: Path) -> dict[str, Any]:
    _require_repo(root)
    proc = _git(root, ["branch", "--format=%(refname:short)%09%(HEAD)"])
    branches = [{"name": p.split("\t")[0],
                 "current": p.split("\t")[-1].strip() == "*"}
                for p in proc.stdout.splitlines() if p.strip()]
    return {"branches": branches}


# ---------------------------------------------------------------- monorepo
def discover_scopes(root: Path) -> dict[str, Any]:
    """Monorepo package scopes from declared workspace manifests."""
    root = Path(root).resolve()
    scopes: list[dict[str, str]] = []
    seen: set[str] = set()

    def add(rel: str, source: str) -> None:
        rel = rel.strip().strip("/")
        if not rel or "*" in rel or rel in seen:
            return
        if (root / rel).is_dir():
            seen.add(rel)
            scopes.append({"path": rel, "source": source})

    try:
        pkg = json.loads((root / "package.json").read_text(encoding="utf-8"))
        ws = pkg.get("workspaces")
        patterns = ws.get("packages", []) if isinstance(ws, dict) else ws or []
        for pattern in patterns if isinstance(patterns, list) else []:
            base = str(pattern).removesuffix("/*").removesuffix("/**")
            parent = root / base
            if "*" in str(pattern) and parent.is_dir():
                for child in sorted(parent.iterdir()):
                    if child.is_dir():
                        add(rel_of(root, child), "package.json workspaces")
            else:
                add(base, "package.json workspaces")
    except (OSError, ValueError):
        pass
    try:
        text = (root / "pnpm-workspace.yaml").read_text(encoding="utf-8")
        for m in re.finditer(r"-\s*['\"]?([^'\"\n]+)", text):
            pattern = m.group(1).strip()
            base = pattern.removesuffix("/*").removesuffix("/**")
            parent = root / base
            if "*" in pattern and parent.is_dir():
                for child in sorted(parent.iterdir()):
                    if child.is_dir():
                        add(rel_of(root, child), "pnpm-workspace.yaml")
            else:
                add(base, "pnpm-workspace.yaml")
    except OSError:
        pass
    try:
        text = (root / "Cargo.toml").read_text(encoding="utf-8")
        m = re.search(r"members\s*=\s*\[(.*?)\]", text, re.S)
        if m:
            for member in re.findall(r'"([^"]+)"', m.group(1)):
                add(member, "Cargo.toml workspace")
    except OSError:
        pass
    # Top-level dirs with their own manifest are scopes even without a
    # workspace declaration (the common two-package layout).
    for child in sorted(root.iterdir()) if root.is_dir() else []:
        if child.is_dir() and child.name not in IGNORE_DIRS and any(
                (child / f).is_file() for f in
                ("package.json", "pyproject.toml", "Cargo.toml", "go.mod")):
            add(child.name, "package manifest")
    return {"scopes": scopes, "is_monorepo": len(scopes) > 1}


# ---------------------------------------------------------------- review gate
_SECRET_PATTERNS = [
    ("aws-access-key", re.compile(
        r"(?:AKIA|ASIA|ABIA|ACCA|AGPA|AIDA|AIPA|ANPA|ANVA|AROA|"
        r"ASCA)[0-9A-Z]{16}")),
    # P51B4-C: PGP/DSA/ENCRYPTED headers end differently —
    # only RSA/EC/OPENSSH were known, so a PGP private key in
    # added lines passed the review gate.
    ("private-key-block", re.compile(
        r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY(?: BLOCK)?-----")),
    ("generic-api-key", re.compile(
        r"(?i)(api[_-]?key|secret|password|token)\s*[:=]\s*['\"][A-Za-z0-9_\-./+]{16,}['\"]")),
    ("github-token", re.compile(
        r"gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}")),
    # P51B4-C: high-confidence bare provider shapes the
    # canonical scrub list knows — the gate knew only four
    # patterns, so sk-/hf_/xoxb-/sg_pat_/Bearer lines passed.
    # Bare shapes only: ordinary code (token = get_token())
    # must not become a finding.
    ("provider-key", re.compile(
        r"sk-(?:ant-|or-v1-|proj-)?[A-Za-z0-9_-]{20,}"
        r"|[sr]k_(?:live|test)_[A-Za-z0-9]{16,}"
        r"|whsec_[A-Za-z0-9]{16,}"
        r"|sg_(?:pat|page|embed)_[A-Za-z0-9_-]{16,}"
        r"|enc:v1:[A-Za-z0-9_-]{40,}={0,2}"
        r"|AIza[A-Za-z0-9_-]{35,}"
        r"|ya29\.[A-Za-z0-9_-]{10,}|GOCSPX-[A-Za-z0-9_-]{10,}"
        r"|nvapi-[A-Za-z0-9_-]{20,}|gsk_[A-Za-z0-9_-]{20,}"
        r"|hf_[A-Za-z0-9]{20,}|glpat-[A-Za-z0-9_-]{20,}"
        r"|xox[baprse](?:\.xox[bp])?-[A-Za-z0-9-]{10,}"
        r"|xapp-[A-Za-z0-9-]{10,}"
        r"|dckr_pat_[A-Za-z0-9_-]{10,}"
        r"|shp(?:at|pa|ss|ca)_[A-Fa-f0-9]{16,}"
        # P51B5-C: the next canonical bare-shape slice (the
        # memory-defense parity twins) — added lines carrying
        # these passed the gate.
        r"|sb_secret_[A-Za-z0-9_-]{20,}"
        r"|re_[A-Za-z0-9_-]{24,}"
        r"|figd_[A-Za-z0-9_-]{20,}"
        r"|do[por]_v1_[A-Za-z0-9]{32,}"
        r"|(?:fo1|rnd|nfp|cfat)_[A-Za-z0-9_-]{20,}"
        r"|tvly-(?:dev-)?[A-Za-z0-9_-]{20,}"
        r"|jina_[A-Za-z0-9_-]{20,}"
        r"|fc-[0-9a-f]{32}\b"
        r"|fw_[A-Za-z0-9]{20,}"
        r"|pcsk_[A-Za-z0-9_-]{20,}"
        r"|sk_car_[A-Za-z0-9_-]{16,}"
        r"|glsa_[A-Za-z0-9_-]{20,}"
        r"|AT(?:ATT|CTT)3xFfG[A-Za-z0-9][A-Za-z0-9_-]{20,}"
        r"|pat[A-Za-z0-9]{14}\.[0-9a-f]{64}\b"
        r"|xai-[A-Za-z0-9_-]{20,}"
        r"|tgp_v1_[A-Za-z0-9_-]{20,}"
        r"|sbp_[A-Za-z0-9]{20,}"
        r"|lin_(?:api|oauth)_[A-Za-z0-9]{20,}"
        r"|ntn_[A-Za-z0-9]{20,}"
        r"|secret_[A-Za-z0-9]{32,}"
        r"|r8_[A-Za-z0-9]{20,}"
        r"|pplx-[A-Za-z0-9_-]{20,}"
        r"|AQ\.[A-Za-z0-9_-]{20,}"
        r"|dapi[0-9a-f]{32}\b"
        r"|xkeysib-[A-Za-z0-9_-]{20,}"
        r"|phx_[A-Za-z0-9_-]{20,}"
        r"|sdk-(?=[A-Za-z0-9]*\d)[A-Za-z0-9]{32,}"
        r"|secret-(?=[A-Za-z0-9]*\d)[A-Za-z0-9]{32,}"
        # P51B8-C: the next canonical bare-shape slice —
        # Neon/Cloudflare-user/Square/Spaces/Alibaba/Tencent
        # and the telegram bot<id>: form passed the gate.
        # Card/PAN/Aadhaar stay out: test fixtures use them.
        r"|napi_[A-Za-z0-9_-]{20,}"
        r"|cf(?:ut|oat)_[A-Za-z0-9_-]{20,}"
        r"|EAAA(?=[A-Za-z0-9_-]*\d)[A-Za-z0-9_-]{30,}"
        r"|DO00[A-Z0-9]{16,}"
        r"|LTAI[A-Za-z0-9]{12,}"
        r"|AKID[A-Za-z0-9]{16,}"
        r"|bot\d{8,10}:AA[A-Za-z0-9_-]{30,}"
        r"|EAA(?=[A-Za-z0-9]*\d)[A-Za-z0-9]{30,}"
        # P51B10-E: Razorpay/WooCommerce/Paddle/Sentry/FCM
        # bare shapes passed the gate (canonical parity).
        r"|rzp_(?:live|test)_[A-Za-z0-9]{10,}"
        r"|(?:ck|cs)_(?:live|test)_[A-Za-z0-9]{16,}"
        r"|pdl_(?:live|sdbx)_apikey_[A-Za-z0-9_-]{20,}"
        r"|sntry[us]_[A-Za-z0-9_-]{32,}"
        r"|AAAA[A-Za-z0-9_-]{7}:APA91b[A-Za-z0-9_-]{20,}"
        # P51B12-E: the b11 shapes (Checkout/Cashfree/
        # Mollie-test/Bitbucket) never reached this gate,
        # and Square/Braintree/Telnyx/Mollie-live/bare
        # sk_<40>/Mailgun key-<hex> passed it too.
        r"|sk_sbox_[A-Za-z0-9]{16,}"
        r"|cfsk_ma_(?:prod|test)_[A-Za-z0-9]{16,}"
        r"|test_(?=[A-Za-z0-9]*\d)[A-Za-z0-9]{24,}"
        r"|ATBB[A-Za-z0-9]{20,}"
        r"|sq0(?:atp|csp)-[A-Za-z0-9_-]{16,}"
        r"|access_token\$[A-Za-z0-9$._-]{10,}"
        r"|KEY[0-9A-Fa-f]{48,}"
        r"|live_(?=[A-Za-z0-9]*\d)[A-Za-z0-9]{24,}"
        r"|sk_[A-Za-z0-9]{40,}"
        r"|key-[0-9a-f]{32}\b"
        # P51B13-E: canonical shapes that never reached
        # this gate — bare telegram bot token (only the
        # bot<id>: spelling was known), SendGrid SG.,
        # Twilio SK<32hex>, npm_/pypi-, JWT, Discord/Slack
        # webhook URLs, age secret key, Vault hv[sb].,
        # Tailscale tskey-, DB URI userinfo password, and
        # the b13 memory shapes (LangSmith, Doppler, Fly
        # macaroon, GitLab gldt-, Mailchimp).
        r"|\b\d{8,10}:AA[A-Za-z0-9_-]{30,}"
        r"|SG\.[A-Za-z0-9_-]{16,}\.[A-Za-z0-9_-]{16,}"
        r"|\bSK[0-9a-f]{32}\b"
        r"|npm_[A-Za-z0-9]{20,}|pypi-[A-Za-z0-9_-]{20,}"
        r"|eyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}"
        r"\.[A-Za-z0-9_-]{10,}"
        r"|discord(?:app)?\.com/api/webhooks/\d+/[A-Za-z0-9_-]{10,}"
        r"|hooks\.slack\.com/(?:services|triggers)/[A-Za-z0-9/-]{10,}"
        r"|AGE-SECRET-KEY-1[A-Z0-9]{20,}"
        r"|\bhv[sb]\.[A-Za-z0-9_-]{20,}"
        r"|\btskey-(?:api|auth|client)-[A-Za-z0-9-]{16,}"
        r"|://[^/\s:@]+:[^/\s@]+@"
        r"|\blsv2_(?:pt|sk)_[0-9a-f_]{20,}"
        r"|\bdp\.(?:st|sa|pt|ct|scim|audit)\.[A-Za-z0-9._-]{20,}"
        r"|\bFlyV1\s+fm[12]_[A-Za-z0-9_-]{16,}"
        r"|\bgldt-[A-Za-z0-9_-]{16,}"
        r"|\b[0-9a-f]{32}-us\d{1,2}\b"
        # P51B14-E: the b14 shapes passed the gate — Adyen
        # AQE, Alpaca PK, Brave BSA, OneSignal os_v2_app_,
        # Flagsmith ser., Ghost id:secret, Voyage pa-,
        # PlanetScale pscale_, New Relic NRAK-.
        r"|\bAQE(?=[A-Za-z0-9+/=_-]*\d)[A-Za-z0-9+/=_-]{40,}"
        r"|\bPK(?=[A-Z0-9]*\d)[A-Z0-9]{16,}\b"
        r"|\bBSA(?=[A-Za-z0-9_-]*\d)[A-Za-z0-9_-]{24,}"
        r"|\bos_v2_app_[A-Za-z0-9_-]{20,}"
        r"|\bser\.(?=[A-Za-z0-9_-]*\d)[A-Za-z0-9_-]{24,}"
        r"|\b[0-9a-f]{24}:[0-9a-f]{64}\b"
        r"|\bpa-(?=[A-Za-z0-9]*\d)[A-Za-z0-9]{24,}"
        r"|\bpscale_(?:tkn|pw|oauth)_[A-Za-z0-9_-]{20,}"
        r"|\bNR(?:AK|AA)-[A-Z0-9]{20,}"
        # P51B15-E: the b15 shapes passed the gate —
        # Apify, Honeycomb, LaunchDarkly sdk-<uuid>,
        # Dropbox sl., dbt, Luma, Instagram, Browserbase,
        # WooCommerce ck_/cs_, HubSpot pat-na, PubNub,
        # Google refresh 1// and the empty-user DSN
        # (redis://:pass@ — only user:pass was known).
        r"|\bapify_api_[A-Za-z0-9_-]{20,}"
        r"|\bhc(?:aik|axi)_[A-Za-z0-9_-]{20,}"
        r"|\bsdk-[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b"
        r"|\bsl\.(?=[A-Za-z0-9_-]*\d)[A-Za-z0-9_-]{40,}"
        r"|\bdbt[cu]_[A-Za-z0-9_-]{20,}"
        r"|\bluma-[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b"
        r"|\bIGQVJ[A-Za-z0-9_-]{20,}"
        r"|\bbb_live_[A-Za-z0-9_-]{16,}"
        r"|\b(?:ck|cs)_[0-9a-f]{40}\b"
        r"|\bpat-(?:na|eu|ap)\d-[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b"
        r"|\b(?:pub|sub|sec)-c-[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b"
        r"|\b1//[A-Za-z0-9_-]{20,}"
        # P51B16-E parity: the b16 shapes (Klaviyo pk_,
        # Airtable, MailerSend, Trello, Typeform, Zoho,
        # Intercom, Square, PayPal, Discord) rode through
        # every list; Matrix syt_, Heroku HRKU-, Asana 1/,
        # GitLab glrt/glsoat and Modal ak-/as- were redacted
        # from logs/errors but stored whole / gate-passed.
        r"|\bpk_(?=[A-Za-z0-9]*\d)[A-Za-z0-9]{32,}"
        r"|\bpat[A-Za-z0-9]{14}\.[0-9a-f]{64}\b"
        r"|\bkey(?=[A-Za-z0-9]*\d)(?=[A-Za-z0-9]*[A-Z])[A-Za-z0-9]{14}\b"
        r"|\bmlsn\.[0-9a-f]{64}\b"
        r"|\bATTA[0-9a-f]{64}\b"
        r"|\btfp_[A-Za-z0-9_\-]{20,}"
        r"|\b1000\.[A-Za-z0-9_\-]{20,}\.[A-Za-z0-9_\-]{20,}"
        r"|\bdG9rOi0[A-Za-z0-9_\-]{20,}"
        r"|\bsq0atp-[A-Za-z0-9_\-]{20,}"
        r"|\bE21AA[A-Za-z0-9_\-]{20,}"
        r"|\b(?=[A-Za-z0-9_\-]*\d)[A-Za-z0-9_\-]{24,28}\.[A-Za-z0-9_\-]{6}\.[A-Za-z0-9_\-]{27,}"
        r"|\bsyt_[A-Za-z0-9_\-]{20,}"
        r"|HRKU-[0-9a-fA-F\-]{20,}"
        r"|\b1/\d{10,}:[0-9a-f]{32}\b"
        r"|\bgl(?:pat|dt|soat|rt|cbt|agent|wt|oas)-[A-Za-z0-9_\-]{16,}"
        r"|\b(?:ak|as)-(?=[A-Za-z0-9]*\d)[A-Za-z0-9]{24,}"
        # P51B17-E parity: the b17 shapes passed the gate
        # (see memory/defense.py for the list), and a bare
        # DSN userinfo token (Sentry https://<hex>@host —
        # the canonical scrub knew it, the gate only knew
        # the empty-user redis://:pass@ form).
        r"|://[A-Za-z0-9_\-]{20,}@"
        r"|\beyJrIjoi[A-Za-z0-9_\-]{20,}"
        r"|\bcio(?=[A-Za-z0-9]*\d)[A-Za-z0-9]{32}\b"
        r"|\boy2(?=[a-z0-9]*\d)[a-z0-9]{43}\b"
        r"|\bAAAA[A-Za-z0-9_\-]{20,}%3D[A-Za-z0-9_\-]{4,}"
        r"|\bAQ[VW](?=[A-Za-z0-9_\-]*\d)[A-Za-z0-9_\-]{40,}"
        r"|\bapi-[0-9a-f]{32,}\b"
        r"|\bst\.[0-9a-f]{32}\.[0-9a-f]{16}\.[0-9a-f]{32}\b"
        r"|\bbkua_[0-9a-f]{32,}\b"
        r"|\bCCIPAT_[A-Za-z0-9_\-]{20,}"
        r"|\bsq[apu]_[0-9a-f]{32,}\b"
        r"|\b00(?=[A-Za-z0-9_\-]*\d)[A-Za-z0-9_\-]{40}\b"
        r"|\bsecret-token-(?:test|live)-[A-Za-z0-9_\-]{16,}"
        r"|\bpk_(?:prod|test)_[A-Za-z0-9]{24,}"
        r"|\bos_v2_org_[A-Za-z0-9_\-]{20,}"
        r"|\bPT[0-9a-f]{32}\b"
        r"|\bAAAA[A-Za-z0-9_\-]{7,}:APA91b[A-Za-z0-9_\-]{20,}"
        r"|\bkey_[0-9a-f]{32,}\b"
        r"|\bstandard_[0-9a-f]{64}\b"
        r"|\bsk(?=[A-Za-z0-9]*\d)[A-Za-z0-9]{100,}\b"
        r"|\bIST\.eyJ[A-Za-z0-9_\-]{20,}"
        r"|\bwaka_[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b"
        r"|\b[0-2]/\d{10,}:[0-9a-f]{32}\b"
        r"|\b[A-Za-z0-9]{6}\.[A-Za-z0-9]{6}:[A-Za-z0-9_\-]{20,}"
        r"|\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}:[0-9a-f]{32,}\b"
        r"|\b[\w\-]+:(?:production|development)\.[0-9a-f]{32,}\b"
        r"|\bsk_(?=[A-Za-z0-9]*\d)(?=[A-Za-z0-9]*[A-Z])(?=[A-Za-z0-9]*[a-z])[A-Za-z0-9]{32,}\b"
        r"|\bS=s\d+:U=[A-Za-z0-9]+:E=[0-9a-f]+:C=[0-9a-f]+:P=\d+:A=[\w\-]+:V=\d+:H=[0-9a-f]{32,}\b"
        # P51B18-E parity: the b18 shapes (Scaleway
        # SCWSECRET-, New Relic NRAK-, Dynatrace dt0c01.,
        # Airtable pat, WooCommerce ck_/cs_, Sourcegraph
        # sgp_, Harness pat., Cloudflare v1.0-) rode
        # through every list; Contentful CFPAT-, Pulumi
        # pul-, 1Password ops_eyJ, Salesforce 00D..!..
        # and Ghost <hex24>:<hex64> were redacted from
        # logs/errors but stored whole / gate-passed here.
        r"|\bSCWSECRET-[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b"
        r"|\bNRAK-[A-Za-z0-9]{20,}\b"
        r"|\bdt0c01\.[A-Za-z0-9_\-]{16,}\.[A-Za-z0-9_\-]{32,}\b"
        r"|\bpat[A-Za-z0-9]{14}\.[0-9a-f]{64}\b"
        r"|\b(?:ck|cs)_[0-9a-f]{32,}\b"
        r"|\bsgp_[0-9a-f]{32,}\b"
        r"|\bpat\.[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\.[0-9a-f]{16,}\.[0-9a-f]{16,}\b"
        r"|\bv1\.0-[0-9a-f]{32,}-[0-9a-f]{32,}\b"
        r"|\bCFPAT-[A-Za-z0-9_\-]{20,}"
        r"|\bpul-[0-9a-f]{40}\b"
        r"|\bops_eyJ[A-Za-z0-9_\-]{20,}"
        r"|\b00D[A-Za-z0-9]{12,15}![A-Za-z0-9._\-]{20,}"
        r"|\b[0-9a-f]{24}:[0-9a-f]{64}\b"
        # Basic-auth header value and grouped card
        # number passed the gate (logs/errors/memory
        # already knew both).
        r"|[Bb]asic\s+[A-Za-z0-9+/=]{20,}"
        r"|\b\d{4}[ -]\d{4}[ -]\d{4}[ -]\d{4}\b"
        r"|\b\d{15,16}\b"
        r"|\b\d{3}-\d{2}-\d{4}\b"
        r"|\b[A-Z]{2}\d{2}(?:[ ]?[A-Z0-9]{4}){3,7}(?:[ ]?[A-Z0-9]{1,3})?\b"
        # P51B19-E parity: Flutterwave FLWSECK-, Xendit
        # xnd_ secret, Omise skey_, New Relic NRJS-,
        # Mercury mercury_production_ (also fixes the
        # secret-token: prefixed form here), Ably
        # app.key:secret, Azure AccountKey=.
        r"|\bFLWSECK(?:_TEST)?-[0-9a-f]{32,}-X\b"
        r"|\bxnd_(?:development|public)_[A-Za-z0-9]{20,}\b"
        r"|\bskey_(?:live|test)_[A-Za-z0-9]{16,}\b"
        r"|\bNRJS-[0-9a-f]{32,}\b"
        r"|\bmercury_production_[0-9a-f]{32,}\b"
        r"|\b[A-Za-z0-9]{6,}\.[A-Za-z0-9_\-]{4,}:(?=[A-Za-z0-9_\-]*\d)(?=[A-Za-z0-9_\-]*[A-Za-z])[A-Za-z0-9_\-]{16,}\b"
        r"|\bAccountKey=[A-Za-z0-9+/=]{20,}\b"
        # P51B20-E parity: the b20 shapes (PayPal A21AA,
        # MercadoPago APP_USR-, Mercury sandbox, Grafana
        # glc_eyJ, bare Fly fm1_/fm2_, Brevo xsmtpsib-,
        # Amazon amzn/Atza|/Atzr|, Axiom xaat-, tpuf_,
        # pnu_, FLWSECK without -X, sk_<hex32>) rode
        # through every list; RunPod rpa_, W&B wandb_v1_,
        # Trigger.dev tr_prod/tr_dev, Mapbox sk.eyJ and
        # Terraform atlasv1 passed the gate.
        r"|\bA21AA[A-Za-z0-9_-]{20,}"
        r"|\bAPP_USR-[A-Za-z0-9_-]{20,}"
        r"|\bmercury_sandbox_[0-9a-f]{32,}\b"
        r"|\bglc_eyJ[A-Za-z0-9_-]{20,}"
        r"|\bfm[12]_[A-Za-z0-9_-]{20,}"
        r"|\bxsmtpsib-[A-Za-z0-9_-]{20,}"
        r"|\bamzn1\.oa2-cs\.v1\.[0-9a-f]{32,}\b"
        r"|\bamzn\.mws\.[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b"
        r"|\bAtz[ar]\|[A-Za-z0-9_-]{20,}"
        r"|\bxaat-[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b"
        r"|\btpuf_[A-Za-z0-9_-]{20,}"
        r"|\bpnu_[A-Za-z0-9_-]{20,}"
        r"|\bFLWSECK(?:_TEST)?-[0-9a-f]{32,}\b"
        r"|\bsk_[0-9a-f]{32,}\b"
        r"|\brpa_[A-Za-z0-9]{20,}"
        r"|\bwandb_v1_[A-Za-z0-9_-]{20,}"
        r"|\btr_(?:prod|dev|staging)_[A-Za-z0-9]{20,}"
        r"|\bsk\.eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]{10,}"
        r"|\b[A-Za-z0-9_-]{10,}\.atlasv1\.[A-Za-z0-9_-]{20,}"
        # P51B21-E parity: Retool retool_ak_, Infisical st. service token,
        # Axiom xapt- personal token (xaat- was known),
        # LaunchDarkly api-/mob- keys (sdk- was known),
        # Polar polar_oat_, Vercel vck_, Artifactory AKCp,
        # Mandrill md-, Hugging Face api_org_, PagerDuty
        # u+/pdus+, Twitter AAAA...%3D bearer, and the AWS
        # access-key prefixes beyond AKIA/ASIA rode through
        # every list; ClickUp pk_<digits>, Discord mfa. and
        # ImageKit private_ were stored whole by memory
        # defense and/or passed the code gate, Slack xoxe-1-
        # refresh was stored whole by memory defense.
        r"|\bretool_ak_[A-Za-z0-9_\-]{20,}"
        r"|\bst\.[0-9a-f]{16,}(?:\.[A-Za-z0-9_\-]{8,})+"
        r"|\bxapt-[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b"
        r"|\b(?:api|mob)-[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b"
        r"|\bpolar_oat_[A-Za-z0-9_\-]{20,}"
        r"|\bvck_[A-Za-z0-9_\-]{20,}"
        r"|\bAKCp[A-Za-z0-9_\-]{20,}"
        r"|\bmd-[A-Za-z0-9]{20,}"
        r"|\bapi_org_[A-Za-z0-9_\-]{20,}"
        r"|\bu\+[A-Za-z0-9_\-]{20,}"
        r"|\bpdus\+[A-Za-z0-9_\-]{20,}"
        r"|\bAAAA[A-Za-z0-9%]{30,}%3[dD]"
        r"|\b(?:ABIA|ACCA|AGPA|AIDA|AIPA|ANPA|ANVA|AROA|ASCA)[A-Z0-9]{16}\b"
        r"|\bpk_\d{20,}\b"
        r"|\bmfa\.[A-Za-z0-9_\-]{20,}"
        r"|\bxoxe-1-[A-Za-z0-9\-]{10,}"
        r"|\bprivate_(?=[A-Za-z0-9_\-]*\d)[A-Za-z0-9_\-]{24,}"
        # P51B22-E parity: LangSmith lsv2_pt_/lsv2_sk_, Pushbullet
        # o. token, ntfy tk_, New Relic NRAL-/NRAA- (NRAK- was
        # known; NRJS- browser key is a public half, left), Plaid
        # access-<env>-<uuid>, Revolut oa_prod_/oa_sand_,
        # Databento db- rode through every list; Telnyx KEY<hex48>
        # passed both redactors (memory/code knew it), Mercury
        # secret-token: passed the code gate. Public halves left:
        # Langfuse pk-lf-, reCAPTCHA 6L, Square sq0idp-,
        # Flutterwave FLWPUBK-, Mailgun pubkey-, Stripe pk_live_.
        r"|\blsv2_(?:pt|sk)_[A-Za-z0-9_\-]{20,}"
        r"|\bo\.(?=[A-Za-z0-9]*\d)[A-Za-z0-9]{30,}\b"
        r"|\btk_(?=[A-Za-z0-9]*\d)[A-Za-z0-9]{20,}"
        r"|\bNR(?:AL|AA)-[A-Za-z0-9_\-]{20,}"
        r"|\baccess-(?:sandbox|development|production)-[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b"
        r"|\boa_(?:prod|sand)_[A-Za-z0-9_\-]{20,}"
        r"|\bdb-(?=[A-Za-z0-9]*\d)[A-Za-z0-9]{28,}"
        r"|\bKEY[0-9a-f]{48}\b"
        # P51B23-E parity: DeepL <uuid>:fx, Deno ddp_, Airtable
        # pat<id>.<hex>, Postman PMAK-, Cal cal_live_, Dub dub_
        # rode through every list (cal_live_ code-gate only).
        r"|\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}:fx\b"
        r"|\bddp_(?=[A-Za-z0-9]*\d)[A-Za-z0-9]{20,}"
        r"|\bpat(?=[A-Za-z0-9]*\d)[A-Za-z0-9]{14,}\.[0-9a-f]{32,}\b"
        r"|\bPMAK-[0-9a-f]{24,}-[0-9a-f]{32,}\b"
        r"|\bcal_live_(?=[A-Za-z0-9]*\d)[A-Za-z0-9]{20,}"
        r"|\bdub_(?=[A-Za-z0-9]*\d)[A-Za-z0-9]{20,}"
        # SWARM-G parity: Inngest signkey-prod/test-, the
        # Zhipu <32hex>.<16> key and a bare JWT (MiniMax
        # keys are JWTs) were redacted from logs/errors
        # but stored whole here / passed the code gate.
        r"|\bsignkey-(?:prod|test)-[A-Za-z0-9_\-]{16,}"
        r"|\b[0-9a-f]{32}\.[A-Za-z0-9]{16}\b"
        r"|\beyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}"
        r"|\bsecret-token:[A-Za-z0-9_\-]{20,}"
        r"|://:[^/\s@]+@")),
    ("bearer-token", re.compile(
        r"(?i)Bearer\s+[A-Za-z0-9\-._~+/=]{20,}")),
]
_PROTECTED_CONFIG = re.compile(
    r"(^|/)(\.eslintrc(\..*)?|eslint\.config\..*|\.prettierrc(\..*)?|"
    r"prettier\.config\..*|biome\.json.*|\.?ruff\.toml|\.flake8|mypy\.ini|"
    r"\.pre-commit-config\.yaml)$")


def review_gate(root: Path, scope: str = "") -> dict[str, Any]:
    """Deterministic review of the working-tree diff. Blocking findings
    (secrets, conflict markers, protected-config edits, out-of-scope
    files) fail the gate; the run must not finish 'done' over them."""
    if not is_git_repo(root):
        return {"status": "skipped", "findings": [], "files_changed": 0,
                "reason": "This workspace is not set up for saving versions yet."}
    status = git_status(root)
    findings: list[dict[str, str]] = []
    for entry in status["files"]:
        path = entry["path"]
        if scope and not (path == scope or path.startswith(scope.rstrip("/") + "/")):
            findings.append({"kind": "out-of-scope", "path": path,
                             "detail": "A file outside the chosen folder changed."})
        if _PROTECTED_CONFIG.search(path):
            findings.append({"kind": "protected-config", "path": path,
                             "detail": "The checking rules were changed instead of the code. Put the rules back and fix the code."})
        if is_secret_name(path) and entry["state"] != "untracked":
            findings.append({"kind": "secret-file", "path": path,
                             "detail": "A file that may hold passwords or keys was changed."})
    try:
        diff = git_diff(root)["diff"]
    except WorkspaceError:
        diff = ""
    current = ""
    for line in diff.splitlines():
        if line.startswith("+++ b/"):
            current = line[6:]
        if not line.startswith("+") or line.startswith("+++"):
            continue
        if re.match(r"\+(<{7}|={7}|>{7})(\s|$)", line):
            findings.append({"kind": "conflict-marker", "path": current,
                             "detail": "Unfinished merging marks were left in the new lines."})
        for _name, pattern in _SECRET_PATTERNS:
            if pattern.search(line):
                findings.append({"kind": "secret", "path": current,
                                 "detail": "A possible password or key was found in the new lines."})
    # Untracked new files are not in git diff; scan their content too.
    for entry in status["files"]:
        if entry["state"] != "untracked" or is_secret_name(entry["path"]):
            continue
        try:
            preview = file_preview(root, entry["path"])
        except WorkspaceError:
            continue
        if preview["binary"]:
            continue
        for _name, pattern in _SECRET_PATTERNS:
            if pattern.search(preview["content"]):
                findings.append({"kind": "secret", "path": entry["path"],
                                 "detail": "A possible password or key was found in this new file."})
    return {"status": "failed" if findings else "passed",
            "findings": findings,
            "files_changed": len(status["files"]),
            "branch": status["branch"]}


# ---------------------------------------------------------------- commit / PR
def _infer_type(paths: list[str]) -> str:
    if paths and all(re.search(r"(^|/)(tests?|__tests__)/|test_|_test\.|\.test\.", p)
                     for p in paths):
        return "test"
    if paths and all(p.endswith((".md", ".rst", ".txt")) for p in paths):
        return "docs"
    if any("fix" in Path(p).name.lower() for p in paths):
        return "fix"
    return "feat"


def commit_draft(root: Path, scope: str = "") -> dict[str, Any]:
    status = git_status(root, scope)
    paths = [f["path"] for f in status["files"]]
    if not paths:
        return {"empty": True, "message": "", "files": [],
                "detail": "Working tree is clean — nothing to commit."}
    ctype = _infer_type(paths)
    scope_name = Path(scope).name if scope else (
        paths[0].split("/")[0] if "/" in paths[0] else "")
    subject_paths = ", ".join(Path(p).name for p in paths[:3])
    subject = f"{ctype}({scope_name}): update {subject_paths}" if scope_name \
        else f"{ctype}: update {subject_paths}"
    if len(paths) > 3:
        subject += f" and {len(paths) - 3} more"
    body = "\n".join(f"- {f['state']}: {f['path']}" for f in status["files"])
    return {"empty": False, "message": f"{subject[:100]}\n\n{body}",
            "files": paths, "branch": status["branch"]}


def commit_paths(root: Path, message: str, paths: list[str]) -> dict[str, Any]:
    """Commit exactly the listed paths. Never -A; hooks run (not bypassed)."""
    _require_repo(root)
    message = (message or "").strip()
    if not message:
        raise WorkspaceError("Write a short note about this save first.")
    clean: list[str] = []
    for path in paths or []:
        resolve_contained(root, path)
        if is_secret_name(path):
            raise WorkspaceError("A file that may hold passwords or keys cannot be saved into version history here.")
        clean.append(path)
    if not clean:
        raise WorkspaceError("Choose the files to save into version history first. Sangam will not save everything for you.")
    # FIX14-BACKEND: a directory path ("." / a folder) expands to
    # every changed file under it — check the expanded candidate
    # set (working tree + already staged) for secret-like files
    # BEFORE staging anything, so "." cannot commit .env.
    literal = [literal_pathspec(path) for path in clean]
    candidates: set[str] = set()
    status = _git(root, ["status", "--porcelain=v1", "-z", "--", *literal])
    if status.returncode == 0:
        entries = status.stdout.split("\0")
        index = 0
        while index < len(entries):
            entry = entries[index]
            index += 1
            if len(entry) < 4:
                continue
            candidates.add(entry[3:])
            if entry[0] in "RC" or entry[1] in "RC":
                index += 1  # rename/copy source path follows
    staged = _git(root, ["diff", "--cached", "--name-only", "-z",
                         "--", *literal])
    if staged.returncode == 0:
        candidates.update(p for p in staged.stdout.split("\0") if p)
    for candidate in sorted(candidates):
        if is_secret_name(candidate):
            raise WorkspaceError(
                "A file that may hold passwords or keys cannot "
                "be saved into version history here. Choose "
                "the other files one by one.")
    add = _git(root, ["add", "--", *literal], mode="write")
    if add.returncode != 0:
        raise WorkspaceError("Sangam could not prepare those files for saving just now. Nothing was saved. Try again in a moment.")
    proc = _git(root, ["commit", "-m", message, "--", *literal],
                timeout=120, mode="write")
    if proc.returncode != 0:
        raise WorkspaceError(
            "Sangam could not save this version just now. "
            "Your files are unchanged. Try again in a moment.")
    head = _git(root, ["rev-parse", "--short", "HEAD"]).stdout.strip()
    return {"committed": True, "sha": head, "paths": clean,
            "output": proc.stdout.strip()[:1000]}


def pr_draft(root: Path, base: str = "main") -> dict[str, Any]:
    _require_repo(root)
    base = _check_ref(base or "main")
    status = git_status(root)
    branch = status["branch"]
    if not branch or branch == base:
        return {"empty": True, "title": "", "body": "", "branch": branch,
                "base": base,
                "detail": "You are not on a separate work branch. Start a "
                          "separate branch for this work first, "
                          "then ask for a review."}
    log = _git(root, ["log", "--format=%s", f"{base}..HEAD"])
    subjects = [ln for ln in log.stdout.splitlines() if ln.strip()]
    stat = _git(root, ["diff", "--stat=200", f"{base}...HEAD"]).stdout.strip()
    if not subjects and not stat:
        return {"empty": True, "title": "", "body": "", "branch": branch,
                "base": base,
                "detail": "There is nothing new to review yet."}
    title = subjects[0] if subjects else f"Changes on {branch}"
    body = ("## Summary\n" + "\n".join(f"- {s}" for s in subjects)
            + f"\n\n## Files\n```\n{stat[:4000]}\n```\n\n"
            "## Verification\n- [ ] Tests run (state command + result)\n"
            "- [ ] Review gate clean\n")
    return {"empty": False, "title": title[:120], "body": body,
            "branch": branch, "base": base, "commits": subjects,
            "dirty_files": len(status["files"])}


def pr_create(root: Path, title: str, body: str, base: str = "main") -> dict[str, Any]:
    """Create a PR via the gh CLI. Explicit user action only (route
    requires confirm=true). Pushes the current branch first — stated
    plainly because that is a real outward action."""
    _require_repo(root)
    base = _check_ref(base or "main")
    if not (title or "").strip():
        raise WorkspaceError("Write a title for this review first.")
    branch = git_status(root)["branch"]
    if not branch or branch == base:
        raise WorkspaceError("Start a separate branch for this work first, then ask for a review.")
    gh = shutil.which("gh")
    if not gh:
        raise WorkspaceError(
            "The GitHub tool is not installed on this computer, "
            "so Sangam cannot send this for review. Use the "
            "draft above and open the review in your browser. "
            "Nothing was sent.")
    push = _git(root, ["push", "-u", "origin", branch], timeout=180, mode="push")
    if push.returncode != 0:
        raise WorkspaceError(
            "Sangam could not send this branch for review just "
            "now, so no review was opened. Try again in a "
            "moment.")
    try:
        proc = subprocess.run(
            [gh, "pr", "create", "--base", base, "--head", branch,
             "--title", title.strip(), "--body", body or ""],
            capture_output=True, text=True, timeout=120, cwd=str(root), **no_window_kwargs())
    except (subprocess.TimeoutExpired, OSError) as exc:
        raise WorkspaceError("Sangam could not open this review just now. Try again in a moment.") from exc
    if proc.returncode != 0:
        raise WorkspaceError(
            "Sangam could not open this review just now. "
            "Try again in a moment.")
    return {"created": True, "url": proc.stdout.strip().splitlines()[-1],
            "branch": branch, "base": base}


# ------------------------------------------------- P9-EXIST human coding
# A person writing code by hand in Sangam: create/edit/save a file in
# their own workspace and run it, with no model involved. Same trust
# boundary as the code agent's own tools (the signed-in owner running
# their own code on their own machine), with path containment,
# secret-file refusal, size/output caps and a hard timeout. Argv only,
# never a shell; environment is stripped to a minimal set.
MAX_WRITE_CHARS = 500_000
MAX_RUN_OUTPUT_CHARS = 20_000
RUNNABLE = {".py": "python", ".js": "javascript", ".mjs": "javascript"}


def write_workspace_file(root: Path, rel: str, content: str,
                         expected_sha256: str | None = None) -> dict[str, Any]:
    """Create or overwrite a text file inside the workspace (atomic).

    P15-CREATIVE stale-save guard: when the caller passes the sha256
    it saw on open, a file changed since then (another tab, the agent,
    an external editor) is refused instead of silently overwritten —
    the caller's text stays in the editor to copy or re-open against.
    No expectation (new file / older caller) keeps the old behaviour.
    """
    target = resolve_contained(root, rel)
    if target == Path(root).resolve():
        raise WorkspaceError("Give the file a name first, for example hello.py.")
    if is_secret_name(rel):
        raise WorkspaceError("Files that may hold passwords or keys cannot be edited here.")
    if any(part in IGNORE_DIRS for part in target.relative_to(Path(root).resolve()).parts):
        raise WorkspaceError("Files in that folder cannot be edited here. Choose another folder in the workspace.")
    if len(content or "") > MAX_WRITE_CHARS:
        raise WorkspaceError("That file is too large to save here. Save a smaller file, up to 500,000 characters.")
    if "\x00" in (content or ""):
        raise WorkspaceError("Only text files can be edited here.")
    if expected_sha256 and target.is_file():
        # FIX33-D: stream the stale-save hash — the target may be
        # a huge file the editor previewed truncated; reading it
        # whole to compare hashes loaded it all into memory.
        digest = hashlib.sha256()
        with target.open("rb") as fh:
            for chunk in iter(lambda: fh.read(1024 * 1024), b""):
                digest.update(chunk)
        current = digest.hexdigest()
        if current != expected_sha256:
            raise WorkspaceError(
                "This file changed since you opened it, so saving would "
                "overwrite the newer version. Your text is still here — "
                "copy it, re-open the file to see the current version, "
                "then save again.")
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(target.parent), prefix=".sangam-edit-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(content or "")
        os.replace(tmp, target)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return {"path": rel_of(root, target), "size": target.stat().st_size,
            "lines": (content or "").count("\n") + (1 if content else 0),
            "sha256": hashlib.sha256(
                (content or "").encode("utf-8")).hexdigest()}


RUN_FILE_WARNING = (
    "This runs on your computer with your account's permissions — "
    "it is not sandboxed. Only run code you trust. Sangam removes "
    "secret environment variables, caps the output and stops the "
    "whole program if it runs too long, but the code can still "
    "read and change your files and use the network."
)


def run_workspace_file(root: Path, rel: str, timeout: float = 15.0) -> dict[str, Any]:
    """Run the owner's own .py/.js file; bounded time and output.

    SAFE-0 14a honesty: this is the owner's code running as the
    owner — NOT a sandbox. The warning rides every result and the
    UI shows it beside the Run button before anything runs.
    """
    target = resolve_contained(root, rel)
    if is_secret_name(rel):
        raise WorkspaceError("Files that may hold passwords or keys cannot be run here.")
    if not target.is_file():
        raise WorkspaceError("That file could not be found in the workspace. Save it first, then run it.")
    kind = RUNNABLE.get(target.suffix.lower())
    if kind is None:
        raise WorkspaceError(
            "Only Python (.py) and JavaScript (.js) files can be "
            "run here. This file can be edited and saved, but "
            "not run.")
    if kind == "python":
        argv = script_argv(target)  # frozen: exe is not Python (P51B92-D)
    else:
        node = shutil.which("node")
        if not node:
            raise WorkspaceError("Node.js is not installed, so JavaScript files cannot run here yet.")
        argv = [node, str(target)]
    timeout = max(1.0, min(float(timeout or 15.0), 60.0))
    try:
        result = run_capped_sync(
            argv, cwd=str(target.parent), timeout=timeout,
            cap_bytes=MAX_RUN_OUTPUT_CHARS)
    except OSError as exc:
        raise WorkspaceError(
            "That file could not be run just now. Try again in a "
            "moment.") from exc
    stdout, stderr = result.stdout_text(), result.stderr_text()
    truncated = (result.truncated
                 or len(stdout) > MAX_RUN_OUTPUT_CHARS
                 or len(stderr) > MAX_RUN_OUTPUT_CHARS)
    return {"path": rel_of(root, target), "language": kind,
            "returncode": result.returncode,
            "timed_out": result.timed_out,
            "stdout": stdout[:MAX_RUN_OUTPUT_CHARS],
            "stderr": stderr[:MAX_RUN_OUTPUT_CHARS],
            "truncated": truncated,
            "sandboxed": False, "warning": RUN_FILE_WARNING}
