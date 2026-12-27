"""Code-agent depth shapes (P8-CODE-2, C11 remainder).

Honestly-buildable local pieces, defensive only:
- accept-edits + auto-classifier permission modes (conservative rules;
  blacklist/stored-deny/shell-guard always win in the loop, this module
  only ever *downgrades an ask to allow* for narrow safe shapes).
- Browser pane sessions: owner-scoped, isolated throwaway profile per
  session, recorded actions, follow-ups keep the session, stoppable,
  parallel spaces capped. No daily-profile/own-login reuse, no raw CDP.
- Batch/headless run planning + bounded-parallel execution helper.
- Code-graph depth without tree-sitter: subsystem summaries, docs<->symbol
  links, structure-only pack, architecture report, instruction mining.
- Deploy/PR preview helpers as argv shapes (gh), dry-run plans only.
- SSH machine registry: key path only, passwords refused outright.
- Repo explainer/map pinned to git HEAD, MCP catalogue offline snapshot,
  environment specs, tmux pane argv shapes, CI gate plan, idea
  assessment, template overrides, session diagnosis, e2e locator test
  generation, crawl plan validation, mock-from-recordings, issue
  decomposition. Cloud/team/catalogue-breadth items stay closed with
  recorded reasons in the batch evidence, not faked here.
"""
from __future__ import annotations

import html
import re
import shlex
import subprocess
import threading
import time
import uuid
from collections import Counter
from pathlib import Path
from urllib.parse import urlparse
from .python_child import no_window_kwargs

PERMISSION_MODES = ("ask", "plan", "accept-edits", "auto", "bypass")
_READ_ONLY = {"list_files", "read_file", "web_search", "code_map",
              "git_status", "git_diff", "git_log"}
_EDIT_TOOLS = {"write_file", "edit_file"}
_PROTECTED = re.compile(
    r"(^|/)(\.env[^/]*|\.git(/|$)|.*\.(pem|key)|id_rsa[^/]*|"
    r"credentials[^/]*|.*secret[^/]*)$", re.I)
_SAFE_BASH = re.compile(
    r"^(ls|pwd|cat|head|tail|wc|grep|rg|find|echo|which|python3? --version|"
    r"node --version|git (status|diff|log|branch|show))\b[^;&|><`$\\]*$")
_TEST_BASH = re.compile(
    r"^(python3? -m pytest|pytest|npm test|npm run test|make test|"
    r"cargo test|go test)\b[^;&|><`$\\]*$")


class CodeDepthError(ValueError):
    pass

# FIX17-BACKEND: shape guards for the free-form depth payloads.
# Wrong shapes crashed as bare 500s (int("bogus") in the route,
# iterating an int task list) or silently mangled input (a task
# string split into one-letter tasks, port 22.9 truncated to 22).
_FIELD_WORDS = {
    "url": "The web address", "label": "The name",
    "mode": "The permission choice", "tool": "The tool choice",
    "name": "The machine name", "host": "The machine address",
    "user": "The sign-in name",
    "key_path": "The key file place",
    "permission_mode": "The permission choice",
    "task": "The task", "port": "The port number",
    "max_parallel": "How many tasks run at once",
}


def _need_text(value, field: str, default: str = "") -> str:
    if value is None:
        return default
    if not isinstance(value, str):
        raise CodeDepthError(
            f"{_FIELD_WORDS.get(field, 'That choice')} must be "
            "written in words.")
    return value


