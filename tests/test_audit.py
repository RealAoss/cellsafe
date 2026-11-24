"""audit(): per-cell findings, file-level checks, input decoding."""

import io
import json
import os
import pathlib
import tempfile
import unittest

import _path  # noqa: F401

import cellsafe

ARABIC = "مرحبا"


def found(report):
    return [(f.cell, f.kind) for f in report.findings]


class CellFindingTests(unittest.TestCase):
    def test_clean_text(self):
        report = cellsafe.audit("id,name,amount,date\n1,Ann,-5,2024-01-15\n2,Bob,3.5,2024-02-01\n")
        self.assertTrue(report.ok)
        self.assertEqual(report.findings, [])
        self.assertEqual((report.rows, report.columns), (3, 4))
        self.assertEqual(report.counts(), {})
        self.assertIn("no findings", report.format_text())

    def test_positions_kinds_and_fixes(self):
        text = "id,value,note\r\n00123,=1+1,ok\r\n7,MAR1,1234567890123456\r\n"
        report = cellsafe.audit(text)
        self.assertFalse(report.ok)
        self.assertEqual(
            found(report),
            [("A2", "leading-zero"), ("B2", "formula"), ("B3", "date-like"), ("C3", "precision-loss")],
        )
        formula = report.findings[1]
        self.assertEqual((formula.row, formula.column), (2, 2))
        self.assertEqual(formula.value, "=1+1")
        self.assertEqual(formula.fix, "'=1+1")
        self.assertEqual(formula.action, "prefixed with an apostrophe")
        zero = report.findings[0]
        self.assertIsNone(zero.fix)
        self.assertEqual(zero.action, "reported only")
        self.assertEqual(report.counts(), {"leading-zero": 1, "formula": 1, "date-like": 1, "precision-loss": 1})

    def test_fix_follows_the_policy(self):
        text = "id,value\n00123,=1+1\n"
        fixes = {
            "default": [None, "'=1+1"],
            "excel-text": ['="00123"', "'=1+1"],
            "tab": ["\t00123", "\t=1+1"],
            "zero-width": ["​00123", "'=1+1"],
            "off": [None, None],
        }
        for policy, expected in fixes.items():
            with self.subTest(policy=policy):
                report = cellsafe.audit(text, policy=policy)
                self.assertEqual([f.fix for f in report.findings], expected)
                self.assertEqual(report.policy, policy)

    def test_strict_policy_reports_negative_numbers(self):
        text = "a\n-5\n"
        self.assertTrue(cellsafe.audit(text).ok)
        self.assertEqual(found(cellsafe.audit(text, policy="strict")), [("A2", "formula")])

    def test_embedded_newline_does_not_shift_rows(self):
        text = 'a,b\r\n"line1\nline2",x\r\n=1+1,y\r\n'
        report = cellsafe.audit(text)
        self.assertEqual(found(report), [("A3", "formula")])
        self.assertEqual(report.line_endings, ("CRLF",))

    def test_rtl_findings(self):
        text = f"name,amount\n{ARABIC},١٢٣\nab‮cd,5\n"
        report = cellsafe.audit(text)
        self.assertEqual(found(report), [("B2", "non-ascii-digits"), ("A3", "bidi-control")])
        report = cellsafe.audit(text, policy=cellsafe.resolve_policy(digits="ascii", bidi="strip"))
        self.assertEqual([f.fix for f in report.findings], ["123", "abcd"])
        self.assertEqual(report.findings[0].action, "digits rewritten in ASCII")

    def test_column_letters_beyond_z(self):
        header = ",".join(f"c{i}" for i in range(30))
        row = ",".join(["x"] * 27 + ["=1+1", "x", "x"])
        report = cellsafe.audit(header + "\n" + row + "\n")
        self.assertEqual(found(report), [("AB2", "formula")])

    def test_to_dict_is_json_serialisable(self):
        report = cellsafe.audit("a,b\n=1+1,ש\n")
        data = json.loads(json.dumps(report.to_dict()))
        self.assertEqual(data["ok"], False)
        self.assertEqual(data["findings"][0]["cell"], "A2")
        self.assertEqual(data["findings"][0]["fix"], "'=1+1")
        self.assertEqual(data["counts"], {"formula": 1})


