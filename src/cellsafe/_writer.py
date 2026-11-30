"""Writer, DictWriter, dumps and the matching reader."""

from __future__ import annotations

import codecs
import csv
import io
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass

from . import _io
from ._policy import Policy, resolve_policy
from ._protect import analyse, unprotect
from ._report import Finding, cell_findings


@dataclass(frozen=True)
class Target:
    """File conventions for one kind of consumer."""

    name: str
    encoding: str
    delimiter: str
    lineterminator: str
    note: str


TARGETS: dict[str, Target] = {
    "excel": Target(
        "excel", "utf-8-sig", ",", "\r\n",
        "UTF-8 with BOM so Excel on Windows does not fall back to the ANSI code page",
    ),
    "sheets": Target(
        "sheets", "utf-8", ",", "\r\n",
        "plain UTF-8; Google Sheets import reads UTF-8",
    ),
    "libreoffice": Target(
        "libreoffice", "utf-8", ",", "\r\n",
        "plain UTF-8; LibreOffice shows an import dialog where the encoding is chosen",
    ),
    "plain": Target(
        "plain", "utf-8", ",", "\n",
        "UTF-8 without BOM and LF line endings for programs rather than spreadsheets",
    ),
}


def resolve_target(target: "str | Target") -> Target:
    if isinstance(target, Target):
        return target
    try:
        return TARGETS[target]
    except KeyError:
        raise ValueError(
            f"unknown target {target!r}; choose one of {', '.join(TARGETS)}"
        ) from None


def _codec(encoding: str) -> tuple[str, str, str]:
    """Return ``(canonical name, Python codec, BOM text)`` for an output encoding."""
    key = encoding.lower().replace("_", "-")
    if key in ("utf-16", "utf16", "utf-16-le", "utf-16le"):
        # Explicit little endian plus a hand-written mark: Python's "utf-16"
        # codec uses the byte order of the machine it runs on.
        return "utf-16", "utf-16-le", "﻿"
    if key in ("utf-8-sig", "utf8-sig"):
        return "utf-8-sig", "utf-8", "﻿"
    if key in ("utf-8", "utf8"):
        return "utf-8", "utf-8", ""
    return encoding, encoding, ""


class _EncodingStream:
    """Minimal text-to-bytes adapter.

    Unlike ``io.TextIOWrapper`` it never closes the caller's binary stream,
    not even when it is garbage collected.
    """

    def __init__(self, raw: object, codec: str) -> None:
        self._raw = raw
        self._encoder = codecs.getincrementalencoder(codec)("strict")

    def write(self, text: str) -> int:
        self._raw.write(self._encoder.encode(text))  # type: ignore[attr-defined]
        return len(text)

    def flush(self) -> None:
        flush = getattr(self._raw, "flush", None)
        if flush is not None:
            flush()


