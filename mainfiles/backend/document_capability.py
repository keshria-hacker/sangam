"""document_capability.py — deterministic document capability (SG-0316–SG-0328).

Provider-free by design (decision D-DOC-1): summarization is extractive
(TF-scored sentences), structured extraction is schema + regex, comparison
is difflib, and reports are assembled from those pieces. Nothing here calls
an LLM, so no live-provider acceptance is needed; summary *quality* is
fixture-verified only. Large documents are processed in bounded chunks
(decision D-DOC-4); provenance is section headings + PDF page numbers
(decision D-DOC-2).
"""
from __future__ import annotations

import re
from difflib import SequenceMatcher
from pathlib import Path

MAX_DOCUMENT_CHARS = 2_000_000
PROCESS_CHUNK_CHARS = 200_000
MAX_SUMMARY_SENTENCES = 8
MAX_COMPARE_ITEMS = 50
MAX_FIELDS = 50

_STOPWORDS = frozenset("""
a an the and or but if then else for of to in on at by with from as is are was were be been
being it its this that these those there here what when where which who whom how why not no
yes do does did done have has had can could will would shall should may might must i you he
she we they them his her their our your my me him us
""".split())

_SUMMARY_LENGTHS = {"short": 3, "medium": 5, "long": 8}

_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_DATE_RE = re.compile(
    r"\b(?:\d{4}-\d{2}-\d{2}|\d{1,2}/\d{1,2}/\d{4}|"
    r"(?:January|February|March|April|May|June|July|August|September|October|November|December)"
    r"\s+\d{1,2},\s+\d{4}|\d{1,2}\s+(?:January|February|March|April|May|June|July|August|"
    r"September|October|November|December)\s+\d{4})\b"
)
_MONEY_RE = re.compile(r"(?:\$|USD\s?|£|€)\s?\d[\d,]*(?:\.\d{1,2})?\b|\b\d[\d,]*(?:\.\d{1,2})?\s?(?:USD|EUR|GBP)\b")
_PERCENT_RE = re.compile(r"\b\d+(?:\.\d+)?\s?%")
_NUMBER_RE = re.compile(r"-?\b\d[\d,]*(?:\.\d+)?\b")
_HEADING_MD_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*$")
_HEADING_NUMBERED_RE = re.compile(r"^(\d+(?:\.\d+)*)\s+(\S.*)$")
_FIELD_TYPES = {"text", "number", "date", "email", "money", "percent"}


class DocumentCapabilityError(ValueError):
    """Raised for invalid input, over-limit documents, or bad schemas."""


def _sentences(text: str) -> list[str]:
    """Split text into sentences, paragraph by paragraph.

    Splitting per paragraph keeps each returned sentence a verbatim
    substring of its paragraph (headings stay attached to their own
    paragraph instead of merging into the next sentence).
    """
    out: list[str] = []
    for paragraph in re.split(r"\n\s*\n", (text or "").strip()):
        paragraph = paragraph.strip()
        if not paragraph:
            continue
        parts = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9\"'(])", paragraph)
        for part in parts:
            part = " ".join(part.split())
            if part:
                out.append(part)
    if not out and (text or "").strip():
        out = [" ".join(text.split())]
    return out


def _words(text: str) -> list[str]:
    return re.findall(r"[A-Za-z][A-Za-z0-9_'-]*", text.lower())


