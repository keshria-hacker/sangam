"""
skills/importer.py — curated registry import, never auto-install
(deep-read Wave 2, skill recommendations distribution adapted to ask-before-act).

Flow, per skill, always in this order:

1. ``preview_curated_import(owner, repo, skill, ref)`` — fetches the
   skill directory from the upstream repo, computes a per-file SHA-256
   manifest, runs the server-side scan + authoring checks, and returns
   the preview. It writes NOTHING to the user skills root.
2. The user reviews the preview (files + hashes + scan results) and
   explicitly installs THAT ONE skill.
3. ``install_curated(preview, fetcher)`` — re-fetches, verifies every
   hash still matches the preview, then installs via verify.install_skill
   and records the upstream commit in skills-lock.json.

There is deliberately no bulk install and no ``-y`` path: a list of
skills is rejected, and install requires the exact preview the user saw.
The default fetcher reads public GitHub repos (contents API + raw
files, no auth, 15s timeout). Tests inject a fake fetcher; the fetcher
contract is ``fetcher(owner, repo, skill, ref) -> {"commit": str,
"files": {relpath: bytes}}``. Files are expected under the skill dir
itself (SKILL.md at the top, scripts/ + references/ beside it).
"""
from __future__ import annotations

import hashlib
import json
import re
import tempfile
import urllib.request
from pathlib import Path
from typing import Callable
from urllib.parse import quote

from .scan import scan_skill_dir
from .verify import (
    _write_lock,
    dry_run_install,
    install_skill,
    read_lock,
    run_skill_checks,
)

Fetcher = Callable[[str, str, str, str], dict]

_GITHUB_API = "https://api.github.com/repos/{owner}/{repo}/contents/{path}?ref={ref}"
_GITHUB_RAW = "https://raw.githubusercontent.com/{owner}/{repo}/{ref}/{path}"
_TIMEOUT_S = 15
# P15-STRESS: upstream reads were unbounded — one huge "skill" file
# (or a listing flood) could exhaust memory before any scan ran.
MAX_LISTING_BYTES = 1 * 1024 * 1024
MAX_SKILL_FILE_BYTES = 5 * 1024 * 1024
MAX_SKILL_TOTAL_BYTES = 16 * 1024 * 1024
MAX_SKILL_FILES = 200


def _validate_owner_repo_skill(owner: str, repo: str, skill: str) -> None:
    import re
    for label, value in (("owner", owner), ("repo", repo), ("skill", skill)):
        # FIX21-SEC: ".." matched the shape and walked the fixed
        # GitHub/raw URLs out of the named repo.
        if not value or value in (".", "..") or not re.fullmatch(r"[A-Za-z0-9_.\-]+", value):
            raise ValueError(f"Invalid {label}: {value!r}")


def _validate_ref(ref: str) -> str:
    """Branch/tag/sha only — a ref with ``..`` or a leading slash
    could walk the raw URL out of the named repo (P15-STRESS)."""
    if not ref or len(ref) > 200 or ".." in ref or "//" in ref \
            or ref.startswith(("-", ".", "/")) or ref.endswith("/") \
            or not re.fullmatch(r"[A-Za-z0-9_.\-/]+", ref):
        raise ValueError(f"Invalid ref: {ref!r}")
    return ref


def _read_capped(resp, max_bytes: int, what: str) -> bytes:
    body = resp.read(max_bytes + 1)
    if len(body) > max_bytes:
        raise ValueError(
            f"Upstream {what} is too large (over "
            f"{max_bytes // (1024 * 1024)} MB); refusing to import it.")
    return body


