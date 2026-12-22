"""P9-EXIST: existence + non-AI standalone.

Document export (PDF/Word/Excel/Slides), spreadsheet + slides artifact
types, human coding (write/save/run own files), and the plain-language
capability map / no-provider guidance. All provider-free.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

import pytest  # noqa: E402

MD = "# Trip plan\n\nHello **world**.\n\n- Pack bags\n- Book train\n\n| Item | Cost |\n|---|---|\n| Train | 500 |\n"


def test_export_formats_produce_real_files():
    from backend.document_export import export_document

    pdf = export_document("Trip plan", MD, "doc", "pdf")
    assert pdf.data.startswith(b"%PDF") and pdf.filename.endswith(".pdf")
    docx = export_document("Trip plan", MD, "doc", "docx")
    assert docx.data[:2] == b"PK" and docx.filename.endswith(".docx")
    xlsx = export_document("Costs", "Item,Cost\nTrain,500\n", "sheet", "xlsx")
    assert xlsx.data[:2] == b"PK"
    pptx = export_document("Talk", "# One\n- a\n\n---\n\n# Two\n- b\n", "slides", "pptx")
    assert pptx.data[:2] == b"PK"
    html = export_document("Trip", MD, "doc", "html")
    assert b"<h1" in html.data and b"Trip plan" in html.data
    csv_out = export_document("Costs", MD, "doc", "csv")
    assert b"Item,Cost" in csv_out.data and b"Train,500" in csv_out.data


def test_export_rejects_unknown_format_and_empty():
    from backend.document_export import DocumentExportError, export_document

    with pytest.raises(DocumentExportError):
        export_document("T", "x", "doc", "exe")
    with pytest.raises(DocumentExportError):
        export_document("T", "   ", "doc", "pdf")


def test_sheet_and_slides_are_artifact_types():
    from backend.artifact_capability import ARTIFACT_TYPES

    assert "sheet" in ARTIFACT_TYPES and "slides" in ARTIFACT_TYPES


def test_human_coding_write_run_and_guards(tmp_path):
    from backend.code_workspace import (
        WorkspaceError,
        run_workspace_file,
        write_workspace_file,
    )

    out = write_workspace_file(tmp_path, "hello.py", "print('namaste')\n")
    assert out["path"] == "hello.py"
    run = run_workspace_file(tmp_path, "hello.py")
    assert run["returncode"] == 0 and "namaste" in run["stdout"]
    # overwrite own file, create nested
    write_workspace_file(tmp_path, "pkg/mod.py", "print(2+3)\n")
    assert "5" in run_workspace_file(tmp_path, "pkg/mod.py")["stdout"]
    with pytest.raises(WorkspaceError):
        write_workspace_file(tmp_path, "../escape.py", "x")
    with pytest.raises(WorkspaceError):
        write_workspace_file(tmp_path, ".env", "SECRET=1")
    with pytest.raises(WorkspaceError):
        run_workspace_file(tmp_path, "notes.txt")
    write_workspace_file(tmp_path, "notes.txt", "hi")
    with pytest.raises(WorkspaceError):
        run_workspace_file(tmp_path, "notes.txt")


def test_human_coding_run_timeout_and_output_cap(tmp_path):
    from backend.code_workspace import run_workspace_file, write_workspace_file

    write_workspace_file(tmp_path, "loop.py", "while True:\n    pass\n")
    run = run_workspace_file(tmp_path, "loop.py", timeout=2)
    assert run["timed_out"] is True
    write_workspace_file(tmp_path, "loud.py", "print('x' * 200000)\n")
    run = run_workspace_file(tmp_path, "loud.py")
    assert len(run["stdout"]) <= 20000 and run["truncated"] is True


def test_frontend_existence_surfaces():
    js = _ROOT / "mainfiles/frontend/js"
    home = (js / "features/home/home.js").read_text(encoding="utf-8")
    assert "Everything in Sangam" in home
    assert "Works without AI" in home
    assert "everything else in Sangam still works" in home
    hub = (js / "features/create/hub.js").read_text(encoding="utf-8")
    assert "Export" in hub and "sheet" in hub and "slides" in hub
    code = (js / "features/code-agent/code-agent.js").read_text(encoding="utf-8")
    assert "Write code yourself" in code
    media = (js / "features/media/media.js").read_text(encoding="utf-8")
    assert 'value="video"' in media
    voice = (js / "features/voice/studio.js").read_text(encoding="utf-8")
    assert "speechSynthesis" in voice
    image = (js / "features/image/image.js").read_text(encoding="utf-8")
    assert "Edit a photo" in image and "opsRotate" in image


def test_diagrams_and_automations_human_paths():
    js = _ROOT / "mainfiles/frontend/js"
    diagrams = (js / "features/create/diagrams.js").read_text(encoding="utf-8")
    assert "Add box" in diagrams and "Add arrow" in diagrams
    assert "Save diagram" in diagrams and "no AI needed" in diagrams
    auto = (js / "features/automations/ui.js").read_text(encoding="utf-8")
    assert "works without AI" in auto
    assert "auto?.action || 'briefing'" in auto
    feats = (js / "features/tabs/features.js").read_text(encoding="utf-8")
    assert "work.automations" in feats
