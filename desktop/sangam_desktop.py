"""PyInstaller entry point for the Sangam desktop app.

Kept as a plain top-level script (absolute imports only) because
PyInstaller runs the entry as ``__main__``, where relative imports do
not work. Also runnable directly from a checkout:
``python desktop/sangam_desktop.py``.
"""

import sys
from pathlib import Path

if not getattr(sys, "frozen", False):
    # Source checkout: make the repo root importable (desktop package).
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from desktop.shell import main

if __name__ == "__main__":
    raise SystemExit(main())