def split_sections(text: str) -> list[dict]:
    """Split text into sections by Markdown, numbered, or ALL-CAPS headings.

    Returns [{title, text}]; text before the first heading is the
    "Introduction" section. A line is an ALL-CAPS heading only when it is
    short, has no trailing period, and is mostly uppercase letters.
    """
    sections: list[dict] = []
    current_title = "Introduction"
    current_lines: list[str] = []

    def flush() -> None:
        body = "\n".join(current_lines).strip()
        if body:
            sections.append({"title": current_title, "text": body})

    for line in (text or "").splitlines():
        stripped = line.strip()
        title = None
        md = _HEADING_MD_RE.match(stripped)
        if md:
            title = md.group(2).strip()
        elif _HEADING_NUMBERED_RE.match(stripped) and len(stripped) <= 120:
            title = _HEADING_NUMBERED_RE.match(stripped).group(2).strip()
        elif (
            3 <= len(stripped) <= 80
            and not stripped.endswith(".")
            and sum(c.isupper() for c in stripped if c.isalpha()) >= 3
            and all((not c.isalpha()) or c.isupper() for c in stripped)
            and any(c.isalpha() for c in stripped)
        ):
            title = stripped.title()
        if title:
            flush()
            current_title = title
            current_lines = []
        else:
            current_lines.append(line)
    flush()
    return sections


def segment_document(path: Path, extension: str) -> list[dict]:
    """Segment a file into {page, section, text} pieces (D-DOC-2).

    PDF: one entry per (page, section) — page numbers come from the reader.
    DOCX: sections come from heading styles, page is None. Anything else:
    plain-text segmentation of the extracted text, page is None.
    """
    extension = extension.lower().lstrip(".")
    segments: list[dict] = []
    if extension == "pdf":
        from pypdf import PdfReader

        reader = PdfReader(str(path))
        for page_no, page in enumerate(reader.pages, start=1):
            page_text = page.extract_text() or ""
            if not page_text.strip():
                continue
            for section in split_sections(page_text):
                segments.append({"page": page_no, "section": section["title"], "text": section["text"]})
        return segments
    if extension == "docx":
        from docx import Document as DocxDocument

        doc = DocxDocument(str(path))
        current_title = "Introduction"
        current_lines: list[str] = []
        for para in doc.paragraphs:
            style = (para.style.name or "") if para.style is not None else ""
            if style.startswith("Heading") and para.text.strip():
                body = "\n".join(current_lines).strip()
                if body:
                    segments.append({"page": None, "section": current_title, "text": body})
                current_title = para.text.strip()
                current_lines = []
            elif para.text.strip():
                current_lines.append(para.text)
        body = "\n".join(current_lines).strip()
        if body:
            segments.append({"page": None, "section": current_title, "text": body})
        for table in doc.tables:
            cells = [c.text for row in table.rows for c in row.cells if c.text]
            if cells:
                segments.append({"page": None, "section": "Tables", "text": "\n".join(cells)})
        return segments
    from .document import extract_text

    text = extract_text(path, extension)
    for section in split_sections(text):
        segments.append({"page": None, "section": section["title"], "text": section["text"]})
    return segments


def _check_size(text: str) -> None:
    if len(text) > MAX_DOCUMENT_CHARS:
        raise DocumentCapabilityError(
            f"Document is too large ({len(text):,} characters; limit is "
            f"{MAX_DOCUMENT_CHARS:,}). Split it or summarise it in parts."
        )


