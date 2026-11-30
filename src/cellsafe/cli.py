"""Command line interface: ``cellsafe audit | fix | explain | kinds``."""

from __future__ import annotations

import argparse
import csv
import json
import os
import pathlib
import sys
import textwrap
from collections.abc import Sequence

from . import __version__, _io
from ._audit import audit
from ._kinds import KINDS
from ._policy import POLICIES, POLICY_SUMMARIES, Policy, resolve_policy
from ._protect import unprotect
from ._writer import TARGETS, Writer

EXIT_OK = 0
EXIT_RISKS = 1
EXIT_ERROR = 2


def _add_policy_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--target", choices=list(TARGETS), default="excel",
                        help="who will open the file (default: excel)")
    parser.add_argument("--policy", choices=list(POLICIES), default="default",
                        help="what to do about risky cells (default: default)")
    parser.add_argument("--digits", choices=["keep", "ascii"], default=None,
                        help="ascii: rewrite Arabic-Indic/Persian numbers with ASCII digits")
    parser.add_argument("--bidi", choices=["keep", "strip"], default=None,
                        help="strip: remove bidi control characters from cells")
    parser.add_argument("--ignore", action="append", default=[], metavar="KIND",
                        help="risk kind to leave alone; may be repeated")
    parser.add_argument("--delimiter", default=None, metavar="CHAR",
                        help="input delimiter (a character, or tab/comma/semicolon/pipe); "
                             "default: the sep= line, else the most frequent of , ; tab | "
                             "in the first record")
    parser.add_argument("--fallback-encoding", default=_io.DEFAULT_FALLBACK, metavar="ENC",
                        help="encoding to use when the input has no BOM and is not valid "
                             "UTF-8 (default: cp1252); encodings are never guessed")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="cellsafe",
        description="Write and check CSV files so that spreadsheet programs open "
                    "them without damaging or misusing the data.",
    )
    parser.add_argument("--version", action="version", version=f"cellsafe {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    p_audit = sub.add_parser("audit", help="report risky cells; exit status 1 if any")
    p_audit.add_argument("file")
    p_audit.add_argument("--format", choices=["text", "json"], default="text")
    p_audit.add_argument("--no-header", action="store_true",
                         help="do not treat the first row as column names")
    p_audit.add_argument("--protected", action="store_true",
                         help="the file was written by cellsafe with --policy; "
                              "do not report cells that are already protected")
    _add_policy_options(p_audit)

    p_fix = sub.add_parser("fix", help="write a protected copy; never edits in place")
    p_fix.add_argument("input")
    p_fix.add_argument("-o", "--output", required=True)
    p_fix.add_argument("--force", action="store_true",
                       help="overwrite the output file if it exists")
    p_fix.add_argument("--encoding", default=None, choices=["utf-8-sig", "utf-8", "utf-16"],
                       help="output encoding (default: what the target calls for); "
                            "utf-16 means UTF-16 LE with BOM and a tab delimiter")
    p_fix.add_argument("--out-delimiter", default=None, metavar="CHAR",
                       help="output delimiter (default: comma, or tab for utf-16)")
    p_fix.add_argument("--sep-hint", action="store_true",
                       help="start the output with a sep= line")
    p_fix.add_argument("--from-policy", choices=list(POLICIES), default=None,
                       help="the input was written by cellsafe with this policy; "
                            "undo it first so cells are not protected twice")
    _add_policy_options(p_fix)

    p_explain = sub.add_parser("explain", help="explain one risk kind")
    p_explain.add_argument("kind")

    sub.add_parser("kinds", help="list risk kinds and policies")
    return parser


def _policy_from(args: argparse.Namespace) -> Policy:
    overrides: dict[str, object] = {}
    if args.digits:
        overrides["digits"] = args.digits
    if args.bidi:
        overrides["bidi"] = args.bidi
    if args.ignore:
        overrides["ignore"] = frozenset(args.ignore)
    if overrides:
        overrides["name"] = args.policy
    return resolve_policy(args.policy, **overrides)


def _cmd_audit(args: argparse.Namespace) -> int:
    report = audit(
        pathlib.Path(args.file),
        target=args.target,
        policy=_policy_from(args),
        delimiter=_io.parse_delimiter(args.delimiter) if args.delimiter else None,
        fallback_encoding=args.fallback_encoding,
        header=not args.no_header,
        protected=args.protected,
    )
    if args.format == "json":
        print(json.dumps(report.to_dict(), ensure_ascii=False, indent=2))
    else:
        print(report.format_text())
    return EXIT_OK if report.ok else EXIT_RISKS


def _same_file(a: str, b: str) -> bool:
    try:
        return os.path.samefile(a, b)
    except OSError:
        return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def _cmd_fix(args: argparse.Namespace) -> int:
    if _same_file(args.input, args.output):
        raise ValueError("input and output are the same file; cellsafe never edits in place")
    policy = _policy_from(args)
    with open(args.input, "rb") as handle:
        decoded = _io.decode_bytes(handle.read(), args.fallback_encoding)
    hinted, text = _io.split_sep_hint(decoded.text)
    if args.delimiter:
        delimiter = _io.parse_delimiter(args.delimiter)
    elif hinted is not None:
        delimiter = hinted
    else:
        delimiter = _io.sniff_delimiter(text)
    rows = _io.parse_rows(text, delimiter)
    if args.from_policy:
        rows = [[unprotect(cell, args.from_policy) for cell in row] for row in rows]

    try:
        out = open(args.output, "wb" if args.force else "xb")
    except FileExistsError:
        raise ValueError(
            f"{args.output} already exists; choose another name or pass --force"
        ) from None
    with out:
        w = Writer(
            out,
            target=args.target,
            policy=policy,
            encoding=args.encoding,
            delimiter=_io.parse_delimiter(args.out_delimiter) if args.out_delimiter else None,
            sep_hint=args.sep_hint,
        )
        w.writerows(rows)
        w.close()
    unprotected = sum(1 for f in w.findings if f.column is not None and f.fix is None)
    print(
        f"wrote {args.output}: {w.rows} rows, {w.changed} cell(s) changed, "
        f"encoding {w.encoding}, delimiter {w.delimiter!r}"
    )
    if decoded.fallback_used:
        print(f"note: input was not UTF-8 and was decoded as {decoded.encoding}")
    if unprotected:
        print(
            f"note: {unprotected} finding(s) were reported only and left as they are "
            f"under policy {policy.name!r}; run 'cellsafe audit' on the input for details"
        )
    return EXIT_OK


def _wrap(text: str, indent: str = "") -> str:
    return textwrap.fill(text, width=78, initial_indent=indent, subsequent_indent=indent)


def _cmd_explain(args: argparse.Namespace) -> int:
    kind = KINDS.get(args.kind)
    if kind is None:
        raise ValueError(
            f"unknown kind {args.kind!r}; run 'cellsafe kinds' for the list"
        )
    print(f"{kind.name} ({kind.scope}-level)")
    print(_wrap(kind.summary))
    print()
    print(_wrap(kind.explanation))
    return EXIT_OK


def _cmd_kinds(args: argparse.Namespace) -> int:
    print("Risk kinds:")
    for kind in KINDS.values():
        print(f"  {kind.name:<19} {kind.scope:<5} {kind.summary}")
    print()
    print("Policies:")
    for name in POLICIES:
        print(f"  {name:<11} {POLICY_SUMMARIES[name]}")
    return EXIT_OK


_COMMANDS = {
    "audit": _cmd_audit,
    "fix": _cmd_fix,
    "explain": _cmd_explain,
    "kinds": _cmd_kinds,
}


def main(argv: Sequence[str] | None = None) -> int:
    """Run the CLI and return the exit status (0 ok, 1 risks found, 2 error)."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            try:
                # UTF-8 so that redirected output (`audit --format json >
                # out.json`) is valid UTF-8 JSON on Windows too.
                reconfigure(encoding="utf-8", errors="backslashreplace")
            except (ValueError, OSError):
                pass
    args = build_parser().parse_args(argv)
    try:
        return _COMMANDS[args.command](args)
    except (OSError, ValueError, LookupError, csv.Error) as exc:
        print(f"cellsafe: error: {exc}", file=sys.stderr)
        return EXIT_ERROR


if __name__ == "__main__":
    sys.exit(main())
