"""snakeboard: the shared front end, unchanged, on a Snakemake workflow,
served by Shiny for Python.

    snakeboard --workflow path/to/workflow --port 8765

or, from a checkout, ``python -m shiny run snakeboard.app:app``.

The widget bundle (vendored in `www/` as `snakeboard.js`) is the one the
R board ships. Its markup is what R's `reactR::createReactShinyInput()`
writes, and it talks to this server through the same messages the R
board uses; see `docs/FRONTEND_CONTRACT.md`.
"""
import json
import os
import subprocess
from pathlib import Path

from htmltools import HTMLDependency
from shiny import App, reactive, render, ui

from . import events as board_events
from . import graph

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


def default_events_path(workflow_dir: Path) -> Path:
    env = os.environ.get("SNAKEBOARD_EVENTS")
    if env:
        return Path(env)
    return workflow_dir / ".snakeboard" / "events.jsonl"


# ---- The board's contract: nodes, edges and statuses, as the widget expects them ----------
def configuration(state, statuses):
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
    return {"id": "flow", "nodes": nodes, "edges": edges, "height": "100%", "width": "100%",
            "background_color": "#f0e5d7", "background_marks_color": "#2f223d",
            "options": {"color_mode": "light", "minimap": True, "controls": True,
                        "background": "dots", "edge_type": "default",
                        "only_render_visible": False, "node_actions": [],
                        "toolbar_actions": [], "node_group_actions": [],
                        "toolbar_group_actions": [], "download_image": False}}


def widget(config):
    """The markup reactR::createReactShinyInput() writes for the widget."""
    return ui.div(
        ui.HTML(
            '<div style="height: 100%" id="flow" class="targetsboard"></div>'
            '<script id="flow_value" type="application/json">0</script>'
            f'<script id="flow_configuration" type="application/json">{json.dumps(config)}</script>'
        ),
        *DEPENDENCIES,
        style="height: 560px; border: 1px solid #ddd;",
    )


# ---- Running -------------------------------------------------------------------------------
class Runner:
    """One Snakemake run at a time, in its own process, with the board's
    logger plugin attached. Stop kills the job tree and unlocks, so the
    next run starts cleanly."""

    def __init__(self, workflow_dir, events_path, cores=2):
        self.workflow_dir = Path(workflow_dir)
        self.events_path = Path(events_path)
        self.console_path = self.events_path.parent / "console.log"
        self.cores = cores
        self.process = None
        self._console_file = None

    @property
    def busy(self):
        return self.process is not None and self.process.poll() is None

    def start(self, forcerun=None):
        if self.busy:
            return
        self.events_path.parent.mkdir(parents=True, exist_ok=True)
        self.events_path.unlink(missing_ok=True)
        env = dict(os.environ, SNAKEBOARD_EVENTS=str(self.events_path))
        args = [*graph.snakemake_cmd(), "--cores", str(self.cores),
                "--keep-going", "--logger", "snakeboard"]
        if forcerun:
            args += ["--forcerun", forcerun]
        # No -q: Snakemake applies quietness before logger handlers see
        # events, so -q would silence the plugin too.
        # The console is captured, not discarded: on POSIX, spawned
        # `run:` jobs print their exceptions to the child's stderr,
        # which no logger plugin ever sees (events.console_tail).
        if self._console_file is not None:
            self._console_file.close()
        self._console_file = open(self.console_path, "wb")
        self.process = subprocess.Popen(args, cwd=str(self.workflow_dir), env=env,
                                        stdout=self._console_file,
                                        stderr=subprocess.STDOUT)

    def stop(self):
        if not self.busy:
            return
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


def _metadata_lines(output_row):
    """What Snakemake recorded for this output, as pane elements."""
    md = output_row.get("metadata")
    if not md:
        return []
    lines = []
    if md.get("starttime") is not None and md.get("endtime") is not None:
        lines.append(ui.p(f"built in {md['endtime'] - md['starttime']:.1f} s"))
    if md.get("params"):
        lines.append(ui.p("params: " + json.dumps(md["params"], default=str)))
    if md.get("input"):
        lines.append(ui.p("inputs: " + ", ".join(str(i) for i in md["input"])))
    if md.get("shellcmd"):
        lines += [ui.h6("Shell command"), ui.pre(str(md["shellcmd"])[:1000])]
    elif md.get("code"):
        lines += [ui.h6("Code"), ui.pre(str(md["code"]).strip()[:1000])]
    return lines


