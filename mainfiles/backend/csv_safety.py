"""csv_safety.py — formula-injection guard for CSV exports.

FIX10-SEC: the budget/spreadsheet/document CSV exports already
prefixed formula-shaped cells, but the web-extract table CSV
(remote page content), the data-analysis dataset CSV and the
everyday JSON/CSV tools wrote cells verbatim — a cell starting
with ``=``/``+``/``-``/``@`` (after blanks spreadsheet apps
skip) executes as a formula when the file is opened in Excel /
Sheets. One shared guard; non-string values pass through.
"""
from __future__ import annotations


def csv_safe_cell(value):
    if isinstance(value, str) and \
            value.lstrip(" \t\r\n")[:1] in ("=", "+", "-", "@"):
        return "'" + value
    return value
