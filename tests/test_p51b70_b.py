"""P51B70-B: plain priority/not-found words, jargon gone (probed)."""
import ast
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
P=(ROOT/"mainfiles/backend/api_routes/polish_routes.py").read_text(encoding="utf-8")
def test_plain_words():
    ast.parse(P)
    for bad in ("priority must be","Group chat not found",
                "Episode not found","Script line not found"):
        assert bad not in P
    assert "Choose a priority from 1 to 10." in P
    assert "That group chat could not be found." in P
    assert "That episode could not be found." in P
