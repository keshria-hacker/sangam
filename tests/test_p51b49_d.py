"""P51B49-D: garbage host/path/url raised TypeError/AttributeError
in _is_loopback_host/_is_absolute_store_path/_sqlite_url_is_relative_file
(probed). Calm False; normal unchanged."""
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"desktop"))
import shell  # noqa: E402


def test_garbage_cannot_break():
    for bad in (None,123,b"localhost",[]):
        assert shell._is_loopback_host(bad) is False
        assert shell._is_absolute_store_path(bad) is False
        assert shell._sqlite_url_is_relative_file(bad) is False
    assert shell._is_loopback_host("localhost") is True
    assert shell._is_loopback_host("example.com") is False
    assert shell._is_absolute_store_path("/tmp/x.db") is True
    assert shell._sqlite_url_is_relative_file("sqlite:///x.db") is True
