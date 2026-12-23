"""P51B61-D: garbage _tasklist_has_pid csv_text raised
TypeError (probed). No match now; real CSV unchanged."""
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"desktop"))
import shell  # noqa: E402


def test_garbage_cannot_break():
    for bad in (None,b'"x","123"',123,[]):
        assert shell._tasklist_has_pid(bad,123) is False
    assert shell._tasklist_has_pid('"Sangam.exe","123","Console"',123) is True
    assert shell._tasklist_has_pid('"Sangam.exe","1234","Console"',123) is False
