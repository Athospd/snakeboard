"""Watch a run snakeboard didn't start, from its Snakemake log (#6).

The run happens somewhere else — another terminal, a cluster login
node, a controller job — and this board, launched read-only against
it, mirrors it live. Two confined pieces, same discipline as
`dagapi.py`: Snakemake's log text formats are a versioned input, so
the parser (`LogParser`) is a pure line-in/event-out state machine
with fixtures in `tests/test_watch.py` (harvested from Snakemake
9.27.2 logs), and the follower (`Follower`) only ever *reads*: a
local file, or appended bytes over the user's own `ssh` (their keys,
agent and ~/.ssh/config; per-command ssh, which is also all Windows
supports). It emits the same event dicts the logger plugin writes
(`job_info`, `job_finished`, `job_error`, `run_info`, plus
`workflow_started`/`run_finished`/`job_retried` for the watch
lifecycle), which `events.py` already folds; the app appends them to
its own local events file and mirrors the raw log tail into its
console capture. Nothing here runs workflow code or writes remotely.
"""
import re
import shlex
import subprocess
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

_TS_RE = re.compile(r"^\[([^\]]+)\]\s?(.*)$")
_TS_FMT = "%a %b %d %H:%M:%S %Y"
_DATE_FMT = "%Y-%m-%d %H:%M:%S"
_CONTROLLER_PREFIX = "INFO:snakemake.logging:"
_BLOCK_RE = re.compile(r"^(?:localrule|rule)\s+(\S+):$")
_FIELD_RE = re.compile(r"^    ([\w-]+):\s*(.*)$")
_FINISHED_RE = re.compile(r"^Finished jobid: (\d+) \(Rule: (.+)\)$")
_PROGRESS_RE = re.compile(r"^(\d+) of (\d+) steps ")
_ERROR_RULE_RE = re.compile(r"^Error in rule (\S+):$")
_STATS_ROW_RE = re.compile(r"^(\S+)\s+(\d+)$")


def _to_epoch(text, fmt):
    try:
        return datetime.strptime(text.strip(), fmt).timestamp()
    except (ValueError, OverflowError, OSError):
        return None


def _wc_key(wildcards):
    return tuple(sorted((wildcards or {}).items()))


def _parse_wildcards(text):
    out = {}
    for part in (text or "").split(", "):
        if "=" in part:
            k, v = part.split("=", 1)
            out[k.strip()] = v.strip()
    return out


def _split_list(text):
    return [p.strip() for p in (text or "").split(", ") if p.strip()]