def summarize(text: str, style: str = "medium", format: str = "paragraph") -> dict:
    """Extractive summary: TF-scored sentences, original order preserved.

    Every returned sentence comes verbatim from the source text. Long
    documents are summarized per 200k-char chunk and the chunk summaries
    are summarized again, so the output stays bounded.
    """
    if style not in _SUMMARY_LENGTHS:
        raise DocumentCapabilityError(f"Unknown summary style: {style!r} (short/medium/long)")
    if format not in ("paragraph", "bullets"):
        raise DocumentCapabilityError(f"Unknown summary format: {format!r} (paragraph/bullets)")
    if not (text or "").strip():
        raise DocumentCapabilityError("Nothing to summarise: the document text is empty.")
    _check_size(text)
    if len(text) > PROCESS_CHUNK_CHARS:
        chunk_summaries = [
            summarize(text[i:i + PROCESS_CHUNK_CHARS], "short", "paragraph")["summary"]
            for i in range(0, len(text), PROCESS_CHUNK_CHARS)
        ]
        combined = " ".join(chunk_summaries)
        result = summarize(combined, style, format)
        result["chunked"] = True
        result["source_chars"] = len(text)
        return result
    sentences = _sentences(text)
    freq: dict[str, int] = {}
    for word in _words(text):
        if word not in _STOPWORDS:
            freq[word] = freq.get(word, 0) + 1
    scored = []
    for index, sentence in enumerate(sentences):
        words = [w for w in _words(sentence) if w not in _STOPWORDS]
        if not words:
            continue
        score = sum(freq.get(w, 0) for w in words) / (len(words) ** 0.5)
        scored.append((score, index, sentence))
    count = min(_SUMMARY_LENGTHS[style], len(scored))
    chosen = sorted(sorted(scored, key=lambda item: (-item[0], item[1]))[:count], key=lambda item: item[1])
    picked = [sentence for _, _, sentence in chosen]
    summary = "\n".join(f"- {s}" for s in picked) if format == "bullets" else " ".join(picked)
    return {
        "summary": summary,
        "sentences": picked,
        "sentence_count": len(picked),
        "source_chars": len(text),
        "source_sentences": len(sentences),
        "sections": [s["title"] for s in split_sections(text)],
        "style": style,
        "format": format,
        "chunked": False,
    }


def extract_entities(text: str) -> dict:
    """Deterministic entity scan: dates, emails, money, percentages."""
    def unique(pattern: re.Pattern[str]) -> list[str]:
        seen: list[str] = []
        for match in pattern.findall(text or ""):
            value = match if isinstance(match, str) else match[0]
            if value not in seen:
                seen.append(value)
        return seen

    return {
        "dates": unique(_DATE_RE),
        "emails": unique(_EMAIL_RE),
        "money": unique(_MONEY_RE),
        "percentages": unique(_PERCENT_RE),
    }


def _field_value(field: dict, text: str) -> tuple[object, str | None]:
    """Extract one schema field; returns (value, evidence excerpt)."""
    name = field["name"]
    ftype = field["type"]
    label = name.replace("_", " ").lower()
    # Prefer lines that mention the field name, then fall back to the whole text.
    lines = (text or "").splitlines()
    anchored = "\n".join(line for line in lines if label in line.lower())
    haystacks = [anchored, text] if anchored.strip() else [text]
    if ftype == "text":
        for line in lines:
            if label in line.lower():
                for sep in (":", "=", "—", "-"):
                    if sep in line:
                        value = line.split(sep, 1)[1].strip()
                        if value:
                            return value, line.strip()
        return None, None
    patterns = {
        "email": _EMAIL_RE, "date": _DATE_RE, "money": _MONEY_RE,
        "percent": _PERCENT_RE, "number": _NUMBER_RE,
    }
    pattern = patterns[ftype]
    for haystack in haystacks:
        match = pattern.search(haystack)
        if match:
            raw = match.group(0)
            if ftype == "number":
                try:
                    value: object = float(raw.replace(",", ""))
                    if value == int(value):
                        value = int(value)
                except ValueError:
                    value = raw
                return value, raw
            if ftype == "percent":
                return raw, raw
            return raw, raw
    return None, None


def validate_schema(schema: dict) -> list[dict]:
    """Validate an extraction schema; returns the normalized field list."""
    if not isinstance(schema, dict) or not isinstance(schema.get("fields"), list):
        raise DocumentCapabilityError("Schema must be an object with a 'fields' list.")
    fields = schema["fields"]
    if not fields or len(fields) > MAX_FIELDS:
        raise DocumentCapabilityError(f"Schema must list 1–{MAX_FIELDS} fields.")
    normalized = []
    seen = set()
    for field in fields:
        if not isinstance(field, dict) or not isinstance(field.get("name"), str):
            raise DocumentCapabilityError("Each schema field needs a string 'name'.")
        name = field["name"].strip()
        if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_ ]{0,63}", name) or name in seen:
            raise DocumentCapabilityError(f"Invalid or duplicate field name: {name!r}.")
        ftype = field.get("type", "text")
        if ftype not in _FIELD_TYPES:
            raise DocumentCapabilityError(f"Unknown field type: {ftype!r} (text/number/date/email/money/percent).")
        seen.add(name)
        normalized.append({"name": name, "type": ftype})
    return normalized


