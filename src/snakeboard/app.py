"""snakeboard: the shared front end, unchanged, on a Snakemake workflow,
served by Shiny for Python.

    snakeboard --workflow path/to/workflow --port 8765

or, from a checkout, ``python -m shiny run snakeboard.app:app``.

The widget bundle (vendored in `www/` as `snakeboard.js`) is the one the
R board ships. Its markup is what R's `reactR::createReactShinyInput()`
writes, and it talks to this server through the same messages the R
board uses; see `docs/FRONTEND_CONTRACT.md`.
"""
import html
import json
import os
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qs

from htmltools import HTMLDependency
from shiny import App, reactive, render, ui

from faicons import icon_svg

from . import events as board_events
from . import graph
from . import logwatch as board_logwatch
from . import previews
from . import recorder
from . import themes as board_themes
from . import timeline as board_timeline

try:  # the `preview` extra: the Problems tab as a reactable table. A
    # reactable-py Reactable is a Props object, not an htmltools Tag, so
    # it must go through shinywidgets (output_widget + render_reactable);
    # returned from render.ui it would print its repr as page text (#25).
    from reactable import JS as _ReactableJS
    from reactable import Column as _ReactableColumn
    from reactable import Reactable as _Reactable
    from shinywidgets import output_widget as _output_widget
    from shinywidgets import render_reactable as _render_reactable
    HAVE_REACTABLE = True
except Exception:
    HAVE_REACTABLE = False

# The top bar's theme cluster + address bar styling, translated from
# targetsboard's index.css (.tb-theme, .tb-mode-button, .tb-address):
# Bootstrap variables only, so every theme/mode follows.
CHROME_CSS = """
.tb-theme .form-group { margin-bottom: 0; }
.tb-theme .control-label, .tb-theme .form-label {
  position: absolute; width: 1px; height: 1px; overflow: hidden;
  clip: rect(0 0 0 0); white-space: nowrap;
}
.tb-theme select.form-control, .tb-theme select.form-select {
  width: auto; padding: 0.25rem 2rem 0.25rem 0.5rem;
  font-size: 0.875rem; color: var(--bs-body-color);
  background-color: var(--bs-body-bg);
}
[data-bs-theme="dark"] .tb-mode-button .tb-mode-light,
:root:not([data-bs-theme="dark"]) .tb-mode-button .tb-mode-dark {
  display: none;
}
.tb-mode-button svg { width: 1em; height: 1em; vertical-align: -0.125em; }
.tb-address-bar { margin: 0 0 0.5rem; }
.tb-address { flex: 1 1 auto; width: 100%; min-width: min(22rem, 100%);
  max-width: min(40rem, 100%); flex-wrap: nowrap; }
.tb-address .tb-address-path {
  font-family: var(--bs-font-monospace); text-overflow: ellipsis;
}
.tb-address .btn { white-space: nowrap; }
.tb-board-pane .card-body { padding: 0; }
:root { --bslib-page-main-min-width: 0px; }
.bslib-sidebar-layout .sidebar { min-width: 0; }
.tb-branch-picker .form-group { margin-bottom: 0; }
.tb-branch-picker .control-label, .tb-branch-picker .form-label {
  position: absolute; width: 1px; height: 1px; overflow: hidden;
  clip: rect(0 0 0 0); white-space: nowrap;
}
.tb-branch-picker .form-control { width: 4rem; padding: 0.25rem 0.4rem; }
.tb-preview-card .card-header { padding-right: 2.75rem; }
.tb-preview-spinner {
  display: none; position: absolute; right: 0.75rem; bottom: 0.75rem;
  width: 1.75rem; height: 1.75rem; z-index: 5;
  border: 3px solid var(--bs-border-color);
  border-top-color: var(--bs-primary); border-radius: 50%;
  animation: sb-spin 0.8s linear infinite;
}
#preview_card.recalculating .tb-preview-spinner { display: block; }
@keyframes sb-spin { to { transform: rotate(360deg); } }
"""

try:  # the `preview` extra: interactive data frames (issue #5)
    import itables
    from itables import to_html_datatable as _to_html_datatable
    from itables.javascript import generate_init_offline_itables_html as _itables_offline_init
    HAVE_ITABLES = True
except Exception:  # itables not installed: enhanced static previews
    itables = None
    _to_html_datatable = None
    _itables_offline_init = None
    HAVE_ITABLES = False

_ITABLES_INIT_HTML = None


def _itables_init_html():
    """itables' offline init HTML (the JS/CSS bundle inlined as a
    blob module that dispatches the ready event the
    connected=False tables wait for), computed once per process."""
    global _ITABLES_INIT_HTML
    if _ITABLES_INIT_HTML is None:
        from importlib.resources import files
        bundle = files("itables") / "html" / "dt_bundle.js"
        _ITABLES_INIT_HTML = _itables_offline_init(str(bundle))
    return _ITABLES_INIT_HTML

HERE = Path(__file__).resolve().parent
WWW = HERE / "www"

# The bundle version vendored in www/ (the R package's version at the
# pinned commit; see docs/FRONTEND_CONTRACT.md).
BUNDLE_VERSION = "0.5.1.9000"

# The four scripts the R widget loads, in R's order.
DEPENDENCIES = [
    HTMLDependency("core-js", "2.5.3", source={"subdir": str(WWW)}, script={"src": "shim.min.js"}),
    HTMLDependency("react", "18.2.0", source={"subdir": str(WWW)},
                   script=[{"src": "react.min.js"}, {"src": "react-dom.min.js"}]),
    HTMLDependency("reactwidget", "2.0.0", source={"subdir": str(WWW)}, script={"src": "react-tools.js"}),
    HTMLDependency("snakeboard", BUNDLE_VERSION, source={"subdir": str(WWW)},
                   script={"src": "snakeboard.js"}),
    HTMLDependency("snakeboard-themes", "1.0.0", source={"subdir": str(WWW)},
                   script={"src": "themes.js"}),
    HTMLDependency("snakeboard-preview", "1.0.0", source={"subdir": str(WWW)},
                   script={"src": "preview.js"}),
]


def default_workflow() -> Path:
    """Where the board looks by default: $SNAKEBOARD_WORKFLOW, else the
    current folder if it holds a Snakefile, else the example workflow
    (checkouts only; an installed board defaults to the current folder)."""
    env = os.environ.get("SNAKEBOARD_WORKFLOW")
    if env:
        return Path(env)
    if (Path.cwd() / "Snakefile").exists():
        return Path.cwd()
    example = HERE.parents[1] / "examples" / "workflow"
    return example if (example / "Snakefile").exists() else Path.cwd()


def board_file_key(workflow_dir):
    """(Snakefile mtime, metadata signature): what the poller watches.

    The metadata signature (directory mtime + entry count) changes when
    outputs are built or invalidated — including by a run started in a
    console, which the board then mirrors from the summary on its next
    refresh. Content edits to existing records are not watched; the
    Snakefile is the edit that matters.
    """
    def mtime_ns(p):
        try:
            return p.stat().st_mtime_ns
        except OSError:
            return None

    wf = Path(workflow_dir)
    meta_dir = wf / ".snakemake" / "metadata"
    try:
        meta_sig = (meta_dir.stat().st_mtime_ns, len(os.listdir(meta_dir)))
    except OSError:
        meta_sig = None
    return (mtime_ns(wf / "Snakefile"), mtime_ns(wf / "snakefile"), meta_sig)


def default_events_path(workflow_dir: Path) -> Path:
    env = os.environ.get("SNAKEBOARD_EVENTS")
    if env:
        return Path(env)
    return workflow_dir / ".snakeboard" / "events.jsonl"


# ---- The board's contract: nodes, edges and statuses, as the widget expects them ----------
def configuration(state, statuses, color_mode="light"):
    """The widget's configuration, the same shape the R board writes.
    Positions are {x: 0, y: 0} with a level: layout is client-side."""
    nodes = [{
        "id": r.name, "position": {"x": 0, "y": 0}, "type": board_events.node_type(statuses[r.name][0]),
        "deletable": False,
        "data": {"label": r.name, "level": r.level, "description": statuses[r.name][1],
                 "target_type": "pattern" if len(r.outputs) > 1 else "stem",
                 "target_status": statuses[r.name][0], "warning": False},
    } for r in state["rules"].values()]
    edges = [{"id": f"{a}_to_{b}", "source": a, "target": b, "deletable": False}
             for a, b in state["edges"]]
    def act(action_id, label):
        return {"id": action_id, "label": label}

    return {"id": "flow", "nodes": nodes, "edges": edges, "height": "100%", "width": "100%",
            "background_color": "#f0e5d7", "background_marks_color": "#2f223d",
            "options": {"color_mode": color_mode, "minimap": True, "controls": True,
                        "background": "dots", "edge_type": "default",
                        # big graphs: render only what's in view
                        "only_render_visible": len(state["rules"]) > 100,
                        "node_actions": [
                            act("run", "Run this rule"),
                            act("invalidate", "Invalidate this rule"),
                            act("unlock", "Unlock the workflow"),
                            act("select_lineage", "Select its lineage"),
                        ],
                        "toolbar_actions": [
                            act("run", "Run"),
                            act("invalidate", "Invalidate"),
                            act("unlock", "Unlock"),
                        ],
                        "node_group_actions": [
                            act("run", "Run {n} rules"),
                            act("invalidate", "Invalidate {n} rules"),
                            act("unlock", "Unlock the workflow"),
                        ],
                        "toolbar_group_actions": [
                            act("run", "Run {n}"),
                            act("invalidate", "Invalidate {n}"),
                        ],
                        "download_image": True}}