def _need_whole(value, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise CodeDepthError(
            f"{_FIELD_WORDS.get(field, 'That number')} must be "
            "a whole number.")
    return value


def _plain_permission(mode: str) -> str:
    return {"ask first": "ask", "plan only": "plan",
            "accept edits": "accept-edits",
            "automatic": "auto",
            "no asking": "bypass"}.get(mode, mode)


def classify_approval(mode: str, tool: str, args: dict | None,
                      workspace_root=None) -> dict:
    """Conservative auto-approval classifier. Returns allow|ask + reason.

    Never returns deny (policy/blacklist owns denial) and never allows
    shell metacharacters, network/install/delete commands, protected
    paths, paths escaping the workspace (``..``/absolute), commits, or
    arbitrary code execution.

    RZ-E (judge A2): accept-edits/auto must never downgrade a
    never-Always floor ask. A Windows-drive/UNC/backslash-absolute
    grant write, a spelling/wrapper variant, a relative path
    escaping through a symlinked folder, and a shell delete
    (``find . -delete`` matched the safe list) all ask — judged
    by the effect kernel, the same judgement the policy gate uses.
    """
    if args is None:
        args = {}
    if not isinstance(args, dict):
        # A safety classifier fails closed: unusable args can
        # never auto-allow, whatever the mode/tool.
        return {"decision": "ask",
                "reason": "tool arguments were not an object"}
    mode = _plain_permission(
        _need_text(mode, "mode", "ask").strip().lower() or "ask")
    tool = _need_text(tool, "tool")
    if mode not in PERMISSION_MODES:
        raise CodeDepthError(
            "Choose how much the agent may do without asking: "
            "ask first, plan only, accept edits, automatic or "
            "no asking.")
    if tool in _READ_ONLY:
        return {"decision": "allow", "reason": "read-only tool"}
    if mode in ("accept-edits", "auto") and tool in _EDIT_TOOLS:
        from .effect_kernel import classify_tool_effect, extract_tool_arg

        if classify_tool_effect(tool, args, workspace_root) is not None:
            return {"decision": "ask",
                    "reason": "shared-folder write always asks"}
        path = extract_tool_arg(args, "path")
        path = path if isinstance(path, str) else ""
        if not path or path.startswith(("/", "~", "\\")) \
                or re.match(r"^[A-Za-z]:", path) \
                or ".." in Path(path.replace("\\", "/")).parts:
            return {"decision": "ask", "reason": "edit path outside workspace shape"}
        if _PROTECTED.search(path.replace("\\", "/")):
            return {"decision": "ask", "reason": "protected path always asks"}
        return {"decision": "allow",
                "reason": f"{mode}: workspace edit auto-approved"}
    if mode == "auto" and tool == "run_bash":
        from .effect_kernel import classify_tool_effect, extract_tool_arg

        if classify_tool_effect(tool, args, workspace_root) is not None:
            return {"decision": "ask",
                    "reason": "auto: delete/publish/send always asks"}
        cmd_value = extract_tool_arg(args, "command")
        cmd = (cmd_value if isinstance(cmd_value, str) else "").strip()
        if _SAFE_BASH.match(cmd):
            return {"decision": "allow", "reason": "auto: read-only command"}
        if _TEST_BASH.match(cmd):
            return {"decision": "allow", "reason": "auto: test command"}
        return {"decision": "ask", "reason": "auto: command not on safe list"}
    return {"decision": "ask", "reason": f"{mode}: approval required"}


# ---------------------------------------------------------------- browser pane
_MAX_PANES_PER_OWNER = 4
# FIX8-REL: stopped panes were kept forever (create/stop loop =
# unbounded growth, and pane_list re-shipped every one). Keep the
# newest stopped panes for inspection, evict older stopped ones;
# open panes are never evicted. Actions per pane are capped too.
_MAX_PANES_TOTAL = 64
_MAX_PANE_ACTIONS = 200
_panes: dict[str, dict] = {}
_panes_lock = threading.Lock()
_PANE_ACTIONS = {"navigate", "click", "type", "extract", "screenshot",
                 "follow_up", "design_pick"}


def _check_pane_url(url: str) -> str:
    url = _need_text(url, "url")
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise CodeDepthError(
            "Write a full web address, starting with http:// "
            "or https://.")
    if parsed.username or parsed.password:
        raise CodeDepthError(
            "That web address has a sign-in name or password "
            "inside it, so Sangam will not open it. Remove "
            "them and try again.")
    return url


def pane_create(owner: str, url: str, label: str = "") -> dict:
    label = _need_text(label, "label")
    _check_pane_url(url)
    with _panes_lock:
        mine = [p for p in _panes.values()
                if p["owner"] == owner and p["state"] == "open"]
        if len(mine) >= _MAX_PANES_PER_OWNER:
            raise CodeDepthError(
                f"At most {_MAX_PANES_PER_OWNER} browser spaces "
                "can be open at once. Stop one first.")
        pane = {"id": uuid.uuid4().hex[:12], "owner": owner,
                "label": (label or "Browser")[:80], "url": url,
                "state": "open", "created_at": time.time(),
                # Isolated throwaway profile; never the daily profile.
                "profile": f"throwaway-{uuid.uuid4().hex[:8]}",
                "actions": [{"action": "navigate", "url": url}],
                "downloads": [], "uploads": []}
        _panes[pane["id"]] = pane
        while len(_panes) > _MAX_PANES_TOTAL:
            stopped = next((pid for pid, p in _panes.items()
                            if p["state"] != "open"), None)
            if stopped is None:
                break
            del _panes[stopped]
        return _pane_out(pane)


def _pane_out(pane: dict) -> dict:
    return {k: v for k, v in pane.items() if k != "owner"}


def _own_pane(owner: str, pane_id: str) -> dict:
    pane = _panes.get(pane_id)
    if pane is None or pane["owner"] != owner:
        raise CodeDepthError(
            "That browser space could not be found. It may "
            "have been stopped.")
    return pane


def pane_act(owner: str, pane_id: str, action: str,
             detail: dict | None = None) -> dict:
    detail = detail or {}
    action = {"follow-up": "follow_up",
              "design pick": "design_pick"}.get(action, action)
    if action not in _PANE_ACTIONS:
        raise CodeDepthError(
            "Choose what to do in the browser space: go to a "
            "page, click, type, take out text, take a picture, "
            "follow up, or pick a design part.")
    with _panes_lock:
        pane = _own_pane(owner, pane_id)
        if pane["state"] != "open":
            raise CodeDepthError(
                "That browser space is stopped. Open a new "
                "one first.")
        record = {"action": action}
        if action == "navigate":
            record["url"] = _check_pane_url(str(detail.get("url") or ""))
            pane["url"] = record["url"]
        elif action == "type":
            # Record the field, never the typed value.
            record["selector"] = str(detail.get("selector") or "")[:200]
            record["value"] = "<redacted>"
        elif action == "design_pick":
            record.update({k: str(detail.get(k) or "")[:2000]
                           for k in ("selector", "html", "styles")})
        elif action == "follow_up":
            record["task"] = str(detail.get("task") or "")[:2000]
        else:
            record["selector"] = str(detail.get("selector") or "")[:200]
        pane["actions"].append(record)
        del pane["actions"][:-_MAX_PANE_ACTIONS]
        return _pane_out(pane)


def pane_file(owner: str, pane_id: str, kind: str, filename: str,
              existing: list[str] | None = None) -> dict:
    """Upload/download bookkeeping with no-overwrite naming."""
    if kind not in ("download", "upload"):
        raise CodeDepthError(
            "Choose download or upload for that file.")
    name = Path(filename or "").name
    if not name:
        raise CodeDepthError("Give the file a name first.")
    taken = set(existing or [])
    candidate, n = name, 1
    while candidate in taken:
        stem, dot, ext = name.rpartition(".")
        candidate = f"{stem} ({n}).{ext}" if dot else f"{name} ({n})"
        n += 1
    with _panes_lock:
        pane = _own_pane(owner, pane_id)
        pane[f"{kind}s"].append(candidate)
        return {"filename": candidate, "renamed": candidate != name}


def pane_stop(owner: str, pane_id: str) -> dict:
    with _panes_lock:
        pane = _own_pane(owner, pane_id)
        pane["state"] = "stopped"
        return _pane_out(pane)


def pane_list(owner: str) -> list[dict]:
    with _panes_lock:
        return [_pane_out(p) for p in _panes.values() if p["owner"] == owner]


def pane_snapshot(page_html: str) -> dict:
    """Deterministic snapshot summary incl. nested-frame accounting."""
    text = page_html or ""
    title = re.search(r"<title[^>]*>(.*?)</title>", text, re.I | re.S)
    return {
        "title": html.unescape(title.group(1).strip())[:200] if title else "",
        "links": len(re.findall(r"<a[\s>]", text, re.I)),
        "forms": len(re.findall(r"<form[\s>]", text, re.I)),
        "inputs": len(re.findall(r"<input[\s>]", text, re.I)),
        "iframes": len(re.findall(r"<iframe[\s>]", text, re.I)),
        "buttons": len(re.findall(r"<button[\s>]", text, re.I)),
    }


# ---------------------------------------------------------------- batch/headless
def plan_batch(tasks: list[str], max_parallel: int = 4) -> dict:
    if not isinstance(tasks, list) or not all(
            isinstance(t, str) for t in tasks):
        raise CodeDepthError(
            "Write the tasks as a list, one task per item.")
    max_parallel = _need_whole(max_parallel, "max_parallel")
    clean = [t.strip() for t in tasks if t.strip()]
    if not clean:
        raise CodeDepthError("Write at least one task first.")
    if len(clean) > 30:
        raise CodeDepthError(
            "That is more than 30 tasks. Split them into "
            "smaller groups.")
    parallel = max(1, min(max_parallel, 8))
    return {"tasks": clean, "count": len(clean), "max_parallel": parallel,
            "headless": True,
            "note": "Each task runs isolated; results collected, none auto-merged."}


async def run_batch(tasks: list[str], runner, max_parallel: int = 4) -> dict:
    """Bounded-parallel execution; one failure never sinks the batch."""
    import asyncio
    plan = plan_batch(tasks, max_parallel)
    sem = asyncio.Semaphore(plan["max_parallel"])

    async def one(task: str) -> dict:
        async with sem:
            try:
                return {"task": task, "ok": True, "result": await runner(task)}
            except Exception as exc:  # noqa: BLE001 — per-task isolation
                return {"task": task, "ok": False, "error": str(exc)[:500]}

    results = await asyncio.gather(*(one(t) for t in plan["tasks"]))
    return {**plan, "results": list(results),
            "passed": sum(1 for r in results if r["ok"])}


def headless_argv(task: str, permission_mode: str = "ask") -> list[str]:
    permission_mode = _plain_permission(_need_text(
        permission_mode, "permission_mode", "ask").strip().lower()
        or "ask")
    task = _need_text(task, "task")
    if permission_mode not in PERMISSION_MODES:
        raise CodeDepthError(
            "Choose how much the agent may do without asking: "
            "ask first, plan only, accept edits, automatic or "
            "no asking.")
    if not task.strip():
        raise CodeDepthError("Write the task first.")
    return ["sangam", "run", "--headless", "--permission", permission_mode,
            "--", task.strip()]


# ---------------------------------------------------------------- code graph depth
def subsystem_summaries(graph: dict) -> list[dict]:
    symbols = graph.get("symbols") or []
    if isinstance(symbols, dict):
        symbols = list(symbols.values())
    by_dir: dict[str, list[dict]] = {}
    for sym in symbols:
        top = str(sym.get("file") or "").split("/")[0] or "(root)"
        by_dir.setdefault(top, []).append(sym)
    out = []
    for top, syms in sorted(by_dir.items()):
        kinds = Counter(s.get("kind") or "symbol" for s in syms)
        files = sorted({s.get("file") for s in syms if s.get("file")})
        out.append({"subsystem": top, "symbols": len(syms),
                    "files": len(files), "kinds": dict(kinds),
                    "summary": (f"{top}: {len(syms)} symbols in "
                                f"{len(files)} files "
                                f"({', '.join(f'{k} {v}' for k, v in kinds.most_common(3))}).")})
    return out


def structure_only_pack(graph: dict) -> str:
    """Signatures-only pack (tree-sitter-free compress shape)."""
    symbols = graph.get("symbols") or []
    if isinstance(symbols, dict):
        symbols = list(symbols.values())
    lines = []
    for sym in sorted(symbols, key=lambda s: (s.get("file") or "",
                                              s.get("line") or 0)):
        sig = sym.get("signature") or sym.get("qualname") or sym.get("name") or ""
        lines.append(f"{sym.get('file')}:{sym.get('line')} {sig}".strip())
    return "\n".join(lines)


def docs_symbol_links(root: Path, graph: dict, limit: int = 200) -> list[dict]:
    symbols = graph.get("symbols") or []
    if isinstance(symbols, dict):
        symbols = list(symbols.values())
    names = {str(s.get("name")) for s in symbols if s.get("name")}
    # FIX26-B: sorted(names) was rebuilt per doc and every name got
    # its own regex search over up to 200k chars — 100 docs x
    # thousands of symbols = millions of searches. Word-shaped
    # names (the symbol norm) resolve against the doc's word set in
    # one pass; only names with non-word characters keep the exact
    # regex. Output order (doc order, then sorted name) and the
    # limit cut are unchanged. The doc prefix is read bounded
    # instead of whole-file-then-slice.
    ordered = [name for name in sorted(names) if len(name) >= 3]
    word_names = {name for name in ordered
                  if re.fullmatch(r"\w+", name, re.UNICODE)}
    links = []
    for doc in sorted(Path(root).rglob("*.md"))[:100]:
        if any(part.startswith(".") for part in doc.parts):
            continue
        try:
            with doc.open(encoding="utf-8", errors="ignore") as handle:
                text = handle.read(200_000)
        except OSError:
            continue
        # Small name sets: substring gate (C memmem) + exact regex
        # beats tokenising the doc; large sets use the word set.
        words = (set(re.findall(r"\w+", text))
                 if len(ordered) > 64 else None)
        for name in ordered:
            if words is not None and name in word_names:
                hit = name in words
            else:
                hit = name in text and bool(
                    re.search(rf"\b{re.escape(name)}\b", text))
            if hit:
                links.append({"doc": str(doc.relative_to(root)),
                              "symbol": name})
                if len(links) >= limit:
                    return links
    return links


def architecture_report_html(graph: dict, title: str = "Architecture") -> str:
    rows = "".join(
        f"<tr><td>{html.escape(s['subsystem'])}</td><td>{s['symbols']}</td>"
        f"<td>{s['files']}</td><td>{html.escape(s['summary'])}</td></tr>"
        for s in subsystem_summaries(graph))
    return (f"<!doctype html><title>{html.escape(title)}</title>"
            f"<h1>{html.escape(title)}</h1><table>{rows}</table>")


def mine_repeated_instructions(texts: list[str], min_count: int = 2) -> list[dict]:
    counts: Counter = Counter()
    for text in texts:
        for line in (text or "").splitlines():
            line = line.strip(" -*#").strip()
            if 12 <= len(line) <= 200:
                counts[line] += 1
    return [{"instruction": line, "count": n}
            for line, n in counts.most_common(50) if n >= min_count]


# ---------------------------------------------------------------- deploy / PR helpers
_BRANCH = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,120}$")


