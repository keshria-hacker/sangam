"""FIX21-SEC/CONTENT (fix-and-perfect round 21): regression pins.

Defects found by the sweep and fixed here:
1. Fixed-host SSRF path traversal: GitHub owner/repo shapes in
   automation integrations, the connector issue id, the skills
   importer and the CI-status fetcher all accepted ".." segments
   (or raw request-body repo/commit), so the api.github.com URL
   normalised out of /repos/ and the stored/env token rode to a
   different GitHub API path. Connector item ids were quoted with
   quote()'s default safe="/", reaching subpaths on fixed hosts.
2. Secret scrub: compound space labels ("session token X",
   "client secret X", "api-key X"), "secret/private key is X",
   "bearer: X", PGPASSWORD=/pass= and cvv/2fa/auth/login codes
   rode through both lists. IPv6 addresses were not PII-redacted
   (IPv4 was).
3. Knowledge feed entry links used a scheme regex, so
   https://trusted@evil passed and the title hid the real host;
   slide pictures rendered any deck src, so an imported/model
   deck fetched an external tracker on open despite the editor's
   "nothing is fetched" promise.
4. Notebook backlinks fetched notes by id alone (index rows were
   notebook-scoped, the note fetch was not).
5. Plain language: watched-folders "re-ingested/auto-poll/stale",
   fit "Embeddings model", eval "Import corpus", settings toast
   "embedding:", backend "ingestion limit"/"chunk_index" details.
6. README latest milestone still said round 19 after the
   round-20 seam.

SAFETY: synthetic secrets only, built dynamically; no network
(the CI fetcher cases are refused before any request).
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _read(rel: str) -> str:
    return (_ROOT / rel).read_text(encoding="utf-8")


# ---------------------------------------------------------------------------
# 1. Fixed-host path traversal
# ---------------------------------------------------------------------------

def test_github_target_dot_segments_refused():
    from backend.automation_integrations import validate_integration

    for bad in ("../..", "../repo", "owner/..", "./repo", "owner/.",
                "-owner/repo", "own.er/repo"):
        assert validate_integration("github", bad, "x") is not None, bad
    for good in ("acme/sangam", "acme/.github", "a-b/c_d.e"):
        assert validate_integration("github", good, "x") is None, good


def test_connector_issue_dot_segments_refused():
    from backend.connector_backends import BackendError, GitHubBackend

    backend = GitHubBackend("synthetic")
    for bad in ("../..#1", "../repo#1", "owner/..#1"):
        with pytest.raises(BackendError):
            backend._parse_issue(bad)
    assert backend._parse_issue("acme/sangam#12") == ("acme", "sangam", "12")
    # Item ids must not keep a raw slash into the fixed-host path.
    src = _read("mainfiles/backend/connector_backends.py")
    assert "quote(mid)" not in src and "quote(fid)" not in src
    assert "quote(pid)" not in src


def test_skills_importer_dot_segments_refused():
    from backend.skills.importer import _validate_owner_repo_skill

    for args in (("..", "repo", "skill"), ("owner", "..", "skill"),
                 ("owner", "repo", ".."), (".", "repo", "skill")):
        with pytest.raises(ValueError):
            _validate_owner_repo_skill(*args)
    _validate_owner_repo_skill("acme", "sangam", "web-search")


def test_ci_fetcher_refuses_traversal_before_network():
    from backend.run_verification import _default_ci_fetcher

    for repo, commit in (("../../user", "abc1234"), ("acme/..", "abc1234"),
                         ("acme/sangam", "../../user"),
                         ("acme/sangam", "a//b"), ("", "abc1234")):
        out = _default_ci_fetcher(repo, commit, 1.0)
        assert out["available"] is False
        assert "owner/name" in out["detail"]


# ---------------------------------------------------------------------------
# 2. Secret scrub + IPv6 PII
# ---------------------------------------------------------------------------

def test_scrub_compound_and_env_forms_both_lists():
    from backend.contracts import redact_error_message
    from backend.response_events import redact_secrets

    value = "abcd" * 4 + "1234567890"
    secret = "hunter" + "2secret9"
    cases = [
        f"session token {value}", f"refresh token {value}",
        f"client secret {value}", f"webhook secret {value}",
        f"api-key {value}", f"secret key is {value}",
        f"private key is {value}", f"bearer: {value}",
        f"PGPASSWORD={secret}", f"pass={secret}",
        "cvv: 123", "cvv is 123", "2fa code: 482913",
        "auth code: 482913", "login code 482913",
    ]
    for text in cases:
        for scrub in (redact_secrets, redact_error_message):
            out = scrub(text)
            assert value not in out, (text, out)
            assert secret not in out, (text, out)
            assert "482913" not in out, (text, out)


def test_scrub_compound_false_positives_survive():
    from backend.contracts import redact_error_message
    from backend.response_events import redact_secrets

    for text in (
        "session token expired",
        "client secret is required",
        "api key is missing from settings",
        "the secret key is that we practise",
        "pass=true",
        "auth code is sent to your phone",
        "login code expired",
    ):
        assert redact_secrets(text) == text
        assert redact_error_message(text) == text


def test_pii_ipv6_redacted_time_and_mac_survive():
    from backend.response_events import redact_secrets_and_pii

    for text in ("addr 2001:db8:85a3::8a2e:370:7334 end",
                 "addr fe80::1ff:fe23:4567:890a end",
                 "addr 2001:0db8:85a3:0000:0000:8a2e:0370:7334 end"):
        out = redact_secrets_and_pii(text)
        assert "2001" not in out and "fe80" not in out, (text, out)
    assert redact_secrets_and_pii("time 12:34:56 end") == "time 12:34:56 end"
    mac = "mac AA:BB:CC:DD:EE:FF end"
    assert redact_secrets_and_pii(mac) == mac


# ---------------------------------------------------------------------------
# 3. Feed-link userinfo + slide picture fetch
# ---------------------------------------------------------------------------

def test_knowledge_feed_links_use_weblink():
    src = _read("mainfiles/frontend/js/features/knowledge/knowledge.js")
    assert "webLink(entry.url)" in src
    assert "/^https?:\\/\\//.test(entry.url" not in src


def test_slide_pictures_embedded_raster_only():
    src = _read("mainfiles/frontend/js/features/create/slide_editor.js")
    assert "data:image\\/(png|jpeg|gif|webp);base64," in src
    assert 'src="${escapeHtml(block.src' not in src
    assert "picture not embedded in this deck" in src


# ---------------------------------------------------------------------------
# 4. Backlinks scoped fetch
# ---------------------------------------------------------------------------

def test_backlinks_fetch_scoped_to_notebook_and_owner():
    src = _read("mainfiles/backend/api_routes/notebooks_routes.py")
    assert "NotebookNote.notebook_id == notebook.id" in src
    assert "NotebookNote.user_id == user.id" in src


# ---------------------------------------------------------------------------
# 5/6. Plain language + docs drift
# ---------------------------------------------------------------------------

def test_plain_language_leftovers():
    watched = _read(
        "mainfiles/frontend/js/features/knowledge/watched_folders.js")
    assert "re-ingested only" not in watched and "auto-poll interval to sync" not in watched
    fit = _read("mainfiles/frontend/js/features/create/fit.js")
    assert "Embeddings model — not runnable" not in fit
    assert "Search-matching model (embeddings)" in fit
    evals = _read("mainfiles/frontend/js/features/runs/evalsuites.js")
    assert 'aria-label="Import corpus"' not in evals
    sections = _read("mainfiles/frontend/js/features/settings/sections.js")
    assert "embedding: ${embedding}" not in sections
    knowledge = _read("mainfiles/backend/api_routes/knowledge_routes.py")
    assert "ingestion limit" not in knowledge
    assert "Redirects are not followed for ingestion" not in knowledge
    files = _read("mainfiles/backend/api_routes/files_routes.py")
    assert "chunk_index or element_id" not in files


def test_readme_latest_milestone_is_round_23():
    readme = _read("README.md")
    # After-round-50 README: current state section, no milestone wall.
    # Suite X: the short human README no longer carries
    # milestone counts/sizes; current truth lives in
    # CURRENT_STATE, linked from the README.
    assert "fix-and-perfect round 50 is complete" in readme
    assert "729 Implemented / 4 Partially" in readme
    assert "docs/planning/CURRENT_STATE.md" in readme
    assert "Not perfect yet" in readme
