"""snakemakefy's bundled scripts (skills/snakemakefy/scripts/): the flow
scan and the equivalence checker, on the fixture conversions in
tests/fixtures/snakemakefy/.

- basic/: an honest conversion. Run-and-compare must say equivalent,
  invalidation included (perturbing data.csv changes clean.csv and
  total.txt on both sides).
- hidden/: the same shape, but step 1 reads data.csv by literal path
  while its rule declares only other.csv. Run-and-compare passes (first
  builds agree); the Invalidation Check must catch it: perturbing
  data.csv changes the scripts' outputs, the Pipeline stays up to date.
"""
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills" / "snakemakefy"
FIXTURES = ROOT / "tests" / "fixtures" / "snakemakefy"
HAVE_SNAKEMAKE = importlib.util.find_spec("snakemake") is not None


def run_script(script, *args):
    proc = subprocess.run(
        [sys.executable, str(SKILL / "scripts" / script), *args],
        capture_output=True, text=True, timeout=1800)
    return proc


def check(fixture, scripts, out, *extra):
    proc = run_script("check.py", "--project", str(FIXTURES / fixture),
                      "--scripts", scripts, "--out", str(out), *extra)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    return json.loads(Path(out).read_text(encoding="utf-8"))


@unittest.skipUnless(HAVE_SNAKEMAKE, "snakemake not installed")
class TestSnakemakefyCheck(unittest.TestCase):
    def test_basic_is_equivalent_including_invalidation(self):
        with tempfile.TemporaryDirectory() as td:
            result = check("basic", "01_clean.py,02_sum.py",
                           Path(td) / "result.json")
        self.assertEqual(result["status"], "equivalent", result)
        self.assertEqual(result["mismatches"], [])
        self.assertIn("data.csv", result["invalidation"]["tested"])
        self.assertEqual(result["invalidation"]["mismatches"], [])

    def test_hidden_dependency_caught_by_invalidation(self):
        with tempfile.TemporaryDirectory() as td:
            result = check("hidden", "01_step.py,02_final.py",
                           Path(td) / "result.json")
        self.assertEqual(result["status"], "not_equivalent", result)
        mismatches = result["invalidation"]["mismatches"]
        self.assertTrue(mismatches, result)
        self.assertEqual(mismatches[0]["input"], "data.csv")
        self.assertIn("out.txt", mismatches[0]["scripts_changed"])

    def test_static_pass(self):
        with tempfile.TemporaryDirectory() as td:
            result = check("basic", "01_clean.py,02_sum.py",
                           Path(td) / "result.json", "--mode", "static")
        self.assertEqual(result["status"], "static_pass", result)

    def test_missing_script_is_error(self):
        with tempfile.TemporaryDirectory() as td:
            result = check("basic", "nope.py", Path(td) / "result.json")
        self.assertEqual(result["status"], "error")


class TestSnakemakefyRead(unittest.TestCase):
    def _scan(self, td, files):
        project = Path(td) / "proj"
        project.mkdir()
        names = []
        for name, text in files.items():
            (project / name).write_text(text, encoding="utf-8")
            names.append(name)
        out = Path(td) / "read.json"
        proc = run_script(
            "read.py", "--project", str(project),
            "--scripts", ",".join(names),
            "--tangled-dir", str(Path(td) / "tangled"),
            "--out", str(out))
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        return json.loads(out.read_text(encoding="utf-8")), Path(td)

    def test_findings_on_a_tricky_script(self):
        tricky = (
            "import csv\n"
            "rows = list(csv.reader(open('data.csv')))\n"
            "n = len(rows)\n"
            "rows = rows[:n]\n"          # reassigned after use
            "for r in rows:\n"           # top-level loop
            "    print(r)\n"
            "open('data.csv', 'w').write('x')\n"   # in_place_file
            "print(mystery)\n")          # unresolved name
        with tempfile.TemporaryDirectory() as td:
            result, _ = self._scan(td, {"a.py": tricky})
        kinds = {f["type"] for f in result["findings"]}
        self.assertIn("reassigned", kinds)
        self.assertIn("in_place_file", kinds)
        self.assertIn("loop", kinds)
        self.assertIn("mystery", result["unresolved_names"])

    def test_notebook_tangles_and_kernel_check(self):
        nb = {"cells": [
            {"cell_type": "markdown", "source": ["# hi"]},
            {"cell_type": "code", "source": ["x = 1\n"]},
            {"cell_type": "code", "source": ["print(x)\n"]}],
            "metadata": {"kernelspec": {"language": "python",
                                         "name": "python3"}},
            "nbformat": 4, "nbformat_minor": 5}
        with tempfile.TemporaryDirectory() as td:
            result, td_path = self._scan(
                td, {"nb.ipynb": json.dumps(nb)})
            tangled = result["scripts"][0].get("tangled")
            self.assertTrue(tangled and Path(tangled).exists())
            text = Path(tangled).read_text(encoding="utf-8")
            self.assertIn("x = 1", text)
            self.assertIn("cell 2", text)
            self.assertNotIn("unsupported_kernel", result["scripts"][0])

    def test_already_snakemake_flagged(self):
        snakefile = "rule all:\n    input:\n        'x.txt'\n"
        with tempfile.TemporaryDirectory() as td:
            result, _ = self._scan(td, {"Snakefile": snakefile})
        self.assertTrue(result["scripts"][0].get("already_snakemake"))
        kinds = {f["type"] for f in result["findings"]}
        self.assertIn("already_snakemake", kinds)


if __name__ == "__main__":
    unittest.main()
