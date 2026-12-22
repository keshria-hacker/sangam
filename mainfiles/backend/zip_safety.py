"""zip_safety.py — actual-inflation bounds for zip-based files.

FIX13-SEC: every zip bomb guard in the codebase trusted the
central directory's declared ``file_size``. That field is
attacker-controlled: a 195 KB archive declaring 10 uncompressed
bytes inflated 200 MB in memory (394 MB RSS, 6 s) inside
``ZipFile.read`` before the CRC check finally refused it. The
declared-size checks stay as a cheap first gate; these helpers
bound the *actual* inflation:

* ``read_member_capped`` streams one member and refuses past the
  cap instead of buffering the whole inflated member first.
* ``validate_actual_uncompressed`` stream-inflates every member
  (discarding output, bounded memory) so a library parser that
  reads members itself (python-docx, openpyxl) only ever sees an
  archive whose real expansion fits the budget. Legit files pay
  a second inflate of at most the cap; hostile ones abort at the
  cap instead of at gigabytes.
"""
from __future__ import annotations

import zipfile

_CHUNK = 256 * 1024


class ZipSafetyError(ValueError):
    """Archive expands past its budget or is not honestly readable."""


def read_member_capped(archive: zipfile.ZipFile, name, cap: int) -> bytes:
    """One member's bytes, refusing actual inflation past ``cap``."""
    try:
        with archive.open(name) as handle:
            chunks: list[bytes] = []
            total = 0
            while True:
                chunk = handle.read(_CHUNK)
                if not chunk:
                    break
                total += len(chunk)
                if total > cap:
                    raise ZipSafetyError(
                        f"archive member expands past {cap} bytes")
                chunks.append(chunk)
            return b"".join(chunks)
    except ZipSafetyError:
        raise
    except (zipfile.BadZipFile, RuntimeError, OSError) as exc:
        raise ZipSafetyError(f"archive member is unreadable: {exc}") from exc


def validate_actual_uncompressed(archive: zipfile.ZipFile, cap: int,
                                 max_members: int | None = None) -> int:
    """Stream-inflate every member, counting actual bytes.

    Returns the actual total; raises ZipSafetyError past ``cap``
    (or on a member whose real content does not match its declared
    size/CRC — the lying-header case). Memory stays bounded by
    one chunk regardless of expansion ratio.
    """
    infos = archive.infolist()
    if max_members is not None and len(infos) > max_members:
        raise ZipSafetyError(
            f"archive has {len(infos)} members (limit {max_members})")
    total = 0
    for info in infos:
        if info.is_dir():
            continue
        try:
            with archive.open(info) as handle:
                while True:
                    chunk = handle.read(_CHUNK)
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > cap:
                        raise ZipSafetyError(
                            f"archive expands past {cap} bytes")
        except ZipSafetyError:
            raise
        except (zipfile.BadZipFile, RuntimeError, OSError) as exc:
            raise ZipSafetyError(
                f"archive member {info.filename!r} is unreadable: {exc}"
            ) from exc
    return total
