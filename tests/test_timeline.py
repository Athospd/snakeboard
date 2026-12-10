"""The last run's timeline (snakeboard/timeline.py, issue #9 — the
targetsboard Timeline, adapted): bars from the events file first,
per-output metadata as the fallback, greedy lanes, outside time,
and as-of-time statuses for replay.
"""
import base64
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from snakeboard import timeline  # noqa: E402
from snakeboard import graph  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


def write_events(path, events):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(e) + "\n" for e in events),
                    encoding="utf-8")


class TestFromEvents(unittest.TestCase):
    def test_bars_lanes_and_outside(self):
        with tempfile.TemporaryDirectory() as td:
            wf = Path(td)
            write_events(wf / ".snakeboard" / "events.jsonl", [
                {"t": 100.0, "event": "job_info", "jobid": 1,
                 "rule_name": "a", "wildcards": {"s": "x"}},
                {"t": 102.0, "event": "job_info", "jobid": 2,
                 "rule_name": "b", "wildcards": {}},
                {"t": 105.0, "event": "job_finished", "job_id": 1},
                {"t": 108.0, "event": "job_error", "jobid": 2,
                 "rule_name": "b"},
                {"t": 120.0, "event": "job_info", "jobid": 3,
                 "rule_name": "c", "wildcards": {}},
                {"t": 122.0, "event": "job_finished", "job_id": 3},
            ])
            tl = timeline.build_timeline(wf)
            by_rule = {b["rule"]: b for b in tl["bars"]}
            self.assertEqual(by_rule["a"]["status"], "done")
            self.assertEqual(by_rule["a"]["label"], "s=x")
            self.assertEqual(by_rule["b"]["status"], "errored")
            self.assertEqual(tl["wall_start"], 100.0)
            self.assertEqual(tl["wall_end"], 122.0)
            # a and b overlap -> 2 lanes; c reuses lane 0
            self.assertEqual(tl["lanes"], 2)
            self.assertEqual(by_rule["c"]["lane"], 0)
            # covered: [100,108] + [120,122] = 10 of 22 wall
            self.assertEqual(tl["outside"], 12.0)

    def test_statuses_at(self):
        tl = {"bars": [
            {"rule": "a", "label": "", "start": 100.0, "end": 105.0,
             "status": "done", "lane": 0},
            {"rule": "b", "label": "", "start": 102.0, "end": 108.0,
             "status": "errored", "lane": 1},
        ]}
        self.assertEqual(timeline.statuses_at(tl, 99.0),
                         {"a": "outdated", "b": "outdated"})
        self.assertEqual(timeline.statuses_at(tl, 103.0)["a"], "running")
        self.assertEqual(timeline.statuses_at(tl, 106.0)["a"], "uptodate")
        self.assertEqual(timeline.statuses_at(tl, 106.0)["b"], "running")
        self.assertEqual(timeline.statuses_at(tl, 109.0)["b"], "errored")

    def test_empty(self):
        with tempfile.TemporaryDirectory() as td:
            tl = timeline.build_timeline(Path(td))
            self.assertEqual(tl["bars"], [])
            self.assertEqual(tl["lanes"], 0)


class TestFromMetadata(unittest.TestCase):
    def test_metadata_fallback(self):
        with tempfile.TemporaryDirectory() as td:
            wf = Path(td)
            meta = wf / ".snakemake" / "metadata"
            meta.mkdir(parents=True)
            name = base64.b64encode(b"out/a.txt").decode()
            (meta / name).write_text(json.dumps(
                {"starttime": 10.0, "endtime": 14.5}), encoding="utf-8")
            tl = timeline.build_timeline(wf, output_rule={"out/a.txt": "a"})
            self.assertEqual(len(tl["bars"]), 1)
            bar = tl["bars"][0]
            self.assertEqual(bar["rule"], "a")
            self.assertEqual(bar["end"] - bar["start"], 4.5)
            self.assertEqual(bar["status"], "done")

    def test_real_run_metadata(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            wf = Path(td) / "test-basic"
            shutil.copytree(ROOT / "examples" / "test-basic", wf,
                            ignore=shutil.ignore_patterns(
                                ".snakemake", ".snakeboard", "a.txt", "b.txt"))
            out = subprocess.run(
                [*graph.snakemake_cmd(), "--cores", "1"], cwd=str(wf),
                capture_output=True, text=True, timeout=600,
                encoding="utf-8", errors="replace")
            self.assertEqual(out.returncode, 0, out.stderr[-1000:])
            tl = timeline.build_timeline(wf)
            rules = {b["rule"] for b in tl["bars"]}
            self.assertEqual(rules, {"make_a", "make_b"})
            self.assertGreater(tl["wall_end"], tl["wall_start"])


if __name__ == "__main__":
    unittest.main()
