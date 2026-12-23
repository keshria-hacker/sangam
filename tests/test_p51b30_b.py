"""P51B30-B: blank filename / empty memory filter said developer
words ("A valid filename is required", "older_than_days ... is
required") beside b29 plain blank words. Plain first-step now."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _read(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


def test_plain_blank_filename_and_filter():
    for rel in ("mainfiles/backend/api_routes/common.py",
                "mainfiles/backend/api_routes/files_routes.py"):
        src = _read(rel)
        assert '"Give the file a proper name first."' in src
        assert "A valid filename is required" not in src
    mem = _read("mainfiles/backend/api_routes/memory_routes.py")
    assert '"Choose at least one filter first (kind, room, or older than days)."' in mem
    assert "older_than_days) is required" not in mem
