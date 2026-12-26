# Changelog

## Unreleased

- Docs: the decision to share the front end under a frozen contract now
  lives here, as `docs/adr/0001-shared-front-end-frozen-contract.md`. It
  was drafted as targetsboard's ADR 0006 but never published there, so
  the README's link to it was broken.
- Demo driver: optional staging root (`SNAKEBOARD_DEMO_STAGE_ROOT`)
  so recordings can stage workflow copies outside `%TEMP%` — the
  `readme-clean.gif` on `media` was recorded that way, with no
  username in the path the board displays (#39).

## [0.1.3] - 2026-12-13

- Bug fix (urgent): a core-only install on Shiny 1.10 served unthemed
  pages — Shiny 1.10 needs `libsass` to compile custom themes, which
  only arrived via the preview extra's transitive deps. The core
  dependency is now `shiny[theme]>=1.9.0`, so themed boards work on a
  plain `pip install snakeboard`.

## [0.1.2] - 2026-12-11

- Docs: new article "Watching a run you didn't start" for watch mode
  (#6/#32), registered in the Basics section; its GIF is a new
  `watching` demo take (a watch-mode board joining an externally
  started run mid-flight). All demo GIFs re-recorded on the fixed
  UI (sidebar #29, value card #23) and republished to `media`;
  `running.qmd` no longer claims external runs are summary-only (#35).
- README: slitherFlow credited under a new Related projects section
  (its `live` mode inspired watch mode, #6/#32).
- Watch alignment with slitherFlow's `live` (#32): SSH watching now
  streams over one persistent shared connection (`tail -F` reader
  thread, ControlMaster where supported, per-command login on
  Windows, at most one interactive password/2FA prompt) instead of a
  fresh ssh per poll; the log parser gains the stronger
  controller-copy dedupe (either copy may come first; orphan lines
  are released as themselves), checkpoint blocks, group errors,
  Snakemake 8 finishes, the retry banner, real stopped-run markers
  (`Terminating processes on user request`), `Nothing to be done`
  endings, and SLURM run/submission lines emitted for future
  scheduler work (#7). Local watching is unchanged.
- Remote watch mode (#6): `snakeboard watch --log latest|<file>|<dir>|ssh://[user@]host[:port]/<path>`
  mirrors a run started elsewhere — another terminal, a cluster login
  node, a controller job — live and read-only, from its Snakemake log,
  with no logger plugin on that run. A confined parser
  (`src/snakeboard/logwatch.py`) turns the log stream into the same
  events the logger plugin writes (job stats seed the counts, retries
  count as retried-not-failed, controller `INFO:snakemake.logging:`
  duplicates are dropped); the follower reads appended bytes locally
  or over the user's own ssh (`tail -c +offset`), resumes after
  drops with backoff and no double-counting, and rolls over to the
  next run's log. Run all/Stop and node actions are disabled with an
  explanation; the watched run is recorded like a board-started one.
  Browser scenario K covers the local mirror; SSH resume is covered
  by unit tests against a scripted fake ssh.
- Bug fix: at narrow window widths the preview sidebar painted over
  the canvas (title over the widget buttons, Legend over pane text).
  bslib's default `--bslib-page-main-min-width: 576px` kept the canvas
  column from shrinking under a fixed-width sidebar; the sidebar is
  now `width="40%"` (as targetsboard's) with `open="always"`, the
  variable is set to `0px`, and sidebar/main may shrink (min-width: 0)
  — the canvas now sits beside the pane at every width (#29).
- Value pane parity with targetsboard (#23): the preview is now a
  full-screen-able card with a header (rule name, facts row — kind,
  total size, built time — branch picker for pattern rules with
  prev/next/number and an All-branches view gated by total size, and
  a copy-the-rerun-command chip) over a tabbed body: one tab per
  output, then Command (recorded shell/code + rerun command) and
  Settings (params, wildcards, inputs/outputs, log, built duration),
  with last-picked-tab memory across rules. Why-outdated and the
  problem (exception/log/console) render as their own output above
  the card, and the card rebuilds only when its outputs' files or
  recorded metadata move — a reasons-only poller redraw no longer
  rebuilds the value (no itables re-render/flicker; browser check J
  asserts the value DOM node survives a param edit). A CSS spinner
  shows over the card while it recalculates. Demo takes that show
  previews re-recorded (`media` @6c48412).
- Demo GIFs rebuilt targetsboard-style (#24): the capture driver now
  records a continuous CDP screencast with an event log (cursor track,
  clicks, camera, skip/speed cuts, code cards) and `demo/assemble.py`
  renders the finished cut — cursor and ripples under a cutting/
  zooming camera — before the same 960x540/128-colour palette GIF
  encode upstream uses. Every take is re-staged so it opens on its own
  subject (built/errored/mid-run off-camera) instead of the shared
  empty-board opening; the walkthrough mp4 carries captions rendered
  on the same engine. Artifacts updated on the `media` branch.
- Bug fix: the Problems tab rendered the reactable object's repr text
  (`Reactable(data=...)`) instead of a table — a reactable-py Props
  object returned from `render.ui` is stringified by Shiny. It now
  goes through shinywidgets (`output_widget` + `render_reactable`,
  added to the `preview` extra); the div-list fallback without the
  extra is unchanged. Browser scenario I now requires the rendered
  table when the preview extra is present (#25).
- Adopted the targetsboard Issue+PR workflow: PR template, review
  checklist (`.github/REVIEW.md`), CONTRIBUTING, and this Unreleased
  section that changes append to (#15).
- Demo recordings re-recorded in Nord dark, like targetsboard's
  takes (driver forces `SNAKEBOARD_THEME=Nord` + `?mode=dark`;
  GIFs/mp4 updated on the `media` branch).
- Documentation site (Great Docs): pkgdown-inspired structure with
  the ready articles translated (Basics/Debugging/Reference),
  task-grouped API reference, glossary, and changelog from GitHub
  releases; deployed to GitHub Pages on every push to `main` (#13).
- Layout parity with targetsboard (#19): top bar (brand, theme
  picker + dark toggle), "Control Panel" sidebar with a structured
  run summary, workflow bar, and a tab card — Board (graph with the
  preview as a fixed right sidebar), Problems (count badge, click
  through to details), Log (timeline + replay + console), Script
  (the Snakefile as on disk). Page is fillable; all Shiny/Bootstrap
  primitives, no widget-bundle change. Demo takes re-recorded.
- Board chrome details, translated from targetsboard's markup:
  icon-only Refresh in an `input-group-sm` address bar beside the
  workflow path; the theme cluster as upstream's `theme_ui` (native
  select + sun/moon action button flipping bslib's hidden
  dark-mode input, aligned by flex utilities); the canvas pane
  padding-free (`card_body(padding=0)` + `layout_sidebar(p-0)`);
  faicons icons on Run all/Stop/Refresh/mode. Problems tab renders
  as a reactable table when the preview extra is installed (div
  list otherwise). The looking-at-outputs demo take now showcases
  the rich preview-gallery workflow (table/plot/HTML/JSON/pickle).

## [0.1.1] - 2026-12-09

- Docs fix: the README's Installation section now says
  `pip install snakeboard` (snakeboard is published on PyPI as of
  0.1.0; the 0.1.0 long description still said to install from a
  checkout, and PyPI metadata is immutable per release).

## [0.1.0] - 2026-12-09

- Step 1 of `docs/PORTING_PLAN.md`: the safety net. The spike's browser
  checks are ported as assertions in `tests/browser_check.py` (draw,
  focus, live run and branch counts, errored + problem pane, CSV
  preview, param change, Stop then rerun), and
  `tests/test_integration_logger.py` runs a real tiny workflow with
  `--logger snakeboard` and asserts the events the board folds. CI
  runs both (new `browser` job; Playwright is the `test` extra).
- Found by the integration test on Linux CI: exceptions from spawned
  `run:` jobs never reach logger plugins on POSIX (Windows runs jobs
  in threads, so it saw them). The runner now captures Snakemake's
  console to `.snakeboard/console.log`, and the problem pane shows
  its tail under "Console".
- Step 2 of `docs/PORTING_PLAN.md`: the poller reads the rule graph
  and summary in-process through `snakeboard/dagapi.py` (the one
  confined wrapper around `snakemake.api`), replacing the CLI
  subprocesses (~3.5 s → ~0.15 s per refresh on the example workflow,
  measured). `--via-cli` keeps the old path as a fallback. Because
  Snakemake refuses to run inside Shiny's already-running event loop,
  fetches made from async code hop to a dedicated worker thread.
- Step 3 of `docs/PORTING_PLAN.md`: specific rerun reasons and
  per-output metadata. The wrapper extracts each rule's detailed
  reason strings from the built DAG ("before: 2 now: 3", "Input files
  updated by another job: …") into node descriptions and a
  "Why outdated" preview section; each output's recorded provenance
  (params/code as built, inputs, built-in duration, shell command)
  from `.snakemake/metadata/` is attached and shown in the preview.
  The `--via-cli` fallback keeps the coarse summary statuses.
- Step 4 of `docs/PORTING_PLAN.md`: control parity. The pane has two
  modes (click = details with inputs/outputs/params/wildcards/log
  and the rerun command; double-click = value/problem as before);
  the widget declares run/invalidate/unlock actions on nodes, the
  focused node's toolbar and groups, plus lineage selection in the
  menu and image download. Run rebuilds via `--forcerun` only —
  `--until` targets ignore provenance triggers in Snakemake 9.27 and
  the combination silently runs zero jobs (verified). Invalidate
  deletes the rule's outputs and metadata records. The problem pane
  shows the rerun command and shell command.
- Step 5 of `docs/PORTING_PLAN.md`: previews by file type, in the new
  `snakeboard/previews.py`. Tables parse with the `csv` module
  (quoted commas/quotes survive; cells render escaped, capped at
  100 rows × 20 cols with an honest note), JSON pretty-prints, text
  is capped with its true total always stated, images embed as data
  URIs under 2 MB, HTML renders in a `sandbox=""` iframe, and binary
  files say so. Browser scenario C asserts each type end to end.
- Step 6 of `docs/PORTING_PLAN.md`: recorder v1. Every watched run is
  appended to `.snakeboard/runs.jsonl` (outcome errored/stopped/
  crashed/succeeded, per-rule counts, error detail and log path), the
  sidebar lists recent runs, and on startup the last run's errors
  recolor the graph — a failed rule stays red with its log one
  double-click away across restarts. Browser scenario D proves it.
- Step 7 of `docs/PORTING_PLAN.md`: job-level view. Pattern rules
  unfold into their wildcard jobs using the widget's existing
  unfold machinery (no widget change, no re-vendoring): per-job data
  is extracted in the DAG wrapper, branch statuses come from the
  summary, live logger events (by wildcards), and recorded errors —
  ordered errored/running/outdated/uptodate, capped at 50 with a
  `more` count. Clicking a branch shows that job's pane. The
  contract doc records the unfold command and branch-click input.
- Step 8 of `docs/PORTING_PLAN.md`: scale and robustness. A file
  poller (Snakefile + metadata signature, 2 s) refreshes the board on
  external edits and mirrors console runs at summary granularity;
  checkpoint jobs finishing mid-run trigger an immediate redraw so
  discovered jobs appear live; `only_render_visible` turns on past
  100 rules; runs accept passthrough arguments via
  `--snakemake-arg`. The optional shareable HTML snapshot was
  deferred: with several vendored script files it is not cheap, and
  nothing has asked for it yet.
- Initial scaffold, promoted from the 2026-11-22 spike (findings in
  the R board's repository, `docs/design/snakemake-comparison.md`):
  the Shiny for Python host speaking the shared widget's contract,
  the poller, the logger plugin shipped as a top-level package so
  `--logger snakeboard` works from an installed wheel, and the
  front-end bundle vendored pinned at the R board's `06c4714`
  (hashes in `docs/FRONTEND_CONTRACT.md`).

Known limits are listed in the README (CLI-speed refreshes, coarse
reasons, errors lost on restart, checkpoints rebuilding the DAG).
