"""P51B33-B: email-send / agent-preview / subscription-note
said developer words ("confirm=true") beside b32 plain
tick-confirm words. Plain now; docstrings/API notes untouched.
Parse all three (b32 seam lesson: string check missed a
dropped quote that 500'd /api/models)."""
import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = {n: (ROOT / "mainfiles/backend/api_routes" / n).read_text(encoding="utf-8")
       for n in ("email_routes.py", "agent_runtime_routes.py",
                 "fit_routes.py")}


def test_plain_confirm_words():
    assert "Tick confirm first — sending this email" in \
        SRC["email_routes.py"]
    assert "Preview only: tick confirm to create" in \
        SRC["agent_runtime_routes.py"]
    assert "Preview only: tick confirm to run" in \
        SRC["agent_runtime_routes.py"]
    assert "need you to tick confirm first" in SRC["fit_routes.py"]
    for src in SRC.values():
        assert "(confirm=true)" not in src
        assert "pass confirm=true" not in src
        assert "need confirm=true" not in src
        ast.parse(src)
