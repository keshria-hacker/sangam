"""P51B74-D: garbage env.get/free_fn raising crashed lan/pick,
garbage _unique_tmp target raised (all probed). Normal unchanged."""
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"desktop"))
import shell  # noqa: E402


def test_garbage_cannot_crash(tmp_path):
    class Bad:
        def get(self,k): raise RuntimeError("x")
    assert shell.lan_requested(tmp_path,argv=[],env=Bad()) is False
    assert shell.lan_requested(tmp_path,argv=["--lan"],env=Bad()) is True
    def boom(p,h): raise RuntimeError("x")
    port=shell.pick_port(8001,free_fn=boom)
    assert isinstance(port,int) and 0<port<65536
    assert shell.pick_port(8001,free_fn=lambda p,h: True)==8001
    assert shell._unique_tmp(123).name.startswith("sangam.tmp.")
    assert shell._unique_tmp(tmp_path/"a.json").name.startswith("a.json.")
