"""P20-OFFICE: ODT/ODS/ODP import + DOCX text boxes/endnotes/comments.

The Phase 19 leftovers, closed with real-shaped files: an ODF text
document with a table, text box, footnote and comment; a spreadsheet
with typed cells, a formula and repeated rows/columns; a presentation
with pages and speaker notes; and a Word file carrying a text box
(with its VML fallback twin), endnotes and comments. No AI, no
network, no new dependency — ODF is zip + XML, read with the stdlib.
"""
from __future__ import annotations

import io
import os
import sys
import zipfile
from pathlib import Path

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

import pytest  # noqa: E402

_NS = (
    'xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" '
    'xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0" '
    'xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0" '
    'xmlns:draw="urn:oasis:names:tc:opendocument:xmlns:drawing:1.0" '
    'xmlns:presentation="urn:oasis:names:tc:opendocument:xmlns:'
    'presentation:1.0" '
    'xmlns:dc="http://purl.org/dc/elements/1.1/" '
    'xmlns:xlink="http://www.w3.org/1999/xlink"'
)
_MIME = {
    "odt": "application/vnd.oasis.opendocument.text",
    "ods": "application/vnd.oasis.opendocument.spreadsheet",
    "odp": "application/vnd.oasis.opendocument.presentation",
}


def _odf_bytes(ext: str, body: str, styles: str = "") -> bytes:
    content = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        f"<office:document-content {_NS} office:version=\"1.2\">"
        f"<office:body>{body}</office:body></office:document-content>"
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        # ODF requires the mimetype member first and stored.
        zf.writestr(zipfile.ZipInfo("mimetype"), _MIME[ext],
                    compress_type=zipfile.ZIP_STORED)
        zf.writestr("content.xml", content, zipfile.ZIP_DEFLATED)
        if styles:
            zf.writestr("styles.xml", styles, zipfile.ZIP_DEFLATED)
        zf.writestr("META-INF/manifest.xml", "<manifest/>",
                    zipfile.ZIP_DEFLATED)
    return buf.getvalue()


def _extract(tmp_path, name, data: bytes, ext: str) -> str:
    from backend.document import extract_text

    path = tmp_path / name
    path.write_bytes(data)
    return extract_text(path, ext)


# ------------------------------------------------------------------- ODT
def test_odt_heading_table_textbox_note_and_comment(tmp_path):
    body = """<office:text>
      <text:h text:outline-level="1">Quarterly Report</text:h>
      <text:p>Revenue grew<text:note text:note-class="footnote">
        <text:note-citation>1</text:note-citation>
        <text:note-body><text:p>Audited figures.</text:p></text:note-body>
        </text:note> this quarter.<office:annotation>
        <dc:creator>Priya</dc:creator><text:p>Check this number.</text:p>
        </office:annotation></text:p>
      <table:table table:name="Sales">
        <table:table-row><table:table-cell><text:p>Item</text:p>
          </table:table-cell><table:table-cell><text:p>Qty</text:p>
          </table:table-cell></table:table-row>
        <table:table-row><table:table-cell><text:p>Basmati Rice</text:p>
          </table:table-cell>
          <table:table-cell office:value-type="float" office:value="2">
          <text:p>2</text:p></table:table-cell></table:table-row>
      </table:table>
      <draw:frame><draw:text-box><text:p>Callout: best quarter yet</text:p>
        </draw:text-box></draw:frame>
      <text:list><text:list-item><text:p>First point</text:p>
        </text:list-item><text:list-item><text:p>Second point</text:p>
        </text:list-item></text:list>
      <text:p>Closing line</text:p>
    </office:text>"""
    out = _extract(tmp_path, "report.odt", _odf_bytes("odt", body), "odt")
    assert "Quarterly Report" in out
    assert "Revenue grew this quarter." in out
    assert "| Item | Qty |" in out
    assert "| Basmati Rice | 2 |" in out
    assert out.index("Revenue grew") < out.index("Basmati Rice")
    assert out.index("Basmati Rice") < out.index("Closing line")
    assert "Callout: best quarter yet" in out
    assert "First point" in out and "Second point" in out
    # Footnote and comment are labelled, not silently dropped or
    # spliced into the sentence they annotate.
    assert "Audited figures." in out
    assert "Priya" in out and "Check this number." in out
    assert "Check this number." not in out.split("Closing line")[0].split(
        "Revenue grew")[1].split("\n")[0]


