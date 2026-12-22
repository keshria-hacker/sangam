"""
backend/project_pack.py — P3-1 "Pack project" (repomix #67, ADOPT),
extended by P3-50.

Packs a Sangam project's linked sources (uploaded files, saved documents,
notes, webpages) into ONE AI-friendly file — Markdown by default, XML on
request — with a file tree, per-file token counts and a total, gitignore-style
ignore rules and secret scrubbing.

Inspired by repomix (https://github.com/yamadashy/repomix, MIT): the output
shape (single file, tree, per-file token counts, git-aware ignore, secret
scrubbing) follows repomix's design. The implementation is original Sangam
code — no repomix code is vendored, and the feature is branded "Pack project",
never "Repomix".

Design notes (see ``~/workspace/sangam-phase3/batches/p3-1-repomix-pack.md``
and ``P3-50.md``):

- Pure functions over ``(kind, path, content)`` triples: no DB, no HTTP, so
  the packer is unit-testable in isolation. The route layer translates the
  project's source queries into triples.
- Token counts are REAL: cl100k_base via Sangam's ``context_manager``
  (tiktoken). If tiktoken is unavailable the counter falls back to chars/4
  and the pack is labelled ``token_method="estimate"`` — never presented
  as exact.
- Ignore rules are gitignore-SYNTAX patterns (``*``, ``**``, ``?``, trailing
  ``/`` directory patterns, ``!`` negation, ``#`` comments) matched against
  the virtual pack paths. ``pathspec`` is deliberately NOT used: it is in
  the dev venv but is not a declared dependency (absent from
  requirements.txt / pyproject.toml).
- A root ``.gitignore`` linked to the project is consumed as pack config:
  its lines become extra ignore patterns and the file itself is excluded
  (reason "pack configuration (.gitignore)").
- Secret scrubbing uses ``memory/defense``. Lenient mode (the default,
  P3-1): credential filenames are EXCLUDED and named (never silent);
  block-severity content matches are redacted in place with ``[REDACTED]``
  and the file is flagged — the pack never fails outright because of one
  bad file, and a secret value never appears in the output (the scan report
  never echoes match values). Strict mode (``fail_on_secrets=True``, the
  HTTP routes' default, P3-50 D-P50-2): any file matching a credential
  filename or a block-severity content pattern FAILS the whole pack —
  ``PackSecretsError`` names every offending file and nothing is rendered.
- Binary/asset suffixes and empty content are excluded with a reason.
- Per-file content is truncated at ``MAX_FILE_CHARS`` (same convention as
  ``research/pack.py``) and flagged ``truncated: true``.
- Splitting (P3-50 D-P50-3): when ``max_tokens_per_part`` is set and the
  pack total exceeds it, files are greedily packed into parts of at most
  that many tokens (a single over-cap file forms its own part) and every
  part renders its own Markdown/XML with an explicit "Part i of N"
  header. Nothing is silently truncated to fit a cap.
- Compression: none in v1 (D-P50-8) — no trimming is verifiably lossless
  across languages, so the pack ships full file contents only.
"""

from __future__ import annotations

import re
from urllib.parse import urlsplit
from xml.sax.saxutils import escape

from .memory.defense import scan_text, secret_filename

MAX_FILE_CHARS = 200_000

# P3-50 D-P50-5: a part holds at most this many tokens by default. Small
# projects pack as one part (unchanged behaviour); large ones split into
# an explicit part list instead of being truncated or refused.
DEFAULT_MAX_TOKENS_PER_PART = 100_000


class PackSecretsError(ValueError):
    """Strict-mode pack failure (P3-50 D-P50-2): one or more selected files
    match a known credential format. ``files`` names every offending file
    (``{path, reason, patterns}``) — pattern NAMES only, never a secret
    value, so the error is safe to return to the caller and to log."""

    def __init__(self, files: list[dict]):
        self.files = files
        # P51B115-F: plain message, no file-name echo; the
        # structured ``files`` list still names them for the
        # page that shows which files to remove.
        super().__init__(
            "Some files in this project may hold passwords "
            "or keys, so the packed copy was not made.")


def parse_gitignore_text(content: str) -> list[str]:
    """Pattern lines from a ``.gitignore`` file: blank lines and ``#``
    comments dropped, everything else kept verbatim for the matcher."""
    lines: list[str] = []
    for raw in (content or "").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        lines.append(line)
    return lines


