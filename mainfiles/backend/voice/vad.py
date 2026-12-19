"""
voice/vad.py — deterministic local voice activity detection (SG-0678, D-VOICE2-1).

Energy/silence segmentation over a recorded PCM WAV. No live engine, no
VAD library, no model: the audio is decoded with stdlib ``wave`` and
framed into 20 ms RMS-energy frames with ``numpy`` (already a dependency).

Method: noise floor = 20th-percentile frame RMS; threshold =
``min(max(3 * floor, 0.005), 0.5 * peak RMS)``. The absolute floor
(0.005) keeps pure digital silence at zero segments; the 0.5 * peak cap
keeps continuous speech detectable when there is no quiet stretch to
learn the floor from. Frames at or above the threshold are speech;
runs shorter than ``min_speech_ms`` are dropped, runs separated by less
than ``min_silence_ms`` are merged.

Limits, stated plainly: this is energy only. It cannot separate speakers,
cannot tell speech from loud non-speech noise, and says nothing about
what was said. A WAV that is not PCM (or not a WAV at all) raises
``ValueError`` instead of producing a fabricated segmentation.
"""
from __future__ import annotations

import io
import wave
from typing import TYPE_CHECKING

if TYPE_CHECKING:  # lazy at runtime (P4-G7 cold start)
    import numpy as np


FRAME_MS = 20
MIN_SPEECH_MS = 100
MIN_SILENCE_MS = 200
ABSOLUTE_FLOOR = 0.005
FLOOR_RATIO = 3.0


def decode_pcm_wav(data: bytes) -> tuple[np.ndarray, int]:
    """Decode a PCM WAV to mono float samples in [-1, 1] + sample rate.

    Supports 8/16/24/32-bit PCM, mono or stereo (stereo is averaged to
    mono). Raises ValueError for anything that is not a readable PCM WAV.
    """
    # P4-G7: numpy only serves VAD maths; importing it at module level
    # taxed every cold start (~0.07 s).
    import numpy as np
    if not data:
        raise ValueError("Empty audio: no WAV data to segment.")
    try:
        with wave.open(io.BytesIO(data), "rb") as wav:
            nchannels = wav.getnchannels()
            sampwidth = wav.getsampwidth()
            rate = wav.getframerate()
            nframes = wav.getnframes()
            raw = wav.readframes(nframes)
    except Exception as exc:  # noqa: BLE001
        raise ValueError(f"Not a readable WAV file: {exc}") from exc
    if nframes == 0:
        raise ValueError("Empty audio: the WAV contains no frames.")
    # FIX8-CHAT: a truncated file reshaped into a raw numpy error
    # ('cannot reshape array of size 295') instead of plain words.
    expected = nframes * nchannels * sampwidth
    if len(raw) < expected:
        raise ValueError(
            "This WAV file is truncated or incomplete, so it cannot "
            "be read. Record or export it again.")
    if nchannels not in (1, 2):
        raise ValueError(f"Only mono or stereo WAV is supported, got {nchannels} channels.")
    if sampwidth == 1:
        samples = (np.frombuffer(raw, dtype=np.uint8).astype(np.float64) - 128.0) / 128.0
    elif sampwidth == 2:
        samples = np.frombuffer(raw, dtype="<i2").astype(np.float64) / 32768.0
    elif sampwidth == 3:
        arr = np.frombuffer(raw, dtype=np.uint8).reshape(-1, 3).astype(np.int32)
        values = arr[:, 0] | (arr[:, 1] << 8) | (arr[:, 2] << 16)
        values = np.where(values >= (1 << 23), values - (1 << 24), values)
        samples = values.astype(np.float64) / 8388608.0
    elif sampwidth == 4:
        samples = np.frombuffer(raw, dtype="<i4").astype(np.float64) / 2147483648.0
    else:
        raise ValueError(f"Unsupported PCM sample width: {sampwidth} bytes.")
    if nchannels == 2:
        samples = samples.reshape(-1, 2).mean(axis=1)
    return samples.astype(np.float64), rate


