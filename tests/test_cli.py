"""Command line interface."""

import contextlib
import io
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest

import _path

import cellsafe
from cellsafe import cli

ARABIC = "مرحبا"
RISKY = f"id,name,formula\r\n00123,{ARABIC},=1+1\r\n7,x,-5\r\n".encode("utf-8")
CLEAN = b"id,name\r\n1,Ann\r\n2,Bob\r\n"


def run(*argv):
    """Run the CLI in-process; return (status, stdout, stderr)."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            status = cli.main([str(a) for a in argv])
        except SystemExit as exc:  # argparse errors
            status = exc.code
    return status, out.getvalue(), err.getvalue()


class CliTestCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = pathlib.Path(self._tmp.name)

    def file(self, name, data):
        path = self.tmp / name
        path.write_bytes(data)
        return path


class AuditCommandTests(CliTestCase):
    def test_clean_file_exits_zero(self):
        status, out, err = run("audit", self.file("clean.csv", CLEAN))
        self.assertEqual((status, err), (0, ""))
        self.assertIn("no findings", out)

    def test_risky_file_exits_one(self):
        status, out, err = run("audit", self.file("risky.csv", RISKY))
        self.assertEqual((status, err), (1, ""))
        self.assertIn("missing-bom", out)
        self.assertIn("A2       leading-zero", out)
        self.assertIn("C2       formula", out)
        self.assertIn("3 finding(s)", out)

    def test_json_format(self):
        status, out, _ = run("audit", self.file("risky.csv", RISKY), "--format", "json")
        self.assertEqual(status, 1)
        data = json.loads(out)
        self.assertEqual(data["ok"], False)
        self.assertEqual(data["encoding"], "utf-8")
        self.assertEqual(data["counts"], {"missing-bom": 1, "leading-zero": 1, "formula": 1})
        formula = data["findings"][2]
        self.assertEqual(
            (formula["cell"], formula["row"], formula["column"], formula["value"], formula["fix"]),
            ("C2", 2, 3, "=1+1", "'=1+1"),
        )
        self.assertEqual(data["findings"][0]["cell"], None)

    def test_json_keeps_non_ascii_text(self):
        path = self.file("b.csv", f"name\n{ARABIC}‎\n".encode("utf-8"))
        status, out, _ = run("audit", path, "--format", "json", "--target", "plain")
        self.assertEqual(status, 1)
        self.assertEqual(json.loads(out)["findings"][0]["value"], ARABIC + "‎")

    def test_options(self):
        path = self.file("risky.csv", RISKY)
        status, out, _ = run("audit", path, "--policy", "strict", "--format", "json")
        self.assertEqual(json.loads(out)["counts"]["formula"], 2)  # -5 as well
        status, out, _ = run("audit", path, "--target", "plain", "--ignore", "leading-zero",
                             "--policy", "off", "--format", "json")
        self.assertEqual(json.loads(out)["counts"], {"formula": 1})
        status, out, _ = run("audit", self.file("s.csv", b"a;b\n1;=1+1\n"), "--delimiter", "semicolon")
        self.assertIn("B2", out)
        status, out, _ = run("audit", self.file("h.csv", b"1,1\n2,2\n"), "--no-header")
        self.assertEqual(status, 0)

    def test_protected_flag(self):
        fixed = self.tmp / "fixed.csv"
        run("fix", self.file("risky.csv", RISKY), "-o", fixed, "--policy", "excel-text")
        self.assertEqual(run("audit", fixed, "--policy", "excel-text")[0], 1)
        self.assertEqual(run("audit", fixed, "--policy", "excel-text", "--protected")[0], 0)

    def test_fallback_encoding(self):
        path = self.file("legacy.csv", "name\r\nשלום\r\n".encode("cp1255"))
        status, out, _ = run("audit", path, "--fallback-encoding", "cp1255", "--format", "json")
        data = json.loads(out)
        self.assertEqual((status, data["encoding"]), (1, "cp1255"))
        self.assertEqual(data["counts"], {"encoding-fallback": 1})

    def test_errors_exit_two(self):
        status, out, err = run("audit", self.tmp / "missing.csv")
        self.assertEqual((status, out), (2, ""))
        self.assertIn("cellsafe: error:", err)
        self.assertEqual(run("audit", self.file("c.csv", CLEAN), "--ignore", "nonsense")[0], 2)
        self.assertEqual(run("audit", self.file("c.csv", CLEAN), "--delimiter", "ab")[0], 2)
        self.assertEqual(run("audit", self.file("c.csv", CLEAN), "--policy", "nonsense")[0], 2)
        self.assertEqual(run("audit")[0], 2)
        self.assertEqual(run()[0], 2)


class FixCommandTests(CliTestCase):
    def test_fix_writes_a_protected_copy(self):
        source = self.file("in.csv", RISKY)
        target = self.tmp / "out.csv"
        status, out, err = run("fix", source, "-o", target)
        self.assertEqual((status, err), (0, ""))
        self.assertIn("1 cell(s) changed", out)
        self.assertIn("reported only", out)
        self.assertEqual(
            target.read_bytes(),
            b"\xef\xbb\xbf" + f"id,name,formula\r\n00123,{ARABIC},'=1+1\r\n7,x,-5\r\n".encode("utf-8"),
        )
        self.assertEqual(source.read_bytes(), RISKY)  # input untouched

    def test_fix_never_overwrites_without_force(self):
        source = self.file("in.csv", RISKY)
        target = self.file("out.csv", b"precious")
        status, out, err = run("fix", source, "-o", target)
        self.assertEqual(status, 2)
        self.assertIn("already exists", err)
        self.assertEqual(target.read_bytes(), b"precious")
        status, _, _ = run("fix", source, "-o", target, "--force")
        self.assertEqual(status, 0)
        self.assertTrue(target.read_bytes().startswith(b"\xef\xbb\xbfid,name"))

    def test_fix_never_edits_in_place(self):
        source = self.file("in.csv", RISKY)
        for extra in ([], ["--force"]):
            status, _, err = run("fix", source, "-o", source, *extra)
            self.assertEqual(status, 2)
            self.assertIn("same file", err)
        same_by_another_name = self.tmp / "sub" / ".." / "in.csv"
        (self.tmp / "sub").mkdir()
        self.assertEqual(run("fix", source, "-o", same_by_another_name, "--force")[0], 2)
        self.assertEqual(source.read_bytes(), RISKY)

    def test_output_is_required(self):
        self.assertEqual(run("fix", self.file("in.csv", RISKY))[0], 2)

    def test_policies_and_recovery(self):
        source = self.file("in.csv", RISKY)
        original = [["id", "name", "formula"], ["00123", ARABIC, "=1+1"], ["7", "x", "-5"]]
        for policy in ("default", "strict", "excel-text", "tab", "zero-width"):
            with self.subTest(policy=policy):
                target = self.tmp / f"out-{policy}.csv"
                self.assertEqual(run("fix", source, "-o", target, "--policy", policy)[0], 0)
                self.assertEqual(list(cellsafe.reader(target, policy=policy)), original)
        self.assertIn(b'"=""00123"""', (self.tmp / "out-excel-text.csv").read_bytes())
        self.assertIn(b"'-5", (self.tmp / "out-strict.csv").read_bytes())

    def test_utf16_and_sep_hint_outputs(self):
        source = self.file("in.csv", RISKY)
        target = self.tmp / "u16.csv"
        status, out, _ = run("fix", source, "-o", target, "--encoding", "utf-16")
        self.assertEqual(status, 0)
        self.assertEqual(
            target.read_bytes(),
            b"\xff\xfe" + f"id\tname\tformula\r\n00123\t{ARABIC}\t'=1+1\r\n7\tx\t-5\r\n".encode("utf-16-le"),
        )
        target = self.tmp / "semi.csv"
        run("fix", source, "-o", target, "--out-delimiter", "semicolon", "--sep-hint", "--target", "plain")
        self.assertEqual(
            target.read_bytes(),
            f"sep=;\nid;name;formula\n00123;{ARABIC};'=1+1\n7;x;-5\n".encode("utf-8"),
        )

    def test_semicolon_input_with_embedded_newline(self):
        source = self.file("in.csv", b'a;b\r\n"x\ny";+1+1\r\n')
        target = self.tmp / "out.csv"
        self.assertEqual(run("fix", source, "-o", target, "--target", "sheets")[0], 0)
        self.assertEqual(target.read_bytes(), b'a,b\r\n"x\ny","\'+1+1"\r\n')

    def test_from_policy_avoids_double_protection(self):
        source = self.file("in.csv", RISKY)
        once = self.tmp / "once.csv"
        run("fix", source, "-o", once)
        twice = self.tmp / "twice.csv"
        run("fix", once, "-o", twice)
        self.assertIn(b"''=1+1", twice.read_bytes())  # protected twice: documented behaviour
        again = self.tmp / "again.csv"
        run("fix", once, "-o", again, "--from-policy", "default", "--policy", "excel-text")
        self.assertIn(b",'=1+1\r\n", again.read_bytes())
        self.assertIn(b'"=""00123"""', again.read_bytes())

    def test_digits_and_bidi_options(self):
        source = self.file("in.csv", "n,t\n١٢٣,a‎b\n".encode("utf-8"))
        target = self.tmp / "out.csv"
        run("fix", source, "-o", target, "--digits", "ascii", "--bidi", "strip", "--target", "plain")
        self.assertEqual(target.read_bytes(), b"n,t\n123,ab\n")

    def test_legacy_input_is_converted_to_utf8(self):
        source = self.file("in.csv", "name\r\nCafé\r\n".encode("cp1252"))
        target = self.tmp / "out.csv"
        status, out, _ = run("fix", source, "-o", target)
        self.assertEqual(status, 0)
        self.assertIn("decoded as cp1252", out)
        self.assertEqual(target.read_bytes(), b"\xef\xbb\xbf" + "name\r\nCafé\r\n".encode("utf-8"))

    def test_missing_input(self):
        status, _, err = run("fix", self.tmp / "missing.csv", "-o", self.tmp / "out.csv")
        self.assertEqual(status, 2)
        self.assertFalse((self.tmp / "out.csv").exists())


