"""Phase 21 P21-PERF-STRESS: cold-start param-analysis cache +
stress/edge quadratics and corrupt-input honesty.

Profiled first (base fd52bdd6, shared machine, CPU time):
- ``import backend.main`` ~4.0 s CPU median, breadth-bound. Inside
  route registration FastAPI's ``analyze_param`` ran 4,312 times
  (0.53 s CPU) for 3,011 distinct (name, annotation, default,
  is_path) definitions — 1,301 repeats, the auth header and common
  ``limit: int = 50`` shapes rebuilt per route. P20 cached shared
  dependants; endpoint/dependency params themselves were not cached.
- Everyday JSON->CSV collected output fields with ``key not in
  fields`` list scans: 8,000 distinct keys (95 KB, far under the
  2M-char cap) cost 0.60 s CPU and grows quadratically — a crafted
  paste near the cap hangs for minutes on a weak laptop.
- Feed extraction deduped categories/attachments with list scans:
  one RSS item with 8,000 categories (223 KB, under the 2 MB body
  cap) cost 0.46 s CPU, quadratic; entries past the 100 cap were
  also fully built then discarded.
- Everyday format tools: deeply nested JSON/XML parses (or is
  refused) but pretty-printing raised RecursionError out of the
  {ok, error} contract.
- LAN cert regeneration wrote key then cert in place: a disk-full /
  crash between them left a mismatched pair (TLS dead on restart)
  and the private key sat at default permissions until a chmod
  after both writes.
"""
import inspect
import json
import os
import stat
import subprocess
import sys
import time
from pathlib import Path

import pytest

os.environ.setdefault("TEST_MODE", "1")

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


# ------------------------------------------------- cold-start param cache

def test_analyze_param_cache_shared_and_exact():
    import backend.api  # noqa: F401 — installs the caches
    import fastapi.dependencies.utils as dep_utils
    from backend.field_adapter_cache import cache_stats

    analyze = dep_utils.analyze_param
    empty = inspect.Signature.empty
    a = analyze(param_name="p21_limit", annotation=int, value=50,
                is_path_param=False)
    b = analyze(param_name="p21_limit", annotation=int, value=50,
                is_path_param=False)
    # Identical definition: shared field, exact alias/default/type.
    assert a.field is b.field
    assert a.field.name == "p21_limit"
    assert a.field.field_info.alias == "p21_limit"
    assert a.field.field_info.default == 50
    assert a.type_annotation is int
    # A different default is a different field (no collision).
    c = analyze(param_name="p21_limit", annotation=int, value=51,
                is_path_param=False)
    assert c.field is not a.field
    assert c.field.field_info.default == 51
    # bool/int defaults never collide (True == 1 in Python).
    d = analyze(param_name="p21_flag", annotation=bool, value=True,
                is_path_param=False)
    e = analyze(param_name="p21_flag", annotation=bool, value=1,
                is_path_param=False)
    assert d.field is not e.field
    # Path vs query classification stays distinct.
    p = analyze(param_name="p21_id", annotation=int, value=empty,
                is_path_param=True)
    q = analyze(param_name="p21_id", annotation=int, value=empty,
                is_path_param=False)
    assert p.field is not q.field
    assert p.field.field_info.in_.value == "path"
    assert q.field.field_info.in_.value == "query"
    assert cache_stats().get("params", 0) > 0


def test_analyze_param_cache_fieldinfo_and_depends_identity():
    import backend.api  # noqa: F401
    import fastapi.dependencies.utils as dep_utils
    from fastapi import Depends, Header

    analyze = dep_utils.analyze_param
    # Same FieldInfo object + same name: hit, alias correct.
    header = Header(default=None)
    a = analyze(param_name="p21_token", annotation=str | None,
                value=header, is_path_param=False)
    b = analyze(param_name="p21_token", annotation=str | None,
                value=header, is_path_param=False)
    assert a.field is b.field
    assert a.field.field_info.alias == "p21-token"
    # Same FieldInfo object under a different name must NOT hit the
    # first entry (stock FastAPI re-derives the alias per name).
    other = Header(default=None)
    c = analyze(param_name="p21_other", annotation=str | None,
                value=other, is_path_param=False)
    assert c.field.field_info.alias == "p21-other"
    # Depends defaults pass through with identity preserved.
    def dep():
        return 1

    depends = Depends(dep)
    d1 = analyze(param_name="p21_dep", annotation=int, value=depends,
                 is_path_param=False)
    d2 = analyze(param_name="p21_dep", annotation=int, value=depends,
                 is_path_param=False)
    assert d1.depends is depends and d2.depends is depends
    assert d1.field is None