def _read_lines(paths, workflow_dir):
    out = []
    for p in paths:
        try:
            out.append(Path(workflow_dir, p).read_text(encoding="utf-8", errors="replace"))
        except OSError:
            pass
    return "".join(out)


# ---- The app --------------------------------------------------------------------------------
def create_app(workflow_dir=None, events_path=None, cores=2, via_api=True):
    workflow_dir = Path(workflow_dir) if workflow_dir is not None else default_workflow()
    events_path = (Path(events_path) if events_path is not None
                   else default_events_path(workflow_dir))
    runner = Runner(workflow_dir, events_path, cores=cores)
    initial = graph.board_state(workflow_dir, use_api=via_api)

    app_ui = ui.page_sidebar(
        ui.sidebar(
            ui.h5("snakeboard"),
            ui.input_action_button("run_all", "Run all"),
            ui.input_action_button("stop", "Stop"),
            ui.input_action_button("refresh", "Refresh"),
            ui.hr(),
            ui.output_code("info"),
            width=260,
        ),
        ui.layout_columns(
            widget(configuration(initial, board_events.idle_statuses(initial, {}))),
            ui.card(ui.card_header("Value / problem"), ui.output_ui("preview")),
            col_widths=(8, 4),
        ),
        title="snakeboard",
    )

    def server(input, output, session):
        state = reactive.value(initial)
        errors = reactive.value({})
        was_busy = reactive.value(False)

        @reactive.poll(lambda: (events_path.stat().st_mtime if events_path.exists() else 0,
                                runner.busy), 0.5)
        def ticks():
            return board_events.read_events(events_path), runner.busy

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
                             s, board_events.idle_statuses(s, errors()))})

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
                await send_statuses(
                    statuses,
                    branches={k: v for k, v in per_rule.items() if v["total"] > 1})
            elif was_busy():  # the run just ended: re-read --summary, keep its errors
                errors.set(errs)
                await redraw()
                # The widget keeps live statuses over a redraw: settle every
                # node explicitly, as the R board does when a run ends (jobs
                # a Stop cancelled show as outdated again).
                await send_statuses(board_events.idle_statuses(state(), errs), branches={})
            was_busy.set(busy)

        @reactive.effect
        @reactive.event(input.run_all)
        def _run():
            runner.start()

        @reactive.effect
        @reactive.event(input.stop)
        def _stop():
            runner.stop()

        @reactive.effect
        @reactive.event(input.refresh)
        async def _refresh():
            await redraw()

        @render.code
        def info():
            s = state()
            _, busy = ticks()
            return "\n".join([
                f"workflow:  {workflow_dir}",
                f"run going: {busy}",
                f"rulegraph: {s['timings']['rulegraph']:.1f} s",
                f"summary:   {s['timings']['summary']:.1f} s",
                f"focused:   {input.flow_focused_node() if 'flow_focused_node' in input else None}",
            ])

        @render.ui
        def preview():
            name = input.flow_double_clicked_node() if "flow_double_clicked_node" in input else None
            if not name:
                return ui.p("Double-click a rule.")
            if name in errors():
                e = errors()[name]
                log = _read_lines(e["job"].get("log", []), workflow_dir)
                parts = [ui.h6("Error", style="color:#C93312"),
                         ui.pre(e.get("detail", e["job"].get("msg", ""))),
                         ui.h6("Log"), ui.pre(log or "(no log)")]
                tail = board_events.console_tail(runner.console_path)
                if tail:
                    parts += [ui.h6("Console"), ui.pre(tail)]
                return ui.div(*parts)
            rule = state()["rules"].get(name)
            if rule is None:
                return ui.p(f"Unknown rule {name}")
            parts = []
            if rule.details:
                parts += [ui.h6("Why outdated"),
                          ui.tags.ul(*[ui.tags.li(d) for d in rule.details])]
            for o in rule.outputs:
                path = workflow_dir / o["output_file"]
                parts.append(ui.h6(f"{o['output_file']}  ({o['status']})"))
                parts += _metadata_lines(o)
                if not path.exists():
                    parts.append(ui.p("not built"))
                elif path.suffix == ".csv":
                    rows = [r.split(",") for r in
                            path.read_text(encoding="utf-8", errors="replace").splitlines()]
                    parts.append(ui.HTML(
                        "<table class='table table-sm'>" + "".join(
                            "<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>"
                            for r in rows) + "</table>"))
                else:
                    parts.append(ui.pre(
                        path.read_text(encoding="utf-8", errors="replace")[:2000]))
            return ui.div(*parts)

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
