"""
cli.py — Phase 5: Sangam command-line interface (stdlib only).

Usage:
  python -m cli health
  python -m cli workflows list
  python -m cli workflows run <id> --input '{"name": "Ada"}'
  python -m cli knowledge retrieve "sunlight photosynthesis"
  python -m cli media jobs
  python -m cli media create tts --text "Hello"
  python -m cli runs list
  python -m cli chat "hello" [--model auto] [--effort high] [--json] [--resume]
  python -m cli models [--json]
  python -m cli notify "Build done" [--message ...]
  python -m cli doctor [--live] [--fix]
  python -m cli gate [--checks health,doctor,models]
  python -m cli rpc            (JSON-lines on stdin/stdout)
  python -m cli interactive    (REPL: /model /effort /models /clear /exit)
  python -m cli backup <output.zip>
  python -m cli restore <backup.zip> --data-dir <dir> [--confirm]
  python -m cli migrate-project <snapshot.json> <out.json>

Auth: SANGAM_TOKEN env (Bearer). Server: SANGAM_URL env
(default http://127.0.0.1:8001). Backup/restore are offline file
operations: backup zips the SQLite database (consistent copy via
sqlite3's backup API) plus the uploads tree; restore replaces them
into a data directory while the server is stopped — it refuses to
run against a live database directory without --confirm, and it
never touches a running server's open handles itself.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sqlite3
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from sangam_client import SangamClient, SangamError  # noqa: E402


def _client(args) -> SangamClient:
    return SangamClient(base_url=args.url, token=args.token)


def _print_json(data) -> None:
    print(json.dumps(data, indent=2, default=str))


def cmd_health(args) -> int:
    _print_json(_client(args).health())
    return 0


def cmd_workflows_list(args) -> int:
    _print_json(_client(args).list_workflows())
    return 0


def cmd_workflows_run(args) -> int:
    # P51B105-A (REQ-F2): bad --input is a plain error naming the
    # fix, never a JSONDecodeError traceback.
    try:
        data = json.loads(args.input) if args.input else {}
    except ValueError as exc:
        print(f"Error: --input must be JSON, for example "
              f'\'{{"name": "Ada"}}\' ({exc}).', file=sys.stderr)
        return 2
    if not isinstance(data, dict):
        print('Error: --input must be a JSON object, for example '
              '\'{"name": "Ada"}\'.', file=sys.stderr)
        return 2
    _print_json(_client(args).run_workflow(args.workflow_id, data, args.idempotency_key))
    return 0


def cmd_knowledge_retrieve(args) -> int:
    _print_json(_client(args).retrieve(args.query, args.top_k))
    return 0


def cmd_media_jobs(args) -> int:
    _print_json(_client(args).list_media_jobs())
    return 0


def cmd_media_create(args) -> int:
    kwargs: dict = {}
    if args.text:
        kwargs["text"] = args.text
    if args.prompt:
        kwargs["prompt"] = args.prompt
    if args.media_id:
        kwargs["media_id"] = args.media_id
    _print_json(_client(args).create_media_job(args.kind, **kwargs))
    return 0


def cmd_runs_list(args) -> int:
    _print_json(_client(args).list_runs())
    return 0


def backup_zip(db_path: Path, uploads_dir: Path, output: Path) -> Path:
    """Consistent SQLite copy + uploads tree into a zip.

    KF-08: the online-backup API includes committed WAL rows; the
    snapshot is switched out of WAL mode so the zipped database is
    one self-contained file, and a stale temp database/WAL from a
    crashed earlier backup is removed first so it can never be
    replayed into the new snapshot."""
    if not db_path.exists():
        raise SystemExit(f"Database not found: {db_path}")
    tmp_db = output.with_suffix(".tmp.db")
    for stale in (tmp_db, Path(str(tmp_db) + "-wal"),
                  Path(str(tmp_db) + "-shm"),
                  Path(str(tmp_db) + "-journal")):
        stale.unlink(missing_ok=True)
    src = sqlite3.connect(f"{db_path.resolve().as_uri()}?mode=ro",
                          uri=True, timeout=30)
    try:
        dst = sqlite3.connect(str(tmp_db), timeout=30)
        try:
            src.backup(dst)
            dst.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            dst.execute("PRAGMA journal_mode=DELETE")
        finally:
            dst.close()
    finally:
        src.close()
    try:
        with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.write(tmp_db, arcname="sangam.db")
            if uploads_dir.exists():
                for path in sorted(uploads_dir.rglob("*")):
                    if path.is_file():
                        zf.write(path, arcname=str(Path("uploads") / path.relative_to(uploads_dir)))
    finally:
        for tmp in (tmp_db, Path(str(tmp_db) + "-wal"),
                    Path(str(tmp_db) + "-shm"),
                    Path(str(tmp_db) + "-journal")):
            tmp.unlink(missing_ok=True)
    return output


# FIX22-SEC: a backup zip is a file someone may hand you, not
# trusted input. extractall wrote EVERY member into the data
# directory (a crafted zip could drop config/keys beside the
# database, where only sangam.db/uploads had .bak copies) with no
# member or size bound (zip bomb fills the disk). Restore now
# accepts only what backup_zip writes — sangam.db plus uploads/**
# — refuses absolute/parent/backslash/symlink members, streams
# with an actual-byte cap into a staging dir, and only then swaps
# the database + uploads into place, so a bad zip changes nothing.
_RESTORE_MAX_MEMBERS = 100_000
_RESTORE_MAX_BYTES = 16 * 1024 * 1024 * 1024


def _restore_member_ok(name: str) -> bool:
    if not name or "\\" in name or name.startswith("/"):
        return False
    parts = name.split("/")
    if any(part in ("", ".", "..") for part in parts[:-1]):
        return False
    if name == "sangam.db":
        return True
    if name.endswith("/"):  # directory entry inside uploads/
        parts = parts[:-1]
        return (len(parts) >= 1 and parts[0] == "uploads"
                and all(p not in ("", ".", "..") for p in parts))
    return (len(parts) >= 2 and parts[0] == "uploads"
            and parts[-1] not in ("", ".", ".."))


def restore_zip(backup: Path, data_dir: Path) -> None:
    """Replace a data directory's database + uploads from a backup zip.

    The zip must contain sangam.db and only sangam.db + uploads/**
    members (exactly what backup_zip writes). Existing files are
    moved aside to *.bak before replacement, so a failed restore
    is recoverable; a refused/corrupt zip changes nothing.
    """
    if not backup.exists():
        raise SystemExit(f"Backup not found: {backup}")
    import stat as _stat
    import tempfile

    with zipfile.ZipFile(backup) as zf:
        members = zf.infolist()
        names = [m.filename for m in members]
        if "sangam.db" not in names:
            raise SystemExit("Backup is invalid: no sangam.db inside")
        if len(members) > _RESTORE_MAX_MEMBERS:
            raise SystemExit(
                f"Backup is invalid: too many files "
                f"({len(members)}; at most {_RESTORE_MAX_MEMBERS})")
        if len(set(names)) != len(names):
            raise SystemExit("Backup is invalid: duplicate file names")
        for member in members:
            if not _restore_member_ok(member.filename):
                raise SystemExit(
                    "Backup is invalid: unexpected file "
                    f"{member.filename!r} (only sangam.db and "
                    "uploads/ belong in a Sangam backup)")
            mode = member.external_attr >> 16
            if mode and _stat.S_ISLNK(mode):
                raise SystemExit(
                    "Backup is invalid: link member "
                    f"{member.filename!r} is refused")
        declared = sum(m.file_size for m in members)
        if declared > _RESTORE_MAX_BYTES:
            raise SystemExit(
                "Backup is invalid: expands to more than "
                f"{_RESTORE_MAX_BYTES // (1024 ** 3)} GB; "
                "refusing to extract it")
        data_dir.mkdir(parents=True, exist_ok=True)
        staging = Path(tempfile.mkdtemp(
            prefix=".restore-staging-", dir=data_dir))
        try:
            extracted = 0
            for member in members:
                if member.is_dir():
                    continue
                target = staging / member.filename
                target.parent.mkdir(parents=True, exist_ok=True)
                try:
                    with zf.open(member) as source, \
                            target.open("wb") as sink:
                        while True:
                            chunk = source.read(256 * 1024)
                            if not chunk:
                                break
                            extracted += len(chunk)
                            if extracted > _RESTORE_MAX_BYTES:
                                raise SystemExit(
                                    "Backup is invalid: expands to "
                                    "more than "
                                    f"{_RESTORE_MAX_BYTES // (1024 ** 3)}"
                                    " GB; refusing to extract it")
                            sink.write(chunk)
                except (zipfile.BadZipFile, RuntimeError) as exc:
                    raise SystemExit(
                        "Backup is invalid: "
                        f"{member.filename!r} is unreadable: {exc}"
                    ) from exc
            db_target = data_dir / "sangam.db"
            if db_target.exists():
                shutil.move(str(db_target), str(db_target) + ".bak")
            # KF-08: the old database's WAL sidecars move aside
            # with it. Left beside the restored file, a stale
            # -wal is replayed over it on next open and the old
            # data silently replaces the restored data.
            for suffix in ("-wal", "-shm", "-journal"):
                sidecar = Path(str(db_target) + suffix)
                if sidecar.exists():
                    shutil.move(str(sidecar), str(sidecar) + ".bak")
            uploads_target = data_dir / "uploads"
            if uploads_target.exists():
                shutil.move(str(uploads_target),
                            str(uploads_target) + ".bak")
            shutil.move(str(staging / "sangam.db"), str(db_target))
            staged_uploads = staging / "uploads"
            if staged_uploads.exists():
                shutil.move(str(staged_uploads), str(uploads_target))
        finally:
            shutil.rmtree(staging, ignore_errors=True)


def cmd_backup(args) -> int:
    out = backup_zip(Path(args.db), Path(args.uploads), Path(args.output))
    print(f"Backup written: {out}")
    return 0


def cmd_migrate_project(args) -> int:
    """Migrate a project snapshot file to the current version (SG-0169).

    Reads a v1/v2 snapshot, writes the v2 shape. Refuses an unknown or
    missing version rather than guessing. The migration is a shape
    upgrade; deep validation still happens at POST /projects/import.
    """
    from backend.schema_migration import migrate_project_snapshot

    try:
        data = json.loads(Path(args.input).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        print(f"Error: cannot read a project snapshot from {args.input}: {exc}",
              file=sys.stderr)
        return 2
    try:
        migrated, report = migrate_project_snapshot(data)
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    Path(args.output).write_text(json.dumps(migrated, indent=1), encoding="utf-8")
    print(f"Migrated project snapshot v{report['from_version']} -> "
          f"v{report['to_version']}: {args.output}")
    return 0


def cmd_restore(args) -> int:
    if not args.confirm:
        print("Refusing: pass --confirm to restore (stop the server first).")
        return 2
    restore_zip(Path(args.backup), Path(args.data_dir))
    print(f"Restored into {args.data_dir} (previous files kept as *.bak). Restart the server.")
    return 0


# ------------------------------------------------- P8-MISC-1 CLI depth
# Chat/models/notify/doctor/gate/rpc/interactive against a running
# Sangam with a personal API token (SANGAM_TOKEN; chat scope to
# chat, notify scope to notify). Print mode is the default; --json
# is machine-readable; rpc is JSON-lines; interactive is a plain
# REPL with slash commands and a resumable session file. No TUI
# framework, no packaging — this file run with Python is the shape.

def _session_path(args) -> Path:
    return Path(getattr(args, "session", None)
                or os.environ.get("SANGAM_CLI_SESSION")
                or Path.home() / ".sangam-cli-session.json")


def _load_session(args) -> dict:
    path = _session_path(args)
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and isinstance(data.get("messages"), list):
                return data
        except ValueError:
            pass
    return {"model": "auto", "effort": None, "messages": []}


def _save_session(args, session: dict) -> None:
    path = _session_path(args)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(session), encoding="utf-8")


def cmd_chat(args) -> int:
    prompt = args.prompt or sys.stdin.read().strip()
    if not prompt:
        print("Error: give a prompt or pipe one on stdin.", file=sys.stderr)
        return 2
    session = _load_session(args) if args.resume else {
        "model": args.model, "effort": args.effort, "messages": []}
    model = args.model or session.get("model") or "auto"
    effort = args.effort or session.get("effort")
    messages = list(session.get("messages") or []) + [
        {"role": "user", "content": prompt}]
    result = _client(args).chat(prompt, model=model, messages=messages,
                                effort=effort, seed=args.seed,
                                temperature=args.temperature)
    if args.resume or args.save_session:
        session.update(model=model, effort=effort,
                       messages=messages + [
                           {"role": "assistant", "content": result["text"]}])
        _save_session(args, session)
    if args.json:
        _print_json({"text": result["text"], "model": result["model"],
                     "usage": result["usage"]})
    else:
        print(result["text"])
    return 0


def cmd_models(args) -> int:
    models = _client(args).models()
    if args.json:
        _print_json(models)
    else:
        for m in models:
            print(m.get("id") if isinstance(m, dict) else m)
        if not models:
            print("No models available. Add a provider key or start "
                  "a local model in Sangam.")
    return 0


def cmd_notify(args) -> int:
    result = _client(args).notify(args.title, message=args.message,
                                  priority=args.priority)
    _print_json(result) if args.json else print(
        f"Notification sent (id {result.get('id')}).")
    return 0


def cmd_doctor(args) -> int:
    """Doctor: --live probes the running server; --fix applies only
    safe local fixes (session dir/file), never server mutation."""
    fixes = []
    if args.fix:
        path = _session_path(args)
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            if path.exists():
                try:
                    json.loads(path.read_text(encoding="utf-8"))
                except ValueError:
                    path.rename(str(path) + ".bak")
                    fixes.append(f"Moved corrupt session file to {path}.bak")
            if not fixes:
                fixes.append("Session file is healthy; nothing to fix locally.")
        except OSError as exc:
            fixes.append(f"Could not fix session file: {exc}")
    report: dict = {"fixes": fixes}
    if args.live or not args.fix:
        client = _client(args)
        try:
            report["health"] = client.health()
        except Exception as exc:  # noqa: BLE001
            report["health"] = {"ok": False, "error": str(exc)[:300]}
        try:
            report["doctor"] = client.doctor()
        except SangamError as exc:
            report["doctor"] = {"status": "unreachable", "error": str(exc)[:300]}
    if args.json:
        _print_json(report)
    else:
        for fix in fixes:
            print(f"fix: {fix}")
        doctor = report.get("doctor") or {}
        print(f"health: {report.get('health')}")
        print(f"doctor: {doctor.get('status', 'not checked')}")
        for check in doctor.get("checks") or []:
            if check.get("status") != "ok":
                print(f"  {check.get('name')}: {check.get('status')} "
                      f"{check.get('detail', '')} "
                      f"{check.get('fix_hint') or ''}")
    doctor = report.get("doctor") or {}
    return 0 if doctor.get("status") in ("ok", "warn", None) and \
        report.get("health", {}).get("ok", True) is not False else 1


def cmd_gate(args) -> int:
    checks = tuple(c.strip() for c in args.checks.split(",") if c.strip())
    result = _client(args).gate(checks)
    if args.json:
        _print_json(result)
    else:
        for check in result["checks"]:
            print(f"{'PASS' if check['ok'] else 'FAIL'} "
                  f"{check['check']}: {check['detail']}")
    return 0 if result["ok"] else 1


def cmd_rpc(args) -> int:
    """JSON-lines RPC: one {"method": "chat|models|health|notify",
    "params": {...}, "id": ...} per stdin line, one JSON reply per
    stdout line. Errors are replies, never tracebacks."""
    client = _client(args)
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
            method = req.get("method")
            params = req.get("params") or {}
            if method == "chat":
                result = client.chat(params.get("prompt", ""),
                                     model=params.get("model", "auto"),
                                     effort=params.get("effort"))
                result = {"text": result["text"], "model": result["model"]}
            elif method == "models":
                result = client.models()
            elif method == "health":
                result = client.health()
            elif method == "notify":
                result = client.notify(params.get("title", ""),
                                       message=params.get("message", ""))
            else:
                raise ValueError(f"Unknown method {method!r}")
            reply = {"id": req.get("id"), "result": result}
        except Exception as exc:  # noqa: BLE001
            reply = {"id": None, "error": str(exc)[:300]}
            try:
                reply["id"] = json.loads(line).get("id")
            except ValueError:
                pass
        print(json.dumps(reply), flush=True)
    return 0


def cmd_interactive(args) -> int:
    """Plain REPL: chat with slash commands (/model, /effort,
    /models, /clear, /exit). Session resumes from the session file
    unless --new. Permission/model/effort pickers are slash commands
    here — the honest terminal shape without a TUI framework."""
    client = _client(args)
    session = {"model": args.model or "auto", "effort": args.effort,
               "messages": []} if args.new else _load_session(args)
    if args.model:
        session["model"] = args.model
    print("Sangam CLI — /model <id>, /effort <level>, /models, "
          "/clear, /exit")
    while True:
        try:
            line = input("you> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if not line:
            continue
        if line in ("/exit", "/quit"):
            break
        if line == "/clear":
            session["messages"] = []
            _save_session(args, session)
            print("History cleared.")
            continue
        if line == "/models":
            for m in client.models():
                print(" ", m.get("id") if isinstance(m, dict) else m)
            continue
        if line.startswith("/model "):
            session["model"] = line.split(None, 1)[1].strip()
            _save_session(args, session)
            print(f"Model: {session['model']}")
            continue
        if line.startswith("/effort "):
            session["effort"] = line.split(None, 1)[1].strip() or None
            _save_session(args, session)
            print(f"Effort: {session['effort']}")
            continue
        messages = list(session["messages"]) + [
            {"role": "user", "content": line}]
        try:
            result = client.chat(line, model=session.get("model") or "auto",
                                 messages=messages,
                                 effort=session.get("effort"))
        except SangamError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            continue
        print(result["text"])
        session["messages"] = messages + [
            {"role": "assistant", "content": result["text"]}]
        _save_session(args, session)
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="sangam")
    p.add_argument("--url", default=os.environ.get("SANGAM_URL", "http://127.0.0.1:8001"))
    p.add_argument("--token", default=os.environ.get("SANGAM_TOKEN", ""))
    sub = p.add_subparsers(dest="command", required=True)

    health = sub.add_parser("health")
    health.add_argument("--json", action="store_true")
    health.set_defaults(func=cmd_health)

    wf = sub.add_parser("workflows").add_subparsers(dest="wf_cmd", required=True)
    wf_list = wf.add_parser("list")
    wf_list.add_argument("--json", action="store_true")
    wf_list.set_defaults(func=cmd_workflows_list)
    run = wf.add_parser("run")
    run.add_argument("workflow_id")
    run.add_argument("--input", default="{}")
    run.add_argument("--idempotency-key", default=None)
    run.add_argument("--json", action="store_true")
    run.set_defaults(func=cmd_workflows_run)

    kn = sub.add_parser("knowledge").add_subparsers(dest="kn_cmd", required=True)
    ret = kn.add_parser("retrieve")
    ret.add_argument("query")
    ret.add_argument("--top-k", type=int, default=5)
    ret.add_argument("--json", action="store_true")
    ret.set_defaults(func=cmd_knowledge_retrieve)

    md = sub.add_parser("media").add_subparsers(dest="md_cmd", required=True)
    jobs = md.add_parser("jobs")
    jobs.add_argument("--json", action="store_true")
    jobs.set_defaults(func=cmd_media_jobs)
    create = md.add_parser("create")
    create.add_argument("kind")
    create.add_argument("--text", default=None)
    create.add_argument("--prompt", default=None)
    create.add_argument("--media-id", default=None)
    create.add_argument("--json", action="store_true")
    create.set_defaults(func=cmd_media_create)

    runs = sub.add_parser("runs").add_subparsers(dest="runs_cmd", required=True)
    runs_list = runs.add_parser("list")
    runs_list.add_argument("--json", action="store_true")
    runs_list.set_defaults(func=cmd_runs_list)

    bk = sub.add_parser("backup")
    bk.add_argument("output")
    bk.add_argument("--db", default="mainfiles/sangam.db")
    bk.add_argument("--uploads", default="mainfiles/uploads")
    bk.set_defaults(func=cmd_backup)

    rs = sub.add_parser("restore")
    rs.add_argument("backup")
    rs.add_argument("--data-dir", required=True)
    rs.add_argument("--confirm", action="store_true")
    rs.set_defaults(func=cmd_restore)

    mg = sub.add_parser("migrate-project")
    mg.add_argument("input")
    mg.add_argument("output")
    mg.set_defaults(func=cmd_migrate_project)

    # P8-MISC-1 CLI depth (PAT auth via SANGAM_TOKEN).
    chat = sub.add_parser("chat", help="Send one message (print mode)")
    chat.add_argument("prompt", nargs="?", default="")
    chat.add_argument("--model", default=None)
    chat.add_argument("--effort", default=None)
    chat.add_argument("--temperature", type=float, default=None)
    chat.add_argument("--seed", type=int, default=None)
    chat.add_argument("--json", action="store_true")
    chat.add_argument("--resume", action="store_true")
    chat.add_argument("--save-session", action="store_true")
    chat.add_argument("--session", default=None)
    chat.set_defaults(func=cmd_chat)

    models = sub.add_parser("models", help="List gateway models")
    models.add_argument("--json", action="store_true")
    models.set_defaults(func=cmd_models)

    notify = sub.add_parser("notify", help="Send a notification to Sangam")
    notify.add_argument("title")
    notify.add_argument("--message", default="")
    notify.add_argument("--priority", type=int, default=5)
    notify.add_argument("--json", action="store_true")
    notify.set_defaults(func=cmd_notify)

    doctor = sub.add_parser("doctor", help="Check Sangam health")
    doctor.add_argument("--live", action="store_true")
    doctor.add_argument("--fix", action="store_true")
    doctor.add_argument("--json", action="store_true")
    doctor.add_argument("--session", default=None)
    doctor.set_defaults(func=cmd_doctor)

    gate = sub.add_parser("gate", help="CI gate: exit non-zero on failure")
    gate.add_argument("--checks", default="health,doctor")
    gate.add_argument("--json", action="store_true")
    gate.set_defaults(func=cmd_gate)

    sub.add_parser("rpc", help="JSON-lines RPC on stdin/stdout").set_defaults(
        func=cmd_rpc)

    repl = sub.add_parser("interactive", help="Interactive chat REPL")
    repl.add_argument("--model", default=None)
    repl.add_argument("--effort", default=None)
    repl.add_argument("--new", action="store_true")
    repl.add_argument("--session", default=None)
    repl.set_defaults(func=cmd_interactive)
    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except SangamError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
