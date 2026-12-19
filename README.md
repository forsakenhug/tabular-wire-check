# Tabular Wire Check

Get evidence about a CSV or JSONL file **before** an editor or loader normalizes it. The CLI reports the original byte count, UTF-8 BOM presence, physical line endings and parsed record separators. It does not print the file's contents or modify it.

```sh
python tabular_wire_check.py report.csv --delimiter semicolon --columns 3
python tabular_wire_check.py upload.csv --delimiter comma --unique-headers
python tabular_wire_check.py events.jsonl --bom forbidden --newline LF
```

- A quoted line break inside a CSV cell is a physical newline, **not** a record separator. The JSON output shows both counts.
- CSV delimiter detection picks only a unique, rectangular multi-column result among comma, semicolon, tab and pipe. Use `--delimiter` for ambiguous, irregular or single-column formats. TSV defaults to tab.
- JSONL diagnoses a leading BOM at the byte level, then strips it for parsing so you can isolate that condition. Use `--bom forbidden` to enforce the [JSON Lines convention](https://jsonlines.org/).
- `--newline` checks record separators and does not require a newline at EOF. The report labels an unterminated final record `EOF`.
- Use `--unique-headers` before importing a CSV that maps columns by name. The first nonempty logical record is checked after trimming and lowercasing with Python; repeated empty names count too. Exit 1 reports groups of 1-based column positions, not header names. This policy is opt-in, and it does not emulate any specific importer.
- This is a UTF-8 diagnostic for files up to 16 MiB, not an encoding converter, spreadsheet importer or general format validator.

Python 3.10+, standard library only. Exit 0 for a successful inspection, 1 for a policy mismatch, 2 for invalid input/dialect.

```sh
python -m unittest -v
```
