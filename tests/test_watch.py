"""Remote watch mode (issue #6): the log parser, the follower, and
the fold contract with events.py.

Parser fixtures are excerpts of real Snakemake 9.27.2 logs (a full
run with the example workflow's deliberate forecast failure, a
successful tiny run), trimmed to the relevant blocks. The controller
fixture duplicates lines with `INFO:snakemake.logging:` prefixes,
the shape a cluster controller's console log takes.
"""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from snakeboard import events as board_events  # noqa: E402
from snakeboard import logwatch  # noqa: E402

FULL_LOG = """\
Assuming unrestricted shared filesystem usage.

SNAKEMAKE
=========
  Date: 2026-12-11 01:37:20
  Workflow ID: 173f7ad0-be4b-48e8-9727-8f9f799f387e
Building DAG of jobs...
Provided cores: 2
Job stats:
job         count
--------  -------
raw             3
count           3
forecast        1
all             1
total           8

Select jobs to execute...
Execute 2 jobs...
[Fri Dec 11 01:37:20 2026]
localrule raw:
    output: raw/c.txt
    jobid: 10
    reason: Missing output files: raw/c.txt
    wildcards: s=c
    resources: tmpdir=/tmp
[Fri Dec 11 01:37:21 2026]
Finished jobid: 10 (Rule: raw)
1 of 8 steps (12%) done
[Fri Dec 11 01:37:21 2026]
localrule count:
    input: raw/c.txt
    output: count/c.txt
    jobid: 9
    reason: Missing output files: count/c.txt
    wildcards: s=c
    resources: tmpdir=/tmp
[Fri Dec 11 01:37:23 2026]
Finished jobid: 9 (Rule: count)
2 of 8 steps (25%) done
[Fri Dec 11 01:37:33 2026]
localrule forecast:
    input: summary.txt
    output: forecast.txt
    log: logs/forecast.log
    jobid: 12
    reason: Missing output files: forecast.txt
    resources: tmpdir=/tmp
RuleException:
ValueError in file "Snakefile", line 77:
forecast needs a 'wind' column; summary.txt has 'total'
  File "Snakefile", line 77, in __rule_forecast
[Fri Dec 11 01:37:33 2026]
Error in rule forecast:
    message: None
    jobid: 12
    input: summary.txt
    output: forecast.txt
    log: logs/forecast.log (check log file(s) for error details)
Shutting down, this might take some time.
Exiting because a job execution failed. Look above for error messages
Complete log(s): /proj/.snakemake/log/x.snakemake.log
Elapsed time: 0:00:13.673903
WorkflowError:
At least one job did not complete successfully.
"""

SUCCESS_TAIL = """\
[Fri Dec 11 01:38:36 2026]
Finished jobid: 0 (Rule: all)
2 of 2 steps (100%) done
Complete log(s): /proj/.snakemake/log/y.snakemake.log
Elapsed time: 0:00:00.497011
"""

RETRY_LOG = """\
Building DAG of jobs...
Job stats:
job         count
--------  -------
count           1
total           1

[Fri Dec 11 01:37:21 2026]
localrule count:
    input: raw/a.txt
    output: count/a.txt
    jobid: 5
    wildcards: s=a
RuleException:
ValueError: boom
[Fri Dec 11 01:37:22 2026]
Error in rule count:
    message: None
    jobid: 5
    input: raw/a.txt
    output: count/a.txt
[Fri Dec 11 01:37:23 2026]
localrule count:
    input: raw/a.txt
    output: count/a.txt
    jobid: 9
    wildcards: s=a
[Fri Dec 11 01:37:24 2026]
Finished jobid: 9 (Rule: count)
1 of 1 steps (100%) done
Complete log(s): /proj/.snakemake/log/z.snakemake.log
"""


def kinds(events):
    return [e["event"] for e in events]


