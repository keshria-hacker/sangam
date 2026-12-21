"""Audio depth, cloning-free (the voice studio salvage).

Pure helpers — no engine, no model, no reference audio anywhere:

* chunked long-form TTS: split only at sentence/clause boundaries,
  never mid-word (a single over-long word is kept whole and flagged);
* audiobook plans: chapters -> spans with deterministic per-span seeds
  (same text + seed -> same seeds) and chapter-gap rules;
* timed subtitles: SRT/VTT rendering plus word-level ASS (words split
  evenly across a cue — the ``even_split_words`` pattern), and fitting
  a voiced script back onto source segment timings;
* diarization *labels*: assigning speaker labels to segments from
  supplied turn boundaries. Sangam's STT engines return plain text, not
  turns, so labels are only ever carried from caller-supplied segments
  — never invented. A transcript without turn data has speaker None.
* WAV loudness normalisation for 16-bit PCM via the stdlib only.
"""
from __future__ import annotations

import hashlib
import io
import math
import re
import struct
import wave
from ..python_child import no_window_kwargs

# ---------------------------------------------------------------- chunking

_SENTENCE_RE = re.compile(r"(?<=[.!?\u2026])\s+")
_CLAUSE_RE = re.compile(r"(?<=[,;:\u2014\u2013])\s+")
_WORD_RE = re.compile(r"\S+")


def split_sentences(text: str) -> list[str]:
    text = re.sub(r"\s+", " ", (text or "")).strip()
    if not text:
        return []
    return [s.strip() for s in _SENTENCE_RE.split(text) if s.strip()]


def chunk_text(text: str, max_chars: int = 800) -> list[dict]:
    """Split ``text`` into chunks of at most ``max_chars`` characters.

    Cuts happen at sentence boundaries first, then clause boundaries,
    then word boundaries — never mid-word. A chunk dict carries the
    text plus ``cut`` (``sentence``/``clause``/``word``/``whole-word``)
    so callers can see exactly where a cut happened.
    """
    if max_chars < 1:
        raise ValueError("max_chars must be >= 1")
    chunks: list[dict] = []
    for sentence in split_sentences(text):
        if len(sentence) <= max_chars:
            chunks.append({"text": sentence, "cut": "sentence"})
            continue
        # Long sentence: clause splits, then word-boundary packing.
        pieces = [p for p in _CLAUSE_RE.split(sentence) if p]
        buf, buf_cut = "", "clause"
        for piece in pieces:
            if len(piece) > max_chars:
                if buf:
                    chunks.append({"text": buf.strip(), "cut": buf_cut})
                    buf, buf_cut = "", "clause"
                # Pack words; a single over-long word stays whole.
                cur = ""
                for word in _WORD_RE.findall(piece):
                    if cur and len(cur) + 1 + len(word) > max_chars:
                        chunks.append({"text": cur,
                                       "cut": "whole-word" if len(cur) > max_chars else "word"})
                        cur = word
                    else:
                        cur = f"{cur} {word}".strip()
                if cur:
                    chunks.append({"text": cur,
                                   "cut": "whole-word" if len(cur) > max_chars else "word"})
                continue
            if buf and len(buf) + 1 + len(piece) > max_chars:
                chunks.append({"text": buf.strip(), "cut": buf_cut})
                buf, buf_cut = piece, "clause"
            else:
                buf = f"{buf} {piece}".strip() if buf else piece
        if buf:
            chunks.append({"text": buf.strip(), "cut": buf_cut})
    return chunks


# ---------------------------------------------------------------- audiobook

def segment_seed(seed: int, chapter_index: int, span_index: int) -> int:
    """Deterministic per-span seed (the voice studio's ``segment_seed``)."""
    digest = hashlib.sha256(
        f"{seed}:{chapter_index}:{span_index}".encode()).hexdigest()
    return int(digest[:8], 16)


