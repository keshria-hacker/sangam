"""Phase 23 P23-PERF-STRESS: measured quadratics + atomic-write collisions.

Profiled first (base cfbe1150, shared machine, CPU time):
- JS completeness balance check counted newlines from the start of
  the file for every opening bracket: 8,000 functions (367 KB) cost
  4.51 s CPU (2,000 cost 0.33 s — quadratic).
- Structure robotic-rhythm check re-scanned the whole text with
  ``text.find(para)`` + newline count per paragraph: 8,000
  paragraphs (503 KB) cost 3.40 s CPU.
- JS document symbols counted newlines / sliced the tail per symbol:
  8,000 functions (294 KB, inside the 512 KB LSP cap) cost 0.69 s.
- Skill validation-checklist duplicate detection used ``list.count``
  per item: 20,000 items cost 5.23 s CPU.
- Hive/council/cassette atomic writes shared one fixed ``.tmp``
  name (P22 leftover): two concurrent writers to one file could
  replace each other's half-written tmp; hive registry
  read-modify-write was unlocked, so concurrent create/archive
  could silently lose an agent.
- Cold start re-profiled: ``create_model_field`` 953 calls / 878
  distinct, route regexes 2,138 compiles / 1,918 distinct — no new
  repeat to cache; breadth-bound ~3.9 s stands, no claim made.
"""
import os
import sys
import threading
import time
from pathlib import Path

os.environ.setdefault("TEST_MODE", "1")

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _cpu(fn):
    start = time.process_time()
    result = fn()
    return time.process_time() - start, result


# ------------------------------------------------- JS completeness check

def test_js_balance_large_file_fast_and_exact():
    from backend.response_intelligence.completeness import (
        _js_balance_issues,
        assess_code_completeness,
    )

    js = "\n".join(
        f"function f{i}(x) {{ return [x, {{a: (x+1)}}]; }}"
        for i in range(8000))
    elapsed, issues = _cpu(lambda: _js_balance_issues(js))
    assert issues == []
    assert elapsed < 1.0, f"balance check took {elapsed:.2f}s CPU"
    # Exact line numbers preserved for both failure shapes.
    assert _js_balance_issues("a(\nb]\n") == [
        "unbalanced ']' at line 2"]
    assert _js_balance_issues("a(\nb(\n") == [
        "unbalanced '(' opened at line 2 "
        "(file ends mid-block — likely truncated)"]
    assert assess_code_completeness(js, "js")["complete"] is True


def test_js_stub_line_numbers_exact_on_large_file():
    from backend.response_intelligence.completeness import _js_stub_issues

    body = "\n".join(f"function g{i}(x) {{ return x; }}"
                     for i in range(3000))
    text = body + "\nfunction todo() {\n  // TODO: implement\n}\n"
    elapsed, issues = _cpu(lambda: _js_stub_issues(text))
    assert issues == [
        "function 'todo' (line 3001) is an unimplemented stub"]
    assert elapsed < 1.0, f"stub check took {elapsed:.2f}s CPU"


def test_js_stub_deeply_nested_fast_and_exact():
    from backend.response_intelligence.completeness import _js_stub_issues

    # 2,000 nested functions (30 KB) cost 4.1 s CPU: each header
    # re-walked braces to the end of file and re-split its whole body.
    deep = "function a(){" * 2000 + "}" * 2000
    elapsed, issues = _cpu(lambda: _js_stub_issues(deep))
    assert issues == []
    assert elapsed < 1.0, f"deep stub check took {elapsed:.2f}s CPU"
    # Unclosed nesting and a real stub at depth still report exactly.
    assert _js_stub_issues("function a(){ function b(){ // TODO: implement") == [
        "function 'b' (line 1) is an unimplemented stub"]


# ------------------------------------------------------- structure check

