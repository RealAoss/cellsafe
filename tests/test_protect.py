"""Policies: what gets written, and that it can always be read back."""

import csv
import io
import itertools
import unittest

import _path  # noqa: F401

import cellsafe

ZWSP = "​"

# Inert, textbook formula examples only.
FORMULAS = ["=1+1", "=SUM(A1:A2)", "+1+1", "-1+1", "@SUM(1)", "＝1+1"]

LEGITIMATE = [
    "-5", "-3.2e4", "+962 7 9000 0000", "@handle", "user@example.com",
    "2024-01-15", "hello", "", " ", "it's", "O'Brien",
    "مرحبا", "שלום", "Привет",
]

DATA = [
    "00123", "1234567890123456", "123456789012", "+96279000000", "1-2", "3/4",
    "MAR1", "SEPT2", "1E5", "12E3", "TRUE", "false", "01/02/2024", "-0123",
]

AWKWARD = [
    "'hello", "'=1+1", "''=1+1", "'-5", "''-5", "'00123", "\t00123", "\thello",
    "\t=1+1", "\t\t=1+1", "\r=1+1", ZWSP + "00123", ZWSP + ZWSP + "00123",
    ZWSP + "=1+1", '="00123"', '="hello"', '="a""b"', '"00123"', '=""', "=",
    "a,b", 'say "hi"', "line1\nline2", "line1\r\nline2", "x;y", "tab\there",
    "  00123", "00123  ", "‎00123", "١٢٣", "a‏b",
    "1" * 300, "0" + "1" * 300,
]

CORPUS = FORMULAS + LEGITIMATE + DATA + AWKWARD

ROUND_TRIP_POLICIES = [name for name in cellsafe.POLICIES if name != "off"]


def generated_values():
    """Short strings built from the characters the protection schemes use."""
    alphabet = ["'", "\t", ZWSP, '"', "=", "-", " ", "0", "1", "E", "a"]
    for length in (1, 2, 3, 4):
        for combo in itertools.product(alphabet, repeat=length):
            yield "".join(combo)


class DefaultPolicyTests(unittest.TestCase):
    def test_formulas_get_an_apostrophe(self):
        for value in FORMULAS:
            with self.subTest(value=value):
                self.assertEqual(cellsafe.sanitize(value), "'" + value)

    def test_whitespace_and_control_prefixed_formulas(self):
        self.assertEqual(cellsafe.sanitize(" =1+1"), "' =1+1")
        self.assertEqual(cellsafe.sanitize("\t=1+1"), "'\t=1+1")
        self.assertEqual(cellsafe.sanitize("\r=1+1"), "'\r=1+1")
        self.assertEqual(cellsafe.sanitize("'=1+1"), "''=1+1")

    def test_legitimate_numbers_are_not_touched(self):
        for value in ("-5", "-3.2e4", "-0.5", "-1,234.56", "42", "3.14", "2024-01-15"):
            with self.subTest(value=value):
                self.assertEqual(cellsafe.sanitize(value), value)

    def test_phone_numbers_and_handles_stay_readable_and_recoverable(self):
        for value in ("+962 7 9000 0000", "@handle"):
            with self.subTest(value=value):
                written = cellsafe.sanitize(value)
                self.assertEqual(written, "'" + value)
                self.assertEqual(cellsafe.unprotect(written), value)

    def test_data_risks_are_reported_but_not_changed(self):
        for value in DATA:
            with self.subTest(value=value):
                self.assertEqual(cellsafe.sanitize(value), value)
                self.assertTrue(cellsafe.risks(value))

    def test_ordinary_text_is_not_touched(self):
        for value in ("hello", "", "a=b", "user@example.com", "it's", "'hello",
                      "مرحبا", "שלום"):
            with self.subTest(value=value):
                self.assertEqual(cellsafe.sanitize(value), value)

    def test_python_values(self):
        self.assertEqual(cellsafe.sanitize(-5), "-5")
        self.assertEqual(cellsafe.sanitize(1.5), "1.5")
        self.assertEqual(cellsafe.sanitize(True), "True")
        self.assertEqual(cellsafe.sanitize(None), "")


