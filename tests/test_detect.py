"""Every risk kind, positive and negative."""

import decimal
import unittest

import _path  # noqa: F401

import cellsafe


def kinds(value, policy=None, **overrides):
    return [risk.kind for risk in cellsafe.risks(value, policy, **overrides)]


class FormulaTests(unittest.TestCase):
    def test_trigger_characters(self):
        for value in ("=1+1", "=SUM(A1:A2)", "+1+1", "-1+1", "@SUM(1)", "=", "-", "--5"):
            with self.subTest(value=value):
                self.assertEqual(kinds(value), ["formula"])

    def test_tab_and_carriage_return(self):
        for value in ("\t=1+1", "\r=1+1", "\thello", "\rhello", " \t=1+1"):
            with self.subTest(value=value):
                self.assertIn("formula", kinds(value))

    def test_after_leading_whitespace_or_quotes(self):
        for value in (" =1+1", "   +1+1", "\n=1+1", " =1+1", "　@SUM(1)", '"=1+1"', '" =1+1'):
            with self.subTest(value=value):
                self.assertEqual(kinds(value), ["formula"])
        # an apostrophe in front is also reported as a leading apostrophe
        self.assertEqual(kinds("'=1+1"), ["formula", "leading-apostrophe"])

    def test_full_width_variants(self):
        for value in ("＝1+1", "＋1+1", "－1+1", "＠SUM(1)", " ＝1+1"):
            with self.subTest(value=value):
                self.assertEqual(kinds(value), ["formula"])
        self.assertIn("U+FF1D", cellsafe.risks("＝1+1")[0].message)

    def test_phone_numbers_and_handles_are_formula_like(self):
        # They start with a trigger character and are not plain numbers, so a
        # spreadsheet would try to evaluate them.  Neutralising keeps them text.
        self.assertEqual(kinds("+962 7 9000 0000"), ["formula"])
        self.assertEqual(kinds("@handle"), ["formula"])
        self.assertEqual(kinds("-n/a"), ["formula"])

    def test_plain_signed_numbers_are_left_alone_by_default(self):
        for value in ("-5", "-3.2e4", "-3.2E-4", "-1,234.56", "-0.5", "-.5", "-5%", "-3,5"):
            with self.subTest(value=value):
                self.assertEqual(kinds(value), [])

    def test_strict_reports_signed_numbers(self):
        for value in ("-5", "-3.2e4", "+5"):
            with self.subTest(value=value):
                self.assertIn("formula", kinds(value, "strict"))
        self.assertEqual(kinds("5", "strict"), [])

    def test_ordinary_text_is_not_a_formula(self):
        for value in ("", "hello", "a=b", "1+1", "x-1", "user@example.com", " hello",
                      "'hello'x", "3 - 2", "e=mc2", "مرحبا"):
            with self.subTest(value=value):
                self.assertNotIn("formula", kinds(value))

    def test_number_with_spaces_is_not_a_plain_number(self):
        self.assertEqual(kinds(" -5"), ["formula"])
        self.assertEqual(kinds("-5 "), ["formula"])
        self.assertEqual(kinds("-5-3"), ["formula"])
        self.assertEqual(kinds("-1e5e5"), ["formula"])

    def test_python_numbers(self):
        self.assertEqual(kinds(-5), [])
        self.assertEqual(kinds(-3.2e4), [])
        self.assertEqual(kinds(-1e-7), [])
        self.assertEqual(kinds(decimal.Decimal("-12.50")), [])
        self.assertEqual(kinds(float("-inf")), ["formula"])  # "-inf" is not a number to a sheet
        self.assertEqual(kinds(-5, "strict"), ["formula"])