def audiobook_plan(text: str, seed: int = 0, chapters: list[dict] | None = None,
                   chapter_gap_ms: int = 1500, span_gap_ms: int = 250,
                   max_chars: int = 800) -> dict:
    """Build a chapter/span plan. ``chapters`` may be [{title, text}];
    otherwise the whole text is one untitled chapter. The export
    manifest lists chapters in order with their spans and seeds — it
    is a plan, not audio; rendering happens through the TTS engine.
    """
    # FIX42-C: wrong-shape chapters (title/text not text, a
    # chapter that is not an object) crashed the plan route
    # with a TypeError 500; the media-job bounds already
    # refuse these shapes with plain words.
    if not isinstance(text, str):
        raise ValueError("audiobook text must be text")
    if chapters is None:
        chapters = [{"title": "", "text": text}]
    if not isinstance(chapters, list):
        raise ValueError("audiobook chapters must be a list")
    out_chapters = []
    for ci, chapter in enumerate(chapters):
        if not isinstance(chapter, dict) \
                or not isinstance(chapter.get("text", ""), str) \
                or not isinstance(chapter.get("title", ""), str):
            raise ValueError(
                "each audiobook chapter needs title and text "
                "as text")
        spans = []
        for si, chunk in enumerate(chunk_text(chapter.get("text", ""), max_chars)):
            spans.append({"text": chunk["text"], "cut": chunk["cut"],
                          "seed": segment_seed(seed, ci, si),
                          "gap_after_ms": span_gap_ms})
        if spans:
            spans[-1]["gap_after_ms"] = chapter_gap_ms
        out_chapters.append({"title": chapter.get("title", ""),
                             "spans": spans})
    return {"seed": seed, "chapter_gap_ms": chapter_gap_ms,
            "span_gap_ms": span_gap_ms, "chapters": out_chapters,
            "manifest": "chaptered export: chapters in order, spans in "
                        "order, seeds deterministic per (seed, chapter, span)."}


# ---------------------------------------------------------------- subtitles

def _fmt_srt(t: float) -> str:
    ms = max(0, int(round(t * 1000)))
    return f"{ms // 3600000:02d}:{(ms // 60000) % 60:02d}:{(ms // 1000) % 60:02d},{ms % 1000:03d}"


def _fmt_vtt(t: float) -> str:
    ms = max(0, int(round(t * 1000)))
    return f"{ms // 3600000:02d}:{(ms // 60000) % 60:02d}:{(ms // 1000) % 60:02d}.{ms % 1000:03d}"


def _fmt_ass(t: float) -> str:
    cs = max(0, int(round(t * 100)))
    return f"{cs // 360000:01d}:{(cs // 6000) % 60:02d}:{(cs // 100) % 60:02d}.{cs % 100:02d}"


def validate_segments(segments: object) -> list[dict]:
    """Validate timed segments; returns fixable diagnostics."""
    errs: list[dict] = []

    def err(code: str, message: str, fix: str) -> dict:
        return {"code": code, "message": message, "supportedFixes": fix}

    if not isinstance(segments, list) or not segments:
        return [err("no-segments", "segments must be a non-empty list",
                    "Supply timed segments [{start, end, text}].")]
    prev_end = 0.0
    for i, seg in enumerate(segments):
        if not isinstance(seg, dict):
            errs.append(err("bad-segment", f"segments[{i}] must be an object",
                            "Replace it with {start, end, text}."))
            continue
        start, end = seg.get("start"), seg.get("end")
        # FIX42-C: bool is an int subclass (start=true rendered
        # as 1s) and NaN/inf passed every comparison, then the
        # renderers crashed converting them — a 500 where the
        # other bad timings get a plain diagnostic. Non-text
        # text/speaker crashed .strip() the same way.
        if isinstance(start, bool) or isinstance(end, bool) \
                or not isinstance(start, (int, float)) \
                or not isinstance(end, (int, float)) \
                or not math.isfinite(start) \
                or not math.isfinite(end):
            errs.append(err("bad-timing", f"segments[{i}] needs numeric start/end",
                            "Set start/end in seconds, e.g. 0.0 and 2.5."))
            continue
        if start < 0 or end <= start:
            errs.append(err("bad-timing",
                            f"segments[{i}] needs 0 <= start < end",
                            "Fix start/end so the cue has positive duration."))
        if start < prev_end - 1e-9:
            errs.append(err("overlap",
                            f"segments[{i}] starts before the previous cue ends",
                            "Re-time the cues so they do not overlap."))
        prev_end = max(prev_end, end)
        if not isinstance(seg.get("text"), str) \
                or not seg["text"].strip():
            errs.append(err("empty-text", f"segments[{i}].text is empty",
                            "Add the spoken text for this cue."))
        if seg.get("speaker") is not None \
                and not isinstance(seg.get("speaker"), str):
            errs.append(err("bad-speaker",
                            f"segments[{i}].speaker must be text",
                            "Set speaker to a name, or leave it out."))
    return errs


