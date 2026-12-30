"""odf.py — P21-OFFICE: write OpenDocument files with the stdlib.

Phase 20 taught Sangam to open ODT/ODS/ODP (the files LibreOffice and
many school/office setups save); this is the other half — Sangam
documents, sheets and slides save back in the same open format, so a
user is never locked into one app's file type. An ODF file is a zip
of XML: the mimetype member first and stored, then content/styles/
meta/settings and a manifest. No new dependency, nothing leaves the
machine. The writers live with their models (spreadsheet.export_ods,
document_export's ODT/ODP); this module only owns the package shape
and XML escaping they share.
"""
from __future__ import annotations

import io
import zipfile

MIMETYPES = {
    "odt": "application/vnd.oasis.opendocument.text",
    "ods": "application/vnd.oasis.opendocument.spreadsheet",
    "odp": "application/vnd.oasis.opendocument.presentation",
}

# Every namespace any Sangam ODF writer emits, declared once on the
# root element of each part (unused declarations are harmless).
NS = (
    'xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" '
    'xmlns:style="urn:oasis:names:tc:opendocument:xmlns:style:1.0" '
    'xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0" '
    'xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0" '
    'xmlns:draw="urn:oasis:names:tc:opendocument:xmlns:drawing:1.0" '
    'xmlns:presentation="urn:oasis:names:tc:opendocument:xmlns:'
    'presentation:1.0" '
    'xmlns:fo="urn:oasis:names:tc:opendocument:xmlns:'
    'xsl-fo-compatible:1.0" '
    'xmlns:xlink="http://www.w3.org/1999/xlink" '
    'xmlns:dc="http://purl.org/dc/elements/1.1/" '
    'xmlns:meta="urn:oasis:names:tc:opendocument:xmlns:meta:1.0" '
    'xmlns:number="urn:oasis:names:tc:opendocument:xmlns:'
    'datastyle:1.0" '
    'xmlns:svg="urn:oasis:names:tc:opendocument:xmlns:svg-compatible:1.0" '
    'xmlns:config="urn:oasis:names:tc:opendocument:xmlns:config:1.0" '
    'xmlns:chart="urn:oasis:names:tc:opendocument:xmlns:chart:1.0" '
    # The of: prefix in table:formula values must be declared or
    # LibreOffice reads every formula as Err:510 (proven live).
    'xmlns:of="urn:oasis:names:tc:opendocument:xmlns:of:1.2" '
    # Conditional-format ranges in ODS sheets (P24-OFFICE), the
    # shape LibreOffice writes alongside style:map.
    'xmlns:calcext="urn:org:documentfoundation:names:experimental:'
    'calc:xmlns:calcext:1.0"'
)


def esc(text: object) -> str:
    """XML text content, escaped. Control characters that XML forbids
    are dropped by callers via spreadsheet.xml_safe first."""
    return (str(text).replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;"))


def esc_attr(text: object) -> str:
    return esc(text).replace('"', "&quot;")


def meta_xml(title: str) -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f"<office:document-meta {NS} office:version=\"1.2\">"
        "<office:meta>"
        f"<dc:title>{esc(title)}</dc:title>"
        "<meta:generator>Sangam</meta:generator>"
        "</office:meta></office:document-meta>")


def package(kind: str, content_xml: str, styles_xml: str, title: str,  # noqa: PLR0913,PLR0917 — one ODF package's parts
            settings_xml: str | None = None,
            pictures: dict[str, tuple[bytes, str]] | None = None,
            objects: dict[str, dict[str, str]] | None = None) -> bytes:
    """Assemble one ODF file. ``pictures`` maps member name ->
    (bytes, media type) for embedded images (ODP); ``objects`` maps
    an embedded-object directory ("Object 1") to its XML parts
    (ODS chart subdocuments, P22-OFFICE)."""
    mimetype = MIMETYPES[kind]
    parts: dict[str, bytes] = {
        "content.xml": content_xml.encode("utf-8"),
        "styles.xml": styles_xml.encode("utf-8"),
        "meta.xml": meta_xml(title).encode("utf-8"),
    }
    if settings_xml:
        parts["settings.xml"] = settings_xml.encode("utf-8")
    entries = [
        f'<manifest:file-entry manifest:full-path="/" '
        f'manifest:media-type="{mimetype}"/>']
    for name in parts:
        entries.append(
            f'<manifest:file-entry manifest:full-path="{name}" '
            'manifest:media-type="text/xml"/>')
    for name, (_data, media) in (pictures or {}).items():
        entries.append(
            f'<manifest:file-entry manifest:full-path="{esc_attr(name)}" '
            f'manifest:media-type="{esc_attr(media)}"/>')
    for directory, subparts in (objects or {}).items():
        entries.append(
            f'<manifest:file-entry '
            f'manifest:full-path="{esc_attr(directory)}/" '
            'manifest:media-type="application/vnd.oasis.opendocument'
            '.chart"/>')
        for name in subparts:
            entries.append(
                f'<manifest:file-entry '
                f'manifest:full-path="{esc_attr(directory)}/'
                f'{esc_attr(name)}" manifest:media-type="text/xml"/>')
    manifest = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<manifest:manifest '
        'xmlns:manifest="urn:oasis:names:tc:opendocument:xmlns:'
        'manifest:1.0" manifest:version="1.2">'
        + "".join(entries) + "</manifest:manifest>")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        # ODF requires the mimetype member first and uncompressed, so
        # the file type is readable without unzipping the whole file.
        archive.writestr(zipfile.ZipInfo("mimetype"), mimetype,
                         compress_type=zipfile.ZIP_STORED)
        for name, data in parts.items():
            archive.writestr(name, data, zipfile.ZIP_DEFLATED)
        for name, (data, _media) in (pictures or {}).items():
            archive.writestr(name, data, zipfile.ZIP_DEFLATED)
        for directory, subparts in (objects or {}).items():
            for name, text in subparts.items():
                archive.writestr(f"{directory}/{name}",
                                 text.encode("utf-8"),
                                 zipfile.ZIP_DEFLATED)
        archive.writestr("META-INF/manifest.xml", manifest,
                         zipfile.ZIP_DEFLATED)
    return buf.getvalue()