class TestLogParser(unittest.TestCase):
    def parse(self, text):
        return logwatch.LogParser().feed(text.splitlines())

    def test_full_run_blocks(self):
        events = self.parse(FULL_LOG)
        self.assertEqual(events[0]["event"], "workflow_started")
        run_info = next(e for e in events if e["event"] == "run_info")
        self.assertEqual(run_info["stats"],
                         {"raw": 3, "count": 3, "forecast": 1,
                          "all": 1, "total": 8})
        infos = [e for e in events if e["event"] == "job_info"]
        self.assertEqual([(e["jobid"], e["rule_name"]) for e in infos],
                         [(10, "raw"), (9, "count"), (12, "forecast")])
        self.assertEqual(infos[1]["wildcards"], {"s": "c"})
        self.assertEqual(infos[1]["input"], ["raw/c.txt"])
        finished = [e for e in events if e["event"] == "job_finished"]
        self.assertEqual([(e["job_id"], e["rule_name"]) for e in finished],
                         [(10, "raw"), (9, "count")])
        err = next(e for e in events if e["event"] == "job_error")
        self.assertEqual(err["jobid"], 12)
        self.assertEqual(err["rule_name"], "forecast")
        self.assertEqual(err["log"], ["logs/forecast.log"])
        self.assertIn("RuleException", err["msg"])
        self.assertIn("wind", err["msg"])
        ends = [e for e in events if e["event"] == "run_finished"]
        self.assertEqual(len(ends), 1)          # Exiting + Complete log(s)
        self.assertFalse(ends[0]["stopped"])
        # the fold sees the same run the logger-plugin board would
        running, per_rule, errors = board_events.run_progress(events)
        self.assertEqual(per_rule["raw"], {"total": 3, "done": 1,
                                           "errored": 0})
        self.assertEqual(per_rule["count"]["done"], 1)
        self.assertEqual(per_rule["forecast"]["errored"], 1)
        self.assertEqual(set(errors), {"forecast"})
        self.assertIn("wind", errors["forecast"]["detail"])

    def test_success_end_and_stopped_end(self):
        events = self.parse("Building DAG of jobs...\n" + SUCCESS_TAIL)
        ends = [e for e in events if e["event"] == "run_finished"]
        self.assertEqual(len(ends), 1)
        self.assertFalse(ends[0]["stopped"])

        stopped = self.parse(
            "Building DAG of jobs...\nExiting because of SIGINT.\n")
        ends = [e for e in stopped if e["event"] == "run_finished"]
        self.assertEqual(len(ends), 1)
        self.assertTrue(ends[0]["stopped"])

    def test_retry_is_retried_not_failed(self):
        events = self.parse(RETRY_LOG)
        self.assertIn("job_retried", kinds(events))
        _running, per_rule, errors = board_events.run_progress(events)
        self.assertEqual(errors, {})
        self.assertEqual(per_rule["count"],
                         {"total": 1, "done": 1, "errored": 0})
        statuses = board_events.job_statuses(events)
        self.assertEqual(statuses[("count", (("s", "a"),))], "done")

    def test_controller_duplicates_dedupe(self):
        doubled = []
        for line in FULL_LOG.splitlines():
            doubled.append(line)
            doubled.append(f"INFO:snakemake.logging: {line}")
        plain = self.parse(FULL_LOG)
        ctrl = logwatch.LogParser().feed(doubled)
        strip = lambda evs: [{k: v for k, v in e.items() if k != "t"}
                             for e in evs]
        self.assertEqual(strip(ctrl), strip(plain))

    def test_incremental_lines(self):
        parser = logwatch.LogParser()
        out = []
        for line in FULL_LOG.splitlines():
            out.extend(parser.feed_line(line))
        self.assertEqual(kinds(out), kinds(self.parse(FULL_LOG)))


class TestSpecs(unittest.TestCase):
    def test_parse_watch_spec(self):
        t = logwatch.parse_watch_spec("latest", Path("/proj"))
        self.assertEqual((t.kind, t.path), ("local", None))
        t = logwatch.parse_watch_spec("ssh://user@cluster:2222/~/pipe",
                                      Path("/proj"))
        self.assertEqual((t.kind, t.user, t.host, t.port, t.remote_path),
                         ("ssh", "user", "cluster", 2222, "~/pipe"))
        t = logwatch.parse_watch_spec("ssh://cluster/~/pipe", Path("/p"))
        self.assertEqual(t.remote_path, "~/pipe")
        with self.assertRaises(ValueError):
            logwatch.parse_watch_spec("ssh://", Path("/p"))

    def test_ssh_commands_quote_and_expand(self):
        t = logwatch.parse_watch_spec("ssh://user@cluster:2222/~/my pipe",
                                      Path("/p"))
        resolve = logwatch.ssh_resolve_command(t)
        self.assertIn("~/'my pipe'", resolve)       # ~ unquoted, rest quoted
        read = logwatch.ssh_read_command(t, "~/my pipe/run.log", 41)
        self.assertEqual(read, "tail -c +42 -- ~/'my pipe/run.log'")


class FakeSSH:
    """A runner(script) stand-in: resolve -> the log path; tail ->
    the bytes from the requested offset; one scripted drop in between."""

    def __init__(self, data: bytes):
        self.data = data
        self.calls = []
        self.drop_next_read = False

    def __call__(self, argv, timeout=30):
        cmd = argv[-1]
        self.calls.append(cmd)
        if cmd.startswith("if [ -f"):
            return 0, b"/remote/pipe/run.log\n"
        if cmd.startswith("tail -c +"):
            if self.drop_next_read:
                self.drop_next_read = False
                return 255, b""
            offset = int(cmd.split("+")[1].split(" ")[0]) - 1
            return 0, self.data[offset:]
        raise AssertionError(cmd)