class ProtectedAuditTests(unittest.TestCase):
    ROWS = [["id", "v"], ["00123", "=1+1"], ["MAR1", "-5"], ["'kept", "x"]]

    def test_cellsafe_output_audits_clean_when_declared(self):
        for policy in ("excel-text", "tab", "zero-width"):
            with self.subTest(policy=policy):
                data = cellsafe.dumpb(self.ROWS, policy=policy)
                self.assertFalse(cellsafe.audit(data, policy=policy).ok)
                report = cellsafe.audit(data, policy=policy, protected=True)
                # only the report-only kind is left
                self.assertEqual(found(report), [("A4", "leading-apostrophe")])

    def test_default_policy_still_reports_unprotected_data(self):
        data = cellsafe.dumpb(self.ROWS)
        report = cellsafe.audit(data, protected=True)
        self.assertEqual(
            found(report),
            [("A2", "leading-zero"), ("A3", "date-like"), ("A4", "leading-apostrophe")],
        )

    def test_unprotected_cells_are_still_found(self):
        report = cellsafe.audit("a\n=1+1\n'=1+1\n", protected=True)
        self.assertEqual(found(report), [("A2", "formula")])


class StructureTests(unittest.TestCase):
    def test_ragged_rows(self):
        report = cellsafe.audit("a,b,c\n1,2\n1,2,3\n\n1,2,3,4\n")
        ragged = [f for f in report.findings if f.kind == "ragged-row"]
        self.assertEqual([(f.row, f.column) for f in ragged], [(2, None), (5, None)])
        self.assertIn("2 cells", ragged[0].message)

    def test_header_checks(self):
        report = cellsafe.audit("id,name,,name, id \n1,2,3,4,5\n")
        self.assertEqual(
            found(report),
            [("C1", "empty-header"), ("D1", "duplicate-header"), ("E1", "duplicate-header")],
        )
        self.assertTrue(cellsafe.audit("1,1,\n2,2,\n", header=False).ok)

    def test_mixed_line_endings(self):
        report = cellsafe.audit("a,b\r\n1,2\n3,4\r\n")
        self.assertEqual([f.kind for f in report.findings], ["mixed-line-endings"])
        self.assertEqual(report.line_endings, ("CRLF", "LF"))
        # a line break inside a quoted cell is not a record terminator
        self.assertTrue(cellsafe.audit('a,b\r\n"x\ny",2\r\n').ok)

    def test_sep_hint_and_delimiters(self):
        report = cellsafe.audit("sep=;\r\na;b\r\n1,5;=1+1\r\n")
        self.assertTrue(report.sep_hint)
        self.assertEqual(report.delimiter, ";")
        self.assertEqual((report.rows, report.columns), (2, 2))
        self.assertEqual(found(report), [("B2", "formula")])  # the sep line is not a row

    def test_delimiter_detection_and_override(self):
        self.assertEqual(cellsafe.audit("a;b;c\n1;2;3\n").delimiter, ";")
        self.assertEqual(cellsafe.audit("a\tb\n1\t2\n").delimiter, "\t")
        self.assertEqual(cellsafe.audit("a|b\n1|2\n").delimiter, "|")
        self.assertEqual(cellsafe.audit('"x;y;z",b\n1,2\n').delimiter, ",")
        self.assertEqual(cellsafe.audit("single\nvalue\n").delimiter, ",")
        report = cellsafe.audit("a;b,c\n1;2,3\n", delimiter=";")
        self.assertEqual(report.columns, 2)

    def test_empty_input(self):
        report = cellsafe.audit(b"")
        self.assertTrue(report.ok)
        self.assertEqual((report.rows, report.columns), (0, 0))