def render_srt(segments: list[dict]) -> str:
    lines = []
    for i, seg in enumerate(segments, 1):
        label = f" [{seg['speaker']}]" if seg.get("speaker") else ""
        lines.append(f"{i}\n{_fmt_srt(seg['start'])} --> {_fmt_srt(seg['end'])}"
                     f"\n{label.strip() + ' ' if label else ''}{seg['text'].strip()}")
    return "\n\n".join(lines) + "\n"


def render_vtt(segments: list[dict]) -> str:
    lines = ["WEBVTT", ""]
    for seg in segments:
        label = f"<v {seg['speaker']}> " if seg.get("speaker") else ""
        lines.append(f"{_fmt_vtt(seg['start'])} --> {_fmt_vtt(seg['end'])}")
        lines.append(f"{label}{seg['text'].strip()}\n")
    return "\n".join(lines)


def _ass_escape(text: str) -> str:
    return text.replace("{", "\\{").replace("}", "\\}").replace("\n", " ")


def render_ass_word_level(segments: list[dict]) -> str:
    """Word-level karaoke ASS: each word's duration sums exactly to
    its cue duration (even split, remainder on the last word)."""
    header = ("[Script Info]\nScriptType: v4.00+\n\n"
              "[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, "
              "SecondaryColour, OutlineColour, BackColour, Bold, Italic, "
              "Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, "
              "BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, "
              "MarginV, Encoding\n"
              "Style: Default,Arial,20,&H00FFFFFF,&H0000FFFF,&H00000000,"
              "&H00000000,0,0,0,0,100,100,0,0,1,2,0,2,10,10,10,1\n\n"
              "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, "
              "MarginR, MarginV, Effect, Text\n")
    events = []
    for seg in segments:
        words = seg["text"].split()
        dur = seg["end"] - seg["start"]
        if not words:
            continue
        # Even split in centiseconds; remainder goes to the last word so
        # the word timings sum exactly to the cue duration.
        total_cs = int(round(dur * 100))
        per = total_cs // len(words)
        cursor = seg["start"]
        parts = []
        for wi, word in enumerate(words):
            w_dur = (total_cs - per * (len(words) - 1)) / 100.0 if wi == len(words) - 1 else per / 100.0
            parts.append(f"{{\\k{int(round(w_dur * 100))}}}{_ass_escape(word)}")
            cursor += w_dur
        events.append(f"Dialogue: 0,{_fmt_ass(seg['start'])},{_fmt_ass(seg['end'])},"
                      f"Default,,0,0,0,,{' '.join(parts)}")
    return header + "\n".join(events) + "\n"


