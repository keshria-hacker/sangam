"""backend/vision/analysis.py — deterministic local image + DOM analysis.

Vision cluster batch (D-VIS-1, D-VIS-2, D-VIS-4). Pillow + stdlib only;
no live model, no OCR, no network.

``analyze_image`` reports structural facts about pixels: format,
dimensions, mode, aspect ratio, orientation, mean brightness,
contrast (luminance stddev), dominant colours (quantized histogram),
a colourfulness estimate (mean HSV saturation — labelled an estimate,
not a judgement), and an EXIF subset (make/model/datetime, only when
the file carries them). It never describes what the image depicts.

``analyze_dom`` inventories an HTML snapshot for screenshot UI
analysis: tag counts, heading outline, buttons, links, form fields
with label association, image alt coverage, landmarks.

``describe_chart_csv`` runs the existing deterministic CSV path
(``data_analysis.parse_csv`` + ``preview``) over chart data supplied
as text, and ``validate_diagram_doc`` runs the existing
``diagram_ir.validate_diagram`` over a diagram doc dict.
"""
from __future__ import annotations

import io
from collections import Counter
from html.parser import HTMLParser


# --- image ---------------------------------------------------------------

def _hex(rgb: tuple[int, int, int]) -> str:
    return "#{:02x}{:02x}{:02x}".format(*rgb)


def analyze_image(data: bytes) -> dict:
    """Structural facts about image bytes. Raises ValueError on bytes
    Pillow cannot decode — never a fabricated analysis."""
    if not data:
        raise ValueError("Empty image data.")
    try:
        from PIL import Image
    except ImportError as exc:
        raise ValueError("The picture tools are not installed on this computer, so this image cannot be analysed here.") from exc
    try:
        with Image.open(io.BytesIO(data)) as img:
            # FIX7-SEC: declared-pixel cap before load() inflates a
            # crafted image (decompression bomb), matching the other
            # local image paths (everyday/poster/pixel_rag: 40 MP).
            if img.width * img.height > 40_000_000:
                raise ValueError(
                    f"Image is too large to analyse "
                    f"({img.width}x{img.height}; at most 40 megapixels).")
            img.load()
            fmt = img.format
            width, height = img.size
            mode = img.mode
            exif: dict[str, str] = {}
            try:
                raw_exif = img.getexif()
                if raw_exif:
                    # EXIF tags: 271 make, 272 model, 306 datetime,
                    # 36867 datetime_original.
                    if raw_exif.get(271):
                        exif["make"] = str(raw_exif[271])
                    if raw_exif.get(272):
                        exif["model"] = str(raw_exif[272])
                    if raw_exif.get(36867):
                        exif["datetime_original"] = str(raw_exif[36867])
                    elif raw_exif.get(306):
                        exif["datetime_original"] = str(raw_exif[306])
            except Exception:  # noqa: BLE001 — EXIF is best-effort metadata
                exif = {}
            rgb = img.convert("RGB")
            lum = img.convert("L")
    except ValueError:
        raise
    except Exception as exc:  # noqa: BLE001 — undecodable bytes are a caller error
        raise ValueError("This image is damaged and cannot be opened. Choose the picture again, or a different copy of it.") from exc
    # Luminance stats (stdlib statistics over a downsampled copy so a
    # huge image stays cheap).

    small_lum = lum.copy()
    small_lum.thumbnail((256, 256))
    pixels = list(small_lum.getdata())
    n = len(pixels)
    mean = sum(pixels) / n if n else 0.0
    contrast = (sum((p - mean) ** 2 for p in pixels) / n) ** 0.5 if n else 0.0
    # Dominant colours: quantized histogram over a small RGB copy.
    small_rgb = rgb.copy()
    small_rgb.thumbnail((64, 64))
    counts = Counter(small_rgb.getdata())
    total = sum(counts.values()) or 1
    dominant = [
        {"color": _hex(color), "share": round(count / total, 4)}
        for color, count in counts.most_common(5)
    ]
    # Colourfulness estimate: mean saturation of the HSV image.
    hsv = small_rgb.convert("HSV")
    sats = [px[1] for px in hsv.getdata()]
    mean_sat = (sum(sats) / len(sats) / 255.0) if sats else 0.0
    if width > height:
        orientation = "landscape"
    elif height > width:
        orientation = "portrait"
    else:
        orientation = "square"
    return {
        "format": fmt,
        "width": width,
        "height": height,
        "mode": mode,
        "aspect_ratio": round(width / height, 4) if height else None,
        "orientation": orientation,
        "mean_brightness": round(mean, 2),
        "contrast": round(contrast, 2),
        "dominant_colors": dominant,
        "colorfulness_estimate": round(mean_sat, 4),
        "colorful": mean_sat > 0.25,
        "exif": exif,
    }