def pr_preview_plan(branch: str, base: str = "main") -> dict:
    for name in (branch, base):
        if not _BRANCH.match(name or "") or ".." in name:
            raise CodeDepthError(
                "That branch name is not in the right form. "
                "Use letters, numbers, dots, dashes, "
                "underscores and slashes.")
    return {"branch": branch, "base": base, "dry_run": True,
            "steps": [
                {"step": "checks", "argv": ["gh", "pr", "checks", branch]},
                {"step": "view", "argv": ["gh", "pr", "view", branch,
                                          "--json", "url,state,title"]},
                {"step": "preview", "argv": ["gh", "pr", "view", branch,
                                             "--web"]}],
            "note": "Preview only — Sangam does not deploy or merge for you."}


def deploy_plan(environment: str, ref: str) -> dict:
    environment = {"test": "preview", "live": "production"}.get(
        environment, environment)
    if environment not in ("preview", "staging", "production"):
        raise CodeDepthError(
            "Choose where this goes: preview, staging or "
            "production.")
    if not _BRANCH.match(ref or "") or ".." in (ref or ""):
        raise CodeDepthError(
            "That version name is not in the right form. Use "
            "letters, numbers, dots, dashes, underscores and "
            "slashes.")
    return {"environment": environment, "ref": ref, "dry_run": True,
            "requires_confirm": environment == "production",
            "argv": ["gh", "workflow", "run", "deploy.yml",
                     "-f", f"environment={environment}", "-f", f"ref={ref}"],
            "rollback": ["gh", "workflow", "run", "rollback.yml",
                         "-f", f"environment={environment}"],
            "health": ["gh", "run", "list", "--workflow", "deploy.yml",
                       "--limit", "5"]}