def test_analyze_param_errors_not_cached():
    import backend.api  # noqa: F401
    import fastapi.dependencies.utils as dep_utils
    from fastapi import Query

    analyze = dep_utils.analyze_param
    # Query field used as a path param asserts in stock FastAPI;
    # the failure must raise every time, never be cached away.
    for _ in range(2):
        with pytest.raises(AssertionError):
            analyze(param_name="p21_bad", annotation=int,
                    value=Query(default=1), is_path_param=True)


def test_analyze_cache_kill_switch():
    code = (
        "import backend.api\n"
        "import fastapi.dependencies.utils as u\n"
        "from backend.field_adapter_cache import cache_stats\n"
        "a = u.analyze_param(param_name='x', annotation=int, value=1,"
        " is_path_param=False)\n"
        "b = u.analyze_param(param_name='x', annotation=int, value=1,"
        " is_path_param=False)\n"
        "print(a.field is b.field, cache_stats().get('params', 0))\n"
    )
    env = {**os.environ, "SANGAM_ANALYZE_CACHE": "0",
           "PYTHONPATH": str(_ROOT / "mainfiles")}
    out = subprocess.run([sys.executable, "-c", code], check=False,
                         capture_output=True, text=True, env=env,
                         timeout=120)
    assert out.returncode == 0, out.stderr[-2000:]
    assert out.stdout.strip().splitlines()[-1] == "False 0"


# ------------------------------------------------------- everyday stress

def test_json_to_csv_many_distinct_keys_not_quadratic():
    from backend.everyday import format_data

    text = json.dumps([{f"k{i}": 0 for i in range(8000)}])
    start = time.process_time()
    result = format_data("json", "to_csv", text)
    elapsed = time.process_time() - start
    assert result["ok"]
    header = result["output"].splitlines()[0].split(",")
    assert header[:3] == ["k0", "k1", "k2"] and header[-1] == "k7999"
    # Pre-fix ~0.60 s CPU at this size, quadratic in distinct keys.
    assert elapsed < 0.25, f"to_csv took {elapsed:.2f}s CPU"


def test_json_to_csv_field_order_and_values_exact():
    from backend.everyday import format_data

    result = format_data(
        "json", "to_csv",
        '[{"b": 1, "a": 2}, {"a": 3, "c": [1, 2]}, {"b": 4}]')
    assert result["ok"]
    lines = result["output"].splitlines()
    assert lines[0] == "b,a,c"  # first-seen order across rows
    assert lines[1] == "1,2,"
    assert lines[3] == "4,,"


def test_format_data_deep_nesting_honest_error():
    from backend.everyday import format_data

    deep_json = "[" * 1500 + "1" + "]" * 1500
    for action in ("pretty", "minify", "validate"):
        result = format_data("json", action, deep_json)
        assert isinstance(result, dict) and "ok" in result
    deep_xml = "<a>" * 1500 + "x" + "</a>" * 1500
    for action in ("pretty", "minify", "validate"):
        result = format_data("xml", action, deep_xml)
        assert isinstance(result, dict) and "ok" in result
    # The pretty paths specifically must refuse honestly, not raise.
    assert format_data("json", "pretty", deep_json)["ok"] is False
    assert format_data("xml", "pretty", deep_xml)["ok"] is False


# ----------------------------------------------------------- feed stress

