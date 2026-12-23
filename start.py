from __future__ import annotations

import base64
import hashlib
import os
import re
import shutil
import signal
import subprocess
import sys
import time
import webbrowser
from pathlib import Path

# ──────────────────────────────────────────────────────────────────────────────
# Early check for Windows AppLocker / Application Control blocking pandas DLLs
# This gives a clear message instead of a cryptic traceback.
# P6-D: Windows-only. AppLocker does not exist elsewhere, and importing
# pandas in the launcher cost ~1.0 s and ~57 MB RSS on every start — the
# launcher process stays resident for the whole session, so that memory
# was held idle on Linux/macOS for a check that can never fire there.
# Windows behaviour is unchanged.
# ──────────────────────────────────────────────────────────────────────────────
try:
    if os.name == "nt":
        import pandas  # noqa: F401
except ImportError:
    # Not installed yet - will be handled by pip install
    pass
except OSError as e:
    if "Application Control policy" in str(e) or "blocked this file" in str(e):
        border = "=" * 70
        print(f"\n{border}", file=sys.stderr)
        print("  BLOCKED: Windows AppLocker / Application Control Policy", file=sys.stderr)
        print(f"  {e}", file=sys.stderr)
        print(border, file=sys.stderr)
        print("  This folder path is restricted by your organization's security policy.", file=sys.stderr)
        print("  The code is fine — the OS is preventing pandas DLLs from loading here.", file=sys.stderr)
        print("", file=sys.stderr)
        print("  SOLUTION: Clone/run from a NON-RESTRICTED path:", file=sys.stderr)
        print("    git clone https://github.com/keshria-hacker/sangam.git", file=sys.stderr)
        print("    cd sangam", file=sys.stderr)
        print("    python start.py", file=sys.stderr)
        print("", file=sys.stderr)
        print("  Or ask IT to whitelist this path in AppLocker.", file=sys.stderr)
        print(f"{border}\n", file=sys.stderr)
        sys.exit(1)
    # Re-raise other OSErrors
    raise

try:
    import psutil
except Exception:  # pragma: no cover - optional dependency
    psutil = None

# Ports the launcher binds. Listed here so a stale listener from a previous
# run (or a crashed instance) can be cleared before we start, instead of the
# backend failing with "[WinError 10048] only one usage of each socket
# address is normally permitted".
BACKEND_PORT = 8001
FRONTEND_PORT = 5500

ROOT = Path(__file__).resolve().parent
BACKEND_DIR = ROOT / "mainfiles" / "backend"
FRONTEND_DIR = ROOT / "mainfiles" / "frontend"
VENV_DIR = ROOT / "venv"
REQ_FILE = ROOT / "requirements.txt"
ENV_FILE = ROOT / ".env"
ENV_EXAMPLE = ROOT / ".env.example"
REQUIREMENTS_MARKER = VENV_DIR / ".requirements.sha256"
# Default browser-mode database (backend/config.py). Only used to
# warn honestly when a NEW MASTER_KEY is generated over old data.
DB_FILE = ROOT / "mainfiles" / "history" / "sangam.db"


# ── helpers ──────────────────────────────────────────────────────────────

def _print_error(msg: str, detail: str = "") -> None:
    """Print a clearly visible error banner."""
    border = "=" * 60
    print(f"\n{chr(27)}[91m{border}", file=sys.stderr)
    print(f"  ERROR: {msg}", file=sys.stderr)
    if detail:
        for line in detail.strip().splitlines():
            print(f"  | {line}", file=sys.stderr)
    print(f"{border}{chr(27)}[0m\n", file=sys.stderr)


def get_python_executable() -> str:
    if os.name == "nt":
        return str(VENV_DIR / "Scripts" / "python.exe")
    return str(VENV_DIR / "bin" / "python")


def _listener_pids(port: int) -> set[int]:
    """PIDs listening on *port* (best effort; empty when unknown)."""
    pids: set[int] = set()
    if psutil is not None:
        try:
            connections = psutil.net_connections(kind="tcp")
        except Exception:
            # AccessDenied is common on Windows for other users'
            # processes; an uninspectable socket table must not crash
            # the launcher before Sangam even starts.
            connections = []
        for conn in connections:
            if getattr(conn, "status", None) not in (None, "LISTEN"):
                continue
            if getattr(conn, "laddr", None) and getattr(conn.laddr, "port", None) == port:
                if conn.pid:
                    pids.add(conn.pid)
    elif os.name == "posix" and Path("/proc/net/tcp").exists():
        # P51B116-D: the system Python start.sh runs under usually
        # has no psutil, so a busy port was invisible here and the
        # backend died later with a generic bind error. /proc names
        # the listening socket inode; /proc/<pid>/fd names its owner
        # (own processes at least, which covers a second Sangam).
        inodes = set()
        for table in ("/proc/net/tcp", "/proc/net/tcp6"):
            try:
                lines = Path(table).read_text(
                    encoding="utf-8", errors="replace").splitlines()[1:]
            except OSError:
                continue
            for line in lines:
                parts = line.split()
                if len(parts) < 10 or parts[3] != "0A":  # LISTEN
                    continue
                try:
                    if int(parts[1].rsplit(":", 1)[1], 16) == port:
                        inodes.add(parts[9])
                except (ValueError, IndexError):
                    continue
        if inodes:
            for proc_dir in Path("/proc").iterdir():
                if not proc_dir.name.isdigit():
                    continue
                try:
                    fds = list((proc_dir / "fd").iterdir())
                except OSError:
                    continue
                for fd in fds:
                    try:
                        target = os.readlink(fd)
                    except OSError:
                        continue
                    if target.startswith("socket:[") and \
                            target[8:-1] in inodes:
                        pids.add(int(proc_dir.name))
                        break
    elif os.name == "nt":
        # netstat -ano: last column is the PID.
        try:
            out = subprocess.run(
                ["netstat", "-ano", "-p", "TCP"],
                capture_output=True, text=True, timeout=15,
            ).stdout
        except Exception:
            out = ""
        for line in out.splitlines():
            parts = line.split()
            if len(parts) >= 5 and parts[1].endswith(f":{port}") and parts[3] == "LISTENING":
                try:
                    pids.add(int(parts[4]))
                except ValueError:
                    pass
    pids.discard(os.getpid())
    return pids


