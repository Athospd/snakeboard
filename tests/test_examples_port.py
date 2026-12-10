"""The ported targetsboard examples (issue #4) actually run.

One test per example in examples/, each from a fresh copy (the repo
copies stay pristine), asserting the outputs that make the example
the stage it is. Failing/slow/massive examples assert their intended
failure or bounded runtime instead. Optional-dependency examples
(scikit-learn, torch, CmdStan) skip cleanly when the dependency is
absent — never silently pass.
"""
import importlib.util
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from snakeboard import graph  # noqa: E402

ROOT = Path(__file__).resolve().parents[1] / "examples"
COMMON_IGNORE = [".snakemake", ".snakeboard", "__pycache__"]


def run_port(name, ignore=(), cores=2, keep_going=False):
    tmp = Path(tempfile.mkdtemp(prefix=f"snakeboard-port-{name}-"))
    wf = tmp / name
    shutil.copytree(ROOT / name, wf, ignore=shutil.ignore_patterns(
        *COMMON_IGNORE, *ignore))
    cmd = [*graph.snakemake_cmd(), "--cores", str(cores)]
    if keep_going:
        cmd.append("--keep-going")
    out = subprocess.run(
        cmd,
        cwd=str(wf), capture_output=True, text=True, timeout=900,
        encoding="utf-8", errors="replace")
    return wf, out


def combined(out):
    return (out.stdout or "") + (out.stderr or "")


HAVE_SKLEARN = importlib.util.find_spec("sklearn") is not None
HAVE_TORCH = importlib.util.find_spec("torch") is not None


def have_cmdstan():
    if importlib.util.find_spec("cmdstanpy") is None:
        return False
    try:
        import cmdstanpy
        return Path(cmdstanpy.cmdstan_path()).is_dir()
    except Exception:
        return False


