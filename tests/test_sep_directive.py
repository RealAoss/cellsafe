"""A first cell that looks like a ``sep=`` line must survive the round trip (0.1.1)."""

import codecs
import csv
import io
import os
import tempfile
import unittest

import _path  # noqa: F401

import cellsafe

HINT_LIKE = ["sep=;", "sep=,", "Sep= ;", "SEP=\t", " sep=;", "sep=|x"]
ROUND_TRIP = ["sep=;", "sep=,", "Sep= ;"]
ENCODINGS = ("utf-8-sig", "utf-16")


def first_line(data: bytes, encoding: str) -> str:
    text = data.decode("utf-16-le" if encoding == "utf-16" else "utf-8")
    return text.lstrip("﻿").splitlines()[0]


class WriterRoundTripTests(unittest.TestCase):
    def test_round_trip_every_policy_target_and_encoding(self):
        for policy in cellsafe.POLICIES:
            for target in cellsafe.TARGETS:
                for encoding in ENCODINGS:
                    for value in ROUND_TRIP:
                        for rows in ([[value]], [[value], ["a;b"]], [[value, "x"], ["1", "2"]]):
                            with self.subTest(policy=policy, target=target, encoding=encoding, rows=rows):
                                data = cellsafe.dumpb(rows, policy=policy, target=target, encoding=encoding)
                                self.assertFalse(first_line(data, encoding).lower().startswith("sep="))
                                back = list(cellsafe.reader(data, policy=policy, target=target))
                                self.assertEqual(back, rows)

    def test_reported_example(self):
        data = cellsafe.dumpb([["sep=;"], ["a;b"]])
        self.assertEqual(data, codecs.BOM_UTF8 + b'"sep=;"\r\na;b\r\n')
        self.assertEqual(list(cellsafe.reader(data)), [["sep=;"], ["a;b"]])
        data16 = cellsafe.dumpb([["sep=,"]], encoding="utf-16")
        self.assertEqual(list(cellsafe.reader(data16)), [["sep=,"]])

    def test_every_hint_like_value_is_quoted(self):
        for value in HINT_LIKE:
            with self.subTest(value=value):
                text = cellsafe.dumps([[value, "b"]], target="plain")
                self.assertTrue(text.startswith('"'))
                self.assertEqual(list(csv.reader(io.StringIO(text, newline=""))), [[value, "b"]])
                self.assertEqual(list(cellsafe.reader(io.StringIO(text, newline=""))), [[value, "b"]])

    def test_text_stream_path_and_dictwriter(self):
        buffer = io.StringIO(newline="")
        with cellsafe.writer(buffer, target="plain") as w:
            w.writerows([["sep=;", "x"], ["1", "2"]])
        self.assertEqual(buffer.getvalue(), '"sep=;",x\n1,2\n')

        buffer = io.StringIO(newline="")
        dw = cellsafe.DictWriter(buffer, ["sep=,", "b"], target="plain")
        dw.writeheader()
        dw.writerow({"sep=,": "1", "b": "2"})
        self.assertEqual(buffer.getvalue(), '"sep=,",b\n1,2\n')

        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "out.csv")
            with cellsafe.writer(path, delimiter=";") as w:
                w.writerows([["sep=;", "a;b"], ["c", "d"]])
            with open(path, "rb") as handle:
                self.assertEqual(handle.read(), codecs.BOM_UTF8 + b'"sep=;";"a;b"\r\nc;d\r\n')
            self.assertEqual(list(cellsafe.reader(path, delimiter=";")), [["sep=;", "a;b"], ["c", "d"]])

    def test_line_break_and_quoting_options(self):
        self.assertEqual(cellsafe.dumps([["sep=;", "a\nb"]], target="plain"), '"sep=;","a\nb"\n')
        self.assertEqual(
            cellsafe.dumps([["sep=;", "x"]], target="plain", quoting=csv.QUOTE_ALL), '"sep=;","x"\n'
        )
        self.assertEqual(
            cellsafe.dumps([["sep=;", 5]], target="plain", quoting=csv.QUOTE_NONNUMERIC), '"sep=;",5\n'
        )
        with self.assertRaises(csv.Error):
            cellsafe.dumps([["sep=;"]], quoting=csv.QUOTE_NONE, escapechar="\\")

    def test_findings(self):
        w = cellsafe.writer(io.StringIO(newline=""))
        w.writerow(["Sep= ;", "x"])
        self.assertEqual([(f.kind, f.cell, f.value, f.fix) for f in w.findings],
                         [("sep-directive", "A1", "Sep= ;", None)])
        self.assertEqual(w.changed, 0)
        w = cellsafe.writer(io.StringIO(newline=""), policy=cellsafe.resolve_policy(ignore={"sep-directive"}))
        w.writerow(["sep=;"])
        self.assertEqual(w.findings, [])


