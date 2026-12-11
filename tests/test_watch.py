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

    def test_controller_prefixed_first_and_orphans(self):
        # slitherFlow-shaped controller console: each message whole,
        # plain+prefixed in either order, plus a prefixed-only line
        # ("Workflow has started!" has no plain twin) and a plain-only
        # line — all must fold identical to the plain log
        messages = [m.rstrip("\n") for m in FULL_LOG.split("\n\n")]

        def console(msgs, copy_first=False):
            out = []
            for m in msgs:
                plain, prefixed = m + "\n", "INFO:snakemake.logging:" + m + "\n"
                out += [prefixed, plain] if copy_first else [plain, prefixed]
            return "".join(out)

        plain = self.parse(FULL_LOG)
        strip = lambda evs: [{k: v for k, v in e.items() if k != "t"}
                             for e in evs]
        for first in (False, True):
            ctrl = logwatch.LogParser().feed(console(messages, first).splitlines())
            self.assertEqual(strip(ctrl), strip(plain), f"copy_first={first}")
        orphan = ("INFO:snakemake.logging:Workflow has started!\n"
                  + console(messages[:3])
                  + "A plain line that is not copied\n"
                  + "INFO:snakemake.logging:A prefixed line that is not copied\n"
                  + console(messages[3:]))
        ctrl = logwatch.LogParser()
        evs = ctrl.feed(orphan.splitlines()) + ctrl.finish()
        self.assertEqual(strip(evs), strip(plain))

    def test_stopped_markers_and_nothing_to_be_done(self):
        for marker in ("Terminating processes on user request, this might take some time.",
                       "Cancelling snakemake on user request."):
            evs = self.parse(f"Building DAG of jobs...\n{marker}\n"
                             "Complete log(s): x.log\n")
            ends = [e for e in evs if e["event"] == "run_finished"]
            self.assertEqual(len(ends), 1, marker)
            self.assertTrue(ends[0]["stopped"], marker)
        evs = self.parse("Nothing to be done (all requested files are "
                         "present and up to date).\nComplete log(s): x.log\n")
        ends = [e for e in evs if e["event"] == "run_finished"]
        self.assertEqual(len(ends), 1)
        self.assertFalse(ends[0]["stopped"])

    def test_checkpoint_block_and_v8_finish(self):
        text = ("[Fri Dec  4 12:01:22 2026]\ncheckpoint work:\n"
                "    jobid: 3\n    resources: tmpdir=/tmp\n"
                "Finished job 3.\n")
        evs = self.parse(text)
        infos = [e for e in evs if e["event"] == "job_info"]
        self.assertEqual([(e["jobid"], e["rule_name"]) for e in infos],
                         [(3, "work")])
        fin = [e for e in evs if e["event"] == "job_finished"]
        self.assertEqual(fin[0]["job_id"], 3)

    def test_group_error_does_not_fold_as_a_rule(self):
        text = ("[Fri Dec  4 12:02:00 2026]\n"
                "Error in group 7a8b9c0d:\n"
                "    message: SLURM-job '4100001' failed\n"
                "    jobs:\n"
                "        rule star_align:\n"
                "            jobid: 2\n"
                "Shutting down, this might take some time.\n"
                "Exiting because a job execution failed.\n")
        evs = self.parse(text)
        errs = [e for e in evs if e["event"] == "job_error"]
        self.assertEqual(len(errs), 1)
        self.assertIsNone(errs[0]["rule_name"])
        self.assertEqual(errs[0]["group"], "7a8b9c0d")
        _r, per_rule, errors = board_events.run_progress(evs)
        self.assertEqual(errors, {})
        self.assertNotIn("7a8b9c0d", per_rule)

    def test_retry_banner_line(self):
        text = ("[Fri Dec  4 12:01:22 2026]\nrule align:\n"
                "    jobid: 5\n    wildcards: s=a\n"
                "[Fri Dec  4 12:02:00 2026]\nError in rule align:\n"
                "    message: boom\n    jobid: 5\n"
                "Trying to restart job 5.\n"
                "[Fri Dec  4 12:05:00 2026]\n"
                "Finished jobid: 5 (Rule: align)\n"
                "Complete log(s): x.log\n")
        evs = self.parse(text)
        self.assertIn("job_retried", kinds(evs))
        _r, per_rule, errors = board_events.run_progress(evs)
        self.assertEqual(errors, {})
        self.assertEqual(per_rule["align"]["done"], 1)
        self.assertEqual(per_rule["align"]["errored"], 0)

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
        self.assertEqual(read, "tail -c +42 -F -- ~/'my pipe/run.log'")