class NumberDamageTests(unittest.TestCase):
    def test_precision_loss(self):
        for value in ("1234567890123456", "4111111111111111", "12345678901234567890",
                      "0.1234567890123456", "-1234567890123456", "1234567890123456.7"):
            with self.subTest(value=value):
                self.assertIn("precision-loss", kinds(value))

    def test_no_precision_loss(self):
        for value in ("123456789012345", "42", "3.14159", "1000000000000000000000",
                      "1234-5678-9012-3456", "4111 1111 1111 1111", "GB00XXXX12345678901234"):
            with self.subTest(value=value):
                self.assertNotIn("precision-loss", kinds(value))

    def test_scientific_display(self):
        self.assertEqual(kinds("123456789012"), ["scientific-display"])
        self.assertEqual(kinds("123456789012345"), ["scientific-display"])
        self.assertEqual(kinds("1000000000000000000000"), ["scientific-display"])
        self.assertEqual(kinds("12345678901"), [])
        self.assertEqual(kinds("12345678901.5"), [])
        # more than 15 significant digits is the worse problem and wins
        self.assertEqual(kinds("1234567890123456"), ["precision-loss"])

    def test_leading_zero(self):
        for value in ("00123", "007", "0790000000", "00", "01.5", "-0123", " 0123 "):
            with self.subTest(value=value):
                self.assertIn("leading-zero", kinds(value))

    def test_no_leading_zero(self):
        for value in ("0", "0.5", "-0.5", "123", "100", "0x1F", "0-0", "zero", "0 1"):
            with self.subTest(value=value):
                self.assertNotIn("leading-zero", kinds(value))

    def test_plus_sign(self):
        self.assertEqual(kinds("+5"), ["plus-sign"])
        self.assertEqual(kinds("+96279000000"), ["plus-sign"])
        self.assertEqual(kinds("+0044123"), ["leading-zero", "plus-sign"])
        self.assertEqual(kinds("5"), [])
        self.assertEqual(kinds("-5"), [])
        # under strict the cell is a formula first; the plus sign is still noted
        self.assertEqual(kinds("+5", "strict"), ["formula", "plus-sign"])

    def test_exponent(self):
        for value in ("1E5", "12E3", "1e5", "123E45"):
            with self.subTest(value=value):
                self.assertEqual(kinds(value), ["exponent"])

    def test_not_exponent(self):
        for value in ("1.5e-07", "1e+16", "E5", "1E", "1E5A", "AE12", "1F5", "2.5E3"):
            with self.subTest(value=value):
                self.assertNotIn("exponent", kinds(value))

    def test_python_floats_and_bools_are_not_reported(self):
        for value in (1e5, 1e-5, 1e16, 0.30000000000000004, True, False, 5, 0):
            with self.subTest(value=value):
                self.assertEqual(kinds(value), [])

    def test_python_integers_still_lose_digits(self):
        self.assertEqual(kinds(12345678901234567890), ["precision-loss"])
        self.assertEqual(kinds(123456789012), ["scientific-display"])
        self.assertEqual(kinds(decimal.Decimal("1234567890.1234567")), ["precision-loss"])

    def test_none_is_empty(self):
        self.assertEqual(kinds(None), [])
        self.assertEqual(cellsafe.sanitize(None), "")


class BooleanTests(unittest.TestCase):
    def test_boolean(self):
        for value in ("TRUE", "FALSE", "true", "False", " TRUE "):
            with self.subTest(value=value):
                self.assertEqual(kinds(value), ["boolean"])

    def test_not_boolean(self):
        for value in ("yes", "no", "TRUEISH", "T", "1", "true story"):
            with self.subTest(value=value):
                self.assertNotIn("boolean", kinds(value))


