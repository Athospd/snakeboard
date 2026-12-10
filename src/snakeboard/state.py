"""What the board shows, readable from any process: `tar_board_state()`'s
counterpart for snakeboard.

`board_state(workflow)` assembles, without a browser and without
starting anything:

- `board`: the board serving this workflow, recorded in
  `.snakeboard/board.json` by the `snakeboard` launcher (url, pid,
  alive — probed over HTTP, so a stale file from a dead board reads
  as not alive), or None;
- `rules`: per rule, its status (from `snakemake --summary`, with a
  rule in the last recorded run's errors read as errored), the coarse
  summary statuses, and the specific rerun-reason sentences;
- `problems`: per errored rule, the recorded error, its job log(s),
  wildcards, and the copyable one-rule rerun command — plus the tail
  of `.snakeboard/console.log` (where POSIX job exceptions land);
- `last_run`: the recorder's latest run record, or None;
- `errors`: anything that could not be read (e.g. the Snakefile fails
  to load), as strings.

Run it as `snakeboard state [--workflow DIR] [--json] [--rule NAME]`
or from Python: `from snakeboard.state import board_state`.
"""
import json
import os
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from . import graph, recorder
from . import timeline as board_timeline

BOARD_FILE = "board.json"


def board_file(workflow_dir):
    return Path(workflow_dir) / ".snakeboard" / BOARD_FILE


def write_board_file(workflow_dir, url, host, port, pid=None):
    path = board_file(workflow_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    data = {"url": url, "host": host, "port": port,
            "pid": os.getpid() if pid is None else pid,
            "workflow": str(Path(workflow_dir).resolve()),
            "started_at": datetime.now(timezone.utc).isoformat()}
    path.write_text(json.dumps(data, indent=1), encoding="utf-8")
    return data


def remove_board_file(workflow_dir, pid=None):
    """Remove the board file if it is this process's (pid match)."""
    path = board_file(workflow_dir)
    pid = os.getpid() if pid is None else pid
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if data.get("pid") == pid:
            path.unlink()
            return True
    except (OSError, ValueError):
        pass
    return False


def _probe(url, timeout=1.0):
    try:
        with urllib.request.urlopen(url + "/", timeout=timeout) as r:
            return r.status == 200
    except (urllib.error.URLError, OSError, ValueError):
        return False


def read_board(workflow_dir):
    """The recorded board on this workflow, with an `alive` probe."""
    path = board_file(workflow_dir)
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    board = dict(data)
    board["alive"] = _probe(str(data.get("url", ""))) if data.get("url") else False
    return board


def _status(rule, in_errors):
    if in_errors:
        return "errored"
    if rule.outputs and not rule.pending:
        return "up to date"
    if rule.outputs:
        return "outdated"
    return "unknown"


def board_state(workflow_dir, probe=True):
    """The board's-eye view of a workflow, as a JSON-able dict."""
    workflow_dir = Path(workflow_dir)
    state = {"workflow": str(workflow_dir.resolve()),
             "board": read_board(workflow_dir) if probe else None,
             "rules": [], "problems": [], "last_run": None,
             "timeline": {"bars": [], "wall_seconds": 0.0,
                          "outside_seconds": 0.0, "lanes": 0},
             "console_tail": None, "errors": []}
    if state["board"] is not None and not probe:
        state["board"] = {**state["board"], "alive": None}

    runs_path = workflow_dir / ".snakeboard" / "runs.jsonl"
    records = recorder.read_records(runs_path)
    if records:
        state["last_run"] = records[-1]
    errors = recorder.last_errors(records)

    console_path = workflow_dir / ".snakeboard" / "console.log"
    if console_path.exists():
        try:
            lines = console_path.read_text(
                encoding="utf-8", errors="replace").splitlines()
            state["console_tail"] = lines[-30:]
        except OSError:
            pass

    try:
        fetched = graph.board_state(workflow_dir)
    except Exception as e:  # Snakefile fails to load, etc.
        state["errors"].append(str(e)[-800:])
        return state

    if fetched.get("summary_error"):
        state["errors"].append(str(fetched["summary_error"])[-800:])

    for name in sorted(fetched["rules"]):
        rule = fetched["rules"][name]
        state["rules"].append({
            "name": name,
            "status": _status(rule, name in errors),
            "summary_statuses": sorted({o["status"] for o in rule.outputs}),
            "reasons": list(rule.details),          # specific sentences
            "coarse_reasons": list(rule.reasons),   # summary statuses
            "outputs": [o["output_file"] for o in rule.outputs],
            "pending_outputs": [o["output_file"] for o in rule.pending],
            "log": sorted({log for o in rule.outputs
                           for log in (o.get("log-file(s)") or "").split()
                           if log and log != "-"}) if rule.outputs else [],
        })

    try:
        fetched_rules = fetched["rules"]
        output_rule = {o["output_file"]: name
                       for name, rule in fetched_rules.items()
                       for o in rule.outputs}
        tl = board_timeline.build_timeline(
            workflow_dir,
            workflow_dir / ".snakeboard" / "events.jsonl",
            output_rule=output_rule)
        if tl["bars"]:
            state["timeline"] = {
                "bars": tl["bars"][:2000],
                "wall_seconds": tl["wall_end"] - tl["wall_start"],
                "outside_seconds": tl["outside"],
                "lanes": tl["lanes"],
                "truncated": len(tl["bars"]) > 2000,
            }
    except Exception:
        pass  # timeline is best-effort; rules/problems above stand

    for name in sorted(errors):
        info = errors[name]
        state["problems"].append({
            "rule": name,
            "error": info.get("detail") or info.get("job", {}).get("msg", ""),
            "log": list(info.get("job", {}).get("log", [])),
            "wildcards": info.get("wildcards") or {},
            "reproduce": graph.rerun_command(name),
        })
    return state


def format_state(state, rule=None):
    """A short human summary, tar_board_state()-style."""
    lines = [f"workflow: {state['workflow']}"]
    board = state.get("board")
    if board and board.get("alive"):
        lines.append(f"board: {board.get('url')} (pid {board.get('pid')})")
    elif board:
        lines.append("board: recorded at "
                     f"{board.get('url')} but not answering "
                     f"(pid {board.get('pid')})")
    else:
        lines.append("board: none recorded on this workflow")
    counts = {}
    for r in state["rules"]:
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    if counts:
        lines.append("rules: " + ", ".join(
            f"{n} {s}" for s, n in sorted(counts.items())))
    last = state.get("last_run")
    if last:
        lines.append(f"last run: {recorder.format_record_line(last)}")
    tl = state.get("timeline") or {}
    if tl.get("bars"):
        lines.append(
            f"timeline: {len(tl['bars'])} jobs · "
            f"{board_timeline.format_seconds(tl.get('wall_seconds', 0))} wall · "
            f"{board_timeline.format_seconds(tl.get('outside_seconds', 0))} outside · "
            f"{tl.get('lanes', 0)} lanes")
    for r in state["rules"]:
        if rule and r["name"] != rule:
            continue
        if r["status"] == "outdated":
            lines.append(f"outdated: {r['name']}")
            for reason in r["reasons"] or r["coarse_reasons"]:
                lines.append(f"  {reason}")
    for p in state["problems"]:
        if rule and p["rule"] != rule:
            continue
        lines.append(f"problem: {p['rule']}")
        if p["error"]:
            lines.append(f"  error: {p['error']}")
        for log in p["log"]:
            lines.append(f"  log: {log}")
        lines.append(f"  reproduce: {p['reproduce']}")
    for e in state["errors"]:
        lines.append(f"error reading workflow: {e}")
    return "\n".join(lines)
