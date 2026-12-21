"""review_tools.py — Phase F P3-75 review/dependency/reader mechanisms.

Deterministic cores adapted from the awesome-llm-apps collection (#37,
Apache-2.0; see THIRD_PARTY_NOTICES.md A107). No upstream code copied, no
names/branding. Everything here is pure/stdlib and testable offline; model
calls, where a candidate needs one, go through the existing extract_llm
seam in the routes layer, never from this module.

Contents by candidate: A3 rag_diagnosis, A4 panel rebuttal core, A5 release
brief, A6 hash-chained audit, A7 skill-improvement proposal scoring,
A8 scope-creep diff check, A9 commit history, A10 dependency manifest +
upgrade verdict, A11 stalled-project audit, A12 reader-pass segmentation,
A13 compact tabular encoding, A14 tool-output compaction, A15 dashboard
spec validation/rendering. A1/A2 live in rag.py + chat_stream_routes.
"""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
from collections import Counter
from pathlib import Path
from typing import Any
from .python_child import no_window_kwargs


# FIX17-BACKEND: shape guards. These cores are fed from AnyIn route
# bodies and model/tool arguments, so wrong shapes (a dict where a
# list belongs, "bogus" where a count belongs) are ordinary client
# input. They used to crash with AttributeError/TypeError/
# ValueError-from-int() deep inside and surface as a bare 500;
# now they refuse plainly with ValueError, which the routes map
# to 422 (the devqa _need_* contract).
def _need_str(value: Any, field: str) -> str:
    if value is None:
        return ""
    if not isinstance(value, str):
        raise ValueError(f"{field} must be text")
    return value


def _need_dicts(value: Any, field: str) -> list[dict]:
    if value is None:
        return []
    if not isinstance(value, list) or not all(
            isinstance(row, dict) for row in value):
        raise ValueError(f"{field} must be a list of objects")
    return value


def _need_int(value: Any, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{field} must be a whole number")
    return value


def _need_count(value: Any, field: str) -> int:
    """A count field inside a supplied record: absent means 0, a
    whole number (or its plain spelling) is taken, anything else
    is refused instead of crashing int()."""
    if value is None or value == "":
        return 0
    if isinstance(value, bool):
        raise ValueError(f"{field} must be a whole number")
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, str):
        try:
            return int(value.strip())
        except ValueError:
            pass
    raise ValueError(f"{field} must be a whole number")


def _need_score(value: Any, field: str) -> float:
    if value is None or value == "":
        return 0.0
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        raise ValueError(f"{field} must be a number")
    try:
        score = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"{field} must be a number") from None
    if score != score or score in (float("inf"), float("-inf")):
        raise ValueError(f"{field} must be a finite number")
    return score


# ---------------------------------------------------------------- A3 RAG dx

