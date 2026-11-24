"""Detection of risky cell values.  Pure functions, no policy decisions."""

from __future__ import annotations

import datetime
import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Risk:
    """One reason a cell may be damaged or misused by a spreadsheet."""

    kind: str
    message: str


# --------------------------------------------------------------------------
# Formula triggers
# --------------------------------------------------------------------------

_TRIGGERS = "=+-@"
_FULLWIDTH_TRIGGERS = {
    "＝": "=",  # FULLWIDTH EQUALS SIGN
    "＋": "+",  # FULLWIDTH PLUS SIGN
    "－": "-",  # FULLWIDTH HYPHEN-MINUS
    "＠": "@",  # FULLWIDTH COMMERCIAL AT
}
_LEADING_QUOTES = "'\""

_PLAIN_NUMBER = re.compile(
    r"[+-]?(?:[0-9]+(?:[.,][0-9]+)*|[.,][0-9]+)(?:[eE][+-]?[0-9]+)?%?"
)


def formula_reason(text: str) -> str | None:
    """Return why *text* would be treated as a formula, or ``None``.

    The leading run of whitespace and quote characters is skipped.  A tab or
    carriage return anywhere in that run is itself a trigger (OWASP lists
    both), otherwise the first other character decides.
    """
    skipped = False
    for ch in text:
        if ch == "\t":
            return "starts with a tab character"
        if ch == "\r":
            return "starts with a carriage return"
        if ch.isspace() or ch in _LEADING_QUOTES:
            skipped = True
            continue
        if ch in _TRIGGERS:
            if skipped:
                return f"starts with {ch!r} after leading whitespace or quote characters"
            return f"starts with {ch!r}"
        if ch in _FULLWIDTH_TRIGGERS:
            return (
                f"starts with full-width {_FULLWIDTH_TRIGGERS[ch]!r} "
                f"(U+{ord(ch):04X})"
            )
        return None
    return None


def is_plain_number(text: str) -> bool:
    """True for an optionally signed number and nothing else.

    Accepted: ASCII digits with '.' or ',' as decimal or grouping separators,
    an optional exponent and an optional trailing percent sign.  No spaces,
    letters (other than the exponent's e), references or operators.
    """
    return _PLAIN_NUMBER.fullmatch(text) is not None


# --------------------------------------------------------------------------
# Data-damage patterns
# --------------------------------------------------------------------------

_DECIMAL = re.compile(r"([+-]?)([0-9]*)(?:\.([0-9]*))?")
_EXPONENT_ID = re.compile(r"[0-9]+[eE][0-9]+")
_NUMERIC_DATE = re.compile(r"([0-9]{1,4})([-/])([0-9]{1,4})(?:\2([0-9]{1,4}))?")
_MONTH = (
    "jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|"
    "aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?"
)
_MONTH_THEN_NUMBER = re.compile(
    rf"(?:{_MONTH})[-/ .]?[0-9]{{1,4}}(?:(?:, ?| )[0-9]{{2,4}})?", re.IGNORECASE
)
_NUMBER_THEN_MONTH = re.compile(
    rf"[0-9]{{1,4}}[-/ .]?(?:{_MONTH})(?:[-/ .,]{{1,2}}[0-9]{{1,4}})?", re.IGNORECASE
)


def _is_month(n: int) -> bool:
    return 1 <= n <= 12


def _valid_date(year: int, month: int, day: int) -> bool:
    try:
        datetime.date(year, month, day)
    except ValueError:
        return False
    return True


def _numeric_date_risk(core: str) -> Risk | None:
    m = _NUMERIC_DATE.fullmatch(core)
    if m is None:
        return None
    a, b, c = m.group(1), m.group(3), m.group(4)
    ia, ib = int(a), int(b)
    if c is None:
        if (_is_month(ia) and ib >= 1) or (_is_month(ib) and ia >= 1):
            return Risk("date-like", f"{core!r} is read as a date, not kept as text")
        return None
    ic = int(c)
    if len(a) == 4 and _valid_date(ia, ib, ic):
        return None  # complete year-first date; conversion is normally wanted
    if len(c) == 4 and 1 <= ia <= 31 and 1 <= ib <= 31 and (_is_month(ia) or _is_month(ib)):
        if _is_month(ia) and _is_month(ib) and ia != ib:
            return Risk(
                "locale-date",
                f"{core!r} is day/month or month/day depending on the reader's locale",
            )
        if _is_month(ia) and _is_month(ib):
            return None  # e.g. 05/05/2024: same date either way
        return Risk(
            "locale-date",
            f"{core!r} becomes a date in some locales and stays text in others",
        )
    if _is_month(ia) or _is_month(ib) or _is_month(ic):
        return Risk("date-like", f"{core!r} is read as a date, not kept as text")
    return None


