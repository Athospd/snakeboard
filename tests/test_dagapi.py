"""The dagapi wrapper: plumbing against a fake API, recorded fixtures
from a real one, and one real in-process call.

The wrapper is where Snakemake-version breakage is supposed to land
(implementation plan, step 2): these tests pin its contract — captured
DOT/summary text, isolated summary failures, cwd restoration — while
`tests/fixtures/` pins the formats Snakemake 9.27.2 actually prints.
"""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from snakeboard import dagapi, graph

FIXTURES = Path(__file__).resolve().parent / "fixtures"
DOT = (FIXTURES / "rulegraph.dot").read_text(encoding="utf-8")
SUMMARY = (FIXTURES / "summary.tsv").read_text(encoding="utf-8")


class FakeDag:
    def __init__(self, api, settings):
        self.api = api
        self.settings = settings

    def printrulegraph(self):
        sys.stdout.write(self.api.dot_text)

    def summary(self):
        if self.api.fail_summary:
            raise RuntimeError("summary boom")
        sys.stdout.write(SUMMARY)


class FakeReason:
    def __init__(self, text):
        self.text = text

    def __bool__(self):
        return True

    def __str__(self):
        return self.text


class FakeJob:
    def __init__(self, rule_name, text, inputs=(), outputs=(), wildcards=None,
                 params=None, log=(), shellcmd=None, checkpoint=False):
        self.rule = SimpleNamespace(name=rule_name)
        self.text = text
        self.input = list(inputs)
        self.output = list(outputs)
        self.wildcards = wildcards or {}
        self.params = params
        self.log = list(log)
        self.shellcmd = shellcmd
        self.is_checkpoint = checkpoint


class FakeDagObj:
    """Stands in for the built Workflow.dag the wrapper reads reasons from."""

    def __init__(self, jobs):
        self.jobs = jobs

    def needrun_jobs(self, exclude_finished=False):
        return self.jobs

    def reason(self, job):
        return FakeReason(job.text) if job.text else None


class FakeWorkflowApi:
    def __init__(self, api):
        self.api = api
        self._workflow = SimpleNamespace(dag=FakeDagObj(api.jobs))

    def dag(self, dag_settings=None):
        return FakeDag(self.api, dag_settings)


class FakeApi:
    """Stands in for SnakemakeApi; optionally chdirs like the real one."""

    def __init__(self, dot_text=None, fail_summary=False, chdir=False, jobs=None):
        self.dot_text = DOT if dot_text is None else dot_text
        self.fail_summary = fail_summary
        self.chdir = chdir
        self.workflow_kwargs = None
        text = ("Params have changed since last execution: Union of exclusive "
                "params before and now across all output: before: 2 now: 3")
        self.jobs = jobs if jobs is not None else [
            FakeJob("count", text, inputs=["raw/a.txt"], outputs=["count/a.txt"],
                    wildcards={"s": "a"}, params={"factor": 3}),
            FakeJob("count", text, inputs=["raw/b.txt"], outputs=["count/b.txt"],
                    wildcards={"s": "b"}, params={"factor": 3}),  # dupes dedupe
            FakeJob("slow", "Input files updated by another job: count/a.txt",
                    inputs=["count/a.txt"], outputs=["slow/a.txt"],
                    wildcards={"s": "a"}, checkpoint=True),
        ]

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def workflow(self, resource_settings=None, snakefile=None, workdir=None):
        self.workflow_kwargs = {"resource_settings": resource_settings,
                                "snakefile": snakefile, "workdir": workdir}
        if self.chdir:
            os.chdir(workdir)
        return FakeWorkflowApi(self)


def make_api(**kw):
    def _make():
        return (FakeApi(**kw), SimpleNamespace(cores=1),
                SimpleNamespace(print_dag_as="dot"), SimpleNamespace())
    return _make


