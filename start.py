import base64
import hashlib
import os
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
    """True only when *pid* is recognisably a previous Sangam server.

    WB-STARTUP: the old free_port killed ANY process holding 8001 /
    5500 — starting Sangam could silently terminate an unrelated app
    the user had on that port. Only a stale Sangam (backend uvicorn
    or the frontend static server) may be cleared automatically.
    """
    cmdline = _process_cmdline(pid)
    return ("backend.main" in cmdline
            or "serve_frontend.py" in cmdline)


def free_port(port: int) -> list[int]:
    """Clear a stale Sangam listener on *port*.

    Returns the PIDs of foreign (non-Sangam) listeners that were left
    alone; the caller reports them plainly instead of killing another
    app or opening the browser onto it.
    """
    foreign: list[int] = []
    cleared = False
    for pid in _listener_pids(port):
        if not _is_sangam_process(pid):
            foreign.append(pid)
            continue
        try:
            os.kill(pid, signal.SIGTERM)
            cleared = True
        except Exception:
            foreign.append(pid)
    if cleared:
        time.sleep(1)
    return foreign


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
            "Check the connection, then run start again — nothing is lost.")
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


def ensure_env_file() -> None:
    if not ENV_FILE.exists() and ENV_EXAMPLE.exists():
        shutil.copy2(ENV_EXAMPLE, ENV_FILE)
        print(f"Created {ENV_FILE.name} from {ENV_EXAMPLE.name} - edit it to add your API keys.")

    if not ENV_FILE.exists():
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

CERT_FILE = ROOT / "mainfiles" / "config" / "lan-cert" / "cert.pem"
KEY_FILE = ROOT / "mainfiles" / "config" / "lan-cert" / "key.pem"


LAN_MARKER_FILE = ROOT / "mainfiles" / "config" / "lan-enabled"


def lan_requested(argv=None) -> bool:
    """LAN binding: --lan, SANGAM_LAN=1, or LAN mode turned on in
    Settings (the backend writes LAN_MARKER_FILE; P23-LINK-DEVICE —
    a phone user starting via start.bat should not need a CLI flag).
    --no-lan forces loopback. The Settings toggle is still enforced
    per-request by LanGateMiddleware, so binding alone exposes
    nothing while LAN mode is off."""
    argv = sys.argv[1:] if argv is None else argv
    if "--no-lan" in argv:
        return False
    return ("--lan" in argv or os.environ.get("SANGAM_LAN") == "1"
            or LAN_MARKER_FILE.exists())


def tls_requested(argv=None, lan: bool = False) -> bool:
    """--tls forces TLS; --no-tls forces HTTP; otherwise TLS is
    auto-detected: LAN on + a generated certificate exists."""
    argv = sys.argv[1:] if argv is None else argv
    if "--no-tls" in argv:
        return False
    if "--tls" in argv:
        return True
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
        if ready():
            return "ready"
        if backend_proc.poll() is not None:
            return "backend_exited"
        if not tls and frontend_proc is not None \
                and frontend_proc.poll() is not None:
            return "frontend_exited"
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


def main() -> None:
    check_python_version()
    python_exe = ensure_virtualenv()
    install_requirements(python_exe)
    ensure_env_file()

    # Clear stale Sangam listeners from previous/crashed runs before
    # binding. A foreign app on either port is never killed and never
    # silently opened in the browser: say so plainly and stop.
    for port in (BACKEND_PORT, FRONTEND_PORT):
        foreign = free_port(port)
        if foreign:
            _print_error(
                f"Port {port} is already used by another application "
                f"(process {', '.join(str(pid) for pid in foreign)}).",
                "Sangam will not close another app for you. Close that "
                "application (or the old Sangam window, if that is what "
                "it is), then run start again.")
            raise SystemExit(1)

    lan = lan_requested()
    tls = tls_requested(lan=lan)
    if tls and not tls_usable():
        print("-> The LAN certificate could not be used (expired or "
              "damaged), so Sangam is starting without encryption "
              "instead of not starting at all. Generate a fresh "
              "certificate in Settings -> Devices, then restart.")
        tls = False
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
    frontend_proc = subprocess.Popen(frontend_cmd, cwd=FRONTEND_DIR,
                                     env=child_env)
    # Small delay to ensure frontend process is fully initialized before
    # backend creates its stdout pipe (which would be inherited otherwise).
    time.sleep(0.5)
    backend_proc = subprocess.Popen(
        backend_cmd, cwd=ROOT,
        env=child_env,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, encoding="utf-8", errors="replace", bufsize=1,
    )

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
            webbrowser.open(open_url(tls=tls))
        elif status == "frontend_exited":
            _print_error(
                "Sangam's page server stopped while starting.",
                "Port 5500 may have been taken by another application "
                "just now. Close it, then run start again. The "
                "backend output above may say more.")
        elif status == "timeout":
            _print_error(
                "Sangam is taking unusually long to start.",
                "It may still come up — watch for the line "
                "\"Sangam is running\" above, then open "
                f"{open_url(tls=tls)} yourself. If it never appears, "
                "the output above shows where it stopped.")
        else:  # backend_exited
            _print_error(
                "Sangam stopped while starting.",
                "Check the output above for the exact error.\n"
                "Common causes:\n"
                "  - Port 8001 is already in use - close the other application\n"
                "  - A damaged .env file - check MASTER_KEY and other settings\n"
                "\nAfter fixing, run start again.")
    except BaseException as exc:
        _print_error(f"Startup interrupted or failed: {exc}")
        for proc in (backend_proc, frontend_proc):
            if proc.poll() is None:
                proc.terminate()
        raise

    def stop_all(_signum, _frame):
        for proc in (backend_proc, frontend_proc):
            if proc.poll() is None:
                proc.terminate()
        raise KeyboardInterrupt

    signal.signal(signal.SIGINT, stop_all)
    signal.signal(signal.SIGTERM, stop_all)

    try:
        while True:
            if backend_proc.poll() is not None or frontend_proc.poll() is not None:
                break
            time.sleep(1)
    except KeyboardInterrupt:
        print("\nStopping servers...")
    finally:
        for proc in (backend_proc, frontend_proc):
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()


if __name__ == "__main__":
    main()