class LogParser:
    """One Snakemake log stream -> logger-plugin-shaped events.

    Feed whole lines (partial-line buffering is the follower's job).
    Controller-job console logs repeat every message once plain and
    once with an `INFO:snakemake.logging:` prefix; after stripping
    timestamps and that prefix, adjacent duplicates are dropped.
    """

    def __init__(self):
        self._prev_norm = None
        self._pending_ts = None
        self._banner_ts = None
        self._block = None        # {"rule", "fields", "t"}
        self._error = None        # {"rule", "fields", "t"}
        self._exception = None    # list[str] while collecting
        self._in_stats = False
        self._stats = {}
        self._run_open = False
        self._jobs = {}           # jobid -> (rule, wildcards)
        self._errored_keys = set()

    # -- emit helpers ----------------------------------------------------

    def _event(self, kind, t, **kw):
        e = {"t": t if t is not None else time.time(), "event": kind}
        e.update(kw)
        return e

    def _flush_block(self, out):
        if not self._block:
            return
        block, self._block = self._block, None
        fields = block["fields"]
        try:
            jobid = int(fields.get("jobid", ""))
        except ValueError:
            return
        rule = block["rule"]
        wildcards = _parse_wildcards(fields.get("wildcards", ""))
        key = (rule, _wc_key(wildcards))
        if key in self._errored_keys:
            self._errored_keys.discard(key)
            out.append(self._event("job_retried", block["t"],
                                   jobid=jobid, rule_name=rule,
                                   wildcards=wildcards))
        self._jobs[jobid] = (rule, wildcards)
        log = _split_list(fields.get("log", ""))
        out.append(self._event(
            "job_info", block["t"], jobid=jobid, rule_name=rule,
            wildcards=wildcards,
            input=_split_list(fields.get("input", "")),
            output=_split_list(fields.get("output", "")),
            log=log, shellcmd=fields.get("shell") or None))

    def _flush_error(self, out):
        if not self._error:
            return
        err, self._error = self._error, None
        fields = err["fields"]
        try:
            jobid = int(fields.get("jobid", ""))
        except ValueError:
            self._exception = None
            return
        rule = err["rule"]
        wildcards = self._jobs.get(jobid, (rule, {}))[1]
        log_field = fields.get("log", "")
        log_field = log_field.replace(
            " (check log file(s) for error details)", "").strip()
        msg = "\n".join(self._exception or []) or fields.get("message", "")
        out.append(self._event("error", err["t"], msg=msg))
        out.append(self._event(
            "job_error", err["t"], jobid=jobid, rule_name=rule,
            wildcards=wildcards, log=_split_list(log_field), msg=msg))
        self._errored_keys.add((rule, _wc_key(wildcards)))
        self._exception = None

    def _flush_stats(self, out):
        if self._in_stats and self._stats:
            out.append(self._event("run_info", self._pending_ts,
                                   stats=dict(self._stats)))
        self._in_stats = False
        self._stats = {}

    def _finish_run(self, out, t, stopped):
        self._flush_block(out)
        self._flush_error(out)
        self._flush_stats(out)
        if self._run_open:
            self._run_open = False
            out.append(self._event("run_finished", t, stopped=stopped))

    def _start_run(self, out, t):
        if not self._run_open:
            self._run_open = True
            out.append(self._event("workflow_started", t))

    # -- feeding -----------------------------------------------------------

    def feed(self, lines):
        out = []
        for raw in lines:
            out.extend(self.feed_line(raw))
        return out

    def feed_line(self, raw):
        line = raw.rstrip("\r\n")
        # strip the controller prefix wherever it sits (before or
        # after the timestamp bracket), then the bracket itself
        if line.startswith(_CONTROLLER_PREFIX):
            line = line[len(_CONTROLLER_PREFIX):].lstrip()
        ts = None
        m = _TS_RE.match(line)
        rest = line
        if m:
            ts = _to_epoch(m.group(1), _TS_FMT)
            rest = m.group(2)
        if rest.startswith(_CONTROLLER_PREFIX):
            rest = rest[len(_CONTROLLER_PREFIX):].lstrip()
            m2 = _TS_RE.match(rest)
            if m2:
                ts = _to_epoch(m2.group(1), _TS_FMT) or ts
                rest = m2.group(2)
                m = m2
        norm = rest.strip()
        if norm and norm == self._prev_norm:
            return []                       # controller-job duplicate
        if norm:
            self._prev_norm = norm

        out = []
        # a bare timestamp line precedes the block it belongs to
        if m and not norm:
            self._flush_block(out)
            self._flush_error(out)
            self._pending_ts = ts
            return out
        t = ts if ts is not None else self._pending_ts

        # exception collection (RuleException: ... until the Error block
        # starts; its indented fields belong to the error block, not here)
        if self._exception is not None and self._error is None \
                and not _ERROR_RULE_RE.match(rest):
            self._exception.append(rest)
            return out

        if rest.startswith("  Date: ") and self._banner_ts is None:
            self._banner_ts = _to_epoch(rest[len("  Date: "):], _DATE_FMT)
            return out
        if rest == "Building DAG of jobs...":
            self._start_run(out, t if t is not None else self._banner_ts)
            return out

        if self._in_stats:
            if not norm:
                self._flush_stats(out)
                return out
            if rest.startswith("job ") or set(norm) <= {"-", " "}:
                return out                  # column header / dashes row
            row = _STATS_ROW_RE.match(rest)
            if row:
                self._stats[row.group(1)] = int(row.group(2))
                return out
            self._flush_stats(out)          # fall through to this line
        if rest == "Job stats:":
            self._in_stats = True
            self._stats = {}
            return out

        finished = _FINISHED_RE.match(rest)
        if finished:
            self._flush_block(out)
            self._flush_error(out)
            self._start_run(out, t)
            out.append(self._event("job_finished", t,
                                   job_id=int(finished.group(1)),
                                   rule_name=finished.group(2)))
            return out

        progress = _PROGRESS_RE.match(rest)
        if progress:
            out.append(self._event("progress", t,
                                   done=int(progress.group(1)),
                                   total=int(progress.group(2))))
            return out

        if rest.startswith("RuleException:"):
            self._flush_block(out)
            self._exception = [rest]
            return out

        err_head = _ERROR_RULE_RE.match(rest)
        if err_head:
            self._flush_block(out)
            self._error = {"rule": err_head.group(1), "fields": {}, "t": t}
            return out

        if rest.startswith("Exiting because"):
            self._finish_run(out, t, stopped="SIGINT" in rest)
            return out
        if rest.startswith("Complete log(s):"):
            self._finish_run(out, t, stopped=False)
            return out

        block_head = _BLOCK_RE.match(rest)
        if block_head:
            self._flush_block(out)
            self._flush_error(out)
            self._start_run(out, t)
            self._block = {"rule": block_head.group(1), "fields": {},
                           "t": t}
            self._pending_ts = None
            return out

        # indented field lines (and shell-command continuations)
        if rest.startswith("    "):
            target = self._error or self._block
            if target is not None:
                fm = _FIELD_RE.match(rest)
                if fm:
                    target["fields"][fm.group(1)] = fm.group(2)
                elif target["fields"]:
                    last = next(reversed(target["fields"]))
                    target["fields"][last] += "\n" + rest.strip()
            return out

        # anything else ends the current block/error/stats
        self._flush_block(out)
        self._flush_error(out)
        self._flush_stats(out)
        return out