class TestFollower(unittest.TestCase):
    def test_local_append_partial_and_resume(self):
        with tempfile.TemporaryDirectory() as td:
            log = Path(td) / "run.log"
            log.write_text("[Fri Dec 11 01:37:20 2026]\nlocalrule raw:\n"
                           "    output: raw/a.txt\n    job",
                           encoding="utf-8")   # partial line at EOF
            target = logwatch.parse_watch_spec(str(log), Path(td))
            f = logwatch.Follower(target)
            r1 = f.poll_once()
            self.assertEqual(r1.status, "following")
            # the block header starts the run; the partial last line
            # (mid-field) is buffered, not parsed
            self.assertEqual([e["event"] for e in r1.events],
                             ["workflow_started"])
            with open(log, "a", encoding="utf-8") as fh:
                fh.write("id: 4\n    wildcards: s=a\n"
                         "[Fri Dec 11 01:37:21 2026]\n"
                         "Finished jobid: 4 (Rule: raw)\n")
            r2 = f.poll_once()
            self.assertEqual([e["event"] for e in r2.events],
                             ["job_info", "job_finished"])
            r3 = f.poll_once()                 # nothing new, no repeats
            self.assertEqual(r3.events, [])

    def test_latest_resolution_and_rollover(self):
        with tempfile.TemporaryDirectory() as td:
            proj = Path(td)
            logs = proj / ".snakemake" / "log"
            logs.mkdir(parents=True)
            (logs / "2026-01-01T000000.snakemake.log").write_text(
                "Building DAG of jobs...\nComplete log(s): x\n",
                encoding="utf-8")
            target = logwatch.parse_watch_spec("latest", proj)
            f = logwatch.Follower(target)
            r1 = f.poll_once()
            self.assertIn("run_finished", kinds(r1.events))
            self.assertEqual(r1.status, "ended")
            # a new run's log appears: the follower rolls over (reset)
            new = logs / "2026-01-02T000000.snakemake.log"
            new.write_text("Building DAG of jobs...\n", encoding="utf-8")
            r2 = f.poll_once()
            self.assertTrue(r2.reset)
            self.assertEqual(kinds(r2.events), ["workflow_started"])

    def test_decoy_log_switches_to_the_real_run(self):
        # at startup the newest log can be the board's own dagapi
        # session log (banner + Building DAG, then silence); the
        # follower must switch to the watched run's log once it
        # appears, instead of waiting on the decoy forever
        with tempfile.TemporaryDirectory() as td:
            proj = Path(td)
            logs = proj / ".snakemake" / "log"
            logs.mkdir(parents=True)
            decoy = logs / "2026-dagapi.snakemake.log"
            decoy.write_text("Building DAG of jobs...\n", encoding="utf-8")
            target = logwatch.parse_watch_spec("latest", proj)
            f = logwatch.Follower(target)
            r1 = f.poll_once()
            self.assertEqual(kinds(r1.events), ["workflow_started"])
            real = logs / "2026-run.snakemake.log"
            real.write_text(RETRY_LOG, encoding="utf-8")
            r2 = f.poll_once()
            self.assertTrue(r2.reset)
            self.assertIn("job_info", kinds(r2.events))

    def test_ssh_drop_and_resume_without_duplicates(self):
        data = FULL_LOG.encode()
        fake = FakeSSH(data)
        target = logwatch.parse_watch_spec("ssh://user@cluster/~/pipe",
                                           Path("/proj"))
        f = logwatch.Follower(target, runner=fake)
        r1 = f.poll_once()
        self.assertEqual(r1.status, "ended")   # FULL_LOG ends the run
        first = list(r1.events)
        fake.drop_next_read = True
        # more log arrives while the connection is down
        fake.data = FULL_LOG.encode() + SUCCESS_TAIL.encode()
        r2 = f.poll_once()
        self.assertEqual(r2.status, "lost")
        self.assertEqual(r2.events, [])
        self.assertGreater(f.backoff, 0)
        r3 = f.poll_once()
        self.assertEqual(r3.status, "ended")
        all_events = first + r3.events
        infos = [e["jobid"] for e in all_events if e["event"] == "job_info"]
        self.assertEqual(sorted(infos), sorted(set(infos)))  # no repeats
        # the tail command resumed at the byte offset, not from 0
        tails = [c for c in fake.calls if c.startswith("tail")]
        self.assertIn(f"+{len(data) + 1}", tails[-1])


if __name__ == "__main__":
    unittest.main()
