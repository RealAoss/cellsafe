"""Findings and reports."""

from __future__ import annotations

from dataclasses import dataclass, field

from ._protect import REPORTED_ONLY, Outcome


def column_letters(column: int) -> str:
    """1 -> A, 26 -> Z, 27 -> AA, as spreadsheets label columns."""
    letters = ""
    while column > 0:
        column, rem = divmod(column - 1, 26)
        letters = chr(ord("A") + rem) + letters
    return letters


@dataclass(frozen=True)
class Finding:
    """One finding.

    ``row`` and ``column`` are 1-based and count the way the opened sheet
    does (a ``sep=`` line is not a row).  File-level findings have
    ``column=None`` and, when they do not belong to a row, ``row=None``.
    ``fix`` is the cell text the policy writes instead, or ``None`` when the
    policy leaves the cell as it is.
    """

    kind: str
    message: str
    row: int | None = None
    column: int | None = None
    value: str | None = None
    action: str = REPORTED_ONLY
    fix: str | None = None

    @property
    def cell(self) -> str | None:
        """Spreadsheet-style reference such as ``B3``; ``None`` for file-level findings."""
        if self.row is None or self.column is None:
            return None
        return f"{column_letters(self.column)}{self.row}"

    def to_dict(self) -> dict[str, object]:
        return {
            "kind": self.kind,
            "row": self.row,
            "column": self.column,
            "cell": self.cell,
            "value": self.value,
            "message": self.message,
            "action": self.action,
            "fix": self.fix,
        }


def cell_findings(outcome: Outcome, row: int, column: int, *, handled: bool = True) -> list[Finding]:
    """Findings for one analysed cell.

    With ``handled=False`` risks the policy already took care of are left out
    (used when auditing a file known to be cellsafe output).
    """
    out = []
    for risk in outcome.risks:
        action = outcome.action_for(risk.kind)
        if not handled and action != REPORTED_ONLY:
            continue
        out.append(
            Finding(
                kind=risk.kind,
                message=risk.message,
                row=row,
                column=column,
                value=outcome.original,
                action=action,
                fix=outcome.output if outcome.changed else None,
            )
        )
    return out


def _show(value: str | None, limit: int = 40) -> str:
    if value is None:
        return ""
    text = repr(value)
    if len(text) > limit:
        text = text[: limit - 3] + "..."
    return text


@dataclass
class Report:
    """Result of :func:`cellsafe.audit`."""

    findings: list[Finding] = field(default_factory=list)
    source: str = "<text>"
    rows: int = 0
    columns: int = 0
    encoding: str | None = None
    bom: bool = False
    delimiter: str = ","
    sep_hint: bool = False
    line_endings: tuple[str, ...] = ()
    target: str = "excel"
    policy: str = "default"

    @property
    def ok(self) -> bool:
        """True when nothing was found."""
        return not self.findings

    def counts(self) -> dict[str, int]:
        """Number of findings per kind, in order of first appearance."""
        result: dict[str, int] = {}
        for finding in self.findings:
            result[finding.kind] = result.get(finding.kind, 0) + 1
        return result

    def to_dict(self) -> dict[str, object]:
        return {
            "source": self.source,
            "ok": self.ok,
            "rows": self.rows,
            "columns": self.columns,
            "encoding": self.encoding,
            "bom": self.bom,
            "delimiter": self.delimiter,
            "sep_hint": self.sep_hint,
            "line_endings": list(self.line_endings),
            "target": self.target,
            "policy": self.policy,
            "counts": self.counts(),
            "findings": [f.to_dict() for f in self.findings],
        }

    def format_text(self) -> str:
        """Human-readable report, one line per finding."""
        encoding = self.encoding or "text input"
        if self.encoding:
            encoding += " with BOM" if self.bom else ", no BOM"
        lines = [
            f"{self.source}: {self.rows} rows, {self.columns} columns, {encoding}, "
            f"delimiter {self.delimiter!r}, line endings {'/'.join(self.line_endings) or 'none'}"
        ]
        for f in self.findings:
            where = f.cell or (f"row {f.row}" if f.row is not None else "file")
            line = f"  {where:<8} {f.kind:<19} {f.message}"
            if f.value is not None:
                line += f"; value {_show(f.value)}"
            if f.fix is not None:
                line += f" -> {_show(f.fix)} ({f.action})"
            elif f.column is not None:
                line += f" ({f.action})"
            lines.append(line)
        if self.findings:
            summary = ", ".join(f"{kind}: {n}" for kind, n in self.counts().items())
            lines.append(f"{len(self.findings)} finding(s) under policy {self.policy!r}: {summary}")
        else:
            lines.append(f"no findings under policy {self.policy!r}")
        return "\n".join(lines)