class PortedTestShapes(unittest.TestCase):
    """The targetsboard test_* shapes, in Snakemake idioms."""

    def test_basic(self):
        wf, out = run_port("test-basic", ["a.txt", "b.txt"])
        self.assertEqual(out.returncode, 0, combined(out)[-1500:])
        self.assertEqual((wf / "b.txt").read_text(encoding="utf-8"), "A\n")

    def test_chain(self):
        wf, out = run_port("test-chain", ["step*.txt"])
        self.assertEqual(out.returncode, 0, combined(out)[-1500:])
        lines = (wf / "step10.txt").read_text(encoding="utf-8").split()
        self.assertEqual(lines, [str(i) for i in range(1, 11)])

    def test_islands(self):
        wf, out = run_port("test-islands",
                           ["x*.txt", "y*.txt", "z*.txt"])
        self.assertEqual(out.returncode, 0, combined(out)[-1500:])
        for f in ("x2.txt", "y1.txt", "z3.txt"):
            self.assertTrue((wf / f).exists(), f)

    def test_dense_layers(self):
        wf, out = run_port("test-dense-layers",
                           ["L*.txt", "join.txt"])
        self.assertEqual(out.returncode, 0, combined(out)[-1500:])
        self.assertTrue((wf / "join.txt").exists())
        self.assertIn("seed", (wf / "join.txt").read_text(encoding="utf-8"))

    def test_branch_progress(self):
        wf, out = run_port("test-branch-progress", ["agg.txt", "work"])
        self.assertEqual(out.returncode, 0, combined(out)[-1500:])
        self.assertEqual((wf / "agg.txt").read_text(encoding="utf-8"),
                         "a\nb\nc\nd\n")

    def test_failing_run(self):
        wf, out = run_port("test-failing-run",
                           ["ok.txt", "bad.txt", "never.txt", "logs"])
        self.assertNotEqual(out.returncode, 0, combined(out)[-1500:])
        self.assertTrue((wf / "ok.txt").exists())
        self.assertFalse((wf / "never.txt").exists())
        self.assertIn("boom in bad", combined(out))

    def test_problems(self):
        # --keep-going: both failing jobs must run for both logs to exist
        wf, out = run_port("test-problems",
                           ["bad_*.txt", "logs"], keep_going=True)
        self.assertNotEqual(out.returncode, 0, combined(out)[-1500:])
        self.assertIn("exploding",
                      (wf / "logs" / "bad_python.log").read_text(
                          encoding="utf-8"))
        self.assertIn("oops",
                      (wf / "logs" / "bad_shell.log").read_text(
                          encoding="utf-8"))

    def test_warning(self):
        wf, out = run_port("test-warning",
                           ["warn.txt", "out.txt", "logs"])
        self.assertEqual(out.returncode, 0, combined(out)[-1500:])
        self.assertEqual((wf / "out.txt").read_text(encoding="utf-8"),
                         "filled\n")
        self.assertIn("WARNING",
                      (wf / "logs" / "warn.log").read_text(encoding="utf-8"))

    def test_slow(self):
        wf, out = run_port("test-slow",
                           ["q.txt", "slow.txt", "after.txt"])
        self.assertEqual(out.returncode, 0, combined(out)[-1500:])
        self.assertTrue((wf / "after.txt").exists())

    def test_run_modes(self):
        wf, out = run_port("test-run-modes",
                           ["base.txt", "left.txt", "right.txt",
                            "join.txt", "extra.txt"])
        self.assertEqual(out.returncode, 0, combined(out)[-1500:])
        text = (wf / "extra.txt").read_text(encoding="utf-8")
        for word in ("base", "left", "right", "extra"):
            self.assertIn(word, text)

    def test_scale_static(self):
        wf, out = run_port("test-scale-static", ["L*.txt"])
        self.assertEqual(out.returncode, 0, combined(out)[-1500:])
        for r in range(10):
            self.assertTrue((wf / f"L6_{r:02d}.txt").exists())

    def test_scale_dynamic(self):
        wf, out = run_port("test-scale-dynamic",
                           ["n.txt", "agg.txt", "work"])
        self.assertEqual(out.returncode, 0, combined(out)[-1500:])
        self.assertEqual((wf / "agg.txt").read_text(encoding="utf-8"),
                         "1\n2\n3\n")

    def test_massive_pipeline(self):
        wf, out = run_port("massive-pipeline", ["jobs", "groups"], cores=4)
        self.assertEqual(out.returncode, 0, combined(out)[-1500:])
        self.assertEqual(len(list((wf / "jobs").glob("*.txt"))), 300)
        self.assertEqual(
            len((wf / "groups" / "g1.txt").read_text(
                encoding="utf-8").splitlines()), 30)

    def test_long_run_is_still_running(self):
        name = "long-run"
        tmp = Path(tempfile.mkdtemp(prefix=f"snakeboard-port-{name}-"))
        wf = tmp / name
        shutil.copytree(ROOT / name, wf, ignore=shutil.ignore_patterns(
            *COMMON_IGNORE, "long.txt"))
        proc = subprocess.Popen(
            [*graph.snakemake_cmd(), "--cores", "1"],
            cwd=str(wf), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, encoding="utf-8", errors="replace",
            start_new_session=(sys.platform != "win32"))
        try:
            time.sleep(4)
            self.assertIsNone(proc.poll(), "long-run finished already?!")
            self.assertFalse((wf / "long.txt").exists())
        finally:
            if proc.poll() is None:
                if sys.platform == "win32":
                    subprocess.run(
                        ["taskkill", "/T", "/F", "/PID", str(proc.pid)],
                        capture_output=True)
                else:
                    # SIGTERM alone makes Snakemake wait out the sleeping
                    # job; kill the whole group (the job is a child)
                    try:
                        os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
                    except (ProcessLookupError, PermissionError):
                        proc.kill()
                proc.wait(timeout=30)

    def test_randomly_breaking(self):
        # --keep-going: flaky's failure must not stop s5/s7 from running
        wf, out = run_port("randomly-breaking", ["agg.txt", "work"],
                           keep_going=True)
        self.assertNotEqual(out.returncode, 0, combined(out)[-1500:])
        self.assertTrue((wf / "work" / "s5.txt").exists())
        self.assertTrue((wf / "work" / "s7.txt").exists())
        self.assertFalse((wf / "work" / "flaky.txt").exists())


