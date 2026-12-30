"""OPT-9 (D-OPT9-3): JSON-store concurrent-writer regression tests.

The hook queue, phone tokens, and breaker state used to load their
file once, mutate a private in-memory copy, and persist last-writer-
wins — and the HTTP routes build a FRESH store per request, so two
concurrent requests (or the hook-monitor CLI process vs the server)
silently dropped each other's approvals / tokens / breaker beats.
``json_store.atomic_update`` (per-path thread lock + file lock +
re-read fresh + tmp/fsync/replace) is the fix; these tests hammer all
three stores the way the bug bit — fresh instance per writer — and
assert zero lost updates.

Non-vacuity: the same workloads against the OLD load-mutate-persist
pattern lose updates (``~/workspace/sangam-optimise/opt9/race-repro-old.py``
reproduces it standalone: 8 threads x 25 enqueues lost 31 of 200 on
this machine). These tests fail on that pattern by construction — a
fresh instance per writer with no lock.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
from pathlib import Path

from backend.hook_monitor import ApprovalQueue
from backend.json_store import atomic_update, read_json
from backend.phone_approval import PhoneApprovalStore

_ROOT = Path(__file__).resolve().parents[1]

# 8 writers x 25 ops: enough interleaving to lose updates under the
# old pattern (the /tmp repro loses ~15%), small enough to run in
# well under a second under the lock.
WRITERS = 8
OPS_EACH = 25


def _all_ids(path: Path) -> list[str]:
    return [row["id"] for row in read_json(path, [])]


def test_concurrent_queue_enqueues_lose_nothing(tmp_path):
    """Fresh queue per writer (the per-request pattern): every enqueue
    lands, ids unique, file parses."""
    path = tmp_path / "q.json"
    errors: list[BaseException] = []

    def _writer(n: int) -> None:
        try:
            for i in range(OPS_EACH):
                ApprovalQueue(path).enqueue(f"s{n}", "claude", "Bash", f"cmd {n}-{i}")
        except BaseException as exc:  # noqa: BLE001 — collected, asserted below
            errors.append(exc)

    threads = [threading.Thread(target=_writer, args=(n,)) for n in range(WRITERS)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors, errors
    ids = _all_ids(path)
    assert len(ids) == WRITERS * OPS_EACH, f"lost {WRITERS * OPS_EACH - len(ids)} enqueues"
    assert len(set(ids)) == len(ids), "duplicate ids issued"


def test_concurrent_phone_issues_lose_nothing(tmp_path):
    """Fresh store per writer: every issued token lands in the file."""
    path = tmp_path / "tokens.json"
    errors: list[BaseException] = []

    def _writer(n: int) -> None:
        try:
            for i in range(OPS_EACH):
                PhoneApprovalStore(path).issue(f"appr-{n}-{i}", "Bash", "ls /tmp", "sess")
        except BaseException as exc:  # noqa: BLE001 — collected, asserted below
            errors.append(exc)

    threads = [threading.Thread(target=_writer, args=(n,)) for n in range(WRITERS)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors, errors
    ids = _all_ids(path)
    assert len(ids) == WRITERS * OPS_EACH, f"lost {WRITERS * OPS_EACH - len(ids)} tokens"
    assert len(set(ids)) == len(ids), "duplicate token ids issued"


def test_concurrent_consume_of_one_token_succeeds_once(tmp_path):
    """One token, many concurrent consumers via fresh stores: exactly
    one succeeds, the rest fail — never two successes."""
    path = tmp_path / "tokens.json"
    issued = PhoneApprovalStore(path).issue("appr-1", "Bash", "ls /tmp", "sess-1")
    raw = issued["token"]
    results: list[dict] = []
    errors: list[BaseException] = []

    def _consumer() -> None:
        try:
            results.append(
                PhoneApprovalStore(path).consume(
                    raw, "appr-1", "Bash", "ls /tmp", "allow", "sess-1"
                )
            )
        except BaseException as exc:  # noqa: BLE001 — collected, asserted below
            errors.append(exc)

    threads = [threading.Thread(target=_consumer) for _ in range(WRITERS)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors, errors
    assert sum(1 for r in results if r["ok"]) == 1, results
    assert all(r["ok"] is False for r in results if not r["ok"])


def test_concurrent_decides_serialise_to_one_winner(tmp_path):
    """Many concurrent decides on one head via fresh queues: exactly
    one wins; the rest get stale/empty, never a double decision."""
    path = tmp_path / "q.json"
    item = ApprovalQueue(path).enqueue("s1", "claude", "Bash", "ls /tmp")
    results: list[dict] = []
    errors: list[BaseException] = []

    def _decider() -> None:
        try:
            results.append(ApprovalQueue(path).decide(item.id, "allow"))
        except BaseException as exc:  # noqa: BLE001 — collected, asserted below
            errors.append(exc)

    threads = [threading.Thread(target=_decider) for _ in range(WRITERS)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors, errors
    assert sum(1 for r in results if r["ok"]) == 1, results
    assert read_json(path, [])[0]["status"] == "decided"


def test_concurrent_breaker_beats_each_land_once(tmp_path):
    """The breaker read-modify-write, hammered through atomic_update
    directly (the deep_routes writer is the same primitive): every
    beat advances the counter exactly once, and the ladder caps at
    'constrained' (hard_stop off) instead of skipping levels."""
    from backend.hive import BREAKER_LEVELS, Breaker

    path = tmp_path / "breaker.json"
    errors: list[BaseException] = []

    def _beater() -> None:
        try:
            for _ in range(OPS_EACH):

                def _mutate(raw, _Breaker=Breaker, _levels=BREAKER_LEVELS):
                    data = raw if isinstance(raw, dict) else {}
                    level = data.get("level", "healthy")
                    if level not in _levels:
                        level = "healthy"
                    breaker = _Breaker(hard_stop=False, level=level)
                    new_level = breaker.beat(unhealthy=True, reason="spike")
                    return ({"level": new_level, "beats": int(data.get("beats", 0)) + 1}, new_level)

                atomic_update(path, _mutate, default={})
        except BaseException as exc:  # noqa: BLE001 — collected, asserted below
            errors.append(exc)

    threads = [threading.Thread(target=_beater) for _ in range(WRITERS)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors, errors
    final = read_json(path, {})
    assert final["beats"] == WRITERS * OPS_EACH, f"lost {WRITERS * OPS_EACH - final['beats']} beats"
    assert final["level"] == "constrained"


def test_cross_process_enqueues_lose_nothing(tmp_path):
    """Threads alone only exercise the thread lock; separate
    processes exercise the file lock. Four CLI-like processes
    enqueue into the same file — all land."""
    path = tmp_path / "q.json"
    script = (
        "import sys; sys.path.insert(0, sys.argv[1]); "
        "from backend.hook_monitor import ApprovalQueue; "
        "q = ApprovalQueue(sys.argv[2]); "
        "[q.enqueue('s', 'claude', 'Bash', f'cmd {sys.argv[3]}-{i}') "
        "for i in range(10)]"
    )
    env = dict(os.environ, PYTHONPATH=str(_ROOT / "mainfiles"))
    procs = [
        subprocess.run(
            [sys.executable, "-c", script, str(_ROOT / "mainfiles"), str(path), str(n)],
            capture_output=True,
            text=True,
            env=env,
            timeout=120,
            check=False,
        )
        for n in range(4)
    ]
    for p in procs:
        assert p.returncode == 0, p.stderr
    ids = _all_ids(path)
    assert len(ids) == 40, f"lost {40 - len(ids)} cross-process enqueues"
    assert len(set(ids)) == len(ids)


def test_long_lived_queue_sees_another_writers_decision(tmp_path):
    """The CLI scenario: one long-lived queue instance must see a
    decision another writer made — refresh-on-read, not a stale
    in-memory head (the pre-fix shape silently re-persisted the
    undecided head over the server's decision)."""
    path = tmp_path / "q.json"
    cli_queue = ApprovalQueue(path)
    item = cli_queue.enqueue("s1", "claude", "Bash", "ls /tmp")
    assert cli_queue.head().id == item.id
    assert ApprovalQueue(path).decide(item.id, "deny")["ok"] is True
    assert cli_queue.head() is None  # decided elsewhere — no longer pending
    assert cli_queue.get(item.id).status == "decided"
    assert cli_queue.get(item.id).decision == "deny"


def test_atomic_update_recovers_from_corrupt_file(tmp_path):
    """A corrupt store file starts empty (existing behaviour) and the
    next write produces a valid file — the lock path never propagates
    the corruption."""
    path = tmp_path / "q.json"
    path.write_text("{not json", encoding="utf-8")
    new_data, result = atomic_update(path, lambda _: ([{"id": "x"}], "wrote"), default=[])
    assert result == "wrote"
    assert json.loads(path.read_text(encoding="utf-8")) == [{"id": "x"}]
    assert new_data == [{"id": "x"}]
