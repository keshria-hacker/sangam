import json
import subprocess
import textwrap
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class FrontendResponseControllerTests(unittest.TestCase):
    def _run_controller_script(self, body: str):
        script = textwrap.dedent(f"""
            import {{ createResponseController }} from {json.dumps((ROOT / 'mainfiles/frontend/js/features/chat/response_controller.js').as_uri())};
            {body}
        """)
        result = subprocess.run(
            ["node", "--input-type=module", "-e", script],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=True,
        )
        return json.loads(result.stdout)

    def test_unknown_event_does_not_crash_or_corrupt_following_events(self):
        seen = self._run_controller_script("""
            const seen = [];
            const controller = createResponseController({
              textDelta: (text) => seen.push(['text', text]),
              unknown: (event) => seen.push(['unknown', event.type]),
              error: (err) => seen.push(['error', err.message]),
            });
            controller.handleSSE({event: 'response_event', data: JSON.stringify({type:'message_start', message_id:'m1', sequence:0})});
            controller.handleSSE({event: 'response_event', data: JSON.stringify({type:'future_event', message_id:'m1', sequence:1})});
            controller.handleSSE({event: 'response_event', data: JSON.stringify({type:'text_start', message_id:'m1', sequence:2})});
            controller.handleSSE({event: 'response_event', data: JSON.stringify({type:'text_delta', message_id:'m1', sequence:3, content:'ok'})});
            controller.handleSSE({event: 'response_event', data: JSON.stringify({type:'text_end', message_id:'m1', sequence:4})});
            controller.flush(); // force flush buffers
            console.log(JSON.stringify(seen));
        """)
        self.assertEqual(seen, [["unknown", "future_event"], ["text", "ok"]])

    def test_wrong_message_id_does_not_poison_sequence_and_terminal_is_unique(self):
        seen = self._run_controller_script("""
            const seen = [];
            const controller = createResponseController({
              textDelta: (text) => seen.push(['text', text]),
              messageEnd: () => seen.push(['end']),
              warning: (message) => seen.push(['warning', message]),
            });
            const send = (payload) => controller.handleSSE({event:'response_event', data:JSON.stringify(payload)});
            send({type:'message_start', message_id:'m1', sequence:0});
            send({type:'text_start', message_id:'other', sequence:50});
            send({type:'text_start', message_id:'m1', sequence:1});
            send({type:'text_delta', message_id:'m1', sequence:2, content:'ok'});
            send({type:'text_end', message_id:'m1', sequence:3});
            send({type:'message_end', message_id:'m1', sequence:4, finish_reason:'stop'});
            send({type:'message_end', message_id:'m1', sequence:5, finish_reason:'stop'});
            controller.flush(); // force flush buffers
            console.log(JSON.stringify(seen));
        """)
        self.assertEqual(seen.count(["end"]), 1)
        self.assertIn(["text", "ok"], seen)

    def test_invalid_lifecycle_is_ignored_without_crashing(self):
        seen = self._run_controller_script("""
            const seen = [];
            const controller = createResponseController({
              textDelta: (text) => seen.push(['text', text]),
              warning: (message) => seen.push(['warning', message]),
            });
            const send = (payload) => controller.handleSSE({event:'response_event', data:JSON.stringify(payload)});
            send({type:'text_delta', message_id:'m1', sequence:0, content:'early'});
            send({type:'message_start', message_id:'m1', sequence:1});
            send({type:'text_delta', message_id:'m1', sequence:2, content:'outside'});
            send({type:'text_start', message_id:'m1', sequence:3});
            send({type:'text_delta', message_id:'m1', sequence:4, content:'valid'});
            controller.flush(); // force flush buffers
            console.log(JSON.stringify(seen));
        """)
        self.assertEqual([item for item in seen if item[0] == "text"], [["text", "valid"]])

    def test_sequence_gap_flushes_valid_prefix_and_rejects_suffix(self):
        result = self._run_controller_script("""
            const seen = [];
            const controller = createResponseController({
              textDelta: (text) => seen.push(['text', text]),
              messageEnd: () => seen.push(['end']),
              error: (error) => seen.push(['error', error.code]),
            });
            const send = (data) => controller.handleSSE({event:'response_event', data});
            send({type:'message_start', sequence:0});
            send({type:'text_start', sequence:1});
            send({type:'text_delta', sequence:2, content:'Valid prefix'});
            send({type:'text_delta', sequence:4, content:'A later fragment'});
            send({type:'text_end', sequence:5});
            send({type:'message_end', sequence:6});
            controller.handleSSE({event:'message', data:'[DONE]'});
            console.log(JSON.stringify({seen, terminal: controller.terminal}));
        """)
        self.assertEqual(result, {
            "seen": [["text", "Valid prefix"], ["error", "missing_response_event"]],
            "terminal": True,
        })

    def test_buffer_coalesces_multiple_deltas_before_flush(self):
        """FIX5: first delta paints immediately; later rapid deltas
        coalesce into one flush."""
        seen = self._run_controller_script("""
            const seen = [];
            const controller = createResponseController({
              textDelta: (text) => seen.push(['text', text]),
            });
            controller.handleSSE({event: 'response_event', data: JSON.stringify({type:'message_start', message_id:'m1', sequence:0})});
            controller.handleSSE({event: 'response_event', data: JSON.stringify({type:'text_start', message_id:'m1', sequence:1})});
            // Send multiple rapid deltas - they should be buffered and coalesced
            controller.handleSSE({event: 'response_event', data: JSON.stringify({type:'text_delta', message_id:'m1', sequence:2, content:'Hel'})});
            controller.handleSSE({event: 'response_event', data: JSON.stringify({type:'text_delta', message_id:'m1', sequence:3, content:'lo '})});
            controller.handleSSE({event: 'response_event', data: JSON.stringify({type:'text_delta', message_id:'m1', sequence:4, content:'World'})});
            // First delta immediate + one coalesced flush
            controller.flush();
            console.log(JSON.stringify(seen));
        """)
        self.assertEqual(seen, [['text', 'Hel'], ['text', 'lo World']])

    def test_flush_on_text_end(self):
        """Verify text_end triggers automatic flush of buffered content."""
        seen = self._run_controller_script("""
            const seen = [];
            const controller = createResponseController({
              textDelta: (text) => seen.push(['text', text]),
              textEnd: () => seen.push(['textEnd']),
            });
            controller.handleSSE({event: 'response_event', data: JSON.stringify({type:'message_start', message_id:'m1', sequence:0})});
            controller.handleSSE({event: 'response_event', data: JSON.stringify({type:'text_start', message_id:'m1', sequence:1})});
            controller.handleSSE({event: 'response_event', data: JSON.stringify({type:'text_delta', message_id:'m1', sequence:2, content:'Hello'})});
            // text_end should auto-flush
            controller.handleSSE({event: 'response_event', data: JSON.stringify({type:'text_end', message_id:'m1', sequence:3})});
            console.log(JSON.stringify(seen));
        """)
        # textDelta should have fired, then textEnd
        textDeltas = [s for s in seen if s[0] == 'text']
        self.assertEqual(len(textDeltas), 1)
        self.assertEqual(textDeltas[0][1], 'Hello')
        self.assertIn(['textEnd'], seen)

    # SG-0554 / SG-0560 (D-PERF-9/10): destroy() + getRenderStats().
    def test_destroy_cancels_pending_flush(self):
        """A pending rAF flush must never fire after destroy(): the
        buffered text is dropped, not emitted into a dead view."""
        result = self._run_controller_script("""
            const seen = [];
            const controller = createResponseController({
              textDelta: (text) => seen.push(text),
            });
            const send = (payload) => controller.handleSSE({event:'response_event', data:JSON.stringify(payload)});
            send({type:'message_start', message_id:'m1', sequence:0});
            send({type:'text_start', message_id:'m1', sequence:1});
            send({type:'text_delta', message_id:'m1', sequence:2, content:'first-paints'});
            send({type:'text_delta', message_id:'m1', sequence:3, content:'never-rendered'});
            controller.destroy();
            const stats = controller.getRenderStats();
            await new Promise((r) => setTimeout(r, 20));
            console.log(JSON.stringify({seen, destroyed: stats.destroyed,
                pendingTextChars: stats.pendingTextChars, flushCount: stats.flushCount}));
        """)
        # FIX5: first token already painted; pending rest dropped.
        self.assertEqual(result["seen"], ["first-paints"])
        self.assertTrue(result["destroyed"])
        self.assertEqual(result["pendingTextChars"], 0)
        self.assertEqual(result["flushCount"], 0)

    def test_late_events_ignored_after_destroy_and_flush_is_noop(self):
        result = self._run_controller_script("""
            const seen = [];
            const controller = createResponseController({
              textDelta: (text) => seen.push(text),
            });
            const send = (payload) => controller.handleSSE({event:'response_event', data:JSON.stringify(payload)});
            send({type:'message_start', message_id:'m1', sequence:0});
            send({type:'text_start', message_id:'m1', sequence:1});
            send({type:'text_delta', message_id:'m1', sequence:2, content:'first'});
            controller.flush();
            controller.destroy();
            controller.destroy(); // idempotent
            send({type:'text_delta', message_id:'m1', sequence:3, content:'late'});
            controller.flush(); // no-op after destroy
            await new Promise((r) => setTimeout(r, 20));
            console.log(JSON.stringify({seen, destroyed: controller.getRenderStats().destroyed}));
        """)
        self.assertEqual(result["seen"], ["first"])
        self.assertTrue(result["destroyed"])

    def test_render_stats_after_burst(self):
        """getRenderStats() reports flush count + handler ms after a
        burst; pending sizes drop to 0 after flush."""
        result = self._run_controller_script("""
            const controller = createResponseController({
              textDelta: () => {},
            });
            const send = (payload) => controller.handleSSE({event:'response_event', data:JSON.stringify(payload)});
            send({type:'message_start', message_id:'m1', sequence:0});
            send({type:'text_start', message_id:'m1', sequence:1});
            for (let i = 0; i < 50; i++) {
              send({type:'text_delta', message_id:'m1', sequence:2 + i, content:'word' + i + ' '});
            }
            const before = controller.getRenderStats();
            controller.flush();
            const after = controller.getRenderStats();
            console.log(JSON.stringify({before, after}));
        """)
        before, after = result["before"], result["after"]
        self.assertGreater(before["pendingTextChars"], 0)
        self.assertEqual(after["pendingTextChars"], 0)
        self.assertGreaterEqual(after["flushCount"], 1)
        self.assertGreaterEqual(after["totalFlushMs"], 0)
        self.assertGreaterEqual(after["maxFlushMs"], 0)
        self.assertGreaterEqual(after["maxFlushMs"], after["totalFlushMs"] / max(after["flushCount"], 1) - 0.01)
