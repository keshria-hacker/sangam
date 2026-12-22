/**
 * Canonical Sangam response event boundary.
 *
 * Network SSE frames enter here and are normalized before chat UI state mutates.
 * Legacy token SSE frames are still supported for backward compatibility, but
 * provider-specific response parsing must not live in UI components.
 *
 * Phase 2: Stream buffer + render scheduler
 * - Buffers incoming deltas (text/reasoning) in a small accumulator
 * - Flushes via requestAnimationFrame to cap DOM mutations at ~60fps
 * - Coalesces rapid text_delta events before render
 * - Exposes flush() for forced finalization on message_end/abort
 *
 * Phase 4: Tool calls, citations, artifacts, reasoning support
 * - Handles TOOL_START, TOOL_INPUT_DELTA, TOOL_END, TOOL_RESULT
 * - Handles CITATION
 * - Handles ARTIFACT_START, ARTIFACT_DELTA, ARTIFACT_END
 * - Handles REASONING_START, REASONING_DELTA, REASONING_END
 * - Handles MEDIA_START, MEDIA_DELTA, MEDIA_END (streamed image/audio attachments)
 *
 * SG-0554 / SG-0560 (D-PERF-9/10): lifecycle + render-stage measurement.
 * - destroy() cancels any pending rAF flush, clears all three buffers and
 *   marks the controller finalized, so a discarded controller (aborted
 *   generation, superseded reply, chat switch) cannot emit into a dead
 *   view or hold buffered text past its lifetime. Before destroy() the
 *   only cleanup was flush(), which left the scheduled rAF callback
 *   alive to fire once more.
 * - getRenderStats() reports flush count + total/max flush-handler time
 *   (ms) and pending buffer sizes. It is the always-on local counterpart
 *   of the opt-in analytics path (features/analytics/stream_metrics.js,
 *   which reports render_updates / slow_render_updates / delayed_frames
 *   to /analytics/chat-stream only when analyticsOptIn is on): no
 *   network, no consent gate, readable by chat.js, tests and browser
 *   checks at any time.
 */

export const RESPONSE_EVENT_TYPES = Object.freeze({
  MESSAGE_START: "message_start",
  TEXT_START: "text_start",
  TEXT_DELTA: "text_delta",
  TEXT_END: "text_end",
  REASONING_START: "reasoning_start",
  REASONING_DELTA: "reasoning_delta",
  REASONING_END: "reasoning_end",
  TOOL_START: "tool_start",
  TOOL_INPUT_DELTA: "tool_input_delta",
  TOOL_END: "tool_end",
  TOOL_RESULT: "tool_result",
  CITATION: "citation",
  CLARIFICATION_REQUEST: "clarification_request",
  ARTIFACT_START: "artifact_start",
  ARTIFACT_DELTA: "artifact_delta",
  ARTIFACT_END: "artifact_end",
  MEDIA_START: "media_start",
  MEDIA_DELTA: "media_delta",
  MEDIA_END: "media_end",
  USAGE: "usage",
  MESSAGE_END: "message_end",
  ERROR: "error",
});

const TERMINAL_TYPES = new Set([RESPONSE_EVENT_TYPES.MESSAGE_END, RESPONSE_EVENT_TYPES.ERROR]);

// Default batch window (ms) — how long we accumulate deltas before forcing a render.
// This plus rAF scheduling keeps DOM mutations at display refresh (~60fps).
const DEFAULT_BATCH_WINDOW_MS = 16;

/**
 * Cross-platform requestAnimationFrame polyfill.
 * Uses native rAF in browsers, falls back to setTimeout(_, 0) in Node.js / tests.
 */
function raf(callback) {
  if (typeof requestAnimationFrame === "function") {
    return requestAnimationFrame(callback);
  }
  // Node.js / non-browser: use immediate-style setTimeout
  return setTimeout(callback, 0);
}

/**
 * Cross-platform cancelAnimationFrame polyfill.
 */