def rag_diagnosis(*, query: str, chunks: list[dict], answer: str = "",  # noqa: PLR0911 — one return per failure stage, readable
                  expected_source: str = "") -> dict[str, Any]:
    """Classify a RAG failure from evidence, not vibes.

    Stages: retrieval (nothing / wrong source retrieved), ranking (right
    source present but buried), chunking (fact split across chunks),
    generation (evidence present, answer ignores/contradicts it),
    staleness (chunk text predates expected marker), ok.
    """
    from .hybrid_retrieval import query_term_coverage  # noqa: PLC0415 — lazy: keeps module light / avoids cycle

    query = _need_str(query, "query")
    answer = _need_str(answer, "answer")
    expected_source = _need_str(expected_source, "expected_source")
    chunks = _need_dicts(chunks, "chunks")
    findings: list[dict[str, Any]] = []
    if not chunks:
        return {"stage": "retrieval", "confidence": "high",
                "findings": [{"signal": "no_chunks",
                              "detail": "Retrieval returned nothing for the query.",
                              "fix": "Check indexing/coverage for this source; widen top_k or fix the query rewrite."}],
                "evidence": {"chunk_count": 0}}
    scores = [_need_score(c.get("score"), "chunks[].score") for c in chunks]
    texts = [str(c.get("text") or "") for c in chunks]
    coverages = [query_term_coverage(query, t) for t in texts]
    sources = [str(c.get("filename") or c.get("source") or "") for c in chunks]
    evidence = {"chunk_count": len(chunks), "top_score": max(scores),
                "best_coverage": round(max(coverages), 3),
                "sources": sorted(set(sources))}
    if expected_source and expected_source not in sources:
        findings.append({"signal": "expected_source_absent",
                         "detail": f"Expected source {expected_source!r} not in retrieved set {sorted(set(sources))}.",
                         "fix": "Retrieval/indexing problem: verify the source is indexed and visible to this user."})
        return {"stage": "retrieval", "confidence": "high",
                "findings": findings, "evidence": evidence}
    if max(coverages) <= 0.5:
        findings.append({"signal": "low_term_coverage",
                         "detail": f"Best chunk covers {max(coverages):.0%} of query terms.",
                         "fix": "Query/document vocabulary mismatch: add synonyms, hybrid keyword weight, or query expansion."})
        return {"stage": "retrieval", "confidence": "medium",
                "findings": findings, "evidence": evidence}
    best_idx = coverages.index(max(coverages))
    if best_idx >= 3:
        findings.append({"signal": "best_chunk_buried",
                         "detail": f"Highest-coverage chunk ranks #{best_idx + 1} of {len(chunks)}.",
                         "fix": "Ranking problem: rerank by coverage/cross-encoder or raise the keyword fusion weight."})
        return {"stage": "ranking", "confidence": "medium",
                "findings": findings, "evidence": evidence}
    joined = "\n".join(texts)
    if answer:
        ans_cov = query_term_coverage(answer, joined)
        evidence["answer_grounding"] = round(ans_cov, 3)
        # Numbers in the answer that appear in no chunk = generation drift.
        ans_nums = set(re.findall(r"\d+(?:\.\d+)?", answer))
        chunk_nums = set(re.findall(r"\d+(?:\.\d+)?", joined))
        invented = sorted(ans_nums - chunk_nums)
        if invented:
            findings.append({"signal": "invented_numbers",
                             "detail": f"Answer numbers absent from evidence: {invented[:8]}.",
                             "fix": "Generation grounding: require exact-quote citations or refuse when evidence is weak."})
            return {"stage": "generation", "confidence": "high",
                    "findings": findings, "evidence": evidence}
    # Chunk-boundary: query terms spread thin, no single chunk covers most.
    if max(coverages) < 0.9 and query_term_coverage(query, joined) > max(coverages):
        findings.append({"signal": "terms_split_across_chunks",
                         "detail": "Query terms only come together across chunks, never in one.",
                         "fix": "Chunking problem: larger chunks or overlap so one chunk holds the whole fact."})
        return {"stage": "chunking", "confidence": "medium",
                "findings": findings, "evidence": evidence}
    return {"stage": "ok", "confidence": "medium",
            "findings": [{"signal": "no_failure_signal",
                          "detail": "Evidence covers the query and the answer introduces no unsupported numbers.",
                          "fix": "No structural fix indicated; check the question itself."}],
            "evidence": evidence}


# ------------------------------------------------------------- A4 panel core

_POSITIONS = ("UPHOLD", "REJECT", "CONCEDE", "MISSED")
_POS_RE = re.compile(r"^\s*(UPHOLD|REJECT|CONCEDE|MISSED)\s*[:\-]?\s*([A-Z])(\d+)\b(.*)$",
                     re.MULTILINE)


def anonymize_reviews(reviews: list[dict], *, seed: int = 0) -> list[dict]:
    """Letter-label reviews with a per-seed shuffle so position/letter does
    not identify the author. Returns [{label, text, author}] — author is
    for the caller's regrouping only and must not be shown to reviewers."""
    reviews = _need_dicts(reviews, "reviews")
    seed = _need_int(seed, "seed")
    order = list(range(len(reviews)))
    # Deterministic shuffle (seeded) — no RNG state, reproducible in tests.
    for i in range(len(order) - 1, 0, -1):
        j = (seed * 31 + i * 17 + 7) % (i + 1)
        order[i], order[j] = order[j], order[i]
    out = []
    for pos, idx in enumerate(order):
        out.append({"label": chr(ord("A") + pos),
                    "text": str(reviews[idx].get("text") or ""),
                    "author": str(reviews[idx].get("author") or f"reviewer-{idx}")})
    return out


def parse_positions(text: str) -> list[dict[str, Any]]:
    return [{"position": m.group(1), "label": m.group(2),
             "finding": int(m.group(3)), "reason": m.group(4).strip(" -—:")}
            for m in _POS_RE.finditer(text or "")]


def regroup_panel(reviews: list[dict], rebuttals: list[dict]) -> dict[str, Any]:
    """Regroup rebuttal positions BY FINDING; a finding with both REJECT
    and UPHOLD is CONTESTED — look there first. `reviews` are the round-1
    anonymized list (label/author/text with numbered findings);
    `rebuttals` are [{author, text}]."""
    reviews = _need_dicts(reviews, "reviews")
    rebuttals = _need_dicts(rebuttals, "rebuttals")
    label_author = {str(r.get("label") or ""): str(r.get("author") or "unknown")
                    for r in reviews}
    by_finding: dict[str, dict[str, Any]] = {}
    unreadable = []
    for reb in rebuttals:
        positions = parse_positions(str(reb.get("text") or ""))
        if not positions:
            unreadable.append(str(reb.get("author") or "?"))
        for p in positions:
            key = f"{p['label']}{p['finding']}"
            entry = by_finding.setdefault(key, {
                "finding": key,
                "author": label_author.get(p["label"], "unknown"),
                "positions": [], "contested": False})
            entry["positions"].append({
                "by": str(reb.get("author") or "?"),
                "position": p["position"], "reason": p["reason"]})
    for entry in by_finding.values():
        kinds = {p["position"] for p in entry["positions"]}
        entry["contested"] = "REJECT" in kinds and "UPHOLD" in kinds
    findings = sorted(by_finding.values(),
                        key=lambda e: (not e["contested"], e["finding"]))
    return {"findings": findings,
            "contested": [f["finding"] for f in findings if f["contested"]],
            "unreadable_rebuttals": unreadable}


