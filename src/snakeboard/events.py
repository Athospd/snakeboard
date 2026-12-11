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
    wc_of = {}
    running = set()
    detail = None
    for e in events:
        ev = e.get("event")
        if ev == "run_info":
            # stats seed (and may re-seed, from a watched log mid-run):
            # update totals without resetting done/errored counts
            for rule, n in e.get("stats", {}).items():
                if rule in ("total", "all"):
                    continue
                if rule in per_rule:
                    per_rule[rule]["total"] = n
                else:
                    per_rule[rule] = {"total": n, "done": 0, "errored": 0}
        elif ev == "job_retried":
            # a watched retry of a job that errored earlier (#6): the
            # attempt replaces the error, so un-settle it (the retry's
            # finish will count the job done, once)
            rule = e.get("rule_name")
            if not rule:
                continue
            err = errors.get(rule)
            if err is not None and _wc_key(err.get("wildcards")) == \
                    _wc_key(e.get("wildcards")):
                del errors[rule]
                per_rule.setdefault(rule, {"total": 1, "done": 0,
                                           "errored": 0})
                per_rule[rule]["errored"] -= 1
                per_rule[rule]["done"] -= 1
        elif ev == "job_info":
            rule_of[e["jobid"]] = e["rule_name"]
            wc_of[e["jobid"]] = e.get("wildcards") or {}
            per_rule.setdefault(e["rule_name"], {"total": 1, "done": 0, "errored": 0})
            running.add(e["jobid"])
        elif ev == "job_finished":
            running.discard(e.get("job_id"))
            rule = rule_of.get(e.get("job_id"))
            if rule is not None:
                per_rule[rule]["done"] += 1
        elif ev == "job_error":
            running.discard(e.get("jobid"))
            rule = e.get("rule_name")
            if not rule:
                # a group job's error (watched logs): no single rule
                # owns it, and the detail must not leak to the next error
                detail = None
                continue
            per_rule.setdefault(rule, {"total": 1, "done": 0, "errored": 0})
            per_rule[rule]["errored"] += 1
            per_rule[rule]["done"] += 1
            errors[rule] = {"job": e, "detail": detail or e.get("msg", ""),
                            "wildcards": wc_of.get(e.get("jobid")) or e.get("wildcards") or {}}
            detail = None
        elif ev == "error" and "RuleException" in e.get("msg", ""):
            detail = e["msg"]
    running_rules = {rule_of[j] for j in running if j in rule_of}
    return running_rules, per_rule, errors


def _wc_key(wildcards):
    return tuple(sorted((wildcards or {}).items()))


def job_statuses(events):
    """{(rule, wildcards_key): "running" | "done" | "errored"} for one run.

    Replays the logger events by job id: job_info starts a job (its
    wildcards name it), job_finished/job_error settle it (finished
    names its job `job_id`, the others `jobid`).
    """
    by_jobid, out = {}, {}
    for e in events:
        ev = e.get("event")
        if ev == "job_info":
            key = (e["rule_name"], _wc_key(e.get("wildcards")))
            by_jobid[e["jobid"]] = key
            out[key] = "running"
        elif ev == "job_finished":
            key = by_jobid.get(e.get("job_id"))
            if key:
                out[key] = "done"
        elif ev == "job_error":
            key = by_jobid.get(e.get("jobid")) or (
                e.get("rule_name"), _wc_key(e.get("wildcards")))
            if key[0]:
                out[key] = "errored"
        elif ev == "job_retried" and e.get("rule_name"):
            out[(e["rule_name"], _wc_key(e.get("wildcards")))] = "running"
    return out


def checkpoint_done(events, checkpoint_keys):
    """{(rule, wildcards_key)} of checkpoint jobs finished in these events.

    A checkpoint finishing mid-run can change the DAG itself (its
    output decides downstream jobs), which is the board's cue to
    redraw mid-run rather than at the end.
    """
    by_jobid, done = {}, set()
    for e in events:
        ev = e.get("event")
        if ev == "job_info":
            by_jobid[e["jobid"]] = (e["rule_name"], _wc_key(e.get("wildcards")))
        elif ev == "job_finished":
            key = by_jobid.get(e.get("job_id"))
            if key in checkpoint_keys:
                done.add(key)
    return done


def branch_list(rule, errors=None, live=None, cap=50):
    """The widget's unfold payload for one rule: (branches, more).

    Each branch is {name, position, status, label?}: position is the
    job's 1-based index in the DAG's job order (how a branch click
    identifies it), status a node type. Order: errored, running,
    outdated, uptodate, then position — the R board's order. `live`
    is job_statuses() during a run; `errors` is run_progress's or the
    recorder's errors (wildcards may be absent in old records, in
    which case the rule's pending jobs read as errored).
    """
    errors = errors or {}
    live = live or {}
    jobs = (rule.jobs_info or {}).get("list") or []
    rows_by_output = {o["output_file"]: o for o in rule.outputs}
    err = errors.get(rule.name) or {}
    err_key = _wc_key(err.get("wildcards")) if err else None
    branches = []
    for idx, job in enumerate(jobs, start=1):
        key = (rule.name, _wc_key(job.get("wildcards")))
        label = ";".join(f"{k}={v}" for k, v in (job.get("wildcards") or {}).items()) or None
        live_status = live.get(key)
        rows = [rows_by_output.get(o) for o in job.get("outputs") or []]
        all_ok = bool(rows) and all(r and r.get("status") == "ok" for r in rows)
        if live_status == "errored" or (err and err_key and err_key == key[1]):
            status = "errored"
        elif live_status == "running":
            status = "running"
        elif live_status == "done" or all_ok:
            status = "uptodate"
        elif err and not err_key:
            status = "errored"
        else:
            status = "outdated"
        name = (job.get("outputs") or [None])[0] or label or f"{rule.name}[{idx}]"
        branch = {"name": name, "position": idx, "status": status}
        if label:
            branch["label"] = label
        branches.append(branch)
    rank = {"errored": 0, "running": 1, "outdated": 2, "uptodate": 3}
    branches.sort(key=lambda b: (rank[b["status"]], b["position"]))
    return branches[:cap], max(0, len(branches) - cap)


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
