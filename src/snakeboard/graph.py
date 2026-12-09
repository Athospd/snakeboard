"""Snakemake's workflow, as the board's nodes, edges and statuses.

A node is a rule, the way a pattern is one target on the board: its jobs
(one per wildcard value) are its branches. Statuses and reasons come from
``snakemake --summary``, which says per output file whether it is up to
date and, if not, why.

Both are read in-process through `snakeboard.dagapi` (the one confined
wrapper around `snakemake.api`), which brings a refresh on a small
workflow from ~3.5 s of CLI spawning to ~0.15 s. The CLI path remains
as a fallback (`board_state(..., use_api=False)`, the board's
`--via-cli` flag) and as the injectable seam the unit tests use. The
CLI fallback carries only the coarse summary statuses; detailed
rerun reasons (`Rule.details`) come from the in-process path.
"""
import base64
import csv
import io
import json
import re
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path


def snakemake_cmd() -> list:
    """How to invoke Snakemake: the `snakemake` script if there is one,
    else this interpreter's module (so a board launched from a venv finds
    that venv's Snakemake)."""
    exe = shutil.which("snakemake")
    if exe:
        return [exe]
    return [sys.executable, "-m", "snakemake"]


def run_snakemake(workflow_dir, *args, timeout=120, runner=None):
    """Run Snakemake in `workflow_dir`; return (completed process, seconds).

    `runner(cmd, cwd, timeout)` is injectable for tests.
    """
    cmd = [*snakemake_cmd(), *args]
    cwd = str(workflow_dir)
    t0 = time.time()
    if runner is None:
        out = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True,
                             timeout=timeout, encoding="utf-8", errors="replace")
    else:
        out = runner(cmd, cwd, timeout)
    return out, time.time() - t0


@dataclass
class Rule:
    name: str
    outputs: list = field(default_factory=list)  # rows of --summary
    level: int = 1
    details: list = field(default_factory=list)  # detailed rerun reasons (in-process path)
    jobs_info: dict = field(default_factory=dict)  # per-rule job inputs/outputs/params (in-process)

    @property
    def pending(self):
        return [o for o in self.outputs if o["plan"] != "no update"]

    @property
    def reasons(self):
        return sorted({o["status"] for o in self.pending})


def parse_rulegraph(text: str):
    """Rules and their edges, from `snakemake --rulegraph` (DOT)."""
    labels = dict(re.findall(r'^\s*(\d+)\s*\[label\s*=\s*"([^"]+)"', text, re.M))
    edges = [(labels[a], labels[b]) for a, b in re.findall(r"^\s*(\d+) -> (\d+)", text, re.M)
             if a in labels and b in labels]
    rules = [r for r in labels.values() if r != "all"]
    edges = [(a, b) for a, b in edges if "all" not in (a, b)]
    return rules, edges


def parse_summary(text: str):
    """One row per output file: output_file, date, rule, log-file(s), status, plan.

    Snakemake prints other lines before the table, so the header is found
    first. Returns None if there is no table.
    """
    idx = text.find("output_file")
    if idx < 0:
        return None
    return list(csv.DictReader(io.StringIO(text[idx:]), delimiter="\t"))


def levels(rules, edges):
    """Longest path from a root, per rule: the board's layout level."""
    level = {r: 1 for r in rules}
    for _ in rules:  # rules are few and the graph is a DAG; this converges
        for a, b in edges:
            if a in level and b in level:
                level[b] = max(level[b], level[a] + 1)
    return level


def metadata_for(workflow_dir, output_file):
    """The provenance record Snakemake kept for one output, or None.

    One JSON file per output under `.snakemake/metadata/`, named by the
    base64 of the output path: params and code as built, input
    checksums, shell command, log paths, start/end times. Absent for
    outputs never built (and for the rule that failed building them).
    """
    name = base64.b64encode(output_file.encode()).decode()
    path = Path(workflow_dir) / ".snakemake" / "metadata" / name
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _assemble(workflow_dir, rules, edges, rows, error, timings, reasons=None, jobs=None):
    by_rule = {r: Rule(r) for r in rules}
    for row in rows or []:
        if row["rule"] in by_rule:
            metadata = metadata_for(workflow_dir, row["output_file"])
            if metadata is not None:
                row = {**row, "metadata": metadata}
            by_rule[row["rule"]].outputs.append(row)
    for r, lv in levels(rules, edges).items():
        by_rule[r].level = lv
    if reasons:
        for name, texts in reasons.items():
            if name in by_rule:
                by_rule[name].details = list(texts)
    if jobs:
        for name, info in jobs.items():
            if name in by_rule:
                by_rule[name].jobs_info = info
    return {"rules": by_rule, "edges": edges, "summary_error": error,
            "timings": timings, "workflow_dir": Path(workflow_dir)}


def invalidate_outputs(workflow_dir, output_files):
    """Delete outputs and their provenance records; return what was removed.

    The snakeboard analog of invalidating a target: with the file and
    its `.snakemake/metadata/` record gone, the next summary reads
    "missing" and the rule reruns. (The API's delete_output removes
    *all* target outputs; invalidation here is per rule, like the
    R board's.)
    """
    removed = []
    for f in output_files:
        path = Path(workflow_dir) / f
        meta = (Path(workflow_dir) / ".snakemake" / "metadata"
                / base64.b64encode(f.encode()).decode())
        for p in (path, meta):
            try:
                p.unlink()
                if f not in removed:
                    removed.append(f)
            except OSError:
                pass
    return removed


def rerun_command(rules, cores=2):
    """The command that rebuilds these rules (and their downstream).

    Deliberately no `--until`: in Snakemake 9.27, `--until` targets
    ignore provenance triggers (params/code changes), so
    `--forcerun <rule> --until <outputs>` silently runs zero jobs
    (verified). `--forcerun` alone rebuilds the rule and everything
    downstream of it — the same semantics as running one target in
    the R board.
    """
    import shlex

    if isinstance(rules, str):
        rules = [rules]
    args = ["snakemake", "--cores", str(cores), "--keep-going",
            "--forcerun", *rules]
    return shlex.join(args)


def board_state(workflow_dir, runner=None, use_api=True):
    """Everything the board draws: rules (with outputs and reasons), edges, timings.

    In-process via `snakeboard.dagapi` by default; `use_api=False` (or an
    injected `runner`) reads through CLI subprocesses instead — the
    fallback for when the internal API moves under us.
    """
    if runner is None and use_api:
        from . import dagapi

        fetched = dagapi.fetch(workflow_dir)
        rules, edges = parse_rulegraph(fetched.dot)
        rows = parse_summary(fetched.summary) if fetched.summary else None
        return _assemble(workflow_dir, rules, edges, rows, fetched.summary_error,
                         fetched.timings, reasons=fetched.reasons, jobs=fetched.jobs)

    out, t_graph = run_snakemake(workflow_dir, "--rulegraph", runner=runner)
    if out.returncode != 0:
        raise RuntimeError(out.stderr[-500:])
    rules, edges = parse_rulegraph(out.stdout)

    out, t_summary = run_snakemake(workflow_dir, "--summary", runner=runner)
    if out.returncode == 0:
        rows, error = parse_summary(out.stdout), None
    else:
        rows, error = None, out.stderr[-800:]

    return _assemble(workflow_dir, rules, edges, rows, error,
                     {"rulegraph": t_graph, "summary": t_summary})
