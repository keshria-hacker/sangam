"""A failed voice answer must never consume a later chat dictation."""
import subprocess
from pathlib import Path


def test_plain_mic_after_failed_voice_answer():
    controller = Path(__file__).resolve().parents[1] / "mainfiles/frontend/js/features/voice/controller.js"
    subprocess.run(["node", "--input-type=module", "-e", r"""
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';

// Run the controller with browser devices and UI dependencies replaced.
const source = readFileSync(process.argv[1], 'utf8')
  .replace(/^import .*$/gm, '').replace(/^export /gm, '');
const input = {value: 'Question:', dispatchEvent() {}};
globalThis.window = {__sangamServerStt: false};
globalThis.document = {
  querySelectorAll: () => [],
  getElementById: id => id === 'messageInput' ? input : null,
  dispatchEvent() {},
};
Object.defineProperty(globalThis, "navigator", {value: {}});
globalThis.CustomEvent ??= class {};
const voice = new Function('showToast', 'getSetting', source +
  '\nreturn {dictateOnce, toggleRecording, stopRecording};')(() => {}, () => 'en');
let recognizer;
const decisions = [];
for (const failure of ['no engine', 'unsupported', 'denied', 'cancelled']) {
  window.__sangamServerStt = failure !== 'no engine';
  delete window.SpeechRecognition;
  delete window.MediaRecorder;
  if (failure === 'denied' || failure === 'cancelled') {
    window.MediaRecorder = class {};
    navigator.mediaDevices = {getUserMedia: async () => {
      throw new Error('denied');
    }};
  }
  voice.dictateOnce(text => decisions.push(text));
  if (failure === 'cancelled') voice.stopRecording(true);
  await Promise.resolve();

  window.__sangamServerStt = false;
  window.SpeechRecognition = class {
    start() { recognizer = this; }
    stop() { this.onend(); }
  };
  const draft = input.value;
  await voice.toggleRecording();
  recognizer.onresult({results: [{isFinal: true, 0: {transcript: 'yes'}}]});
  voice.stopRecording();
  assert.deepEqual(decisions, [], failure);
  assert.equal(input.value, draft + ' Yes', failure);
}
""", str(controller)], check=True, timeout=10)