FAKE_SSH = '''
import os, shlex, sys, time
args = sys.argv[1:]
with open(os.environ["FAKE_SSH_LOG"], "a") as fh:
    fh.write(" ".join(args) + "\\n")
i = 0
while i < len(args):
    a = args[i]
    if a == "-G":
        print("controlpath none")
        print("controlmaster false")
        sys.exit(0)
    if a == "-O":
        sys.exit(0)
    if a in ("-o", "-p", "-l", "-i"):
        i += 2
        continue
    if a.startswith("-"):
        i += 1
        continue
    break
cmd = args[i + 1] if i + 1 < len(args) else ""
try:
    parts = shlex.split(cmd)
except Exception:
    parts = cmd.split()
if parts[:2] == ["sh", "-c"]:
    parts = shlex.split(parts[2])
if parts and parts[0] == "tail":
    offset = int(parts[2][1:]) - 1
    path = parts[-1]
    data = open(path, "rb").read()
    out = data[offset:]
    die_after = os.environ.get("FAKE_DIE_AFTER")
    marker = os.environ.get("FAKE_DIE_MARKER")
    if die_after and marker and not os.path.exists(marker):
        sys.stdout.buffer.write(out[:int(die_after)])
        sys.stdout.buffer.flush()
        open(marker, "w").write("x")
        sys.exit(255)
    sys.stdout.buffer.write(out)
    sys.stdout.buffer.flush()
    pos = len(data)
    while True:
        time.sleep(0.05)
        data = open(path, "rb").read()
        if len(data) > pos:
            sys.stdout.buffer.write(data[pos:])
            sys.stdout.buffer.flush()
            pos = len(data)
elif "ls -t" in cmd or "[ -f" in cmd:
    sys.stdout.write(os.environ["FAKE_LOGFILE"] + "\\n")
'''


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

    def test_ssh_streaming_drop_and_resume_without_duplicates(self):
        import sys as _sys
        import time as _time
        from unittest import mock

        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            logfile = td / "run.log"
            logfile.write_bytes(FULL_LOG.encode())
            script = td / "fakessh.py"
            script.write_text(FAKE_SSH, encoding="utf-8")
            env = {"FAKE_SSH_LOG": str(td / "calls.log"),
                   "FAKE_LOGFILE": str(logfile),
                   "FAKE_DIE_AFTER": "300",
                   "FAKE_DIE_MARKER": str(td / "died")}
            target = logwatch.parse_watch_spec(
                "ssh://user@cluster/~/pipe", td)
            events, saw_lost = [], False
            with mock.patch.dict("os.environ", env):
                f = logwatch.Follower(
                    target, ssh_cmd=[_sys.executable, str(script)])
                try:
                    deadline = _time.time() + 60
                    while _time.time() < deadline:
                        r = f.poll_once()
                        events += r.events
                        saw_lost = saw_lost or r.status == "lost"
                        if r.status == "ended" and not r.events:
                            break
                        _time.sleep(0.05)
                finally:
                    f.close()
            self.assertTrue(saw_lost, "the drop surfaced as lost")
            strip = lambda evs: [{k: v for k, v in e.items() if k != "t"}
                                 for e in evs]
            plain = logwatch.LogParser().feed(FULL_LOG.splitlines())
            self.assertEqual(strip(events), strip(plain))
            calls = (td / "calls.log").read_text(encoding="utf-8")
            self.assertGreaterEqual(calls.count("tail -c"), 2,
                                    "tail restarted after the drop")


if __name__ == "__main__":
    unittest.main()