def health_summary(checks: list[dict]) -> dict:
    states = Counter(str(c.get("state") or "unknown") for c in checks)
    return {"total": len(checks), "states": dict(states),
            "healthy": bool(checks) and states.get("pass", 0) == len(checks)}


# ---------------------------------------------------------------- SSH registry
_MAX_MACHINES_TOTAL = 256
_machines: dict[str, dict] = {}
_machines_lock = threading.Lock()
_HOST = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,253}$")
_USER = re.compile(r"^[a-z_][a-z0-9_-]{0,31}$")


def machine_add(owner: str, name: str, host: str, user: str,
                port: int = 22, key_path: str = "", **extra) -> dict:
    if extra:
        # Passwords (or anything unexpected) are refused, never stored.
        raise CodeDepthError(
            "Some of those details cannot be saved here. "
            "Sangam stores no passwords — only where the key "
            "file is.")
    name = _need_text(name, "name")
    host = _need_text(host, "host")
    user = _need_text(user, "user")
    key_path = _need_text(key_path, "key_path")
    port = _need_whole(port, "port")
    if not _HOST.match(host) or not _USER.match(user):
        raise CodeDepthError(
            "Check the machine address and sign-in name, "
            "then try again.")
    if not (1 <= port <= 65535):
        raise CodeDepthError(
            "The port number must be between 1 and 65535.")
    if key_path and not key_path.startswith(("/", "~")):
        raise CodeDepthError(
            "Write the full place of the key file, starting "
            "with / or ~/.")
    machine = {"id": uuid.uuid4().hex[:12], "owner": owner,
               "name": (name or host)[:80], "host": host, "user": user,
               "port": port, "key_path": key_path}
    with _machines_lock:
        # Re-registering the same machine returns the existing
        # entry instead of growing the registry with duplicates.
        for existing in _machines.values():
            if (existing["owner"] == owner
                    and existing["host"] == host
                    and existing["user"] == user
                    and existing["port"] == port):
                return {k: v for k, v in existing.items()
                        if k != "owner"}
        if len(_machines) >= _MAX_MACHINES_TOTAL:
            raise CodeDepthError(
                f"At most {_MAX_MACHINES_TOTAL} machines can be "
                "saved in one session.")
        _machines[machine["id"]] = machine
    return {k: v for k, v in machine.items() if k != "owner"}


