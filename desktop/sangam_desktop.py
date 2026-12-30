"""PyInstaller entry point for the Sangam desktop app.

Kept as a plain top-level script (absolute imports only) because
PyInstaller runs the entry as ``__main__``, where relative imports do
not work. Also runnable directly from a checkout:
``python desktop/sangam_desktop.py``.

The import itself is guarded: a bundle missing a module used to die
here, before any plain-words handler existed, as PyInstaller's raw
traceback pop-up. Now every failure from this entry is plain words
(the spec also disables the windowed traceback as a second belt).
"""

import sys
from pathlib import Path

if not getattr(sys, "frozen", False):
    # Source checkout: make the repo root importable (desktop package).
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def _fail_plainly(exc: BaseException) -> int:
    message = (
        "Sangam could not start.\n\n"
        f"{type(exc).__name__}: {exc}\n\n"
        "Unzip the full Sangam folder again, then open Sangam. "
        "Keep your SangamData folder and .env file - they hold "
        "your chats, settings and keys, and a fresh unzip must "
        "not replace them. "
        "If it keeps happening, send a photo of this message for help."
    )
    print(message, file=sys.stderr)
    if sys.platform.startswith("win"):
        try:
            import ctypes  # noqa: PLC0415 - Windows-only, lazy

            ctypes.windll.user32.MessageBoxW(None, message, "Sangam", 0x10)
        except Exception:
            pass
    return 1


if __name__ == "__main__":
    try:
        from desktop.shell import main

        _code = main()
    except SystemExit:
        raise
    except BaseException as exc:  # noqa: BLE001 - last-resort plain words
        _code = _fail_plainly(exc)
    raise SystemExit(_code)