class ExplainCommandTests(CliTestCase):
    def test_kinds_lists_everything(self):
        status, out, _ = run("kinds")
        self.assertEqual(status, 0)
        for name in cellsafe.KINDS:
            self.assertIn(name, out)
        for name in cellsafe.POLICIES:
            self.assertIn(name, out)

    def test_explain_every_kind(self):
        for name, kind in cellsafe.KINDS.items():
            with self.subTest(kind=name):
                status, out, _ = run("explain", name)
                self.assertEqual(status, 0)
                self.assertTrue(out.startswith(name))
                self.assertIn(kind.summary.split()[0], out)

    def test_explain_unknown_kind(self):
        status, out, err = run("explain", "gremlins")
        self.assertEqual((status, out), (2, ""))
        self.assertIn("cellsafe kinds", err)

    def test_version(self):
        status, out, _ = run("--version")
        self.assertEqual((status, out.strip()), (0, f"cellsafe {cellsafe.__version__}"))


class ModuleEntryPointTests(CliTestCase):
    def test_python_dash_m(self):
        path = self.file("risky.csv", RISKY)
        env = dict(os.environ, PYTHONPATH=str(_path.SRC), PYTHONIOENCODING="utf-8")
        result = subprocess.run(
            [sys.executable, "-m", "cellsafe", "audit", str(path), "--format", "json"],
            capture_output=True, env=env, timeout=120,
        )
        self.assertEqual(result.returncode, 1, result.stderr)
        data = json.loads(result.stdout.decode("utf-8"))
        self.assertEqual(data["findings"][2]["fix"], "'=1+1")

    def test_output_survives_a_narrow_console_encoding(self):
        path = self.file("b.csv", f"name\n{ARABIC}‎\n".encode("utf-8"))
        env = dict(os.environ, PYTHONPATH=str(_path.SRC), PYTHONIOENCODING="ascii")
        result = subprocess.run(
            [sys.executable, "-m", "cellsafe", "audit", str(path), "--target", "plain"],
            capture_output=True, env=env, timeout=120,
        )
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn(b"bidi-control", result.stdout)

    def test_redirected_json_is_utf8_whatever_the_console_encoding(self):
        # With a cp1252 stream (Windows, redirected) the JSON held cp1252
        # bytes or backslash escapes that are not valid JSON.
        path = self.file("h.csv", "name,note\r\n=שלום,=café \U0001F600\r\n".encode("utf-8"))
        env = dict(os.environ, PYTHONPATH=str(_path.SRC), PYTHONIOENCODING="cp1252")
        result = subprocess.run(
            [sys.executable, "-m", "cellsafe", "audit", str(path), "--format", "json"],
            capture_output=True, env=env, timeout=120,
        )
        self.assertEqual(result.returncode, 1, result.stderr)
        text = json.dumps(json.loads(result.stdout.decode("utf-8")), ensure_ascii=False)
        self.assertIn("שלום", text)
        self.assertIn("\U0001F600", text)


class FirstCellTests(unittest.TestCase):
    def test_leading_feff_in_data_survives_without_a_bom(self):
        bom = "﻿"
        for target in ("plain", "sheets", "excel"):
            with self.subTest(target=target):
                data = cellsafe.dumpb([[bom + "id", "x"], ["1", "2"]], target=target)
                rows = list(cellsafe.reader(data, target=target))
                self.assertEqual(rows[0][0], bom + "id")


if __name__ == "__main__":
    unittest.main()
