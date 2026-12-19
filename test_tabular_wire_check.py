import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

CLI = Path(__file__).with_name("tabular_wire_check.py")
BOM = b"\xef\xbb\xbf"


class WireTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def run_cli(self, name, content, *options):
        path = self.root / name
        path.write_bytes(content)
        result = subprocess.run([sys.executable, str(CLI), str(path), *options],
                                capture_output=True, text=True, check=False)
        self.assertEqual(path.read_bytes(), content)
        return result

    def test_raw_bom_and_crlf_differ_even_when_decoded_text_matches(self):
        lf = b"item,total\ncoffee,7\n"
        crlf = BOM + lf.replace(b"\n", b"\r\n")
        self.assertEqual(lf.decode("utf-8-sig"), crlf.decode("utf-8-sig").replace("\r\n", "\n"))
        a, b = (json.loads(self.run_cli("costs.csv", data).stdout) for data in (lf, crlf))
        self.assertFalse(a["utf8_bom"])
        self.assertTrue(b["utf8_bom"])
        self.assertEqual(a["physical_endings"], {"LF": 2})
        self.assertEqual(b["physical_endings"], {"CRLF": 2})

    def test_csv_quoted_multiline_does_not_look_like_a_record_separator(self):
        result = self.run_cli("notes.csv", b'id;note\r\n1;"hello\nworld"\r\n2;"ok"', "--newline", "CRLF")
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report["delimiter"], "semicolon")
        self.assertEqual(report["physical_endings"], {"CRLF": 2, "LF": 1})
        self.assertEqual(report["record_endings"], {"CRLF": 2, "EOF": 1})
        self.assertEqual(report["records"], 3)
        self.assertEqual(report["multiline_records"], 1)

    def test_ambiguous_csv_requires_an_explicit_dialect(self):
        content = b"id;name,value\n1;coffee,5\n"
        self.assertEqual(self.run_cli("ambiguous.csv", content).returncode, 2)
        self.assertEqual(self.run_cli("ambiguous.csv", content, "--delimiter", "semicolon").returncode, 0)

    def test_jsonl_bom_is_detectable_without_confusing_record_counts(self):
        raw = BOM + b'{"a":1}\n{"b":2}\n'
        result = self.run_cli("sample.jsonl", raw, "--bom", "forbidden")
        self.assertEqual(result.returncode, 1, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report["records"], 2)
        self.assertTrue(report["utf8_bom"])
        self.assertEqual(self.run_cli("sample.jsonl", raw[3:], "--bom", "forbidden").returncode, 0)

    def test_invalid_jsonl_reports_logical_line_without_printing_contents(self):
        result = self.run_cli("sample.jsonl", b'{"a":1}\r\n\r\n{"bad":NaN}\n')
        self.assertEqual(result.returncode, 2)
        self.assertIn("JSONL line 2", result.stderr)
        nan = self.run_cli("sample.jsonl", b'{"bad":NaN}\n')
        self.assertEqual(nan.returncode, 2)
        self.assertIn("JSONL line 1", nan.stderr)

    def test_duplicate_csv_headers_report_positions_not_names(self):
        content = BOM + b'who," Amount ",amount,,"",id\r\nA,1,2,,,7\r\n'
        options = ("--delimiter", "comma", "--unique-headers")
        result = self.run_cli("import.csv", content, *options)
        self.assertEqual(result.returncode, 1, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report["duplicate_header_columns"], [[2, 3], [4, 5]])
        self.assertNotIn("Amount", result.stdout)
        self.assertEqual(self.run_cli("import.csv", content, "--delimiter", "comma").returncode, 0)

    def test_only_first_logical_record_is_checked(self):
        result = self.run_cli("notes.csv", b'\n"first\nfield";last\r\nsame;same\r\n',
                              "--delimiter", "semicolon", "--unique-headers")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["duplicate_header_columns"], [])

    def test_quoted_separator_in_header_and_auto_dialect(self):
        result = self.run_cli("same.csv", b'"city, state"," CITY, STATE "\r\nA,B\r\n',
                              "--unique-headers")
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(json.loads(result.stdout)["duplicate_header_columns"], [[1, 2]])

    def test_duplicate_header_policy_is_csv_only(self):
        result = self.run_cli("unsupported.jsonl", b'{"a":1}\n', "--unique-headers")
        self.assertEqual(result.returncode, 2)
        self.assertIn("CSV-only", result.stderr)

    def test_explicit_policy_separates_width_and_bom_violations(self):
        result = self.run_cli("uneven.csv", b"a,b\r\nc\r\n", "--delimiter", "comma",
                              "--columns", "2", "--bom", "required")
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(len(json.loads(result.stdout)["policy_errors"]), 2)


if __name__ == "__main__":
    unittest.main()
