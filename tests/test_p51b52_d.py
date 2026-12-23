"""P51B52-D: garbage root raised in lan_marker/_legacy/
lan_requested (probed). Calm app-root; normal unchanged."""
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"desktop"))
import shell  # noqa: E402


def test_garbage_cannot_break(tmp_path):
    for bad in (None,123,[]):
        assert shell.lan_marker(bad).name=="lan-enabled"
        assert shell._legacy_lan_marker(bad).name=="lan-enabled"
        assert shell.lan_requested(bad,[],{}) in (True,False)
    assert shell.lan_marker(str(tmp_path))==tmp_path/"mainfiles/config/lan-enabled"
    assert shell.lan_marker(tmp_path)==tmp_path/"mainfiles/config/lan-enabled"
    assert shell._legacy_lan_marker(tmp_path)==tmp_path/"_internal/config/lan-enabled"
    assert shell.lan_requested(tmp_path,["--no-lan"],{}) is False
