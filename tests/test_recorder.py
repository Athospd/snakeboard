"""Run records: classification, JSON-lines round trip, restart seeding."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from snakeboard.recorder import (append_record, build_record, classify_outcome,
                                 format_record_line, last_errors, read_records)

PER_RULE = {"ok": {"total": 3, "done": 3, "errored": 0},
            "forecast": {"total": 1, "done": 0, "errored": 1}}
ERRORS = {"forecast": {"job": {"log": ["logs/forecast.log"], "msg": "x"},
                       "detail": "ValueError: wind", "wildcards": {"s": "a"}}}


class Classify(unittest.TestCase):
    def test_precedence(self):
        self.assertEqual(classify_outcome(ERRORS, stopped=True, exit_code=1), "stopped")
        self.assertEqual(classify_outcome(ERRORS, stopped=False, exit_code=1), "errored")
        self.assertEqual(classify_outcome({}, stopped=False, exit_code=2), "crashed")
        self.assertEqual(classify_outcome({}, stopped=False, exit_code=0), "succeeded")
        self.assertEqual(classify_outcome({}, stopped=False, exit_code=None), "succeeded")


class RecordsRoundTrip(unittest.TestCase):
    def test_append_and_read(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / ".snakeboard" / "runs.jsonl"
            self.assertEqual(read_records(path), [])
            append_record(path, build_record(
                "2026-12-09T10:00:00+00:00", "2026-12-09T10:01:00+00:00",
                PER_RULE, ERRORS, exit_code=1))
            append_record(path, build_record(
                "2026-12-09T11:00:00+00:00", "2026-12-09T11:01:00+00:00",
                PER_RULE, {}, exit_code=0))
            records = read_records(path)
            self.assertEqual([r["outcome"] for r in records], ["errored", "succeeded"])
            self.assertEqual(records[0]["errors"]["forecast"]["log"],
                             ["logs/forecast.log"])
            self.assertEqual(records[0]["errors"]["forecast"]["wildcards"], {"s": "a"})
            self.assertEqual(records[0]["rules"]["forecast"]["errored"], 1)

    def test_malformed_lines_are_skipped(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "runs.jsonl"
            path.write_text('{"outcome": "errored"}\nnot json\n[]\n', encoding="utf-8")
            self.assertEqual(read_records(path), [{"outcome": "errored"}])


class LastErrors(unittest.TestCase):
    def test_latest_record_seeds_errors(self):
        records = [
            {"outcome": "errored",
             "errors": {"forecast": {"detail": "d1", "log": ["a.log"]}}},
        ]
        seeded = last_errors(records)
        self.assertEqual(seeded["forecast"]["detail"], "d1")
        self.assertEqual(seeded["forecast"]["wildcards"], {})
        self.assertEqual(seeded["forecast"]["job"]["log"], ["a.log"])

    def test_latest_success_clears_errors(self):
        records = [
            {"outcome": "errored",
             "errors": {"forecast": {"detail": "d1", "log": ["a.log"]}}},
            {"outcome": "succeeded", "errors": {}},
        ]
        self.assertEqual(last_errors(records), {})

    def test_no_records(self):
        self.assertEqual(last_errors([]), {})


class FormatLine(unittest.TestCase):
    def test_line(self):
        record = {"ended_at": "2026-12-09T12:03:15+00:00", "outcome": "errored",
                  "rules": {"a": {"done": 7, "errored": 1}, "b": {"done": 0, "errored": 0}}}
        self.assertEqual(format_record_line(record),
                         "12:03:15 — errored (7 done, 1 errored)")


if __name__ == "__main__":
    unittest.main()
