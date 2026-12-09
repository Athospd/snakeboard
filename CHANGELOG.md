# Changelog

## [0.1.0] - 2026-12-09

Initial scaffold, promoted from the 2026-11-22 spike
(`targetsboard-snakemake-spike`, findings in Athospd/targetsboard's
`docs/design/snakemake-comparison.md`). The spike answered its three
questions yes; this is the same board as a package:

- The Shiny for Python host (`targetsboard_snakemake/app.py`): the R
  board's widget markup and messages, Run / Stop / Refresh, a preview /
  problem pane, settled statuses sent at the end of a run.
- The poller (`graph.py`): rules, edges, levels, per-output status and
  reason from `--rulegraph` / `--summary`, folded by rule.
- The logger plugin (`snakemake_logger_plugin_targetsboard`), now shipped
  as a top-level package in the distribution instead of a `PYTHONPATH`
  folder, so `--logger targetsboard` works from an installed wheel.
- The front-end bundle vendored from Athospd/targetsboard at
  `06c4714` (after 0.5.1), pinned with hashes in
  `docs/FRONTEND_CONTRACT.md`; `tools/vendor_frontend.py` refreshes it.
- Unit tests for the event folding, the graph/summary parsing, and the
  plugin. The spike's Playwright checks are not ported yet.

Known limits are listed in the README (CLI-speed refreshes, coarse
reasons, errors lost on restart, checkpoints rebuilding the DAG).