def test_odt_endnote_labelled_separately(tmp_path):
    body = """<office:text><text:p>Body text<text:note
      text:note-class="endnote"><text:note-citation>i</text:note-citation>
      <text:note-body><text:p>Source: annual survey.</text:p>
      </text:note-body></text:note>.</text:p></office:text>"""
    out = _extract(tmp_path, "a.odt", _odf_bytes("odt", body), "odt")
    assert "Body text." in out
    assert "Endnotes" in out and "Source: annual survey." in out


def test_odt_header_footer_and_deleted_text_not_leaked(tmp_path):
    styles = (
        f'<office:document-styles {_NS} '
        'xmlns:style="urn:oasis:names:tc:opendocument:xmlns:style:1.0">'
        "<office:master-styles><style:master-page>"
        "<style:header><text:p>Company Confidential</text:p></style:header>"
        "<style:footer><text:p>Page footer note</text:p></style:footer>"
        "</style:master-page></office:master-styles>"
        "</office:document-styles>"
    )
    body = """<office:text>
      <text:tracked-changes><text:changed-region>
        <text:deletion><text:p>Secret deleted draft</text:p></text:deletion>
        </text:changed-region></text:tracked-changes>
      <text:p>Final wording</text:p>
    </office:text>"""
    out = _extract(tmp_path, "h.odt", _odf_bytes("odt", body, styles),
                   "odt")
    assert out.index("Company Confidential") < out.index("Final wording")
    assert out.index("Final wording") < out.index("Page footer note")
    assert "Secret deleted draft" not in out


# ------------------------------------------------------------------- ODS
_ODS_BODY = """<office:spreadsheet>
  <table:table table:name="Prices">
    <table:table-row>
      <table:table-cell><text:p>Item</text:p></table:table-cell>
      <table:table-cell><text:p>Price</text:p></table:table-cell>
      <table:table-cell><text:p>When</text:p></table:table-cell>
      <table:table-cell><text:p>Paid</text:p></table:table-cell>
    </table:table-row>
    <table:table-row>
      <table:table-cell><text:p>Rice</text:p></table:table-cell>
      <table:table-cell office:value-type="float" office:value="100.5">
        <text:p>100.50</text:p></table:table-cell>
      <table:table-cell office:value-type="date"
        office:date-value="2026-12-14"><text:p>14/12/2026</text:p>
        </table:table-cell>
      <table:table-cell office:value-type="boolean"
        office:boolean-value="true"><text:p>TRUE</text:p>
        </table:table-cell>
    </table:table-row>
    <table:table-row>
      <table:table-cell><text:p>Total</text:p></table:table-cell>
      <table:table-cell office:value-type="float" office:value="201"
        table:formula="of:=SUM([.B2:.B2])*2"><text:p>201</text:p>
        </table:table-cell>
      <table:table-cell table:number-columns-repeated="3"/>
    </table:table-row>
    <table:table-row table:number-rows-repeated="1048573">
      <table:table-cell table:number-columns-repeated="1024"/>
    </table:table-row>
  </table:table>
  <table:table table:name="Second">
    <table:table-row><table:table-cell><text:p>Other sheet</text:p>
      </table:table-cell></table:table-row>
  </table:table>
</office:spreadsheet>"""


def test_ods_sheets_typed_cells_and_repeats_bounded(tmp_path):
    out = _extract(tmp_path, "prices.ods", _odf_bytes("ods", _ODS_BODY),
                   "ods")
    assert "# Sheet: Prices" in out
    assert "Item, Price, When, Paid" in out
    assert "Rice, 100.5, 2026-12-14, TRUE" in out
    assert "Total, 201" in out
    assert "# Sheet: Second" in out and "Other sheet" in out
    # A million repeated empty rows must not become a million lines.
    assert len(out.splitlines()) < 20


def test_ods_formula_without_cached_value_is_shown(tmp_path):
    body = """<office:spreadsheet><table:table table:name="S">
      <table:table-row>
        <table:table-cell office:value-type="float" office:value="3">
          <text:p>3</text:p></table:table-cell>
        <table:table-cell table:formula="of:=SUM([.A1:.A1])">
          </table:table-cell>
      </table:table-row></table:table></office:spreadsheet>"""
    out = _extract(tmp_path, "f.ods", _odf_bytes("ods", body), "ods")
    assert "SUM" in out  # the formula, not a silently empty cell


