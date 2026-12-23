"""P51B51-B: plain artifact words — raw type repr gone."""
import ast
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
SRC=(ROOT/"mainfiles/backend/api_routes/artifacts_routes.py").read_text(encoding="utf-8")
def test_plain_artifact_words():
    ast.parse(SRC)
    assert "Unknown artifact type:" not in SRC
    assert "That artifact type is not known." in SRC
    assert "Use one of:" in SRC
