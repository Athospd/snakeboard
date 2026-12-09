"""Parsing Snakemake's --rulegraph and --summary, and folding by rule."""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from targetsboard_snakemake.graph import board_state, levels, parse_rulegraph, parse_summary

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


if __name__ == "__main__":
    unittest.main()
