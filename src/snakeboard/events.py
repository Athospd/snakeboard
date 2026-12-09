"""One run's logger events, folded into the board's statuses.

The events are the JSON lines the logger plugin
(`snakemake_logger_plugin_snakeboard`) writes, one per Snakemake log
event: pushed events the board polls, rather than a status recomputed
from scratch.

The quirks that matter, all found by the spike that this package was
promoted from:

- `run_info` carries `stats`, the planned jobs per rule, before any job
  starts: branch totals are known from the first moment.
- `job_finished` names its job `job_id`, not `jobid` like the others.
- The exception arrives in an `error` event just before its `job_error`,
  so the detail is kept aside for the next matching error.
"""
import json
from pathlib import Path


def node_type(status):
    """The widget's node type for a host status word."""
    return status if status in ("uptodate", "outdated", "running", "errored") else "outdated"


def console_tail(path, limit=4000):
    """The last `limit` characters of a captured console log, or "".

    Snakemake's own console output matters on POSIX, where `run:` jobs
    run as spawned subprocesses: their exceptions print to the child's
    stderr and never reach logger plugins (on Windows jobs run in
    threads and the exception arrives as an `error` event instead).
    The runner captures the console to a file so the problem pane can
    show the tail either way.
    """
    path = Path(path)
    if not path.exists():
        return ""
    with open(path, "rb") as f:
        f.seek(0, 2)
        size = f.tell()
        f.seek(max(0, size - 65536))
        data = f.read()
    return data.decode("utf-8", errors="replace")[-limit:]


def read_events(path):
    """The JSON lines in the events file; [] when there is none (yet)."""
    path = Path(path)
    if not path.exists():
        return []
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def run_progress(events):
    """Per rule: running jobs, done, errored, total; and the errors.

    Returns (running_rules, per_rule, errors) where per_rule maps a rule
    name to {"total", "done", "errored"} and errors maps a rule name to
    {"job": event, "detail": text}.
    """
    rule_of, per_rule, errors = {}, {}, {}
    running = set()
    detail = None
    for e in events:
        ev = e.get("event")
        if ev == "run_info":
            for rule, n in e.get("stats", {}).items():
                if rule not in ("total", "all"):
                    per_rule[rule] = {"total": n, "done": 0, "errored": 0}
        elif ev == "job_info":
            rule_of[e["jobid"]] = e["rule_name"]
            per_rule.setdefault(e["rule_name"], {"total": 1, "done": 0, "errored": 0})
            running.add(e["jobid"])
        elif ev == "job_finished":
            running.discard(e.get("job_id"))
            rule = rule_of.get(e.get("job_id"))
            if rule is not None:
                per_rule[rule]["done"] += 1
        elif ev == "job_error":
            running.discard(e.get("jobid"))
            rule = e["rule_name"]
            per_rule.setdefault(rule, {"total": 1, "done": 0, "errored": 0})
            per_rule[rule]["errored"] += 1
            per_rule[rule]["done"] += 1
            errors[rule] = {"job": e, "detail": detail or e.get("msg", "")}
            detail = None
        elif ev == "error" and "RuleException" in e.get("msg", ""):
            detail = e["msg"]
    running_rules = {rule_of[j] for j in running if j in rule_of}
    return running_rules, per_rule, errors


def idle_statuses(state, errors):
    """Statuses between runs: from --summary (via the rules' pending
    outputs and reasons), with the last run's errors kept on top.

    `state` is a `graph.board_state()` dict; `errors` is `run_progress`'s
    third return value ({} before any run has been watched).
    """
    out = {}
    for r in state["rules"].values():
        if r.name in errors and r.pending:
            out[r.name] = ("errored", "errored in the last run")
        elif r.pending:
            details = getattr(r, "details", None) or []
            if details:
                # the specific sentences ("before: 2 now: 3"); cap the
                # node description, the preview pane lists them all
                text = "; ".join(details[:3])
                if len(details) > 3:
                    text += f"; … +{len(details) - 3} more"
                out[r.name] = ("outdated", text)
            else:
                out[r.name] = ("outdated", "; ".join(r.reasons))
        else:
            out[r.name] = ("uptodate", "")
    return out