class Writer:
    """A ``csv.writer`` that neutralises formulas and applies a policy.

    *file* is a path, a binary stream or a text stream.  For a path or a
    binary stream cellsafe encodes the output itself (and writes the byte
    order mark the target calls for).  A text stream is used as it is: its
    encoding belongs to the caller and no byte order mark is written.

    Extra keyword arguments (``quoting``, ``quotechar``, ...) are passed to
    ``csv.writer``.  Findings for the cells written so far are in
    ``findings``; ``changed`` counts the cells whose text was altered.
    """

    def __init__(
        self,
        file: object,
        *,
        target: "str | Target" = "excel",
        policy: "str | Policy | None" = None,
        encoding: str | None = None,
        delimiter: str | None = None,
        lineterminator: str | None = None,
        sep_hint: bool = False,
        **fmtparams: object,
    ) -> None:
        self.target = resolve_target(target)
        self.policy = resolve_policy(policy)
        name, codec, bom = _codec(encoding or self.target.encoding)
        if delimiter is None:
            delimiter = "\t" if name == "utf-16" else self.target.delimiter
        self.delimiter = delimiter
        self.lineterminator = lineterminator or self.target.lineterminator
        self.findings: list[Finding] = []
        self.changed = 0
        self.rows = 0
        self._width: int | None = None
        self._owns_stream = False

        if _io.is_path(file):
            self._stream = open(file, "w", encoding=codec, newline="")  # type: ignore[arg-type]
            self._owns_stream = True
            self.encoding: str | None = name
        elif _io.is_binary_stream(file):
            self._stream = _EncodingStream(file, codec)  # type: ignore[assignment]
            self.encoding = name
        else:
            self._stream = file  # type: ignore[assignment]
            self.encoding = None
            bom = ""
        self._bom_written = bool(bom)
        if bom:
            self._stream.write(bom)
        if sep_hint:
            self._stream.write(f"sep={delimiter}{self.lineterminator}")
        # Without our own hint line the first row is the first line of the
        # file, and a first cell such as "sep=;" would be taken for a hint.
        self._guard_first_line = not sep_hint
        self._csv = csv.writer(
            self._stream,
            delimiter=delimiter,
            lineterminator=self.lineterminator,
            **fmtparams,  # type: ignore[arg-type]
        )
        # In QUOTE_MINIMAL mode some versions of the csv module only quote
        # the line-break characters that occur in the line terminator, so
        # with "\n" endings a cell containing "\r" can be written bare and
        # split the record on reading.  To be independent of that, rows with
        # a line break in a cell are written with every field quoted.
        self._csv_quoted = None
        if fmtparams.get("quoting", csv.QUOTE_MINIMAL) == csv.QUOTE_MINIMAL and "dialect" not in fmtparams:
            self._csv_quoted = csv.writer(
                self._stream,
                delimiter=delimiter,
                lineterminator=self.lineterminator,
                **{**fmtparams, "quoting": csv.QUOTE_ALL},  # type: ignore[arg-type]
            )

    # -- csv.writer interface ------------------------------------------------

    def writerow(self, row: Iterable[object]) -> object:
        self.rows += 1
        cells: list[object] = []
        for index, value in enumerate(row, start=1):
            outcome = analyse(value, self.policy)
            if outcome.risks:
                self.findings.extend(cell_findings(outcome, self.rows, index))
            if outcome.changed:
                self.changed += 1
                cells.append(outcome.output)
            elif isinstance(value, str) or value is None:
                cells.append(outcome.output)
            else:
                cells.append(value)  # keep the type for csv.QUOTE_NONNUMERIC
        if self._width is None:
            self._width = len(cells)
        elif len(cells) != self._width:
            self.findings.append(
                Finding(
                    kind="ragged-row",
                    message=f"row has {len(cells)} cells, the first row has {self._width}",
                    row=self.rows,
                )
            )
        writer = self._csv
        if self._csv_quoted is not None and any(
            isinstance(cell, str) and ("\r" in cell or "\n" in cell) for cell in cells
        ):
            writer = self._csv_quoted
        if (
            self.rows == 1
            and self._guard_first_line
            and cells
            and isinstance(cells[0], str)
            and (_io.looks_like_sep_directive(cells[0])
                 # Without a byte order mark of our own, a U+FEFF at the very
                 # start of the data would be read back as the file's BOM and
                 # dropped. Quoting keeps it inside the cell.
                 or (cells[0].startswith("﻿") and not self._bom_written))
        ):
            return self._write_guarded_first_row(cells, writer)
        return writer.writerow(cells)

    def _write_guarded_first_row(self, cells: list[object], writer: object) -> int:
        """Write the first row with its first cell quoted.

        A file whose first line starts with ``sep=`` is read as a separator
        directive by Excel and by :func:`reader`, which would drop the row.
        Quoting the cell makes the line start with the quote character; the
        cell value itself is not changed, so every reader that follows the
        CSV quoting rules gets the original text back.
        """
        first = str(cells[0])
        dialect = self._csv.dialect
        is_sep = _io.looks_like_sep_directive(first)
        if dialect.quoting == csv.QUOTE_NONE:
            what = "a 'sep=' line" if is_sep else "a byte order mark and dropped"
            raise csv.Error(
                f"the first cell {first!r} would be read as {what} and "
                "must be quoted, but quoting is QUOTE_NONE"
            )
        if is_sep and "sep-directive" not in self.policy.ignore:
            self.findings.append(
                Finding(
                    kind="sep-directive",
                    message="first cell of the file starts with 'sep=', which would be "
                    "read as a separator line",
                    row=1,
                    column=1,
                    value=first,
                    action="cell quoted so the line does not start with sep=",
                )
            )
        buffer = io.StringIO(newline="")
        csv.writer(buffer, dialect, quoting=csv.QUOTE_ALL).writerow([first])
        head = buffer.getvalue()[: -len(dialect.lineterminator)]
        if len(cells) == 1:
            line = head + dialect.lineterminator
            self._stream.write(line)
            return len(line)
        self._stream.write(head + dialect.delimiter)
        rest = writer.writerow(cells[1:])  # type: ignore[attr-defined]
        return len(head) + 1 + (rest if isinstance(rest, int) else 0)

    def writerows(self, rows: Iterable[Iterable[object]]) -> None:
        for row in rows:
            self.writerow(row)

    # -- resource handling ---------------------------------------------------

    def close(self) -> None:
        """Flush.  Closes the file only if cellsafe opened it from a path."""
        if self._owns_stream:
            self._stream.close()
        else:
            flush = getattr(self._stream, "flush", None)
            if flush is not None:
                flush()

    def __enter__(self) -> "Writer":
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()


