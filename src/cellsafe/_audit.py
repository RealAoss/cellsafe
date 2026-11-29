"""Audit a CSV file or CSV text."""

from __future__ import annotations

import os

from . import _io
from ._policy import Policy, resolve_policy
from ._protect import analyse, unprotect
from ._report import Finding, Report, cell_findings
from ._writer import Target, resolve_target


def _load(source: object, fallback_encoding: str) -> tuple[_io.Decoded, str]:
    if isinstance(source, (bytes, bytearray)):
        return _io.decode_bytes(bytes(source), fallback_encoding), "<bytes>"
    if isinstance(source, str) and ("\n" in source or "\r" in source):
        return _io.Decoded(source, None, False), "<text>"
    if _io.is_path(source):
        with open(source, "rb") as handle:  # type: ignore[arg-type]
            return _io.decode_bytes(handle.read(), fallback_encoding), os.fspath(source)  # type: ignore[arg-type]
    read = getattr(source, "read", None)
    if read is None:
        raise TypeError("audit() needs a path, CSV text, bytes or a readable stream")
    data = read()
    name = str(getattr(source, "name", "<stream>"))
    if isinstance(data, (bytes, bytearray)):
        return _io.decode_bytes(bytes(data), fallback_encoding), name
    return _io.Decoded(data, None, False), name


def audit(
    source: object,
    *,
    target: "str | Target" = "excel",
    policy: "str | Policy | None" = None,
    delimiter: str | None = None,
    fallback_encoding: str = _io.DEFAULT_FALLBACK,
    header: bool = True,
    protected: bool = False,
) -> Report:
    """Check a CSV file and report what a spreadsheet would damage or misuse.

    *source* is a path (``os.PathLike``, or a ``str`` without line breaks),
    CSV text (a ``str`` containing at least one line break), ``bytes``, or a
    readable stream.  Nothing is modified.

    Each finding carries the row and column, the kind, the value, and the
    cell text *policy* would write instead (``fix``), if any.

    delimiter
        Taken from a ``sep=`` first line if present, else from this
        argument, else chosen among ``, ; tab |`` by counting them in the
        first record.
    fallback_encoding
        Used only when the input has no byte order mark and is not valid
        UTF-8.  cellsafe does not guess encodings.
    header
        Treat the first row as column names and check them.
    protected
        The file was written by cellsafe with *policy*: cells that already
        are in protected form are not reported again.
    """
    pol = resolve_policy(policy)
    tgt = resolve_target(target)
    decoded, name = _load(source, fallback_encoding)
    hinted, text = _io.split_sep_hint(decoded.text)
    if hinted is not None:
        delimiter = hinted
    elif delimiter is None:
        delimiter = _io.sniff_delimiter(text)
    rows = _io.parse_rows(text, delimiter)
    terminators = _io.record_terminators(text)

    report = Report(
        source=name,
        rows=len(rows),
        columns=len(rows[0]) if rows else 0,
        encoding=decoded.encoding,
        bom=decoded.bom,
        delimiter=delimiter,
        sep_hint=hinted is not None,
        line_endings=tuple(sorted(terminators)),
        target=tgt.name,
        policy=pol.name,
    )
    out = report.findings

    # -- file level ----------------------------------------------------------
    if decoded.fallback_used:
        out.append(
            Finding(
                "encoding-fallback",
                f"not valid UTF-8 and no byte order mark; decoded as {decoded.encoding}",
            )
        )
    if (
        tgt.name == "excel"
        and decoded.encoding == "utf-8"
        and not decoded.bom
        and not text.isascii()
    ):
        out.append(
            Finding(
                "missing-bom",
                "non-ASCII text in UTF-8 without a byte order mark; Excel on "
                "Windows reads it in the ANSI code page",
            )
        )
    if len(terminators) > 1:
        detail = ", ".join(f"{n} {kind}" for kind, n in sorted(terminators.items()))
        out.append(Finding("mixed-line-endings", f"records end in different ways: {detail}"))
    if (
        hinted is None
        and "sep-directive" not in pol.ignore
        and _io.looks_like_sep_directive(text)
    ):
        out.append(
            Finding(
                "sep-directive",
                "the first line starts with 'sep=' but is read here as data; a "
                "spreadsheet may take it for a separator line and drop it",
                1,
                1,
                rows[0][0] if rows and rows[0] else None,
            )
        )

    # -- header --------------------------------------------------------------
    if header and rows:
        seen: dict[str, int] = {}
        for index, cell in enumerate(rows[0], start=1):
            label = cell.strip(" ")
            if not label:
                out.append(Finding("empty-header", "header cell is empty", 1, index, cell))
            elif label in seen:
                out.append(
                    Finding(
                        "duplicate-header",
                        f"header {label!r} is also used in column {seen[label]}",
                        1,
                        index,
                        cell,
                    )
                )
            else:
                seen[label] = index

    # -- rows and cells ------------------------------------------------------
    width = len(rows[0]) if rows else 0
    for row_number, row in enumerate(rows, start=1):
        if row and len(row) != width:
            out.append(
                Finding(
                    "ragged-row",
                    f"row has {len(row)} cells, the first row has {width}",
                    row_number,
                )
            )
        for column, cell in enumerate(row, start=1):
            if protected:
                outcome = analyse(unprotect(cell, pol), pol)
                if outcome.output == cell:
                    out.extend(cell_findings(outcome, row_number, column, handled=False))
                    continue
            outcome = analyse(cell, pol)
            if outcome.risks:
                out.extend(cell_findings(outcome, row_number, column))
    return report
