"""P51B69-B: plain participant/music/sound words, raw join+jargon gone."""
import ast
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
P=(ROOT/"mainfiles/backend/api_routes/polish_routes.py").read_text(encoding="utf-8")
def test_plain_words():
    ast.parse(P)
    assert "Unknown participants" not in P and "music_bed must" not in P
    assert "format must be" not in P
    assert "Choose people in this group." in P
    assert "Choose WAV or MP3" in P
