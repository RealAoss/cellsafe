"""Decoding input and small CSV text helpers."""

from __future__ import annotations

import codecs
import csv
import io
import os
import re
from dataclasses import dataclass

DEFAULT_FALLBACK = "cp1252"

# Longest first: the UTF-32 LE mark starts with the UTF-16 LE mark.
_BOMS = (
    (codecs.BOM_UTF32_LE, "utf-32-le"),
    (codecs.BOM_UTF32_BE, "utf-32-be"),
    (codecs.BOM_UTF8, "utf-8"),
    (codecs.BOM_UTF16_LE, "utf-16-le"),
    (codecs.BOM_UTF16_BE, "utf-16-be"),
)


class EncodingError(ValueError):
    """The input could not be decoded with the detected or fallback encoding."""


@dataclass(frozen=True)
class Decoded:
    text: str
    encoding: str | None  # None when the input was already text
    bom: bool
    fallback_used: bool = False


def decode_bytes(data: bytes, fallback: str = DEFAULT_FALLBACK, encoding: str | None = None) -> Decoded:
    """Decode *data* without guessing.

    Order: an explicit *encoding* if given; otherwise a byte order mark
    (UTF-8, UTF-16, UTF-32); otherwise strict UTF-8; otherwise *fallback*.
    """
    if encoding is not None:
        try:
            text = data.decode(encoding)
        except (UnicodeDecodeError, LookupError) as exc:
            raise EncodingError(f"cannot decode input as {encoding}: {exc}") from None
        bom = text.startswith("﻿")
        return Decoded(text[1:] if bom else text, encoding, bom)
    for mark, name in _BOMS:
        if data.startswith(mark):
            try:
                return Decoded(data[len(mark):].decode(name), name, True)
            except UnicodeDecodeError as exc:
                raise EncodingError(f"file has a {name} byte order mark but is not valid {name}: {exc}") from None
    try:
        return Decoded(data.decode("utf-8"), "utf-8", False)
    except UnicodeDecodeError:
        pass
    try:
        return Decoded(data.decode(fallback), fallback, False, fallback_used=True)
    except (UnicodeDecodeError, LookupError) as exc:
        raise EncodingError(
            f"input has no byte order mark, is not valid UTF-8 and cannot be "
            f"decoded with the fallback encoding {fallback!r}: {exc}"
        ) from None


def is_binary_stream(obj: object) -> bool:
    if isinstance(obj, (io.RawIOBase, io.BufferedIOBase)):
        return True
    if isinstance(obj, io.TextIOBase):
        return False
    return "b" in str(getattr(obj, "mode", ""))


def is_path(obj: object) -> bool:
    return isinstance(obj, (str, os.PathLike))


_SEP_HINT = re.compile(r"sep=([^\r\n])(\r\n|\r|\n|$)")


def split_sep_hint(text: str) -> tuple[str | None, str]:
    """Split off a leading ``sep=X`` line.  Returns ``(delimiter, rest)``."""
    m = _SEP_HINT.match(text)
    if m is None:
        return None, text
    return m.group(1), text[m.end():]


# Broader than _SEP_HINT on purpose: any first line that begins with "sep="
# in any letter case, after spaces or tabs, may be taken for a separator
# directive by a spreadsheet, so the writer quotes such a first cell.
_SEP_DIRECTIVE = re.compile(r"[ \t]*sep=", re.IGNORECASE)


def looks_like_sep_directive(text: str) -> bool:
    """True if *text*, at the start of a file, could be read as a ``sep=`` line."""
    return _SEP_DIRECTIVE.match(text) is not None


_CANDIDATES = (",", ";", "\t", "|")


def sniff_delimiter(text: str, quotechar: str = '"') -> str:
    """Pick the separator among ``, ; tab |`` from the first record.

    Deliberately simple: the candidate that occurs most often outside quotes
    in the first non-empty record wins; ties and zero counts fall back to the
    comma.  Pass the delimiter explicitly when this is not good enough.
    """
    counts = dict.fromkeys(_CANDIDATES, 0)
    in_quotes = False
    seen_content = False
    for ch in text:
        if ch == quotechar:
            in_quotes = not in_quotes
            seen_content = True
        elif not in_quotes and ch in "\r\n":
            if seen_content:
                break
        else:
            seen_content = True
            if not in_quotes and ch in counts:
                counts[ch] += 1
    best = max(_CANDIDATES, key=lambda c: counts[c])  # first wins on ties
    return best if counts[best] else ","


_TERMINATOR = re.compile(r'"|\r\n|\r|\n')
_TERMINATOR_NAMES = {"\r\n": "CRLF", "\n": "LF", "\r": "CR"}


def record_terminators(text: str) -> dict[str, int]:
    """Count record terminators, ignoring line breaks inside quoted cells."""
    counts: dict[str, int] = {}
    in_quotes = False
    for m in _TERMINATOR.finditer(text):
        token = m.group()
        if token == '"':
            in_quotes = not in_quotes
        elif not in_quotes:
            name = _TERMINATOR_NAMES[token]
            counts[name] = counts.get(name, 0) + 1
    return counts


def parse_rows(text: str, delimiter: str, **fmtparams: object) -> list[list[str]]:
    return list(csv.reader(io.StringIO(text, newline=""), delimiter=delimiter, **fmtparams))


def parse_delimiter(spec: str) -> str:
    """Accept a single character or one of the names tab, comma, semicolon, pipe."""
    names = {"tab": "\t", "\\t": "\t", "comma": ",", "semicolon": ";", "pipe": "|", "space": " "}
    value = names.get(spec.lower(), spec)
    if len(value) != 1:
        raise ValueError(
            f"delimiter must be one character or one of {', '.join(n for n in names if n != chr(92) + 't')}; got {spec!r}"
        )
    return value