def test_feed_many_categories_not_quadratic():
    from backend.web_extract import extract_feed

    cats = "".join(f"<category>cat{i}</category>" for i in range(8000))
    xml = ("<rss><channel><title>t</title><item><title>x</title>"
           f"{cats}</item></channel></rss>")
    start = time.process_time()
    result = extract_feed(xml, "https://example.com/feed")
    elapsed = time.process_time() - start
    assert result["entries"][0]["categories"] == [
        f"cat{i}" for i in range(20)]
    # Pre-fix ~0.46 s CPU at this size, quadratic in categories.
    assert elapsed < 0.2, f"feed categories took {elapsed:.2f}s CPU"


def test_feed_dedupe_and_caps_exact():
    from backend.web_extract import extract_feed

    cats = "".join(
        f"<category>c{i % 30}</category>" for i in range(90))
    enclosures = "".join(
        f'<enclosure url="https://e.com/{i % 15}.mp3" type="audio/mpeg"/>'
        for i in range(45))
    xml = ("<rss><channel><title>t</title><item><title>x</title>"
           f"{cats}{enclosures}</item></channel></rss>")
    entry = extract_feed(xml, "https://example.com/feed")["entries"][0]
    assert entry["categories"] == [f"c{i}" for i in range(20)]
    assert [a["url"] for a in entry["attachments"]] == [
        f"https://e.com/{i}.mp3" for i in range(10)]


def test_feed_entry_cap_keeps_honest_total():
    from backend.web_extract import extract_feed

    items = "".join(
        f"<item><title>t{i}</title></item>" for i in range(500))
    xml = f"<rss><channel><title>t</title>{items}</channel></rss>"
    result = extract_feed(xml, "https://example.com/feed")
    assert len(result["entries"]) == 100
    assert result["entries"][0]["title"] == "t0"
    assert result["entries"][-1]["title"] == "t99"
    assert any("500 entries" in w for w in result["warnings"])


# --------------------------------------------------------- LAN cert pair

def test_lan_cert_regen_failure_keeps_old_pair(tmp_path, monkeypatch):
    from backend import lan_pairing

    cert_dir = tmp_path / "lan-cert"
    cert_dir.mkdir()
    key_file = cert_dir / "key.pem"
    cert_file = cert_dir / "cert.pem"
    key_file.write_bytes(b"OLD KEY")
    cert_file.write_bytes(b"OLD CERT")
    monkeypatch.setattr(lan_pairing, "CERT_DIR", cert_dir)
    monkeypatch.setattr(lan_pairing, "CERT_FILE", cert_file)
    monkeypatch.setattr(lan_pairing, "KEY_FILE", key_file)

    real_fsync = os.fsync
    calls = {"n": 0}

    def flaky_fsync(fd):
        calls["n"] += 1
        if calls["n"] >= 2:  # second file's write hits a full disk
            raise OSError("No space left on device")
        return real_fsync(fd)

    monkeypatch.setattr(os, "fsync", flaky_fsync)
    with pytest.raises(OSError):
        lan_pairing.generate_cert()
    # Neither half of the old pair was replaced, no tmp litter.
    assert key_file.read_bytes() == b"OLD KEY"
    assert cert_file.read_bytes() == b"OLD CERT"
    assert sorted(p.name for p in cert_dir.iterdir()) == [
        "cert.pem", "key.pem"]


def test_lan_cert_regen_key_owner_only(tmp_path, monkeypatch):
    from backend import lan_pairing

    cert_dir = tmp_path / "lan-cert"
    monkeypatch.setattr(lan_pairing, "CERT_DIR", cert_dir)
    monkeypatch.setattr(lan_pairing, "CERT_FILE", cert_dir / "cert.pem")
    monkeypatch.setattr(lan_pairing, "KEY_FILE", cert_dir / "key.pem")
    info = lan_pairing.generate_cert()
    assert info["exists"] is True
    mode = stat.S_IMODE((cert_dir / "key.pem").stat().st_mode)
    assert mode == 0o600
    assert sorted(p.name for p in cert_dir.iterdir()) == [
        "cert.pem", "key.pem"]
