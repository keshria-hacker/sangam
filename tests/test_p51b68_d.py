"""P51B68-D: garbage huge backend_ready timeout hung forever on
a silent server (probed). Normal probe still answers False fast."""
import socket
import sys
import threading
import time
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"desktop"))
import shell  # noqa: E402


def test_garbage_cannot_hang():
    srv=socket.socket()
    srv.bind(("127.0.0.1",0))
    srv.listen(5)
    port=srv.getsockname()[1]
    def hang():
        while True:
            try:
                conn,_=srv.accept()
            except OSError:
                return
            threading.Timer(10,conn.close).start()
    threading.Thread(target=hang,daemon=True).start()
    t0=time.time()
    assert shell.backend_ready(port,timeout=1e9) is False
    assert time.time()-t0 < 8
    srv.close()
    assert shell.backend_ready(9,timeout=0.2) is False
