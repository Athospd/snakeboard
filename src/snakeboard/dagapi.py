"""The in-process Snakemake API, behind one small wrapper.

This module is the only place that touches `snakemake.api` internals.
That confinement is deliberate (the lesson of ADR 0002 in the R board's
repository): the DAG API is not a stable public interface, its classes
and settings move between Snakemake versions, and when they do, this
file — tested against recorded fixture output in `tests/fixtures/` —
is where the breakage is fixed, not scattered through the board.

What the board needs from a refresh is two printed artifacts, captured
and handed to `graph.parse_rulegraph` / `graph.parse_summary`:

- the rule graph as DOT (`DAGSettings(print_dag_as="dot")` is required;
  without it `rule_dot()` returns None and the print is literally
  "None" — the wrapper treats that as an error, loudly)
- the summary table, same TSV the CLI prints

plus, from the DAG the summary build leaves behind, each rule's
detailed rerun reasons (see `_extract_reasons`).

Execution is not done here: runs still go through the `Runner`
subprocess, so a workflow's jobs (and their failures) behave exactly
as they do from the command line. Only reading state is in-process,
which took a refresh on the example workflow from ~3.5 s of CLI
spawning to ~0.15 s after import.

Failures: a rule-graph failure raises RuntimeError (mirroring the CLI
path in `graph.board_state`); a summary failure is isolated and
returned as `summary_error`, again mirroring the CLI. The process
working directory is restored whatever happens — the API changes it
to the workflow's, and a board server must not drift.
"""
import asyncio
import concurrent.futures
import contextlib
import io
import os
import time
from collections import namedtuple
from pathlib import Path

FetchResult = namedtuple(
    "FetchResult", ["dot", "summary", "summary_error", "timings", "reasons", "jobs"])

_EXECUTOR = None


def _executor():
    """One worker thread for fetches made from a running event loop.

    Snakemake refuses to run inside an already-running loop (its
    NestedCoroutineError says to spawn a separate process instead);
    a board server is exactly such a host. One worker also serializes
    fetches, which matters because the API moves the process working
    directory and reconfigures the global Snakemake logger.
    """
    global _EXECUTOR
    if _EXECUTOR is None:
        _EXECUTOR = concurrent.futures.ThreadPoolExecutor(
            max_workers=1, thread_name_prefix="snakeboard-dagapi")
    return _EXECUTOR


def _default_make_api():
    from snakemake.api import SnakemakeApi
    from snakemake.settings.types import DAGSettings, ResourceSettings

    return (SnakemakeApi(), ResourceSettings(cores=1),
            DAGSettings(print_dag_as="dot"), DAGSettings())


def _capture(fn):
    buf = io.StringIO()
    t0 = time.perf_counter()
    with contextlib.redirect_stdout(buf):
        fn()
    return buf.getvalue(), time.perf_counter() - t0


def _snakefile_for(workflow_dir: Path) -> Path:
    if workflow_dir.is_file():
        return workflow_dir
    for name in ("Snakefile", "snakefile"):
        candidate = workflow_dir / name
        if candidate.exists():
            return candidate
    return workflow_dir / "Snakefile"  # the API raises a clear error for it


def _extract_reasons(wf_api):
    """{rule name: [detailed reason strings]} from the built DAG.

    The summary above gives coarse statuses ("params changed"); the
    DAG's per-job Reason objects carry the specifics ("Params have
    changed since last execution: … before: 2 now: 3", "Input files
    updated by another job: count/a.txt"). This reaches through
    `wf_api._workflow.dag` — private internals, confined to this
    module by design. Any failure degrades to {} and the caller falls
    back to the coarse summary reasons.
    """
    try:
        dag = wf_api._workflow.dag
        reasons = {}
        for job in dag.needrun_jobs(exclude_finished=False):
            reason = dag.reason(job)
            if reason:
                reasons.setdefault(job.rule.name, set()).add(str(reason))
        return {name: sorted(texts) for name, texts in reasons.items()}
    except Exception:
        return {}


def _normalize_params(params):
    if params is None:
        return None
    try:
        as_dict = {str(k): str(v) for k, v in dict(params).items()}
        return as_dict or None
    except Exception:
        try:
            as_list = [str(v) for v in params]
            return as_list or None
        except Exception:
            return str(params)


