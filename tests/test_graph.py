"""Parsing Snakemake's --rulegraph and --summary, and folding by rule."""
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from snakeboard.graph import (board_state, invalidate_outputs, levels,
                              parse_rulegraph, parse_summary, rerun_command)

DOT = """\
digraph rulegraph {
0 [label = "all"]
1 [label = "raw"]
2 [label = "count"]
3 [label = "summary"]
1 -> 2
2 -> 3
0 -> 3
}
"""

SUMMARY = """\
some preamble line
output_file\tdate\trule\tlog-file(s)\tstatus\tplan
count/a.txt\t-\tcount\t-\tparams changed\tupdate pending
count/b.txt\t2026-01-01\tcount\t-\tok\tno update
summary.txt\t-\tsummary\t-\tmissing\tupdate pending
"""


class Parse(unittest.TestCase):
    def test_rulegraph_drops_all(self):
        rules, edges = parse_rulegraph(DOT)
        self.assertEqual(rules, ["raw", "count", "summary"])
        self.assertEqual(edges, [("raw", "count"), ("count", "summary")])

    def test_summary_finds_header(self):
        rows = parse_summary(SUMMARY)
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[0]["status"], "params changed")
        self.assertIsNone(parse_summary("no table here"))

    def test_levels_longest_path(self):
        self.assertEqual(levels(["a", "b", "c"], [("a", "b"), ("b", "c"), ("a", "c")]),
                         {"a": 1, "b": 2, "c": 3})


class BoardState(unittest.TestCase):
    def test_folds_summary_rows_by_rule(self):
        def runner(cmd, cwd, timeout):
            if "--rulegraph" in cmd:
                return SimpleNamespace(returncode=0, stdout=DOT, stderr="")
            return SimpleNamespace(returncode=0, stdout=SUMMARY, stderr="")

        state = board_state(Path("."), runner=runner)
        count = state["rules"]["count"]
        self.assertEqual(len(count.outputs), 2)
        self.assertEqual([o["status"] for o in count.pending], ["params changed"])
        self.assertEqual(count.reasons, ["params changed"])
        self.assertEqual(count.level, 2)
        self.assertEqual(state["rules"]["summary"].level, 3)
        self.assertIsNone(state["summary_error"])


class MetadataFor(unittest.TestCase):
    def _write(self, wf: Path, output: str, payload: str):
        import base64

        meta_dir = wf / ".snakemake" / "metadata"
        meta_dir.mkdir(parents=True)
        name = base64.b64encode(output.encode()).decode()
        (meta_dir / name).write_text(payload, encoding="utf-8")

    def test_reads_recorded_metadata(self):
        import json

        from snakeboard.graph import metadata_for

        with tempfile.TemporaryDirectory() as td:
            wf = Path(td)
            self._write(wf, "count/a.txt", json.dumps(
                {"params": ["2"], "starttime": 10.0, "endtime": 11.5}))
            md = metadata_for(wf, "count/a.txt")
            self.assertEqual(md["params"], ["2"])
            self.assertEqual(md["endtime"] - md["starttime"], 1.5)

    def test_missing_or_malformed_is_none(self):
        from snakeboard.graph import metadata_for

        with tempfile.TemporaryDirectory() as td:
            wf = Path(td)
            self.assertIsNone(metadata_for(wf, "never/built.txt"))
            self._write(wf, "bad.txt", "not json")
            self.assertIsNone(metadata_for(wf, "bad.txt"))

    def test_board_state_attaches_metadata(self):
        import base64
        import json

        def runner(cmd, cwd, timeout):
            if "--rulegraph" in cmd:
                return SimpleNamespace(returncode=0, stdout=DOT, stderr="")
            return SimpleNamespace(returncode=0, stdout=SUMMARY, stderr="")

        with tempfile.TemporaryDirectory() as td:
            wf = Path(td)
            meta_dir = wf / ".snakemake" / "metadata"
            meta_dir.mkdir(parents=True)
            name = base64.b64encode(b"count/a.txt").decode()
            (meta_dir / name).write_text(
                json.dumps({"params": ["2"]}), encoding="utf-8")
            state = board_state(wf, runner=runner, use_api=False)
            row = state["rules"]["count"].outputs[0]
            self.assertEqual(row["metadata"]["params"], ["2"])
            # the CLI fallback has no detailed reasons
            self.assertEqual(state["rules"]["count"].details, [])


class InvalidateAndRerun(unittest.TestCase):
    def test_invalidate_removes_file_and_metadata(self):
        import base64
        import json

        with tempfile.TemporaryDirectory() as td:
            wf = Path(td)
            (wf / "out.txt").write_text("x", encoding="utf-8")
            meta_dir = wf / ".snakemake" / "metadata"
            meta_dir.mkdir(parents=True)
            name = base64.b64encode(b"out.txt").decode()
            (meta_dir / name).write_text(json.dumps({"rule": "r"}), encoding="utf-8")

            removed = invalidate_outputs(wf, ["out.txt", "never/built.txt"])
            self.assertEqual(removed, ["out.txt"])
            self.assertFalse((wf / "out.txt").exists())
            self.assertFalse((meta_dir / name).exists())

    def test_rerun_command(self):
        # no --until: provenance triggers are ignored for --until
        # targets in Snakemake 9.27 (verified: zero jobs run)
        self.assertEqual(
            rerun_command("count", cores=4),
            "snakemake --cores 4 --keep-going --forcerun count")
        self.assertEqual(
            rerun_command(["count", "slow"], cores=2),
            "snakemake --cores 2 --keep-going --forcerun count slow")


if __name__ == "__main__":
    unittest.main()