def widget(config):
    """The markup reactR::createReactShinyInput() writes for the widget."""
    return ui.div(
        ui.HTML(
            '<div style="height: 100%" id="flow" class="targetsboard"></div>'
            '<script id="flow_value" type="application/json">0</script>'
            f'<script id="flow_configuration" type="application/json">{json.dumps(config)}</script>'
        ),
        *DEPENDENCIES,
        style="height: 100%; min-height: 320px;",
    )


# ---- Running -------------------------------------------------------------------------------
class Runner:
    """One Snakemake run at a time, in its own process, with the board's
    logger plugin attached. Stop kills the job tree and unlocks, so the
    next run starts cleanly."""

    def __init__(self, workflow_dir, events_path, cores=2, extra_args=()):
        self.workflow_dir = Path(workflow_dir)
        self.events_path = Path(events_path)
        self.console_path = self.events_path.parent / "console.log"
        self.cores = cores
        self.extra_args = tuple(extra_args)
        self.process = None
        self._console_file = None
        self.started_at = None
        self.stop_requested = False

    def command(self, forcerun=None):
        """The snakemake argv for a run (extra args verbatim, e.g.
        --use-conda or an executor plugin's flags; overriding
        --cores/--logger/--keep-going there is the user's choice)."""
        args = [*graph.snakemake_cmd(), "--cores", str(self.cores),
                "--keep-going", "--logger", "snakeboard", *self.extra_args]
        if forcerun:
            # No --until: provenance triggers are ignored for --until
            # targets in Snakemake 9.27, which would make this a no-op
            # (see graph.rerun_command).
            rules = [forcerun] if isinstance(forcerun, str) else list(forcerun)
            args += ["--forcerun", *rules]
        return args

    @property
    def busy(self):
        return self.process is not None and self.process.poll() is None

    def start(self, forcerun=None):
        if self.busy:
            return
        self.events_path.parent.mkdir(parents=True, exist_ok=True)
        self.events_path.unlink(missing_ok=True)
        env = dict(os.environ, SNAKEBOARD_EVENTS=str(self.events_path))
        args = self.command(forcerun)
        # No -q: Snakemake applies quietness before logger handlers see
        # events, so -q would silence the plugin too.
        # The console is captured, not discarded: on POSIX, spawned
        # `run:` jobs print their exceptions to the child's stderr,
        # which no logger plugin ever sees (events.console_tail).
        self.started_at = datetime.now(timezone.utc).isoformat()
        self.stop_requested = False
        if self._console_file is not None:
            self._console_file.close()
        self._console_file = open(self.console_path, "wb")
        self.process = subprocess.Popen(args, cwd=str(self.workflow_dir), env=env,
                                        stdout=self._console_file,
                                        stderr=subprocess.STDOUT)

    def stop(self):
        if not self.busy:
            return
        self.stop_requested = True
        if os.name == "nt":
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(self.process.pid)],
                           capture_output=True)
        else:
            self.process.terminate()
        self.process.wait()
        if self._console_file is not None:
            self._console_file.close()
            self._console_file = None
        try:
            graph.run_snakemake(self.workflow_dir, "--unlock")
        except Exception:
            pass  # unlocking is best-effort; Snakemake says so itself


def _format_size(n):
    n = float(n)
    for unit in ("B", "kB", "MB", "GB"):
        if n < 1000 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1000.0


def _md_seconds(md):
    """Recorded duration in seconds (metadata times are epoch floats,
    datetimes in some Snakemake versions)."""
    a, b = md.get("starttime"), md.get("endtime")
    if a is None or b is None:
        return None
    try:
        d = b - a
        return d.total_seconds() if hasattr(d, "total_seconds") else float(d)
    except TypeError:
        return None


def _built_label(md):
    """'built 2026-12-10 12:56' from recorded metadata, or None."""
    end = md.get("endtime")
    if end is None:
        return None
    try:
        when = end if hasattr(end, "strftime") else datetime.fromtimestamp(
            float(end))
    except (TypeError, ValueError, OSError, OverflowError):
        return None
    return "built " + when.strftime("%Y-%m-%d %H:%M")


ALL_BRANCHES_CAP = 1_000_000  # bytes: combined preview above this is gated


def _all_too_large(rule, workflow_dir):
    """True when previewing every branch's outputs at once would build
    more than ALL_BRANCHES_CAP bytes of previews (upstream's gate)."""
    total = 0
    for o in rule.outputs:
        try:
            total += (workflow_dir / o["output_file"]).stat().st_size
        except OSError:
            pass
        if total > ALL_BRANCHES_CAP:
            return True
    return False


def _job_outputs(rule, branch, workflow_dir):
    """(outputs, jobs, effective_branch, too_large) for a value preview:
    branch None = all jobs' outputs (unless too large, then job 1),
    else that job's outputs (matched by filename)."""
    jobs = (rule.jobs_info or {}).get("list") or []
    if len(jobs) <= 1:
        return list(rule.outputs), jobs, None, False
    too_large = branch is None and _all_too_large(rule, workflow_dir)
    effective = 1 if too_large else branch
    if effective is None:
        return list(rule.outputs), jobs, None, False
    wanted = set((jobs[effective - 1] or {}).get("outputs") or [])
    outs = [o for o in rule.outputs if o["output_file"] in wanted]
    return outs or list(rule.outputs), jobs, effective, too_large


def _rows_table_parts(data):
    """A static (but sortable/filterable, via www/preview.js) table from
    a read_dataframe() dict, with its dims/dtypes line."""
    def row(cells, tag):
        return "<tr>" + "".join(
            f"<{tag}>{html.escape(str(c))}</{tag}>" for c in cells) + "</tr>"

    if not data["columns"] and not data["rows"]:
        return [ui.p("(empty file)")]
    parts = [ui.p(
        f"{data['total_rows']} rows × {len(data['columns'])} cols"
        + ((" · " + ", ".join(f"{c}: {d}" for c, d in
                              zip(data["columns"], data["dtypes"])))
           if data["dtypes"] else ""))]
    parts_html = ("<table class='table table-sm sb-table'><thead>"
                  + row(data["columns"], "th") + "</thead><tbody>"
                  + "".join(row(r, "td") for r in data["rows"]) + "</tbody></table>")
    parts.append(ui.HTML(parts_html))
    if data["truncated"]:
        parts.append(ui.p(
            f"Showing {len(data['rows'])} of {data['total_rows']} rows (truncated)."))
    return parts


def _table_parts(path):
    data = previews.read_dataframe(path)
    if data is None:  # unreadable as a table: fall back to the raw reader
        tab = previews.read_table(path)
        data = {"columns": tab["header"], "dtypes": [], "rows": tab["rows"],
                "total_rows": tab["total_rows"], "truncated": tab["truncated"]}
    return _rows_table_parts(data)


def _json_tree(value, _budget=None, _depth=0):
    """A JSON value as collapsible <details> sections (no JS needed)."""
    if _budget is None:
        _budget = [500]
    _budget[0] -= 1
    if _budget[0] <= 0 or _depth >= 6:
        return [ui.p(ui.tags.code(previews._short(value)))]
    if isinstance(value, dict):
        items = []
        for k, v in list(value.items())[:50]:
            child = _json_tree(v, _budget, _depth + 1)
            items.append(ui.tags.li(ui.tags.strong(str(k) + ": "), *child))
        return [ui.tags.details(
            ui.tags.summary(f"dict · {len(value)} keys"),
            ui.tags.ul(*items))]
    if isinstance(value, list):
        items = []
        for v in value[:50]:
            items.append(ui.tags.li(*_json_tree(v, _budget, _depth + 1)))
        return [ui.tags.details(
            ui.tags.summary(f"list · {len(value)} items"),
            ui.tags.ul(*items))]
    return [ui.tags.code(previews._short(value))]


