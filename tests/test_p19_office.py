"""P19-OFFICE: office import fidelity — nothing silently lost/mangled.

Real data-filled files (the shape a person actually uploads: a Word
report with a table between paragraphs, a deck with a table + speaker
notes, a semicolon CSV from Excel, a sheet wider/taller than the
extraction window, a PDF invoice table) must come in with their
structure intact, in order, and with honest notes where extraction
stops. No AI, no network.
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


def _extract(tmp_path, name, write, ext):
    from backend.document import extract_text

    path = tmp_path / name
    write(path)
    return extract_text(path, ext)


# ------------------------------------------------------------------ DOCX
def test_docx_table_stays_between_paragraphs_as_rows(tmp_path):
    from docx import Document

    def write(path):
        doc = Document()
        doc.add_paragraph("Before the table")
        table = doc.add_table(rows=2, cols=3)
        for i, row in enumerate([["Name", "Qty", "Price"],
                                 ["Basmati Rice", "2", "100"]]):
            for j, value in enumerate(row):
                table.rows[i].cells[j].text = value
        doc.add_paragraph("After the table")
        doc.save(path)

    out = _extract(tmp_path, "report.docx", write, "docx")
    assert out.index("Before the table") < out.index("Basmati Rice")
    assert out.index("Basmati Rice") < out.index("After the table")
    # Row structure survives: cells of one row on one line.
    assert "| Name | Qty | Price |" in out
    assert "| Basmati Rice | 2 | 100 |" in out


def test_docx_header_footer_and_merged_cell_once(tmp_path):
    from docx import Document

    def write(path):
        doc = Document()
        doc.sections[0].header.paragraphs[0].text = "Quarterly report"
        doc.sections[0].footer.paragraphs[0].text = "Page footer note"
        doc.add_paragraph("Body text")
        table = doc.add_table(rows=1, cols=2)
        table.rows[0].cells[0].merge(table.rows[0].cells[1])
        table.rows[0].cells[0].text = "Merged heading"
        doc.save(path)

    out = _extract(tmp_path, "h.docx", write, "docx")
    assert "Quarterly report" in out
    assert "Page footer note" in out
    assert out.count("Merged heading") == 1


def test_docx_footnote_round_trip(tmp_path):
    # Sangam's own DOCX export writes real Word footnotes (P14); bringing
    # that file back in must not drop the note.
    from backend.document_export import export_document

    result = export_document(
        "T", "Hello world.[^1]\n\n[^1]: A footnote note.",
        "document", "docx")
    out = _extract(tmp_path, "fn.docx",
                   lambda p: p.write_bytes(result.data), "docx")
    assert "Hello world." in out
    assert "A footnote note." in out


# ------------------------------------------------------------------ PPTX
def test_pptx_table_notes_and_grouped_text(tmp_path):
    from pptx import Presentation
    from pptx.enum.shapes import MSO_SHAPE
    from pptx.util import Inches

    def write(path):
        prs = Presentation()
        slide = prs.slides.add_slide(prs.slide_layouts[6])
        box = slide.shapes.add_textbox(Inches(1), Inches(0.5),
                                       Inches(4), Inches(1))
        box.text_frame.text = "Prices"
        frame = slide.shapes.add_table(2, 2, Inches(1), Inches(2),
                                       Inches(4), Inches(1))
        for i, row in enumerate([["Item", "Cost"], ["Tea", "10"]]):
            for j, value in enumerate(row):
                frame.table.cell(i, j).text = value
        group = slide.shapes.add_group_shape()
        shape = group.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(1),
                                       Inches(4), Inches(2), Inches(1))
        shape.text_frame.text = "Grouped label"
        slide.notes_slide.notes_text_frame.text = "Mention the discount"
        prs.save(path)

    out = _extract(tmp_path, "deck.pptx", write, "pptx")
    assert "| Item | Cost |" in out
    assert "| Tea | 10 |" in out
    assert "Grouped label" in out
    assert "Speaker notes: Mention the discount" in out


def test_pptx_chart_data_comes_in(tmp_path):
    from pptx import Presentation
    from pptx.chart.data import ChartData
    from pptx.enum.chart import XL_CHART_TYPE
    from pptx.util import Inches

    def write(path):
        prs = Presentation()
        slide = prs.slides.add_slide(prs.slide_layouts[6])
        data = ChartData()
        data.categories = ["Jan", "Feb"]
        data.add_series("Sales", (10, 20))
        slide.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(1),
                               Inches(1), Inches(5), Inches(3), data)
        prs.save(path)

    out = _extract(tmp_path, "chart.pptx", write, "pptx")
    assert "Jan" in out and "Sales" in out and "20" in out


# ------------------------------------------------------------------- CSV
@pytest.mark.parametrize("body,expected", [
    ("name;city\nAsha;Pune\n", ("Asha", "Pune")),
    ("name\tcity\nAsha\tPune\n", ("Asha", "Pune")),
    ("name|city\nAsha|Pune\n", ("Asha", "Pune")),
])
def test_csv_delimiters_are_split(tmp_path, body, expected):
    out = _extract(tmp_path, "a.csv",
                   lambda p: p.write_text(body, encoding="utf-8"), "csv")
    for word in expected:
        assert word in out
    assert ";" not in out and "|" not in out and "\t" not in out


def test_csv_latin1_and_leading_zeros_and_na(tmp_path):
    body = "code,name,city\n00123,NA,München\n".encode("latin-1")
    out = _extract(tmp_path, "a.csv", lambda p: p.write_bytes(body), "csv")
    assert "00123" in out          # not coerced to 123
    assert "NA" in out             # not swallowed as missing
    assert "München" in out        # latin-1 fallback, not an error


def test_csv_over_200_rows_says_so(tmp_path):
    body = "a,b\n" + "\n".join(f"{i},{i}" for i in range(300)) + "\n"
    out = _extract(tmp_path, "a.csv",
                   lambda p: p.write_text(body, encoding="utf-8"), "csv")
    assert "only the first 200" in out


def test_tsv_extension_extracts(tmp_path):
    out = _extract(tmp_path, "a.tsv",
                   lambda p: p.write_text("a\tb\n1\t2\n", encoding="utf-8"),
                   "tsv")
    assert "a" in out and "1" in out and "\t" not in out


# ------------------------------------------------------------------ XLSX
def test_xlsx_no_column_padding_and_row_note(tmp_path):
    import openpyxl

    def write(path):
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Data"
        ws.append(["Item", "Qty"])
        for i in range(250):
            ws.append([f"item{i}", i])
        wb.save(path)

    out = _extract(tmp_path, "a.xlsx", write, "xlsx")
    assert "Item, Qty" in out
    # Rows are not padded out to 256 empty columns.
    assert max(len(line) for line in out.splitlines()) < 80
    assert "only the first 200" in out


# ------------------------------------------------------------------- PDF
def test_pdf_aligned_table_reconstructed(tmp_path):
    from backend.document_export import export_document

    content = ("# Invoice\n\n"
               "| Item name | Qty | Price |\n|---|---|---|\n"
               "| Basmati Rice | 2 kg | 100 |\n"
               "| Toor Dal | 1 kg | 80 |\n"
               "| Sunflower Oil | 5 L | 650 |\n\n"
               "Thank you for your order.\n")
    result = export_document("Invoice", content, "document", "pdf")
    out = _extract(tmp_path, "inv.pdf",
                   lambda p: p.write_bytes(result.data), "pdf")
    # P51B88-B: the PDF now renders a real aligned table, so
    # extraction yields cell rows without markdown pipes; the
    # old pin expected the literal "| ... |" source to leak.
    assert "Item name Qty Price" in out
    assert "Basmati Rice 2 kg 100" in out
    assert "Toor Dal 1 kg 80" in out
    assert "Sunflower Oil 5 L 650" in out
    assert "|" not in out
    assert "Thank you for your order." in out


def test_pdf_prose_is_not_turned_into_a_table(tmp_path):
    from backend.document_export import export_document

    content = ("This is a normal paragraph with several words that "
               "should wrap nicely across the page width for reading "
               "by a person, with no table anywhere in it at all.\n\n"
               "A second paragraph follows here to be sure.\n")
    result = export_document("Notes", content, "document", "pdf")
    out = _extract(tmp_path, "n.pdf",
                   lambda p: p.write_bytes(result.data), "pdf")
    assert "normal paragraph" in out
    assert "| ---" not in out
