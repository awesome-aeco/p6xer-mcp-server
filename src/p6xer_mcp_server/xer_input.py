"""Check and clean an XER file's bytes before the parser sees them.

The parser opens files as UTF-8 and silently drops anything it cannot decode, crashes on a blank
line, and reports an empty project list for text that is not an XER file at all. This module
turns each of those into either a clean file or a plain-language error.
"""
from __future__ import annotations

import codecs
from dataclasses import dataclass, field


class XerFormatError(ValueError):
    """The file cannot be read as an XER file. The message says why and what to do."""


@dataclass
class Prepared:
    text: str
    warnings: list[str] = field(default_factory=list)
    changed: bool = False  # True when the parser must read `text` instead of the original file


def _decode(raw: bytes, warnings: list[str]) -> tuple[str, bool]:
    if raw.startswith(codecs.BOM_UTF8):
        return raw[len(codecs.BOM_UTF8):].decode("utf-8"), True
    if raw.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        warnings.append("The file is UTF-16; it was converted to UTF-8 before reading.")
        return raw.decode("utf-16"), True
    try:
        return raw.decode("utf-8"), False
    except UnicodeDecodeError:
        warnings.append(
            "The file is not valid UTF-8, so it was read as Windows-1252 (Western European). "
            "Names with accented characters are kept; if they look wrong, re-export the file as UTF-8."
        )
        return raw.decode("cp1252", errors="replace"), True


def prepare(raw: bytes, name: str = "file") -> Prepared:
    if not raw.strip():
        raise XerFormatError(f"{name} is empty. Export the schedule from P6 again (File > Export > Primavera PM - XER).")
    if raw.startswith(b"PK\x03\x04"):
        raise XerFormatError(f"{name} is a zip archive, not an XER file. Unzip it and pass the .xer file inside.")
    head = raw[:200].lstrip().lower()
    if head.startswith((b"<?xml", b"<")):
        raise XerFormatError(f"{name} is XML (for example a P6 XML or MSP export), not an XER file. Export as XER from P6.")
    if b"\x00" in raw[:4096] and not raw.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        raise XerFormatError(f"{name} is a binary file, not a text XER file.")

    warnings: list[str] = []
    text, changed = _decode(raw, warnings)

    lines = text.splitlines()
    kept = [ln for ln in lines if ln.strip()]
    if len(kept) != len(lines):
        warnings.append(f"{len(lines) - len(kept)} blank line(s) were skipped.")
        changed = True
    if not kept or not kept[0].lstrip("﻿").startswith("ERMHDR"):
        first = (kept[0] if kept else "")[:60]
        raise XerFormatError(
            f"{name} does not start with an ERMHDR header, so it is not a P6 XER file or it was edited. First line: {first!r}."
        )
    if not any(ln.startswith("%T\tPROJECT") for ln in kept):
        raise XerFormatError(f"{name} has no PROJECT table, so there is no schedule to read.")
    if kept[-1].strip() != "%E":
        warnings.append("The file has no %E end marker, so it may be cut short. Totals may be incomplete.")
    return Prepared("\n".join(kept) + "\n", warnings, changed)
