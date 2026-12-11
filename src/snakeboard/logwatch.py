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
import os
import re
import shutil
import shlex
import subprocess
import tempfile
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

_TS_RE = re.compile(r"^\[([^\]]+)\]\s?(.*)$")
_TS_FMT = "%a %b %d %H:%M:%S %Y"
_DATE_FMT = "%Y-%m-%d %H:%M:%S"
_PREFIXED_RE = re.compile(r"^(?:DEBUG|INFO|WARNING|ERROR|CRITICAL):snakemake\.logging:")
_BLOCK_RE = re.compile(r"^(?:local)?(?:rule|checkpoint) (\S+):$")
_FIELD_RE = re.compile(r"^    ([\w-]+):\s*(.*)$")
_FINISHED_RE = re.compile(r"^Finished job(?:id:)? (\d+)(?: \(Rule: (.+)\)|\.)")
_PROGRESS_RE = re.compile(r"^(\d+) of (\d+) steps ")
_ERROR_RE = re.compile(r"^Error in (rule|group) (\S+):$")
_RETRY_RE = re.compile(r"^Trying to restart job (\S+?)\.")
_STATS_ROW_RE = re.compile(r"^(\S+)\s+(\d+)$")
_SLURM_RUN_RE = re.compile(r"^SLURM run ID: (\S+)")
_SUBMITTED_RE = re.compile(
    r"^Job (\S+) has been submitted with SLURM jobid (\S+)"
    r"(?: \(log: (.+?)\)\.?)?$")