# --- DOM -----------------------------------------------------------------

_VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input",
         "link", "meta", "param", "source", "track", "wbr"}


class _DomInventory(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.tag_counts: Counter = Counter()
        self.headings: list[dict] = []
        self.buttons: list[dict] = []
        self.links: list[dict] = []
        self.fields: list[dict] = []
        self.images_total = 0
        self.images_with_alt = 0
        self.landmarks: Counter = Counter()
        self.forms = 0
        self._label_fors: set[str] = set()
        self._label_depth = 0
        self._heading_level: int | None = None
        self._heading_text: list[str] = []
        self._button_text: list[str] | None = None
        self._button_label: str | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attrs_d = dict(attrs)
        self.tag_counts[tag] += 1
        if tag in ("header", "nav", "main", "footer", "aside"):
            self.landmarks[tag] += 1
        if attrs_d.get("role") in ("banner", "navigation", "main",
                                   "contentinfo", "complementary", "form", "search"):
            self.landmarks[attrs_d["role"]] += 1
        if tag == "label":
            self._label_depth += 1
            if attrs_d.get("for"):
                self._label_fors.add(attrs_d["for"])
        if tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            self._heading_level = int(tag[1])
            self._heading_text = []
        if tag == "button":
            self._button_text = []
            self._button_label = attrs_d.get("aria-label")
        if tag == "a":
            self.links.append({"href": attrs_d.get("href"),
                               "has_href": bool(attrs_d.get("href"))})
        if tag == "form":
            self.forms += 1
        if tag in ("input", "select", "textarea"):
            self.fields.append({
                "tag": tag,
                "type": attrs_d.get("type", "text" if tag == "input" else tag),
                "name": attrs_d.get("name"),
                "id": attrs_d.get("id"),
                # Wrapped in a <label> at parse time; a matching
                # <label for=id> may appear later in the document, so
                # the final labelled flag is resolved in result().
                "wrapped": self._label_depth > 0,
                "labelled": False,
            })
        if tag == "img":
            self.images_total += 1
            if (attrs_d.get("alt") or "").strip():
                self.images_with_alt += 1

    def handle_endtag(self, tag: str) -> None:
        if tag == "label" and self._label_depth:
            self._label_depth -= 1
        if tag in ("h1", "h2", "h3", "h4", "h5", "h6") and self._heading_level is not None:
            text = "".join(self._heading_text).strip()
            self.headings.append({"level": self._heading_level, "text": text})
            self._heading_level = None
            self._heading_text = []
        if tag == "button" and self._button_text is not None:
            text = "".join(self._button_text).strip()
            self.buttons.append({
                "text": text,
                "labelled": bool(text or self._button_label),
            })
            self._button_text = None
            self._button_label = None

    def handle_data(self, data: str) -> None:
        if self._heading_level is not None:
            self._heading_text.append(data)
        if self._button_text is not None:
            self._button_text.append(data)

    def result(self) -> dict:
        for field in self.fields:
            wrapped = field.pop("wrapped")
            field["labelled"] = bool(
                wrapped or (field.get("id") and field["id"] in self._label_fors))
        return {
            "tag_counts": dict(self.tag_counts),
            "headings": self.headings,
            "buttons": {"total": len(self.buttons),
                        "unlabelled": sum(1 for b in self.buttons if not b["labelled"]),
                        "labels": [b["text"] for b in self.buttons if b["text"]][:20]},
            "links": {"total": len(self.links),
                      "without_href": sum(1 for l in self.links if not l["has_href"])},
            "forms": self.forms,
            "fields": self.fields,
            "fields_unlabelled": sum(1 for f in self.fields if not f["labelled"]),
            "images": {"total": self.images_total,
                       "with_alt": self.images_with_alt,
                       "without_alt": self.images_total - self.images_with_alt},
            "landmarks": dict(self.landmarks),
        }


def analyze_dom(html: str) -> dict:
    """Deterministic inventory of an HTML snapshot (stdlib only).

    Raises ValueError on empty input. Malformed HTML is tolerated by
    the parser and inventoried as parsed — never silently repaired.
    """
    if not (html or "").strip():
        raise ValueError("Empty HTML.")
    parser = _DomInventory()
    parser.feed(html)
    parser.close()
    return parser.result()


# --- diagram / chart (existing deterministic paths) ----------------------

def validate_diagram_doc(doc: dict) -> dict:
    """Run the existing diagram validator over a diagram doc dict."""
    from ..diagram_ir import validate_diagram

    diagnostics = validate_diagram(doc)
    return {"diagnostics": diagnostics, "valid": diagnostics == []}


def describe_chart_csv(csv_text: str) -> dict:
    """Run the existing deterministic CSV path over chart data text."""
    from ..data_analysis import parse_csv, preview

    dataset = parse_csv(csv_text)
    return preview(dataset)