def _process_cmdline(pid: int) -> str:
    """Command line of *pid*, or "" when it cannot be read."""
    if psutil is not None:
        try:
            return " ".join(psutil.Process(pid).cmdline())
        except Exception:
            return ""
    if os.name == "nt":
        # The launcher runs under the system Python, which may not
        # have psutil (it is only in the venv). PowerShell ships with
        # Windows and can name the process holding the port.
        try:
            out = subprocess.run(
                ["powershell", "-NoProfile", "-Command",
                 f"(Get-CimInstance Win32_Process -Filter 'ProcessId={pid}')"
                 ".CommandLine"],
                capture_output=True, text=True, timeout=20,
            ).stdout
            return out.strip()
        except Exception:
            return ""
    try:
        return Path(f"/proc/{pid}/cmdline").read_bytes().replace(
            b"\x00", b" ").decode(errors="replace")
    except Exception:
        return ""


def _is_sangam_process(pid: int) -> bool:
    """True only when *pid* is THIS copy's Sangam server.

    WB-STARTUP: the old free_port killed ANY process holding 8001 /
    5500. P51B116-D (probed): it still killed a foreign project
    whose command line merely contained ``backend.main``, and an
    editor with ``serve_frontend.py`` in a file name. A server this
    launcher started always carries this folder's path (the venv
    interpreter / the frontend script), so require both. Anything
    else is reported plainly and left alone.
    """
    cmdline = _process_cmdline(pid).replace("\\", "/").lower()
    root = str(ROOT).replace("\\", "/").lower()
    return root in cmdline and (
        "backend.main" in cmdline
        or "scripts/serve_frontend.py" in cmdline)


def _classify_listeners(port: int) -> tuple[list, list]:
    """(this copy's Sangam PIDs, foreign PIDs) listening on *port*."""
    sangam, foreign = [], []
    for pid in sorted(_listener_pids(port)):
        if _is_sangam_process(pid):
            sangam.append(pid)
        else:
            foreign.append(pid)
    return sangam, foreign


def free_port(port: int, grace_s: float = 3.0) -> list[int]:
    """Clear a stale Sangam listener on *port*.

    Returns the PIDs still blocking the port afterwards: foreign
    listeners (never killed) and a stale Sangam that did not stop.
    P51B116-D (probed): a stale server ignoring SIGTERM was
    reported as cleared, so the new backend died on bind with a
    generic message. Now the stop is verified, escalated once for
    this copy's own stale server, and reported honestly.
    """
    sangam, foreign = _classify_listeners(port)
    blocked = list(foreign)
    stopping = []
    for pid in sangam:
        try:
            os.kill(pid, signal.SIGTERM)
            stopping.append(pid)
        except Exception:
            blocked.append(pid)
    deadline = time.monotonic() + grace_s
    while stopping and time.monotonic() < deadline:
        still = [pid for pid in stopping
                 if pid in _listener_pids(port)]
        if not still:
            return blocked
        stopping = still
        time.sleep(0.25)
    # Hung stale server of this copy: one firmer stop, re-checking
    # identity first so a reused PID is never killed by mistake.
    for pid in list(stopping):
        if pid in _listener_pids(port) and _is_sangam_process(pid):
            try:
                os.kill(pid, getattr(signal, "SIGKILL",
                                     signal.SIGTERM))
            except Exception:
                pass
    deadline = time.monotonic() + 1.0
    while stopping and time.monotonic() < deadline:
        still = [pid for pid in stopping
                 if pid in _listener_pids(port)]
        if not still:
            return blocked
        stopping = still
        time.sleep(0.25)
    return blocked + [pid for pid in stopping
                      if pid in _listener_pids(port)]


def ensure_virtualenv() -> str:
    # A venv folder can exist without a working interpreter (first
    # setup interrupted, folder copied from another PC, Python
    # upgraded/removed). Re-running venv creation over it repairs the
    # launcher scripts instead of dying later with a bare
    # FileNotFoundError for venv/Scripts/python.exe.
    if not Path(get_python_executable()).exists():
        print("Setting up Sangam's Python environment (first start only)...")
        try:
            subprocess.run([sys.executable, "-m", "venv", str(VENV_DIR)],
                           check=True, cwd=ROOT)
        except Exception as exc:
            _print_error(
                "Could not create Sangam's Python environment.",
                f"{exc}\nCheck that Python 3.11+ is installed from python.org "
                "(not the Microsoft Store stub), then run start again.")
            raise SystemExit(1) from exc
    return get_python_executable()


