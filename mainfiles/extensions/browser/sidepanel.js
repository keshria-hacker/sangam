// Sangam side panel (source only, load unpacked — P8-MISC-1).
"use strict";

const $ = (id) => document.getElementById(id);
const messages = [];

async function loadSettings() {
  const saved = await chrome.storage.local.get(["sangamUrl", "sangamToken"]);
  if (saved.sangamUrl) $("url").value = saved.sangamUrl;
  if (saved.sangamToken) $("token").value = saved.sangamToken;
}

async function saveSettings() {
  await chrome.storage.local.set({
    sangamUrl: $("url").value.trim(),
    sangamToken: $("token").value.trim(),
  });
}

function log(who, text) {
  $("log").textContent += `${who}: ${text}\n\n`;
}

async function ask(prompt) {
  await saveSettings();
  const url = $("url").value.trim().replace(/\/$/, "");
  const token = $("token").value.trim();
  messages.push({ role: "user", content: prompt });
  log("You", prompt);
  try {
    const resp = await fetch(`${url}/v1/chat/completions`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
      },
      body: JSON.stringify({ model: "auto", messages }),
    });
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok) throw new Error(data.detail || `Sangam answered ${resp.status}`);
    const text = data.choices?.[0]?.message?.content || "";
    messages.push({ role: "assistant", content: text });
    log("Sangam", text);
  } catch (err) {
    log("Error", `${err.message} — is Sangam running at ${url}?`);
  }
}

$("send").addEventListener("click", () => {
  const prompt = $("prompt").value.trim();
  if (prompt) { $("prompt").value = ""; ask(prompt); }
});

$("sendPage").addEventListener("click", async () => {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  let pageText = "";
  try {
    const [result] = await chrome.scripting.executeScript({
      target: { tabId: tab.id },
      func: () => document.body.innerText.slice(0, 20000),
    });
    pageText = result.result || "";
  } catch (err) {
    log("Error", `Could not read this page: ${err.message}`);
    return;
  }
  const question = $("prompt").value.trim() || "Summarise this page.";
  $("prompt").value = "";
  ask(`${question}\n\nPage: ${tab.title} (${tab.url})\n\n${pageText}`);
});

loadSettings();
