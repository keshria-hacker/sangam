"""P51B27-B: blank notify title / group message / focused
search / writing text / comment code said validator jargon
("title is required") beside plain neighbours. Now plain."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_blank_plain_words():
    for rel, plain, jargon in (
            ("mainfiles/backend/api_routes/polish_routes.py",
             "Write a title first.", "title is required"),
            ("mainfiles/backend/api_routes/polish_routes.py",
             "Write a message first.", "content is required"),
            ("mainfiles/backend/api_routes/polish_routes.py",
             "Write what to search for first.",
             "Query (q) is required"),
            ("mainfiles/backend/api_routes/writing_routes.py",
             "Write some text first.", "text is required"),
            ("mainfiles/backend/api_routes/writing_routes.py",
             "Paste some code first.", "code is required")):
        src = (ROOT / rel).read_text(encoding="utf-8")
        assert plain in src, rel
        assert jargon not in src, rel