def data_risks(text: str) -> list[Risk]:
    """Risks of silent data damage for a text cell (formula risk excluded)."""
    found: list[Risk] = []
    core = text.strip(" ")

    m = _DECIMAL.fullmatch(core)
    if m and (m.group(2) or m.group(3)):
        sign, int_part, frac_part = m.group(1), m.group(2) or "", m.group(3) or ""
        significant = (int_part + frac_part).strip("0")
        if len(significant) > 15:
            found.append(
                Risk(
                    "precision-loss",
                    f"{len(significant)} significant digits; only 15 survive as a number",
                )
            )
        elif len(int_part.lstrip("0")) >= 12:
            found.append(
                Risk(
                    "scientific-display",
                    f"{len(int_part.lstrip('0'))}-digit integer is shown in scientific notation",
                )
            )
        if len(int_part) > 1 and int_part[0] == "0":
            found.append(Risk("leading-zero", "leading zeros are dropped"))
        if sign == "+":
            found.append(Risk("plus-sign", "the leading '+' is dropped"))
    elif _EXPONENT_ID.fullmatch(core):
        found.append(Risk("exponent", f"{core!r} is read as a number in E notation"))
    elif core.upper() in ("TRUE", "FALSE"):
        found.append(Risk("boolean", f"{core!r} becomes a boolean value"))
    else:
        date = _numeric_date_risk(core)
        if date is not None:
            found.append(date)
        elif _MONTH_THEN_NUMBER.fullmatch(core) or _NUMBER_THEN_MONTH.fullmatch(core):
            found.append(Risk("date-like", f"{core!r} is read as a date, not kept as text"))

    if text.startswith("'"):
        found.append(
            Risk("leading-apostrophe", "a leading apostrophe is a text marker in spreadsheets")
        )
    return found


# --------------------------------------------------------------------------
# Right-to-left helpers
# --------------------------------------------------------------------------

BIDI_CONTROLS = frozenset(
    "؜"  # ARABIC LETTER MARK
    "‎‏"  # LRM, RLM
    "‪‫‬‭‮"  # LRE, RLE, PDF, LRO, RLO
    "⁦⁧⁨⁩"  # LRI, RLI, FSI, PDI
)

_DIGIT_MAP: dict[int, str] = {}
for _i in range(10):
    _DIGIT_MAP[0x0660 + _i] = str(_i)  # Arabic-Indic
    _DIGIT_MAP[0x06F0 + _i] = str(_i)  # Extended Arabic-Indic (Persian, Urdu)
_FOREIGN_DIGITS = frozenset(chr(cp) for cp in _DIGIT_MAP)
_DIGIT_MAP[0x066B] = "."  # ARABIC DECIMAL SEPARATOR
_DIGIT_MAP[0x066C] = ","  # ARABIC THOUSANDS SEPARATOR
_DIGIT_MAP[0x066A] = "%"  # ARABIC PERCENT SIGN

_D = "0-9٠-٩۰-۹"
_FOREIGN_NUMBER = re.compile(
    rf"[+-]?[{_D}]+(?:[.,٫٬][{_D}]+)*[%٪]?"
)


def bidi_controls_in(text: str) -> list[str]:
    """The bidi control characters present in *text*, in order of appearance."""
    return [ch for ch in text if ch in BIDI_CONTROLS]


def strip_bidi_controls(text: str) -> str:
    return "".join(ch for ch in text if ch not in BIDI_CONTROLS)


def is_non_ascii_number(text: str) -> bool:
    """True when the whole cell is a number using Arabic-Indic/Persian digits."""
    core = text.strip(" ")
    return (
        any(ch in _FOREIGN_DIGITS for ch in core)
        and _FOREIGN_NUMBER.fullmatch(core) is not None
    )


def normalise_digits(text: str) -> str:
    """Rewrite a non-ASCII-digit number with ASCII digits and separators."""
    return text.translate(_DIGIT_MAP)
