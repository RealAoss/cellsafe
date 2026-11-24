"""Writer, DictWriter, dumps/dumpb and reader: bytes, structure, encodings."""

import codecs
import csv
import io
import os
import pathlib
import tempfile
import unittest

import _path  # noqa: F401

import cellsafe

ARABIC = "مرحبا بالعالم"
HEBREW = "שלום עולם"
CYRILLIC = "Привет, мир"
ACCENTED = "Crème brûlée"

TEXT_ROWS = [["lang", "text"], ["ar", ARABIC], ["he", HEBREW], ["ru", CYRILLIC], ["fr", ACCENTED]]


class EncodingTests(unittest.TestCase):
    def test_excel_target_writes_utf8_bom(self):
        data = cellsafe.dumpb(TEXT_ROWS)
        self.assertTrue(data.startswith(codecs.BOM_UTF8))
        self.assertEqual(data.count(codecs.BOM_UTF8), 1)
        body = data[len(codecs.BOM_UTF8):].decode("utf-8")
        self.assertEqual(list(csv.reader(io.StringIO(body, newline=""))), TEXT_ROWS)
        self.assertIn(ARABIC.encode("utf-8"), data)
        self.assertIn(HEBREW.encode("utf-8"), data)
        self.assertIn(CYRILLIC.encode("utf-8"), data)

    def test_exact_bytes(self):
        self.assertEqual(
            cellsafe.dumpb([["a", "é"], ["=1+1", "א"]]),
            b"\xef\xbb\xbfa,\xc3\xa9\r\n'=1+1,\xd7\x90\r\n",
        )

    def test_other_targets_have_no_bom(self):
        for target in ("sheets", "libreoffice", "plain"):
            with self.subTest(target=target):
                data = cellsafe.dumpb(TEXT_ROWS, target=target)
                self.assertFalse(data.startswith(codecs.BOM_UTF8))
                self.assertEqual(data.decode("utf-8").replace("\r\n", "\n").splitlines()[1], "ar," + ARABIC)

    def test_line_endings_per_target(self):
        self.assertEqual(cellsafe.dumps([["a"], ["b"]], target="excel"), "a\r\nb\r\n")
        self.assertEqual(cellsafe.dumps([["a"], ["b"]], target="sheets"), "a\r\nb\r\n")
        self.assertEqual(cellsafe.dumps([["a"], ["b"]], target="libreoffice"), "a\r\nb\r\n")
        self.assertEqual(cellsafe.dumps([["a"], ["b"]], target="plain"), "a\nb\n")
        self.assertEqual(cellsafe.dumps([["a"], ["b"]], lineterminator="\n"), "a\nb\n")

    def test_utf16_is_little_endian_with_bom_and_tabs(self):
        data = cellsafe.dumpb([["a", "א"], ["00123", "x"]], encoding="utf-16")
        self.assertEqual(data[:2], codecs.BOM_UTF16_LE)
        self.assertEqual(data[:2], b"\xff\xfe")
        self.assertEqual(
            data,
            b"\xff\xfe" + "a\tא\r\n00123\tx\r\n".encode("utf-16-le"),
        )
        self.assertEqual(data[2:6], b"a\x00\t\x00")
        # exactly one mark
        self.assertEqual(data.decode("utf-16-le").count("﻿"), 1)

    def test_utf16_delimiter_can_be_overridden(self):
        data = cellsafe.dumpb([["a", "b"]], encoding="utf-16", delimiter=";")
        self.assertEqual(data, b"\xff\xfe" + "a;b\r\n".encode("utf-16-le"))

    def test_text_stream_gets_no_bom(self):
        buffer = io.StringIO(newline="")
        w = cellsafe.writer(buffer)
        w.writerow(["a", ARABIC])
        self.assertIsNone(w.encoding)
        self.assertEqual(buffer.getvalue(), f"a,{ARABIC}\r\n")
        self.assertNotIn("﻿", cellsafe.dumps(TEXT_ROWS))

    def test_unknown_target(self):
        with self.assertRaises(ValueError):
            cellsafe.dumps([["a"]], target="lotus")


