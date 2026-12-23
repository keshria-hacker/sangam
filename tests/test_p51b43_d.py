"""P51B43-D: garbage prefs/screens raised AttributeError/
TypeError (probed). Calm defaults; normal paths unchanged."""
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"desktop"))
import shell  # noqa: E402


def test_garbage_prefs_screens_cannot_break(tmp_path):
    assert shell.save_desktop_prefs(tmp_path,"nope")==shell.DESKTOP_PREF_DEFAULTS
    assert shell.save_desktop_prefs(tmp_path,None)==shell.DESKTOP_PREF_DEFAULTS
    shell.save_window_state("nope",{})
    assert shell.save_desktop_prefs("nope",{})==shell.DESKTOP_PREF_DEFAULTS
    st={"width":1000,"height":700,"x":0,"y":0}
    assert shell.clamp_to_screens(st,123)==st
    assert shell.effective_min_size(123)==(shell.MIN_WIDTH,shell.MIN_HEIGHT)
def test_normal_paths_unchanged(tmp_path):
    assert shell.save_desktop_prefs(tmp_path,{"always_on_top":True})["always_on_top"] is True
    assert shell.clamp_to_screens({"width":1000,"height":700,"x":0,"y":0},[(0,0,1920,1080)])["width"]==1000