def machine_list(owner: str) -> list[dict]:
    with _machines_lock:
        return [{k: v for k, v in m.items() if k != "owner"}
                for m in _machines.values() if m["owner"] == owner]


def machine_ssh_argv(owner: str, machine_id: str,
                     remote_command: str = "") -> list[str]:
    with _machines_lock:
        machine = _machines.get(machine_id)
    if machine is None or machine["owner"] != owner:
        raise CodeDepthError(
            "That machine could not be found. It may have "
            "been removed.")
    argv = ["ssh", "-o", "BatchMode=yes", "-p", str(machine["port"])]
    if machine["key_path"]:
        argv += ["-i", machine["key_path"]]
    argv.append(f"{machine['user']}@{machine['host']}")
    if remote_command:
        argv += shlex.split(remote_command)
    return argv


# ---------------------------------------------------------------- misc shapes
MCP_CATALOGUE = [
    {"id": "filesystem", "label": "Filesystem", "kind": "local"},
    {"id": "git", "label": "Git", "kind": "local"},
    {"id": "github", "label": "GitHub", "kind": "remote"},
    {"id": "postgres", "label": "Postgres", "kind": "local"},
    {"id": "sqlite", "label": "SQLite", "kind": "local"},
    {"id": "fetch", "label": "Fetch", "kind": "local"},
    {"id": "memory", "label": "Memory", "kind": "local"},
    {"id": "puppeteer", "label": "Browser automation", "kind": "local"},
    {"id": "sentry", "label": "Sentry", "kind": "remote"},
    {"id": "slack", "label": "Slack", "kind": "remote"},
]


