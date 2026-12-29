"""P51B35-B: hunt errors said developer words ("payload.code",
"advance payload", "pass resume=true", "payload.endpoints",
"dry-run plan") beside b34 plain words. Plain now; API fields
untouched. Parse the file (b32 seam lesson)."""
import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = (ROOT / "mainfiles/backend/api_routes/"
       "hunt_campaign_routes.py").read_text(encoding="utf-8")


def test_plain_hunt_words():
    assert "Add the code to scan first" in SRC
    assert "That is too much for one step" in SRC
    assert "tick resume to carry on" in SRC
    assert "The places to check need to be a list" in SRC
    assert "That preview could not be found" in SRC
    literals = [node.value for node in ast.walk(ast.parse(SRC))
                if isinstance(node, ast.Constant) and isinstance(node.value, str)]
    for bad in ("payload.code", "advance payload is too large",
                "pass resume=true", "payload.endpoints",
                "dry-run plan not found"):
        assert all(bad not in text for text in literals), bad
