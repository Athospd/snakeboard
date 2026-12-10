"""The last run's timeline: one bar per job, lanes for parallelism.

Targetsboard's Timeline (#478), adapted to Snakemake's records. Two
sources, in order:

1. The board's own event log (`.snakeboard/events.jsonl`): every
   logger event carries a timestamp (`t`), so job_info -> its
   job_finished/job_error pair gives exact bars, failed jobs
   included. This covers board-started (and board-watched) runs.
2. Per-output provenance (`.snakemake/metadata/`): Snakemake itself
   records start/end per output for *any* run, board or not — the
   fallback for console/cluster runs the board never saw start.
   Failed jobs have no metadata (they wrote no output), so this
   source shows finished jobs only.

Lanes are assigned greedily (a job joins the first lane free at its
start), so the lane count is the run's observed parallelism. Bars
are plain dicts: {rule, label, start, end, status, lane} with epoch
seconds; `status` is done/errored/running (running = no end yet in
source 1).
"""
import base64
import json
from pathlib import Path

from . import events as board_events
from . import graph


def _assign_lanes(bars):
    """Greedy lane packing by start time (in place; returns lane count)."""
    lane_ends = []
    for bar in sorted(bars, key=lambda b: (b["start"], b["end"])):
        for lane, end in enumerate(lane_ends):
            if end <= bar["start"]:
                bar["lane"] = lane
                lane_ends[lane] = bar["end"]
                break
        else:
            bar["lane"] = len(lane_ends)
            lane_ends.append(bar["end"])
    return len(lane_ends)


def _covered(bars):
    """Total seconds covered by at least one bar (the union)."""
    intervals = sorted((b["start"], b["end"]) for b in bars)
    covered, cur_start, cur_end = 0.0, None, None
    for start, end in intervals:
        if cur_start is None:
            cur_start, cur_end = start, end
        elif start <= cur_end:
            cur_end = max(cur_end, end)
        else:
            covered += cur_end - cur_start
            cur_start, cur_end = start, end
    if cur_start is not None:
        covered += cur_end - cur_start
    return covered


def _finish(bars):
    if not bars:
        return {"bars": [], "wall_start": None, "wall_end": None,
                "outside": 0.0, "lanes": 0}
    lanes = _assign_lanes(bars)
    wall_start = min(b["start"] for b in bars)
    wall_end = max(b["end"] for b in bars)
    wall = wall_end - wall_start
    return {"bars": bars, "wall_start": wall_start, "wall_end": wall_end,
            "outside": max(0.0, wall - _covered(bars)), "lanes": lanes}


def _from_events(events_path):
    events = board_events.read_events(events_path)
    jobs = {}
    order = []
    last_t = None
    for e in events:
        t = e.get("t")
        if t is not None:
            last_t = t
        ev = e.get("event")
        if ev == "job_info":
            jobs[e["jobid"]] = {
                "rule": e["rule_name"],
                "label": "; ".join(f"{k}={v}" for k, v in
                                   sorted((e.get("wildcards") or {}).items())),
                "start": t, "end": None, "status": "running", "lane": 0,
            }
            order.append(e["jobid"])
        elif ev == "job_finished" and e.get("job_id") in jobs:
            job = jobs[e["job_id"]]
            job["end"], job["status"] = t, "done"
        elif ev == "job_error" and e.get("jobid") in jobs:
            job = jobs[e["jobid"]]
            job["end"], job["status"] = t, "errored"
    bars = []
    for jobid in order:
        job = jobs[jobid]
        if job["start"] is None:
            continue
        if job["end"] is None:
            job["end"] = last_t if last_t is not None else job["start"]
        bars.append(job)
    return bars


def _from_metadata(workflow_dir, output_rule):
    meta_dir = Path(workflow_dir) / ".snakemake" / "metadata"
    if not meta_dir.is_dir():
        return []
    bars = []
    for meta_file in meta_dir.iterdir():
        try:
            output = base64.b64decode(meta_file.name).decode("utf-8")
            data = json.loads(meta_file.read_text(encoding="utf-8"))
            start, end = float(data["starttime"]), float(data["endtime"])
        except Exception:
            continue
        bars.append({
            "rule": output_rule.get(output, "?"),
            "label": output,
            "start": start, "end": end, "status": "done", "lane": 0,
        })
    return bars


def build_timeline(workflow_dir, events_path=None, output_rule=None):
    """The last run's timeline (see module docstring for sources).

    `output_rule` maps output file -> rule name for the metadata
    source (from the current board state); computed via
    graph.board_state when not given."""
    workflow_dir = Path(workflow_dir)
    if events_path is None:
        events_path = workflow_dir / ".snakeboard" / "events.jsonl"
    bars = _from_events(events_path) if Path(events_path).exists() else []
    if not bars:
        if output_rule is None:
            try:
                state = graph.board_state(workflow_dir)
                output_rule = {o["output_file"]: name
                               for name, rule in state["rules"].items()
                               for o in rule.outputs}
            except Exception:
                output_rule = {}
        bars = _from_metadata(workflow_dir, output_rule or {})
    return _finish(bars)


def statuses_at(timeline, when):
    """Per-rule status as of epoch `when`, from timeline bars:
    errored (a job failed by then) > running (a job spans `when`) >
    uptodate (all the rule's bars ended) > outdated (not started)."""
    by_rule = {}
    for bar in timeline["bars"]:
        by_rule.setdefault(bar["rule"], []).append(bar)
    out = {}
    for rule, bars in by_rule.items():
        if any(b["status"] == "errored" and b["end"] <= when for b in bars):
            out[rule] = "errored"
        elif any(b["start"] <= when < b["end"] for b in bars):
            out[rule] = "running"
        elif all(b["end"] <= when for b in bars):
            out[rule] = "uptodate"
        else:
            out[rule] = "outdated"
    return out


def format_seconds(seconds):
    seconds = float(seconds)
    if seconds < 60:
        return f"{seconds:.1f} s"
    minutes, sec = divmod(seconds, 60)
    if minutes < 60:
        return f"{int(minutes)}m {sec:.0f}s"
    hours, minutes = divmod(minutes, 60)
    return f"{int(hours)}h {int(minutes)}m"