def _frame_parts(data, path, use_widget):
    """(parts, widget_used) for a read_dataframe() result: an
    interactive itables DataTable when the preview extra is
    installed, else the enhanced static table.

    The DataTable renders inside the same sandboxed iframe as HTML
    previews: itables' own generated markup/script (connected=False,
    offline bundle served as a page dependency), so DataTables'
    dynamically created inputs never enter Shiny's input-binding
    scan, and pane transitions cannot strand a half-built reactive
    widget (the shinywidgets-output route errored exactly there)."""
    if data is None:
        return [ui.p("Install the preview extra (`pip install "
                     "\"snakeboard[preview]\"`) to preview this file as "
                     "a data frame.")], False
    dims = ui.p(f"{data['total_rows']} rows × {len(data['columns'])} cols"
                + ((" · " + ", ".join(
                    f"{c}: {d}" for c, d in
                    zip(data["columns"], data["dtypes"])))
                   if data["dtypes"] else ""))
    if use_widget and HAVE_ITABLES and data.get("frame") is not None:
        frame = data["frame"]
        if len(frame) > previews.DF_MAX_ROWS:
            frame = frame.head(previews.DF_MAX_ROWS)
        srcdoc = (_itables_init_html()
                  + _to_html_datatable(frame, connected=False))
        iframe = ui.HTML(
            '<iframe sandbox="allow-scripts" '
            'style="width:100%;height:70vh;min-height:300px;resize:vertical;'
            'border:1px solid #ddd;background:#fff;" '
            f'srcdoc="{html.escape(srcdoc, quote=True)}"></iframe>')
        return [dims, iframe], True
    return _rows_table_parts(data), False


def _object_parts(path, use_widget):
    """(parts, widget_used) for pickle/numpy/parquet-ish outputs."""
    frame_data = previews.read_dataframe(path)
    if frame_data is not None:
        return _frame_parts(frame_data, path, use_widget)
    summary = previews.summarize_object(path)
    if summary is None:
        return [ui.p("Cannot summarize this file here — install the "
                     "preview extra (`pip install \"snakeboard[preview]\"`) "
                     "for pickle/numpy summaries, or open it in its own viewer.")], False
    if summary.get("frame") is not None:
        return _frame_parts(
            {"columns": summary["columns"], "dtypes": summary["dtypes"],
             "rows": [], "total_rows": summary["shape"][0],
             "truncated": False, "frame": summary["frame"]}, path, use_widget)
    parts = [ui.p(f"{summary['type']}"
                  + (f" · shape {summary['shape']}" if "shape" in summary else "")
                  + (f" · {summary['len']} items" if "len" in summary else ""))]
    if summary.get("keys"):
        parts.append(ui.p("keys: " + ", ".join(summary["keys"])))
    if summary.get("head"):
        parts.append(ui.pre(summary["head"]))
    return parts, False


def _value_parts(path, use_widget=False):
    """(parts, widget_used): the preview body for one output file.

    Interactive HTML runs under `sandbox="allow-scripts"` (no
    `allow-same-origin`): self-contained Plotly/Bokeh/Altair exports
    and Quarto pages work, but framed scripts cannot reach this page
    or its origin. The frame is resizable and viewport-height."""
    kind = previews.classify(path)
    if kind == "table":
        if use_widget and HAVE_ITABLES:
            return _frame_parts(previews.read_dataframe(path), path, True)
        return _table_parts(path), False
    if kind == "dataframe":
        return _frame_parts(previews.read_dataframe(path), path, use_widget)
    if kind == "object":
        return _object_parts(path, use_widget)
    if kind == "image":
        uri = previews.image_data_uri(path)
        if uri is None:
            return [ui.p(f"Image too large to preview ({path.stat().st_size} bytes).")], False
        return [ui.img(src=uri, style="max-width: 100%;")], False
    if kind == "html":
        shown, total, truncated = previews.read_html(path)
        parts = [ui.HTML(
            '<iframe sandbox="allow-scripts" '
            'style="width:100%;height:70vh;min-height:300px;resize:vertical;'
            'border:1px solid #ddd;" '
            f'srcdoc="{html.escape(shown, quote=True)}"></iframe>'),
            ui.p("Interactive HTML runs in a sandboxed frame (scripts "
                 "allowed, this page unreachable from it).")]
        if truncated:
            parts.append(ui.p(previews.text_note(len(shown), total, "bytes")))
        return parts, False
    if kind == "json":
        value = previews.read_json_value(path)
        if value is not None:
            return [ui.div(*_json_tree(value))], False
    if kind == "binary":
        return [ui.p(f"Binary file ({path.stat().st_size} bytes) — "
                      "open it in its own viewer.")], False
    shown, total, truncated = previews.read_text_preview(path)
    parts = [ui.pre(shown)]
    if truncated:
        parts.append(ui.p(previews.text_note(len(shown), total)))
    return parts, False


def _read_lines(paths, workflow_dir):
    out = []
    for p in paths:
        try:
            out.append(Path(workflow_dir, p).read_text(encoding="utf-8", errors="replace"))
        except OSError:
            pass
    return "".join(out)


