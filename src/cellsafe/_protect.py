"""Apply a policy to a single cell, and reverse it.

Round-trip guarantee.  For every policy except those with ``formula="none"``
and for every text value ``v`` whose digits and bidi characters the policy
does not rewrite::

    unprotect(sanitize(v, policy), policy) == v

Why it holds.  Write N(v) for "v needs formula neutralisation" and P(v) for
"v needs data protection".  ``sanitize`` adds the formula prefix exactly when
N(v), otherwise the data protection exactly when P(v), otherwise nothing.
``unprotect`` removes a formula prefix only when the remainder satisfies N,
and a data protection only when the remainder satisfies P.  The detection
rules are built so that an unprotected original can never look protected:
a value that starts with the formula prefix followed by something satisfying
N satisfies N itself (leading quotes and whitespace are skipped, a leading
tab is a trigger), a value of the form ``="..."`` starts with ``=`` and so
satisfies N, and P is defined to include values that already start with the
data prefix followed by something satisfying P.
"""

from __future__ import annotations

import numbers
import re
from dataclasses import dataclass, field
from decimal import Decimal

from . import _detect
from ._detect import Risk
from ._kinds import PROTECTABLE
from ._policy import Policy, resolve_policy

REPORTED_ONLY = "reported only"

_FORMULA_PREFIX = {"quote": "'", "tab": "\t"}
_FORMULA_ACTION = {"quote": "prefixed with an apostrophe", "tab": "prefixed with a tab"}
_DATA_PREFIX = {"tab": "\t", "zero-width": "​"}
_DATA_ACTION = {
    "formula": 'wrapped as ="..."',
    "tab": "prefixed with a tab",
    "zero-width": "prefixed with a zero-width space",
}
_WRAPPED = re.compile(r'="((?:[^"]|"")*)"')
#: Excel limits a string literal inside a formula to 255 characters.
_MAX_WRAP = 255
_INTEGER_KINDS = ("precision-loss", "scientific-display")


@dataclass(frozen=True)
class Outcome:
    """Result of applying a policy to one cell."""

    original: str
    output: str
    risks: tuple[Risk, ...] = ()
    actions: dict[str, str] = field(default_factory=dict)

    @property
    def changed(self) -> bool:
        return self.output != self.original

    def action_for(self, kind: str) -> str:
        return self.actions.get(kind, REPORTED_ONLY)


def to_text(value: object) -> tuple[str, str]:
    """Return ``(text, type_tag)`` the way ``csv.writer`` would write *value*.

    The tag is ``"text"`` for strings and unknown objects, ``"integer"`` for
    ints and Decimals (still checked for digit loss) and ``"number"`` for
    floats and bools (written as they are; the caller chose a numeric type).
    """
    if value is None:
        return "", "text"
    if isinstance(value, str):
        return value, "text"
    if isinstance(value, (bool, float)):
        return repr(value), "number"
    if isinstance(value, (numbers.Integral, Decimal)):
        return str(value), "integer"
    return str(value), "text"


def _data_kinds(text: str, tag: str, policy: Policy) -> list[Risk]:
    if tag == "number":
        return []
    found = _detect.data_risks(text)
    if tag == "integer":
        found = [r for r in found if r.kind in _INTEGER_KINDS]
    return [r for r in found if r.kind not in policy.ignore]


def _needs_formula(text: str, policy: Policy) -> str | None:
    reason = _detect.formula_reason(text)
    if reason is None:
        return None
    if policy.numbers == "keep" and _detect.is_plain_number(text):
        return None
    return reason


def _needs_data(text: str, tag: str, policy: Policy) -> bool:
    prefix = _DATA_PREFIX.get(policy.data)
    if prefix and tag == "text":
        text = text.lstrip(prefix)
    return any(r.kind in PROTECTABLE for r in _data_kinds(text, tag, policy))


def analyse(value: object, policy: Policy) -> Outcome:
    """Detect the risks in *value* and compute what *policy* would write."""
    original, tag = to_text(value)
    text = original
    found: list[Risk] = []
    actions: dict[str, str] = {}

    controls = _detect.bidi_controls_in(text)
    if controls:
        names = ", ".join(sorted({f"U+{ord(ch):04X}" for ch in controls}))
        found.append(Risk("bidi-control", f"contains bidi control character(s) {names}"))
        if policy.bidi == "strip":
            text = _detect.strip_bidi_controls(text)
            actions["bidi-control"] = "bidi control characters removed"

    if _detect.is_non_ascii_number(text):
        found.append(
            Risk("non-ascii-digits", "number in Arabic-Indic or Persian digits stays text")
        )
        if policy.digits == "ascii":
            text = _detect.normalise_digits(text)
            actions["non-ascii-digits"] = "digits rewritten in ASCII"

    reason = _needs_formula(text, policy)
    if reason is not None:
        found.append(Risk("formula", reason))
    data = _data_kinds(text, tag, policy)
    found.extend(data)
    found = [r for r in found if r.kind not in policy.ignore]
    protectable = [r.kind for r in data if r.kind in PROTECTABLE]

    output = text
    if reason is not None and policy.formula != "none":
        output = _FORMULA_PREFIX[policy.formula] + text
        actions["formula"] = _FORMULA_ACTION[policy.formula]
        for kind in protectable:  # the cell is text now, so these are covered too
            actions[kind] = _FORMULA_ACTION[policy.formula]
    elif policy.data != "report" and _needs_data(text, tag, policy):
        if policy.data == "formula":
            if len(text) <= _MAX_WRAP and "\n" not in text and "\r" not in text:
                output = '="' + text.replace('"', '""') + '"'
        else:
            output = _DATA_PREFIX[policy.data] + text
        if output != text:
            for kind in protectable:
                actions[kind] = _DATA_ACTION[policy.data]

    return Outcome(original, output, tuple(found), actions)


def sanitize(value: object, policy: "str | Policy | None" = None, **overrides: object) -> str:
    """Return the text to write for *value* under *policy*.

    ``None`` becomes an empty string and other non-string values are
    converted the way ``csv.writer`` converts them.
    """
    return analyse(value, resolve_policy(policy, **overrides)).output


def risks(value: object, policy: "str | Policy | None" = None, **overrides: object) -> list[Risk]:
    """List the risks in a single cell value.

    The policy only matters for what counts: ``numbers="escape"`` reports
    plain signed numbers as ``formula``, and kinds in ``ignore`` are left out.
    """
    return list(analyse(value, resolve_policy(policy, **overrides)).risks)


def unprotect(text: str, policy: "str | Policy | None" = None, **overrides: object) -> str:
    """Reverse :func:`sanitize` for a cell read back from a CSV file.

    Must be called with the policy the file was written with.  Digit
    normalisation and bidi stripping cannot be reversed.
    """
    pol = resolve_policy(policy, **overrides)
    prefix = _FORMULA_PREFIX.get(pol.formula)
    if prefix and text.startswith(prefix) and _needs_formula(text[1:], pol):
        return text[1:]
    if pol.data == "formula":
        m = _WRAPPED.fullmatch(text)
        if m:
            inner = m.group(1).replace('""', '"')
            if len(inner) <= _MAX_WRAP and _needs_data(inner, "text", pol):
                return inner
    elif pol.data in _DATA_PREFIX:
        prefix = _DATA_PREFIX[pol.data]
        if text.startswith(prefix) and _needs_data(text[1:], "text", pol):
            return text[1:]
    return text