_STOPPED_MARKERS = ("Terminating processes on user request",
                    "Cancelling snakemake on user request")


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
    A controller's console shows every message twice, once plain and
    once with an `INFO:snakemake.logging:` prefix (either copy may
    come first, and some messages have no twin); `_copies` decides
    per message which copy to drop, following slitherFlow's
    LogReader semantics (recent/replay/held with a plain-vs-prefixed
    vote), adapted to our (timestamp, content) normalization.
    """

    def __init__(self):
        self._pending_ts = None
        self._banner_ts = None
        self._block = None        # {"rule", "fields", "t"}
        self._error = None        # {"rule"/"group", "fields", "t"}
        self._exception = None    # list[str] while collecting
        self._in_stats = False
        self._stats = {}
        self._run_open = False
        self._finished_emitted = False
        self._jobs = {}           # jobid -> (rule, wildcards)
        self._errored_keys = set()
        self._errors_seen = 0
        # controller-copy dedupe state (see _copies)
        self._recent = []         # keys of plain lines since the last copy
        self._replay = None       # keys still expected as the copy
        self._held = None         # (first item, [held items])
        self._votes = {"plain": 0, "prefixed": 0}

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
        msg = "\n".join(self._exception or []) or fields.get("message", "")
        log_field = fields.get("log", "")
        log_field = log_field.replace(
            " (check log file(s) for error details)", "").strip()
        self._errors_seen += 1
        if err.get("group"):
            # a group job failed: no single rule owns the error (the
            # fold skips rule-less job_errors; the detail is kept)
            try:
                jobid = int(fields.get("jobid", ""))
            except ValueError:
                jobid = None
            out.append(self._event("error", err["t"], msg=msg))
            out.append(self._event(
                "job_error", err["t"], jobid=jobid, rule_name=None,
                group=err["group"], log=_split_list(log_field), msg=msg))
            self._exception = None
            return
        try:
            jobid = int(fields.get("jobid", ""))
        except ValueError:
            self._exception = None
            return
        rule = err["rule"]
        wildcards = self._jobs.get(jobid, (rule, {}))[1]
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
        # once per run, even if this.parser joined mid-run without
        # seeing the start (a failed/stopped run still prints the
        # closing lines, which must not double-emit the end)
        if not self._finished_emitted:
            self._finished_emitted = True
            self._run_open = False
            out.append(self._event("run_finished", t, stopped=stopped))

    def _start_run(self, out, t):
        if not self._run_open:
            self._run_open = True
            self._finished_emitted = False
            out.append(self._event("workflow_started", t))

    # -- feeding -----------------------------------------------------------

    def feed(self, lines):
        out = []
        for raw in lines:
            out.extend(self.feed_line(raw))
        return out

    def finish(self):
        """Events from whatever is left held/open (end of stream)."""
        events = []
        if self._held is not None:
            first, held = self._held
            self._held = None
            for _key, ts, rest, had_bracket in self._release(first, held):
                events.extend(self._line(ts, rest, had_bracket))
        self._flush_block(events)
        self._flush_error(events)
        self._flush_stats(events)
        return events

    def feed_line(self, raw):
        out = []
        for _key, ts, rest, had_bracket in self._copies(raw):
            out.extend(self._line(ts, rest, had_bracket))
        return out

    # -- controller-copy dedupe (slitherFlow LogReader._copy semantics) --

    def _split(self, raw):
        """One raw line -> (prefixed, key, ts, rest): the controller
        prefix and the timestamp bracket stripped wherever they sit;
        key keeps the bracket text so timestamp-only lines compare."""
        line = raw.rstrip("\r\n")
        prefixed = False
        ts = None
        ts_raw = ""
        pm = _PREFIXED_RE.match(line)
        if pm:
            prefixed = True
            line = line[pm.end():]
            if line.startswith(" "):
                line = line[1:]
        rest = line
        m = _TS_RE.match(line)
        if m:
            ts_raw = m.group(1)
            ts = _to_epoch(ts_raw, _TS_FMT)
            rest = m.group(2)
        pm = _PREFIXED_RE.match(rest)
        if pm:
            prefixed = True
            rest = rest[pm.end():]
            if rest.startswith(" "):
                rest = rest[1:]
            m2 = _TS_RE.match(rest)
            if m2:
                ts_raw = m2.group(1)
                ts = _to_epoch(ts_raw, _TS_FMT) or ts
                rest = m2.group(2)
        # dedupe compares lstrip-normalized content (a prefixed copy
        # may carry a space after the colon); _line still gets rest as-is
        key = f"[{ts_raw}] {rest.lstrip()}" if ts_raw else rest.lstrip()
        return prefixed, key, ts, rest, bool(ts_raw)

    def _copies(self, raw):
        prefixed, key, ts, rest, had_bracket = self._split(raw)
        item = (key, ts, rest, had_bracket)
        if self._replay is not None:
            if self._replay and key == self._replay[0]:
                self._replay.pop(0)
                if not self._replay:
                    self._replay = None
                    self._votes["plain"] += 1
                return []
            self._replay = None       # not a copy after all: carry on
        if self._held is not None:
            first, lines = self._held
            if key == first[0] and not prefixed:
                self._held = None
                self._votes["prefixed"] += 1
                return self._copied(item, False)   # the plain twin itself
            if prefixed or len(lines) >= 2000:
                self._held = None
                return self._release(first, lines) + self._copied(item,
                                                                   prefixed)
            lines.append(item)
            return []
        return self._copied(item, prefixed)

    def _copied(self, item, prefixed):
        key = item[0]
        if prefixed:
            lines = list(self._recent)
            self._recent.clear()
            if key in lines and self._votes["plain"] >= self._votes["prefixed"]:
                idx = max(i for i, l in enumerate(lines) if l == key)
                self._replay = lines[idx + 1:] or None
                if self._replay is None:
                    self._votes["plain"] += 1
            else:
                self._held = (item, [])
            return []
        self._recent.append(key)
        return [item]

    def _release(self, first, lines):
        out = []
        for it in [first] + lines:
            self._recent.append(it[0])
            out.append(it)
        return out

    def _line(self, ts, rest, had_bracket):
        norm = rest.strip()
        out = []
        # a bare timestamp line precedes the block it belongs to
        if had_bracket and not norm:
            self._flush_block(out)
            self._flush_error(out)
            self._pending_ts = ts
            return out
        t = ts if ts is not None else self._pending_ts

        # exception collection (RuleException: ... until the Error block
        # starts; its indented fields belong to the error block, not here)
        if self._exception is not None and self._error is None \
                and not _ERROR_RE.match(rest):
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
            kw = {"job_id": int(finished.group(1))}
            if finished.group(2):
                kw["rule_name"] = finished.group(2)
            out.append(self._event("job_finished", t, **kw))
            return out

        progress = _PROGRESS_RE.match(rest)
        if progress:
            out.append(self._event("progress", t,
                                   done=int(progress.group(1)),
                                   total=int(progress.group(2))))
            return out

        retry = _RETRY_RE.match(rest)
        if retry:
            # same-jobid retry shape: no new block follows, the job
            # simply runs again (un-settle its error in the fold);
            # flush the error block first so job_error precedes it
            self._flush_block(out)
            self._flush_error(out)
            token = retry.group(1)
            try:
                jobid = int(token)
            except ValueError:
                jobid = token
            rule, wildcards = self._jobs.get(jobid, (None, {}))
            out.append(self._event("job_retried", t, jobid=jobid,
                                   rule_name=rule, wildcards=wildcards))
            return out

        slurm_run = _SLURM_RUN_RE.match(rest)
        if slurm_run:
            out.append(self._event("slurm_run_id", t,
                                   run_id=slurm_run.group(1)))
            return out
        submitted = _SUBMITTED_RE.match(rest)
        if submitted:
            out.append(self._event(
                "job_submitted", t, jobid=submitted.group(1),
                external_jobid=submitted.group(2),
                log=submitted.group(3)))
            return out

        if rest.startswith("RuleException:"):
            self._flush_block(out)
            self._exception = [rest]
            return out

        err_head = _ERROR_RE.match(rest)
        if err_head:
            self._flush_block(out)
            self._error = {"rule": err_head.group(2)
                           if err_head.group(1) == "rule" else None,
                           "group": err_head.group(2)
                           if err_head.group(1) == "group" else None,
                           "fields": {}, "t": t}
            return out

        if rest.startswith(_STOPPED_MARKERS):
            self._finish_run(out, t, stopped=True)
            return out
        if rest.startswith("Exiting because"):
            self._finish_run(out, t, stopped="SIGINT" in rest)
            return out
        if rest.startswith("Nothing to be done"):
            self._finish_run(out, t, stopped=False)
            return out
        if rest.startswith("Shutting down, this might take some time.") \
                and self._errors_seen:
            self._finish_run(out, t, stopped=False)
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
        if not url.hostname or url.hostname.startswith("-") \
                or (url.username or "").startswith("-"):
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


def ssh_resolve_command(target):
    """Remote command printing the log file to follow (the path itself
    if it is a file, else the newest .snakemake.log under it)."""
    q = _quote_remote(target.remote_path)
    return (f"if [ -f {q} ]; then printf '%s\\n' {q}; "
            f"elif [ -d {q} ]; then "
            f"ls -t {q}/.snakemake/log/*.snakemake.log 2>/dev/null "
            f"| head -n 1; fi")


def ssh_read_command(target, resolved_path, offset):
    """Remote command streaming the log from a byte offset (`tail -F`
    follows appends and rotation; on reconnect we re-issue it with
    the count of bytes received so far)."""
    return f"tail -c +{offset + 1} -F -- {_quote_remote(resolved_path)}"


def _default_ssh_cmd():
    return shlex.split(os.environ.get("SNAKEBOARD_SSH", "ssh")) or ["ssh"]


@dataclass
class PollResult:
    events: list = field(default_factory=list)
    raw: str = ""                   # the log text these events came from
    reset: bool = False             # a new run's log: truncate local state
    status: str = "waiting"         # waiting | following | lost | ended


class Follower:
    """Follows one log source and yields parsed events.

    Local files are poll-read from a byte offset. Over ssh, one
    persistent `tail -F` stream runs in a reader thread over a
    shared connection (ControlMaster where the platform supports
    it, per-command login on Windows): the first remote command may
    prompt for a password/2FA in this terminal, later ones reuse
    the connection. A dropped stream reconnects with backoff and
    resumes from the received byte count, so nothing double-counts.
    """

    def __init__(self, target, ssh_cmd=None):
        self.target = target
        self._ssh_cmd = list(ssh_cmd) if ssh_cmd is not None \
            else _default_ssh_cmd()
        self.parser = LogParser()
        self.offset = 0
        self._partial = b""
        self.resolved = None        # Path (local) or str (ssh)
        self.status = "waiting"
        self.finished = False
        self.failures = 0
        self._saw_job = False
        # ssh streaming state
        self._received = 0
        self._chunks = []
        self._clock = threading.Lock()
        self._plock = threading.Lock()
        self._proc = None
        self._reader = None
        self._stop = threading.Event()
        self._control = None
        self._control_dir = None
        self._first = True
        self._lost = False
        self._stream_wanted = False

    @property
    def display(self):
        return self.target.spec

    @property
    def backoff(self):
        return min(2.0 ** self.failures, 30.0) if self.failures else 0.0

    # -- resolution (shared) ------------------------------------------------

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

    def _resolve(self):
        if self.target.kind == "ssh":
            out = self._run_remote(ssh_resolve_command(self.target))
            lines = [ln.strip() for ln in out.splitlines() if ln.strip()]
            return lines[0] if lines else None
        return self._resolve_local()

    # -- ssh plumbing ---------------------------------------------------------

    def _host_arg(self):
        t = self.target
        return f"{t.user}@{t.host}" if t.user else t.host

    def _port_args(self):
        return ["-p", str(self.target.port)] if self.target.port else []

    def _private_dir(self):
        if self._control_dir is None:
            try:
                self._control_dir = tempfile.mkdtemp(prefix="sb-", dir="/tmp")
            except OSError:
                self._control_dir = tempfile.mkdtemp(prefix="sb-")
        return self._control_dir

    def _users_own_controlpath(self):
        try:
            out = subprocess.run(
                [*self._ssh_cmd, "-G", *self._port_args(), self._host_arg()],
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                stdin=subprocess.DEVNULL, timeout=30)
        except (OSError, subprocess.SubprocessError):
            return False
        opts = {}
        for line in out.stdout.decode("utf-8", "replace").splitlines():
            key, _, value = line.partition(" ")
            opts[key.lower()] = value.strip().lower()
        return (opts.get("controlpath", "none") != "none"
                and opts.get("controlmaster", "no") not in ("no", "false"))

    def _ensure_control(self):
        if self._control is not None:
            return
        self._control = []
        # Windows' OpenSSH has no ControlMaster: each command (and the
        # tail stream's reconnects) log in on their own — key/agent auth
        if os.name != "nt" and not self._users_own_controlpath():
            self._control = ["-o", "ControlMaster=auto", "-o",
                             f"ControlPath={self._private_dir()}/%C", "-o",
                             "ControlPersist=600", "-o",
                             "ServerAliveInterval=30"]

    def _ssh_argv(self, command):
        self._ensure_control()
        return [*self._ssh_cmd, *self._control, *self._port_args(),
                self._host_arg(), command]

    def _run_remote(self, cmd):
        """Run `cmd` under sh on the remote (any login shell) and
        return its stdout. The first call may prompt for a password
        on the terminal, so it gets the terminal and no timeout;
        stdout goes to a file, because the shared connection's
        background process would keep a pipe open."""
        first, self._first = self._first, False
        argv = self._ssh_argv("sh -c " + shlex.quote(cmd))
        with tempfile.TemporaryFile(dir=self._control_dir) as out:
            if first:
                subprocess.run(argv, stdout=out, check=True)
            else:
                subprocess.run(argv, stdout=out, stderr=subprocess.PIPE,
                               stdin=subprocess.DEVNULL, timeout=30,
                               check=True)
            out.seek(0)
            return out.read().decode("utf-8", "replace")

    def _reader_loop(self):
        delay = 2.0
        while not self._stop.is_set():
            with self._plock:
                if self._stop.is_set():
                    return
                proc = None
                if self._stream_wanted and self.resolved:
                    try:
                        proc = subprocess.Popen(
                            self._ssh_argv(ssh_read_command(
                                self.target, self.resolved, self._received)),
                            stdout=subprocess.PIPE, stdin=subprocess.DEVNULL)
                    except OSError:
                        proc = None
                self._proc = proc
            ended = threading.Event()
            if proc:
                threading.Thread(target=self._watch_settle,
                                 args=(proc, ended), daemon=True).start()
            while proc and (data := proc.stdout.read1(65536)):
                with self._clock:
                    self._chunks.append(data)
                    self._received += len(data)
                self._lost = False
                delay = 2.0
            if proc:
                proc.wait()
                try:
                    proc.stdout.close()
                except OSError:
                    pass
            with self._clock:
                ended.set()
                if not self._stop.is_set() and self._stream_wanted:
                    self._lost = True
            self._stop.wait(delay)
            delay = min(delay * 2, 60)

    def _watch_settle(self, proc, ended):
        """Clear the lost flag on a quiet log too, once the connection
        is really back (the tail process answering `ssh -O check`),
        not just respawned (it may be sitting at a password prompt)."""
        while not ended.wait(2.0):
            if not self._lost or proc.poll() is not None or not self._control:
                return
            try:
                ok = subprocess.run(
                    [*self._ssh_cmd, *self._control, *self._port_args(),
                     "-O", "check", self._host_arg()],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    stdin=subprocess.DEVNULL, timeout=30).returncode == 0
            except (OSError, subprocess.SubprocessError):
                ok = False
            if ok:
                with self._clock:
                    if proc.poll() is None and not ended.is_set():
                        self._lost = False
                return

    def _drain_stream(self):
        with self._clock:
            chunks, self._chunks = self._chunks, []
        return b"".join(chunks)

    def _terminate_stream(self):
        with self._plock:
            proc = self._proc
        if proc and proc.poll() is None:
            try:
                proc.terminate()
            except OSError:
                pass

    def _ensure_reader(self):
        if self._reader is None or not self._reader.is_alive():
            self._reader = threading.Thread(target=self._reader_loop,
                                            name="snakeboard-watch-ssh",
                                            daemon=True)
            self._reader.start()

    def close(self):
        self._stop.set()
        self._stream_wanted = False
        self._terminate_stream()
        if self._reader:
            self._reader.join(timeout=5)
        if self._proc and self._proc.stdout:
            self._proc.stdout.close()
        if self._control:
            try:
                subprocess.run(
                    [*self._ssh_cmd, *self._control, *self._port_args(),
                     "-O", "exit", self._host_arg()],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    stdin=subprocess.DEVNULL, timeout=30)
            except (OSError, subprocess.SubprocessError):
                pass
        if self._control_dir:
            shutil.rmtree(self._control_dir, ignore_errors=True)

    # -- reading local files ----------------------------------------------------

    def _read_local(self):
        p = Path(self.resolved)
        size = p.stat().st_size
        if size < self.offset:
            return b"", True        # truncated/rotated: caller resets
        with open(p, "rb") as f:
            f.seek(self.offset)
            return f.read(), False

    # -- shared poll machinery ----------------------------------------------------

    def _reset(self):
        self.parser = LogParser()
        self.offset = 0
        self._partial = b""
        self.finished = False
        self._saw_job = False
        if self.target.kind == "ssh":
            self._terminate_stream()
            with self._clock:
                self._chunks = []
                self._received = 0
            self._lost = False

    def _feed_bytes(self, chunk, result):
        data = self._partial + chunk
        cut = data.rfind(b"\n")
        if cut < 0:
            self._partial = data
            return
        self._partial = data[cut + 1:]
        text = data[:cut + 1].decode("utf-8", "replace")
        result.events = self.parser.feed(text.splitlines())
        result.raw = text
        if any(e.get("event") in ("job_info", "job_error")
               for e in result.events):
            self._saw_job = True
        if any(e.get("event") == "run_finished" for e in result.events):
            self.finished = True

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
                    if self.target.kind == "ssh":
                        self._stream_wanted = True
            if self.target.kind == "ssh":
                self._ensure_reader()
                chunk = self._drain_stream()
            else:
                chunk, rotated = self._read_local()
                if rotated:
                    self._reset()
                    result.reset = True
                    chunk, _rot = self._read_local()
                self.offset += len(chunk)
        except (ConnectionError, OSError, subprocess.SubprocessError):
            self.failures += 1
            self.status = "lost"
            result.status = self.status
            return result

        self.failures = 0
        if chunk:
            self._feed_bytes(chunk, result)
        if self.finished:
            self.status = "ended"
            if self.target.kind == "ssh" and not result.events:
                self._stream_wanted = False
                self._terminate_stream()
        elif self.target.kind == "ssh" and self._lost and not chunk:
            self.status = "lost"
        else:
            self.status = "following"
        if self.finished and self.target.kind == "ssh" and result.events:
            # drained the final chunk: stop streaming this log; the
            # next poll re-resolves for the next run
            self._stream_wanted = False
            self._terminate_stream()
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