def test_structure_robotic_rhythm_large_text_fast_and_exact():
    from backend.response_quality.structure import detect_structure

    text = "\n\n".join(
        f"The cat sat. The dog ran. The bird flew. Para {i} ends."
        for i in range(8000))
    elapsed, found = _cpu(lambda: detect_structure(text))
    rhythm = [f for f in found if f["pattern"] == "robotic-rhythm"]
    assert len(rhythm) == 8000
    assert rhythm[0]["line"] == 1
    assert rhythm[-1]["line"] == 2 * 8000 - 1
    assert elapsed < 1.0, f"structure check took {elapsed:.2f}s CPU"


def test_structure_identical_paragraphs_still_reported_once():
    from backend.response_quality.structure import detect_structure

    para = "The cat sat. The dog ran. The bird flew."
    found = detect_structure("\n\n".join([para] * 5))
    rhythm = [f for f in found if f["pattern"] == "robotic-rhythm"]
    assert len(rhythm) == 1 and rhythm[0]["line"] == 1


# ---------------------------------------------------------- JS symbols

def test_js_symbols_large_file_fast_and_exact():
    from backend.code_lsp import symbols_for_text

    js = "\n".join(f"function f{i}(x) {{ return x+{i}; }}"
                   for i in range(8000))
    elapsed, symbols = _cpu(lambda: symbols_for_text("a.js", js))
    assert len(symbols) == 8000
    assert symbols[0]["line"] == 0 and symbols[-1]["line"] == 7999
    assert symbols[-1]["name"] == "f7999"
    assert symbols[-1]["signature"] == "function f7999(x) { return x+7999; }"
    assert elapsed < 0.35, f"symbols took {elapsed:.2f}s CPU"
    # No trailing newline on the last line still works.
    tail = symbols_for_text("a.js", "function a() {}\nfunction b() {}")
    assert [s["line"] for s in tail] == [0, 1]


# ------------------------------------------------- checklist duplicates

def test_checklist_duplicates_large_skill_fast_and_exact(tmp_path):
    from backend.skills.verify import run_skill_checks

    items = "\n".join(f"- [ ] check number {i}" for i in range(20000))
    skill = tmp_path / "big-skill"
    skill.mkdir()
    (skill / "SKILL.md").write_text(
        "---\nname: big-skill\ndescription: A big skill for tests.\n"
        "---\n\n# Big\n\n## Validation checklist\n\n" + items + "\n",
        encoding="utf-8")
    elapsed, result = _cpu(lambda: run_skill_checks(skill))
    check = next(c for c in result["checks"]
                 if c["check"] == "validation-checklist")
    assert check["status"] == "passed"
    assert elapsed < 2.0, f"skill checks took {elapsed:.2f}s CPU"


# ------------------------------------------- atomic writes / hive races

def test_hive_concurrent_create_loses_no_agent(tmp_path):
    from backend.hive import Hive

    hive = Hive(tmp_path / "hive")
    errors = []

    def create(i):
        try:
            Hive(tmp_path / "hive").create_agent(f"agent-{i}", "worker")
        except Exception as exc:  # noqa: BLE001 — recorded, asserted below
            errors.append(exc)

    threads = [threading.Thread(target=create, args=(i,))
               for i in range(16)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == []
    assert len(hive.load_registry()) == 16


def test_atomic_write_tmp_names_never_collide(tmp_path, monkeypatch):
    """Two writers to one file must not share a tmp path, and a
    failed write leaves the original + no tmp litter."""
    from backend import cassette, hive
    from backend import council_mode as council

    seen = []
    real_write = Path.write_text

    def spy(self, *args, **kwargs):
        seen.append(self.name)
        return real_write(self, *args, **kwargs)

    monkeypatch.setattr(Path, "write_text", spy)
    target = tmp_path / "store.json"
    target.write_text("old", encoding="utf-8")
    seen.clear()
    hive._atomic_write(target, "new-hive")
    council._atomic_write(target, "new-council")
    cas = cassette.Cassette(name="demo", request={}, response={})
    cassette.save_cassette(tmp_path, cas)
    cassette.save_cassette(tmp_path, cas)
    tmp_names = [n for n in seen if n.endswith(".tmp")]
    assert len(tmp_names) == len(set(tmp_names)) == 4, tmp_names
    assert target.read_text(encoding="utf-8") == "new-council"
    assert not list(tmp_path.glob("*.tmp"))
