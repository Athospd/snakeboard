"""Run records: what the board watched, kept past a restart.

One JSON object per watched run, appended to
`<workflow>/.snakeboard/runs.jsonl` when the run ends. Snakemake
itself keeps no failure record (`--summary` says only "missing" for a
failed rule), so without this the board's red nodes vanish on
restart; with it, the last run's errors re-seed the board — the
workflow-side counterpart of the R board's stage-two recorder design.

v1 scope, deliberately small: records are written at run end (a crash
mid-write can lose the last one), only the *latest* record's errors
recolor the board, and the UI list shows outcomes only. Browsing past
runs is later work (see PORTING_PLAN.md's stage-two section).
"""
import json
from pathlib import Path


def classify_outcome(errors, stopped, exit_code):
    """errored | stopped | crashed | succeeded, in that precedence.

    Stopped (the author pressed Stop) wins over errored: a stopped
    run's partial job errors are the stop's consequence, not a
    failure to act on. Crashed means the run itself was lost (killed,
    nonzero exit with no job errors) — distinct from errored, where
    the pipeline's code failed.
    """
    if stopped:
        return "stopped"
    if errors:
        return "errored"
    if exit_code not in (0, None):
        return "crashed"
    return "succeeded"


def build_record(started_at, ended_at, per_rule, errors, *,
                 stopped=False, exit_code=None, trigger="board"):
    """One run record, from `events.run_progress`'s outputs."""
    return {
        "version": 1,
        "started_at": started_at,
        "ended_at": ended_at,
        "trigger": trigger,
        "outcome": classify_outcome(errors, stopped, exit_code),
        "exit_code": exit_code,
        "rules": {
            name: {"total": v["total"], "done": v["done"],
                   "errored": v["errored"]}
            for name, v in per_rule.items()
        },
        "errors": {
            name: {"detail": e.get("detail", ""),
                   "log": list(e["job"].get("log", [])),
                   "wildcards": e.get("wildcards") or {}}
            for name, e in errors.items()
        },
    }


def append_record(path, record):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(record) + "\n")


def read_records(path):
    """All records in file order; malformed lines are skipped."""
    path = Path(path)
    if not path.exists():
        return []
    records = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except ValueError:
            continue
        if isinstance(record, dict):
            records.append(record)
    return records


def last_errors(records):
    """The latest record's errors, in `run_progress`'s shape.

    Feeds `idle_statuses` (which still requires the rule to be pending
    under the current summary, so a rule fixed since the run does not
    stay red) and the problem pane's error branch.
    """
    if not records:
        return {}
    errors = records[-1].get("errors") or {}
    return {
        name: {"job": {"log": list(info.get("log", [])),
                       "msg": info.get("detail", "")},
               "detail": info.get("detail", ""),
               "wildcards": info.get("wildcards") or {}}
        for name, info in errors.items()
    }


def format_record_line(record):
    """One sidebar line: `12:03:15 — errored (7 done, 1 errored)`."""
    rules = record.get("rules") or {}
    done = sum(v.get("done", 0) for v in rules.values())
    errored = sum(v.get("errored", 0) for v in rules.values())
    ended = str(record.get("ended_at", ""))[11:19] or "?"
    return f"{ended} — {record.get('outcome', 'unknown')} ({done} done, {errored} errored)"