def extract_structured(text: str, schema: dict) -> dict:
    """Schema-driven structured extraction; absent fields return null."""
    if not (text or "").strip():
        raise DocumentCapabilityError("Nothing to extract from: the document text is empty.")
    _check_size(text)
    fields = validate_schema(schema)
    values: dict[str, object] = {}
    evidence: dict[str, str | None] = {}
    for field in fields:
        value, excerpt = _field_value(field, text)
        values[field["name"]] = value
        evidence[field["name"]] = excerpt
    return {
        "fields": values,
        "evidence": evidence,
        "found": sum(1 for value in values.values() if value is not None),
        "total": len(values),
    }


def compare_documents(text_a: str, text_b: str, name_a: str = "A", name_b: str = "B") -> dict:
    """Diff two documents: similarity, common/unique sentences, section overlap."""
    if not (text_a or "").strip() or not (text_b or "").strip():
        raise DocumentCapabilityError("Both documents need text to compare.")
    _check_size(text_a)
    _check_size(text_b)
    sentences_a = _sentences(text_a)
    sentences_b = _sentences(text_b)
    set_a = {s.lower() for s in sentences_a}
    set_b = {s.lower() for s in sentences_b}
    by_lower_a = {s.lower(): s for s in sentences_a}
    by_lower_b = {s.lower(): s for s in sentences_b}
    common = [by_lower_a[s] for s in sorted(set_a & set_b)]
    only_a = [by_lower_a[s] for s in sorted(set_a - set_b)]
    only_b = [by_lower_b[s] for s in sorted(set_b - set_a)]
    sections_a = split_sections(text_a)
    sections_b = split_sections(text_b)
    section_overlap = []
    for section in sections_a:
        words_a = set(_words(section["text"]))
        best = {"title": None, "overlap": 0.0}
        for other in sections_b:
            words_b = set(_words(other["text"]))
            union = words_a | words_b
            jaccard = len(words_a & words_b) / len(union) if union else 0.0
            if jaccard > best["overlap"]:
                best = {"title": other["title"], "overlap": round(jaccard, 3)}
        section_overlap.append({"section": section["title"], "best_match": best["title"], "overlap": best["overlap"]})
    return {
        "similarity": round(SequenceMatcher(None, text_a, text_b).ratio(), 3),
        "common_sentences": common[:MAX_COMPARE_ITEMS],
        "only_in_a": only_a[:MAX_COMPARE_ITEMS],
        "only_in_b": only_b[:MAX_COMPARE_ITEMS],
        "common_count": len(common),
        "only_in_a_count": len(only_a),
        "only_in_b_count": len(only_b),
        "section_overlap": section_overlap,
        "names": {"a": name_a, "b": name_b},
    }


