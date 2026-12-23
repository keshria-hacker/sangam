"""P51B65-B: plain security/eval/life words, raw list/join repr gone."""
import ast
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
S=(ROOT/"mainfiles/backend/api_routes/security_routes.py").read_text(encoding="utf-8")
E=(ROOT/"mainfiles/backend/api_routes/eval_suites_routes.py").read_text(encoding="utf-8")
L=(ROOT/"mainfiles/backend/api_routes/life_routes.py").read_text(encoding="utf-8")
def test_plain_words():
    ast.parse(S)
    ast.parse(E)
    ast.parse(L)
    assert "Verdict must be one of {" not in S
    assert "improvement_mode must be one of {" not in E
    assert "kind must be one of {" not in L
    assert "sort must be one of {" not in L
    assert "That safety result is not supported." in S
    assert "That way of improving is not supported." in E
    assert "That kind of life entry is not supported." in L
    assert "That order is not supported." in L