# ---------------------------------------------------------- A5 release brief

_RELEASE_SIGNALS = [
    ("security", 100, ("security", "cve-", "vulnerab", "xss", "injection fix")),
    ("yanked", 90, ("yanked", "withdrawn release")),
    ("breaking", 80, ("breaking", "removed", "incompatible", "migration required")),
    ("deprecated", 50, ("deprecat", "end of life", "eol")),
    ("major", 60, ()),
]


def classify_release(dep: str, current: str, latest: str,
                     notes: str = "") -> dict[str, Any]:
    """Impact-rank one dependency release; routine patch/minor noise with
    no signal is filtered (needs_attention False)."""
    dep = _need_str(dep, "dependency")
    current = _need_str(current, "current")
    latest = _need_str(latest, "latest")
    text = _need_str(notes, "notes").lower()
    signals = [name for name, _w, words in _RELEASE_SIGNALS
               if words and any(w in text for w in words)]
    cur, lat = _version_tuple(current), _version_tuple(latest)
    delta = "same"
    if lat > cur:
        delta = "major" if lat[0] != cur[0] else (
            "minor" if len(lat) > 1 and len(cur) > 1 and lat[1] != cur[1]
            else "patch")
    if delta == "major" and "major" not in signals:
        signals.append("major")
    weight = {name: w for name, w, _ in _RELEASE_SIGNALS}
    score = sum(weight.get(s, 0) for s in signals)
    return {"dependency": dep, "current": current, "latest": latest,
            "delta": delta, "signals": signals, "impact": score,
            "needs_attention": bool(signals)}


def _version_tuple(v: str) -> tuple[int, ...]:
    nums = re.findall(r"\d+", str(v or ""))
    return tuple(int(n) for n in nums[:4]) or (0,)


def release_brief(items: list[dict]) -> dict[str, Any]:
    items = _need_dicts(items, "releases")
    ranked = sorted((classify_release(
        str(i.get("dependency") or ""), str(i.get("current") or ""),
        str(i.get("latest") or ""), str(i.get("notes") or ""))
        for i in items), key=lambda r: -r["impact"])
    attention = [r for r in ranked if r["needs_attention"]]
    lines = [f"Dependency brief: {len(attention)} need attention, "
             f"{len(ranked) - len(attention)} routine (filtered)."]
    for r in attention:
        lines.append(f"- {r['dependency']} {r['current']} -> {r['latest']} "
                     f"({r['delta']}; {', '.join(r['signals'])})")
    return {"items": ranked, "attention": attention,
            "filtered": len(ranked) - len(attention),
            "brief": "\n".join(lines)}


# ------------------------------------------------------- A6 hash-chained audit

_GENESIS = "0" * 64