# ------------------------------------------------------------------- ODP
def test_odp_pages_text_table_and_speaker_notes(tmp_path):
    body = """<office:presentation>
      <draw:page draw:name="Intro">
        <draw:frame><draw:text-box><text:p>Welcome everyone</text:p>
          </draw:text-box></draw:frame>
        <presentation:notes><draw:frame><draw:text-box>
          <text:p>Remember to smile</text:p></draw:text-box></draw:frame>
          </presentation:notes>
      </draw:page>
      <draw:page draw:name="Prices">
        <draw:frame><draw:text-box><text:p>Our prices</text:p>
          </draw:text-box></draw:frame>
        <table:table><table:table-row>
          <table:table-cell><text:p>Plan</text:p></table:table-cell>
          <table:table-cell><text:p>Cost</text:p></table:table-cell>
          </table:table-row><table:table-row>
          <table:table-cell><text:p>Basic</text:p></table:table-cell>
          <table:table-cell><text:p>Free</text:p></table:table-cell>
          </table:table-row></table:table>
      </draw:page>
    </office:presentation>"""
    out = _extract(tmp_path, "deck.odp", _odf_bytes("odp", body), "odp")
    assert "# Slide 1" in out and "Welcome everyone" in out
    assert "Speaker notes: Remember to smile" in out
    assert "# Slide 2" in out and "| Plan | Cost |" in out
    assert "| Basic | Free |" in out
    assert out.index("Welcome everyone") < out.index("Our prices")


def test_odf_corrupt_file_is_honest_not_empty(tmp_path):
    out = _extract(tmp_path, "bad.odt", b"this is not a zip", "odt")
    assert "Could not extract" in out and "odt" in out.lower()


def test_odf_zip_without_content_xml_is_honest(tmp_path):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("mimetype", _MIME["ods"])
    out = _extract(tmp_path, "empty.ods", buf.getvalue(), "ods")
    assert "Could not extract" in out


