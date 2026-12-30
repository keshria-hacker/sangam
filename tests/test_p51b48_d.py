"""P51B48-D: garbage host raised AttributeError in
_embedded_ip_host/_is_own_machine_host (probed; urlparse hostname
can be None). Calm None/False; normal unchanged."""
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"desktop"))
import shell  # noqa: E402


def test_garbage_cannot_break():
    for bad in (None,123,b"127.0.0.1.nip.io",[]):
        assert shell._embedded_ip_host(bad) is None
        assert shell._is_own_machine_host(bad) is False
    assert shell._embedded_ip_host("127.0.0.1.nip.io")=="127.0.0.1"
    assert shell._is_own_machine_host("127.0.0.1.nip.io") is True
    assert shell._is_own_machine_host("example.com") is False