def fit_script_to_segments(segments: list[dict], script: str) -> list[dict]:
    """Fit a voiced script onto source timings: script words are
    distributed across cues in proportion to cue duration (at least
    one word per cue while words remain). Timings are never invented
    beyond the supplied segments — an empty script returns the
    original cue texts."""
    words = script.split()
    if not words:
        return [dict(s) for s in segments]
    total_dur = sum(s["end"] - s["start"] for s in segments) or 1.0
    fitted, idx = [], 0
    for si, seg in enumerate(segments):
        remaining_cues = len(segments) - si
        remaining_words = len(words) - idx
        if si == len(segments) - 1:
            take = remaining_words
        else:
            take = max(1, round((seg["end"] - seg["start"]) / total_dur * len(words)))
            take = min(take, remaining_words - (remaining_cues - 1))
            take = max(take, 1) if remaining_words >= remaining_cues else remaining_words
        fitted.append({**seg, "text": " ".join(words[idx:idx + take])})
        idx += take
    return fitted


def label_segments(segments: list[dict], turns: list[dict]) -> list[dict]:
    """Diarization labels from supplied turn boundaries only.

    ``turns``: [{start, speaker}]. Each segment takes the speaker of
    the turn covering most of its span; segments outside every turn
    keep speaker None (unknown is reported, not guessed).
    """
    out = []
    for seg in segments:
        best, best_overlap = None, 0.0
        for turn in turns:
            # FIX42-C: a wrong-shape turn (start as text, a
            # non-object, a non-text speaker) crashed the dub
            # route comparing str with float; such a turn
            # labels nothing instead.
            if not isinstance(turn, dict):
                continue
            t_start = turn.get("start", 0.0)
            t_end = turn.get("end", float("inf"))
            if isinstance(t_start, bool) \
                    or isinstance(t_end, bool) \
                    or not isinstance(t_start, (int, float)) \
                    or not isinstance(t_end, (int, float)) \
                    or math.isnan(t_start) or math.isnan(t_end) \
                    or not isinstance(turn.get("speaker"), str):
                continue
            overlap = max(0.0, min(seg["end"], t_end)
                          - max(seg["start"], t_start))
            if overlap > best_overlap:
                best, best_overlap = turn.get("speaker"), overlap
        out.append({**seg, "speaker": best})
    return out


# ---------------------------------------------------------------- loudness

def normalize_wav(data: bytes, target_peak: float = 0.89) -> bytes:
    """Peak-normalise 16-bit PCM WAV via stdlib only.

    Raises ValueError for non-WAV / unsupported formats instead of
    producing a fake normalised file. Silence passes through unchanged.
    """
    try:
        with wave.open(io.BytesIO(data), "rb") as wav:
            params = wav.getparams()
            frames = wav.readframes(wav.getnframes())
    except Exception as exc:  # noqa: BLE001
        raise ValueError(f"not a readable WAV file: {exc}") from exc
    if params.sampwidth != 2:
        raise ValueError("only 16-bit PCM WAV is supported for normalisation")
    count = len(frames) // 2
    samples = struct.unpack(f"<{count}h", frames)
    peak = max((abs(s) for s in samples), default=0)
    if peak == 0:
        return data
    scale = (target_peak * 32767) / peak
    scaled = struct.pack(f"<{count}h",
                         *(max(-32768, min(32767, int(round(s * scale)))) for s in samples))
    buf = io.BytesIO()
    with wave.open(buf, "wb") as out:
        out.setparams(params)
        out.writeframes(scaled)
    return buf.getvalue()


def join_wav_bytes(parts: list[bytes], gap_ms: int = 250) -> bytes:
    """Concatenate same-format WAV chunks with silence gaps.

    Raises ValueError when chunks are not WAV or formats differ —
    concatenation never silently resamples or truncates.
    """
    if not parts:
        raise ValueError("no audio chunks to join")
    parsed = []
    for part in parts:
        try:
            with wave.open(io.BytesIO(part), "rb") as wav:
                parsed.append((wav.getparams(), wav.readframes(wav.getnframes())))
        except Exception as exc:  # noqa: BLE001
            raise ValueError(f"chunk is not a readable WAV file: {exc}") from exc
    first = parsed[0][0]
    for params, _ in parsed[1:]:
        if (params.nchannels, params.sampwidth, params.framerate) != \
                (first.nchannels, first.sampwidth, first.framerate):
            raise ValueError("WAV chunks have differing formats; cannot join")
    gap_frames = int(first.framerate * gap_ms / 1000) if gap_ms else 0
    silence = b"\x00" * (gap_frames * first.nchannels * first.sampwidth)
    frames = b""
    for i, (_params, data) in enumerate(parsed):
        if i:
            frames += silence
        frames += data
    buf = io.BytesIO()
    with wave.open(buf, "wb") as out:
        out.setparams(first)
        out.writeframes(frames)
    return buf.getvalue()


