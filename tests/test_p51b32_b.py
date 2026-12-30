"""P51B32-B: unconfirmed subscription-ask / git commit / PR said
developer words ("confirm=true is required") beside b31 plain
tick-confirm words. Plain now; docstrings/API notes untouched."""
import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_plain_confirm_words():
    fit = (ROOT / "mainfiles/backend/api_routes/"
           "fit_routes.py").read_text(encoding="utf-8")
    assert "Tick confirm first — this spends your subscription" in fit
    code = (ROOT / "mainfiles/backend/api_routes/"
            "code_agent_routes.py").read_text(encoding="utf-8")
    assert "Tick confirm first — committing" in code
    assert "Tick confirm first — creating a PR" in code
    assert "confirm=true is required" not in fit + code
    # seam: string-only check missed a dropped quote in fit_routes
    # (SyntaxError -> /api/models 500 -> UI chat dead). Parse both.
    ast.parse(fit)
    ast.parse(code)
