"""Catalogue of the risk kinds cellsafe knows about.

The texts here are what ``cellsafe explain KIND`` prints.  They describe
documented or widely reported spreadsheet behaviour.  None of it was verified
against a running copy of Excel, LibreOffice or Google Sheets while this
package was written; see the README section "What was and was not tested".
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Kind:
    """Description of one risk kind."""

    name: str
    scope: str  # "cell" or "file"
    summary: str
    explanation: str


def _k(name: str, scope: str, summary: str, explanation: str) -> Kind:
    return Kind(name, scope, summary, " ".join(explanation.split()))


_ALL = [
    _k(
        "formula",
        "cell",
        "Cell would be evaluated as a formula (CSV/formula injection).",
        """A cell that starts with '=', '+', '-' or '@' is treated as a formula
        by spreadsheet programs.  OWASP also lists a leading tab and carriage
        return.  cellsafe additionally looks past leading whitespace and quote
        characters and recognises the full-width forms of the four trigger
        characters.  The fix is to make the cell text: the 'quote' strategy
        puts an apostrophe in front (the OWASP recommendation; the apostrophe
        is visible in the opened sheet), the 'tab' strategy puts a tab in
        front (invisible, but OWASP lists a leading tab as a trigger itself,
        so it is the weaker choice).  With numbers='keep' (the default) a cell
        that is nothing but a signed number, such as -5 or -3.2e4, is left
        alone because it contains no letters, references or operators and so
        cannot call anything; numbers='escape' follows OWASP to the letter and
        turns those into text as well.""",
    ),
    _k(
        "precision-loss",
        "cell",
        "Number has more than 15 significant digits; the rest become zeros.",
        """Spreadsheets store numbers as IEEE 754 doubles and Excel keeps 15
        significant digits.  A 16-digit card number, a long account number or
        a barcode opened as a number has its trailing digits replaced by
        zeros, and the original cannot be recovered from the sheet.  Such
        values are identifiers, not quantities, and need to arrive as text.""",
    ),
    _k(
        "scientific-display",
        "cell",
        "Integer with 12 to 15 digits is shown in scientific notation.",
        """Excel's General format shows integers of 12 or more digits as, for
        example, 1.23457E+11.  Up to 15 digits the stored value is still
        exact, but the cell looks wrong, and if the sheet is saved as CSV
        again the displayed form is what gets written, which does lose the
        digits.""",
    ),
    _k(
        "leading-zero",
        "cell",
        "Leading zeros are dropped when the cell is read as a number.",
        """Values such as 00123, 007 or 0790000000 (postal codes, phone
        numbers, IDs) are parsed as numbers and shown without their leading
        zeros.""",
    ),
    _k(
        "plus-sign",
        "cell",
        "Explicit plus sign is dropped when the cell is read as a number.",
        """A value such as +96279000000 (an international phone number written
        without spaces) is a valid number, so the spreadsheet stores the
        number and the plus sign is gone.  This kind is reported when the cell
        is a plain number with a leading '+'.  With numbers='escape' the cell
        is reported as 'formula' instead and neutralised as text.""",
    ),
    _k(
        "date-like",
        "cell",
        "Text that is not a full date is converted to a date.",
        """Excel converts short patterns such as 1-2, 3/4, MAR1, SEPT2 or
        1-Feb into dates (this is the cause of the well-known gene-name
        errors in published spreadsheets).  The original text is not kept.
        cellsafe matches numeric pairs and triples separated by '-' or '/'
        and English month names or abbreviations next to a number.  The
        patterns are an approximation of Excel's behaviour in an English
        locale; other locales recognise other month names and separators.
        A complete year-first date such as 2024-01-15 is not reported,
        because converting it to a date is normally what is wanted.""",
    ),
    _k(
        "locale-date",
        "cell",
        "Numeric date whose day/month order depends on the reader's locale.",
        """A date written as 01/02/2024 is 1 February in day-first locales and
        2 January in month-first locales, and the spreadsheet decides
        silently.  A date such as 15/01/2024 becomes a date in day-first
        locales and stays text in month-first ones.  Writing dates year-first
        (2024-01-15) avoids the ambiguity.  If you want these cells converted
        anyway, add 'locale-date' to the policy's ignore set.""",
    ),
    _k(
        "exponent",
        "cell",
        "Identifier such as 1E5 or 12E3 is read as a number in E notation.",
        """Digits, the letter E, digits: a spreadsheet reads 1E5 as 100000 and
        12E3 as 12000.  cellsafe reports only the bare identifier-like form
        (no sign, no decimal point, no sign in the exponent).  Floats written
        by Python always carry a sign in the exponent (1e+16, 1e-05) and are
        therefore not reported.""",
    ),
    _k(
        "boolean",
        "cell",
        "The words TRUE and FALSE become boolean values.",
        """In any letter case, the English words TRUE and FALSE are converted
        to booleans and shown in capitals.  Localised versions of Excel
        recognise their own words as well; cellsafe only checks the English
        ones.""",
    ),
    _k(
        "leading-apostrophe",
        "cell",
        "Value starts with an apostrophe, which spreadsheets use as a text marker.",
        """Typed into a cell, a leading apostrophe means 'treat the rest as
        text' and is not displayed.  When a CSV file is opened the apostrophe
        is, as far as documented behaviour goes, kept as a visible character,
        but it disappears as soon as the cell is edited, and other tools that
        strip the OWASP apostrophe on import would strip this one too.  The
        kind is report-only; cellsafe's own reader does not confuse it with
        its formula prefix.""",
    ),
    _k(
        "non-ascii-digits",
        "cell",
        "Number written with Arabic-Indic or Persian digits stays text.",
        """A cell made only of Arabic-Indic (U+0660 to U+0669) or Persian /
        Extended Arabic-Indic (U+06F0 to U+06F9) digits is, in most
        configurations, not recognised as a number, so it cannot be summed or
        sorted numerically.  With digits='ascii' cellsafe rewrites such cells
        with ASCII digits (and maps the Arabic decimal and thousands
        separators and percent sign).  Digits inside ordinary text are never
        touched.  The rewrite is not reversible by cellsafe.reader.""",
    ),
    _k(
        "bidi-control",
        "cell",
        "Cell contains invisible bidirectional control characters.",
        """Characters such as LRM, RLM, ALM, the embeddings and overrides
        (U+202A to U+202E) and the isolates (U+2066 to U+2069) are invisible
        but change the order in which text is displayed, and they make two
        cells that look the same compare as different.  They are sometimes
        needed to render mixed right-to-left and left-to-right text
        correctly, so the default is to report them; bidi='strip' removes
        them, which is not reversible.""",
    ),
    _k(
        "missing-bom",
        "file",
        "UTF-8 file with non-ASCII text and no byte order mark.",
        """Excel on Windows has long opened a double-clicked CSV file in the
        system ANSI code page unless the file starts with a byte order mark,
        so Arabic, Hebrew, Cyrillic or accented text shows as mojibake.
        Writing the file as 'utf-8-sig' (UTF-8 with BOM) fixes this.  The
        check is only made for the 'excel' target.""",
    ),
    _k(
        "encoding-fallback",
        "file",
        "File is not valid UTF-8 and has no BOM; a fallback encoding was used.",
        """cellsafe does not guess encodings.  It recognises byte order marks,
        then tries strict UTF-8, then decodes with the fallback encoding the
        caller supplied (cp1252 unless told otherwise).  When the fallback
        was needed the decoded text may be wrong, and so may every finding
        based on it.""",
    ),
    _k(
        "mixed-line-endings",
        "file",
        "Records end with more than one kind of line terminator.",
        """The file mixes CRLF, LF or bare CR at the end of records.  Line
        breaks inside quoted cells are not counted.  Some importers split or
        merge records on such files.""",
    ),
    _k(
        "sep-directive",
        "file",
        "File starts with 'sep=' data that could be read as a separator line.",
        """Excel reads a first line of the form sep=; as an instruction naming
        the separator, not as data (a widely reported Excel convention; it is
        not part of the CSV format), and cellsafe's own reader and audit do
        the same with a first line that is exactly sep= plus one character.
        So a data value such as 'sep=;' in the first cell of the first row
        would vanish and could change how the rest of the file is split.
        The writer quotes such a first cell, whatever the policy, so the line
        starts with a quote character instead; the value is not changed and
        reads back unchanged.  The check ignores letter case and leading
        spaces, and is skipped when the writer adds its own sep= line
        (sep_hint=True), because the data then starts on the second line.
        audit reports a first line that starts with 'sep=' but is not a
        plain sep= line it accepts as a hint, such as 'SEP=;' or 'sep=;,x'.
        Whether Excel treats every such variant as a directive, and whether it
        ignores a quoted first cell, was not verified.""",
    ),
    _k(
        "ragged-row",
        "file",
        "Row has a different number of cells than the first row.",
        """Rows with too few or too many cells usually mean an unquoted
        separator or line break in the data, or the wrong separator was
        assumed.  Empty lines are not reported.""",
    ),
    _k(
        "empty-header",
        "file",
        "A header cell is empty.",
        """The first row is taken as the header (unless told otherwise).  An
        empty header cell makes the column hard to refer to in tables, pivot
        tables and data-frame libraries.""",
    ),
    _k(
        "duplicate-header",
        "file",
        "A header name appears more than once.",
        """Duplicate column names are renamed or rejected by tables, pivot
        tables and data-frame libraries.  Names are compared exactly, after
        trimming surrounding spaces.""",
    ),
]

KINDS: dict[str, Kind] = {kind.name: kind for kind in _ALL}

#: Data-damage kinds that a ``data`` protection strategy turns into text.
PROTECTABLE = frozenset(
    {
        "precision-loss",
        "scientific-display",
        "leading-zero",
        "plus-sign",
        "date-like",
        "locale-date",
        "exponent",
        "boolean",
    }
)