# Sangam ignore list, applied to the virtual pack paths. Mirrors the
# directory packer's SKIP_DIRS / SKIP_SUFFIXES (backend/research/pack.py)
# so the two packers agree on what "binary / generated / vendored" means.
DEFAULT_IGNORE_PATTERNS: tuple[str, ...] = (
    ".git/",
    "node_modules/",
    "__pycache__/",
    ".venv/",
    "venv/",
    ".tox/",
    ".pytest_cache/",
    "dist/",
    "build/",
    ".next/",
    "*.pyc",
    "*.pyo",
    "*.so",
    "*.dll",
    "*.exe",
    "*.o",
    "*.a",
    "*.zip",
    "*.tar",
    "*.gz",
    "*.png",
    "*.jpg",
    "*.jpeg",
    "*.gif",
    "*.ico",
    "*.pdf",
    "*.mp3",
    "*.mp4",
    "*.woff",
    "*.woff2",
    "*.ttf",
)

_TOKEN_COUNTER: dict[str, object] = {"ready": False, "exact": False}


def _count_tokens_exact(text: str) -> int | None:
    """Real cl100k_base count via context_manager, or None if unavailable."""
    if not _TOKEN_COUNTER["ready"]:
        _TOKEN_COUNTER["ready"] = True
        try:
            from .context_manager import _ensure_tiktoken_cache_dir, count_tokens  # noqa: PLC0415 — lazy by design (keeps the packer importable without the provider stack)

            _ensure_tiktoken_cache_dir()
            import tiktoken  # noqa: PLC0415 — lazy by design (tokenizer optional; chars/4 fallback)

            encoding = tiktoken.get_encoding("cl100k_base")
            _TOKEN_COUNTER["exact"] = True
            _TOKEN_COUNTER["count"] = lambda value: count_tokens(value, encoding)
        except Exception:
            _TOKEN_COUNTER["exact"] = False
    if _TOKEN_COUNTER["exact"]:
        return _TOKEN_COUNTER["count"](text)  # type: ignore[operator]
    return None