def build_report(title: str, documents: list[dict]) -> dict:
    """Assemble a structured report from document content (D-DOC-1).

    Each document contributes a sourced section (its summary + key facts);
    two or more documents also get a comparison table.
    """
    if not title or not title.strip():
        raise DocumentCapabilityError("A report needs a title.")
    if not documents or len(documents) > 20:
        raise DocumentCapabilityError("A report needs 1–20 documents.")
    sections = []
    for doc in documents:
        text = doc.get("text", "")
        if not text.strip():
            raise DocumentCapabilityError(f"Document {doc.get('name', '?')!r} has no text.")
        _check_size(text)
        summary = summarize(text, "medium", "paragraph")
        entities = extract_entities(text)
        sections.append({
            "name": doc.get("name", "Document"),
            "summary": summary["summary"],
            "key_facts": entities,
            "source_sections": summary["sections"],
        })
    combined = "\n\n".join(doc["text"] for doc in documents)
    executive = summarize(combined, "short", "paragraph")["summary"] if len(documents) > 1 else sections[0]["summary"]
    lines = [f"# {title.strip()}", "", "## Executive summary", "", executive, ""]
    comparison = None
    if len(documents) >= 2:
        comparison = compare_documents(documents[0]["text"], documents[1]["text"],
                                       documents[0].get("name", "A"), documents[1].get("name", "B"))
        lines += ["## Comparison", "",
                  f"- Similarity: {comparison['similarity']}",
                  f"- Shared sentences: {comparison['common_count']}",
                  f"- Only in {comparison['names']['a']}: {comparison['only_in_a_count']}",
                  f"- Only in {comparison['names']['b']}: {comparison['only_in_b_count']}", ""]
    for section in sections:
        lines += [f"## {section['name']}", "", section["summary"], ""]
        facts = section["key_facts"]
        if any(facts.values()):
            lines.append("### Key facts")
            lines.append("")
            for kind, values in facts.items():
                if values:
                    lines.append(f"- {kind}: {', '.join(values[:10])}")
            lines.append("")
        lines.append(f"Source sections: {', '.join(section['source_sections'])}")
        lines.append("")
    markdown = "\n".join(lines).strip() + "\n"
    return {"title": title.strip(), "markdown": markdown, "executive_summary": executive,
            "sections": sections, "comparison": comparison}


def _section_for_sentence(text: str, sentence: str) -> str | None:
    for section in split_sections(text):
        if sentence in section["text"]:
            return section["title"]
    return None


def synthesize_across_files(files: list[dict], question: str) -> dict:
    """Multi-file synthesis (SG-0320): keyword retrieval per file + citations.

    Deterministic and fixture-verifiable: a question is answered from the
    sentences that share content words with it, citing each contributing
    file (and section) — no model call.
    """
    if not question or not question.strip():
        raise DocumentCapabilityError("A synthesis needs a question.")
    if not files or len(files) > 10:
        raise DocumentCapabilityError("Synthesis needs 1–10 files.")
    query_words = {w for w in _words(question) if w not in _STOPWORDS}
    if not query_words:
        raise DocumentCapabilityError("The question has no content words to match against the files.")
    citations: list[dict] = []
    answer_parts: list[str] = []
    covered = 0
    for file in files:
        text = file.get("text", "")
        name = file.get("name", "Document")
        if not text.strip():
            continue
        scored = []
        for sentence in _sentences(text):
            overlap = len(query_words & set(_words(sentence)))
            if overlap:
                scored.append((overlap, sentence))
        scored.sort(key=lambda item: (-item[0], item[1]))
        top = [sentence for _, sentence in scored[:3]]
        if top:
            covered += 1
            answer_parts.extend(top)
            for sentence in top:
                citations.append({
                    "file": name,
                    "section": _section_for_sentence(text, sentence),
                    "excerpt": sentence,
                })
    if not citations:
        return {"answer": "No relevant content was found in the attached files for this question.",
                "citations": [], "files_covered": 0, "files_total": len(files)}
    return {"answer": " ".join(answer_parts), "citations": citations,
            "files_covered": covered, "files_total": len(files)}


def chunk_with_provenance(text: str, source_name: str, page: int | None = None) -> list[dict]:
    """Chunk text into ~2000-char pieces, each tagged with source/section/page."""
    chunks: list[dict] = []
    index = 0
    for section in split_sections(text):
        body = section["text"]
        for start in range(0, len(body), 2000):
            piece = body[start:start + 2000].strip()
            if piece:
                chunks.append({"text": piece, "source": source_name,
                               "section": section["title"], "page": page, "chunk_index": index})
                index += 1
    return chunks


def format_citation(source_name: str, page: int | None, section: str | None) -> str:
    """Render one provenance citation: `file · p.N · §Section` (D-DOC-2)."""
    parts = [source_name]
    if page is not None:
        parts.append(f"p.{page}")
    if section:
        parts.append(f"§{section}")
    return " · ".join(parts)
