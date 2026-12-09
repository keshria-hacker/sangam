"""SG-0652 port-aware scope (D-BR-7) + SG-0659 driver parity.

A bare host pattern admits only the scheme's default port (443 https /
80 http); a pinned ``host:port`` pattern admits only its port. The
rule lives in Python ``check_scope`` (used by the route, the wrapper
and ``validate_download_url``) and identically in the driver's
``isUrlInScope`` — the node vectors below run the shipped driver
source, not a copy (the SG-0659 precedent in
tests/test_p1_security_browser.py).
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

import pytest
from backend.security_guardrails import check_scope, validate_download_url

# ------------------------------------------------------------ Python side

def test_check_scope_default_ports():
    assert check_scope("https://example.com/app", ["example.com"])
    assert check_scope("https://example.com:443/app", ["example.com"])
    assert check_scope("http://example.com/app", ["example.com"])
    assert check_scope("http://example.com:80/app", ["example.com"])
    assert check_scope("app.example.com", ["*.example.com"])  # bare host: https default
    assert check_scope("https://app.example.com/", ["*.example.com"])


def test_check_scope_bare_pattern_rejects_non_default_port():
    # D-BR-7: this is the gap being closed — a bare pattern no longer
    # admits a non-default port.
    assert not check_scope("https://example.com:8443/app", ["example.com"])
    assert not check_scope("https://app.example.com:8443/", ["*.example.com"])
    assert not check_scope("http://example.com:8080/app", ["example.com"])
    assert not check_scope("https://example.com:80/app", ["example.com"])


def test_check_scope_pinned_port():
    assert check_scope("https://example.com:8443/app", ["example.com:8443"])
    assert check_scope("https://app.example.com:8443/", ["*.example.com:8443"])
    assert check_scope("http://example.com:8080/app", ["example.com:8080"])
    # A pinned pattern admits ONLY its port — not the default, not another.
    assert not check_scope("https://example.com/app", ["example.com:8443"])
    assert not check_scope("https://example.com:443/app", ["example.com:8443"])
    assert not check_scope("https://example.com:9443/app", ["example.com:8443"])
    assert not check_scope("https://app.example.com:8443/", ["*.example.com:9443"])
    assert not check_scope("https://example.com:8443/app", ["*.example.com:8443"])  # apex


def test_check_scope_port_edge_cases():
    assert not check_scope("https://example.com:99999/app", ["example.com"])
    assert not check_scope("https://example.com:99999/app", ["example.com:99999"])
    assert not check_scope("https://example.com/app", ["example.com:abc"])  # not a pin
    assert not check_scope("ftp://example.com/app", ["example.com"])  # unknown scheme
    assert not check_scope("https://example.com/app", [])
    assert not check_scope("", ["example.com"])


def test_validate_download_url_port_rules():
    assert validate_download_url(
        "https://app.example.com:8443/files/report.pdf", ["*.example.com:8443"])
    with pytest.raises(ValueError, match="out of scope"):
        validate_download_url(
            "https://app.example.com:8443/files/report.pdf", ["*.example.com"])
    with pytest.raises(ValueError, match="out of scope"):
        validate_download_url(
            "https://app.example.com/files/report.pdf", ["*.example.com:8443"])
    # The default-port URL still passes a bare pattern.
    assert validate_download_url(
        "https://app.example.com/files/report.pdf", ["*.example.com"])


def test_valid_pattern_accepts_and_rejects_port_pins():
    from backend.api_routes.security_routes import _valid_pattern

    assert _valid_pattern("example.com")
    assert _valid_pattern("*.example.com")
    assert _valid_pattern("example.com:8443")
    assert _valid_pattern("*.example.com:8443")
    assert _valid_pattern("example.com:1")
    assert _valid_pattern("example.com:65535")
    assert not _valid_pattern("example.com:0")
    assert not _valid_pattern("example.com:65536")
    assert not _valid_pattern("example.com:abc")
    assert not _valid_pattern("example.com:")
    assert not _valid_pattern("example.com:8443:8443")
    assert not _valid_pattern("*.example.com:8443:1")


# -------------------------------------------------------------- driver side

def _driver_source() -> str:
    return (_ROOT / "mainfiles" / "backend" / "browser_driver.mjs").read_text(
        encoding="utf-8")


def test_driver_is_url_in_scope_port_vectors():
    """The driver's isUrlInScope implements the same port rule as
    Python check_scope, proven against the shipped source under node."""
    source = _driver_source()
    match = re.search(r"function isUrlInScope\(url, patterns\) \{.*?\n\}\n",
                      source, re.DOTALL)
    assert match, "isUrlInScope not found in the driver"
    vectors = [
        ("https://example.com/app", ["example.com"], True),
        ("https://example.com:443/app", ["example.com"], True),
        ("http://example.com:80/app", ["example.com"], True),
        ("https://app.example.com/", ["*.example.com"], True),
        ("https://example.com:8443/app", ["example.com"], False),
        ("https://app.example.com:8443/", ["*.example.com"], False),
        ("https://example.com:8443/app", ["example.com:8443"], True),
        ("https://app.example.com:8443/", ["*.example.com:8443"], True),
        ("https://example.com/app", ["example.com:8443"], False),
        ("https://example.com:9443/app", ["example.com:8443"], False),
        ("https://example.com:8443/app", ["*.example.com:8443"], False),  # apex
        ("https://evil.com:8443/", ["example.com:8443"], False),
        ("https://example.com/", [], False),
        ("file:///etc/passwd", ["example.com"], False),
        ("not a url", ["example.com"], False),
    ]
    cases = json.dumps(vectors)
    script = (
        match.group(0)
        + f"\nconst cases = {cases};\n"
        + "const bad = cases.filter(([u, p, e]) => isUrlInScope(u, p) !== e);\n"
        + "if (bad.length) { console.error(JSON.stringify(bad)); process.exit(1); }\n"
        + "console.log('driver port-scope vectors OK');\n"
    )
    proc = subprocess.run(["node", "--input-type=module", "-e", script],
                          capture_output=True, text=True, timeout=30, check=False)
    assert proc.returncode == 0, proc.stderr or proc.stdout