class DateTests(unittest.TestCase):
    def test_date_like(self):
        for value in ("1-2", "3/4", "12/5", "MAR1", "SEPT2", "MARCH1", "DEC1", "OCT4",
                      "sep2", "Jan-5", "1-Feb", "5 March", "March 5", "May 2000",
                      "1/32", "2020-05", "1-2-3", "March 5, 2020"):
            with self.subTest(value=value):
                self.assertEqual(kinds(value), ["date-like"])

    def test_not_date_like(self):
        for value in ("13/14", "555-1234", "march", "MAR", "MARKER1", "1-2-3-4", "0/0",
                      "A1", "v1-2", "1:2", "1.2", "May", "mar 12345", "2024-13"):
            with self.subTest(value=value):
                self.assertEqual(kinds(value), [])

    def test_real_dates_the_user_wants_as_dates(self):
        # Complete, year-first dates are unambiguous; converting them is wanted.
        for value in ("2024-01-15", "2024/01/15", "1999-12-31", "2024-02-29"):
            with self.subTest(value=value):
                self.assertEqual(kinds(value), [])

    def test_impossible_year_first_date_is_reported(self):
        self.assertEqual(kinds("2023-02-30"), ["date-like"])

    def test_locale_date(self):
        self.assertEqual(kinds("01/02/2024"), ["locale-date"])
        self.assertEqual(kinds("1-2-2024"), ["locale-date"])
        self.assertEqual(kinds("15/01/2024"), ["locale-date"])
        self.assertIn("depending on", cellsafe.risks("01/02/2024")[0].message)
        self.assertIn("stays text", cellsafe.risks("15/01/2024")[0].message)

    def test_locale_date_negative(self):
        self.assertEqual(kinds("05/05/2024"), [])  # the same date either way
        self.assertEqual(kinds("40/50/2024"), [])

    def test_dates_can_be_ignored(self):
        ignore = {"date-like", "locale-date"}
        self.assertEqual(kinds("01/02/2024", ignore=ignore), [])
        self.assertEqual(kinds("1-Feb", ignore=ignore), [])
        self.assertEqual(kinds("00123", ignore=ignore), ["leading-zero"])


class ApostropheTests(unittest.TestCase):
    def test_leading_apostrophe(self):
        self.assertEqual(kinds("'hello"), ["leading-apostrophe"])
        self.assertEqual(kinds("'0123"), ["leading-apostrophe"])

    def test_not_leading(self):
        self.assertEqual(kinds("it's"), [])
        self.assertEqual(kinds("O'Brien"), [])
        self.assertEqual(kinds(" 'x"), [])


class RightToLeftTests(unittest.TestCase):
    def test_ordinary_rtl_text_has_no_risk(self):
        for value in ("مرحبا بالعالم",  # Arabic
                      "שלום עולם",  # Hebrew
                      "Привет",  # Cyrillic
                      "café naïve"):
            with self.subTest(value=value):
                self.assertEqual(kinds(value), [])

    def test_arabic_indic_and_persian_numbers(self):
        for value in ("١٢٣", "۱۲۳",
                      "١٬٢٣٤٫٥", "٥٠٪"):
            with self.subTest(value=value):
                self.assertEqual(kinds(value), ["non-ascii-digits"])
        # A signed one is not a plain ASCII number, so it also counts as formula-like
        # until digits="ascii" turns it into -12.
        self.assertEqual(kinds("-١٢"), ["non-ascii-digits", "formula"])
        self.assertEqual(kinds("-١٢", digits="ascii"), ["non-ascii-digits"])

    def test_digits_inside_text_are_not_reported(self):
        self.assertEqual(kinds("شارع ١٢"), [])
        self.assertEqual(kinds("123"), [])

    def test_bidi_controls(self):
        for ch in "‎‏؜‪‫‬‭‮⁦⁧⁨⁩":
            with self.subTest(ch=f"U+{ord(ch):04X}"):
                found = cellsafe.risks(f"abc{ch}def")
                self.assertEqual([r.kind for r in found], ["bidi-control"])
                self.assertIn(f"U+{ord(ch):04X}", found[0].message)

    def test_other_invisible_characters_are_not_bidi_controls(self):
        self.assertEqual(kinds("abc​def"), [])  # zero-width space
        self.assertEqual(kinds("abc‍def"), [])  # zero-width joiner, needed in some scripts


class CatalogueTests(unittest.TestCase):
    def test_every_reported_kind_is_documented(self):
        samples = ["=1+1", "1234567890123456", "123456789012", "00123", "+5", "1-2",
                   "01/02/2024", "1E5", "TRUE", "'x", "١٢", "a‎b"]
        seen = set()
        for sample in samples:
            for risk in cellsafe.risks(sample):
                self.assertIn(risk.kind, cellsafe.KINDS)
                seen.add(risk.kind)
        cell_kinds = {name for name, kind in cellsafe.KINDS.items() if kind.scope == "cell"}
        self.assertEqual(seen, cell_kinds)

    def test_risk_is_a_small_value_object(self):
        risk = cellsafe.risks("=1+1")[0]
        self.assertEqual(risk, cellsafe.Risk("formula", "starts with '='"))


if __name__ == "__main__":
    unittest.main()