# ------------------------------------------------------- P8-GAP-2 music bed
MUSIC_BEDS = {"calm": (261.63, 329.63, 392.00),   # C major pad
              "bright": (293.66, 369.99, 440.00)}  # D major pad


def mix_music_bed(wav_bytes: bytes, style: str = "calm",
                  intro_ms: int = 1200, outro_ms: int = 1200) -> bytes:
    """Mix a gentle synthesized chord pad under 16-bit PCM WAV speech.

    Stdlib synthesis only (no sampled music, no external files): the
    pad plays alone for the intro/outro and quietly under speech.
    Raises ValueError for non-16-bit/non-WAV input — never fakes it.
    """
    import math
    if style not in MUSIC_BEDS:
        raise ValueError(f"Unknown music bed: {style}. Use: {', '.join(MUSIC_BEDS)}")
    try:
        with wave.open(io.BytesIO(wav_bytes), "rb") as wav:
            params = wav.getparams()
            raw = wav.readframes(wav.getnframes())
    except Exception as exc:
        raise ValueError(f"music bed needs readable WAV audio: {exc}") from exc
    if params.sampwidth != 2:
        raise ValueError("music bed needs 16-bit PCM WAV audio")
    channels, rate = params.nchannels, params.framerate
    speech_frames = len(raw) // (2 * channels)
    intro = int(rate * intro_ms / 1000)
    outro = int(rate * outro_ms / 1000)
    total = intro + speech_frames + outro
    freqs = MUSIC_BEDS[style]
    out = bytearray()
    for i in range(total):
        t = i / rate
        # Pad envelope: full in intro/outro, ducked under speech.
        if i < intro:
            gain = 0.16 * min(1.0, i / max(1, intro // 2))
        elif i >= intro + speech_frames:
            gain = 0.16 * max(0.0, 1.0 - (i - intro - speech_frames) / max(1, outro))
        else:
            gain = 0.035
        pad = gain * sum(math.sin(2 * math.pi * f * t) for f in freqs) / len(freqs)
        for ch in range(channels):
            sample = 0
            if intro <= i < intro + speech_frames:
                idx = ((i - intro) * channels + ch) * 2
                sample = struct.unpack_from("<h", raw, idx)[0]
            mixed = int(max(-32767, min(32767, sample + pad * 32767)))
            out += struct.pack("<h", mixed)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wav_out:
        wav_out.setparams(params)
        wav_out.writeframes(bytes(out))
    return buf.getvalue()


def wav_to_mp3(wav_bytes: bytes) -> bytes:
    """Real MP3 via the system ffmpeg when present; honest error else."""
    import shutil
    import subprocess
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise ValueError(
            "MP3 needs ffmpeg on this machine and it is not installed; "
            "the WAV render is unchanged. Install ffmpeg or use WAV.")
    proc = subprocess.run(
        [ffmpeg, "-v", "error", "-i", "pipe:0", "-codec:a", "libmp3lame",
         "-q:a", "4", "-f", "mp3", "pipe:1"],
        input=wav_bytes, capture_output=True, timeout=120, check=False, **no_window_kwargs())
    if proc.returncode != 0 or not proc.stdout:
        raise ValueError("ffmpeg could not encode MP3 from this audio")
    return proc.stdout
