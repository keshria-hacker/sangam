"""
lsp_server.py — LSP stdio server shape (P8-MISC-1, no packaging).

Run:  python -m lsp_server --root /path/to/workspace
Speaks LSP JSON-RPC with Content-Length framing over stdio:
initialize, initialized, shutdown, exit, textDocument/definition,
references, hover, completion, documentSymbol, diagnostic (pull),
inlayHint. Backed by backend.code_lsp (contained, secret-safe).
An editor extension (mainfiles/extensions/editor) spawns this;
nothing is installed or packaged.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from urllib.parse import unquote, urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent))

from backend import code_lsp  # noqa: E402
from backend.code_workspace import WorkspaceError  # noqa: E402


def _rel(root: Path, uri: str) -> str:
    parsed = urlparse(uri)
    if parsed.scheme not in ("", "file") or parsed.netloc not in (
            "", "localhost"):
        raise WorkspaceError("Only files inside the workspace can be opened here.")
    path = Path(unquote(parsed.path))
    try:
        return str(path.resolve().relative_to(root.resolve()))
    except ValueError:
        raise WorkspaceError(f"{uri} is outside the workspace root")


def _uri(root: Path, rel: str) -> str:
    return (root / rel).resolve().as_uri()


class LspServer:
    def __init__(self, root: Path):
        self.root = Path(root).resolve()
        self.shutdown = False

    def handle(self, message: dict) -> dict | None:
        method = message.get("method")
        msg_id = message.get("id")
        params = message.get("params") or {}
        if msg_id is None:  # notification
            if method == "exit":
                raise SystemExit(0 if self.shutdown else 1)
            return None
        try:
            result = self._dispatch(method, params)
        except WorkspaceError as exc:
            return {"jsonrpc": "2.0", "id": msg_id,
                    "error": {"code": -32602, "message": str(exc)}}
        except Exception as exc:  # noqa: BLE001
            return {"jsonrpc": "2.0", "id": msg_id,
                    "error": {"code": -32603, "message": str(exc)[:300]}}
        return {"jsonrpc": "2.0", "id": msg_id, "result": result}

    def _pos(self, params: dict) -> tuple[str, int, int]:
        rel = _rel(self.root, (params.get("textDocument") or {}).get("uri", ""))
        pos = params.get("position") or {}
        return rel, int(pos.get("line") or 0), int(pos.get("character") or 0)

    def _locations(self, rows: list[dict]) -> list[dict]:
        return [{"uri": _uri(self.root, r["path"]), "range": r["range"]}
                for r in rows]

    def _dispatch(self, method: str, params: dict):
        if method == "initialize":
            return {"capabilities": {
                        "definitionProvider": True,
                        "referencesProvider": True,
                        "hoverProvider": True,
                        "completionProvider": {"triggerCharacters": ["."]},
                        "documentSymbolProvider": True,
                        "diagnosticProvider": {"interFileDependencies": False,
                                               "workspaceDiagnostics": False},
                        "inlayHintProvider": True},
                    "serverInfo": {"name": "sangam-lsp-lite",
                                   "version": "1.0"}}
        if method == "shutdown":
            self.shutdown = True
            return None
        if method == "textDocument/definition":
            rel, line, char = self._pos(params)
            return self._locations(
                code_lsp.definitions(self.root, rel, line, char)["definitions"])
        if method == "textDocument/references":
            rel, line, char = self._pos(params)
            return self._locations(
                code_lsp.references(self.root, rel, line, char)["references"])
        if method == "textDocument/hover":
            rel, line, char = self._pos(params)
            hover = code_lsp.hover(self.root, rel, line, char)["hover"]
            if not hover:
                return None
            return {"contents": {"kind": "markdown",
                                 "value": hover["contents"]},
                    "range": hover["range"]}
        if method == "textDocument/completion":
            rel, line, char = self._pos(params)
            items = code_lsp.completion(self.root, rel, line, char)["items"]
            return [{"label": i["label"], "detail": i["detail"]}
                    for i in items]
        if method == "textDocument/documentSymbol":
            rel = _rel(self.root,
                       (params.get("textDocument") or {}).get("uri", ""))
            syms = code_lsp.document_symbols(self.root, rel)["symbols"]
            return [{"name": s["name"], "kind": 12 if s["kind"] == "class" else 6,
                     "range": s["range"], "selectionRange": s["range"]}
                    for s in syms]
        if method == "textDocument/diagnostic":
            rel = _rel(self.root,
                       (params.get("textDocument") or {}).get("uri", ""))
            diags = code_lsp.diagnostics(self.root, rel)["diagnostics"]
            return {"kind": "full", "items": [
                {"range": d["range"], "severity": 1,
                 "message": d["message"], "source": d["source"]}
                for d in diags]}
        if method == "textDocument/inlayHint":
            rel = _rel(self.root,
                       (params.get("textDocument") or {}).get("uri", ""))
            hints = code_lsp.inlay_hints(self.root, rel)["hints"]
            return [{"position": h["position"], "label": h["label"]}
                    for h in hints]
        raise WorkspaceError(f"Method not supported: {method}")


def serve(root: Path, stdin=None, stdout=None) -> None:
    stdin = stdin or sys.stdin.buffer
    stdout = stdout or sys.stdout.buffer
    server = LspServer(root)
    while True:
        headers = {}
        while True:
            line = stdin.readline()
            if not line:
                return
            line = line.strip()
            if not line:
                break
            key, _, value = line.partition(b":")
            headers[key.strip().lower()] = value.strip()
        try:
            length = int(headers.get(b"content-length") or 0)
        except ValueError:
            return
        if not length:
            continue
        # SAFE-0 14a: an unbounded Content-Length made the server
        # buffer whatever a client claimed to send.
        if length > 1024 * 1024:
            return
        message = json.loads(stdin.read(length).decode("utf-8"))
        response = server.handle(message)
        if response is not None:
            body = json.dumps(response).encode("utf-8")
            stdout.write(f"Content-Length: {len(body)}\r\n\r\n".encode())
            stdout.write(body)
            stdout.flush()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="sangam-lsp")
    parser.add_argument("--root", default=".")
    args = parser.parse_args(argv)
    serve(Path(args.root))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