class FileTests(unittest.TestCase):
    def test_write_to_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "out.csv")
            with cellsafe.writer(path) as w:
                w.writerow(["name", "value"])
                w.writerows([[ARABIC, "=1+1"], [HEBREW, "-5"]])
            data = pathlib.Path(path).read_bytes()
            self.assertTrue(data.startswith(b"\xef\xbb\xbf"))
            self.assertEqual(
                data[3:].decode("utf-8"),
                f"name,value\r\n{ARABIC},'=1+1\r\n{HEBREW},-5\r\n",
            )
            self.assertEqual(
                list(cellsafe.reader(path)),
                [["name", "value"], [ARABIC, "=1+1"], [HEBREW, "-5"]],
            )

    def test_write_to_pathlib_path_utf16(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "out.csv"
            rows = [["name", "id"], [CYRILLIC, "00123"], ["x", "a\tb"]]
            w = cellsafe.writer(path, encoding="utf-16", policy="excel-text")
            w.writerows(rows)
            w.close()
            data = path.read_bytes()
            self.assertEqual(data[:2], b"\xff\xfe")
            self.assertIn(CYRILLIC.encode("utf-16-le"), data)
            # reader: BOM detected, tab delimiter assumed for UTF-16
            self.assertEqual(list(cellsafe.reader(path, policy="excel-text")), rows)

    def test_binary_stream_is_not_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "out.csv")
            with open(path, "wb") as handle:
                w = cellsafe.writer(handle, target="excel")
                w.writerow(["a", ACCENTED])
                w.close()
                self.assertFalse(handle.closed)
                handle.write(b"tail")
            self.assertEqual(
                pathlib.Path(path).read_bytes(),
                b"\xef\xbb\xbf" + f"a,{ACCENTED}\r\n".encode("utf-8") + b"tail",
            )

    def test_bytesio_survives_a_forgotten_close(self):
        buffer = io.BytesIO()
        cellsafe.writer(buffer).writerow(["a", "b"])
        self.assertFalse(buffer.closed)
        self.assertEqual(buffer.getvalue(), b"\xef\xbb\xbfa,b\r\n")

    def test_reader_fallback_encoding(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "legacy.csv")
            pathlib.Path(path).write_bytes("name\r\nCafé\r\n".encode("cp1252"))
            self.assertEqual(list(cellsafe.reader(path)), [["name"], ["Café"]])
            pathlib.Path(path).write_bytes("name\r\nשלום\r\n".encode("cp1255"))
            self.assertEqual(
                list(cellsafe.reader(path, fallback_encoding="cp1255")),
                [["name"], ["שלום"]],
            )
            self.assertEqual(
                list(cellsafe.reader(path, encoding="cp1255")),
                [["name"], ["שלום"]],
            )

    def test_reader_rejects_undecodable_input(self):
        with self.assertRaises(cellsafe.EncodingError):
            list(cellsafe.reader(b"\xff\xfe\x00", fallback_encoding="ascii"))  # odd-length UTF-16
        with self.assertRaises(cellsafe.EncodingError):
            list(cellsafe.reader(b"caf\xe9", fallback_encoding="ascii"))


