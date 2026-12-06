"""backend/vision/ — deterministic local vision + multimodal helpers.

Vision cluster batch (SG-0688/SG-0689/SG-0692/SG-0694/SG-0695/SG-0696/
SG-0697/SG-0699, D-VIS-1–D-VIS-8). Everything here runs locally with no
live vision/generation provider:

- ``analysis.analyze_image`` — Pillow structural facts about an image
  (format, dimensions, brightness, contrast, dominant colours, EXIF
  subset). It answers factual questions about pixels; it never says
  what the image *depicts* — that is open-ended visual interpretation
  and stays BLOCKED on a live vision model.
- ``analysis.analyze_dom`` — stdlib HTML inventory for screenshot UI
  analysis (tags, headings, buttons, links, forms + labels, alt
  coverage, landmarks).
- ``multimodal.validate_parts`` — per-part capability check for a
  multimodal message against a model's recorded capability flags.
- ``video`` — ffprobe probe + ffmpeg frame extraction + audio-track
  extraction for the media-job video kinds. A missing ffmpeg/ffprobe
  binary raises a clear error, never fabricated frames.

No module here calls a provider, invents a description, or guesses.
"""
