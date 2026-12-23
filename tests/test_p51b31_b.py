"""P51B31-B: blank image prompt / bulk-forget confirm said
developer words ("prompt is required for inpaint", "confirm
must be true") beside b30 plain blank words. Plain now."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_plain_blank_prompt_and_confirm():
    img = (ROOT / "mainfiles/backend/api_routes/"
           "image_routes.py").read_text(encoding="utf-8")
    for plain in ("Describe what to fill in first.",
                  "Describe what to add around it first.",
                  "Describe the image first."):
        assert plain in img
    assert "prompt is required" not in img
    mem = (ROOT / "mainfiles/backend/api_routes/"
           "memory_routes.py").read_text(encoding="utf-8")
    assert "Tick confirm first" in mem
    assert "confirm must be true" not in mem