def mcp_catalogue_search(query: str = "") -> dict:
    q = (query or "").strip().lower()
    hits = [e for e in MCP_CATALOGUE
            if not q or q in e["id"] or q in e["label"].lower()]
    return {"entries": hits, "offline_snapshot": True,
            "note": "Curated offline snapshot; installing a server still "
                    "goes through the MCP Servers surface with review."}


def environment_spec(name: str, internet: str = "off",
                     secret_names: list[str] | None = None) -> dict:
    if internet not in ("off", "limited", "full"):
        raise CodeDepthError(
            "Choose how much internet access this gets: off, "
            "limited or full.")
    names = secret_names or []
    for n in names:
        if not re.match(r"^[A-Z][A-Z0-9_]{0,63}$", n or ""):
            raise CodeDepthError(
                "Write only the names of secrets, in capital "
                "letters like API_KEY — never their values.")
    return {"name": (name or "env")[:80], "internet": internet,
            "secret_names": names, "reusable": True,
            "note": "Names only — values stay in the vault, never in specs."}


def tmux_pane_argv(name: str, action: str, command: str = "") -> list[str]:
    if not re.match(r"^[A-Za-z0-9_-]{1,40}$", name or ""):
        raise CodeDepthError(
            "That name is not in the right form. Use letters, "
            "numbers, dashes and underscores.")
    if action == "start":
        return ["tmux", "new-session", "-d", "-s", name,
                *(shlex.split(command) if command else [])]
    if action == "attach":
        return ["tmux", "attach-session", "-t", name]
    if action == "kill":
        return ["tmux", "kill-session", "-t", name]
    raise CodeDepthError(
        "Choose start, attach or kill for that session.")


