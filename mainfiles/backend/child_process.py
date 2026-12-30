"""child_process.py — honest child-process basics (SAFE-0 14a).

Code that Sangam runs for the model or the owner (``execute_code``,
``run_bash``, Run file, verify/worktree/security runners) is NOT in
an OS sandbox: it runs as the signed-in user and can reach whatever
that user can reach. The approval gate and plain labelling are the
control; this module only makes the mechanics truthful and bounded:

* **Secret-scrubbed environment** — an allowlist, not a denylist.
  Provider keys, tokens and Sangam's own settings live in the parent
  environment and must never ride into a child the model wrote.
  Only locale/path/toolchain variables a normal program needs pass.
* **Process-group kill on timeout/cancel** — the child starts in
  its own session/group (POSIX) or process group (Windows) and the
  whole tree is killed, so a timed-out command cannot leave a
  grandchild running behind Sangam's back.
* **Bounded output** — stdout/stderr are read with a byte cap and
  the rest is drained and discarded, so a program printing forever
  cannot grow Sangam's memory without bound. Truncation is reported,
  never silent.
"""
from __future__ import annotations

import asyncio
import os
import signal
import subprocess
import threading
from dataclasses import dataclass
from typing import Any

from .python_child import no_window_kwargs

# Variables a normal child program legitimately needs. Anything not
# listed here — every *_KEY/*_TOKEN/*_SECRET, DATABASE_URL, proxy
# URLs that may embed credentials, SANGAM_* settings — stays in the
# parent. Toolchain homes are paths, not secrets.
_ENV_ALLOWLIST = frozenset({
    "PATH", "HOME", "USER", "LOGNAME", "SHELL", "TERM", "TZ",
    "LANG", "LANGUAGE", "LC_ALL", "LC_CTYPE", "LC_MESSAGES",
    "TMPDIR", "TEMP", "TMP",
    # Windows process basics (no secrets; python/node need these).
    "SystemRoot", "WINDIR", "SYSTEMDRIVE", "COMSPEC", "PATHEXT",
    "USERPROFILE", "APPDATA", "LOCALAPPDATA", "PROGRAMDATA",
    "NUMBER_OF_PROCESSORS", "PROCESSOR_ARCHITECTURE",
    # Toolchain locations / modes (paths and plain modes only).
    "JAVA_HOME", "GOPATH", "GOROOT", "CARGO_HOME", "RUSTUP_HOME",
    "DOTNET_ROOT", "ANDROID_HOME", "ANDROID_SDK_ROOT",
    "VIRTUAL_ENV", "CONDA_PREFIX", "NODE_ENV", "PYTHONIOENCODING",
})

DEFAULT_OUTPUT_CAP_BYTES = 64 * 1024


def scrubbed_child_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    """Allowlisted child environment; ``extra`` is caller-set only.

    ``extra`` values are written by Sangam code, never copied from
    the parent environment, so they cannot smuggle a parent secret.
    """
    env = {k: os.environ[k] for k in _ENV_ALLOWLIST if k in os.environ}
    env.setdefault("PYTHONDONTWRITEBYTECODE", "1")
    if extra:
        env.update({str(k): str(v) for k, v in extra.items()})
    return env


def group_spawn_kwargs() -> dict[str, Any]:
    """Spawn kwargs putting the child in its own killable group."""
    if os.name == "posix":
        return {"start_new_session": True}
    if os.name == "nt":  # pragma: no cover - Windows only
        flags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x200)
        flags |= getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
        return {"creationflags": flags}
    return no_window_kwargs()