def detect_voice_activity(
    data: bytes,
    *,
    frame_ms: int = FRAME_MS,
    min_speech_ms: int = MIN_SPEECH_MS,
    min_silence_ms: int = MIN_SILENCE_MS,
) -> dict:
    """Segment a WAV recording into speech segments.

    Returns ``{segments, duration_s, speech_s, speech_ratio, sample_rate,
    frame_ms, threshold}`` where each segment is ``{start, end, duration}``
    in seconds. Pure silence yields ``segments: []``.
    """
    import numpy as np
    if not isinstance(frame_ms, int) or isinstance(frame_ms, bool) \
            or not 1 <= frame_ms <= 10_000:
        raise ValueError("Frame length must be a positive number of "
                         "milliseconds.")
    for _value in (min_speech_ms, min_silence_ms):
        if isinstance(_value, bool) \
                or not isinstance(_value, (int, float)) \
                or not 0 <= _value <= 3_600_000:
            raise ValueError(
                "Speech and silence lengths cannot be negative.")
    samples, rate = decode_pcm_wav(data)
    # FIX15-BACKEND: the frame length derives from the header's
    # sample rate and the pad allocation from the frame length, so
    # a 244-byte WAV claiming 200 MHz made VAD pad-allocate
    # millions of samples. Real audio rates top out at 384 kHz;
    # anything beyond is a crafted/corrupt header, refused plain.
    if not 1000 <= rate <= 384_000:
        raise ValueError(
            "This WAV file has an unreadable sample rate "
            f"({rate} Hz), so it cannot be segmented.")
    duration_s = len(samples) / rate
    frame_len = max(1, int(rate * frame_ms / 1000))
    n_frames = int(np.ceil(len(samples) / frame_len))
    padded = np.pad(samples, (0, n_frames * frame_len - len(samples)))
    frames = padded.reshape(n_frames, frame_len)
    rms = np.sqrt(np.mean(frames ** 2, axis=1))
    peak = float(rms.max()) if n_frames else 0.0
    if peak <= 0.0:
        return {
            "segments": [], "duration_s": round(duration_s, 3), "speech_s": 0.0,
            "speech_ratio": 0.0, "sample_rate": rate, "frame_ms": frame_ms,
            "threshold": 0.0,
        }
    floor = float(np.percentile(rms, 20))
    threshold = min(max(FLOOR_RATIO * floor, ABSOLUTE_FLOOR), 0.5 * peak)
    speech = rms >= threshold
    # Collect runs of speech frames.
    runs: list[list[int]] = []
    start = None
    for i, is_speech in enumerate(speech):
        if is_speech and start is None:
            start = i
        elif not is_speech and start is not None:
            runs.append([start, i - 1])
            start = None
    if start is not None:
        runs.append([start, n_frames - 1])
    # Merge runs separated by less than min_silence_ms.
    min_gap = max(1, int(min_silence_ms / frame_ms))
    merged: list[list[int]] = []
    for run in runs:
        if merged and run[0] - merged[-1][1] - 1 < min_gap:
            merged[-1][1] = run[1]
        else:
            merged.append(list(run))
    # Drop runs shorter than min_speech_ms.
    min_len = max(1, int(np.ceil(min_speech_ms / frame_ms)))
    frame_s = frame_len / rate
    segments = []
    for a, b in merged:
        if b - a + 1 < min_len:
            continue
        seg_start = round(a * frame_s, 3)
        seg_end = round(min((b + 1) * frame_s, duration_s), 3)
        segments.append({
            "start": seg_start,
            "end": seg_end,
            "duration": round(seg_end - seg_start, 3),
        })
    speech_s = round(sum(s["duration"] for s in segments), 3)
    return {
        "segments": segments,
        "duration_s": round(duration_s, 3),
        "speech_s": speech_s,
        "speech_ratio": round(speech_s / duration_s, 3) if duration_s else 0.0,
        "sample_rate": rate,
        "frame_ms": frame_ms,
        "threshold": round(threshold, 6),
    }
