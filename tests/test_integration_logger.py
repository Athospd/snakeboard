"""Integration: a real Snakemake run through the installed logger plugin.

Runs a tiny workflow (one rule succeeds, one fails on purpose) with
`--logger snakeboard` and asserts the events file the board polls:
the shapes `snakeboard.events.run_progress` folds. This is the test
that fails loudly if Snakemake changes an event shape, and it needs
the distribution *installed* (non-editable): Snakemake discovers the
plugin by scanning installed top-level packages, so `pip install .`
first, as CI does.
"""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from snakeboard import graph
from snakeboard.events import read_events, run_progress

SNAKEFILE = '''\
rule all:
    input:
        "done.txt",
        "bad.txt",


rule ok:
    output:
        "ok.txt",
    run:
        open(output[0], "w").write("ok\\n")


rule bad:
    output:
        "bad.txt",
    log:
        "bad.log",
    run:
        open(log[0], "w").write("about to fail\\n")
        raise ValueError("boom")


rule done:
    input:
        "ok.txt",
    output:
        "done.txt",
    run:
        open(output[0], "w").write(open(input[0]).read() + "done\\n")
'''


class LoggerIntegration(unittest.TestCase):
    def test_run_with_failing_rule_emits_board_events(self):
        with tempfile.TemporaryDirectory() as td:
            wf = Path(td)
            (wf / "Snakefile").write_text(SNAKEFILE, encoding="utf-8")
            events_path = wf / ".snakeboard" / "events.jsonl"
            events_path.parent.mkdir(parents=True)
            env = dict(os.environ, SNAKEBOARD_EVENTS=str(events_path))
            cmd = [*graph.snakemake_cmd(), "--cores", "2", "--keep-going",
                   "--logger", "snakeboard"]
            out = subprocess.run(cmd, cwd=str(wf), env=env, capture_output=True,
                                 text=True, timeout=300, encoding="utf-8",
                                 errors="replace")
            # the workflow failed (bad), but Snakemake itself ran: a broken
            # plugin (e.g. missing baseFilename) fails at start instead
            self.assertNotEqual(out.returncode, 0, out.stderr[-1000:])
            self.assertNotIn("AttributeError", out.stderr)
            # the rule's own log writes land in its log file; the exception
            # itself travels in the error event (asserted below)
            self.assertIn("about to fail", (wf / "bad.log").read_text(encoding="utf-8"))

            events = read_events(events_path)
            kinds = [e["event"] for e in events]
            self.assertIn("run_info", kinds)
            self.assertIn("job_info", kinds)
            self.assertIn("job_finished", kinds)
            self.assertIn("job_error", kinds)

            # run_info's stats are the planned totals, before any job starts
            stats = next(e["stats"] for e in events if e["event"] == "run_info")
            for rule in ("ok", "bad", "done"):
                self.assertGreaterEqual(stats[rule], 1, f"no planned jobs for {rule}: {stats}")

            # job_finished names its job job_id, matching job_info's jobid
            ok_jobid = next(e["jobid"] for e in events
                            if e["event"] == "job_info" and e["rule_name"] == "ok")
            finished_ids = [e["job_id"] for e in events if e["event"] == "job_finished"]
            self.assertIn(ok_jobid, finished_ids)

            # The exception text must reach the board. How it travels is
            # platform-shaped (snakemake/api.py forces in-process threads
            # off POSIX): on Windows an `error` event carrying the
            # RuleException arrives just before its job_error; on POSIX
            # the job runs as a spawned subprocess, its exception prints
            # to the child's stderr (visible in this capture, and in the
            # board's captured console.log), and the job_error's own
            # message is generic. Either source is acceptable for the
            # problem pane; neither may be missing.
            joberr_at = next(i for i, e in enumerate(events)
                             if e["event"] == "job_error" and e["rule_name"] == "bad")
            self.assertEqual(events[joberr_at].get("log"), ["bad.log"])
            console_text = out.stdout + out.stderr
            boom_in_events = "boom" in repr(events)
            self.assertTrue(
                boom_in_events or "boom" in console_text,
                "neither events nor console carry the exception text\n"
                f"events: {events!r}\nconsole tail: {console_text[-2000:]!r}")
            error_at = [i for i, e in enumerate(events)
                        if e["event"] == "error" and "boom" in str(e.get("msg", ""))]
            if error_at:
                self.assertLess(error_at[0], joberr_at)

            # and the board's own folding agrees with all of the above
            running, per_rule, errors = run_progress(events)
            self.assertEqual(running, set())
            self.assertGreaterEqual(per_rule["ok"]["done"], 1)
            self.assertEqual(per_rule["bad"]["errored"], 1)
            self.assertTrue(
                "boom" in errors["bad"]["detail"] or "boom" in console_text,
                f"problem pane detail lacks the exception: {errors['bad']!r}")


if __name__ == "__main__":
    unittest.main()