def _atomic_write_text(path: Path, text: str) -> None:
    """Replace *path* with *text* atomically, preserving its mode.

    FIX10-PERF: .env holds MASTER_KEY and the user's provider keys;
    the old plain write_text truncated it first, so a crash or a
    full disk mid-write destroyed the only copy — and with it every
    encrypted key in the database. Tmp file in the same folder +
    fsync + os.replace: readers and crashes see the old complete
    file or the new one, never a torn one.
    """
    import tempfile

    # P51B95-D: write through a symlinked .env (user moved/shared
    # it) instead of replacing the link and orphaning its target.
    if path.is_symlink() and path.exists():
        try:
            path = path.resolve()
        except (OSError, RuntimeError):
            pass
    try:
        mode = path.stat().st_mode & 0o7777
    except OSError:
        mode = None
    fd, tmp_name = tempfile.mkstemp(
        dir=str(path.parent), prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        if mode is not None:
            try:
                os.chmod(tmp_name, mode)
            except OSError:
                pass
        os.replace(tmp_name, path)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def install_requirements(python_exe: str) -> None:
    try:
        fingerprint = hashlib.sha256(REQ_FILE.read_bytes()).hexdigest()
    except OSError as exc:
        _print_error(
            "Sangam's package list (requirements.txt) could not be read.",
            f"{exc}\nThe Sangam folder looks incomplete — copy or "
            "download it again, keeping your .env and data, then run "
            "start again.")
        raise SystemExit(1) from exc
    # FIX10-PERF: a marker torn by a crash/full disk (or saved in a
    # legacy encoding) used to crash the launcher with a bare
    # UnicodeDecodeError before Sangam even started. An unreadable
    # marker simply means "install again" — pip is idempotent.
    try:
        marker = REQUIREMENTS_MARKER.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        marker = None
    if marker == fingerprint:
        return
    print("Installing Sangam's packages (first start, or after an update)...")
    try:
        subprocess.run([python_exe, "-m", "pip", "install", "--upgrade", "pip"], check=True, cwd=ROOT)
        subprocess.run([python_exe, "-m", "pip", "install", "-r", str(REQ_FILE)], check=True, cwd=ROOT)
    except Exception as exc:
        _print_error(
            "Installing Sangam's packages failed.",
            f"{exc}\nThis step needs an internet connection the first time. "
            "Check the connection, then run start again. Your chats "
            "and settings were not changed; packages may be partly "
            "installed, and running start again finishes the job.")
        raise SystemExit(1) from exc
    try:
        _atomic_write_text(REQUIREMENTS_MARKER, fingerprint)
    except OSError:
        # The packages installed fine; a marker that cannot be
        # written only costs a repeat pip run next start.
        pass


def _decode_env_bytes(raw: bytes) -> tuple[str, bool]:
    """Decode an existing .env; (text, needs UTF-8 rewrite).

    P51B95-D (probed): an old .env saved by Windows Notepad as
    "Unicode" (UTF-16) or PowerShell ``>`` redirection (UTF-16LE)
    was cp1252-rescued into garbage here, so the real MASTER_KEY
    was not recognised, a NEW key was generated, and the file was
    rewritten as mixed garbage — every provider key stored in
    the database became unreadable after the upgrade. A real
    .env never contains NUL bytes, so NULs mean UTF-16 without
    a BOM. cp1252 ("ANSI") still rescues as before: the backend's
    utf-8-sig dotenv read would raise on it. Keep in step with
    desktop/shell.py's copy.
    """
    if raw.startswith((b"\xff\xfe\x00\x00", b"\x00\x00\xfe\xff")):
        return raw.decode("utf-32", errors="replace"), True
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16", errors="replace"), True
    if b"\x00" in raw:
        even = raw[0::2].count(0)
        odd = raw[1::2].count(0)
        if odd > even * 4:
            return raw.decode("utf-16-le", errors="replace"), True
        if even > odd * 4:
            return raw.decode("utf-16-be", errors="replace"), True
        text = raw.decode("utf-8-sig", errors="replace")
        return text.replace("\x00", ""), True
    try:
        return raw.decode("utf-8-sig"), False
    except UnicodeDecodeError:
        return raw.decode("cp1252", errors="replace"), True


def _warn_new_master_key_over_old_data() -> None:
    """Plain warning when a fresh key is made over existing data.

    P51B116-D: losing .env (or its MASTER_KEY line) over an old
    database silently generated a new key; chats survive, but
    provider keys saved under the old key can never be read again
    and nobody was told. Say so, and name the recovery."""
    try:
        if DB_FILE.is_file() and DB_FILE.stat().st_size > 0:
            print("WARNING: Sangam found your existing data, but no "
                  "usable MASTER_KEY, so a new one was made. Your "
                  "chats and settings are still there. Provider API "
                  "keys saved earlier were locked with the old key "
                  "and cannot be read with the new one - add them "
                  "again in Settings. If you still have your old "
                  ".env file, close Sangam, put that .env back in "
                  "this folder, and start again instead.")
    except OSError:
        pass


def ensure_env_file() -> None:
    # P51B108-D: a .env that is a folder, unreadable, or in a
    # read-only folder used to die with a bare traceback before
    # Sangam started. Say what is wrong in plain words instead.
    try:
        _ensure_env_file()
    except OSError as exc:
        _print_error(
            "Sangam's settings file (.env) could not be read or written.",
            f"{exc}\nCheck that .env is a file (not a folder) and that "
            "this Sangam folder can be written to, then run start "
            "again. Do not delete .env if it holds your keys.")
        raise SystemExit(1) from exc


def _ensure_env_file() -> None:
    if not ENV_FILE.exists() and ENV_EXAMPLE.exists():
        shutil.copy2(ENV_EXAMPLE, ENV_FILE)
        print(f"Created {ENV_FILE.name} from {ENV_EXAMPLE.name} - edit it to add your API keys.")

    if not ENV_FILE.exists():
        # P51B108-D: .env.example missing too (incomplete copy)
        # used to return silently with no MASTER_KEY at all, so
        # provider-key encryption was broken with no message.
        if os.environ.get("MASTER_KEY", "").strip():
            print("No .env file found; using the MASTER_KEY from "
                  "the environment.")
            return
        new_key = base64.urlsafe_b64encode(os.urandom(32)).decode()
        _atomic_write_text(
            ENV_FILE,
            "# Created by start.py because .env.example was missing.\n"
            f"MASTER_KEY={new_key}\n")
        print("Created a basic .env with a new MASTER_KEY "
              "(.env.example was missing, so other settings use "
              "their defaults).")
        _warn_new_master_key_over_old_data()
        return

    # Ensure MASTER_KEY has an actual value (not just a present-but-empty line —
    # `.env.example` ships `MASTER_KEY=` on purpose so it's obvious in the file,
    # but an empty value still leaves provider-key encryption broken).
    # P51B95-D: an environment MASTER_KEY no longer returns before
    # the file is read — a legacy-encoded .env still crashes the
    # backend's utf-8-sig dotenv read even when the key itself
    # comes from the environment, so transcode first, then honour
    # the environment key without generating a rival one.
    text, needs_transcode = _decode_env_bytes(ENV_FILE.read_bytes())
    lines = text.splitlines()

    def _master_key_value(line: str) -> str | None:
        """The value of a MASTER_KEY assignment line, else None.

        Accepts the shapes dotenv accepts: optional ``export``,
        spaces around ``=``. Comments are not assignments.
        P51B95-D (probed): ``MASTER_KEY=" "`` and
        ``MASTER_KEY= # fill me`` read as a real key here while
        dotenv reads them empty, leaving encryption silently
        broken; shell.py's parser already knew — same rules now."""
        stripped = line.strip()
        if stripped.startswith("#"):
            return None
        if stripped.startswith("export "):
            stripped = stripped[len("export "):].lstrip()
        name, sep, value = stripped.partition("=")
        if not sep or name.strip() != "MASTER_KEY":
            return None
        value = value.strip()
        if value.startswith("#"):
            return ""
        if value[:1] in ('"', "'"):
            end = value.find(value[0], 1)
            inner = value[1:end] if end > 0 else value[1:]
            return inner.strip()
        return value.split(" #", 1)[0].strip()

    assignments = [(i, _master_key_value(line))
                   for i, line in enumerate(lines)]
    assignments = [(i, v) for i, v in assignments if v is not None]
    # dotenv keeps the LAST assignment: a real key followed by a
    # stray empty MASTER_KEY= line reads as empty in the backend,
    # so "any real value" is not enough (FIX10-PERF).
    if assignments and assignments[-1][1]:
        if needs_transcode:
            _atomic_write_text(ENV_FILE, "\n".join(lines) + "\n")
            print("Converted .env to UTF-8 (it was saved in a legacy "
                  "Windows encoding); your keys are unchanged.")
        return
    if os.environ.get("MASTER_KEY", "").strip():
        # The environment key wins in the backend; never generate
        # a rival key into .env (it would silently take over the
        # day the variable goes away). Transcode only.
        if needs_transcode:
            _atomic_write_text(ENV_FILE, "\n".join(lines) + "\n")
            print("Converted .env to UTF-8 (it was saved in a legacy "
                  "Windows encoding); your keys are unchanged.")
        return
    if any(value for _i, value in assignments):
        # An earlier real key is shadowed by a later empty line:
        # drop the empty assignments, keep the real key.
        drop = {i for i, value in assignments if not value}
        lines = [line for i, line in enumerate(lines) if i not in drop]
        _atomic_write_text(ENV_FILE, "\n".join(lines) + "\n")
        print("Removed an empty MASTER_KEY line in .env that was "
              "hiding your real key.")
        return

    # Generate a fresh Fernet key and write it into .env automatically so a
    # first-time run works without any manual setup step. A Fernet key
    # is 32 random bytes, urlsafe-base64-encoded — generated with the
    # stdlib on purpose: this launcher runs under the SYSTEM Python
    # (start.bat: `python start.py`), where `cryptography` is not
    # installed on a fresh machine (it lives in the venv), so importing
    # it here crashed the very first open (WB-STARTUP, reproduced).
    new_key = base64.urlsafe_b64encode(os.urandom(32)).decode()

    if assignments:
        # Every existing assignment is empty (checked above); point
        # them all at the new key so no later line shadows it.
        empty = {i for i, _v in assignments}
        lines = [
            f"MASTER_KEY={new_key}" if i in empty else line
            for i, line in enumerate(lines)
        ]
    else:
        lines.append(f"MASTER_KEY={new_key}")
    _atomic_write_text(ENV_FILE, "\n".join(lines) + "\n")
    print("Generated a new MASTER_KEY in .env (used to encrypt provider API keys at rest).")
    _warn_new_master_key_over_old_data()

CERT_FILE = ROOT / "mainfiles" / "config" / "lan-cert" / "cert.pem"
KEY_FILE = ROOT / "mainfiles" / "config" / "lan-cert" / "key.pem"


LAN_MARKER_FILE = ROOT / "mainfiles" / "config" / "lan-enabled"


USAGE = """Usage: python start.py [--lan | --no-lan] [--tls | --no-tls]

Starts Sangam and opens it in your browser. Keep the window open
while you use Sangam; press Ctrl+C there to stop it.

  --lan      let a phone on the same Wi-Fi link to Sangam
  --no-lan   this computer only (overrides the Settings toggle)
  --tls      serve with encryption (needs a LAN certificate)
  --no-tls   serve without encryption
  -h, --help show this help and start nothing

If both --lan and --no-lan (or --tls and --no-tls) are given,
the last one wins."""

KNOWN_ARGS = ("--lan", "--no-lan", "--tls", "--no-tls",
              "-h", "--help")


def validate_args(argv=None) -> list:
    """Plain stop on an unknown option, before any side effect.

    P51B108-D (probed): ``start.py --help`` and a typo like
    ``--tlss`` were silently ignored — Sangam created the venv,
    installed packages and started serving (a ``--tlss`` typo
    meant unencrypted LAN with no warning).
    P51B116-D (probed): the unknown option was echoed verbatim, so
    a pasted ``--api-key=...`` value (or a newline forging a
    "Sangam is running" line) landed in the window/log a user is
    told to photograph; and ``--tlss --help`` exited 0 as help,
    hiding the typo. Only a simple option-shaped word is named;
    anything else is refused without repeating it."""
    argv = list(sys.argv[1:] if argv is None else argv)
    unknown = [arg for arg in argv if arg not in KNOWN_ARGS]
    if unknown:
        shown = [arg for arg in unknown
                 if re.fullmatch(r"--[a-z][a-z-]{0,30}|-[a-z]", arg)]
        if shown and len(shown) == len(unknown):
            headline = f"Unknown start option: {' '.join(shown)}"
        else:
            headline = ("Unknown start option (it is not repeated "
                        "here, in case it contains something "
                        "private)")
        _print_error(headline, "Nothing was started.\n" + USAGE)
        raise SystemExit(2)
    if "-h" in argv or "--help" in argv:
        print(USAGE)
        raise SystemExit(0)
    return argv


def _last_flag(argv, on: str, off: str):
    """True/False from the last of on/off in argv, else None."""
    result = None
    for arg in argv:
        if arg == on:
            result = True
        elif arg == off:
            result = False
    return result


def lan_requested(argv=None) -> bool:
    """LAN binding: --lan, SANGAM_LAN=1, or LAN mode turned on in
    Settings (the backend writes LAN_MARKER_FILE; P23-LINK-DEVICE —
    a phone user starting via start.bat should not need a CLI flag).
    --no-lan forces loopback. The Settings toggle is still enforced
    per-request by LanGateMiddleware, so binding alone exposes
    nothing while LAN mode is off."""
    argv = sys.argv[1:] if argv is None else argv
    flag = _last_flag(argv, "--lan", "--no-lan")
    if flag is not None:
        return flag
    return (os.environ.get("SANGAM_LAN") == "1"
            or LAN_MARKER_FILE.exists())


def tls_requested(argv=None, lan: bool = False) -> bool:
    """--tls forces TLS; --no-tls forces HTTP; otherwise TLS is
    auto-detected: LAN on + a generated certificate exists."""
    argv = sys.argv[1:] if argv is None else argv
    flag = _last_flag(argv, "--tls", "--no-tls")
    if flag is not None:
        return flag
    return bool(lan and CERT_FILE.exists() and KEY_FILE.exists())


def tls_usable(cert_file: Path = CERT_FILE, key_file: Path = KEY_FILE) -> bool:
    """True when the LAN certificate actually loads and is in date.

    WB-STARTUP: an expired, truncated or mismatched cert/key pair used
    to make uvicorn die at startup, so Sangam simply never opened.
    The launcher checks with the stdlib ssl module and falls back to
    plain HTTP with a clear message instead.
    """
    import ssl
    from datetime import datetime, timezone

    try:
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(str(cert_file), str(key_file))
        info = ssl._ssl._test_decode_cert(str(cert_file))  # noqa: SLF001
        not_after = info.get("notAfter")
        if not_after:
            expiry = datetime.strptime(
                not_after, "%b %d %H:%M:%S %Y %Z").replace(
                    tzinfo=timezone.utc)
            if expiry < datetime.now(timezone.utc):
                return False
    except Exception:
        return False
    return True


def open_url(tls: bool = False) -> str:
    """The address the user opens on this computer.

    With TLS the backend itself is the entry point: the 5500 page
    would call http://127.0.0.1:8001/api against an HTTPS backend and
    report "Could not reach Sangam" on the laptop itself, even though
    the phone path worked (WB-STARTUP). Same-origin on 8001 avoids
    that; the browser shows a one-time warning for the self-signed
    certificate.
    """
    if tls:
        return f"https://127.0.0.1:{BACKEND_PORT}"
    return f"http://127.0.0.1:{FRONTEND_PORT}"


def build_commands(python_exe: str, lan: bool = False, tls: bool = False):
    host = "0.0.0.0" if lan else "127.0.0.1"
    # FIX7-SUBMIT: --log-level warning keeps the start window calm for a
    # demo (no per-request INFO flood); errors still show, and the
    # one-line "Sangam is running" banner prints from the backend.
    backend_cmd = [python_exe, "-m", "uvicorn", "backend.main:app", "--host", host, "--port", str(BACKEND_PORT), "--log-level", "warning"]
    if tls:
        backend_cmd += ["--ssl-certfile", str(CERT_FILE), "--ssl-keyfile", str(KEY_FILE)]
    # OPT-8: the frontend is served by scripts/serve_frontend.py (stdlib-only,
    # gzip/brotli + no-store index.html) instead of plain `python -m
    # http.server`, which served the 6.37 MB first load uncompressed.
    frontend_cmd = [python_exe, str(ROOT / "scripts" / "serve_frontend.py"), "--port", str(FRONTEND_PORT)]
    return backend_cmd, frontend_cmd


def backend_env(lan: bool = False, tls: bool = False) -> dict:
    """Environment for the backend process — `<root>/mainfiles` holds the
    `backend` package, so it must be importable from any working directory.
    P7-2b: also reports the ACTUAL bind/TLS state so /devices/lan never
    guesses (SANGAM_BOUND_HOST / SANGAM_TLS)."""
    env = os.environ.copy()
    extra = str(ROOT / "mainfiles")
    current = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = extra + (os.pathsep + current if current else "")
    env["SANGAM_BOUND_HOST"] = "0.0.0.0" if lan else "127.0.0.1"
    env["SANGAM_BOUND_PORT"] = str(BACKEND_PORT)
    env["SANGAM_TLS"] = "1" if tls else "0"
    # SAFE-0 data-home: source and LAN share ONE home
    # (<root>/mainfiles); LAN changes only the bind address.
    env.setdefault("SANGAM_DATA_HOME", str(ROOT / "mainfiles"))
    # The address the user actually opens (the page this launcher
    # auto-opens) — the backend's startup banner prints exactly this,
    # so there is one clear address, not two ports.
    env["SANGAM_OPEN_URL"] = open_url(tls=tls)
    # WB-STARTUP (Windows): child Pythons must speak UTF-8 regardless
    # of the console code page, or log lines with — / → / ✓ turn into
    # mojibake or kill the output tee thread on a cp1252 console.
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    return env


def _backend_ready(tls: bool, timeout: float = 2.0) -> bool:
    import urllib.request

    try:
        if tls:
            import ssl as _ssl

            ctx = _ssl._create_unverified_context()
            response = urllib.request.urlopen(
                f"https://127.0.0.1:{BACKEND_PORT}/api/auth/status",
                timeout=timeout, context=ctx)
        else:
            response = urllib.request.urlopen(
                f"http://127.0.0.1:{BACKEND_PORT}/api/auth/status",
                timeout=timeout)
        return response.status == 200
    except Exception:
        return False


# Cold start is import-bound: measured 13-22 s to first
# /api/auth/status 200 on the verification VM (fresh and existing
# DB), and a Windows laptop with antivirus scanning a fresh pull can
# be slower. The old ~8 s budget printed "Backend failed to start or
# crashed" and never opened the browser even though Sangam came up
# seconds later — the owner's "unable to open perfectly"
# (WB-STARTUP). Wait patiently while the process is alive.
READY_TIMEOUT_SECONDS = 180.0


def wait_for_ready(backend_proc, frontend_proc, tls: bool = False,
                   timeout_s: float = READY_TIMEOUT_SECONDS,
                   ready_fn=None, sleep_fn=time.sleep,
                   clock=time.monotonic, progress_fn=print) -> str:
    """Wait until the backend answers; returns a status word.

    "ready" | "backend_exited" | "frontend_exited" | "timeout".
    Progress is reported in plain words every ~10 s so a slow first
    start never looks like a hang.
    """
    ready = ready_fn or (lambda: _backend_ready(tls))
    started = clock()
    last_progress = started
    while True:
        # P51B116-D (probed): ready was checked first, so a dead
        # page server (or a dead backend with something else
        # answering on its port) still reported "ready" and the
        # browser opened onto a dead page.
        if backend_proc.poll() is not None:
            return "backend_exited"
        if not tls and frontend_proc is not None \
                and frontend_proc.poll() is not None:
            return "frontend_exited"
        if ready():
            return "ready"
        elapsed = clock() - started
        if elapsed >= timeout_s:
            return "timeout"
        if clock() - last_progress >= 10:
            last_progress = clock()
            progress_fn(
                f"Still starting... ({int(elapsed)}s) Sangam can take "
                "a minute on the first start after an update. "
                "Keep this window open.")
        sleep_fn(0.25)


def check_python_version(version=None) -> None:
    """Plain stop on an unsupported Python (pyproject: >=3.11,<3.15).

    Without this, an old Python created the venv and then failed deep
    inside pip with a wall of resolver errors on first open."""
    v = version or sys.version_info
    if not (3, 11) <= (v[0], v[1]) < (3, 15):
        _print_error(
            f"Sangam needs Python 3.11 to 3.14; this is Python {v[0]}.{v[1]}.",
            "Install Python 3.12 from python.org (tick \"Add python.exe "
            "to PATH\" on Windows), then run start again.")
        raise SystemExit(1)


# Files browser mode cannot open without. Checked before the venv
# is created, so an incomplete copy says so at once instead of
# after a package install, as a dead page or a generic crash.
START_FILES = (
    "requirements.txt",
    "scripts/serve_frontend.py",
    "mainfiles/backend/main.py",
    "mainfiles/frontend/index.html",
    "mainfiles/frontend/js/app.js",
    "mainfiles/frontend/css/style.css",
)


def missing_start_files(root: Path = ROOT) -> list:
    missing = []
    for rel in START_FILES:
        try:
            path = root / rel
            if not path.is_file() or path.stat().st_size == 0:
                missing.append(rel)
        except OSError:
            missing.append(rel)
    return missing


def check_start_files(root: Path = ROOT) -> None:
    missing = missing_start_files(root)
    if missing:
        _print_error(
            "This Sangam folder is incomplete, so Sangam cannot start.",
            "Missing or empty: " + ", ".join(missing) + "\n"
            "Copy or download Sangam again, keeping your .env and "
            "data, then run start again. Nothing was changed.")
        raise SystemExit(1)


def _stop_processes(procs) -> None:
    alive = [proc for proc in procs
             if proc is not None and proc.poll() is None]
    for proc in alive:
        try:
            proc.terminate()
        except Exception:
            pass
    for proc in alive:
        try:
            proc.wait(timeout=5)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass


def _open_browser(url: str) -> bool:
    """True only when a browser was actually handed the address."""
    try:
        return bool(webbrowser.open(url))
    except Exception:
        return False


def main() -> None:
    argv = validate_args()
    check_python_version()
    check_start_files()
    lan = lan_requested(argv)
    tls = tls_requested(argv, lan=lan)
    if tls and not tls_usable():
        if _last_flag(argv, "--tls", "--no-tls") is True:
            # P51B116-D (probed): an explicit --tls silently
            # downgraded to unencrypted serving when the
            # certificate was missing/expired/damaged - the exact
            # surprise the --tlss typo guard exists to prevent.
            _print_error(
                "You asked for encryption (--tls), but Sangam's "
                "LAN certificate is missing, expired or damaged, "
                "so Sangam did not start without encryption.",
                "Nothing was started or changed. Generate a fresh "
                "certificate in Settings -> Devices (start Sangam "
                "once without --tls to do that), then run start "
                "--tls again.")
            raise SystemExit(1)
        print("-> The LAN certificate could not be used (expired or "
              "damaged), so Sangam is starting without encryption "
              "instead of not starting at all. Generate a fresh "
              "certificate in Settings -> Devices, then restart.")
        tls = False

    # P51B116-D (probed): a second launch killed the running
    # Sangam (both servers matched the stale-clearing rule),
    # after first re-running venv/package/.env setup under it -
    # a double-click during a chat ended the chat. Detect this
    # copy already running/starting BEFORE any setup or killing,
    # and check both ports for foreign apps before clearing a
    # stale server on either (the old order could kill the
    # backend, then refuse on the frontend port, leaving a
    # half-dead Sangam).
    backend_sangam, backend_foreign = _classify_listeners(BACKEND_PORT)
    frontend_sangam, frontend_foreign = _classify_listeners(FRONTEND_PORT)
    running_url = None
    starting = False
    if backend_sangam and not backend_foreign:
        if _backend_ready(tls=True):
            running_url = open_url(tls=True)
        elif frontend_sangam and not frontend_foreign:
            if _backend_ready(tls=False):
                running_url = open_url(tls=False)
            else:
                starting = True
    if running_url is not None or starting:
        state = "already running" if running_url else \
            "already starting (or stuck) in another window"
        if argv:
            _print_error(
                f"Sangam is {state}, so the options you gave "
                "were not applied and nothing was changed.",
                "Use the Sangam that is open, or close its start "
                "window first, then run start again with your "
                "options.")
            raise SystemExit(1)
        if starting:
            _print_error(
                "Sangam is already starting in another window.",
                "Wait a minute, then open "
                f"{open_url(tls=False)} - keep that other window "
                "open while you use Sangam. If Sangam never "
                "opens, close that window and run start again. "
                "Nothing was changed by this window.")
            raise SystemExit(1)
        print(f"Sangam is already running at {running_url} - "
              "this window started nothing and changed nothing. "
              "Keep the first start window open while you use "
              "Sangam; close it first if you want to restart or "
              "update Sangam.")
        if _open_browser(running_url):
            print("Opened Sangam in your browser.")
            return
        print("Your browser could not be opened automatically. "
              f"Open {running_url} yourself.")
        raise SystemExit(1)
    needed_ports = (BACKEND_PORT,) if tls else \
        (BACKEND_PORT, FRONTEND_PORT)
    foreign_by_port = {BACKEND_PORT: backend_foreign,
                       FRONTEND_PORT: frontend_foreign}
    for port in needed_ports:
        foreign = foreign_by_port[port]
        if foreign:
            _print_error(
                f"Port {port} is already used by another "
                f"application (process "
                f"{', '.join(str(pid) for pid in foreign)}).",
                "Sangam will not close another app for you, and "
                "nothing was started or changed. Close that "
                "application (or the old Sangam window, if that "
                "is what it is), then run start again.")
            raise SystemExit(1)

    python_exe = ensure_virtualenv()
    install_requirements(python_exe)
    ensure_env_file()

    # Clear stale Sangam listeners from previous/crashed runs
    # before binding; a stop that does not take is said plainly.
    # With TLS the backend serves the page itself, so the page
    # port is neither checked nor spawned (a foreign app on 5500
    # used to block an encrypted start it had no part in).
    for port in needed_ports:
        blocked = free_port(port)
        if blocked:
            _print_error(
                f"Port {port} is still in use (process "
                f"{', '.join(str(pid) for pid in blocked)}), so "
                "Sangam did not start.",
                "It is another application, or an old Sangam that "
                "did not stop. Close that application or the old "
                "Sangam window, then run start again. Your chats "
                "and settings were not changed.")
            raise SystemExit(1)

    backend_cmd, frontend_cmd = build_commands(python_exe, lan=lan, tls=tls)

    print("Starting Sangam...")
    print("Your browser will open by itself when Sangam is ready. "
          "Keep this window open while you use Sangam.")
    if lan:
        scheme = "https" if tls else "http"
        print(f"-> LAN mode: backend bound to 0.0.0.0:{BACKEND_PORT} ({scheme}). "
              "Turn on Settings -> Devices -> LAN mode, then scan the QR with your phone "
              "(same Wi-Fi). Windows may ask to allow Python through the firewall — allow "
              "it on Private networks only.")
        if not tls:
            print("-> LAN traffic is NOT encrypted (HTTP). Generate a certificate in "
                  "Settings -> Devices and restart to serve TLS automatically.")
    else:
        print("-> Phone linking is off (this laptop only). To link a phone: turn on "
              "Settings -> Devices -> LAN mode, then restart Sangam the usual way "
              "and scan the QR (phone and laptop on the same Wi-Fi).")
    if tls:
        print(f"-> On this laptop Sangam opens at {open_url(tls=True)} — "
              "your browser will warn once about the self-signed "
              "certificate; choose Advanced -> Proceed. That warning "
              "is expected for your own Sangam.")
    print("-> Provider keys can be added from Settings -> Provider API Keys")

    # Start frontend FIRST to avoid inheriting backend's stdout pipe handle on Windows.
    # If backend starts first with stdout=PIPE, the frontend inherits the pipe and
    # http.server closes connections prematurely.
    child_env = backend_env(lan=lan, tls=tls)
    frontend_proc = None
    backend_proc = None
    try:
        if not tls:
            frontend_proc = subprocess.Popen(
                frontend_cmd, cwd=FRONTEND_DIR, env=child_env)
            # Small delay to ensure frontend process is fully
            # initialized before backend creates its stdout pipe
            # (which would be inherited otherwise).
            time.sleep(0.5)
        backend_proc = subprocess.Popen(
            backend_cmd, cwd=ROOT,
            env=child_env,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, encoding="utf-8", errors="replace", bufsize=1,
        )
    except OSError as exc:
        # P51B108-D: a damaged venv interpreter died here with a
        # bare traceback and left the frontend orphaned on 5500.
        _stop_processes([frontend_proc, backend_proc])
        _print_error(
            "Sangam's servers could not be started.",
            f"{exc}\nSangam's Python environment (the venv folder) "
            "may be damaged. Delete the venv folder in this Sangam "
            "folder, then run start again — it is recreated, and "
            "your .env and data are not touched.")
        raise SystemExit(1) from exc

    # Thread to tee backend output to console in real time
    import threading
    def _tee_backend_output():
        try:
            for line in backend_proc.stdout or []:
                print(line, end="", flush=True)
        except Exception:
            pass
    tee_thread = threading.Thread(target=_tee_backend_output, daemon=True)
    tee_thread.start()

    # Wait for the backend to actually answer before auto-opening
    # the browser — patiently (WB-STARTUP: the old ~8 s budget
    # declared failure and never opened the browser on a normal
    # cold start). A process that exits is reported at once.
    try:
        status = wait_for_ready(backend_proc, frontend_proc, tls=tls)
        if status == "ready":
            if not _open_browser(open_url(tls=tls)):
                # P51B108-D: the open result was ignored, so with
                # no working default browser Sangam looked dead.
                print("Sangam is running, but your browser could "
                      "not be opened automatically. Open "
                      f"{open_url(tls=tls)} yourself, and keep "
                      "this window open while you use Sangam.")
        elif status == "frontend_exited":
            _print_error(
                "Sangam's page server stopped while starting.",
                "Port 5500 may have been taken by another application "
                "just now. Close it, then run start again. The "
                "backend output above may say more.")
            _stop_processes([backend_proc, frontend_proc])
            tee_thread.join(timeout=2)
            raise SystemExit(1)
        elif status == "timeout":
            # P51B116-D: this used to read as a failure and the
            # browser then never opened even when Sangam came up.
            print("Sangam is taking longer than usual to start, "
                  "but it is still starting. Keep this window "
                  "open - your browser will open by itself when "
                  "Sangam is ready. Press Ctrl+C here to stop.")
        else:  # backend_exited
            _print_error(
                "Sangam stopped while starting.",
                "Check the output above for the exact error.\n"
                "Common causes:\n"
                "  - Port 8001 is already in use - close the other application\n"
                "  - A damaged .env file - check MASTER_KEY and other settings\n"
                "\nAfter fixing, run start again.")
            # P51B108-D: this used to fall through and exit 0, so
            # a double-clicked start.bat closed with no pause and
            # a caller was told Sangam had started.
            _stop_processes([backend_proc, frontend_proc])
            tee_thread.join(timeout=2)
            raise SystemExit(1)
    except SystemExit:
        raise
    except KeyboardInterrupt:
        print("\nStopping Sangam...")
        _stop_processes([backend_proc, frontend_proc])
        return
    except BaseException as exc:
        _print_error(f"Startup interrupted or failed: {exc}")
        _stop_processes([backend_proc, frontend_proc])
        raise

    def stop_all(_signum, _frame):
        for proc in (backend_proc, frontend_proc):
            if proc is not None and proc.poll() is None:
                proc.terminate()
        raise KeyboardInterrupt

    signal.signal(signal.SIGINT, stop_all)
    signal.signal(signal.SIGTERM, stop_all)

    stopped = None
    browser_opened = status == "ready"
    try:
        while True:
            if backend_proc.poll() is not None:
                stopped = "backend"
                break
            # With TLS the page is served by the backend itself;
            # there is no page server to die.
            if not tls and frontend_proc is not None \
                    and frontend_proc.poll() is not None:
                stopped = "page server"
                break
            if not browser_opened and _backend_ready(
                    tls, timeout=0.5):
                browser_opened = True
                if not _open_browser(open_url(tls=tls)):
                    print("Sangam is running, but your browser "
                          "could not be opened automatically. Open "
                          f"{open_url(tls=tls)} yourself, and keep "
                          "this window open while you use Sangam.")
            time.sleep(1)
    except KeyboardInterrupt:
        print("\nStopping servers...")
    finally:
        _stop_processes([backend_proc, frontend_proc])
        tee_thread.join(timeout=2)
    if stopped is not None:
        # P51B108-D: a server dying mid-session exited 0 and the
        # start window vanished with no reason shown.
        _print_error(
            f"Sangam stopped: its {stopped} stopped while running.",
            "The last lines above may say why. Run start again "
            "to restart Sangam. Your saved chats and settings "
            "are in your Sangam data; anything that was still "
            "being written when it stopped may not have saved.")
        raise SystemExit(1)


if __name__ == "__main__":
    main()
