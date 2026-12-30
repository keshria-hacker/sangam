// Sangam editor extension (source only, load unpacked — P8-MISC-1).
// Ghost-text + next-edit call the running Sangam API with your PAT;
// definition/references/hover come from lsp_server.py, which your
// editor can also attach directly as a language server:
//   python -m lsp_server --root <workspace>
// Nothing is packaged, published or installed by Sangam.
"use strict";

function config(vscode) {
  const cfg = vscode.workspace.getConfiguration("sangam");
  return {
    url: (cfg.get("url") || "http://127.0.0.1:8001").replace(/\/$/, ""),
    token: cfg.get("token") || "",
  };
}

async function api(vscode, path, body) {
  const { url, token } = config(vscode);
  const resp = await fetch(`${url}/api${path}`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    },
    body: JSON.stringify(body),
  });
  const data = await resp.json().catch(() => ({}));
  if (!resp.ok) {
    throw new Error(data.detail || `Sangam answered ${resp.status}`);
  }
  return data;
}

function activate(context) {
  // Required lazily so `node --check` and plain tooling can parse
  // this file outside an editor host.
  const vscode = require("vscode");

  context.subscriptions.push(
    vscode.commands.registerCommand("sangam.ghostText", async () => {
      const editor = vscode.window.activeTextEditor;
      if (!editor) return;
      const doc = editor.document;
      const pos = editor.selection.active;
      const prefix = doc.getText(new vscode.Range(new vscode.Position(0, 0), pos));
      const suffix = doc.getText(new vscode.Range(pos, doc.lineAt(doc.lineCount - 1).range.end));
      try {
        const data = await api(vscode, "/code-agent/ghost-text", {
          path: doc.fileName, prefix: prefix.slice(-20000),
          suffix: suffix.slice(0, 20000),
        });
        if (!data.insertion) {
          vscode.window.showInformationMessage("Sangam: no suggestion.");
          return;
        }
        // Shown for explicit acceptance — never auto-applied silently
        // beyond this user-invoked command.
        await editor.edit((edit) => edit.insert(pos, data.insertion));
      } catch (err) {
        vscode.window.showErrorMessage(`Sangam ghost-text: ${err.message}`);
      }
    }),

    vscode.commands.registerCommand("sangam.nextEdit", async () => {
      const editor = vscode.window.activeTextEditor;
      if (!editor) return;
      const doc = editor.document;
      try {
        const data = await api(vscode, "/code-agent/next-edit", {
          path: doc.fileName, content: doc.getText().slice(0, 100000),
        });
        if (!data.suggestion) {
          vscode.window.showInformationMessage(
            `Sangam next-edit: ${data.abstain_reason || "no suggestion."}`);
          return;
        }
        const s = data.suggestion;
        const line = doc.lineAt(s.line - 1);
        const pick = await vscode.window.showInformationMessage(
          `Sangam next edit (line ${s.line}): ${s.reason}`,
          "Apply", "Dismiss");
        if (pick === "Apply") {
          await editor.edit((edit) => edit.replace(line.range, s.new));
        }
      } catch (err) {
        vscode.window.showErrorMessage(`Sangam next-edit: ${err.message}`);
      }
    }),
  );
}

function deactivate() {}

module.exports = { activate, deactivate };
