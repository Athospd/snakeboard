# snakeboard

![Lifecycle: experimental](https://img.shields.io/badge/lifecycle-experimental-orange.svg)

A live board for a [Snakemake](https://snakemake.readthedocs.io/) workflow.

On the board you can see the workflow's rules as a graph (a rule is a node,
its wildcard jobs its branches), why each rule is outdated, watch a run
arrive job by job, preview an output file, see a failed job's error and
log, and Run / Stop the workflow. The statuses between runs come from
`snakemake --summary`; during a run, live events from the logger plugin
win — the same division the R board uses with its progress file.

![A param change marking count and its downstream outdated, with the
reason in the details pane, then only count rebuilt](https://raw.githubusercontent.com/Athospd/snakeboard/media/demo/readme.gif)

snakeboard shares its front end with the R board it was built alongside:
one React Flow widget, two hosts, and a frozen contract between them
([`docs/FRONTEND_CONTRACT.md`](docs/FRONTEND_CONTRACT.md); the contract
decision is ADR 0006 in
[that repository](https://github.com/Athospd/targetsboard/blob/main/docs/adr/0006-shared-front-end-frozen-contract.md)).
This package was promoted from a throwaway spike that proved the shape
(the shared widget running unchanged under Shiny for Python).

**Early stage (0.1.0).**

## Installation

```
pip install snakeboard
```

From a checkout, install the folder instead (`pip install .`).

Install it **non-editable** (a plain `pip install snakeboard` or
`pip install .`). Snakemake 9 discovers logger plugins by scanning installed
top-level packages named `snakemake_logger_plugin_<name>`; an editable
install is not discovered, so the board's `--logger snakeboard` would
not find the plugin. This is a Snakemake 9 quirk, not this package's doing.

Requires Python ≥ 3.11. Snakemake is pinned to the 9.x series
(`>=9.27.2,<10`): the logger-plugin interface is what the board is built on.

## Usage

In a folder with a `Snakefile`:

```
snakeboard            # serves on port 8765
snakeboard --workflow path/to/workflow --port 8766
```

Then open <http://127.0.0.1:8765> in your browser. From a checkout,
`python -m shiny run snakeboard.app:app` works too.

Try it on the example workflow (six rules, one of which fails on purpose):

```
snakeboard --workflow examples/workflow
```

Change `factor=2` to `3` in `examples/workflow/Snakefile`'s `count` rule:
the board notices on its own (it watches the Snakefile) — `count` goes
outdated with the specific reason ("Params have changed…: before: 2
now: 3"), and so does everything downstream of it.

## Running your pipeline

**Run all** and **Stop** live in the sidebar; Stop kills the whole job
tree and unlocks, so the next run starts cleanly. Runs started from
anywhere else (a console `tar_make()` equivalent — a plain `snakemake`
invocation) are mirrored at summary granularity as their outputs land.
For one rule, focus it and use its toolbar/menu **Run** (or select
several and use the group toolbar): that rebuilds the rule and its
downstream via `--forcerun`. Extra arguments for every board-started
run (a conda deployment, an executor plugin) pass through with
repeated `--snakemake-arg`; runs are started with `--keep-going` and
the board's logger plugin, never `-q` (which would silence the plugin
and with it the live view). There is deliberately no `--until` in the
run command: in Snakemake 9.27, provenance triggers are ignored for
`--until` targets, so `--forcerun … --until …` silently runs zero jobs.

## Why a rule reruns

Click a rule: its details pane says why — the specific sentences
Snakemake computes ("Missing output files: …", "Input files updated by
another job: …", "Params have changed since last execution: … before:
2 now: 3", "Code has changed…"), not just the summary's coarse status.
Each output's recorded provenance (params and code *as built*, inputs,
duration, shell command) sits next to it in the preview, so "before"
and "after" are both on screen. Editing the Snakefile beside the open
board updates all of this by itself.

## Looking at outputs

Double-click a rule for its values: CSV/TSV as tables (properly
parsed — quoted commas survive — with a dims/dtypes line and honest
caps), JSON as a collapsible tree, text and logs capped with honest
totals, images embedded, HTML/Quarto/interactive plot exports in a
tall, resizable frame whose scripts run sandboxed (they cannot reach
the board page — self-contained Plotly/Bokeh exports just work), and
pickle/numpy/parquet outputs summarized structurally. With the
optional preview extra (`pip install "snakeboard[preview]"`), tables
and data frames render interactively (sort, filter, page) as
[itables](https://mwouts.github.io/itables/) DataTables — the widget
library [shinywidgets](https://shinywidgets.org/) brings to Shiny,
here integrated as offline static HTML in the sandboxed preview
frame; without it, the same tables get a lighter built-in
sort/filter/page. A pattern
rule unfolds into its jobs with the **Branches** button over the
focused rule (Escape folds): click a job for its own inputs, outputs,
params, wildcards, log, and status — live while a run is going.

## When a job fails

The rule turns errored and its problem pane shows the exception, the
job's log file(s), a copyable one-rule rerun command (plus the shell
command for shell jobs), and the tail of the captured console — on
POSIX, spawned jobs print exceptions to their stderr, which no logger
plugin sees, so the board captures the console for exactly this.
Failures are remembered: restart the board and the rule is still red
with its log one double-click away, and the sidebar's **Runs** list
shows recent outcomes (errored / stopped / crashed / succeeded).

Under the graph, the **Timeline** card shows the last run as bars —
one per job, lanes for parallelism, with the wall-clock time spent
outside jobs (setup, scheduling, storing outputs) summarized.
Click a bar for its rule. The Replay slider under the bars scrubs
the graph back through the run (Play runs it forward again at
~60×): statuses rewind to what they were at that moment, and
scrubbing to the end returns to the live board. Timings come from
the board's event log for watched runs, else from Snakemake's own
per-output metadata — so a console or cluster run's timeline and
replay work too, and `snakeboard state` reports the same bars.

## Watching a run you didn't start

Runs started somewhere else — another terminal, a cluster login node,
a controller job — can be mirrored live, read-only, from their
Snakemake log. The watched run does not need snakeboard's logger
plugin, and the board never starts or stops anything in this mode
(Run all/Stop and the node actions are disabled):

```sh
# the newest .snakemake/log/*.snakemake.log in this project
snakeboard watch --log latest

# a specific log file (e.g. a controller job's captured console)
snakeboard watch --project path/to/pipeline --log /path/to/console.log

# over ssh: a log file, or a pipeline folder (its newest log)
snakeboard watch --project path/to/pipeline --log ssh://cluster/~/my-pipeline
snakeboard watch --project path/to/pipeline --log ssh://user@cluster:2222/path/to/run.log
```

`--project` is your local copy of the pipeline (its Snakefile gives
the graph, rule code and details); it defaults to the current folder.
SSH uses your own `ssh` — keys, agent and `~/.ssh/config` included —
over one shared connection (the first command may prompt for a
password or two-factor code in the board's terminal, once), so the
log streams continuously rather than being re-polled. On Windows,
whose ssh cannot share connections, each reconnect logs in afresh,
so set up a key or agent first there. Joining mid-run works (the log
so far is read first, then followed), and a dropped SSH connection
shows as “connection lost — reconnecting…” in the sidebar and
resumes from where it left off, without double-counting jobs.
Controller-job console logs, whose every message is repeated with an
`INFO:snakemake.logging:` prefix in either order, are de-duplicated.
The watched run is recorded in the sidebar's Runs list marked as a
watch, like a board-started run.

## Examples

- `examples/workflow` — six rules, one failing on purpose: the tour.
- `examples/checkpoint-workflow` — a checkpoint decides the job set
  mid-run; watch `work` appear in the graph when it finishes.
- `examples/wildcards-workflow` — 4 samples × 3 conditions; unfold
  `process` into its 12 jobs.

Ported from the R board's example set (`inst/examples/pipelines/` in
targetsboard), one stage per board feature — each runs under
`snakeboard --workflow examples/<name>`, and each is executed by
`tests/test_examples_port.py`:

- Shapes: `test-basic` (minimal chain); `test-chain` (10 levels);
  `test-islands` (disconnected components); `test-dense-layers`
  (fully connected L1→L2→L3); `test-branch-progress` (branch counts
  live); `test-failing-run` (a job errors mid-run); `test-problems`
  (Python exception + shell failure side by side); `test-warning`
  (succeeds with warnings in the log); `test-slow` (Stop mid-run);
  `test-run-modes` (Run all vs Run this rule); `test-scale-static`
  (60 rules in 6 dense layers); `test-scale-dynamic` (a checkpoint
  decides the job count mid-run); `massive-pipeline` (300 jobs, one
  pattern rule); `long-run` (one 120 s job); `randomly-breaking`
  (one sample's branch breaks).
- Showcases: `preview-gallery` (CSV/TSV/JSON/text/big text/image/
  HTML/binary/log — every preview kind); `airquality` (clean → stats
  → chart → report); `bootstrap` (20 resamples over a wildcard grid);
  `database` (CSV → SQLite → the top-5 query); `quarto-outputs`
  (Quarto if present, Python fallback otherwise);
  `train-test-report` (split → least squares → RMSE → HTML report);
  `judicial` (court decisions → chunks → SQLite → HTML index).
- Integrations (optional dependencies, tests skip when absent):
  `and-scikit-learn`, `torch`, `stan`, `stan-demo` (eight schools,
  centred vs non-centred, via CmdStan).

Recorded takes of the board on these workflows live in
[`demo/`](https://github.com/Athospd/snakeboard/blob/main/demo/README.md) (GIFs on the `media` branch), including the
[walkthrough video](https://github.com/Athospd/snakeboard/blob/media/demo/walkthrough.mp4).

## From scripts to a pipeline: snakemakefy

[`skills/snakemakefy/`](https://github.com/Athospd/snakeboard/blob/main/skills/snakemakefy/README.md) is a Claude Code
skill — the analogue of `{targets}`' `targetfy` — that turns an existing
`.py`/notebook script sequence into an equivalent Snakemake pipeline
(`Snakefile` + `scripts/`), leaving the originals untouched. Equivalence
is checked, not asserted: it runs the scripts and the generated pipeline
in throwaway copies, compares their files, and perturbs each input to
verify the pipeline tracks it. Then it opens the pipeline here, on the
board.

## With Claude Code: the /snakeboard skill

[`skills/snakeboard/`](https://github.com/Athospd/snakeboard/blob/main/skills/snakeboard/README.md) teaches Claude Code
to work next to the board, the way targetsboard's plugin does for the R
board. Type `/snakeboard` (or just mention the board, or ask in a
`Snakefile` folder why a rule failed or will rerun): the agent reads
what the board shows with `snakeboard state` — statuses, the specific
rerun reasons, problems with their reproduce commands, the open board —
explains failures from that and the captured console, says what will
rerun before running anything (never `-q`, never `--forcerun` with
`--until`), opens or finds the board instead of starting a second one,
and drives it in Chrome through the
[Chrome DevTools MCP](https://github.com/ChromeDevTools/chrome-devtools-mcp)
tools when available.

```sh
claude plugin install snakeboard --marketplace Athospd/snakeboard
```

## Themes

The sidebar's **Theme** picker recolours the whole board — page and
graph — with its light/dark counterpart switch beside it. Choices:
the default **Snakeboard** look, its own **Flow** palette, editor
palettes (Catppuccin, Tokyo Night, Nord, Gruvbox, Solarized, GitHub,
and the dark-only Glow Night and 2077), and a Bootswatch subset
(Cosmo, Darkly, Minty, Pulse, Vapor). Your pick and mode are
remembered in the browser. To force a starting theme (e.g. in a
shared launch script), use `snakeboard --theme Nord` or
`$SNAKEBOARD_THEME`; dark-only themes start dark with the switch
hidden.

## Large workflows

Refreshing is in-process: rule graph and summary together cost ~0.1 s
on a small workflow after a one-off ~1 s import (the sidebar shows the
measured times per refresh), versus ~3 s spawning CLI processes.
Past 100 rules the widget renders only what's in view. Unfolding caps
at 50 branches with a "+N more" count. DAG building itself still
costs what Snakemake costs — on a worker thread, so the board stays
responsive meanwhile.

## How it works

Three pieces, mirroring the spike:

- **Poller** (`snakeboard/graph.py`, reading through
  `snakeboard/dagapi.py`): rules, edges, levels, per-output statuses
  and reasons, from the in-process `snakemake.api` — read without
  running the workflow. Reasons are the specific ones ("Params have
  changed…: before: 2 now: 3", "Input files updated by another job:
  …"), and each output's recorded metadata (params and code as built,
  inputs, duration, shell command) is attached for the preview pane.
  The CLI (`--rulegraph`/`--summary` subprocesses) remains as a
  fallback behind `--via-cli`, with only the coarse summary statuses.
  The board watches the Snakefile and the metadata directory, so
  edits beside the open board (and outputs built by a console run)
  refresh it automatically, and a checkpoint finishing mid-run
  rebuilds the graph at once — jobs it discovers appear live.
- **Logger plugin** (`snakemake_logger_plugin_snakeboard`): ships with
  this distribution as a top-level package, so Snakemake finds it and
  `--logger snakeboard` turns it on. Each job event becomes one JSON
  line in `<workflow>/.snakeboard/events.jsonl`, which the board polls
  every 0.5 s. A file-writing handler must set `baseFilename`, and the
  board must not pass `-q` (Snakemake applies quietness before handlers
  see events).
- **Runner** (`snakeboard/app.py`): wraps the `snakemake` process with
  `--keep-going`, and Stop = kill the process tree, then `--unlock`.
  The widget's node toolbar and right-click menu offer Run (this rule
  and its downstream, via `--forcerun`), Invalidate (deletes the
  rule's outputs and their metadata), and Unlock; clicking a rule
  shows its details pane (inputs, outputs, params, wildcards, log,
  and the rerun command), double-clicking its value or problem. A
  pattern rule's toolbar also unfolds it into its jobs (Branches
  button; Escape folds again) — click a job for its own inputs,
  outputs, params, log, and status, live during a run.
  Runs are started with the logger plugin attached; no `-q`, ever. Its
  console output is captured to `<workflow>/.snakeboard/console.log`
  (shown as the problem pane's tail): on POSIX, spawned `run:` jobs
  print their exceptions to the child's stderr, which no logger plugin
  sees — the capture is how that text reaches the board anyway. Extra
  arguments for every board-started run pass through with repeated
  `--snakemake-arg` (e.g. `--use-conda`, an executor plugin's flags).
- **Recorder** (`snakeboard/recorder.py`): every run the board watches
  is appended to `<workflow>/.snakeboard/runs.jsonl` — outcome
  (errored / stopped / crashed / succeeded), per-rule counts, error
  detail and log path. On startup the last run's errors recolor the
  graph, and the sidebar lists recent runs. Snakemake itself keeps no
  failure record, so this is the board's only memory of a failure.

The board is a Shiny for Python app speaking the frozen front-end
contract in [`docs/FRONTEND_CONTRACT.md`](docs/FRONTEND_CONTRACT.md),
including the vendored bundle's provenance. Refreshing the bundle is
`python tools/vendor_frontend.py ...` (see that page).

## Known limits (0.1.0)

Inherited from the spike, deliberately:

- **First refresh.** Importing Snakemake in-process costs ~1 s once;
  after that a refresh on a small workflow is ~0.1 s (measured against
  ~3 s for the CLI path). A DAG that takes minutes to build still
  takes minutes — now on a worker thread, not a subprocess.
- **Detailed reasons need the in-process path.** They are read from
  the built DAG's per-job reason objects; `--via-cli` falls back to
  the summary's coarse statuses ("params changed").
- **History is write-only for now.** Runs are recorded and the latest
  run's errors recolor the board after a restart, but past runs cannot
  be browsed yet — the sidebar shows their outcomes only.
- **No workspaces or debug runs.** Snakemake runs files and shell
  commands, so there is no "load the inputs into your session"; the
  closest repro is the copyable `--forcerun <rule>` command shown in
  the problem pane.
- **Checkpoints** change the DAG mid-run; the board rebuilds its graph
  only between runs today.

## Development

```
pip install .
python -m unittest discover -s tests -v
```

Tests are stdlib `unittest` (they also run under pytest). The graph/event
folding and the plugin are unit-tested against canned Snakemake output,
`tests/test_integration_logger.py` runs a real tiny workflow through the
installed plugin, and `tests/browser_check.py` drives the board in
Chromium (drawing, clicks, live run, error, preview, changed param,
Stop) — for that one: `pip install ".[test]"`, `python -m playwright
install chromium`, then `python tests/browser_check.py`. CI runs all of it.
What remains for a full port, step by step, is in
[`docs/PORTING_PLAN.md`](docs/PORTING_PLAN.md).

## Related projects

- [slitherFlow](https://github.com/mikemartinez99/slitherFlow) — draws
  a Snakemake pipeline as a subway-style map from a YAML spec. Its
  `live` mode, which follows a run on the map from its Snakemake log
  (locally or over SSH), inspired snakeboard's
  [watch mode](#watching-a-run-you-didnt-start) — log parsing,
  controller-log de-duplication and the shared-SSH streaming design
  all follow its approach (see
  [mikemartinez99/slitherFlow#17](https://github.com/mikemartinez99/slitherFlow/pull/17)).
- [targetsboard](https://github.com/Athospd/targetsboard) — the R
  board this project ports, sharing its frozen React Flow front end.

## License

MIT. The front-end bundle in `src/snakeboard/www/` is vendored from the
R board this project shares its front end with, under that project's MIT
license; see `docs/FRONTEND_CONTRACT.md` for the pin.
