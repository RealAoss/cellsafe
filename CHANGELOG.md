# Changelog

All notable changes to this project are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[semantic versioning](https://semver.org/).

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