# ---- Following a log (local file or ssh tail) --------------------------------


@dataclass
class WatchTarget:
    kind: str                       # "local" | "ssh"
    spec: str                       # as given on the CLI (for display)
    project: Path
    path: Path | None = None        # local: file, dir, or None (latest)
    user: str | None = None         # ssh only
    host: str | None = None
    port: int | None = None
    remote_path: str | None = None  # ssh only


def parse_watch_spec(spec, project_dir):
    """`latest` | a local file/dir | `ssh://[user@]host[:port]/path`
    (the path is a log file or a pipeline folder)."""
    project = Path(project_dir)
    if spec == "latest":
        return WatchTarget("local", spec, project, path=None)
    if spec.startswith("ssh://"):
        url = urlparse(spec)
        if not url.hostname:
            raise ValueError(f"ssh watch target needs a host: {spec!r}")
        path = url.path or "/"
        if path.startswith("/~"):
            path = path[1:]         # ssh://host/~/proj -> ~/proj
        return WatchTarget("ssh", spec, project, user=url.username,
                           host=url.hostname, port=url.port,
                           remote_path=path)
    return WatchTarget("local", spec, project, path=Path(spec))


def _quote_remote(path):
    """Quote a remote path for a POSIX shell, keeping a leading ~
    expandable (quoting it would stop the expansion)."""
    if path == "~":
        return "~"
    if path.startswith("~/"):
        return "~/" + shlex.quote(path[2:])
    return shlex.quote(path)


def _ssh_base(target):
    argv = ["ssh"]
    if target.port:
        argv += ["-p", str(target.port)]
    argv.append(f"{target.user}@{target.host}" if target.user
                else target.host)
    return argv


def ssh_resolve_command(target):
    """Remote command printing the log file to follow (the path itself
    if it is a file, else the newest .snakemake.log under it)."""
    q = _quote_remote(target.remote_path)
    return (f"if [ -f {q} ]; then printf '%s\\n' {q}; "
            f"elif [ -d {q} ]; then "
            f"ls -t {q}/.snakemake/log/*.snakemake.log 2>/dev/null "
            f"| head -n 1; fi")


def ssh_read_command(target, resolved_path, offset):
    """Remote command printing the log starting at a byte offset."""
    return f"tail -c +{offset + 1} -- {_quote_remote(resolved_path)}"


def _default_runner(argv, timeout=30):
    r = subprocess.run(argv, capture_output=True, timeout=timeout)
    return r.returncode, r.stdout


@dataclass
class PollResult:
    events: list = field(default_factory=list)
    raw: str = ""                   # the log text these events came from
    reset: bool = False             # a new run's log: truncate local state
    status: str = "waiting"         # waiting | following | lost | ended