class FetchPlumbing(unittest.TestCase):
    def test_captures_dot_and_summary_with_timings(self):
        with tempfile.TemporaryDirectory() as td:
            wf = Path(td)
            (wf / "Snakefile").write_text("rule all:\n    pass\n", encoding="utf-8")
            dot, summary, error, timings, reasons, jobs = dagapi.fetch(
                wf, make_api=make_api())
            self.assertEqual(dot, DOT)
            self.assertEqual(summary, SUMMARY)
            self.assertIsNone(error)
            self.assertEqual(set(timings), {"rulegraph", "summary"})
            for v in timings.values():
                self.assertGreaterEqual(v, 0.0)
            self.assertEqual(reasons, {
                "count": ["Params have changed since last execution: Union of "
                          "exclusive params before and now across all output: "
                          "before: 2 now: 3"],
                "slow": ["Input files updated by another job: count/a.txt"],
            })
            self.assertEqual(jobs["count"], {
                "inputs": ["raw/a.txt", "raw/b.txt"],
                "outputs": ["count/a.txt", "count/b.txt"],
                "wildcards": [{"s": "a"}, {"s": "b"}],
                "log": [],
                "params": {"factor": "3"},
                "shellcmd": None,
                "list": [  # per-job entries, checkpoint flag included

                    {"wildcards": {"s": "a"}, "inputs": ["raw/a.txt"],
                     "outputs": ["count/a.txt"], "params": {"factor": "3"},
                     "log": [], "shellcmd": None, "checkpoint": False},
                    {"wildcards": {"s": "b"}, "inputs": ["raw/b.txt"],
                     "outputs": ["count/b.txt"], "params": {"factor": "3"},
                     "log": [], "shellcmd": None, "checkpoint": False},
                ],
            })
            self.assertTrue(jobs["slow"]["list"][0]["checkpoint"])

    def test_summary_failure_is_isolated(self):
        with tempfile.TemporaryDirectory() as td:
            wf = Path(td)
            (wf / "Snakefile").write_text("rule all:\n    pass\n", encoding="utf-8")
            dot, summary, error, timings, reasons, jobs = dagapi.fetch(
                wf, make_api=make_api(fail_summary=True))
            self.assertEqual(dot, DOT)
            self.assertIsNone(summary)
            self.assertIn("summary boom", error)

    def test_none_dot_is_a_loud_error(self):
        # rule_dot() returns None (printed literally) unless
        # print_dag_as="dot" reaches the DAG settings; never let that
        # become an empty graph on the board.
        with tempfile.TemporaryDirectory() as td:
            wf = Path(td)
            (wf / "Snakefile").write_text("rule all:\n    pass\n", encoding="utf-8")
            with self.assertRaises(RuntimeError) as ctx:
                dagapi.fetch(wf, make_api=make_api(dot_text="None\n"))
            self.assertIn("print_dag_as", str(ctx.exception))

    def test_cwd_is_restored(self):
        with tempfile.TemporaryDirectory() as td:
            wf = Path(td)
            (wf / "Snakefile").write_text("rule all:\n    pass\n", encoding="utf-8")
            before = os.getcwd()
            dagapi.fetch(wf, make_api=make_api(chdir=True))
            self.assertEqual(os.getcwd(), before)


class RecordedFixtures(unittest.TestCase):
    """The formats Snakemake 9.27.2 really prints (recorded 2026-12-09
    from examples/workflow). When a Snakemake upgrade breaks these,
    the fixture — and graph's parsers — are what change."""

    def test_rulegraph_fixture(self):
        rules, edges = graph.parse_rulegraph(DOT)
        self.assertEqual(sorted(rules),
                         ["count", "forecast", "raw", "slow", "summary", "table"])
        self.assertEqual(len(edges), 5)

    def test_summary_fixture(self):
        rows = graph.parse_summary(SUMMARY)
        self.assertEqual(len(rows), 12)
        self.assertEqual({r["status"] for r in rows}, {"missing"})
        self.assertEqual({r["plan"] for r in rows}, {"update pending"})


TINY = '''\
rule all:
    input:
        "done.txt",


rule ok:
    output:
        "ok.txt",
    run:
        open(output[0], "w").write("ok\\n")


rule done:
    input:
        "ok.txt",
    output:
        "done.txt",
    run:
        open(output[0], "w").write(open(input[0]).read() + "done\\n")
'''


class RealApi(unittest.TestCase):
    """One real in-process call per test, against a temp workflow.
    Catches API drift that fixtures cannot (construction, settings)."""

    def test_board_state_via_api(self):
        from snakeboard.graph import board_state

        with tempfile.TemporaryDirectory() as td:
            wf = Path(td)
            (wf / "Snakefile").write_text(TINY, encoding="utf-8")
            before = os.getcwd()
            state = board_state(wf)  # default: in-process
            self.assertEqual(os.getcwd(), before)
            # the "all" pseudo-rule is filtered, as on the CLI path
            self.assertEqual(sorted(state["rules"]), ["done", "ok"])
            self.assertIsNone(state["summary_error"])
            ok = state["rules"]["ok"]
            self.assertEqual(len(ok.outputs), 1)
            self.assertEqual(ok.reasons, ["missing"])
            self.assertEqual(ok.details, ["Missing output files: ok.txt"])
            self.assertEqual(ok.jobs_info["outputs"], ["ok.txt"])
            self.assertEqual(ok.jobs_info["inputs"], [])
            self.assertEqual(state["rules"]["done"].jobs_info["inputs"], ["ok.txt"])
            self.assertEqual(ok.level, 1)
            self.assertEqual(set(state["timings"]), {"rulegraph", "summary"})

    def test_board_state_inside_running_loop(self):
        # The board server calls board_state from Shiny's event loop;
        # Snakemake refuses to nest its own loop there. The wrapper
        # must hop to a worker thread instead of raising.
        import asyncio

        from snakeboard.graph import board_state

        async def call():
            return board_state(wf)

        with tempfile.TemporaryDirectory() as td:
            wf = Path(td)
            (wf / "Snakefile").write_text(TINY, encoding="utf-8")
            state = asyncio.run(call())
            self.assertEqual(sorted(state["rules"]), ["done", "ok"])

    def test_missing_snakefile_raises(self):
        from snakeboard.graph import board_state

        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(RuntimeError) as ctx:
                board_state(Path(td))
            self.assertIn("Snakefile", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
