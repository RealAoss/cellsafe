"""The README examples are executed, and the docs are checked against the code."""

import doctest
import re
import unittest

import _path

import cellsafe

README = _path.ROOT / "README.md"


class ReadmeTests(unittest.TestCase):
    def test_examples_run(self):
        result = doctest.testfile(
            str(README),
            module_relative=False,
            encoding="utf-8",
            verbose=False,  # otherwise "unittest -v" makes doctest verbose too
            # CRLF record endings print as line breaks; treat them as such
            optionflags=doctest.NORMALIZE_WHITESPACE,
        )
        self.assertGreater(result.attempted, 20, "README examples were not found")
        self.assertEqual(result.failed, 0)

    def test_every_kind_and_policy_is_documented(self):
        text = README.read_text(encoding="utf-8")
        for name in list(cellsafe.KINDS) + list(cellsafe.POLICIES) + list(cellsafe.TARGETS):
            with self.subTest(name=name):
                self.assertIn(f"`{name}`", text)

    def test_readme_is_honest_about_testing(self):
        text = README.read_text(encoding="utf-8")
        self.assertIn("not tested", text.lower())
        self.assertIn("pip install cellsafe", text)   # published on PyPI since 0.1.2

    def test_versions_agree(self):
        pyproject = (_path.ROOT / "pyproject.toml").read_text(encoding="utf-8")
        match = re.search(r'^version = "([^"]+)"', pyproject, re.MULTILINE)
        self.assertIsNotNone(match)
        self.assertEqual(match.group(1), cellsafe.__version__)
        changelog = (_path.ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
        self.assertIn(f"## {cellsafe.__version__}", changelog)


if __name__ == "__main__":
    unittest.main()
