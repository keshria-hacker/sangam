"""P51B66-B: plain writing/files words, raw join repr gone."""
import ast
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
W=(ROOT/"mainfiles/backend/api_routes/writing_routes.py").read_text(encoding="utf-8")
F=(ROOT/"mainfiles/backend/api_routes/files_routes.py").read_text(encoding="utf-8")
def test_plain_words():
    ast.parse(W)
    ast.parse(F)
    assert "tone must be one of {" not in W
    assert "persona must be one of {" not in W
    assert "kind must be one of: " not in F
    assert "sort must be one of: " not in F
    assert "That tone is not supported." in W
    assert "That comment style is not supported." in W
    assert "That kind of file is not supported." in F
    assert "That order is not supported." in F