def github_fetcher(owner: str, repo: str, skill: str, ref: str) -> dict:
    """Default fetcher: public GitHub repo, skill dir at skills/<skill>/.

    Tries ``skills/<skill>`` first, then ``<skill>`` at the repo root.
    Returns {"commit": <sha or ref>, "files": {relpath: bytes}}.
    """
    _validate_owner_repo_skill(owner, repo, skill)
    ref = _validate_ref(ref)
    for base in (f"skills/{skill}", skill):
        url = _GITHUB_API.format(owner=owner, repo=repo, path=base,
                                 ref=quote(ref, safe=""))
        req = urllib.request.Request(url, headers={"Accept": "application/vnd.github+json",
                                                   "User-Agent": "Sangam-skills-importer"})
        try:
            with urllib.request.urlopen(req, timeout=_TIMEOUT_S) as resp:
                listing = json.loads(
                    _read_capped(resp, MAX_LISTING_BYTES, "directory listing"))
        except Exception:
            continue
        if not isinstance(listing, list):
            continue
        files: dict[str, bytes] = {}
        total = 0
        for entry in listing:
            if not isinstance(entry, dict) or entry.get("type") != "file":
                continue
            if len(files) >= MAX_SKILL_FILES:
                raise ValueError(
                    f"Upstream skill has over {MAX_SKILL_FILES} files; "
                    "refusing to import it.")
            raw = _GITHUB_RAW.format(
                owner=owner, repo=repo,
                ref=quote(ref, safe="/"),
                path=quote(str(entry.get("path") or ""), safe="/"))
            with urllib.request.urlopen(
                    urllib.request.Request(raw, headers={"User-Agent": "Sangam-skills-importer"}),
                    timeout=_TIMEOUT_S) as resp:
                data = _read_capped(
                    resp, MAX_SKILL_FILE_BYTES,
                    f"file {entry.get('name')!r}")
            total += len(data)
            if total > MAX_SKILL_TOTAL_BYTES:
                raise ValueError(
                    "Upstream skill is too large in total (over "
                    f"{MAX_SKILL_TOTAL_BYTES // (1024 * 1024)} MB); "
                    "refusing to import it.")
            files[entry["name"]] = data
        if "SKILL.md" not in files:
            raise ValueError(f"Upstream dir {base} has no SKILL.md")
        return {"commit": ref, "files": files}
    raise ValueError(f"Skill {skill!r} not found in {owner}/{repo} "
                     "(tried skills/<skill>/ and <skill>/) — check owner/repo/skill")


def _materialize(files: dict[str, bytes], skill: str) -> Path:
    """Write fetched files into a temp dir NAMED AFTER THE SKILL and
    return it (batch 11, D-STAB11-4 fix: the spec-identifier check
    requires id == parent dir name, and the preview must check the skill
    as it will be installed at config/skills/<skill> — materializing
    into a random mkdtemp name made every well-formed skill fail the
    check. The scan's reported skill name is the dir name too, so this
    fixes that as well. Callers must rmtree tmp.parent (the mkdtemp)."""
    tmp = Path(tempfile.mkdtemp(prefix="sangam-skill-import-"))
    # Both sides resolved: tempfile may hand back a Windows 8.3 short
    # path (e.g. ABHISHEK~1) and target.resolve() normalizes to the long
    # form, so an unresolved-vs-resolved comparison would false-positive
    # on EVERY file (Windows-only bug).
    root = (tmp / skill).resolve()
    root.mkdir(parents=True, exist_ok=True)
    # SB-07: validate every relative path up front — no absolute
    # paths, no dot-segments, no backslash separators — before a
    # single byte is written, and enforce the fetch caps here too
    # (a fetcher must not be able to bypass them).
    if len(files) > MAX_SKILL_FILES:
        raise ValueError(f"Upstream skill has over {MAX_SKILL_FILES} files")
    total = 0
    for rel, data in files.items():
        if not isinstance(rel, str) or not rel or rel.startswith(("/", "\\")) \
                or "\\" in rel or any(part in ("", ".", "..")
                                       for part in rel.split("/")):
            raise ValueError(f"Upstream file path is not allowed: {rel!r}")
        if not isinstance(data, (bytes, bytearray)):
            raise ValueError(f"Upstream file is not bytes: {rel!r}")
        if len(data) > MAX_SKILL_FILE_BYTES:
            raise ValueError(f"Upstream file too large: {rel!r}")
        total += len(data)
        if total > MAX_SKILL_TOTAL_BYTES:
            raise ValueError("Upstream skill is too large in total")
    for rel, data in files.items():
        target = root / rel
        resolved = target.resolve()
        if root not in resolved.parents and resolved != root:
            raise ValueError(f"Upstream file escapes skill dir: {rel!r}")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    return root


