"""Policies: what to do about each kind of risk."""

from __future__ import annotations

import dataclasses
from dataclasses import dataclass, field

from ._kinds import KINDS

_FORMULA = ("quote", "tab", "none")
_NUMBERS = ("keep", "escape")
_DATA = ("report", "formula", "tab", "zero-width")
_DIGITS = ("keep", "ascii")
_BIDI = ("keep", "strip")


@dataclass(frozen=True)
class Policy:
    """How cells are neutralised and protected.

    formula
        ``"quote"``: prefix formula-like cells with an apostrophe (OWASP).
        ``"tab"``: prefix them with a tab character.
        ``"none"``: leave them alone (they are still reported).
    numbers
        ``"keep"``: a cell that is only a signed number (``-5``, ``-3.2e4``)
        is not treated as a formula.  ``"escape"``: it is, as OWASP says.
    data
        What to do with cells a spreadsheet would silently change (long digit
        strings, leading zeros, date-like text, ...).
        ``"report"``: nothing, only report.  ``"formula"``: write ``="0123"``.
        ``"tab"``: prefix a tab.  ``"zero-width"``: prefix U+200B.
    digits
        ``"keep"`` or ``"ascii"`` (rewrite cells that are numbers in
        Arabic-Indic or Persian digits with ASCII digits; not reversible).
    bidi
        ``"keep"`` or ``"strip"`` (remove bidi control characters; not
        reversible).
    ignore
        Risk kinds that are neither reported nor acted on.
    """

    name: str = "custom"
    formula: str = "quote"
    numbers: str = "keep"
    data: str = "report"
    digits: str = "keep"
    bidi: str = "keep"
    ignore: frozenset[str] = field(default_factory=frozenset)

    def __post_init__(self) -> None:
        object.__setattr__(self, "ignore", frozenset(self.ignore))
        for attr, allowed in (
            ("formula", _FORMULA),
            ("numbers", _NUMBERS),
            ("data", _DATA),
            ("digits", _DIGITS),
            ("bidi", _BIDI),
        ):
            value = getattr(self, attr)
            if value not in allowed:
                raise ValueError(
                    f"policy {attr}={value!r} is not one of {', '.join(allowed)}"
                )
        unknown = sorted(self.ignore - set(KINDS))
        if unknown:
            raise ValueError(f"unknown risk kind(s) in ignore: {', '.join(unknown)}")
        if "formula" in self.ignore:
            raise ValueError(
                "the 'formula' kind cannot be ignored; use formula='none' to "
                "switch formula neutralisation off"
            )
        if self.formula == "none" and self.data != "report":
            raise ValueError(
                "data protection needs formula neutralisation: with "
                "formula='none' the protected cells could not be told apart "
                "from original data"
            )

    def replace(self, **changes: object) -> "Policy":
        """Return a copy with some fields changed (named ``custom`` unless given)."""
        changes.setdefault("name", "custom")
        return dataclasses.replace(self, **changes)  # type: ignore[arg-type]


POLICIES: dict[str, Policy] = {
    "default": Policy(name="default"),
    "strict": Policy(name="strict", numbers="escape"),
    "excel-text": Policy(name="excel-text", data="formula"),
    "tab": Policy(name="tab", formula="tab", data="tab"),
    "zero-width": Policy(name="zero-width", data="zero-width"),
    "off": Policy(name="off", formula="none"),
}

POLICY_SUMMARIES: dict[str, str] = {
    "default": "apostrophe before formulas; plain signed numbers kept; data risks reported only",
    "strict": "apostrophe before every cell starting with = + - @ tab CR, numbers included",
    "excel-text": "like default, and data-risk cells written as =\"...\" so Excel keeps them as text",
    "tab": "tab before formulas and before data-risk cells",
    "zero-width": "like default, and U+200B before data-risk cells",
    "off": "change nothing; findings are still reported",
}


def resolve_policy(policy: "str | Policy | None" = None, **overrides: object) -> Policy:
    """Turn a policy name or :class:`Policy` into a :class:`Policy`.

    Keyword arguments override individual fields, for example
    ``resolve_policy("default", digits="ascii", ignore={"locale-date"})``.
    """
    if policy is None:
        policy = "default"
    if isinstance(policy, str):
        try:
            resolved = POLICIES[policy]
        except KeyError:
            raise ValueError(
                f"unknown policy {policy!r}; choose one of {', '.join(POLICIES)}"
            ) from None
    elif isinstance(policy, Policy):
        resolved = policy
    else:
        raise TypeError("policy must be a policy name or a cellsafe.Policy")
    if overrides:
        resolved = resolved.replace(**overrides)
    return resolved