class Follower:
    """Polls one log source and yields parsed events, resuming from
    its byte offset across polls and connection drops (reconnecting
    with backoff is the caller's sleep, via `backoff`)."""

    def __init__(self, target, runner=None):
        self.target = target
        self.runner = runner or _default_runner
        self.parser = LogParser()
        self.offset = 0
        self._partial = b""
        self.resolved = None        # Path (local) or str (ssh)
        self.status = "waiting"
        self.finished = False
        self.failures = 0
        self._saw_job = False

    @property
    def display(self):
        return self.target.spec

    @property
    def backoff(self):
        return min(2.0 ** self.failures, 30.0) if self.failures else 0.0

    # -- resolution ---------------------------------------------------------

    @staticmethod
    def _newest(log_dir):
        if not log_dir.is_dir():
            return None
        logs = sorted(log_dir.glob("*.snakemake.log"),
                      key=lambda p: p.stat().st_mtime)
        return str(logs[-1]) if logs else None

    def _resolve_local(self):
        path = self.target.path
        if path is None:
            return self._newest(self.target.project / ".snakemake" / "log")
        if path.is_dir():
            return self._newest(path / ".snakemake" / "log")
        return str(path) if path.is_file() else None

    def _resolve_ssh(self):
        argv = _ssh_base(self.target) + [ssh_resolve_command(self.target)]
        rc, out = self.runner(argv)
        if rc != 0:
            raise ConnectionError(f"ssh resolve failed (rc={rc})")
        resolved = out.decode("utf-8", "replace").strip().splitlines()
        return resolved[0].strip() if resolved and resolved[0].strip() \
            else None

    def _resolve(self):
        if self.target.kind == "ssh":
            return self._resolve_ssh()
        return self._resolve_local()

    # -- reading --------------------------------------------------------------

    def _read_local(self):
        p = Path(self.resolved)
        size = p.stat().st_size
        if size < self.offset:
            return b"", True        # truncated/rotated: caller resets
        with open(p, "rb") as f:
            f.seek(self.offset)
            return f.read(), False

    def _read_ssh(self):
        argv = _ssh_base(self.target) + [
            ssh_read_command(self.target, self.resolved, self.offset)]
        rc, out = self.runner(argv)
        if rc != 0:
            raise ConnectionError(f"ssh read failed (rc={rc})")
        return out, False

    def _reset(self):
        self.parser = LogParser()
        self.offset = 0
        self._partial = b""
        self.finished = False
        self._saw_job = False

    def poll_once(self):
        result = PollResult(status=self.status)
        try:
            # Re-resolve until a job event is seen: at startup the
            # newest log may be the board's own dagapi session log
            # (banner + Building DAG, then silence), not the watched
            # run's — switch to whichever log the jobs actually use.
            # Once jobs flow, stick with that file until it finishes.
            if self.resolved is None or self.finished or not self._saw_job:
                found = self._resolve()
                if found is None:
                    if self.resolved is None:
                        self.status = "lost" if (
                            self.target.kind == "ssh" and self.failures) \
                            else "waiting"
                    elif self.finished:
                        self.status = "ended"
                    result.status = self.status
                    return result
                if found != self.resolved:
                    if self.resolved is not None:
                        result.reset = True
                    self._reset()
                    self.resolved = found
            chunk, rotated = (self._read_ssh()
                              if self.target.kind == "ssh"
                              else self._read_local())
            if rotated:
                self._reset()
                result.reset = True
                chunk, _rot = self._read_local()
        except (ConnectionError, OSError, subprocess.TimeoutExpired):
            self.failures += 1
            self.status = "lost"
            result.status = self.status
            return result

        self.failures = 0
        if not chunk:
            self.status = "ended" if self.finished else "following"
            result.status = self.status
            return result

        self.offset += len(chunk)
        data = self._partial + chunk
        cut = data.rfind(b"\n")
        if cut < 0:
            self._partial = data
            self.status = "following"
            result.status = self.status
            return result
        self._partial = data[cut + 1:]
        text = data[:cut + 1].decode("utf-8", "replace")
        result.events = self.parser.feed(text.splitlines())
        result.raw = text
        if any(e.get("event") in ("job_info", "job_error")
               for e in result.events):
            self._saw_job = True
        if any(e.get("event") == "run_finished" for e in result.events):
            self.finished = True
        self.status = "ended" if self.finished else "following"
        result.status = self.status
        return result


def start_thread(follower, emit, poll_interval=1.0):
    """Poll `follower` forever (daemon thread); `emit(PollResult)`
    runs in this thread for every poll that produced something."""
    stop = threading.Event()

    def loop():
        while not stop.is_set():
            try:
                result = follower.poll_once()
            except Exception:
                result = PollResult(status="lost")
            if result.events or result.raw or result.reset:
                try:
                    emit(result)
                except Exception:
                    pass        # a full disk must not kill the watch
            stop.wait(follower.backoff or poll_interval)

    thread = threading.Thread(target=loop, name="snakeboard-watch",
                              daemon=True)
    thread.start()
    return thread, stop
