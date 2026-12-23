"""P51B28-B: blank web-search / knowledge folder / crawl seed /
project+chat model / memory text said validator jargon
("seed_url is required") beside plain neighbours. Now plain."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_blank_plain_words():
    for rel, plain, jargon in (
            ("mainfiles/backend/api_routes/providers_routes.py",
             "Write what to search for first.",
             "Query (q) is required"),
            ("mainfiles/backend/api_routes/knowledge_routes.py",
             "Choose a folder or link first.", "path is required"),
            ("mainfiles/backend/api_routes/knowledge_routes.py",
             "Paste a starting web address first.",
             "seed_url is required"),
            ("mainfiles/backend/api_routes/projects_routes.py",
             "Choose a model first.", "Model is required"),
            ("mainfiles/backend/api_routes/chats_routes.py",
             "Choose a model first.", "Model is required"),
            ("mainfiles/backend/api_routes/memory_v2_routes.py",
             "Write some text or pick a recording first.",
             "text or transcript_id is required")):
        src = (ROOT / rel).read_text(encoding="utf-8")
        assert plain in src, rel
        assert jargon not in src, rel