def _chain_hash(entry: dict, prev_hash: str) -> str:
    canonical = json.dumps(
        {k: entry.get(k) for k in ("seq", "actor", "action", "detail", "at")},
        sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(f"{prev_hash}|{canonical}".encode()).hexdigest()


def chain_append(chain: list[dict], *, actor: str, action: str,
                 detail: str = "", at: str = "") -> dict[str, Any]:
    chain = _need_dicts(chain, "chain")
    actor = _need_str(actor, "append.actor")
    action = _need_str(action, "append.action")
    detail = _need_str(detail, "append.detail")
    at = _need_str(at, "append.at")
    if chain and not isinstance(chain[-1].get("hash"), str):
        raise ValueError("chain's last entry has no hash to append to")
    prev = chain[-1]["hash"] if chain else _GENESIS
    entry = {"seq": len(chain), "actor": actor, "action": action,
             "detail": detail[:500], "at": at, "prev_hash": prev}
    entry["hash"] = _chain_hash(entry, prev)
    return entry


def chain_verify(chain: list[dict]) -> dict[str, Any]:
    if chain is None:
        chain = []
    if not isinstance(chain, list):
        raise ValueError("chain must be a list of objects")
    prev = _GENESIS
    for i, entry in enumerate(chain):
        if not isinstance(entry, dict):
            return {"valid": False, "broken_at": i,
                    "reason": "entry is not an object"}
        if entry.get("seq") != i or entry.get("prev_hash") != prev:
            return {"valid": False, "broken_at": i,
                    "reason": "sequence or prev_hash mismatch"}
        if _chain_hash(entry, prev) != entry.get("hash"):
            return {"valid": False, "broken_at": i,
                    "reason": "hash mismatch — entry was altered"}
        prev = entry["hash"]
    return {"valid": True, "entries": len(chain), "head": prev}


# ------------------------------------------------- A7 skill proposal scoring

def score_skill_text(text: str, criteria: list[dict]) -> dict[str, Any]:
    """Binary criteria over skill text: {name, must_contain|must_not_contain}.
    Deterministic — the same checks the proposal is judged by, shown to the
    human approver. No model score is fabricated."""
    text = _need_str(text, "text")
    criteria = _need_dicts(criteria, "criteria")
    results = []
    for c in criteria:
        needle = str(c.get("must_contain") or c.get("must_not_contain") or "")
        if c.get("must_not_contain"):
            ok = needle.lower() not in text.lower()
        else:
            ok = needle.lower() in text.lower()
        results.append({"name": str(c.get("name") or needle), "pass": bool(ok)})
    passed = sum(1 for r in results if r["pass"])
    return {"passed": passed, "total": len(results), "results": results,
            "pass_rate": round(passed / len(results), 3) if results else 0.0}


def skill_proposal(current: str, proposed: str,
                   criteria: list[dict]) -> dict[str, Any]:
    """Proposal-only verdict: keep only if the proposed text scores strictly
    better; applying is a separate explicit human-approved call."""
    current = _need_str(current, "current")
    proposed = _need_str(proposed, "proposed")
    before, after = score_skill_text(current, criteria), score_skill_text(proposed, criteria)
    # P30-PERF: line_diff, not difflib — current/proposed are
    # caller-supplied and uncapped here, and difflib is quadratic
    # on alternating edits (4,000 lines measured 1.37 s CPU vs
    # 0.03 s patience-bounded, identical output); small inputs
    # delegate to difflib exactly, so ordinary diffs are
    # byte-identical. The 8,000-char output cap is unchanged.
    from .line_diff import unified_diff  # noqa: PLC0415 — lazy: keeps module light / avoids cycle
    diff = "\n".join(unified_diff(
        current.splitlines(), proposed.splitlines(),
        fromfile="current", tofile="proposed", lineterm=""))
    return {"before": before, "after": after,
            "improves": after["passed"] > before["passed"],
            "diff": diff[:8000],
            "note": "Proposal only — nothing was written. Apply requires "
                    "explicit approval and goes through versioned save."}


# ------------------------------------------------------------ A8 scope creep

_DIFF_FILE_RE = re.compile(r"^\+\+\+ b/(.+)$", re.MULTILINE)
_CREEP_KINDS = [
    ("dependency", ("requirements", "pyproject.toml", "package.json",
                    "package-lock", "poetry.lock", "cargo.toml", "go.mod")),
    ("ci", (".github/", ".gitlab-ci", "jenkinsfile", "azure-pipelines")),
    ("config", ("config", ".env", "settings", ".toml", ".yaml", ".yml", ".ini")),
]


def scope_creep(diff: str, intent: str) -> dict[str, Any]:  # noqa: PLR0912 — flag rules are the feature
    """Diff vs stated intent → per-file keep / split / justify."""
    from .hybrid_retrieval import tokenize  # noqa: PLC0415 — lazy: keeps module light / avoids cycle
    diff = _need_str(diff, "diff")
    intent = _need_str(intent, "intent")
    intent_terms = set(tokenize(intent))
    files: dict[str, dict[str, Any]] = {}
    current = None
    for line in (diff or "").splitlines():
        m = re.match(r"^\+\+\+ b/(.+)$", line)
        if m:
            current = m.group(1).strip()
            files.setdefault(current, {"path": current, "added": 0,
                                       "removed": 0, "flags": []})
            continue
        if current is None:
            continue
        if line.startswith("+") and not line.startswith("+++"):
            files[current]["added"] += 1
            if re.search(r"^\+\s*(def|class|function|export)\s+\w+", line):
                files[current].setdefault("new_api", True)
        elif line.startswith("-") and not line.startswith("---"):
            files[current]["removed"] += 1
            if re.search(r"^-\s*(def|class|function|export)\s+\w+", line):
                files[current].setdefault("removed_api", True)
    subsystems = Counter(f["path"].split("/")[0] for f in files.values())
    out = []
    for f in files.values():
        path_terms = set(re.split(r"[^a-z0-9]+", f["path"].lower()))
        related = bool(intent_terms & path_terms) or not intent_terms
        for kind, needles in _CREEP_KINDS:
            if any(n in f["path"].lower() for n in needles):
                f["flags"].append(f"{kind}-edit")
        if f.get("removed_api") and f.get("new_api"):
            f["flags"].append("public-api-rename")
        if f["added"] + f["removed"] > 400:
            f["flags"].append("oversized-hunk")
        if not related:
            f["flags"].append("unrelated-path")
        structural = {"dependency-edit", "ci-edit", "config-edit",
                      "public-api-rename", "oversized-hunk"}
        verdict = "keep" if related and not f["flags"] else (
            "justify" if structural & set(f["flags"]) else "split")
        out.append({**{k: f[k] for k in ("path", "added", "removed", "flags")},
                    "verdict": verdict})
    return {"intent": intent, "files": out,
            "subsystems": dict(subsystems),
            "spread": len(subsystems),
            "summary": {v: sum(1 for f in out if f["verdict"] == v)
                        for v in ("keep", "split", "justify")}}


# ------------------------------------------------------- A9 commit history

def _git(repo: Path, *args: str) -> str:
    proc = subprocess.run(["git", "-C", str(repo), *args],
                          capture_output=True, text=True, timeout=20,
                          check=False, **no_window_kwargs())
    if proc.returncode != 0:
        raise ValueError(f"git {' '.join(args[:2])} failed: "
                         f"{proc.stderr.strip()[:200]}")
    return proc.stdout


def commit_history(repo_path: str, file_path: str,
                   *, limit: int = 50) -> dict[str, Any]:
    """Why a file exists: introducing commit, timeline, co-changes, intent
    signals. Read-only, local git only, no network."""
    repo_path = _need_str(repo_path, "repo")
    file_path = _need_str(file_path, "file")
    limit = _need_int(limit, "limit")
    if limit < 1:
        raise ValueError("limit must be at least 1")
    repo = Path(repo_path).expanduser().resolve()
    if not (repo / ".git").exists():
        raise ValueError("not a git repository (no .git directory)")
    rel = str(Path(file_path))
    if rel.startswith("/") or ".." in Path(rel).parts:
        raise ValueError("file_path must be relative to the repository")
    log = _git(repo, "log", "--follow", f"--max-count={limit}",
               "--format=%H%x1f%an%x1f%ad%x1f%s%x1f%b%x1e",
               "--date=short", "--", rel)
    commits = []
    for record in log.split("\x1e"):
        parts = record.strip("\n").split("\x1f")
        if len(parts) < 4 or not parts[0].strip():
            continue
        subject, body = parts[3], parts[4] if len(parts) > 4 else ""
        signals = []
        low = f"{subject} {body}".lower()
        for name, words in (("revert", ("revert",)),
                            ("workaround", ("workaround", "hack", "temporary", "temp fix")),
                            ("todo", ("todo", "fixme")),
                            ("issue-ref", ("#", "fixes ", "closes "))):
            if any(w in low for w in words):
                signals.append(name)
        commits.append({"hash": parts[0].strip()[:12], "author": parts[1],
                        "date": parts[2], "subject": subject,
                        "signals": signals})
    commits.reverse()  # oldest first
    co: Counter = Counter()
    for c in commits:
        names = _git(repo, "show", "--name-only", "--format=", c["hash"])
        for name in names.splitlines():
            if name.strip() and name.strip() != rel:
                co[name.strip()] += 1
    authors = Counter(c["author"] for c in commits)
    return {"file": rel, "commits": commits,
            "introducing": commits[0] if commits else None,
            "co_changes": [{"path": p, "count": n}
                           for p, n in co.most_common(10) if n >= 2],
            "authors": dict(authors),
            "risk_note": ("History includes revert/workaround signals — "
                          "read those commits before changing this file."
                          if any(c["signals"] for c in commits) else
                          "No revert/workaround signals in the sampled history.")}


# ------------------------------------------------- A10 dependency manifest

_STDLIB_PINS = {"pathlib", "typing", "dataclasses", "enum34", "futures",
                "configparser", "contextlib2", "functools32", "mock",
                "subprocess32", "argparse", "ordereddict", "singledispatch"}
_BACKPORTS = {"dataclasses", "typing", "enum34", "futures", "pathlib2",
              "configparser", "contextlib2", "functools32", "mock"}


def parse_manifest(text: str, kind: str = "requirements") -> list[dict]:
    text = _need_str(text, "manifest")
    kind = _need_str(kind, "kind") or "requirements"
    deps = []
    if kind == "package.json":
        data = json.loads(text or "{}")
        if not isinstance(data, dict):
            raise ValueError("package.json manifest must be a JSON object")
        for section in ("dependencies", "devDependencies"):
            entries = data.get(section) or {}
            if not isinstance(entries, dict):
                raise ValueError(f"package.json {section} must be an object")
            for name, spec in entries.items():
                deps.append({"name": name, "spec": str(spec),
                             "section": section})
        return deps
    if kind == "pyproject":
        for m in re.finditer(r'"([A-Za-z0-9_.\-]+)\s*([^"]*)"', text or ""):
            if any(op in m.group(2) for op in ("=", "<", ">", "~", "!")) \
                    or m.group(2).strip() == "":
                deps.append({"name": m.group(1), "spec": m.group(2).strip(),
                             "section": "pyproject"})
        return deps
    for raw in (text or "").splitlines():
        line = raw.split("#")[0].strip()
        if not line or line.startswith("-"):
            continue
        m = re.match(r"^([A-Za-z0-9_.\-]+)(\[[^\]]*\])?\s*(.*)$", line)
        if m:
            deps.append({"name": m.group(1), "spec": m.group(3).strip(),
                         "section": "requirements"})
    return deps


def dependency_check(text: str, kind: str = "requirements") -> dict[str, Any]:
    deps = parse_manifest(text, kind)
    findings = []
    seen: dict[str, list[str]] = {}
    for d in deps:
        name, spec = d["name"].lower(), d["spec"]
        seen.setdefault(name, []).append(spec)
        if name in _STDLIB_PINS and spec:
            findings.append({"dependency": d["name"], "kind": "stdlib-pin",
                             "detail": f"{d['name']} shadows a standard-library module / obsolete backport.",
                             "fix": "Remove the pin; use the standard library."})
        elif name in _BACKPORTS:
            findings.append({"dependency": d["name"], "kind": "obsolete-backport",
                             "detail": f"{d['name']} is an obsolete backport on modern Python.",
                             "fix": "Remove it."})
        if not spec or spec in ("*", "latest"):
            findings.append({"dependency": d["name"], "kind": "unpinned",
                             "detail": f"{d['name']} has no usable version constraint.",
                             "fix": "Pin a tested version range."})
    for name, specs in seen.items():
        if len(specs) > 1:
            exact = {s for s in specs if s.startswith("==")}
            findings.append({
                "dependency": name,
                "kind": "conflicting-pins" if len(exact) > 1 else "duplicate",
                "detail": f"{name} appears {len(specs)} times: {specs}.",
                "fix": "Keep one entry with one constraint."})
    return {"dependencies": deps, "findings": findings,
            "note": "Surface manifest check only — no resolution, no CVE "
                    "database, no edits made. Yanked-release check is "
                    "opt-in online and not run here."}


def upgrade_verdict(dep: str, current: str, target: str,
                    notes: str = "") -> dict[str, Any]:
    rel = classify_release(dep, current, target, notes)
    if "security" in rel["signals"]:
        verdict = "needs-changes"
        why = "Security fix in range — upgrade promptly, then run tests."
    elif rel["delta"] == "major" or "breaking" in rel["signals"]:
        verdict = "risky"
        why = "Major/breaking change — read migration notes, search your code for removed APIs, run the full suite."
    elif rel["delta"] == "minor" or "deprecated" in rel["signals"]:
        verdict = "needs-changes"
        why = "Minor/deprecation in range — check deprecated APIs you use."
    else:
        verdict = "safe"
        why = "Patch-level with no breaking/security/deprecation signals in the supplied notes."
    return {**rel, "verdict": verdict, "why": why,
            "check": "Run your test suite; grep for the dependency's "
                     "deprecated/removed names from the release notes."}


# ---------------------------------------------------- A11 stalled projects

_CAUSE_SIGNALS = [
    ("payments-auth-wall", ("stripe", "billing", "payment", "oauth", "login", "auth")),
    ("rewrite-spiral", ("rewrite", "migrate", "migration", "rebuild", "v2")),
    ("boilerplate-wall", ("config", "setup", "scaffold", "boilerplate", "init")),
]


def stalled_audit(projects: list[dict], *, now_days: int = 0,
                  stall_days: int = 45) -> dict[str, Any]:
    """Audit stalled work from supplied activity records (Sangam projects or
    named repos): cause signals, pulse ranking, one recommendation.
    Each project: {name, last_activity_days_ago, commits, has_deploy_config,
    has_readme, recent_subjects[], successor_started_days_after?}"""
    projects = _need_dicts(projects, "projects")
    stall_days = _need_int(stall_days, "stall_days")
    audited = []
    for p in projects:
        idle = _need_count(p.get("last_activity_days_ago"),
                           "projects[].last_activity_days_ago")
        raw_subjects = p.get("recent_subjects") or []
        if not isinstance(raw_subjects, list) or not all(
                isinstance(x, str) for x in raw_subjects):
            raise ValueError(
                "projects[].recent_subjects must be a list of text")
        subjects = " ".join(raw_subjects).lower()
        causes = [name for name, words in _CAUSE_SIGNALS
                  if any(w in subjects for w in words)]
        if p.get("successor_started_days_after") is not None \
                and _need_count(p["successor_started_days_after"],
                                "projects[].successor_started_days_after") <= 7:
            causes.append("shiny-object")
        commits = _need_count(p.get("commits"), "projects[].commits")
        if commits >= 20 and p.get("has_readme") and not p.get("has_deploy_config"):
            causes.append("deploy-fear")
        if _need_count(p.get("files"), "projects[].files") >= 100 and not p.get("has_deploy_config"):
            causes.append("scope-explosion")
        if not causes:
            causes.append("slow-fade")
        pulse = 0
        pulse += 30 if p.get("has_readme") else 0
        pulse += 30 if p.get("has_deploy_config") else 0
        pulse += min(25, commits)
        pulse += 15 if idle < 180 else 0
        audited.append({"name": str(p.get("name") or "?"), "idle_days": idle,
                        "stalled": idle >= stall_days, "causes": causes,
                        "pulse": pulse, "commits": commits})
    stalled = sorted((a for a in audited if a["stalled"]),
                     key=lambda a: -a["pulse"])
    recommendation = None
    if stalled:
        top = stalled[0]
        recommendation = {
            "project": top["name"], "pulse": top["pulse"],
            "why": f"Highest pulse among stalled work; died of "
                   f"{', '.join(top['causes'])}.",
            "steps": ["Re-read its README and last 5 commits",
                      "Run it once, exactly as left",
                      "Fix only what blocks that run",
                      "Ship the smallest usable slice",
                      "Write down what 'done' means before adding features"]}
    return {"projects": audited, "stalled": stalled,
            "recommendation": recommendation}


# --------------------------------------------------------- A12 reader pass

def reader_pass(text: str, audience: str = "") -> dict[str, Any]:
    """Deterministic reader-pass scaffold: skim view + passage segmentation
    + attention signals. Report-only — this never rewrites a word. A model
    simulation, when configured, is layered on by the route and labelled
    simulated."""
    text = _need_str(text, "text")
    audience = _need_str(audience, "audience")
    passages = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    title = lines[0].lstrip("# ").strip()[:160] if lines else ""
    headings = [ln.lstrip("# ").strip() for ln in lines if ln.startswith("#")]
    skim = {"title": title, "headings": headings[:12],
            "first_lines": lines[1:4],
            "word_count": len(text.split())}
    attention = []
    for i, p in enumerate(passages):
        words = len(p.split())
        sentences = max(1, len(re.findall(r"[.!?]", p)))
        avg_sentence = round(words / sentences, 1)
        flags = []
        if words > 180:
            flags.append("long-passage")
        if avg_sentence > 28:
            flags.append("dense-sentences")
        if i == 0 and not re.search(r"[?!]|\d|you\b", p, re.IGNORECASE):
            flags.append("weak-hook")
        attention.append({"passage": i + 1, "words": words,
                          "avg_sentence_words": avg_sentence,
                          "preview": p[:120], "flags": flags})
    quit_risk = [a["passage"] for a in attention if len(a["flags"]) >= 2]
    return {"audience": audience, "skim": skim, "attention": attention,
            "quit_risk_passages": quit_risk,
            "note": "Simulated-reader scaffold from the text's own signals; "
                    "not real readers. Nothing was rewritten."}


# ------------------------------------------- A13/A14 measured token savers

def compact_tabular(name: str, rows: list[dict]) -> str | None:
    """Compact header+rows encoding for UNIFORM tabular data only.
    Returns None for irregular/nested data (JSON stays correct there).
    Measured on Sangam fixtures (P3-75): 100 uniform rows 3502 -> 1499
    tokens (-57%); irregular data is refused, not mangled."""
    if not rows or not all(isinstance(r, dict) for r in rows):
        return None
    keys = list(rows[0])
    if any(list(r) != keys for r in rows):
        return None
    if any(isinstance(v, (dict, list)) for r in rows for v in r.values()):
        return None
    def cell(v: Any) -> str:
        s = str(v)
        return f'"{s}"' if any(c in s for c in ',"\n') else s
    lines = [f"{name}[{len(rows)}]{{{','.join(keys)}}}:"]
    lines += ["  " + ",".join(cell(r[k]) for k in keys) for r in rows]
    return "\n".join(lines)


def compact_tool_output(items: list[dict], *, query: str = "",
                        keep_head: int = 3, keep_tail: int = 3) -> dict[str, Any]:
    """Deterministic tool-output compaction: keep head, tail, anomalies
    (error/fatal level, numeric outliers) and query matches; summarise the
    omitted middle by count. Measured (P3-75 fixture, 200 log rows, needle
    at #137): full 8607 tokens, 8000-char truncation 3209 tokens and the
    needle LOST, this compaction 324 tokens with the needle kept."""
    if len(items) <= keep_head + keep_tail:
        return {"total": len(items), "kept": items, "omitted": 0}
    keep_idx = set(range(keep_head)) | set(range(len(items) - keep_tail,
                                                 len(items)))
    numeric: dict[str, list[float]] = {}
    for it in items:
        for k, v in it.items():
            if isinstance(v, (int, float)):
                numeric.setdefault(k, []).append(float(v))
    medians = {k: sorted(v)[len(v) // 2] for k, v in numeric.items() if v}
    terms = [t for t in re.split(r"\W+", query.lower()) if len(t) > 2]
    for i, it in enumerate(items):
        blob = json.dumps(it, default=str).lower()
        if any(w in blob for w in ('"error"', '"fatal"', '"critical"',
                                    "exception", "traceback")) or terms and any(t in blob for t in terms) or any(isinstance(v, (int, float)) and medians.get(k)
                 and abs(float(v)) > 10 * max(1.0, abs(medians[k]))
                 for k, v in it.items()):
            keep_idx.add(i)
    kept = [items[i] for i in sorted(keep_idx)]
    return {"total": len(items), "kept": kept,
            "omitted": len(items) - len(kept),
            "note": "Head/tail/anomalies/query-matches kept; omitted rows "
                    "are counted, never silently dropped."}


def token_report(payload: Any) -> dict[str, Any]:
    """Measure JSON vs compact forms with Sangam's own token counter."""
    from .context_manager import _get_encoding_for_model, count_tokens  # noqa: PLC0415 — lazy: keeps module light / avoids cycle
    enc = _get_encoding_for_model("gpt-4o")
    as_json = json.dumps(payload, ensure_ascii=False)
    report: dict[str, Any] = {"json_tokens": count_tokens(as_json, enc)}
    if isinstance(payload, list):
        compact = compact_tabular("rows", payload)
        if compact is not None:
            report["compact_tokens"] = count_tokens(compact, enc)
            report["compact"] = compact
            if report["json_tokens"]:
                report["saving_pct"] = round(
                    100 * (1 - report["compact_tokens"] / report["json_tokens"]), 1)
        if payload and all(isinstance(x, dict) for x in payload):
            comp = compact_tool_output(payload)
            report["compaction_tokens"] = count_tokens(
                json.dumps(comp, ensure_ascii=False), enc)
            report["compaction"] = {k: comp[k] for k in ("total", "omitted")}
    return report


# ------------------------------------------------------------ A15 dashboard

def dashboard_spec(title: str, panels: list[dict]) -> dict[str, Any]:
    """Validate a dashboard spec (chart/KPI/table panels) for rendering as
    ONE artifact in the existing artifact system — no second canvas."""
    title = _need_str(title, "title")
    panels = _need_dicts(panels, "panels")
    if not title.strip():
        raise ValueError("dashboard needs a title")
    if not panels or len(panels) > 12:
        raise ValueError("dashboard needs 1-12 panels")
    clean = []
    for p in panels:
        kind = str(p.get("kind") or "chart")
        if kind not in ("chart", "kpi", "table"):
            raise ValueError(f"unknown panel kind {kind!r}")
        panel = {"kind": kind, "title": str(p.get("title") or "Panel")[:160]}
        if kind == "chart":
            from .artifact_capability import chart_from_rows  # noqa: PLC0415 — lazy: keeps module light / avoids cycle
            panel["chart"] = chart_from_rows(
                panel["title"], _need_dicts(p.get("rows"), "panels[].rows"),
                str(p.get("chart_kind") or "bar"))
        elif kind == "kpi":
            panel["value"] = str(p.get("value") or "")[:80]
            panel["label"] = str(p.get("label") or "")[:120]
        else:
            panel["rows"] = [dict(r) for r in
                             _need_dicts(p.get("rows"), "panels[].rows")][:50]
        clean.append(panel)
    return {"title": title.strip()[:200], "panels": clean}


def render_dashboard_html(spec: dict) -> str:
    """Self-contained HTML artifact body (inline SVG bars, no scripts, no
    external requests) — renders in Sangam's artifact viewer as-is."""
    import html as _html  # noqa: PLC0415 — lazy: keeps module light / avoids cycle
    parts = [f"<h1>{_html.escape(spec['title'])}</h1>"]
    for panel in spec["panels"]:
        parts.append(f"<section><h2>{_html.escape(panel['title'])}</h2>")
        if panel["kind"] == "kpi":
            parts.append(f"<p><strong>{_html.escape(panel['value'])}</strong> "
                         f"{_html.escape(panel['label'])}</p>")
        elif panel["kind"] == "table":
            rows = panel["rows"]
            if rows:
                cols = list(rows[0])
                head = "".join(f"<th>{_html.escape(str(c))}</th>" for c in cols)
                body = "".join(
                    "<tr>" + "".join(
                        f"<td>{_html.escape(str(r.get(c, '')))}</td>"
                        for c in cols) + "</tr>" for r in rows)
                parts.append(f"<table><thead><tr>{head}</tr></thead>"
                             f"<tbody>{body}</tbody></table>")
        else:
            rows = panel["chart"]["rows"]
            peak = max((abs(float(r["value"])) for r in rows), default=1) or 1
            bars = []
            for r in rows:
                width = round(100 * abs(float(r["value"])) / peak)
                bars.append(
                    f"<div>{_html.escape(str(r['label']))}: "
                    f"<span style=\"display:inline-block;height:12px;"
                    f"width:{width}%;background:var(--accent,#4a7)\"></span> "
                    f"{_html.escape(str(r['value']))}</div>")
            parts.append("".join(bars))
        parts.append("</section>")
    return "\n".join(parts)