def ci_gate_plan() -> dict:
    return {"gates": [
        {"gate": "lint", "argv": ["python", "-m", "ruff", "check", "."]},
        {"gate": "tests", "argv": ["python", "-m", "pytest", "-q"]},
        {"gate": "licences", "argv": ["python", "-m", "pip-licenses"]},
        {"gate": "vulns", "argv": ["python", "-m", "pip_audit"]}],
        "note": "Local dev-CI shape; prod-mirror e2e and matrices stay "
                "with your CI provider."}


def idea_assessment(idea: str) -> dict:
    if not idea.strip():
        raise CodeDepthError("Write the idea first.")
    return {"idea": idea.strip()[:500],
            "stages": ["intake", "research", "define", "shape", "decide"],
            "decision_options": ["go", "clarify", "kill"],
            "artifact": {"problem": "", "users": "", "scope": "",
                         "risks": "", "decision": ""}}


def resolve_template(root: Path, name: str) -> dict:
    if not re.match(r"^[A-Za-z0-9._-]{1,80}$", name or ""):
        raise CodeDepthError(
            "That template name is not in the right form. Use "
            "letters, numbers, dots, dashes and underscores.")
    local = Path(root) / ".sangam" / "templates" / name
    if local.is_file():
        return {"name": name, "source": "project-override",
                "path": str(local)}
    return {"name": name, "source": "built-in", "path": ""}


