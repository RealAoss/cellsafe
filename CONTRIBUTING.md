# Contributing to cellsafe

Thank you for considering a contribution. This is a small project with a
narrow goal: CSV files that spreadsheet programs open without damaging or
misusing the data.

## Most useful contributions

1. **Observations from real spreadsheet programs.** The rules in cellsafe
   come from documentation and public reports; none were verified against a
   running program when the package was written. If you can open a file in
   Excel, LibreOffice Calc or Google Sheets and report what happened, that
   is worth more than code. Please include:
   - the program, its version, the operating system and the regional
     settings (language, list separator, date order);
   - how the file was opened (double click, File > Open, an import dialog
     and its settings);
   - the exact bytes of the file (a short Python expression that writes it
     is ideal) and what each cell showed and contained afterwards.
2. **Corrections** to anything in the README's "well established" and "less
   sure" lists, with a source.
3. **New risk kinds** for conversions that are not covered (see "Limits" in
   the README).

## Ground rules

- Standard library only. No runtime or test dependencies.
- Python 3.10 or later.
- Say what is known and what is not. A rule that rests on a report rather
  than on a test against the real program must be described that way.
- Test payloads for formula injection must be inert textbook examples such
  as `=1+1`, `=SUM(A1:A2)`, `+1+1` or `@SUM(1)`. Do not add payloads that
  run commands, use DDE or fetch external content, not even as test data.
- No real personal data in tests or examples: no real card numbers, phone
  numbers, account numbers or names.

## Development

```
git clone https://github.com/RealAoss/cellsafe
cd cellsafe
python -m unittest discover -s tests -v
```

The tests add `src/` to the import path themselves, so nothing needs to be
installed. They use only temporary directories and no network.

## Changing behaviour

- Every risk kind needs positive and negative tests in
  `tests/test_detect.py`, an entry in `src/cellsafe/_kinds.py` (this is what
  `cellsafe explain` prints) and a row in the README.
- Every protection strategy must be reversible, and the round-trip tests in
  `tests/test_protect.py` must cover it, including values that already start
  with the characters the strategy adds. The argument for why reversal is
  unambiguous is written at the top of `src/cellsafe/_protect.py`; keep it
  true.
- README examples are executed by `tests/test_readme.py`. Leave a blank line
  between the last output line of an example and the closing code fence.
- Add a line to `CHANGELOG.md`.

## Style

Plain English, no emojis, no marketing language, no numbers that were not
measured.

## Licence

By contributing you agree that your contribution is released under the MIT
licence of the project.
