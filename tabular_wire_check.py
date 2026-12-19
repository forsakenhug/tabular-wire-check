"""Inspect the actual UTF-8 bytes and logical records of a CSV or JSONL file."""
import argparse
from collections import Counter
import csv
import io
import json
from pathlib import Path
import re
import sys

BOM = b"\xef\xbb\xbf"
MAX_BYTES = 16 * 1024 * 1024
DELIMITERS = {"comma": ",", "semicolon": ";", "tab": "\t", "pipe": "|"}
ENDING = re.compile(rb"\r\n|\r|\n")
NAMES = {b"\r\n": "CRLF", b"\n": "LF", b"\r": "CR"}


def end_name(line):
    if line.endswith("\r\n"):
        return "CRLF"
    if line.endswith("\n"):
        return "LF"
    if line.endswith("\r"):
        return "CR"
    return "EOF"


def csv_records(physical, delim):
    records = csv.reader(physical, delimiter=delim, strict=True)
    widths = Counter()
    endings = Counter()
    multiline = previous = 0
    for record in records:
        last = records.line_num
        if record:
            widths[len(record)] += 1
            endings[end_name(physical[last - 1])] += 1
            multiline += int(last > previous + 1)
        previous = last
    if not widths:
        raise ValueError("CSV has no records")
    return {"records": sum(widths.values()), "widths": dict(sorted(widths.items())),
            "record_endings": dict(endings), "multiline_records": multiline}


def select_csv(physical, choice, columns):
    if choice != "auto":
        return choice, csv_records(physical, DELIMITERS[choice])
    possible = []
    for candidate, delimiter in DELIMITERS.items():
        try:
            shape = csv_records(physical, delimiter)
        except (csv.Error, ValueError):
            continue
        widths = list(shape["widths"])
        if len(widths) == 1 and widths[0] >= 2 and (columns is None or columns == widths[0]):
            possible.append((candidate, shape))
    if len(possible) != 1:
        choices = ", ".join(x[0] for x in possible) or "none"
        raise ValueError(f"no unique rectangular delimiter (candidates: {choices}); provide --delimiter")
    return possible[0]


def duplicate_headers(physical, delimiter):
    records = csv.reader(physical, delimiter=delimiter, strict=True)
    header = next(record for record in records if record)
    positions = {}
    for column, value in enumerate(header, 1):
        positions.setdefault(value.strip().lower(), []).append(column)
    return [group for group in positions.values() if len(group) > 1]


def unexpected_constant(value):
    raise ValueError(f"{value} is not JSON")


def jsonl_records(physical):
    endings = Counter()
    for number, line in enumerate(physical, 1):
        try:
            json.loads(line, parse_constant=unexpected_constant)
        except ValueError as error:
            raise ValueError(f"JSONL line {number}: {getattr(error, 'msg', str(error))}") from error
        endings[end_name(line)] += 1
    if not endings:
        raise ValueError("JSONL has no records")
    return {"records": len(physical), "record_endings": dict(endings)}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    parser.add_argument("--format", choices=("csv", "jsonl"), help="otherwise inferred from extension")
    parser.add_argument("--delimiter", choices=("auto", *DELIMITERS), default="auto")
    parser.add_argument("--columns", type=int, help="required CSV column count")
    parser.add_argument("--unique-headers", action="store_true",
                        help="require unique CSV header names after trimming and lowercase comparison")
    parser.add_argument("--bom", choices=("required", "forbidden"), help="optional UTF-8 BOM policy")
    parser.add_argument("--newline", choices=("LF", "CRLF", "CR"), help="required logical record separator")
    args = parser.parse_args(argv)
    suffix = args.file.suffix.lower()
    mode = args.format or {".csv": "csv", ".tsv": "csv", ".jsonl": "jsonl", ".ndjson": "jsonl"}.get(suffix)
    if mode is None:
        parser.error("unknown file format; use --format")
    if args.columns is not None and args.columns < 1:
        parser.error("--columns must be positive")
    if mode == "jsonl" and (args.columns is not None or args.delimiter != "auto" or args.unique_headers):
        parser.error("--columns, --delimiter and --unique-headers are CSV-only")
    try:
        with args.file.open("rb") as stream:
            raw = stream.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            raise ValueError("file exceeds 16 MiB diagnostic limit")
        info = {"format": mode, "byte_count": len(raw), "utf8_bom": raw.startswith(BOM),
                "physical_endings": dict(Counter(NAMES[m.group()] for m in ENDING.finditer(raw)))}
        physical = io.StringIO(raw.decode("utf-8-sig"), newline="").readlines()
        if mode == "csv":
            choice = "tab" if suffix == ".tsv" and args.delimiter == "auto" else args.delimiter
            info["delimiter"], shape = select_csv(physical, choice, args.columns)
        else:
            shape = jsonl_records(physical)
        info.update(shape)
        errors = []
        if args.unique_headers:
            duplicates = duplicate_headers(physical, DELIMITERS[info["delimiter"]])
            info["duplicate_header_columns"] = duplicates
            if duplicates:
                errors.append("CSV header names are not unique")
        if args.bom is not None and info["utf8_bom"] != (args.bom == "required"):
            errors.append(f"UTF-8 BOM policy: {args.bom}")
        if args.columns is not None and set(info["widths"]) != {args.columns}:
            errors.append(f"not every CSV record has {args.columns} columns")
        if args.newline and (set(info["record_endings"]) - {args.newline, "EOF"}):
            errors.append(f"logical record separators are not all {args.newline}")
        info["policy_errors"] = errors
        print(json.dumps(info, indent=2))
        return int(bool(errors))
    except (OSError, UnicodeError, csv.Error, ValueError) as error:
        print(f"tabular-wire-check: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
