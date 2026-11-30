# Changelog

All notable changes to this project are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[semantic versioning](https://semver.org/).

## 0.1.3 - 2026-11-30

Bug fixes.

- The CLI writes UTF-8. On Windows, redirected output used the ANSI code
  page, so `cellsafe audit --format json > out.json` could hold cp1252 bytes
  or backslash escapes, neither of which is valid JSON, and text output showed
  Hebrew or Arabic as backslash escapes.
- A first cell that starts with U+FEFF is quoted when the file gets no byte
  order mark of its own (`plain` and `sheets` targets). Reading the file back
  took that character for the file's BOM and dropped it. This happens when the
  source was read with `utf-8` instead of `utf-8-sig`.
- Package metadata lists Python 3.10 to 3.14; CI tests all five.

## 0.1.2 - 2026-11-30

Published on PyPI: `pip install cellsafe`. No code changes; this release adds the
workflow that builds the package and uploads it from GitHub releases.

## 0.1.1 - 2026-11-29

### Fixed

- A first cell that looks like a `sep=` hint line (`sep=;`, `sep=,`,
  `SEP=` plus a tab, in any letter case, with or without leading spaces) was
  written unquoted, so the first line of the file began with `sep=`.
  `cellsafe.reader` then took that line for a separator hint: the row was
  dropped and the rest of the file was split on the wrong delimiter (with
  `encoding="utf-16"`, `[["sep=,"]]` read back as `[]`). Excel reads a first
  line of this form as a separator directive as well (a widely reported
  Excel convention, not verified here). The writer now quotes such a first
  cell under every policy, so the line starts with the quote character; the
  value is unchanged and reads back as written. Cells in later rows or
  columns, and files where the writer adds its own hint (`sep_hint=True`),
  are written as before. With `quoting=csv.QUOTE_NONE` such a first cell
  raises `csv.Error` instead of being written in a form that loses it.

### Added

- Risk kind `sep-directive` (file level): reported by the writer when it
  quotes such a cell, and by `audit` for a first line that starts with
  `sep=` but is not a hint line cellsafe accepts (such as `SEP=;`).
  Documented in the README and in `cellsafe explain sep-directive`.

## 0.1.0 - 2026-11-24

First release.

### Added

- `cellsafe.writer`, `cellsafe.DictWriter`, `cellsafe.dumps` and
  `cellsafe.dumpb`, wrapping the standard `csv` module, with the targets
  `excel`, `sheets`, `libreoffice` and `plain`.
- Formula neutralisation with an apostrophe prefix (default, the OWASP
  recommendation) or a tab prefix; plain signed numbers are left alone unless
  the `strict` policy is used.
- UTF-8 with byte order mark by default for the `excel` target; UTF-16 LE
  with byte order mark and tab separator as the alternative; optional `sep=`
  hint line.
- `cellsafe.risks` and `cellsafe.audit`: detection of the kinds `formula`,
  `precision-loss`, `scientific-display`, `leading-zero`, `plus-sign`,
  `date-like`, `locale-date`, `exponent`, `boolean`, `leading-apostrophe`,
  `non-ascii-digits`, `bidi-control`, and for files `missing-bom`,
  `encoding-fallback`, `mixed-line-endings`, `ragged-row`, `empty-header`,
  `duplicate-header`.
- Policies `default`, `strict`, `excel-text`, `tab`, `zero-width`, `off`,
  and `cellsafe.Policy` for custom combinations, including ASCII digit
  normalisation and bidi control stripping.
- `cellsafe.reader` and `cellsafe.unprotect`, which reverse the protection.
- Command line: `cellsafe audit`, `fix`, `explain`, `kinds`.

### Known limits

- Behaviour in real Excel, Google Sheets and LibreOffice was not tested; the
  rules follow documented and reported behaviour. See the README.