def writer(file: object, **options: object) -> Writer:
    """Create a :class:`Writer`.  Mirrors ``csv.writer(file, **fmtparams)``.

    Keyword options: ``target`` (``"excel"``, ``"sheets"``, ``"libreoffice"``
    or ``"plain"``), ``policy``, ``encoding``, ``delimiter``,
    ``lineterminator``, ``sep_hint`` and any ``csv`` formatting parameter.
    """
    return Writer(file, **options)  # type: ignore[arg-type]


class DictWriter:
    """Counterpart of ``csv.DictWriter`` built on :class:`Writer`."""

    def __init__(
        self,
        file: object,
        fieldnames: Sequence[str],
        restval: object = "",
        extrasaction: str = "raise",
        **options: object,
    ) -> None:
        if extrasaction not in ("raise", "ignore"):
            raise ValueError(f"extrasaction ({extrasaction!r}) must be 'raise' or 'ignore'")
        self.fieldnames = list(fieldnames)
        self.restval = restval
        self.extrasaction = extrasaction
        self.writer = Writer(file, **options)  # type: ignore[arg-type]

    @property
    def findings(self) -> list[Finding]:
        return self.writer.findings

    def writeheader(self) -> object:
        return self.writer.writerow(self.fieldnames)

    def _row(self, rowdict: Mapping[str, object]) -> list[object]:
        if self.extrasaction == "raise":
            wrong = [k for k in rowdict if k not in self.fieldnames]
            if wrong:
                raise ValueError(
                    "dict contains fields not in fieldnames: "
                    + ", ".join(repr(k) for k in wrong)
                )
        return [rowdict.get(key, self.restval) for key in self.fieldnames]

    def writerow(self, rowdict: Mapping[str, object]) -> object:
        return self.writer.writerow(self._row(rowdict))

    def writerows(self, rowdicts: Iterable[Mapping[str, object]]) -> None:
        for rowdict in rowdicts:
            self.writerow(rowdict)

    def close(self) -> None:
        self.writer.close()

    def __enter__(self) -> "DictWriter":
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()


def dumps(rows: Iterable[Iterable[object]], **options: object) -> str:
    """Return the CSV text for *rows*.  A string carries no byte order mark."""
    buffer = io.StringIO(newline="")
    w = Writer(buffer, **options)  # type: ignore[arg-type]
    w.writerows(rows)
    return buffer.getvalue()


def dumpb(rows: Iterable[Iterable[object]], **options: object) -> bytes:
    """Return the encoded CSV file for *rows*, byte order mark included."""
    buffer = io.BytesIO()
    w = Writer(buffer, **options)  # type: ignore[arg-type]
    w.writerows(rows)
    w.close()
    return buffer.getvalue()


def _read_source(file: object, encoding: str | None, fallback_encoding: str) -> _io.Decoded:
    if _io.is_path(file):
        with open(file, "rb") as handle:  # type: ignore[arg-type]
            return _io.decode_bytes(handle.read(), fallback_encoding, encoding)
    if isinstance(file, (bytes, bytearray)):
        return _io.decode_bytes(bytes(file), fallback_encoding, encoding)
    if _io.is_binary_stream(file):
        return _io.decode_bytes(file.read(), fallback_encoding, encoding)  # type: ignore[attr-defined]
    read = getattr(file, "read", None)
    text = read() if read is not None else "".join(file)  # type: ignore[arg-type]
    if not isinstance(text, str):
        raise TypeError("reader() needs a path, bytes, a stream or an iterable of text lines")
    return _io.Decoded(text, None, False)


def reader(
    file: object,
    *,
    target: "str | Target" = "excel",
    policy: "str | Policy | None" = None,
    delimiter: str | None = None,
    encoding: str | None = None,
    fallback_encoding: str = _io.DEFAULT_FALLBACK,
    **fmtparams: object,
) -> Iterator[list[str]]:
    """Read a file written by :func:`writer` and undo the cell protection.

    Use the same *target* and *policy* as the writer.  *file* is a path,
    bytes, a binary or text stream, or an iterable of text lines; a ``str``
    is always a path.  The input is read into memory.  The encoding is taken
    from a byte order mark, else strict UTF-8, else *fallback_encoding*
    (or pass *encoding*).  A ``sep=`` first line is honoured and skipped;
    otherwise the delimiter is the target's (tab for UTF-16 input).
    """
    pol = resolve_policy(policy)
    tgt = resolve_target(target)
    decoded = _read_source(file, encoding, fallback_encoding)
    hinted, text = _io.split_sep_hint(decoded.text)
    if delimiter is None:
        if hinted is not None:
            delimiter = hinted
        elif decoded.encoding and decoded.encoding.lower().startswith("utf-16"):
            delimiter = "\t"
        else:
            delimiter = tgt.delimiter
    for row in csv.reader(io.StringIO(text, newline=""), delimiter=delimiter, **fmtparams):  # type: ignore[arg-type]
        yield [unprotect(cell, pol) if isinstance(cell, str) else cell for cell in row]