def diagnose_session(checks: dict) -> dict:
    known = {"model_reachable", "workspace_writable", "git_clean",
             "approvals_pending", "last_error"}
    findings = []
    for key in sorted(set(checks) & known):
        if key == "last_error" and checks[key]:
            findings.append(f"Last error: {str(checks[key])[:200]}")
        elif checks[key] is False:
            findings.append(f"{key.replace('_', ' ')}: not ok")
    return {"healthy": not findings, "findings": findings,
            "advice": "Fix findings top-down; re-run diagnosis after each."}


def e2e_locator_test(url: str, steps: list[dict]) -> str:
    _check_pane_url(url)
    lines = ["from playwright.sync_api import expect, sync_playwright", "",
             "def test_flow(page):", f"    page.goto({url!r})"]
    for step in steps[:50]:
        action, name = step.get("action"), str(step.get("name") or "")
        if action == "click":
            lines.append(f"    page.get_by_role('button', name={name!r}).click()")
        elif action == "fill":
            lines.append(f"    page.get_by_label({name!r}).fill("
                         f"{str(step.get('value') or '')!r})")
        elif action == "expect_text":
            lines.append(f"    expect(page.get_by_text({name!r})).to_be_visible()")
        else:
            raise CodeDepthError(
                "Choose a step Sangam knows: click, fill or "
                "check text.")
    return "\n".join(lines) + "\n"


def crawl_plan(urls: list[str], use_cache: bool = True,
               hooks: list[str] | None = None) -> dict:
    allowed_hooks = {"wait_for_js", "scroll", "lazy_load"}
    bad = sorted(set(hooks or []) - allowed_hooks)
    if bad:
        raise CodeDepthError(
            "Choose only page-reading helpers Sangam knows: "
            "wait for the page, scroll, or load lazy parts.")
    for url in urls:
        _check_pane_url(url)
    return {"urls": urls[:100], "cache": bool(use_cache),
            "hooks": sorted(set(hooks or []))}


def mocks_from_recordings(exchanges: list[dict]) -> dict:
    mocks = []
    for ex in exchanges[:100]:
        method = str(ex.get("method") or "GET").upper()
        if method not in ("GET", "POST", "PUT", "PATCH", "DELETE"):
            raise CodeDepthError(
                "That request kind is not supported. Choose "
                "GET, POST, PUT, PATCH or DELETE.")
        mocks.append({"method": method, "path": str(ex.get("path") or "/"),
                      "status": int(ex.get("status") or 200),
                      "response": ex.get("response")})
    return {"mocks": mocks, "count": len(mocks),
            "note": "Replay shape only — no traffic capture (no eBPF)."}


def decompose_issue(body: str) -> dict:
    tasks = [m.group(1).strip() for m in
             re.finditer(r"^\s*[-*] \[[ xX]\]\s+(.+)$", body or "", re.M)]
    if not tasks:
        tasks = [ln.strip(" -*") for ln in (body or "").splitlines()
                 if ln.strip()][:20]
    return {"tasks": tasks[:50], "count": min(len(tasks), 50)}


def repo_explainer(root: Path) -> dict:
    root = Path(root)
    head = ""
    try:
        proc = subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"],
                              capture_output=True, text=True, timeout=10, **no_window_kwargs())
        head = proc.stdout.strip() if proc.returncode == 0 else ""
    except OSError:
        head = ""
    readme = ""
    for candidate in ("README.md", "readme.md"):
        path = root / candidate
        if path.is_file():
            readme = path.read_text(encoding="utf-8",
                                    errors="ignore")[:4000]
            break
    first = next((ln.strip("# ").strip() for ln in readme.splitlines()
                  if ln.strip()), "")
    top = sorted(p.name for p in root.iterdir()
                 if not p.name.startswith("."))[:30] if root.is_dir() else []
    return {"conclusion": first or f"{root.name}: see panels below.",
            "commit": head, "pinned": bool(head),
            "panels": [{"question": "What is here?", "answer": ", ".join(top)},
                       {"question": "Where do I start?",
                        "answer": "README first, then the code map."}],
            "styles": ["plain", "detailed"],
            "export": ["html", "pdf-via-print"]}