function cancelRaf(id) {
  if (typeof cancelAnimationFrame === "function") {
    cancelAnimationFrame(id);
  } else {
    clearTimeout(id);
  }
}

/**
 * Cross-platform high-resolution clock (ms). performance.now() in
 * browsers, Date.now() where performance is unavailable (Node tests).
 */
function now() {
  if (typeof performance !== "undefined" && typeof performance.now === "function") {
    return performance.now();
  }
  return Date.now();
}

/**
 * Create a response controller with stream buffering and scheduled rendering.
 *
 * @param {Object} handlers - Callback handlers for canonical events
 * @param {Object} options - Configuration options
 * @param {number} options.batchWindowMs - Max time to buffer deltas before flush (default: 16ms)
 * @param {Function} options.onFlush - Optional callback fired after each batched flush
 */
export function createResponseController(handlers = {}, options = {}) {
  // FIX7-CHAT: batchWindowMs was accepted but never used, and rAF
  // never fires in a hidden tab — buffered tokens sat unrendered
  // until the tab was shown. It is now a real timer fallback.
  const batchWindowMs = Number.isFinite(options.batchWindowMs)
    ? Math.min(1000, Math.max(0, options.batchWindowMs))
    : DEFAULT_BATCH_WINDOW_MS;
  const onFlush = options.onFlush ?? (() => {});

  // Stream buffers — accumulate deltas between rAF flushes
  let textBuffer = "";
  let reasoningBuffer = "";
  let toolInputBuffer = "";
  let replaceToolInput = false;
  // FIX6-CHAT: channels flush in arrival order — buffered reasoning
  // used to be overtaken by the first text token's immediate emit,
  // and flush() always emitted text before reasoning.
  const bufferOrder = [];
  const noteBuffered = (channel) => {
    if (!bufferOrder.includes(channel)) bufferOrder.push(channel);
  };
  let textBufferScheduled = false;
  let reasoningBufferScheduled = false;
  let toolInputBufferScheduled = false;

  // Lifecycle state
  let lastSequence = -1;
  let missingEventCount = 0;
  let terminal = false;
  let terminalKind = null; // 'end' | 'error' (FIX5-CHAT-VOICE)
  let textEmittedInBlock = false;
  let reasoningEmittedInBlock = false;
  let sawCanonical = false;
  let messageId = null;
  let requestId = null; // Track request_id from canonical events
  let started = false;
  let textOpen = false;
  let reasoningOpen = false;
  let toolOpen = false;
  let mediaOpen = false;
  let currentToolId = null;
  let currentMediaKind = null;
  let finalized = false; // true after flush() called on terminal/abort
  let destroyed = false; // true after destroy(): no further events/flushes

  // SG-0560 render-stage stats: every flush (scheduled or forced) times
  // its handler work (emit + onFlush) so the render cost of a stream is
  // measurable without a profiler.
  let flushCount = 0;
  let totalFlushMs = 0;
  let maxFlushMs = 0;
  // SG-0554: ids of rAF callbacks still pending, so destroy()/flush()
  // can cancel them instead of letting them fire into a dead controller.
  const pendingRafIds = new Set();
  const pendingTimers = new Set();

  function emit(name, payload) {
    const handler = handlers[name];
    if (typeof handler === "function") handler(payload);
  }

  /** Time one flush's handler work and fold it into the render stats. */
  function timedFlush(work) {
    const startedAt = now();
    work();
    const elapsed = now() - startedAt;
    flushCount += 1;
    totalFlushMs += elapsed;
    if (elapsed > maxFlushMs) maxFlushMs = elapsed;
  }

  /** Schedule `callback` via rAF and track its id until it runs. */
  function scheduleRaf(callback) {
    const id = raf(() => {
      pendingRafIds.delete(id);
      callback();
    });
    pendingRafIds.add(id);
    return id;
  }

  /** Cancel every still-pending scheduled flush (no-op when none). */
  function cancelPendingFlushes() {
    for (const id of pendingRafIds) cancelRaf(id);
    pendingRafIds.clear();
    for (const id of pendingTimers) clearTimeout(id);
    pendingTimers.clear();
    textBufferScheduled = false;
    reasoningBufferScheduled = false;
    toolInputBufferScheduled = false;
  }

  /**
   * Schedule a buffered flush via requestAnimationFrame.
   * Coalesces multiple rapid deltas into a single DOM update.
   */
  // FIX7-CHAT: whichever fires first — the animation frame or the
  // batch-window timer — flushes; the other is cancelled. In a
  // hidden tab only the timer ever fires.
  function scheduleFlush(setScheduled, work) {
    setScheduled(true);
    let done = false;
    let timer = null;
    const run = () => {
      if (done) return;
      done = true;
      if (timer !== null) { clearTimeout(timer); pendingTimers.delete(timer); }
      setScheduled(false);
      timedFlush(work);
    };
    scheduleRaf(run);
    timer = setTimeout(run, batchWindowMs);
    pendingTimers.add(timer);
  }

  const dropChannel = (name) => { const at = bufferOrder.indexOf(name); if (at >= 0) bufferOrder.splice(at, 1); };
  function scheduleTextFlush() {
    if (textBufferScheduled) return;
    scheduleFlush((v) => { textBufferScheduled = v; }, () => {
      if (textBuffer.length > 0) {
        emit("textDelta", textBuffer);
        textBuffer = "";
        dropChannel("text");
      }
      onFlush("text");
    });
  }

  function scheduleReasoningFlush() {
    if (reasoningBufferScheduled) return;
    scheduleFlush((v) => { reasoningBufferScheduled = v; }, () => {
      if (reasoningBuffer.length > 0) {
        emit("reasoningDelta", reasoningBuffer);
        reasoningBuffer = "";
        dropChannel("reasoning");
      }
      onFlush("reasoning");
    });
  }

  function scheduleToolInputFlush() {
    if (toolInputBufferScheduled) return;
    scheduleFlush((v) => { toolInputBufferScheduled = v; }, () => {
      flushToolInput();
      onFlush("tool_input");
    });
  }

  function flushToolInput() {
    if (currentToolId && (toolInputBuffer.length > 0 || replaceToolInput)) {
      emit("toolInputDelta", {
        toolId: currentToolId,
        content: toolInputBuffer,
        ...(replaceToolInput ? { replace: true } : {}),
      });
    }
    toolInputBuffer = "";
    replaceToolInput = false;
    dropChannel("tool");
  }

  /**
   * Force-flush any pending buffers immediately (bypasses rAF).
   * Called on message_end, error, or abort to ensure final content renders.
   * Cancels any still-scheduled rAF flush first, so the same content is
   * never emitted twice and onFlush fires exactly once for this flush.
   * No-op after destroy().
   */
  function flushBuffers() {
    if (!textBuffer && !reasoningBuffer && !toolInputBuffer && !replaceToolInput) return;
    cancelPendingFlushes();
    timedFlush(() => {
      for (const channel of [...bufferOrder]) {
        if (channel === "text" && textBuffer.length > 0) {
          emit("textDelta", textBuffer);
          textBuffer = "";
        } else if (channel === "reasoning" && reasoningBuffer.length > 0) {
          emit("reasoningDelta", reasoningBuffer);
          reasoningBuffer = "";
        } else if (channel === "tool") {
          flushToolInput();
        }
      }
      bufferOrder.length = 0;
      if (textBuffer.length > 0) { emit("textDelta", textBuffer); textBuffer = ""; }
      if (reasoningBuffer.length > 0) {
        emit("reasoningDelta", reasoningBuffer);
        reasoningBuffer = "";
      }
      flushToolInput();
      onFlush("forced");
    });
  }

  function flush() {
    if (destroyed) return;
    flushBuffers();
    // FIX7-CHAT: a scheduled flush whose buffer was already drained
    // (tool_end) must not fire onFlush after finalization.
    cancelPendingFlushes();
    // FIX6-CHAT: only a caller flush (terminal/abort) finalizes —
    // text_end/reasoning_end flush buffers mid-stream and used to
    // mark the controller finalized while the reply continued.
    finalized = true;
  }

  /**
   * SG-0554: retire this controller. Cancels any pending rAF flush,
   * drops all buffered (never-rendered) text, and marks the controller
   * finalized so late events are ignored. Call it when a generation is
   * aborted, superseded by a newer generation, or its chat is closed —
   * a discarded controller must not emit into a dead view or hold
   * buffered text past its lifetime. Idempotent; flush() after destroy()
   * is a no-op.
   */
  function destroy() {
    if (destroyed) return;
    destroyed = true;
    cancelPendingFlushes();
    textBuffer = "";
    reasoningBuffer = "";
    toolInputBuffer = "";
    bufferOrder.length = 0;
    replaceToolInput = false;
    finalized = true;
  }

  /**
   * SG-0560: render-stage measurements for this stream. Flush times
   * are the handler cost of each flush (emit + onFlush), rounded to
   * 0.1 ms; pending sizes are the not-yet-flushed buffer lengths.
   */
  function getRenderStats() {
    const round1 = (value) => Math.round(value * 10) / 10;
    return {
      flushCount,
      totalFlushMs: round1(totalFlushMs),
      maxFlushMs: round1(maxFlushMs),
      pendingTextChars: textBuffer.length,
      pendingReasoningChars: reasoningBuffer.length,
      pendingToolInputChars: toolInputBuffer.length,
      destroyed,
    };
  }

  function handleCanonical(rawData) {
    let event;
    try {
      event = typeof rawData === "string" ? JSON.parse(rawData) : rawData;
    } catch (err) {
      // FIX10-CHAT: malformed after end = noise (FIX5 rule).
      if (terminal) {
        emit("warning", "Ignored malformed frame after terminal event.");
        return;
      }
      // FIX4-CHAT-VOICE: render what already arrived before the
      // error (same rule as the truncated message_end path).
      flushBuffers();
      emit("error", {
        category: "stream_error",
        message: "Part of the streamed reply could not be read.",
        retryable: false,
      });
      terminal = true;
      terminalKind = "error";
      return;
    }

    if (!event || typeof event.type !== "string") {
      emit("warning", "Ignored response event without a type.");
      return;
    }
    sawCanonical = true;

    if (terminal) {
      // FIX5-CHAT-VOICE: an error frame after message_end is
      // transport noise after a complete, saved reply — letting it
      // through turned that reply into a failure. Terminal is final.
      emit("warning", `Ignored ${event.type} after terminal response event.`);
      return;
    }

    if (!started && event.type === RESPONSE_EVENT_TYPES.ERROR) {
      // FIX6-CHAT: a provider error before message_start was dropped,
      // so the reply died later as a generic incomplete stream and
      // the provider's plain reason never showed.
      terminal = true;
      terminalKind = "error";
      if (Number.isInteger(event.sequence)) lastSequence = event.sequence;
      flushBuffers();
      emit("error", event.error || { category: "unknown", message: "The model could not answer. Try again." }, event);
      return;
    }
    if (!started && event.type !== RESPONSE_EVENT_TYPES.MESSAGE_START) {
      // FIX5-CHAT-VOICE: a dropped event still advances the
      // sequence, or the next good event looks like a gap and the
      // whole reply dies as "part missing". FIX5 seam: only the
      // next-expected sequence advances — a foreign event with a
      // far-ahead sequence must not poison this stream.
      if (Number.isInteger(event.sequence)
          && event.sequence === lastSequence + 1) {
        lastSequence = event.sequence;
      }
      emit("warning", `Ignored ${event.type} before message_start.`);
      return;
    }

    if (event.message_id) {
      if (messageId && messageId !== event.message_id) {
        if (Number.isInteger(event.sequence)
            && event.sequence === lastSequence + 1) {
          lastSequence = event.sequence; // FIX5: dropped != missing
        }
        emit("warning", "Ignored response event for a different message id.");
        return;
      }
      messageId = event.message_id;
    }

    if (event.request_id) {
      if (requestId && requestId !== event.request_id) {
        if (Number.isInteger(event.sequence)
            && event.sequence === lastSequence + 1) {
          lastSequence = event.sequence; // FIX5: dropped != missing
        }
        emit("warning", "Ignored response event for a different request id.");
        return;
      }
      requestId = event.request_id;
    }

    if (Number.isInteger(event.sequence)) {
      if (event.sequence <= lastSequence) {
        emit("warning", `Ignored out-of-order response event: ${event.type}.`);
        return;
      }
      if (lastSequence >= 0 && event.sequence > lastSequence + 1) {
        missingEventCount = Math.min(1_000_000, missingEventCount + event.sequence - lastSequence - 1);
        terminal = true;
        terminalKind = "error";
        flushBuffers();
        emit("error", {
          category: "stream_error",
          code: "missing_response_event",
          message: "Part of the streamed reply was missing.",
          retryable: true,
        });
        return;
      }
      lastSequence = event.sequence;
    }

    switch (event.type) {
      case RESPONSE_EVENT_TYPES.MESSAGE_START:
        if (started) {
          emit("warning", "Ignored duplicate message_start event.");
          return;
        }
        started = true;
        emit("messageStart", event);
        break;
      case RESPONSE_EVENT_TYPES.TEXT_START:
        flushBuffers(); // FIX7-CHAT: never overtake buffered words
        if (textOpen) {
          emit("warning", "Ignored duplicate text_start event.");
          return;
        }
        textOpen = true;
        textEmittedInBlock = false;
        emit("textStart", event);
        break;
      case RESPONSE_EVENT_TYPES.TEXT_DELTA:
        if (!textOpen) {
          emit("warning", "Ignored text_delta outside a text block.");
          return;
        }
        if (typeof event.content === "string" && event.content) {
          // FIX5-CHAT-VOICE: first token of a block emits now, not
          // next frame — TTFT paid two rAFs (here + chat paint).
          // FIX6-CHAT: earlier buffered channels emit first, and a
          // non-string delta never enters the reply.
          if (!textEmittedInBlock && !textBuffer) {
            textEmittedInBlock = true;
            flushBuffers();
            emit("textDelta", event.content);
          } else {
            textEmittedInBlock = true;
            noteBuffered("text");
            textBuffer += event.content;
            scheduleTextFlush();
          }
        }
        break;
      case RESPONSE_EVENT_TYPES.TEXT_END:
        if (!textOpen) {
          emit("warning", "Ignored text_end without text_start.");
          return;
        }
        textOpen = false;
        flushBuffers();
        emit("textEnd", event);
        break;
      case RESPONSE_EVENT_TYPES.REASONING_START:
        flushBuffers(); // FIX7-CHAT: never overtake buffered words
        if (reasoningOpen) {
          emit("warning", "Ignored duplicate reasoning_start event.");
          return;
        }
        reasoningOpen = true;
        reasoningEmittedInBlock = false;
        emit("reasoningStart", event);
        break;
      case RESPONSE_EVENT_TYPES.REASONING_DELTA:
        if (!reasoningOpen) {
          emit("warning", "Ignored reasoning_delta outside a reasoning block.");
          return;
        }
        if (typeof event.content === "string" && event.content) {
          if (!reasoningEmittedInBlock && !reasoningBuffer) {
            reasoningEmittedInBlock = true;
            flushBuffers();
            emit("reasoningDelta", event.content);
          } else {
            reasoningEmittedInBlock = true;
            noteBuffered("reasoning");
            reasoningBuffer += event.content;
            scheduleReasoningFlush();
          }
        }
        break;
      case RESPONSE_EVENT_TYPES.REASONING_END:
        if (!reasoningOpen) {
          emit("warning", "Ignored reasoning_end without reasoning_start.");
          return;
        }
        reasoningOpen = false;
        flushBuffers();
        emit("reasoningEnd", event);
        break;
      case RESPONSE_EVENT_TYPES.TOOL_START:
        flushBuffers(); // FIX7-CHAT: never overtake buffered words
        // Backend emits tool_call_id; older events used tool_id — accept
        // both, or input deltas never flush (currentToolId stays null).
        const startKey = event.metadata?.tool_call_id || event.metadata?.tool_id || event.metadata?.id || null;
        if (toolOpen) {
          emit("warning", "Ignored duplicate tool_start.");
          return;
        }
        toolOpen = true;
        currentToolId = startKey;
        emit("toolStart", event);
        break;
      case RESPONSE_EVENT_TYPES.TOOL_INPUT_DELTA:
        if (!toolOpen) {
          emit("warning", "Ignored tool_input_delta outside a tool block.");
          return;
        }
        const md = event.metadata || {};
        const deltaKey = md.tool_call_id || md.tool_id || md.id;
        if (deltaKey && currentToolId && deltaKey !== currentToolId) return;
        if (event.metadata?.arguments != null) {
          const args = event.metadata.arguments;
          try { toolInputBuffer = typeof args === 'string' ? args : JSON.stringify(args, null, 2); }
          catch { toolInputBuffer = ''; }
          noteBuffered("tool");
          replaceToolInput = true;
          scheduleToolInputFlush();
        } else if (typeof event.content === "string" && event.content) {
          noteBuffered("tool");
          toolInputBuffer += event.content;
          scheduleToolInputFlush();
        }
        break;
      case RESPONSE_EVENT_TYPES.TOOL_END:
        if (!toolOpen) {
          emit("warning", "Ignored tool_end without tool_start.");
          return;
        }
        flushBuffers(); // FIX7-CHAT: text/tool input in arrival order
        toolOpen = false;
        currentToolId = null;
        emit("toolEnd", event);
        break;
      case RESPONSE_EVENT_TYPES.TOOL_RESULT:
        flushBuffers(); // FIX7-CHAT: never overtake buffered words
        emit("toolResult", event);
        break;
      case RESPONSE_EVENT_TYPES.CITATION:
        flushBuffers(); // FIX7-CHAT: never overtake buffered words
        emit("citation", event);
        break;
      case RESPONSE_EVENT_TYPES.CLARIFICATION_REQUEST:
        flushBuffers(); // FIX7-CHAT: never overtake buffered words
        emit("clarification", event);
        break;
      case RESPONSE_EVENT_TYPES.ARTIFACT_START:
        flushBuffers(); // FIX7-CHAT: never overtake buffered words
        emit("artifactStart", event);
        break;
      case RESPONSE_EVENT_TYPES.ARTIFACT_DELTA:
        flushBuffers(); // FIX7-CHAT: never overtake buffered words
        if (typeof event.content === "string" && event.content) {
          emit("artifactDelta", event);
        }
        break;
      case RESPONSE_EVENT_TYPES.ARTIFACT_END:
        flushBuffers(); // FIX7-CHAT: never overtake buffered words
        emit("artifactEnd", event);
        break;
      case RESPONSE_EVENT_TYPES.MEDIA_START:
        flushBuffers(); // FIX7-CHAT: never overtake buffered words
        if (mediaOpen) {
          emit("warning", "Ignored duplicate media_start event.");
          return;
        }
        mediaOpen = true;
        currentMediaKind = event.metadata?.media_kind || "image";
        emit("mediaStart", { kind: currentMediaKind, metadata: event.metadata || {}, event });
        break;
      case RESPONSE_EVENT_TYPES.MEDIA_DELTA:
        flushBuffers(); // FIX7-CHAT: never overtake buffered words
        if (!mediaOpen) {
          emit("warning", "Ignored media_delta outside a media block.");
          return;
        }
        if (typeof event.content === "string" && event.content) {
          emit("mediaDelta", { kind: currentMediaKind, content: event.content, event });
        }
        break;
      case RESPONSE_EVENT_TYPES.MEDIA_END:
        flushBuffers(); // FIX7-CHAT: never overtake buffered words
        if (!mediaOpen) {
          emit("warning", "Ignored media_end without media_start.");
          return;
        }
        mediaOpen = false;
        emit("mediaEnd", {
          kind: currentMediaKind,
          url: event.metadata?.media_url || null,
          metadata: event.metadata || {},
          event,
        });
        currentMediaKind = null;
        break;
      case RESPONSE_EVENT_TYPES.USAGE:
        flushBuffers(); // FIX7-CHAT: never overtake buffered words
        emit("usage", event.usage || {}, event);
        break;
      case RESPONSE_EVENT_TYPES.MESSAGE_END:
        if (textOpen || reasoningOpen || toolOpen || mediaOpen) {
          // FIX3-CHAT: render what did arrive before reporting the
          // truncation — buffered text was silently dropped.
          flushBuffers();
          emit("error", {
            category: "stream_error",
            message: "Response ended with an incomplete content block.",
            retryable: false,
          });
          terminal = true;
          terminalKind = "error";
          break;
        }
        terminal = true;
        terminalKind = "end";
        flushBuffers();
        emit("messageEnd", event);
        break;
      case RESPONSE_EVENT_TYPES.ERROR:
        terminal = true;
        terminalKind = "error";
        flushBuffers();
        emit("error", event.error || { category: "unknown", message: "The model could not answer. Try again." }, event);
        break;
      default:
        // Forward compatibility: future non-rendered event types are safe no-ops.
        flushBuffers();
        emit("unknown", event);
        break;
    }
  }

  function handleLegacy({ event, data }) {
    // When canonical events are present, legacy token frames are compatibility
    // duplicates emitted for older clients; ignore them in the new response path.
    if (sawCanonical && (event === "message" || data === "[DONE]")) return;
    // FIX4-CHAT-VOICE: terminal legacy frames fire once — an error
    // followed by [DONE] (or a duplicate) must not finalize twice.
    if (terminal) return;
    if (event === "error") {
      terminal = true;
      flushBuffers();
      emit("error", { category: "unknown", message: typeof data === "string" && data ? data : "The model could not answer. Try again." });
      return;
    }
    if (data === "[DONE]") {
      terminal = true;
      flushBuffers();
      emit("messageEnd", { finish_reason: "stop" });
      return;
    }
    // FIX11-CHAT: a named notice frame (citation_grounding,
    // output_validation, …) is not reply text — its JSON landed
    // in the answer on a legacy stream. Only plain message
    // frames carry legacy tokens.
    if (event && event !== "message") {
      emit("warning", `Ignored ${event} notice frame.`);
      return;
    }
    if (typeof data === "string" && data && data !== "[DONE]") emit("textDelta", data);
  }

  return {
    handleSSE(frame) {
      if (destroyed || finalized || !frame) return;
      if (frame.event === "response_event") handleCanonical(frame.data);
      else handleLegacy(frame);
    },
    // Exposed for callers that need to force-flush on abort/cancel
    flush,
    // SG-0554: retire the controller (cancels pending rAF, clears buffers)
    destroy,
    // SG-0560: flush count + total/max flush-handler ms + pending sizes
    getRenderStats,
    get sawCanonical() { return sawCanonical; },
    get sawNumberedEvent() { return lastSequence >= 0; },
    get missingEventCount() { return missingEventCount; },
    get terminal() { return terminal; },
    get messageId() { return messageId; },
    get requestId() { return requestId; },
    get isFinalized() { return finalized; },
  };
}
