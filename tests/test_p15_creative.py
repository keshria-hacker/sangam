"""P15-CREATIVE: local creative finishing (no AI / no provider).

Photo adjustments + format conversion + aspect crop, EXIF/alpha
honesty, resize pixel bound, IDE stale-save guard, and frontend
download/duplicate wiring for voice, subtitles and poster.
"""
from __future__ import annotations

import io
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend.code_workspace import (  # noqa: E402
    WorkspaceError,
    file_preview,
    write_workspace_file,
)
from backend.image_ops import (  # noqa: E402
    UnsupportedOp,
    edit_by_instruction,
    parse_edit_instruction,
)

pytest.importorskip("PIL")


@pytest.fixture(autouse=True)
def _use_real_pil(real_pil):
    yield


def _png(w=20, h=10, colour=(100, 50, 200, 255)):
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGBA", (w, h), colour).save(buf, format="PNG")
    return buf.getvalue()


def _open(data):
    from PIL import Image

    img = Image.open(io.BytesIO(data))
    img.load()
    return img


def test_parse_new_local_vocabulary():
    assert parse_edit_instruction("brightness +20%") == (
        "adjust", {"kind": "brightness", "percent": 20})
    assert parse_edit_instruction("make it brighter") == (
        "adjust", {"kind": "brightness", "percent": 20})
    assert parse_edit_instruction("darker by 10%") == (
        "adjust", {"kind": "brightness", "percent": -10})
    assert parse_edit_instruction("more contrast") == (
        "adjust", {"kind": "contrast", "percent": 20})
    assert parse_edit_instruction("vivid colour +30%") == (
        "adjust", {"kind": "colour", "percent": 30})
    assert parse_edit_instruction("sharpen") == (
        "adjust", {"kind": "sharpness", "percent": 50})
    assert parse_edit_instruction("blur a little") == ("blur", {"radius": 2.0})
    assert parse_edit_instruction("convert to jpg") == (
        "convert", {"format": "jpeg", "quality": 85})
    assert parse_edit_instruction("save as webp quality 70") == (
        "convert", {"format": "webp", "quality": 70})
    assert parse_edit_instruction("crop to square") == (
        "crop_aspect", {"ratio_w": 1, "ratio_h": 1})
    assert parse_edit_instruction("crop to 16:9") == (
        "crop_aspect", {"ratio_w": 16, "ratio_h": 9})


def test_adjust_and_blur_change_pixels_locally():
    results, method = edit_by_instruction(_png(colour=(100, 100, 100, 255)),
                                         "brightness +50%")
    assert _open(results[0].data).getpixel((0, 0))[0] > 100
    assert "local" in method
    results, _ = edit_by_instruction(_png(), "blur a little")
    assert _open(results[0].data).size == (20, 10)


def test_convert_formats_and_alpha_rules():
    # Fully transparent red: JPG must flatten on white, not black/red.
    results, method = edit_by_instruction(_png(colour=(255, 0, 0, 0)),
                                          "convert to jpg")
    img = _open(results[0].data)
    assert results[0].mime_type == "image/jpeg"
    assert img.format == "JPEG"
    assert all(v > 245 for v in img.convert("RGB").getpixel((0, 0)))
    assert "white" in method
    # PNG conversion keeps transparency.
    results, _ = edit_by_instruction(_png(colour=(255, 0, 0, 0)),
                                     "convert to png")
    assert _open(results[0].data).convert("RGBA").getpixel((0, 0))[3] == 0
    results, _ = edit_by_instruction(_png(), "save as webp quality 70")
    assert results[0].mime_type == "image/webp"
    assert _open(results[0].data).format == "WEBP"


def test_aspect_crop_and_resize_bound():
    results, _ = edit_by_instruction(_png(40, 20), "crop to square")
    assert _open(results[0].data).size == (20, 20)
    results, _ = edit_by_instruction(_png(40, 40), "crop to 16:9")
    w, h = _open(results[0].data).size
    assert (w, h) == (40, 22)
    with pytest.raises(UnsupportedOp):
        edit_by_instruction(_png(), "resize to 100000x100000")
    with pytest.raises(UnsupportedOp):
        parse_edit_instruction("brightness +500%")
    with pytest.raises(UnsupportedOp):
        parse_edit_instruction("convert to tiff")


def test_exif_orientation_is_applied():
    from PIL import Image

    img = Image.new("RGB", (20, 10), (10, 20, 30))
    exif = Image.Exif()
    exif[274] = 6  # rotate 90 CW to display: stored 20x10 shows 10x20
    buf = io.BytesIO()
    img.save(buf, format="JPEG", exif=exif)
    results, _ = edit_by_instruction(buf.getvalue(), "brightness +10%")
    assert _open(results[0].data).size == (10, 20)


def test_workspace_stale_save_guard(tmp_path):
    first = write_workspace_file(tmp_path, "a.py", "x = 1\n")
    assert first["sha256"]
    preview = file_preview(tmp_path, "a.py")
    assert preview["sha256"] == first["sha256"]
    # Someone/something else changed the file after it was opened.
    (tmp_path / "a.py").write_text("x = 2\n", encoding="utf-8")
    with pytest.raises(WorkspaceError, match="changed since you opened"):
        write_workspace_file(tmp_path, "a.py", "x = 3\n",
                             expected_sha256=preview["sha256"])
    assert (tmp_path / "a.py").read_text(encoding="utf-8") == "x = 2\n"
    # Saving a brand-new file with no expectation still works, and a
    # matching expectation saves.
    fresh = file_preview(tmp_path, "a.py")
    out = write_workspace_file(tmp_path, "a.py", "x = 3\n",
                               expected_sha256=fresh["sha256"])
    assert out["sha256"] != fresh["sha256"]


def _fe(rel):
    return (_ROOT / "mainfiles" / "frontend" / "js" / rel).read_text(
        encoding="utf-8")


def test_frontend_creative_finishing_wiring():
    image = _fe("features/image/image.js")
    for label in ("Brighter", "More contrast", "Vivid colour", "Sharpen",
                  "Blur a little", "Square crop", "Smaller JPG"):
        assert label in image, label
    voice = _fe("features/voice/studio.js")
    assert "vsDownloadAudio" in voice
    assert "vsCopyTranscript" in voice
    assert "vsDownloadTranscript" in voice
    assert 'id="vsSttOut" rows="4" aria-label="Transcription" readonly' \
        not in voice  # transcript is editable before copy/download
    studio = _fe("features/media/studio.js")
    for marker in ('data-subtitle-download="srt"',
                   'data-subtitle-download="vtt"',
                   'data-subtitle-download="ass"', "subtitleFiles"):
        assert marker in studio, marker
    poster = _fe("features/design/poster-canvas.js")
    assert "event.key.toLowerCase() === 'd'" in poster  # Ctrl+D duplicate
    code = _fe("features/code-agent/code-agent.js")
    assert "expected_sha256" in code