class LeftAloneTests(unittest.TestCase):
    def test_later_row_or_column_is_not_quoted(self):
        # ("sep=," would be quoted anyway by the csv module: it holds the delimiter)
        self.assertEqual(
            cellsafe.dumps([["a", "sep=;"], ["Sep= ;", "b"]], target="plain"),
            "a,sep=;\nSep= ;,b\n",
        )
        w = cellsafe.writer(io.StringIO(newline=""))
        w.writerows([["a", "sep=;"], ["sep=;", "b"]])
        self.assertEqual(w.findings, [])
        for encoding in ENCODINGS:
            rows = [["a", "sep=;"], ["sep=,", "b"], ["SEP=\t", "c"]]
            with self.subTest(encoding=encoding):
                self.assertEqual(list(cellsafe.reader(cellsafe.dumpb(rows, encoding=encoding))), rows)

    def test_own_sep_hint_still_works(self):
        rows = [["sep=,", "x"], ["1", "2"]]
        text = cellsafe.dumps(rows, delimiter=";", sep_hint=True, target="plain")
        self.assertEqual(text, "sep=;\nsep=,;x\n1;2\n")  # data starts on line 2: not quoted
        self.assertEqual(list(cellsafe.reader(io.StringIO(text, newline=""))), rows)
        for encoding in ENCODINGS:
            with self.subTest(encoding=encoding):
                data = cellsafe.dumpb(rows, encoding=encoding, sep_hint=True)
                self.assertTrue(first_line(data, encoding).startswith("sep="))
                self.assertEqual(list(cellsafe.reader(data)), rows)


class AuditTests(unittest.TestCase):
    def test_audit_reports_hint_like_first_line_it_reads_as_data(self):
        for text in ("SEP=;\na\n", "Sep= ;\na\n", " sep=;\na\n", "sep=;,x\na,b\n"):
            with self.subTest(text=text):
                report = cellsafe.audit(text)
                kinds = [(f.kind, f.cell) for f in report.findings if f.kind == "sep-directive"]
                self.assertEqual(kinds, [("sep-directive", "A1")])

    def test_audit_does_not_report_hint_or_quoted_cell(self):
        self.assertNotIn("sep-directive", cellsafe.audit("sep=;\na;b\n").counts())
        self.assertNotIn("sep-directive", cellsafe.audit(cellsafe.dumpb([["sep=;"], ["a"]])).counts())
        self.assertNotIn("sep-directive", cellsafe.audit("a,sep=;\nsep=,,b\n").counts())
        self.assertNotIn(
            "sep-directive",
            cellsafe.audit("SEP=;\na\n", policy=cellsafe.resolve_policy(ignore={"sep-directive"})).counts(),
        )

    def test_kind_is_catalogued(self):
        kind = cellsafe.KINDS["sep-directive"]
        self.assertEqual(kind.scope, "file")
        self.assertIn("sep=", kind.explanation)


if __name__ == "__main__":
    unittest.main()