class OtherPolicyTests(unittest.TestCase):
    def test_strict_escapes_signed_numbers(self):
        self.assertEqual(cellsafe.sanitize("-5", "strict"), "'-5")
        self.assertEqual(cellsafe.sanitize("-3.2e4", "strict"), "'-3.2e4")
        self.assertEqual(cellsafe.sanitize(-5, "strict"), "'-5")
        self.assertEqual(cellsafe.sanitize("5", "strict"), "5")
        self.assertEqual(cellsafe.sanitize("=1+1", "strict"), "'=1+1")

    def test_excel_text_wraps_data_risks(self):
        self.assertEqual(cellsafe.sanitize("00123", "excel-text"), '="00123"')
        self.assertEqual(cellsafe.sanitize("1234567890123456", "excel-text"), '="1234567890123456"')
        self.assertEqual(cellsafe.sanitize("MAR1", "excel-text"), '="MAR1"')
        self.assertEqual(cellsafe.sanitize("1E5", "excel-text"), '="1E5"')
        self.assertEqual(cellsafe.sanitize("TRUE", "excel-text"), '="TRUE"')
        self.assertEqual(cellsafe.sanitize("+96279000000", "excel-text"), '="+96279000000"')
        self.assertEqual(cellsafe.sanitize(12345678901234567890, "excel-text"), '="12345678901234567890"')

    def test_excel_text_leaves_everything_else(self):
        for value in ("hello", "-5", "42", "2024-01-15", "3.14", "'hello"):
            with self.subTest(value=value):
                self.assertEqual(cellsafe.sanitize(value, "excel-text"), value)
        self.assertEqual(cellsafe.sanitize("=1+1", "excel-text"), "'=1+1")
        # a value that already looks like the wrapper is a formula and is escaped
        self.assertEqual(cellsafe.sanitize('="00123"', "excel-text"), '\'="00123"')

    def test_excel_text_does_not_wrap_what_excel_could_not_hold(self):
        long_digits = "1" * 300  # over the 255-character formula string limit
        self.assertEqual(cellsafe.sanitize(long_digits, "excel-text"), long_digits)

    def test_tab_policy(self):
        self.assertEqual(cellsafe.sanitize("=1+1", "tab"), "\t=1+1")
        self.assertEqual(cellsafe.sanitize("00123", "tab"), "\t00123")
        self.assertEqual(cellsafe.sanitize("-5", "tab"), "-5")
        self.assertEqual(cellsafe.sanitize("hello", "tab"), "hello")
        self.assertEqual(cellsafe.sanitize("\t00123", "tab"), "\t\t00123")

    def test_zero_width_policy(self):
        self.assertEqual(cellsafe.sanitize("00123", "zero-width"), ZWSP + "00123")
        self.assertEqual(cellsafe.sanitize("=1+1", "zero-width"), "'=1+1")
        self.assertEqual(cellsafe.sanitize("hello", "zero-width"), "hello")
        self.assertEqual(cellsafe.sanitize(ZWSP + "00123", "zero-width"), ZWSP + ZWSP + "00123")

    def test_off_changes_nothing(self):
        for value in CORPUS:
            with self.subTest(value=value):
                self.assertEqual(cellsafe.sanitize(value, "off"), value)
        self.assertEqual([r.kind for r in cellsafe.risks("=1+1", "off")], ["formula"])

    def test_ignored_kinds_are_not_protected(self):
        policy = cellsafe.resolve_policy("excel-text", ignore={"date-like", "locale-date"})
        self.assertEqual(cellsafe.sanitize("1-2", policy), "1-2")
        self.assertEqual(cellsafe.sanitize("01/02/2024", policy), "01/02/2024")
        self.assertEqual(cellsafe.sanitize("00123", policy), '="00123"')

    def test_digit_normalisation(self):
        self.assertEqual(cellsafe.sanitize("١٢٣", digits="ascii"), "123")
        self.assertEqual(cellsafe.sanitize("۴۵۶", digits="ascii"), "456")
        self.assertEqual(cellsafe.sanitize("١٬٢٣٤٫٥", digits="ascii"), "1,234.5")
        self.assertEqual(cellsafe.sanitize("٥٠٪", digits="ascii"), "50%")
        self.assertEqual(cellsafe.sanitize("-١٢", digits="ascii"), "-12")
        # default: untouched
        self.assertEqual(cellsafe.sanitize("١٢٣"), "١٢٣")
        # digits inside text are never rewritten
        text = "شارع ١٢"
        self.assertEqual(cellsafe.sanitize(text, digits="ascii"), text)

    def test_normalised_digits_are_checked_again(self):
        # an Arabic-Indic number with a leading zero is a leading-zero risk once ASCII
        policy = cellsafe.resolve_policy("excel-text", digits="ascii")
        self.assertEqual(cellsafe.sanitize("٠١٢", policy), '="012"')
        kinds = [r.kind for r in cellsafe.risks("٠١٢", policy)]
        self.assertEqual(kinds, ["non-ascii-digits", "leading-zero"])

    def test_bidi_strip(self):
        self.assertEqual(cellsafe.sanitize("a‎b‮c", bidi="strip"), "abc")
        self.assertEqual(cellsafe.sanitize("a‎b"), "a‎b")
        # a formula hidden behind a mark is still caught after stripping
        self.assertEqual(cellsafe.sanitize("‏=1+1", bidi="strip"), "'=1+1")

    def test_policy_validation(self):
        with self.assertRaises(ValueError):
            cellsafe.resolve_policy("nope")
        with self.assertRaises(ValueError):
            cellsafe.Policy(formula="sometimes")
        with self.assertRaises(ValueError):
            cellsafe.Policy(ignore={"not-a-kind"})
        with self.assertRaises(ValueError):
            cellsafe.Policy(ignore={"formula"})
        with self.assertRaises(ValueError):
            cellsafe.Policy(formula="none", data="tab")
        with self.assertRaises(TypeError):
            cellsafe.resolve_policy(42)

    def test_policy_objects(self):
        policy = cellsafe.Policy(formula="tab", data="zero-width")
        self.assertEqual(cellsafe.sanitize("=1+1", policy), "\t=1+1")
        self.assertEqual(cellsafe.sanitize("00123", policy), ZWSP + "00123")
        self.assertEqual(cellsafe.POLICIES["default"].replace(numbers="escape").numbers, "escape")
        self.assertEqual(cellsafe.POLICIES["default"].numbers, "keep")


