"""Source preservation and bounded local reads for sandboxed Design previews."""
from base64 import b64encode

from backend import design_preview


def test_preview_embeds_direct_assets_and_preserves_other_html(tmp_path):
    project = tmp_path / "project"
    nested = project / "pages"
    nested.mkdir(parents=True)
    entry = nested / "index.html"
    stylesheet = b"h1 { color: navy }"
    (project / "theme.css").write_bytes(stylesheet)
    (nested / "page.js").write_text("document.title = 'Fixture';", encoding="utf-8")
    (nested / "photo.png").write_bytes(b"image fixture bytes")
    (tmp_path / "other.css").write_text("unrelated fixture", encoding="utf-8")
    source = (
        '<!doctype html>\n<!-- preview fixture -->\n<html lang="en">\n'
        '<link rel="stylesheet" href="../theme.css?v=1">\n'
        '<link rel="stylesheet" href="../../other.css">\n'
        '<link rel="stylesheet" href="https://example.invalid/remote.css">\n'
        '<title>Compact fixture</title><script defer src="page.js"></script><h1>Heading</h1>\n'
        '<script type="module" src="page.js"></script>\n'
        '<p>Original &amp; exact text</p>\n<img src="photo.png" alt="A &amp; B" />\n</html>'
    )
    entry.write_text(source, encoding="utf-8")

    preview = design_preview.prepare_design_preview(entry, project)
    assert preview is not None
    assert f'data:text/css;base64,{b64encode(stylesheet).decode("ascii")}' in preview
    assert '<script defer src="data:text/javascript;base64,' in preview
    assert '<title>Compact fixture</title><script defer' in preview
    assert '</script><h1>Heading</h1>' in preview
    assert '<script type="module" src="page.js"></script>' in preview
    assert '<img src="data:image/png;base64,' in preview and 'alt="A &amp; B" />' in preview
    assert '<!-- preview fixture -->' in preview and '<p>Original &amp; exact text</p>' in preview
    assert 'href="../../other.css"' in preview and 'unrelated fixture' not in preview
    assert 'href="https://example.invalid/remote.css"' in preview
    assert entry.read_text(encoding="utf-8") == source


def test_preview_respects_base_element_and_byte_limits(tmp_path, monkeypatch):
    entry = tmp_path / "index.html"
    source = '<link rel="stylesheet" href="theme.css">'
    (tmp_path / "theme.css").write_bytes(b'body{}')
    entry.write_text(source + '<base href="./another/">', encoding="utf-8")
    assert design_preview.prepare_design_preview(entry, tmp_path) is None

    entry.write_text(source, encoding="utf-8")
    monkeypatch.setattr(design_preview, "_MAX_ASSET_BYTES", 5)
    assert design_preview.prepare_design_preview(entry, tmp_path) is None
    monkeypatch.setattr(design_preview, "_MAX_HTML_BYTES", 10)
    assert design_preview.prepare_design_preview(entry, tmp_path) is None


def test_preview_limits_references_and_falls_back_after_a_parse_error(tmp_path, monkeypatch):
    entry = tmp_path / "index.html"
    source = '<link rel="stylesheet" href="theme.css"><img src="photo.png">'
    (tmp_path / "theme.css").write_bytes(b"body{}")
    (tmp_path / "photo.png").write_bytes(b"image fixture bytes")
    entry.write_text(source, encoding="utf-8")
    monkeypatch.setattr(design_preview, "_MAX_ASSET_REFERENCES", 1)
    preview = design_preview.prepare_design_preview(entry, tmp_path)
    assert preview is not None and "data:text/css" in preview and '<img src="photo.png">' in preview
    def reject_markup(_parser, _source):
        raise ValueError("Fixture parse error")

    monkeypatch.setattr(design_preview._AssetRewriter, "feed", reject_markup)
    assert design_preview.prepare_design_preview(entry, tmp_path) is None
