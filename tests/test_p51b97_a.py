"""P51B97-A: BibTeX field escaping (#70 writing tools re-audit).

Probed at base: build_bibtex emitted &, %, $, #, _, ~, ^, \\ and braces
verbatim, so a title like "100% ..." commented out the rest of the
line in LaTeX/BibTeX and a stray } closed the field early.
"""

from backend.writing_tools import build_bibtex


def test_bibtex_escapes_percent_and_ampersand():
    bibtex, _ = build_bibtex(
        "Costs & Benefits: 100% Revised", ["Jane Doe"], 2024, venue="J. A&B"
    )
    assert r"title = {Costs \& Benefits: 100\% Revised}," in bibtex
    assert r"journal = {J. A\&B}," in bibtex


def test_bibtex_escapes_dollar_hash_underscore():
    bibtex, _ = build_bibtex("Price $5 #1 under_score", ["Jane Doe"], 2024)
    assert r"title = {Price \$5 \#1 under\_score}," in bibtex


def test_bibtex_escapes_braces_tilde_caret_backslash():
    bibtex, _ = build_bibtex(r"A {B} ~x ^y \z", ["Jane Doe"], 2024)
    assert r"title = {A \{B\} \textasciitilde{}x \textasciicircum{}y \textbackslash{}z}," in bibtex


def test_bibtex_escapes_author_but_keeps_and_join():
    bibtex, _ = build_bibtex("T", ["Doe & Roe", "Smith_Jr"], 2024)
    assert r"author = {Doe \& Roe and Smith\_Jr}," in bibtex


def test_bibtex_plain_values_unchanged():
    bibtex, key = build_bibtex(
        "Neural Approaches to Writing",
        ["Jane Doe", "John Smith"],
        2024,
        venue="Journal of Writing",
    )
    assert key == "doe2024neural"
    assert "author = {Jane Doe and John Smith}," in bibtex
    assert "title = {Neural Approaches to Writing}," in bibtex
    assert "journal = {Journal of Writing}," in bibtex