def _extract_jobs(wf_api):
    """{rule name: {inputs, outputs, wildcards, log, params, shellcmd}}.

    Per-job data for the details pane, unioned over the rule's jobs.
    Same confined-internals caveat as `_extract_reasons`; any failure
    degrades to {} and the pane falls back to summary/metadata data.
    """
    try:
        dag = wf_api._workflow.dag
        jobs = {}
        for job in dag.jobs:
            info = jobs.setdefault(job.rule.name, {
                "inputs": set(), "outputs": set(), "wildcards": [],
                "log": set(), "params": None, "shellcmd": None, "list": []})
            entry = {
                "wildcards": {str(k): str(v) for k, v in dict(job.wildcards).items()},
                "inputs": [str(v) for v in getattr(job, "input", []) or []],
                "outputs": [str(v) for v in getattr(job, "output", []) or []],
                "params": _normalize_params(getattr(job, "params", None)),
                "log": [str(v) for v in getattr(job, "log", []) or []],
                "shellcmd": str(job.shellcmd) if getattr(job, "shellcmd", None) else None,
                "checkpoint": bool(getattr(job, "is_checkpoint", False)
                                   or getattr(job.rule, "is_checkpoint", False)),
            }
            info["list"].append(entry)
            for key in ("inputs", "outputs", "log"):
                info[key].update(entry[key])
            if entry["wildcards"]:
                info["wildcards"].append(entry["wildcards"])
            if info["params"] is None:
                info["params"] = entry["params"]
            if info["shellcmd"] is None:
                info["shellcmd"] = entry["shellcmd"]
        return {name: {**info,
                       "inputs": sorted(info["inputs"]),
                       "outputs": sorted(info["outputs"]),
                       "log": sorted(info["log"])}
                for name, info in jobs.items()}
    except Exception:
        return {}


def fetch(workflow_dir, make_api=None):
    """FetchResult(dot, summary, summary_error, timings, reasons, jobs).

    `make_api()` returns (api, resource_settings, dag_dot_settings,
    dag_plain_settings); injectable for tests. Raises RuntimeError if
    the rule graph cannot be produced. Safe to call from a running
    event loop (see `_executor`).
    """
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return _fetch_sync(workflow_dir, make_api)
    return _executor().submit(_fetch_sync, workflow_dir, make_api).result()


def _fetch_sync(workflow_dir, make_api=None):
    if make_api is None:
        make_api = _default_make_api
    workflow_dir = Path(workflow_dir).resolve()
    workdir = workflow_dir if workflow_dir.is_dir() else workflow_dir.parent
    snakefile = _snakefile_for(workflow_dir)
    api, resource_settings, dag_dot_settings, dag_plain_settings = make_api()
    timings = {}
    before = os.getcwd()
    try:
        with api as a:
            wf_api = a.workflow(resource_settings=resource_settings,
                                snakefile=snakefile, workdir=workdir)
            dag = wf_api.dag(dag_settings=dag_dot_settings)
            dot, timings["rulegraph"] = _capture(dag.printrulegraph)
            if not dot.strip() or dot.strip() == "None":
                raise RuntimeError(
                    "snakemake printrulegraph produced no DOT "
                    f"(got {dot[:200]!r}); print_dag_as='dot' is required "
                    "for rule_dot() in this Snakemake version")

            dag = wf_api.dag(dag_settings=dag_plain_settings)
            try:
                summary, timings["summary"] = _capture(dag.summary)
                summary_error = None
            except Exception as e:
                summary, summary_error = None, (str(e)[-800:] or repr(e))
                timings.setdefault("summary", 0.0)
            reasons = _extract_reasons(wf_api)
            jobs = _extract_jobs(wf_api)
    except RuntimeError:
        raise
    except Exception as e:
        # construction and rule-graph failures alike: one error type for
        # callers, mirroring graph.board_state's CLI path
        raise RuntimeError(str(e)[-500:] or repr(e)) from e
    finally:
        if os.getcwd() != before:
            try:
                os.chdir(before)
            except OSError:
                pass
    return FetchResult(dot, summary, summary_error, timings, reasons, jobs)