class RoundTripTests(unittest.TestCase):
    def test_unprotect_reverses_sanitize(self):
        for name in ROUND_TRIP_POLICIES:
            for value in CORPUS:
                with self.subTest(policy=name, value=value):
                    written = cellsafe.sanitize(value, name)
                    self.assertEqual(cellsafe.unprotect(written, name), value)

    def test_unprotect_reverses_sanitize_for_generated_values(self):
        policies = [cellsafe.POLICIES[name] for name in ROUND_TRIP_POLICIES]
        policies.append(cellsafe.Policy(formula="tab", data="zero-width"))
        policies.append(cellsafe.Policy(formula="tab", data="formula", numbers="escape"))
        policies.append(cellsafe.Policy(formula="quote", data="tab", numbers="escape"))
        checked = 0
        for value in generated_values():
            for policy in policies:
                written = cellsafe.sanitize(value, policy)
                if cellsafe.unprotect(written, policy) != value:
                    self.fail(f"{policy!r}: {value!r} -> {written!r} -> "
                              f"{cellsafe.unprotect(written, policy)!r}")
                checked += 1
        self.assertGreater(checked, 100000)

    def test_unprotected_text_is_left_alone(self):
        # unprotect must not strip characters that were part of the data
        for name in ROUND_TRIP_POLICIES:
            for value in ("'hello", "it's", "hello", '="hello"x', ZWSP + "hello", "'", ""):
                with self.subTest(policy=name, value=value):
                    self.assertEqual(
                        cellsafe.unprotect(cellsafe.sanitize(value, name), name), value
                    )

    def test_through_the_csv_module(self):
        """dumps -> csv.reader gives the protected text; unprotect gives the data."""
        width = 5
        rows = [CORPUS[i:i + width] for i in range(0, len(CORPUS), width)]
        rows[-1] = rows[-1] + [""] * (width - len(rows[-1]))
        for name in ROUND_TRIP_POLICIES:
            for target in cellsafe.TARGETS:
                with self.subTest(policy=name, target=target):
                    text = cellsafe.dumps(rows, policy=name, target=target)
                    parsed = list(csv.reader(io.StringIO(text, newline="")))
                    self.assertEqual(
                        parsed,
                        [[cellsafe.sanitize(v, name) for v in row] for row in rows],
                    )
                    recovered = [[cellsafe.unprotect(c, name) for c in row] for row in parsed]
                    self.assertEqual(recovered, rows)

    def test_cellsafe_reader_recovers_the_rows(self):
        rows = [["id", "value"]] + [[str(i), value] for i, value in enumerate(CORPUS)]
        for name in ROUND_TRIP_POLICIES:
            with self.subTest(policy=name):
                data = cellsafe.dumpb(rows, policy=name)
                self.assertEqual(list(cellsafe.reader(data, policy=name)), rows)

    def test_wrong_policy_does_not_recover(self):
        # documented: the reader needs the writer's policy
        written = cellsafe.sanitize("00123", "excel-text")
        self.assertEqual(cellsafe.unprotect(written, "default"), written)

    def test_sanitize_is_not_idempotent_and_unprotect_peels_one_layer(self):
        once = cellsafe.sanitize("=1+1")
        twice = cellsafe.sanitize(once)
        self.assertEqual(twice, "''=1+1")
        self.assertEqual(cellsafe.unprotect(twice), once)

    def test_non_reversible_transforms_are_stable(self):
        policy = cellsafe.resolve_policy("excel-text", digits="ascii", bidi="strip")
        written = cellsafe.sanitize("‎٠١٢", policy)
        self.assertEqual(written, '="012"')
        self.assertEqual(cellsafe.unprotect(written, policy), "012")


if __name__ == "__main__":
    unittest.main()
