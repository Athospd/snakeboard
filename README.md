# targetsboard-snakemake

![Lifecycle: experimental](https://img.shields.io/badge/lifecycle-experimental-orange.svg)

A live board for a [Snakemake](https://snakemake.readthedocs.io/) workflow:
the Python counterpart of [targetsboard](https://github.com/Athospd/targetsboard),
for `{targets}` pipelines in R. One front end, one back end per tool — see
[ADR 0006 in the targetsboard repository](https://github.com/Athospd/targetsboard/blob/main/docs/adr/0006-shared-front-end-frozen-contract.md),
which freezes the contract between the widget and its hosts.

On the board you can see the workflow's rules as a graph (a rule is a node,
its wildcard jobs its branches), why each rule is outdated, watch a run
arrive job by job, preview an output file, see a failed job's error and
log, and Run / Stop the workflow. The statuses between runs come from
`snakemake --summary`; during a run, live events from the logger plugin
win — the same division the R board uses with targets' progress file.

**Early stage (0.1.0).** This package is the promotion of a throwaway spike
that proved the shape (targetsboard's `targetsboard.js` running unchanged
under Shiny for Python); the comparison and spike findings are in the
targetsboard repository's `docs/design/snakemake-comparison.md`.

## Installation

```
pip install .
```

Install it **non-editable** (a plain `pip install .`, or from PyPI once
published). Snakemake 9 discovers logger plugins by scanning installed
top-level packages named `snakemake_logger_plugin_<name>`; an editable
install is not discovered, so the board's `--logger targetsboard` would
not find the plugin. This is a Snakemake 9 quirk, not this package's doing.

Requires Python ≥ 3.11. Snakemake is pinned to the 9.x series
(`>=9.27.2,<10`): the logger-plugin interface is what the board is built on.

## Usage

In a folder with a `Snakefile`:

```
targetsboard-snakemake            # serves on port 8765, like tar_board()
targetsboard-snakemake --workflow path/to/workflow --port 8766
```

Then open <http://127.0.0.1:8765> in your browser. From a checkout,
`python -m shiny run targetsboard_snakemake.app:app` works too.

Try it on the example workflow (six rules, one of which fails on purpose):

```
targetsboard-snakemake --workflow examples/workflow
```

Change `factor=2` to `3` in `examples/workflow/Snakefile`'s `count` rule
and hit Refresh: `count` goes outdated ("params changed"), and so does
everything downstream of it.

## How it works

Three pieces, mirroring the spike:

- **Poller** (`targetsboard_snakemake/graph.py`): rules, edges, levels,
  per-output statuses and reasons, from `snakemake --rulegraph` and
  `--summary` — read without running the workflow.
- **Logger plugin** (`snakemake_logger_plugin_targetsboard`): ships with
  this distribution as a top-level package, so Snakemake finds it and
  `--logger targetsboard` turns it on. Each job event becomes one JSON
  line in `<workflow>/.targetsboard/events.jsonl`, which the board polls
  every 0.5 s. A file-writing handler must set `baseFilename`, and the
  board must not pass `-q` (Snakemake applies quietness before handlers
  see events).
- **Runner** (`targetsboard_snakemake/app.py`): wraps the `snakemake`
  process with `--keep-going`, `--forcerun`/`--until` support via the
  Run button, and Stop = kill the process tree, then `--unlock`. Runs are
  started with the logger plugin attached; no `-q`, ever.

The board is a Shiny for Python app speaking the frozen front-end
contract in [`docs/FRONTEND_CONTRACT.md`](docs/FRONTEND_CONTRACT.md),
including the vendored bundle's provenance. Refreshing the bundle is
`python tools/vendor_frontend.py ...` (see that page).

## Known limits (0.1.0)

Inherited from the spike, deliberately:

- **Speed.** `--rulegraph` and `--summary` are fresh Snakemake processes
  (~4 s a refresh on a 13-job workflow). The in-process `snakemake.api`
  (`DAGApi`) is the next step.
- **Coarse reasons.** `--summary` says "params changed", not "before: 2,
  now: 3" (the dry run says that; parsing it is future work).
- **Errors don't survive a restart.** Snakemake keeps no failure record;
  the board knows a rule errored only because it watched the run. Pages
  of history need a recorder — stage two of targetsboard designs one for
  R; this package will need its own.
- **No workspaces or debug runs.** Snakemake runs files and shell
  commands, so there is no "load the inputs into your session"; the
  closest repro is `--forcerun … --until …` for one job.
- **Checkpoints** change the DAG mid-run; the board rebuilds its graph
  only between runs today.

## Development

```
pip install .
python -m unittest discover -s tests -v
```

Tests are stdlib `unittest` (they also run under pytest). The graph/event
folding and the plugin are unit-tested against canned Snakemake output;
the browser checks from the spike (drawing, clicks, live run, error,
preview, changed param, Stop) are not yet ported — see `CHANGELOG.md`.

## License

MIT. The front-end bundle in `src/targetsboard_snakemake/www/` is vendored
from [Athospd/targetsboard](https://github.com/Athospd/targetsboard) under
its MIT license; see `docs/FRONTEND_CONTRACT.md` for the pin.