def kill_process_tree(proc: Any) -> None:
    """Kill a sync child and everything it spawned (best effort)."""
    if proc is None or proc.poll() is not None:
        return
    if os.name == "posix":
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
            return
        except (ProcessLookupError, PermissionError, OSError):
            pass
    elif os.name == "nt":  # pragma: no cover - Windows only
        try:
            subprocess.run(
                ["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                capture_output=True, timeout=10, check=False,
                **no_window_kwargs())
            return
        except (OSError, subprocess.TimeoutExpired):
            pass
    try:
        proc.kill()
    except (ProcessLookupError, PermissionError, OSError):
        pass


async def kill_async_process_tree(proc: Any) -> None:
    """Kill an asyncio child and its whole group (best effort)."""
    if proc is None or proc.returncode is not None:
        return
    if os.name == "posix":
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
        except (ProcessLookupError, PermissionError, OSError):
            try:
                proc.kill()
            except (ProcessLookupError, PermissionError, OSError):
                pass
    elif os.name == "nt":  # pragma: no cover - Windows only
        try:
            killer = await asyncio.create_subprocess_exec(
                "taskkill", "/PID", str(proc.pid), "/T", "/F",
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL, **no_window_kwargs())
            await asyncio.wait_for(killer.wait(), timeout=10)
        except (OSError, TimeoutError):
            try:
                proc.kill()
            except (ProcessLookupError, PermissionError, OSError):
                pass
    else:  # pragma: no cover
        try:
            proc.kill()
        except (ProcessLookupError, PermissionError, OSError):
            pass
    try:
        await asyncio.wait_for(proc.wait(), timeout=5)
    except TimeoutError:  # pragma: no cover - SIGKILL already sent
        pass


@dataclass
class CappedResult:
    stdout: bytes = b""
    stderr: bytes = b""
    returncode: int | None = None
    timed_out: bool = False
    stdout_truncated: bool = False
    stderr_truncated: bool = False

    @property
    def truncated(self) -> bool:
        return self.stdout_truncated or self.stderr_truncated

    def stdout_text(self) -> str:
        return self.stdout.decode("utf-8", "replace")

    def stderr_text(self) -> str:
        return self.stderr.decode("utf-8", "replace")


def _drain_capped_live(stream, cap: int, sink: dict, key: str) -> None:
    """Drain one pipe keeping only ``cap`` bytes; publish as we go so
    a grandchild holding the pipe open cannot lose what was read."""
    kept = bytearray()
    truncated = False
    sink[key] = (b"", False)
    try:
        while True:
            chunk = stream.read(8192)
            if not chunk:
                break
            if len(kept) < cap:
                room = cap - len(kept)
                kept += chunk[:room]
                truncated = truncated or len(chunk) > room
            else:
                truncated = True
            sink[key] = (bytes(kept), truncated)
    except (OSError, ValueError):
        pass
    sink[key] = (bytes(kept), truncated)


def run_capped_sync(argv: list[str] | str, *, cwd: str | None = None,
                    env: dict[str, str] | None = None,
                    timeout: float = 60.0,
                    cap_bytes: int = DEFAULT_OUTPUT_CAP_BYTES,
                    shell: bool = False) -> CappedResult:
    """Run a child with scrubbed env, group kill and capped output.

    ``env=None`` means the scrubbed allowlist environment — never the
    parent's. Raises ``OSError`` only when the child cannot start.
    """
    proc = subprocess.Popen(
        argv, shell=shell, cwd=cwd,
        env=scrubbed_child_env() if env is None else env,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        **group_spawn_kwargs())
    sink: dict[str, tuple[bytes, bool]] = {}
    threads = [
        threading.Thread(target=_drain_capped_live,
                         args=(proc.stdout, cap_bytes, sink, "out"),
                         daemon=True),
        threading.Thread(target=_drain_capped_live,
                         args=(proc.stderr, cap_bytes, sink, "err"),
                         daemon=True),
    ]
    for thread in threads:
        thread.start()
    timed_out = False
    try:
        proc.wait(timeout=max(0.1, float(timeout)))
    except subprocess.TimeoutExpired:
        timed_out = True
        kill_process_tree(proc)
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:  # pragma: no cover
            pass
    except BaseException:
        kill_process_tree(proc)
        raise
    for thread in threads:
        thread.join(timeout=2)
    out, out_trunc = sink.get("out", (b"", False))
    err, err_trunc = sink.get("err", (b"", False))
    return CappedResult(
        stdout=out, stderr=err,
        returncode=None if timed_out else proc.returncode,
        timed_out=timed_out,
        stdout_truncated=out_trunc, stderr_truncated=err_trunc)


async def _read_capped_async(stream, cap: int, sink: dict,
                             key: str, keep_tail: bool = False) -> None:
    kept = bytearray()
    truncated = False
    sink[key] = (b"", False)
    if stream is None:
        return
    while True:
        chunk = await stream.read(8192)
        if not chunk:
            break
        if keep_tail:
            kept += chunk
            if len(kept) > cap:
                del kept[:len(kept) - cap]
                truncated = True
        elif len(kept) < cap:
            room = cap - len(kept)
            kept += chunk[:room]
            truncated = truncated or len(chunk) > room
        else:
            truncated = True
        sink[key] = (bytes(kept), truncated)


async def run_capped_async(argv: list[str] | str, *,
                           cwd: str | None = None,
                           env: dict[str, str] | None = None,
                           timeout: float = 60.0,
                           cap_bytes: int = DEFAULT_OUTPUT_CAP_BYTES,
                           shell: bool = False,
                           keep_tail: bool = False,
                           merge_stderr: bool = False) -> CappedResult:
    """Async twin of :func:`run_capped_sync` (same guarantees).

    Cancellation kills the whole process group before re-raising, so
    Stop never leaves the child's children running.
    """
    spawn_env = scrubbed_child_env() if env is None else env
    stderr_target = (asyncio.subprocess.STDOUT if merge_stderr
                     else asyncio.subprocess.PIPE)
    if shell:
        proc = await asyncio.create_subprocess_shell(
            str(argv), cwd=cwd, env=spawn_env,
            stdout=asyncio.subprocess.PIPE,
            stderr=stderr_target, **group_spawn_kwargs())
    else:
        proc = await asyncio.create_subprocess_exec(
            *[str(a) for a in argv], cwd=cwd, env=spawn_env,
            stdout=asyncio.subprocess.PIPE,
            stderr=stderr_target, **group_spawn_kwargs())
    sink: dict[str, tuple[bytes, bool]] = {}
    readers = [
        asyncio.ensure_future(
            _read_capped_async(proc.stdout, cap_bytes, sink, "out", keep_tail)),
        asyncio.ensure_future(
            _read_capped_async(proc.stderr, cap_bytes, sink, "err", keep_tail)),
    ]
    timed_out = False
    try:
        await asyncio.wait_for(proc.wait(), timeout=max(0.1, float(timeout)))
    except TimeoutError:
        timed_out = True
        await kill_async_process_tree(proc)
    except BaseException:
        await kill_async_process_tree(proc)
        for reader in readers:
            reader.cancel()
        raise
    try:
        await asyncio.wait_for(asyncio.gather(*readers), timeout=2)
    except TimeoutError:  # pipes held by an escaped grandchild:
        for reader in readers:  # keep what was read, say truncated
            reader.cancel()
    out, out_trunc = sink.get("out", (b"", False))
    err, err_trunc = sink.get("err", (b"", False))
    return CappedResult(
        stdout=out, stderr=err,
        returncode=None if timed_out else proc.returncode,
        timed_out=timed_out,
        stdout_truncated=out_trunc, stderr_truncated=err_trunc)
