"""P51B62-B: plain sharing/permission words, raw list repr gone."""
import ast
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
A=(ROOT/"mainfiles/backend/api_routes/agents_routes.py").read_text(encoding="utf-8")
C=(ROOT/"mainfiles/backend/api_routes/code_agent_routes.py").read_text(encoding="utf-8")
def test_plain_words():
    ast.parse(A)
    ast.parse(C)
    assert "visibility must be one of {" not in A
    assert "permission_mode must be one of {" not in C
    assert "That sharing choice is not supported." in A
    assert "That permission choice is not supported." in C
