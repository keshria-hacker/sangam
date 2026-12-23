"""P51B64-D: garbage set_desktop_pref key raised TypeError
(unhashable, probed) into JS. Real pref still toggles."""
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"desktop"))
import shell  # noqa: E402


def test_garbage_cannot_break():
    bridge=shell.WindowBridge()
    before=bridge.get_desktop_prefs()
    for bad in ([],{},None,123,True,object()):
        assert bridge.set_desktop_pref(bad,True)==before
    key=next(iter(shell.DESKTOP_PREF_DEFAULTS))
    out=bridge.set_desktop_pref(key,not before[key])
    assert out[key] is (not before[key])