# ------------------------------------------------------------------ DOCX
def _docx_with_extras(tmp_path) -> Path:
    from docx import Document

    path = tmp_path / "memo.docx"
    doc = Document()
    doc.add_paragraph("Main body text.")
    doc.save(path)
    w = ('xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/'
         '2006/main"')
    mc = 'xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006"'
    v = 'xmlns:v="urn:schemas-microsoft-com:vml"'
    textbox = (
        f"<w:p {w} {mc} {v}><w:r><mc:AlternateContent><mc:Choice>"
        "<w:drawing><w:txbxContent><w:p><w:r><w:t>Sidebar callout"
        "</w:t></w:r></w:p></w:txbxContent></w:drawing></mc:Choice>"
        "<mc:Fallback><w:pict><v:shape><v:textbox><w:txbxContent>"
        "<w:p><w:r><w:t>Sidebar callout</w:t></w:r></w:p>"
        "</w:txbxContent></v:textbox></v:shape></w:pict></mc:Fallback>"
        "</mc:AlternateContent></w:r></w:p>"
    )
    endnotes = (
        f'<?xml version="1.0"?><w:endnotes {w}>'
        '<w:endnote w:type="separator" w:id="-1"><w:p/></w:endnote>'
        '<w:endnote w:id="1"><w:p><w:r><w:t>Endnote source text.</w:t>'
        "</w:r></w:p></w:endnote></w:endnotes>"
    )
    comments = (
        f'<?xml version="1.0"?><w:comments {w}>'
        '<w:comment w:id="0" w:author="Arjun" w:date="2026-12-14T10:00:00Z">'
        "<w:p><w:r><w:t>Please recheck this figure.</w:t></w:r></w:p>"
        "</w:comment></w:comments>"
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(path) as zin, zipfile.ZipFile(buf, "w") as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename == "word/document.xml":
                xml = data.decode()
                xml = xml.replace("</w:body>", textbox + "</w:body>")
                data = xml.encode()
            zout.writestr(item.filename, data)
        zout.writestr("word/endnotes.xml", endnotes)
        zout.writestr("word/comments.xml", comments)
    path.write_bytes(buf.getvalue())
    return path


def test_docx_textbox_endnotes_and_comments(tmp_path):
    from backend.document import extract_text

    out = extract_text(_docx_with_extras(tmp_path), "docx")
    assert "Main body text." in out
    # Text box kept, exactly once (the VML fallback is the same box).
    assert out.count("Sidebar callout") == 1
    assert "Endnotes" in out and "Endnote source text." in out
    assert "Comments" in out
    assert "Arjun" in out and "Please recheck this figure." in out


# ------------------------------------------------------- XLSX formula gap
def test_xlsx_formula_without_cached_value_is_shown(tmp_path):
    from backend.document import extract_text
    from openpyxl import Workbook

    path = tmp_path / "calc.xlsx"
    wb = Workbook()
    ws = wb.active
    ws["A1"] = 3
    ws["B1"] = "=SUM(A1:A1)"  # openpyxl writes no cached value
    wb.save(path)
    out = extract_text(path, "xlsx")
    assert "SUM(A1:A1)" in out


# ---------------------------------------------------------- upload surfaces
def test_odf_accepted_on_every_upload_surface():
    from backend.api_routes.common import ALLOWED_MIME_TYPES
    from backend.api_routes.files_routes import FILE_KINDS
    from backend.config import settings
    from backend.kb_sync import SYNCABLE_EXTENSIONS

    for ext in ("odt", "ods", "odp"):
        assert ext in settings.ALLOWED_UPLOAD_EXTENSIONS
        assert _MIME[ext] in ALLOWED_MIME_TYPES[ext]
        assert ext in SYNCABLE_EXTENSIONS
    assert "odt" in FILE_KINDS["documents"]
    assert "odp" in FILE_KINDS["documents"]
    assert "ods" in FILE_KINDS["data"]


def test_odf_magic_bytes_match_allowlist(tmp_path):
    magic = pytest.importorskip("magic")
    from backend.api_routes.common import ALLOWED_MIME_TYPES

    for ext, body in (("odt", "<office:text><text:p>x</text:p>"
                               "</office:text>"),
                      ("ods", _ODS_BODY),
                      ("odp", "<office:presentation/>")):
        detected = magic.Magic(mime=True).from_buffer(
            _odf_bytes(ext, body))
        assert detected in ALLOWED_MIME_TYPES[ext], (ext, detected)


def test_frontend_accept_lists_include_odf():
    index = (_ROOT / "mainfiles/frontend/index.html").read_text(encoding="utf-8")
    files = (_ROOT / "mainfiles/frontend/js/features/knowledge/"
             "files.js").read_text(encoding="utf-8")
    constants = (_ROOT / "mainfiles/frontend/js/shared/"
                 "constants.js").read_text(encoding="utf-8")
    sheet = (_ROOT / "mainfiles/frontend/js/features/create/"
             "spreadsheet.js").read_text(encoding="utf-8")
    for ext in (".odt", ".ods", ".odp"):
        assert ext in index and ext in files
    for ext in ("odt", "ods", "odp"):
        assert ext in constants
    assert ".ods" in sheet


# ------------------------------------------------------- spreadsheet import
def test_spreadsheet_import_ods_values_and_formula():
    from backend.spreadsheet import import_sheet_file

    wb = import_sheet_file("prices.ods", _odf_bytes("ods", _ODS_BODY))
    sheet = wb["sheets"][0]
    assert sheet["name"] == "Prices"
    assert sheet["cells"]["A1"]["v"] == "Item"
    assert sheet["cells"]["A2"]["v"] == "Rice"
    assert sheet["cells"]["B2"]["v"] == "100.5"
    assert sheet["cells"]["C2"]["v"] == "2026-12-14"
    assert sheet["cells"]["D2"]["v"] == "TRUE"
    # Formula translated to Sangam's own syntax, not dropped or raw ODF.
    assert sheet["cells"]["B3"]["v"] == "=SUM(B2:B2)*2"
    assert wb["sheets"][1]["cells"]["A1"]["v"] == "Other sheet"


def test_spreadsheet_import_ods_sniffed_without_extension():
    from backend.spreadsheet import import_sheet_file

    wb = import_sheet_file("download", _odf_bytes("ods", _ODS_BODY))
    assert wb["sheets"][0]["cells"]["A1"]["v"] == "Item"


def test_spreadsheet_import_ods_beyond_caps_refused_honestly():
    from backend.spreadsheet import SpreadsheetError, import_sheet_file

    body = """<office:spreadsheet><table:table table:name="S">
      <table:table-row table:number-rows-repeated="6000">
        <table:table-cell/></table:table-row>
      <table:table-row><table:table-cell><text:p>too far</text:p>
        </table:table-cell></table:table-row>
      </table:table></office:spreadsheet>"""
    with pytest.raises(SpreadsheetError):
        import_sheet_file("big.ods", _odf_bytes("ods", body))