# ---- The app --------------------------------------------------------------------------------
def create_app(workflow_dir=None, events_path=None, cores=2, via_api=True,
               extra_args=(), theme=None, watch_log=None):
    """`theme`: a board theme name (snakeboard/themes.py) forcing the
    starting theme over the browser-remembered pick; or $SNAKEBOARD_THEME.
    Unknown names are an error here, at startup, not in the page.

    `watch_log`: a logwatch spec (`latest`, a log file/dir, or
    `ssh://...`, see logwatch.parse_watch_spec) — read-only mode
    mirroring a run started elsewhere from its log (#6)."""
    forced_theme = theme or os.environ.get("SNAKEBOARD_THEME") or None
    if forced_theme:
        board_themes.check_theme(forced_theme)
    workflow_dir = Path(workflow_dir) if workflow_dir is not None else default_workflow()
    events_path = (Path(events_path) if events_path is not None
                   else default_events_path(workflow_dir))
    runner = Runner(workflow_dir, events_path, cores=cores, extra_args=extra_args)
    initial = graph.board_state(workflow_dir, use_api=via_api)
    runs_path = events_path.parent / "runs.jsonl"
    initial_records = recorder.read_records(runs_path)
    initial_errors = recorder.last_errors(initial_records)

    # read-only watch mode (#6): a follower thread turns the watched
    # log into the same event shapes the logger plugin writes, into
    # this board's own events/console files; everything downstream
    # (ticks, follow_run, the folds) then works unchanged, with the
    # mutating controls disabled below
    watch_follower = None
    if watch_log is not None:
        target = board_logwatch.parse_watch_spec(watch_log, workflow_dir)
        events_path.parent.mkdir(parents=True, exist_ok=True)
        events_path.write_text("", encoding="utf-8")
        runner.console_path.write_bytes(b"")
        watch_follower = board_logwatch.Follower(target)

        def _emit_watch(result):
            if result.reset:
                events_path.write_text("", encoding="utf-8")
                runner.console_path.write_bytes(b"")
            if result.events:
                with open(events_path, "a", encoding="utf-8") as f:
                    for e in result.events:
                        f.write(json.dumps(e, default=str) + "\n")
            if result.raw:
                with open(runner.console_path, "a", encoding="utf-8") as f:
                    f.write(result.raw)

        board_logwatch.start_thread(watch_follower, _emit_watch)

    def app_ui(request):
        # Per-request UI: the effective theme (forced > ?theme= pick >
        # default) is compiled into this page load by Shiny's Theme
        # machinery; www/themes.js reloads with ?theme= on a pick and
        # restores the remembered pick on load.
        params = request.query_params if request is not None else {}
        effective = board_themes.resolve_theme(
            forced_theme, params.get("theme"))
        dark_only = board_themes.is_dark_only(effective)
        qmode = params.get("mode")
        initial_mode = "dark" if dark_only else (
            qmode if qmode in ("light", "dark") else "light")
        cfg = {"forced": forced_theme is not None, "current": effective,
               "darkOnly": dark_only}
        # The theme cluster, translated from targetsboard's theme_ui:
        # a native select and a plain action button carrying sun/moon
        # icons (one shown per mode, by CSS), beside bslib's hidden
        # dark-mode input which actually holds the mode. The visible
        # button flips it server-side (see _mode_toggled).
        mode_button = ui.input_action_button(
            "mode", None,
            icon=ui.span(
                ui.span(icon_svg("sun"), class_="tb-mode-light"),
                ui.span(icon_svg("moon"), class_="tb-mode-dark")),
            title="Light or dark mode",
            class_="btn-sm tb-mode-button")
        if dark_only:
            mode_button = ui.div(mode_button, style="display: none;")
        theme_cluster = ui.div(
            ui.input_select(
                "theme_pick", "Theme",
                choices=board_themes.theme_choices(), selected=effective,
                selectize=False, width="auto"),
            mode_button,
            ui.div(ui.input_dark_mode(id="dark_mode", mode=initial_mode),
                   class_="d-none"),
            class_="tb-theme d-flex align-items-center gap-2")
        # Layout parity with targetsboard (issue #19): top bar (brand,
        # theme picker, dark toggle), "Control Panel" sidebar (run
        # controls, run summary), a workflow bar, then a tab card —
        # Board (graph + fixed preview sidebar), Problems, Log
        # (timeline + console), Script. All Shiny/bslib primitives.
        topbar = ui.div(
            ui.tags.style(CHROME_CSS),
            ui.span("snakeboard", class_="fw-bold"),
            theme_cluster,
            style="display:flex;justify-content:space-between;"
                  "align-items:center;width:100%;")
        return ui.page_sidebar(
            ui.sidebar(
                ui.tags.script(
                    f"window.__sbTheme = {json.dumps(cfg)};"),
                ui.input_action_button(
                    "run_all", "Run all", icon=icon_svg("play"),
                    disabled=watch_log is not None,
                    title="Read-only: watching a run started elsewhere"
                    if watch_log is not None else None),
                ui.input_action_button(
                    "stop", "Stop", icon=icon_svg("stop"),
                    disabled=watch_log is not None,
                    title="Read-only: watching a run started elsewhere"
                    if watch_log is not None else None),
                ui.hr(),
                ui.output_ui("info"),
                ui.output_ui("runs_list"),
                title="Control Panel",
                width=260,
            ),
            # The workflow bar, translated from targetsboard's script
            # bar (script_ui): an input group with the icon-only
            # Refresh beside the path as a readonly address field.
            # (No Load/suggestions: switching workflows is a folder
            # change, decided against earlier.)
            ui.div(
                ui.div(
                    ui.input_action_button(
                        "refresh", None, icon=icon_svg("rotate-right"),
                        title="Refresh: read the workflow again"),
                    ui.tags.input(
                        type="text", readonly="readonly",
                        class_="form-control tb-address-path",
                        value=str(workflow_dir),
                        **{"aria-label": "Workflow", "spellcheck": "false"}),
                    class_="input-group input-group-sm tb-address"),
                class_="tb-address-bar d-flex align-items-center gap-2"),
            ui.navset_card_underline(
                ui.nav_panel(
                    "Board",
                    # padding 0, as targetsboard's tb-board-pane: the
                    # graph takes the whole card area, edge to edge
                    ui.card_body(
                        ui.layout_sidebar(
                            ui.sidebar(
                                # #preview wraps the two outputs (note
                                # above the card, then the card/facts):
                                # searches frame content by the wrapper,
                                # each output recomputes on its own (#23)
                                ui.div(
                                    ui.output_ui("preview_note"),
                                    ui.output_ui("preview_card"),
                                    id="preview"),
                                # open="always" + width="40%" (as
                                # targetsboard's preview pane): the fixed
                                # pane stays in the layout grid at every
                                # width — a fixed pixel width squeezed the
                                # canvas column below its content width on
                                # narrower windows and the widget painted
                                # over the pane (#29)
                                position="right", width="40%",
                                open="always",
                                title="Details / value / problem"),
                            # min-width: 0 lets the canvas grid column
                            # actually shrink (grid items otherwise refuse
                            # to go below the widget's content width) (#29)
                            ui.div(
                                widget(configuration(
                                    initial,
                                    board_events.idle_statuses(
                                        initial, initial_errors),
                                    color_mode="dark" if initial_mode == "dark"
                                    else "light")),
                                style="min-width: 0; height: 100%; "
                                      "overflow: hidden;"),
                            class_="p-0"),
                        padding=0, class_="tb-board-pane"),
                    value="board"),
                ui.nav_panel(
                    ui.span("Problems ",
                            ui.output_ui("problems_count", inline=True)),
                    _output_widget("problems") if HAVE_REACTABLE
                    else ui.output_ui("problems"),
                    value="problems"),
                ui.nav_panel(
                    "Log",
                    ui.output_ui("timeline"),
                    ui.output_text("replay_clock"),
                    ui.h6("Console"),
                    ui.output_ui("run_log"),
                    value="log"),
                ui.nav_panel(
                    "Script",
                    ui.output_ui("script_view"),
                    value="script"),
                id="view_tabs",
                full_screen=True,
            ),
            title=topbar,
            fillable=True,
            theme=board_themes.shiny_theme(effective),
        )

    def server(input, output, session):
        state = reactive.value(initial)
        errors = reactive.value(initial_errors)
        runs = reactive.value(initial_records)
        was_busy = reactive.value(False)
        # what the side pane shows: ("details", rule) from a click
        # (focus), ("value", rule) from a double-click,
        # ("job", (pattern, position)) from a branch click
        pane = reactive.value(("details", None))
        unfolded = reactive.value(None)
        # value-pane branch pick (#23): None = all branches, else the
        # 1-based job position; tab_mem = the last picked preview tab
        branch_sel = reactive.value(None)
        tab_mem = reactive.value(None)
        watch_status = reactive.value(None)

        # the theme this session resolved to (same precedence as the
        # UI callable), and the widget's colour mode from Shiny's
        # dark-mode input (dark-only themes are always dark)
        try:
            _search = session.client_data["url_search"] or ""
        except Exception:
            _search = ""
        _qs = parse_qs(_search.lstrip("?"))
        theme_name = board_themes.resolve_theme(
            forced_theme, (_qs.get("theme") or [None])[0])
        theme_dark_only = board_themes.is_dark_only(theme_name)

        def current_color_mode():
            if theme_dark_only:
                return "dark"
            try:
                value = input.dark_mode()
            except Exception:
                value = None
            return "dark" if value == "dark" else "light"

        @reactive.effect
        @reactive.event(lambda: current_color_mode())
        async def _mode_changed():
            await redraw()

        @reactive.effect
        @reactive.event(lambda: input.mode() if "mode" in input else None)
        def _mode_toggled():
            # the top bar's sun/moon button flips bslib's hidden
            # dark-mode input, which owns the page mode (and its
            # change redraws the widget in the new color_mode)
            if theme_dark_only:
                return
            ui.update_dark_mode(
                "light" if current_color_mode() == "dark" else "dark")

        def _widget_input(name):
            return getattr(input, name)() if name in input else None

        @reactive.effect
        @reactive.event(lambda: _widget_input("flow_focused_node"))
        def _focused():
            if _widget_input("flow_focused_node"):
                pane.set(("details", _widget_input("flow_focused_node")))

        @reactive.effect
        @reactive.event(lambda: _widget_input("flow_double_clicked_node"))
        def _double_clicked():
            if _widget_input("flow_double_clicked_node"):
                pane.set(("value", _widget_input("flow_double_clicked_node")))

        _pane_target_seen = {"target": None}

        @reactive.effect
        def _branch_reset():
            # a new pane target starts from all branches (its own picker)
            _mode, target = pane()
            if target != _pane_target_seen["target"]:
                _pane_target_seen["target"] = target
                if branch_sel() is not None:
                    branch_sel.set(None)

        def _cycle_branch(delta):
            mode, target = pane()
            if mode != "value" or not target:
                return
            with reactive.isolate():
                rule = state()["rules"].get(target)
            if rule is None:
                return
            jobs = (rule.jobs_info or {}).get("list") or []
            if len(jobs) <= 1:
                return
            positions = (list(range(1, len(jobs) + 1))
                         if _all_too_large(rule, workflow_dir)
                         else [None] + list(range(1, len(jobs) + 1)))
            cur = branch_sel()
            if cur not in positions:
                cur = positions[0]
            branch_sel.set(positions[(positions.index(cur) + delta)
                                     % len(positions)])

        @reactive.effect
        @reactive.event(lambda: _widget_input("preview_branch_prev"))
        def _branch_prev():
            if _widget_input("preview_branch_prev"):
                _cycle_branch(-1)

        @reactive.effect
        @reactive.event(lambda: _widget_input("preview_branch_next"))
        def _branch_next():
            if _widget_input("preview_branch_next"):
                _cycle_branch(1)

        @reactive.effect
        @reactive.event(lambda: _widget_input("preview_branch_num"))
        def _branch_num():
            v = _widget_input("preview_branch_num")
            if v in (None, ""):
                return
            try:
                v = int(float(v))
            except (TypeError, ValueError):
                return
            with reactive.isolate():
                cur = branch_sel()
            want = None if v <= 0 else v
            if want != cur:
                branch_sel.set(want)

        @reactive.effect
        @reactive.event(lambda: _widget_input("preview_tabs"))
        def _tab_picked():
            v = _widget_input("preview_tabs")
            if v:
                tab_mem.set(v)

        @reactive.poll(lambda: (events_path.stat().st_mtime if events_path.exists() else 0,
                                runner.busy), 0.5)
        def ticks():
            events = board_events.read_events(events_path)
            busy = runner.busy
            if watch_follower is not None:
                # a watched run is "busy" between its first event and
                # its run_finished, exactly like a board-started run
                active = False
                for e in events:
                    if e.get("event") in ("workflow_started", "run_info",
                                          "job_info"):
                        active = True
                    elif e.get("event") == "run_finished":
                        active = False
                busy = busy or active
            return events, busy

        @reactive.effect
        def _watch_status_poll():
            # the follower's status, mirrored reactively (an effect,
            # not the ticks poll: setting a reactive from inside a
            # calculation corrupts Shiny's output progress state)
            if watch_follower is None:
                return
            reactive.invalidate_later(1.0)
            if watch_follower.status != watch_status():
                watch_status.set(watch_follower.status)

        async def send_statuses(statuses, branches=None):
            msg = {"id": "flow", "nodes": [{"id": k, "type": board_events.node_type(v[0]),
                                            "target_status": v[0]}
                                           for k, v in statuses.items()]}
            if branches is not None:
                msg["branches"] = branches
            await session.send_custom_message("targetsboard:status", msg)

        async def redraw():
            s = graph.board_state(workflow_dir, use_api=via_api)
            state.set(s)
            # Not async in Shiny for Python (send_custom_message is).
            session.send_input_message(
                "flow", {"value": 0,
                         "configuration": configuration(
                             s, board_events.idle_statuses(s, errors()),
                             color_mode=current_color_mode())})

        checkpoint_seen = set()

        @reactive.poll(lambda: board_file_key(workflow_dir), 2.0)
        def board_files():
            return board_file_key(workflow_dir)

        board_key = reactive.value(None)

        @reactive.effect
        async def _follow_files():
            # external edits and console runs: refresh when the
            # Snakefile or the metadata directory moves, unless the
            # board's own run is going (follow_run redraws at its end)
            key = board_files()
            if board_key() is None:
                board_key.set(key)
                return
            if key == board_key():
                return
            board_key.set(key)
            if runner.busy:
                return
            try:
                await redraw()
            except Exception:
                pass  # mid-edit (e.g. a half-written Snakefile): keep the last good graph

        @reactive.effect
        async def follow_run():
            events, busy = ticks()
            s = state()
            running, per_rule, errs = board_events.run_progress(events)
            if busy:
                # During a run, live events win: --summary's plan column is
                # not reliable for outputs still being built.
                statuses = {}
                for name in s["rules"]:
                    if name in errs:
                        statuses[name] = ("errored", "")
                    elif name in running:
                        statuses[name] = ("running", "")
                    elif (name in per_rule
                          and per_rule[name]["done"] == per_rule[name]["total"]):
                        statuses[name] = ("uptodate", "")
                branch_payload = {k: v for k, v in per_rule.items() if v["total"] > 1}
                await send_statuses(statuses, branches=branch_payload)
                if not was_busy():
                    checkpoint_seen.clear()
                checkpoint_keys = {
                    (name, tuple(sorted((j.get("wildcards") or {}).items())))
                    for name, r in s["rules"].items()
                    for j in (r.jobs_info or {}).get("list", [])
                    if j.get("checkpoint")}
                finished = (board_events.checkpoint_done(events, checkpoint_keys)
                            - checkpoint_seen)
                if finished:
                    # a checkpoint can change the DAG itself: redraw
                    # mid-run so the new jobs appear, then recolor live
                    checkpoint_seen.update(finished)
                    await redraw()
                    await send_statuses(statuses, branches=branch_payload)
            elif was_busy() and watch_follower is not None \
                    and (per_rule or errs):
                # a watched run just ended (#6): record it and settle
                # statuses from the log fold — the local graph does not
                # know the remote run's outputs, so no redraw here.
                # (per_rule empty = the decoy-log rollover at startup:
                # no real run was watched, so no record.)
                errors.set(errs)
                ended_at = datetime.now(timezone.utc).isoformat()
                finished = [e for e in events
                            if e.get("event") == "run_finished"]
                stopped = bool(finished and finished[-1].get("stopped"))
                first_t = next((e.get("t") for e in events if e.get("t")),
                               None)
                started_at = (datetime.fromtimestamp(first_t, timezone.utc)
                              .isoformat() if first_t else ended_at)
                record = recorder.build_record(
                    started_at, ended_at, per_rule, errs, stopped=stopped,
                    exit_code=None if stopped else (1 if errs else 0),
                    trigger="watch")
                recorder.append_record(runs_path, record)
                runs.set(recorder.read_records(runs_path))
                final = {}
                for name in s["rules"]:
                    if name in errs:
                        final[name] = ("errored", "")
                    elif per_rule.get(name, {}).get("total") and \
                            per_rule[name]["done"] >= per_rule[name]["total"]:
                        final[name] = ("uptodate", "")
                    else:
                        final[name] = ("outdated", "")
                await send_statuses(final, branches={})
            elif was_busy():  # the run just ended: record it, re-read --summary, keep its errors
                errors.set(errs)
                ended_at = datetime.now(timezone.utc).isoformat()
                record = recorder.build_record(
                    runner.started_at or ended_at, ended_at, per_rule, errs,
                    stopped=runner.stop_requested,
                    exit_code=runner.process.poll() if runner.process else None)
                recorder.append_record(runs_path, record)
                runs.set(recorder.read_records(runs_path))
                await redraw()
                # The widget keeps live statuses over a redraw: settle every
                # node explicitly, as the R board does when a run ends (jobs
                # a Stop cancelled show as outdated again).
                await send_statuses(board_events.idle_statuses(state(), errs), branches={})
            was_busy.set(busy)

        @reactive.effect
        @reactive.event(input.run_all)
        def _run():
            if watch_follower is None:      # read-only in watch mode (#6)
                runner.start()

        @reactive.effect
        @reactive.event(input.stop)
        def _stop():
            if watch_follower is None:
                runner.stop()

        @reactive.effect
        @reactive.event(input.refresh)
        async def _refresh():
            await redraw()

        @reactive.effect
        @reactive.event(lambda: _widget_input("flow_node_action"))
        async def _node_action():
            payload = _widget_input("flow_node_action") or {}
            action = payload.get("action")
            if not action:
                return
            if action == "fold":
                unfolded.set(None)
                return
            if action == "unfold":
                target = payload.get("node")
                unfolded.set(None if unfolded() == target else target)
                return
            if watch_follower is not None and action in (
                    "run", "invalidate", "unlock"):
                return                      # read-only in watch mode (#6)
            nodes = payload.get("nodes") or (
                [payload["node"]] if payload.get("node") else [])
            nodes = [n for n in nodes if n in state()["rules"]]
            outputs = list(dict.fromkeys(
                o["output_file"] for n in nodes
                for o in state()["rules"][n].outputs))
            if action == "run" and nodes:
                runner.start(forcerun=nodes)
            elif action == "invalidate" and nodes:
                graph.invalidate_outputs(workflow_dir, outputs)
                await redraw()
            elif action == "unlock":
                try:
                    graph.run_snakemake(workflow_dir, "--unlock")
                except Exception:
                    pass  # unlocking when not locked is Snakemake's call

        @reactive.effect
        @reactive.event(lambda: _widget_input("flow_branch_click"))
        def _branch_clicked():
            payload = _widget_input("flow_branch_click") or {}
            if payload.get("pattern") and payload.get("position"):
                pane.set(("job", (payload["pattern"], int(payload["position"]))))

        @reactive.effect
        async def _send_unfold():
            # one pattern unfolded at a time; branches follow the run
            # (live statuses while busy, summary + recorded errors after)
            pattern = unfolded()
            s = state()
            msg = {"id": "flow", "command": "unfold"}
            if pattern and pattern in s["rules"]:
                events_now, busy = ticks()
                if busy:
                    _, _, live_errs = board_events.run_progress(events_now)
                    branches, more = board_events.branch_list(
                        s["rules"][pattern], live_errs,
                        board_events.job_statuses(events_now))
                else:
                    branches, more = board_events.branch_list(
                        s["rules"][pattern], errors(), {})
                msg.update({"pattern": pattern, "branches": branches, "more": more})
            await session.send_custom_message("targetsboard:command", msg)

        @render.ui
        def info():
            # the run summary (targetsboard's sidebar block): counts
            # first, then the measured refresh times and focus. The
            # exact phrases ("run going:", "focused:") are what the
            # browser checks wait on — keep them.
            s = state()
            _, busy = ticks()
            counts = {}
            for status, _desc in board_events.idle_statuses(
                    s, errors()).values():
                counts[status] = counts.get(status, 0) + 1
            summary = " · ".join(
                f"{counts.get(k, 0)} {k}"
                for k in ("uptodate", "outdated", "running", "errored")
                if counts.get(k))
            lines = [
                f"{summary} · {len(s['rules'])} rules" if summary
                else f"{len(s['rules'])} rules",
                f"run going: {busy}",
                f"rulegraph: {s['timings']['rulegraph']:.1f} s",
                f"summary:   {s['timings']['summary']:.1f} s",
                f"focused:   {input.flow_focused_node() if 'flow_focused_node' in input else None}",
            ]
            if watch_follower is not None:
                text = {
                    "waiting": "waiting for the log to appear…",
                    "following": f"following {watch_follower.display}",
                    "lost": "connection lost — reconnecting…",
                    "ended": "run finished — watching for the next log",
                }.get(watch_status(), "…")
                lines.append(f"watch: {text}")
            return ui.div(*[ui.p(line, class_="small") for line in lines])

        @render.ui
        def problems_count():
            n = len(errors())
            if not n:
                return ui.span()
            return ui.span(str(n), class_="badge ms-1 text-bg-danger")

        def _problems_table(errs):
            # targetsboard's shape: a reactable table, row click sends
            # the rule name (board_table's row_click_js). reactable-py
            # wants a DataFrame and Column(id, name).
            import pandas as _pd

            records = {"rule": [], "problem": [], "message": [],
                       "log": []}
            for name in sorted(errs):
                e = errs[name]
                records["rule"].append(name)
                records["problem"].append("Error")
                records["message"].append(
                    (e.get("detail") or e["job"].get("msg", ""))
                    .splitlines()[0][:300] if (e.get("detail")
                                               or e["job"].get("msg"))
                    else "")
                records["log"].append(", ".join(e["job"].get("log", [])))
            return _Reactable(
                _pd.DataFrame(records),
                columns=[
                    _ReactableColumn(id="rule", name="Rule",
                                     min_width=120),
                    _ReactableColumn(id="problem", name="Problem",
                                     width=130),
                    _ReactableColumn(id="message", name="Message",
                                     min_width=300),
                    _ReactableColumn(id="log", name="Log",
                                     min_width=180),
                ],
                default_page_size=50,
                wrap=False,
                on_click=_ReactableJS(
                    "function(row) { if (row && row.values && "
                    "row.values.rule) Shiny.setInputValue("
                    "'problem_focus', row.values.rule, "
                    "{priority: 'event'}); }"))

        if HAVE_REACTABLE:
            @_render_reactable
            def problems():
                return _problems_table(errors())
        else:
            @render.ui
            def problems():
                errs = errors()
                if not errs:
                    return ui.p("No problems — nothing has errored in the "
                                "last watched run.")
                parts = []
                for name in sorted(errs):
                    e = errs[name]
                    detail = e.get("detail") or e["job"].get("msg", "")
                    logs = e["job"].get("log", [])
                    parts.append(ui.div(
                        ui.h6(f"{name} — errored"),
                        ui.pre(detail[:1000]),
                        *[ui.p(f"log: {log}") for log in logs],
                        ui.pre(graph.rerun_command(name,
                                                   cores=runner.cores)),
                        ui.tags.button(
                            "Show details",
                            class_="btn btn-sm btn-outline-secondary",
                            onclick="Shiny.setInputValue('problem_focus', "
                                    f"'{name}', {{priority: 'event'}})"),
                        ui.hr()))
                return ui.div(*parts)

        @reactive.effect
        @reactive.event(lambda: input.problem_focus()
                        if "problem_focus" in input else None)
        def _problem_focused():
            name = input.problem_focus()
            if name:
                pane.set(("details", name))
                ui.update_navset("view_tabs", selected="board")

        @render.ui
        def run_log():
            tail = board_events.console_tail(runner.console_path, limit=20000)
            return ui.pre(tail or "(no console captured yet — runs the "
                                  "board starts capture theirs here)")

        @render.ui
        def script_view():
            for candidate in ("Snakefile", "snakefile"):
                path = workflow_dir / candidate
                if path.exists():
                    break
            else:
                return ui.p("No Snakefile in this folder.")
            text = path.read_text(encoding="utf-8", errors="replace")
            parts = [ui.h6(str(path))]
            if len(text) > 100_000:
                parts.append(ui.p(
                    f"Showing first 100000 of {len(text)} characters "
                    "(truncated)."))
                text = text[:100_000]
            parts.append(ui.pre(text))
            return ui.div(*parts)

        def _rule_fact_values(rule):
            """(inputs, outputs, params, wildcards, logs) for a rule,
            from jobs_info with recorded metadata as fallback."""
            info = rule.jobs_info or {}
            inputs = info.get("inputs") or sorted({
                i for o in rule.outputs
                for i in (o.get("metadata") or {}).get("input", [])})
            outputs = info.get("outputs") or [o["output_file"]
                                              for o in rule.outputs]
            params = info.get("params")
            if params is None:
                for o in rule.outputs:
                    if (o.get("metadata") or {}).get("params"):
                        params = o["metadata"]["params"]
                        break
            wildcards = info.get("wildcards") or []
            logs = info.get("log") or sorted({
                *{o["log-file(s)"] for o in rule.outputs
                  if o.get("log-file(s)") not in (None, "-", "")},
                *{l for o in rule.outputs
                  for l in (o.get("metadata") or {}).get("log", [])}})
            return inputs, outputs, params, wildcards, logs

        def _wildcards_text(wildcards):
            shown = ["{" + ", ".join(f"{k}={v}" for k, v in sorted(wc.items()))
                     + "}" for wc in wildcards[:10]]
            text = "wildcards: " + "; ".join(shown)
            if len(wildcards) > 10:
                text += f" (+{len(wildcards) - 10} more)"
            return text

        def _rule_facts(name, rule):
            """The details-mode facts below the note: heading, inputs,
            outputs, params, wildcards, log, and how to rerun it."""
            status, _desc = board_events.idle_statuses(
                state(), errors()).get(name, ("outdated", ""))
            parts = [ui.h6(f"{name} — {status}")]
            inputs, outputs, params, wildcards, logs = _rule_fact_values(rule)
            if inputs:
                parts.append(ui.p("inputs: " + ", ".join(inputs)))
            if outputs:
                parts.append(ui.p("outputs: " + ", ".join(outputs)))
            if params is not None:
                parts.append(ui.p("params: " + json.dumps(params, default=str)))
            if wildcards:
                parts.append(ui.p(_wildcards_text(wildcards)))
            if logs:
                parts.append(ui.p("log: " + ", ".join(logs)))
            if rule.pending:
                parts += [ui.h6("Rerun just this rule"),
                          ui.pre(graph.rerun_command(name, cores=runner.cores))]
            return parts

        def _why_parts(rule):
            if not rule.details:
                return []
            return [ui.h6("Why outdated"),
                    ui.tags.ul(*[ui.tags.li(d) for d in rule.details])]

        def _problem_parts(name, rule):
            """An errored rule's problem stack (the note above the card
            in value mode): exception, log, rerun, captured console."""
            e = errors()[name]
            log = _read_lines(e["job"].get("log", []), workflow_dir)
            parts = [ui.h6("Error", style="color:#C93312"),
                     ui.pre(e.get("detail", e["job"].get("msg", ""))),
                     ui.h6("Log"), ui.pre(log or "(no log)")]
            parts += [ui.h6("Rerun just this job"),
                      ui.pre(graph.rerun_command(name, cores=runner.cores))]
            shellcmd = (rule.jobs_info or {}).get("shellcmd") or next(
                (o["metadata"]["shellcmd"] for o in rule.outputs
                 if (o.get("metadata") or {}).get("shellcmd")), None)
            if shellcmd:
                parts += [ui.h6("Shell command"),
                          ui.pre(str(shellcmd)[:1000])]
            tail = board_events.console_tail(runner.console_path)
            if tail:
                parts += [ui.h6("Console"), ui.pre(tail)]
            return parts

        def _command_parts(name, rule, outs):
            """The Command tab: recorded shell command or code, plus
            the rerun command."""
            info = rule.jobs_info or {}
            shellcmd = info.get("shellcmd") or next(
                ((o.get("metadata") or {}).get("shellcmd") for o in outs
                 if (o.get("metadata") or {}).get("shellcmd")), None)
            code = None if shellcmd else next(
                ((o.get("metadata") or {}).get("code") for o in outs
                 if (o.get("metadata") or {}).get("code")), None)
            parts = []
            if shellcmd:
                parts += [ui.h6("Shell command"),
                          ui.pre(str(shellcmd)[:1000])]
            elif code:
                parts += [ui.h6("Code"), ui.pre(str(code).strip()[:1000])]
            else:
                parts.append(ui.p(
                    "No shell command or code was recorded for this "
                    "rule (it has not run yet)."))
            parts += [ui.h6("Rerun just this rule"),
                      ui.pre(graph.rerun_command(name, cores=runner.cores))]
            return parts

        def _settings_parts(rule, outs):
            """The Settings tab: structured facts only (no hints
            engine — the non-goal in #23)."""
            inputs, outputs, params, wildcards, logs = _rule_fact_values(rule)
            parts = []
            for o in outs:
                md = o.get("metadata") or {}
                secs = _md_seconds(md)
                if secs is not None:
                    parts.append(ui.p(f"built in {secs:.1f} s"))
                    break
            if params is not None:
                parts.append(ui.p("params: " + json.dumps(params, default=str)))
            if wildcards:
                parts.append(ui.p(_wildcards_text(wildcards)))
            if inputs:
                parts.append(ui.p("inputs: " + ", ".join(inputs)))
            if outputs:
                parts.append(ui.p("outputs: " + ", ".join(outputs)))
            if logs:
                parts.append(ui.p("log: " + ", ".join(logs)))
            return parts or [ui.p("Nothing recorded yet (not built).")]

        @render.ui
        def runs_list():
            records = runs()
            if not records:
                return ui.p("No runs recorded yet.")
            items = [ui.tags.li(recorder.format_record_line(r))
                     for r in reversed(records[-8:])]
            return ui.div(ui.h6("Runs"), ui.tags.ul(*items))

        def job_details(pattern, position, rule):
            jobs = (rule.jobs_info or {}).get("list") or []
            if not 1 <= position <= len(jobs):
                return [ui.p("Unknown job.")]
            job = jobs[position - 1]
            events_now, busy = ticks()
            if busy:
                _, _, live_errs = board_events.run_progress(events_now)
                branches, _ = board_events.branch_list(
                    rule, live_errs, board_events.job_statuses(events_now))
            else:
                branches, _ = board_events.branch_list(rule, errors(), {})
            status = next((b["status"] for b in branches
                           if b["position"] == position), "outdated")
            wildcards = job.get("wildcards") or {}
            label = "; ".join(f"{k}={v}" for k, v in wildcards.items()) or f"job {position}"
            parts = [ui.h6(f"{pattern} job — {label}"),
                     ui.p(f"status: {status} (branch {position} of {len(jobs)})")]
            if wildcards:
                parts.append(ui.p("wildcards: " + ", ".join(
                    f"{k}={v}" for k, v in wildcards.items())))
            if job.get("inputs"):
                parts.append(ui.p("inputs: " + ", ".join(job["inputs"])))
            if job.get("outputs"):
                parts.append(ui.p("outputs: " + ", ".join(job["outputs"])))
            if job.get("params") is not None:
                parts.append(ui.p("params: " + json.dumps(job["params"], default=str)))
            if job.get("log"):
                parts.append(ui.p("log: " + ", ".join(job["log"])))
                log_text = _read_lines(job["log"][:1], workflow_dir)
                if log_text:
                    parts.append(ui.pre(log_text[:2000]))
            if job.get("shellcmd"):
                parts += [ui.h6("Shell command"), ui.pre(str(job["shellcmd"])[:1000])]
            parts += [ui.h6("Rerun this rule (rebuilds this job too)"),
                      ui.pre(graph.rerun_command(pattern, cores=runner.cores))]
            return parts

        def _value_card(name, rule, branch):
            """The value card (#23): header (name, facts row, branch
            picker, copy chip) over a tabbed body — one tab per output,
            then Command and Settings. All tabs render from this one
            build; switching tabs (and the tab memory) is client-side
            plus the memory effect, so no file is re-read per click."""
            outs, jobs, effective, too_large = _job_outputs(
                rule, branch, workflow_dir)
            panels, widget_used = [], False
            for i, o in enumerate(outs):
                path = workflow_dir / o["output_file"]
                sub = [ui.h6(f"{o['output_file']} ({o['status']})")]
                if not path.exists():
                    sub.append(ui.p("not built"))
                else:
                    value_parts, used = _value_parts(
                        path, use_widget=(HAVE_ITABLES and not widget_used))
                    widget_used = widget_used or used
                    sub += value_parts
                panels.append(ui.nav_panel(
                    o["output_file"], ui.div(*sub), value=f"sb_out_{i}"))
            panels.append(ui.nav_panel(
                "Command", ui.div(*_command_parts(name, rule, outs)),
                value="sb_cmd"))
            panels.append(ui.nav_panel(
                "Settings", ui.div(*_settings_parts(rule, outs)),
                value="sb_set"))
            tab_ids = [f"sb_out_{i}" for i in range(len(outs))] + ["sb_cmd",
                                                                   "sb_set"]
            with reactive.isolate():
                remembered = tab_mem()
            selected = remembered if remembered in tab_ids else tab_ids[0]

            kinds, total_size, built = set(), 0, None
            for o in outs:
                p = workflow_dir / o["output_file"]
                if p.exists():
                    kinds.add(previews.classify(p))
                    try:
                        total_size += p.stat().st_size
                    except OSError:
                        pass
                if built is None:
                    built = _built_label(o.get("metadata") or {})
            facts = " · ".join(
                bit for bit in [", ".join(sorted(kinds)),
                                f"{_format_size(total_size)} total"
                                if outs else "",
                                built or ""] if bit)

            branch_label = ""
            picker = ui.span()
            if len(jobs) > 1:
                if effective is None:
                    branch_label = "All branches"
                else:
                    wc = (jobs[effective - 1] or {}).get("wildcards") or {}
                    label = "; ".join(f"{k}={v}" for k, v in wc.items()) \
                        or f"job {effective}"
                    branch_label = f"{label} ({effective}/{len(jobs)})"
                    if too_large:
                        all_size = sum(
                            (workflow_dir / o["output_file"]).stat().st_size
                            for o in rule.outputs
                            if (workflow_dir / o["output_file"]).exists())
                        branch_label += (
                            f" — all branches too large "
                            f"({_format_size(all_size)})")
                picker = ui.span(
                    ui.input_action_button(
                        "preview_branch_prev", None,
                        icon=icon_svg("chevron-left"),
                        title="Previous branch",
                        class_="btn-sm btn-outline-secondary"),
                    ui.input_numeric(
                        "preview_branch_num", "",
                        value=effective or 0, min=0, max=len(jobs),
                        width="4rem"),
                    ui.input_action_button(
                        "preview_branch_next", None,
                        icon=icon_svg("chevron-right"),
                        title="Next branch",
                        class_="btn-sm btn-outline-secondary"),
                    class_="d-inline-flex align-items-center gap-1 "
                           "tb-branch-picker")
            rerun = graph.rerun_command(name, cores=runner.cores)
            copy_chip = ui.tags.button(
                icon_svg("copy"), class_="btn btn-sm btn-outline-secondary "
                "tb-copy-chip", title="Copy the rerun command",
                **{"aria-label": "Copy the rerun command",
                   "onclick": "navigator.clipboard && "
                              "navigator.clipboard.writeText("
                              + json.dumps(rerun)
                              + ").catch(function() {})"})
            header = ui.card_header(ui.div(
                ui.div(
                    ui.tags.code(name),
                    (ui.span(" " + branch_label) if branch_label
                     else ui.span()),
                    ui.div(facts, class_="small text-body-secondary")),
                ui.div(picker, copy_chip,
                       class_="d-flex align-items-center gap-2"),
                class_="d-flex justify-content-between "
                       "align-items-start gap-2"))
            return ui.card(
                header,
                ui.navset_underline(*panels, id="preview_tabs",
                                    selected=selected),
                ui.div(class_="tb-preview-spinner",
                       **{"aria-hidden": "true"}),
                full_screen=True, class_="tb-preview-card")

        def _build_pane(mode, target, branch):
            """The expensive pane content (details facts or the value
            card), built by _refresh_value_build only when its key
            moves — a reasons-only poller redraw never rebuilds it."""
            if not target:
                return ui.p("Click a rule for its details; "
                            "double-click for its value.")
            rule = state()["rules"].get(target)
            if rule is None:
                return ui.p(f"Unknown rule {target}")
            if mode == "details":
                return ui.div(*_rule_facts(target, rule))
            return _value_card(target, rule, branch)

        def _preview_key(mode, target, branch, st, errs):
            """What the built pane (details facts / value card) depends
            on: pane + branch + the focused outputs' files and recorded
            metadata. Reasons and statuses are deliberately absent —
            they live in preview_note and must not rebuild the value."""
            if mode == "job" or not target:
                return (mode, str(target), branch)
            rule = st["rules"].get(target)
            if rule is None:
                return (mode, target, branch, "missing")
            if mode == "details":
                status, desc = board_events.idle_statuses(
                    st, errs).get(target, ("outdated", ""))
                info = rule.jobs_info or {}
                return ("details", target, status, desc,
                        str(errs.get(target, {}).get("detail", ""))[:200],
                        str(info.get("params")), str(info.get("inputs")),
                        str(info.get("outputs")),
                        str(info.get("wildcards")), str(info.get("log")),
                        bool(rule.pending),
                        tuple((o["output_file"],
                               tuple((k, str(v)) for k, v in sorted(
                                   (o.get("metadata") or {}).items())))
                              for o in rule.outputs))
            outs, _jobs, effective, too_large = _job_outputs(
                rule, branch, workflow_dir)
            sig = []
            for o in outs:
                p = workflow_dir / o["output_file"]
                try:
                    stt = p.stat()
                    sig.append((o["output_file"], stt.st_mtime_ns,
                                stt.st_size))
                except OSError:
                    sig.append((o["output_file"], None, None))
                md = o.get("metadata") or {}
                sig.append(tuple(str(md.get(k)) for k in
                                 ("starttime", "endtime", "params",
                                  "shellcmd", "code", "input")))
            return ("value", target, effective, target in errs, too_large,
                    tuple(sig))

        value_build = reactive.value(None)
        _vb_key = {"key": None}

        @reactive.effect
        def _refresh_value_build():
            # Re-check the key whenever the pane, the branch pick, the
            # board state or the workflow files move (a run finishing
            # updates state without another board_key move — subscribing
            # to state is what catches that; the key guard below is what
            # keeps a reasons-only redraw from rebuilding the value)
            mode, target = pane()
            branch = branch_sel()
            board_key()
            st, errs = state(), errors()
            key = _preview_key(mode, target, branch, st, errs)
            if key == _vb_key["key"]:
                return
            _vb_key["key"] = key
            with reactive.isolate():
                value_build.set(_build_pane(mode, target, branch))

        @render.ui
        def preview_note():
            """Why-outdated and the problem, above the card — its own
            output, so a poller redraw that only changes reasons
            re-renders this text and leaves the value untouched."""
            mode, target = pane()
            if mode == "job" or not target:
                return ui.span()
            st = state()
            rule = st["rules"].get(target)
            if rule is None:
                return ui.span()
            if mode == "details":
                parts = []
                _status, desc = board_events.idle_statuses(
                    st, errors()).get(target, ("outdated", ""))
                if desc:
                    parts.append(ui.p(desc))
                if target in errors():
                    parts += [ui.h6("Error", style="color:#C93312"),
                              ui.pre(errors()[target].get(
                                  "detail", "")[:1000])]
                parts += _why_parts(rule)
                return ui.div(*parts) if parts else ui.span()
            if target in errors():
                return ui.div(*_problem_parts(target, rule))
            why = _why_parts(rule)
            return ui.div(*why) if why else ui.span()

        @render.ui
        def preview_card():
            mode, target = pane()
            if mode == "job":
                pattern, position = target
                rule = state()["rules"].get(pattern)
                if rule is None:
                    return ui.p(f"Unknown rule {pattern}")
                return ui.div(*job_details(pattern, position, rule))
            built = value_build()
            if built is None:
                return ui.p("Click a rule for its details; "
                            "double-click for its value.")
            return built

        # ---- Timeline + replay (issue #9) -----------------------------------
        def _timeline_key():
            sig = []
            for p in (events_path, workflow_dir / ".snakemake" / "metadata"):
                try:
                    if p.is_file():
                        sig.append(p.stat().st_mtime_ns)
                    elif p.is_dir():
                        sig.append((p.stat().st_mtime_ns, len(list(p.iterdir()))))
                    else:
                        sig.append(0)
                except OSError:
                    sig.append(0)
            return tuple(sig)

        @reactive.poll(lambda: _timeline_key(), 2.0)
        def timeline_data():
            return board_timeline.build_timeline(workflow_dir, events_path)

        replay_at = reactive.value(None)   # epoch seconds, or None = live
        replay_playing = reactive.value(False)
        # slider value holder (non-reactive); None until the slider's
        # first (mount) event, which must not start a replay by itself
        _replay_offset = {"seconds": None}

        async def _apply_replay(when):
            tl = timeline_data()
            replayed = board_timeline.statuses_at(tl, when)
            merged = dict(board_events.idle_statuses(state(), errors()))
            for rule, status in replayed.items():
                if rule in merged:
                    merged[rule] = (status, merged[rule][1])
            await send_statuses(merged)

        @reactive.effect
        @reactive.event(lambda: input.replay_pos()
                        if "replay_pos" in input else None)
        async def _scrubbed():
            tl = timeline_data()
            if not tl["bars"]:
                return
            pos = float(input.replay_pos() or 0)
            if _replay_offset["seconds"] is None:
                _replay_offset["seconds"] = pos  # mount event: not a scrub
                return
            wall = tl["wall_end"] - tl["wall_start"]
            # the slider's max is int(wall) (step 1s), so "at the end"
            # means within the last step, not pos >= wall exactly
            if pos >= wall - 1.0:
                replay_at.set(None)
                replay_playing.set(False)
                ui.update_slider("replay_pos", value=int(wall) if wall >= 1 else 1)
                await redraw()
            else:
                when = tl["wall_start"] + pos
                replay_at.set(when)
                await _apply_replay(when)

        @reactive.effect
        @reactive.event(lambda: input.replay_play()
                        if "replay_play" in input else None)
        def _play_toggled():
            tl = timeline_data()
            if not tl["bars"]:
                return
            if replay_playing():
                replay_playing.set(False)
                return
            wall = tl["wall_end"] - tl["wall_start"]
            if (_replay_offset["seconds"] or 0) >= wall - 1.0:
                _replay_offset["seconds"] = 0.0
                ui.update_slider("replay_pos", value=0)
            replay_playing.set(True)

        @reactive.effect
        def _advance_replay():
            if not replay_playing():
                return
            reactive.invalidate_later(0.1)
            tl = timeline_data()
            if not tl["bars"]:
                replay_playing.set(False)
                return
            wall = tl["wall_end"] - tl["wall_start"]
            pos = (_replay_offset["seconds"] or 0.0) + wall / 600.0
            if pos >= wall:
                _replay_offset["seconds"] = wall
                replay_playing.set(False)
                replay_at.set(None)
                ui.update_slider("replay_pos", value=wall)
                return
            _replay_offset["seconds"] = pos
            when = tl["wall_start"] + pos
            replay_at.set(when)
            ui.update_slider("replay_pos", value=pos)

        @reactive.effect
        @reactive.event(lambda: replay_at())
        async def _replay_apply():
            when = replay_at()
            if when is not None and not replay_playing():
                await _apply_replay(when)

        @reactive.effect
        @reactive.event(lambda: input.replay_exit()
                        if "replay_exit" in input else None)
        async def _exit_replay():
            replay_at.set(None)
            replay_playing.set(False)
            _replay_offset["seconds"] = 0.0
            await redraw()

        @reactive.effect
        @reactive.event(lambda: input.timeline_bar()
                        if "timeline_bar" in input else None)
        def _bar_clicked():
            spec = input.timeline_bar() or ""
            rule, _, offset = spec.partition("|")
            if not rule:
                return
            pane.set(("details", rule))
            try:
                pos = float(offset)
            except ValueError:
                return
            _replay_offset["seconds"] = pos
            replay_at.set(timeline_data()["wall_start"] + pos)
            if "replay_pos" in input:
                ui.update_slider("replay_pos", value=pos)
            ui.update_navset("view_tabs", selected="board")

        @render.text
        def replay_clock():
            when = replay_at()
            if when is None:
                return ""
            tl = timeline_data()
            into = board_timeline.format_seconds(when - tl["wall_start"]) \
                if tl["bars"] else ""
            stamp = datetime.fromtimestamp(when).strftime("%H:%M:%S")
            return f"replay · {stamp} · {into} in"

        @render.ui
        def timeline():
            tl = timeline_data()
            bars = tl["bars"]
            if not bars:
                return ui.p("No completed run to show yet — run the "
                            "pipeline and its jobs appear here as bars.")
            wall = max(tl["wall_end"] - tl["wall_start"], 1e-6)
            shown = bars[:400]
            lanes = {}
            for bar in shown:
                lanes.setdefault(bar["lane"], []).append(bar)
            style = ui.tags.style(
                ".tb-timeline-lane{display:flex;align-items:center;gap:6px;margin:1px 0;}"
                ".tb-timeline-name{width:64px;font-size:11px;color:var(--bs-secondary-color);}"
                ".tb-timeline-track{position:relative;flex:1;height:16px;"
                "background:var(--bs-tertiary-bg);border-radius:3px;}"
                ".tb-timeline-bar{position:absolute;top:1px;height:14px;border-radius:3px;"
                "border:1px solid var(--bs-border-color);padding:0;overflow:hidden;"
                "font-size:10px;line-height:14px;text-align:left;}"
                ".tb-timeline-done{background:var(--tb-status-uptodate);}"
                ".tb-timeline-errored{background:var(--tb-status-errored);}"
                ".tb-timeline-running{background:var(--tb-status-running);}")
            rows = []
            for lane in sorted(lanes):
                track_bars = []
                for bar in lanes[lane]:
                    left = 100 * (bar["start"] - tl["wall_start"]) / wall
                    width = max(100 * (bar["end"] - bar["start"]) / wall, 0.4)
                    dur = board_timeline.format_seconds(bar["end"] - bar["start"])
                    offset = bar["start"] - tl["wall_start"]
                    payload = f"{bar['rule']}|{offset:.3f}"
                    track_bars.append(ui.tags.button(
                        bar["label"] if width > 9 else "",
                        class_=f"tb-timeline-bar tb-timeline-{bar['status']}",
                        style=f"left:{left:.2f}%;width:{width:.2f}%;",
                        title=f"{bar['rule']} · {bar['label']} · {dur} · {bar['status']}",
                        onclick=f"Shiny.setInputValue('timeline_bar', '{payload}', {{priority: 'event'}})"))
                rows.append(ui.div(
                    ui.span(f"Lane {lane + 1}", class_="tb-timeline-name"),
                    ui.div(*track_bars, class_="tb-timeline-track"),
                    class_="tb-timeline-lane"))
            summary = ui.p(
                f"{board_timeline.format_seconds(wall)} wall clock · "
                f"{board_timeline.format_seconds(tl['outside'])} outside jobs "
                f"(setup, scheduling, storing outputs) · {len(bars)} jobs"
                + (f" (first 400 shown)" if len(bars) > 400 else ""))
            max_pos = int(wall) if wall >= 1 else 1
            controls = ui.div(
                ui.input_action_button("replay_play", "Play / pause replay"),
                ui.input_action_button("replay_exit", "Exit replay"),
                ui.input_slider(
                    "replay_pos", "Replay",
                    min=0, max=max_pos, step=1,
                    value=min(_replay_offset["seconds"] or 0, max_pos)),
                style="display:flex;gap:12px;align-items:end;flex-wrap:wrap;")
            return ui.div(style, summary, *rows, controls)

    return App(app_ui, server)


# For `python -m shiny run snakeboard.app:app`. Lazy, so that
# importing this module (e.g. for create_app, with explicit arguments)
# does not build a board for the default workflow as a side effect.
_app = None


def __getattr__(name):
    global _app
    if name == "app":
        if _app is None:
            _app = create_app()
        return _app
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