class InputTests(unittest.TestCase):
    def write(self, tmp, name, data):
        path = os.path.join(tmp, name)
        pathlib.Path(path).write_bytes(data)
        return path

    def test_utf8_without_bom_and_non_ascii(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self.write(tmp, "a.csv", f"name\r\n{ARABIC}\r\n".encode("utf-8"))
            report = cellsafe.audit(path)
            self.assertEqual([f.kind for f in report.findings], ["missing-bom"])
            self.assertEqual((report.encoding, report.bom), ("utf-8", False))
            self.assertEqual(report.source, path)
            self.assertIsNone(report.findings[0].cell)
            # only Excel needs the mark
            for target in ("sheets", "libreoffice", "plain"):
                self.assertTrue(cellsafe.audit(path, target=target).ok)
            # pathlib works too
            self.assertFalse(cellsafe.audit(pathlib.Path(path)).ok)

    def test_utf8_with_bom(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self.write(tmp, "a.csv", b"\xef\xbb\xbf" + f"name\r\n{ARABIC}\r\n".encode("utf-8"))
            report = cellsafe.audit(path)
            self.assertTrue(report.ok)
            self.assertEqual((report.encoding, report.bom), ("utf-8", True))

    def test_ascii_without_bom_is_fine(self):
        self.assertTrue(cellsafe.audit(b"name\r\nplain\r\n").ok)

    def test_utf16_files(self):
        text = f"name\tid\r\n{ARABIC}\t=1+1\r\n"
        for bom, codec, name in ((b"\xff\xfe", "utf-16-le", "utf-16-le"), (b"\xfe\xff", "utf-16-be", "utf-16-be")):
            with self.subTest(codec=codec):
                report = cellsafe.audit(bom + text.encode(codec))
                self.assertEqual((report.encoding, report.bom, report.delimiter), (name, True, "\t"))
                self.assertEqual(found(report), [("B2", "formula")])

    def test_fallback_encoding(self):
        data = "name\r\nCafé\r\n".encode("cp1252")
        report = cellsafe.audit(data)
        self.assertEqual([f.kind for f in report.findings], ["encoding-fallback"])
        self.assertEqual(report.encoding, "cp1252")
        hebrew = "name\r\nשלום\r\n".encode("cp1255")
        report = cellsafe.audit(hebrew, fallback_encoding="cp1255")
        self.assertEqual(report.encoding, "cp1255")
        self.assertIn("cp1255", report.findings[0].message)

    def test_undecodable_input_is_an_error_not_a_guess(self):
        with self.assertRaises(cellsafe.EncodingError):
            cellsafe.audit(b"caf\xe9\x81", fallback_encoding="cp1252")  # 0x81 is undefined in cp1252
        with self.assertRaises(ValueError):
            cellsafe.audit(b"caf\xe9", fallback_encoding="no-such-codec")

    def test_str_is_text_only_with_a_line_break(self):
        self.assertTrue(cellsafe.audit("a,b\n").ok)
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(FileNotFoundError):
                cellsafe.audit(os.path.join(tmp, "missing.csv"))

    def test_streams(self):
        self.assertEqual(found(cellsafe.audit(io.StringIO("a\n=1+1\n"))), [("A2", "formula")])
        self.assertEqual(found(cellsafe.audit(io.BytesIO(b"a\n=1+1\n"))), [("A2", "formula")])
        with self.assertRaises(TypeError):
            cellsafe.audit(42)

    def test_audit_does_not_modify_the_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = b"a\r\n=1+1\r\n00123\r\n"
            path = self.write(tmp, "a.csv", data)
            cellsafe.audit(path, policy="excel-text")
            self.assertEqual(pathlib.Path(path).read_bytes(), data)
            self.assertEqual(os.listdir(tmp), ["a.csv"])

    def test_text_report(self):
        text = cellsafe.audit("id,v\n00123,=1+1\n").format_text()
        lines = text.splitlines()
        self.assertEqual(len(lines), 4)
        self.assertIn("2 rows, 2 columns", lines[0])
        self.assertTrue(lines[1].startswith("  A2       leading-zero"))
        self.assertIn("(reported only)", lines[1])
        self.assertIn("""'=1+1' -> "'=1+1" (prefixed with an apostrophe)""", lines[2])
        self.assertEqual(lines[3], "2 finding(s) under policy 'default': leading-zero: 1, formula: 1")


if __name__ == "__main__":
    unittest.main()
