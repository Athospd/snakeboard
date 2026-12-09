"""The example workflows actually run, to completion, under Snakemake.

Examples rot quietly; these keep all three honest. Each runs a fresh
copy in a temp directory (the repo copies stay pristine).
"""
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from snakeboard import graph

ROOT = Path(__file__).resolve().parents[1] / "examples"


def run_example(name, ignore):
    tmp = Path(tempfile.mkdtemp(prefix=f"snakeboard-example-{name}-"))
    wf = tmp / name
    shutil.copytree(ROOT / name, wf, ignore=shutil.ignore_patterns(
        ".snakemake", ".snakeboard", *ignore))
    out = subprocess.run([*graph.snakemake_cmd(), "--cores", "2"],
                         cwd=str(wf), capture_output=True, text=True,
                         timeout=600, encoding="utf-8", errors="replace")
    return wf, out


class Examples(unittest.TestCase):
    def test_checkpoint_example(self):
        wf, out = run_example("checkpoint-workflow",
                              ["samples.txt", "agg.txt", "out"])
        self.assertEqual(out.returncode, 0, out.stderr[-1500:])
        self.assertEqual((wf / "agg.txt").read_text(encoding="utf-8"), "a\nb\n")
        self.assertTrue((wf / "out" / "a.txt").exists())

    def test_wildcards_example(self):
        wf, out = run_example("wildcards-workflow",
                              ["prep", "processed", "summary.txt"])
        self.assertEqual(out.returncode, 0, out.stderr[-1500:])
        # prep lengths 1..4, factor 2, 3 conditions: 3 * 2 * (1+2+3+4) = 60
        self.assertEqual((wf / "summary.txt").read_text(encoding="utf-8").strip(),
                         "total: 60")


if __name__ == "__main__":
    unittest.main()