class StructureTests(unittest.TestCase):
    def test_embedded_newlines_quotes_and_separators(self):
        rows = [
            ["id", "note"],
            ["1", "line one\nline two"],
            ["2", "windows\r\nbreak"],
            ["3", 'she said "hi"'],
            ["4", "a,b;c\td"],
            ["5", "bare\rreturn"],
            ["6", ""],
        ]
        for target in cellsafe.TARGETS:
            for delimiter in (",", ";", "\t"):
                with self.subTest(target=target, delimiter=delimiter):
                    text = cellsafe.dumps(rows, target=target, delimiter=delimiter)
                    parsed = list(csv.reader(io.StringIO(text, newline=""), delimiter=delimiter))
                    self.assertEqual(parsed, rows)

    def test_quoting_is_what_rfc4180_asks_for(self):
        self.assertEqual(
            cellsafe.dumps([["a,b", 'q"q', "x\ny", "plain"]]),
            '"a,b","q""q","x\ny","plain"\r\n',
        )
        self.assertEqual(cellsafe.dumps([["a,b", 'q"q', "plain"]]), '"a,b","q""q",plain\r\n')

    def test_record_terminators_are_consistent(self):
        text = cellsafe.dumps([["a", "x\ny"], ["b", "z"], ["c", "w\r\nv"]])
        # outside quoted cells every record ends with CRLF
        stripped = text.replace('"x\ny"', "X").replace('"w\r\nv"', "W")
        self.assertEqual(stripped, '"a",X\r\nb,z\r\n"c",W\r\n')

    def test_sep_hint(self):
        self.assertEqual(
            cellsafe.dumps([["a", "b"], ["1", "2"]], delimiter=";", sep_hint=True),
            "sep=;\r\na;b\r\n1;2\r\n",
        )
        data = cellsafe.dumpb([["a", "b"]], sep_hint=True)
        self.assertEqual(data, b"\xef\xbb\xbfsep=,\r\na,b\r\n")

    def test_reader_honours_sep_hint(self):
        rows = [["a", "b,c"], ["=1+1", "00123"]]
        data = cellsafe.dumpb(rows, delimiter=";", sep_hint=True, policy="excel-text")
        self.assertEqual(list(cellsafe.reader(data, policy="excel-text")), rows)

    def test_reader_accepts_streams_and_lines(self):
        text = cellsafe.dumps([["a", "=1+1"], ["b", "x\ny"]])
        expected = [["a", "=1+1"], ["b", "x\ny"]]
        self.assertEqual(list(cellsafe.reader(io.StringIO(text, newline=""))), expected)
        self.assertEqual(list(cellsafe.reader(text.splitlines(keepends=True))), expected)
        self.assertEqual(list(cellsafe.reader(io.BytesIO(text.encode("utf-8")))), expected)

    def test_csv_format_parameters_pass_through(self):
        self.assertEqual(
            cellsafe.dumps([["a", "=1+1", 5]], quoting=csv.QUOTE_ALL),
            '"a","\'=1+1","5"\r\n',
        )
        self.assertEqual(
            cellsafe.dumps([["a", -5, 1.5, "-5"]], quoting=csv.QUOTE_NONNUMERIC),
            '"a",-5,1.5,"-5"\r\n',
        )
        self.assertEqual(cellsafe.dumps([["it's", "b"]], quotechar="'"), "'it''s',b\r\n")

    def test_python_values_are_written_like_csv_writer(self):
        row = ["text", 5, -5, 1.5, None, True, 1e-7]
        expected = io.StringIO(newline="")
        csv.writer(expected).writerow(row)
        self.assertEqual(cellsafe.dumps([row]), expected.getvalue())

    def test_findings_are_collected_while_writing(self):
        buffer = io.StringIO(newline="")
        w = cellsafe.writer(buffer)
        w.writerow(["id", "formula"])
        w.writerow(["00123", "=1+1"])
        w.writerow(["only one cell"])
        found = [(f.cell, f.kind, f.fix) for f in w.findings]
        self.assertEqual(
            found,
            [("A2", "leading-zero", None), ("B2", "formula", "'=1+1"), (None, "ragged-row", None)],
        )
        self.assertEqual(w.findings[2].row, 3)
        self.assertEqual(w.changed, 1)
        self.assertEqual(w.rows, 3)


class DictWriterTests(unittest.TestCase):
    def test_dictwriter(self):
        buffer = io.StringIO(newline="")
        w = cellsafe.DictWriter(buffer, ["id", "name", "formula"], policy="excel-text")
        w.writeheader()
        w.writerow({"id": "007", "name": HEBREW, "formula": "=SUM(A1:A2)"})
        w.writerows([{"id": "8", "name": "x"}])
        w.close()
        self.assertEqual(
            buffer.getvalue(),
            f'id,name,formula\r\n"=""007""",{HEBREW},\'=SUM(A1:A2)\r\n8,x,\r\n',
        )
        self.assertEqual([f.kind for f in w.findings], ["leading-zero", "formula"])
        rows = list(csv.DictReader(io.StringIO(buffer.getvalue(), newline="")))
        self.assertEqual(cellsafe.unprotect(rows[0]["id"], "excel-text"), "007")

    def test_extras_and_restval(self):
        buffer = io.StringIO(newline="")
        w = cellsafe.DictWriter(buffer, ["a", "b"], restval="-")
        with self.assertRaises(ValueError):
            w.writerow({"a": 1, "c": 2})
        w.writerow({"a": 1})
        # the restval goes through the policy like any other cell
        self.assertEqual(buffer.getvalue(), "1,'-\r\n")
        buffer = io.StringIO(newline="")
        w = cellsafe.DictWriter(buffer, ["a"], extrasaction="ignore")
        w.writerow({"a": 1, "c": 2})
        self.assertEqual(buffer.getvalue(), "1\r\n")
        with self.assertRaises(ValueError):
            cellsafe.DictWriter(buffer, ["a"], extrasaction="explode")

    def test_dictwriter_to_path_as_context_manager(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "d.csv")
            with cellsafe.DictWriter(path, ["k"], target="plain") as w:
                w.writeheader()
                w.writerow({"k": ARABIC})
            self.assertEqual(pathlib.Path(path).read_bytes(), f"k\n{ARABIC}\n".encode("utf-8"))


if __name__ == "__main__":
    unittest.main()