def count_pack_tokens(text: str) -> tuple[int, str]:
    """Return ``(tokens, method)`` — method is ``"cl100k_base"`` for a real
    tokenizer count, ``"estimate"`` for the chars/4 fallback."""
    exact = _count_tokens_exact(text)
    if exact is not None:
        return exact, "cl100k_base"
    return max(1, len(text) // 4), "estimate"


def reset_token_counter_for_testing() -> None:
    """Forget the cached tokenizer (tests only)."""
    _TOKEN_COUNTER.clear()
    _TOKEN_COUNTER.update({"ready": False, "exact": False})


# A whole PEM private-key block (BEGIN … body … END). ``defense.scan_text``
# only masks the BEGIN marker line, which would leave the key BODY in the
# pack — so PEM blocks are redacted wholesale here, before the scan.
_PEM_BLOCK = re.compile(
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----",
    re.DOTALL,
)


def _redact_pem_blocks(content: str) -> tuple[str, bool]:
    redacted, count = _PEM_BLOCK.subn("[REDACTED]", content)
    return redacted, count > 0


def _matches_rules(matcher: IgnoreMatcher, path: str) -> bool:
    """True when ``matcher`` matches ``path`` — either against the full
    virtual pack path (``files/src/app.py``) or against the path with the
    top-level kind folder stripped (``src/app.py``). Users write globs in
    project-relative terms, and a rooted ``.gitignore`` line means the
    same; the virtual ``files/`` prefix must not force them to spell it.
    ``IgnoreMatcher`` itself stays raw-path (its unit tests pin that)."""
    if matcher.is_ignored(path):
        return True
    stripped = "/".join(path.split("/")[1:])
    return bool(stripped) and matcher.is_ignored(stripped)


def _pattern_to_regex(pattern: str) -> re.Pattern:  # noqa: PLR0912 — one branch per glob token kind
    """Translate one gitignore pattern (no ``!``, no trailing ``/``) to a
    regex matching a POSIX path. ``*`` never crosses ``/``; ``**`` does."""
    anchored = "/" in pattern[:-1] if pattern else False
    body = pattern.lstrip("/")
    out: list[str] = []
    i = 0
    while i < len(body):
        ch = body[i]
        if ch == "*":
            if body[i : i + 2] == "**":
                if body[i : i + 3] == "**/":
                    out.append("(?:.*/)?")
                    i += 3
                elif body[i - 1 : i] == "/" and i + 2 == len(body):
                    out.append(".*")
                    i += 2
                else:
                    out.append(".*")
                    i += 2
            else:
                out.append("[^/]*")
                i += 1
        elif ch == "?":
            out.append("[^/]")
            i += 1
        elif ch == "[":
            j = body.find("]", i + 1)
            if j == -1:
                out.append(re.escape(ch))
                i += 1
            else:
                out.append(body[i : j + 1])
                i = j + 1
        else:
            out.append(re.escape(ch))
            i += 1
    regex = "".join(out)
    if anchored:
        return re.compile(f"^(?:{regex})$")
    # Unanchored: match the pattern against the basename chain — i.e. the
    # pattern may match at any depth, exactly like gitignore.
    return re.compile(f"^(?:.*/)?(?:{regex})$")


class IgnoreMatcher:
    """Ordered gitignore-style rules; later rules win, ``!`` negates."""

    def __init__(self, patterns: list[str] | tuple[str, ...] = ()):
        self._rules: list[tuple[re.Pattern, bool, bool]] = []
        for raw in patterns:
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            negated = line.startswith("!")
            if negated:
                line = line[1:].strip()
                if not line:
                    continue
            dir_only = line.endswith("/")
            if dir_only:
                line = line.rstrip("/")
            if not line:
                continue
            self._rules.append((_pattern_to_regex(line), negated, dir_only))

    def is_ignored(self, path: str) -> bool:
        """True when ``path`` (POSIX, relative) is ignored by the rules."""
        ignored = False
        parts = [p for p in path.split("/") if p not in ("", ".")]
        for regex, negated, dir_only in self._rules:
            candidates = ["/".join(parts[:n]) for n in range(1, len(parts) + 1)]
            if dir_only:
                # A directory pattern ignores the dir itself and everything
                # beneath it; the last segment (the file) never counts.
                candidates = candidates[:-1]
            if any(regex.match(candidate) for candidate in candidates):
                ignored = not negated
        return ignored


# ---------------------------------------------------------------------------
# virtual paths
# ---------------------------------------------------------------------------


def slugify(value: str, fallback: str = "untitled") -> str:
    """Lowercase slug for titles/URLs; never empty, never has ``/``."""
    slug = re.sub(r"[^a-z0-9]+", "-", (value or "").lower()).strip("-")
    return slug or fallback


def virtual_path(
    kind: str, *, title: str = "", filename: str = "", notebook: str = "", url: str = ""
) -> str:
    """Stable repo-like path for a project source inside the pack."""
    if kind == "files":
        # Keep relative path segments (so ignore rules can see them) but
        # never let a filename escape the files/ folder.
        parts = [p for p in (filename or "untitled").split("/") if p not in ("", ".", "..")]
        name = "/".join(parts) or "untitled"
        return f"files/{name}"
    if kind == "documents":
        return f"documents/{slugify(title, 'document')}.md"
    if kind == "notes":
        folder = slugify(notebook, "notes") if notebook else "notes"
        return f"notes/{folder}/{slugify(title, 'note')}.md"
    if kind == "webpages":
        split = urlsplit(url or "")
        host = slugify(split.netloc or "web", "web")
        page = slugify(split.path.strip("/") or split.netloc or "page", "page")
        return f"webpages/{host}/{page}.md"
    return f"{kind}/{slugify(title or filename or url, 'item')}.md"


def _dedupe_paths(paths: list[str]) -> list[str]:
    """Append ``-2``, ``-3`` … before the extension on collisions."""
    seen: dict[str, int] = {}
    out: list[str] = []
    for path in paths:
        count = seen.get(path, 0) + 1
        seen[path] = count
        if count == 1:
            out.append(path)
            continue
        stem, dot, ext = path.rpartition(".")
        out.append(f"{stem}-{count}.{ext}" if dot else f"{path}-{count}")
    return out


# ---------------------------------------------------------------------------
# packing
# ---------------------------------------------------------------------------


def pack_sources(  # noqa: PLR0912, PLR0913, PLR0915 — one exclusion/redaction/split decision chain per source; splitting the chain would scatter the fail/ignore/redact contract
    sources: list[dict],
    *,
    project_name: str = "project",
    ignore_patterns: list[str] | tuple[str, ...] | None = None,
    include_patterns: list[str] | tuple[str, ...] | None = None,
    fail_on_secrets: bool = False,
    max_tokens_per_part: int | None = None,
    generated_at: str = "",
) -> dict:
    """Pack ``sources`` — each ``{kind, title?, filename?, notebook?, url?,
    content?}`` — into a bundle dict::

        {
            project_name,
            token_method,
            files,  # per-file summaries, each with inclusion="included"
            excluded,  # every left-out file, named with a reason
            total_tokens,
            file_count,
            redacted_count,
            part_count,
            max_tokens_per_part,
            parts,  # [{part, part_count, file_count, total_tokens,
            #   files, tree, text_markdown, text_xml}]
            tree,
            text_markdown,  # whole-pack render when part_count == 1, else None
            text_xml,  # whole-pack render when part_count == 1, else None
        }

    ``files`` entries carry ``path``, ``kind``, ``tokens``, ``redacted``,
    ``redacted_patterns``, ``truncated`` and ``inclusion`` (no content —
    the rendered texts carry that). ``excluded`` entries carry ``path``,
    ``reason`` and ``inclusion="excluded"`` and are ALWAYS named, never
    silent.

    ``include_patterns`` (P3-50 D-P50-6): when non-empty, only files
    matching at least one include glob are packed — a glob may target a
    single file, which is the per-file inclusion control. The rest are
    excluded with reason "not matching include patterns".

    ``fail_on_secrets`` (P3-50 D-P50-2): when True, a selected file whose
    filename looks like a credential store, or whose content matches a
    block-severity credential pattern (incl. a whole PEM private-key
    block), FAILS the whole pack — ``PackSecretsError`` names every
    offending file and nothing is rendered. "Redact"-severity findings
    (e.g. an e-mail address) still redact in place. When False (the
    default, P3-1 behaviour) credential files are excluded-and-named and
    block matches are redacted in place.

    ``max_tokens_per_part`` (P3-50 D-P50-3): when set and the pack total
    exceeds it, files split greedily into parts of at most that many
    tokens; a single over-cap file forms its own part. ``None`` means no
    splitting (one part, the P3-1 shape).
    """
    raw_paths = [
        virtual_path(
            s.get("kind", "files"),
            title=s.get("title", "") or "",
            filename=s.get("filename", "") or "",
            notebook=s.get("notebook", "") or "",
            url=s.get("url", "") or "",
        )
        for s in sources
    ]
    paths = _dedupe_paths(raw_paths)
    # P3-50 D-P50-6: a root .gitignore linked to the project is pack
    # config, not pack content — its lines become ignore patterns.
    gitignore_patterns: list[str] = []
    for source, path in zip(sources, paths, strict=True):
        if path == "files/.gitignore" and isinstance(source.get("content"), str):
            gitignore_patterns = parse_gitignore_text(source["content"])
            break
    matcher = IgnoreMatcher(
        list(DEFAULT_IGNORE_PATTERNS) + list(ignore_patterns or ()) + gitignore_patterns
    )
    include_matcher = IgnoreMatcher(list(include_patterns)) if include_patterns else None
    files: list[dict] = []
    excluded: list[dict] = []
    offenders: list[dict] = []
    token_method = "cl100k_base"

    for source, path in zip(sources, paths, strict=True):
        kind = source.get("kind", "files")
        content = source.get("content")
        if content is None:
            excluded.append({"path": path, "reason": "no extractable text"})
            continue
        if path == "files/.gitignore":
            excluded.append({"path": path, "reason": "pack configuration (.gitignore)"})
            continue
        if include_matcher is not None and not _matches_rules(include_matcher, path):
            excluded.append({"path": path, "reason": "not matching include patterns"})
            continue
        if _matches_rules(matcher, path):
            excluded.append({"path": path, "reason": "ignored by ignore rules"})
            continue
        if not content.strip():
            excluded.append({"path": path, "reason": "empty content"})
            continue
        if secret_filename(path) or secret_filename(source.get("filename", "") or ""):
            if fail_on_secrets:
                offenders.append(
                    {
                        "path": path,
                        "reason": "credential filename",
                        "patterns": ["credential_filename"],
                    }
                )
            else:
                excluded.append({"path": path, "reason": "credential filename"})
            continue
        # Whole PEM blocks go first: the defense scan masks only the
        # BEGIN marker, which would leave the key body in the pack.
        content, pem_redacted = _redact_pem_blocks(content)
        scan = scan_text(content)
        block_patterns = [f["pattern"] for f in scan["findings"] if f.get("severity") == "block"]
        if pem_redacted and "private_key" not in block_patterns:
            block_patterns.insert(0, "private_key")
        if fail_on_secrets and (pem_redacted or block_patterns):
            offenders.append(
                {
                    "path": path,
                    "reason": "matches known credential format",
                    "patterns": block_patterns,
                }
            )
            continue
        redacted = False
        findings: list[str] = []
        if pem_redacted:
            findings.append("private_key")
            redacted = True
        if scan["findings"]:
            findings += [f["pattern"] for f in scan["findings"]]
            content = scan["redacted_text"]
            redacted = True
        truncated = False
        if len(content) > MAX_FILE_CHARS:
            content = content[:MAX_FILE_CHARS]
            truncated = True
        tokens, method = count_pack_tokens(content)
        if method == "estimate":
            token_method = "estimate"
        files.append(
            {
                "path": path,
                "kind": kind,
                "tokens": tokens,
                "redacted": redacted,
                "redacted_patterns": findings,
                "truncated": truncated,
                "inclusion": "included",
                "content": content,
            }
        )

    if offenders:
        # Strict mode fails the WHOLE pack: nothing is rendered, the
        # caller reports the named list (D-P50-2).
        raise PackSecretsError(offenders)

    total = sum(f["tokens"] for f in files)
    tree = _render_tree([f["path"] for f in files])
    header = {
        "project_name": project_name,
        "token_method": token_method,
        "total_tokens": total,
        "file_count": len(files),
        "excluded_count": len(excluded),
        "redacted_count": sum(1 for f in files if f["redacted"]),
        "generated_at": generated_at,
    }
    file_summaries = [
        {
            k: f[k]
            for k in (
                "path",
                "kind",
                "tokens",
                "redacted",
                "redacted_patterns",
                "truncated",
                "inclusion",
            )
        }
        for f in files
    ]
    excluded_named = [{**e, "inclusion": "excluded"} for e in excluded]
    part_groups = _split_into_parts(files, max_tokens_per_part)
    part_count = len(part_groups)
    parts: list[dict] = []
    for index, group in enumerate(part_groups, start=1):
        part_header = {
            **header,
            "file_count": len(group),
            "total_tokens": sum(f["tokens"] for f in group),
            "part": index,
            "part_count": part_count,
        }
        part_tree = _render_tree([f["path"] for f in group])
        parts.append(
            {
                "part": index,
                "part_count": part_count,
                "file_count": len(group),
                "total_tokens": part_header["total_tokens"],
                "files": [
                    {
                        k: f[k]
                        for k in (
                            "path",
                            "kind",
                            "tokens",
                            "redacted",
                            "redacted_patterns",
                            "truncated",
                            "inclusion",
                        )
                    }
                    for f in group
                ],
                "tree": part_tree,
                "text_markdown": _render_markdown(part_header, part_tree, group, excluded),
                "text_xml": _render_xml(part_header, part_tree, group, excluded),
            }
        )
    return {
        **header,
        "part_count": part_count,
        "max_tokens_per_part": max_tokens_per_part,
        "files": file_summaries,
        "excluded": excluded_named,
        "tree": tree,
        "parts": parts,
        # Single-part packs keep the P3-1 shape (whole-pack texts at the
        # top level); multi-part packs force callers to use parts[] so a
        # truncated-looking single file is never mistaken for the pack.
        "text_markdown": parts[0]["text_markdown"] if part_count == 1 else None,
        "text_xml": parts[0]["text_xml"] if part_count == 1 else None,
    }


def _split_into_parts(files: list[dict], max_tokens_per_part: int | None) -> list[list[dict]]:
    """Greedy in-order bin-packing by token count. No cap (or a total
    under the cap) is one part; a single over-cap file forms its own
    part rather than being split or silently truncated."""
    if not max_tokens_per_part or max_tokens_per_part <= 0:
        return [files]
    if sum(f["tokens"] for f in files) <= max_tokens_per_part:
        return [files]
    parts: list[list[dict]] = []
    current: list[dict] = []
    current_tokens = 0
    for item in files:
        if current and current_tokens + item["tokens"] > max_tokens_per_part:
            parts.append(current)
            current = []
            current_tokens = 0
        current.append(item)
        current_tokens += item["tokens"]
    if current:
        parts.append(current)
    return parts or [files]


def _render_tree(paths: list[str]) -> str:
    """Indented ``dir/`` + ``file`` tree, sorted, directories first."""
    tree: dict = {}
    for path in paths:
        node = tree
        for part in path.split("/"):
            node = node.setdefault(part, {})
    lines: list[str] = []

    def _walk(node: dict, prefix: str) -> None:
        for name in sorted(node, key=lambda n: (not node[n], n)):
            child = node[name]
            lines.append(f"{prefix}{name}/" if child else f"{prefix}{name}")
            _walk(child, prefix + "  ")

    _walk(tree, "")
    return "\n".join(lines)


def _render_markdown(header: dict, tree: str, files: list[dict], excluded: list[dict]) -> str:
    method_note = (
        "exact cl100k_base tokenizer counts"
        if header["token_method"] == "cl100k_base"
        else "chars/4 ESTIMATES, not tokenizer counts"
    )
    part_note = (
        f" (Part {header['part']} of {header['part_count']})"
        if header.get("part_count", 1) > 1
        else ""
    )
    parts = [
        f"# Pack project — {header['project_name']}{part_note}",
        "",
        f"Generated: {header['generated_at'] or 'unknown'} · "
        f"Files: {header['file_count']} · Total tokens: {header['total_tokens']} "
        f"({method_note}) · Excluded: {header['excluded_count']} · "
        f"Redacted: {header['redacted_count']}",
        "",
        "## File tree",
        "",
        tree or "(no files packed)",
        "",
    ]
    if excluded:
        parts += ["## Excluded files", ""]
        parts += [f"- `{e['path']}` — {e['reason']}" for e in excluded]
        parts.append("")
    parts += ["## Files", ""]
    for item in files:
        flags = []
        if item["redacted"]:
            flags.append("secrets redacted: " + ", ".join(item["redacted_patterns"]))
        if item["truncated"]:
            flags.append(f"truncated to {MAX_FILE_CHARS} characters")
        flag_text = f" ({'; '.join(flags)})" if flags else ""
        parts.append(f"--- FILE: {item['path']} ({item['tokens']} tokens){flag_text} ---")
        parts.append(item["content"])
        parts.append("")
    return "\n".join(parts)


def _render_xml(header: dict, tree: str, files: list[dict], excluded: list[dict]) -> str:
    method = header["token_method"]
    part_attrs = (
        f' part="{header["part"]}" part_count="{header["part_count"]}"'
        if header.get("part_count", 1) > 1
        else ""
    )
    parts = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<sangam-pack project="{escape(header["project_name"])}" '
        f'generated="{escape(header["generated_at"] or "")}" '
        f'files="{header["file_count"]}" total_tokens="{header["total_tokens"]}" '
        f'token_method="{method}"{part_attrs}>',
        "<file_tree>",
        escape(tree),
        "</file_tree>",
    ]
    if excluded:
        parts.append("<excluded_files>")
        for entry in excluded:
            parts.append(
                f'<excluded path="{escape(entry["path"])}" reason="{escape(entry["reason"])}" />'
            )
        parts.append("</excluded_files>")
    for item in files:
        attrs = (
            f'path="{escape(item["path"])}" tokens="{item["tokens"]}" '
            f'redacted="{str(item["redacted"]).lower()}"'
        )
        if item["redacted"]:
            attrs += f' redacted_patterns="{escape(", ".join(item["redacted_patterns"]))}"'
        if item["truncated"]:
            attrs += ' truncated="true"'
        parts.append(f"<file {attrs}>{escape(item['content'])}</file>")
    parts.append("</sangam-pack>")
    return "\n".join(parts) + "\n"


def pack_summary(bundle: dict) -> dict:
    """Preview payload: everything except the rendered texts and content.
    Per-file inclusion levels ride along (``included`` on files,
    ``excluded`` on excluded entries), plus the explicit part list so a
    large pack never downloads as a surprise single file."""
    return {
        "project_name": bundle["project_name"],
        "token_method": bundle["token_method"],
        "total_tokens": bundle["total_tokens"],
        "file_count": bundle["file_count"],
        "excluded_count": bundle["excluded_count"],
        "redacted_count": bundle["redacted_count"],
        "generated_at": bundle["generated_at"],
        "part_count": bundle["part_count"],
        "max_tokens_per_part": bundle["max_tokens_per_part"],
        "parts": [
            {
                "part": part["part"],
                "part_count": part["part_count"],
                "file_count": part["file_count"],
                "total_tokens": part["total_tokens"],
                "files": part["files"],
                "tree": part["tree"],
            }
            for part in bundle["parts"]
        ],
        "files": bundle["files"],
        "excluded": bundle["excluded"],
        "tree": bundle["tree"],
    }