def preview_curated_import(owner: str, repo: str, skill: str, ref: str = "main",
                           fetcher: Fetcher | None = None) -> dict:
    """Dry-run preview for ONE skill. Writes nothing to the skills root."""
    _validate_owner_repo_skill(owner, repo, skill)
    ref = _validate_ref(ref)
    fetched = (fetcher or github_fetcher)(owner, repo, skill, ref)
    files = fetched.get("files") or {}
    commit = fetched.get("commit") or ""
    if "SKILL.md" not in files:
        raise ValueError("Upstream skill has no SKILL.md; refusing preview")
    manifest = [{"path": rel,
                 "sha256": hashlib.sha256(data).hexdigest(),
                 "size": len(data)}
                for rel, data in sorted(files.items())]
    tmp = _materialize(files, skill)
    try:
        # SB-07 id/destination: dry_run_install validates the
        # frontmatter id as a plain slug (no traversal) and names
        # the real destination — the preview must show where the
        # skill will actually land, not assume it equals the
        # upstream directory name.
        dest_name = dry_run_install(tmp)["name"]
        scan = scan_skill_dir(tmp)
        checks = run_skill_checks(tmp)
    finally:
        import shutil
        shutil.rmtree(tmp.parent, ignore_errors=True)
    return {
        "owner": owner, "repo": repo, "skill": skill, "ref": ref,
        "commit": commit, "files": manifest, "file_count": len(manifest),
        "scan": scan, "checks": checks,
        "destination": f"config/skills/{dest_name}",
        "dest_name": dest_name,
    }


def install_curated(preview: dict, fetcher: Fetcher | None = None) -> dict:
    """Explicit per-skill Install for exactly the previewed skill.

    Re-fetches, verifies every hash against the preview, then installs
    and records the upstream commit in skills-lock.json. A preview for
    a list of skills, a hash drift, or a missing commit is refused.
    """
    if isinstance(preview, list):
        raise ValueError("Bulk install is not supported: install one skill "
                         "at a time with its own explicit preview")
    owner, repo, skill = preview["owner"], preview["repo"], preview["skill"]
    commit = preview.get("commit") or ""
    if not commit:
        raise ValueError("Cannot install without a recorded upstream commit")
    fetched = (fetcher or github_fetcher)(owner, repo, skill, preview.get("ref", "main"))
    if fetched.get("commit") and fetched["commit"] != commit:
        raise ValueError(f"Upstream commit moved since preview "
                         f"({commit} -> {fetched['commit']}); re-preview first")
    files = fetched.get("files") or {}
    expected = {f["path"]: f["sha256"] for f in preview.get("files", [])}
    # SB-07 exact-set verification: the fetched set must be exactly
    # the previewed set — an extra file added upstream after the
    # preview must not install unpreviewed.
    if set(files) != set(expected):
        raise ValueError(
            "Upstream file set changed since preview "
            f"(previewed {sorted(expected)}, now {sorted(files)}); "
            "re-preview first")
    for rel, sha in expected.items():
        if hashlib.sha256(files[rel]).hexdigest() != sha:
            raise ValueError(f"Upstream file changed since preview: {rel}")
    tmp = _materialize(files, skill)
    try:
        result = install_skill(tmp, version=commit[:12] if len(commit) >= 12 else commit,
                               expected_files=preview.get("files", []))
    finally:
        import shutil
        shutil.rmtree(tmp.parent, ignore_errors=True)
    lock = read_lock()
    entry = lock.get(result["name"]) or {}
    entry["upstream"] = {"owner": owner, "repo": repo, "skill": skill,
                         "ref": preview.get("ref", "main"), "commit": commit}
    entry["files"] = [f["path"] for f in preview.get("files", [])]
    lock[result["name"]] = entry
    _write_lock(lock)
    return {**result, "upstream": entry["upstream"]}
