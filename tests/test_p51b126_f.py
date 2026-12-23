"""Keep outstanding requirements visible in the development handover."""
import json
import re
from pathlib import Path


def test_docs_current_partial_requirements():
    planning = Path(__file__).resolve().parents[1] / "docs/planning"
    rows = json.loads((planning / "FEATURE_TRACEABILITY.json").read_text(encoding="utf-8"))
    partials = {row["feature_id"] for row in rows
                if row["observed_status"] == "Partially implemented"}
    assert partials == {"SG-0095", "SG-0184", "SG-0189", "SG-0676"}
    for rel in ("CURRENT_STATE.md", "requirements/README.md"):
        summary = (planning / rel).read_text(encoding="utf-8").split("\n## ")[0]
        assert partials <= set(re.findall(r"SG-\d{4}", summary)), rel