class PortedShowcases(unittest.TestCase):
    def test_preview_gallery(self):
        wf, out = run_port(
            "preview-gallery",
            ["table.csv", "table.tsv", "data.json", "notes.txt", "big.txt",
             "plot.png", "page.html", "blob.bin", "logged.txt", "logs",
             "nested.json", "interactive.html", "frame.pkl", "array.npy"])
        self.assertEqual(out.returncode, 0, combined(out)[-1500:])
        self.assertGreater((wf / "big.txt").stat().st_size, 9000)
        self.assertEqual((wf / "plot.png").read_bytes()[:8],
                         b"\x89PNG\r\n\x1a\n")
        self.assertEqual(json.loads((wf / "data.json").read_text(
            encoding="utf-8")), {"a": 1, "b": [1, 2]})
        self.assertEqual((wf / "blob.bin").stat().st_size, 256)
        self.assertTrue((wf / "logs" / "logged.log").exists())
        nested = json.loads((wf / "nested.json").read_text(encoding="utf-8"))
        self.assertEqual(nested["model"]["meta"]["seed"], 42)
        self.assertIn("the script ran",
                      (wf / "interactive.html").read_text(encoding="utf-8"))
        self.assertGreater((wf / "frame.pkl").stat().st_size, 0)
        self.assertGreater((wf / "array.npy").stat().st_size, 0)

    def test_airquality(self):
        wf, out = run_port("airquality",
                           ["clean.csv", "stats.txt", "chart.svg",
                            "report.txt"])
        self.assertEqual(out.returncode, 0, combined(out)[-1500:])
        stats = (wf / "stats.txt").read_text(encoding="utf-8")
        self.assertIn("n=4", stats)
        self.assertIn("mean_ozone=25.0", stats)
        self.assertEqual(len((wf / "clean.csv").read_text(
            encoding="utf-8").splitlines()), 5)

    def test_bootstrap(self):
        wf, out = run_port("bootstrap", ["summary.txt", "boot"])
        self.assertEqual(out.returncode, 0, combined(out)[-1500:])
        self.assertTrue((wf / "summary.txt").read_text(
            encoding="utf-8").startswith("bootstrap_mean="))
        self.assertEqual(len(list((wf / "boot").glob("*.txt"))), 20)

    def test_database(self):
        wf, out = run_port("database", ["cars.db", "top_cars.txt"])
        self.assertEqual(out.returncode, 0, combined(out)[-1500:])
        lines = (wf / "top_cars.txt").read_text(
            encoding="utf-8").splitlines()
        self.assertTrue(lines[1].startswith("Efficienta,"), lines)

    def test_quarto_outputs(self):
        wf, out = run_port("quarto-outputs", ["report.html"])
        self.assertEqual(out.returncode, 0, combined(out)[-1500:])
        self.assertIn("Air quality",
                      (wf / "report.html").read_text(encoding="utf-8"))

    def test_train_test_report(self):
        wf, out = run_port("train-test-report",
                           ["train.csv", "test.csv", "metrics.json",
                            "report.html"])
        self.assertEqual(out.returncode, 0, combined(out)[-1500:])
        metrics = json.loads((wf / "metrics.json").read_text(
            encoding="utf-8"))
        self.assertGreater(metrics["rmse"], 0)
        self.assertIn("RMSE",
                      (wf / "report.html").read_text(encoding="utf-8"))

    def test_judicial(self):
        wf, out = run_port("judicial",
                           ["chunks", "judicial.db", "report.html"])
        self.assertEqual(out.returncode, 0, combined(out)[-1500:])
        self.assertGreater((wf / "judicial.db").stat().st_size, 0)
        self.assertEqual(len(list((wf / "chunks").glob("*.json"))), 8)
        self.assertIn("1023456",
                      (wf / "report.html").read_text(encoding="utf-8"))


@unittest.skipUnless(HAVE_SKLEARN, "scikit-learn not installed")
class PortedSklearn(unittest.TestCase):
    def test_and_scikit_learn(self):
        wf, out = run_port("and-scikit-learn",
                           ["model.pkl", "metrics.json"])
        self.assertEqual(out.returncode, 0, combined(out)[-1500:])
        metrics = json.loads((wf / "metrics.json").read_text(
            encoding="utf-8"))
        self.assertGreaterEqual(metrics["accuracy"], 0.75)


@unittest.skipUnless(HAVE_TORCH, "torch not installed")
class PortedTorch(unittest.TestCase):
    def test_torch(self):
        wf, out = run_port("torch", ["model.pt", "loss.txt"])
        self.assertEqual(out.returncode, 0, combined(out)[-1500:])
        self.assertIn("final loss",
                      (wf / "loss.txt").read_text(encoding="utf-8"))


@unittest.skipUnless(have_cmdstan(), "CmdStan (via cmdstanpy) not available")
class PortedStan(unittest.TestCase):
    def test_stan(self):
        wf, out = run_port("stan",
                           ["fit_centered*", "summary_centered.csv",
                            "diag_centered.txt", "fit_centered.out"],
                           cores=1)
        self.assertEqual(out.returncode, 0, combined(out)[-1500:])
        self.assertIn("max_rhat",
                      (wf / "diag_centered.txt").read_text(encoding="utf-8"))

    def test_stan_demo(self):
        wf, out = run_port("stan-demo",
                           ["fit_*", "summary_*.csv", "diag_*.txt"],
                           cores=1)
        self.assertEqual(out.returncode, 0, combined(out)[-1500:])
        self.assertIn("centered",
                      (wf / "compare.txt").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
