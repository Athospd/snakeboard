# Porting plan: from the 0.1.0 scaffold to a full snakeboard

What "100%" means here, and the order to get there, one step at a time.
Each step is independently shippable and leaves the board working.

## Scope: parity with the R board's stage one — not its vision

"Full port" = feature parity with the R board **as it exists today**:
a local, single-author board beside the editor that shows the graph,
why each step is outdated, what a run is doing (live, from anywhere),
each step's value/output, what went wrong and how to reproduce it, and
controls to run/stop selected steps. That is stage one of the R project
(its ADR 0001).

Explicitly **not** in this port (the R board has not built these either;
they are its stage-two design, a separate decision):

- a scheduler / always-on board server, schedules and events
- a cross-project run history, runs × rules grid, alerts
- authentication, teams, remote workers, shared stores

Those stay in the "Later, with a decision" section at the end. If they
are ever wanted, they are wanted in both boards or neither, and the
decision belongs in an ADR in the R board's repository (ADR 0001/0003
own that staging).

## What does not translate, by nature

These R-board features have no Snakemake counterpart, because Snakemake
runs files and shell commands, not objects in a session. The snakeboard
analog (or the explicit non-goal) is recorded here so nobody re-litigates
them step by step:

| R board | snakeboard |
|---|---|
| Workspace: load a target's inputs, globals and seed into your session and rerun its command interactively | **No analog.** Closest repro: copy the exact one-job command (`--forcerun … --until …`). Step 4 ships the copyable command. |
| Debug run: stop inside one target in your console | **No analog.** Same copyable command, with the job's shell command from its metadata. |
| Stop at warnings; warnings as problems | **No analog.** Jobs have exit codes, not warnings. A job either finished or errored. |
| Previews of arbitrary R objects (models, plots) via renderer methods | Previews **by file type** instead (step 5). |
| `tar_board(script=, store=)` switching between projects | One workflow per launch today. Multi-project is stage-two territory (Later). |

## Current state (0.1.0, commit `c451d72`)

Done, from the spike: rule graph with levels/edges from `--rulegraph`;
per-rule status and coarse reason from `--summary`, folded like patterns;
live statuses and branch counts from the logger plugin's events;
Run all / Stop (kill tree + `--unlock`) / Refresh; a basic preview
(naive CSV split, text truncated) and problem pane (exception + log);
the widget vendored byte-exact with provenance; 11 unit tests; CI green.

Known limits carried over deliberately (README): CLI-speed refreshes
(~4 s), coarse reasons, errors lost on restart, no job-level view,
checkpoints not handled mid-run.

## The steps

### Step 0 — in the R board's repository, before switching here

One item: record the decision on the shared front end and its frozen
contract. It was drafted there as ADR 0006, and now lives here as
[ADR 0001](adr/0001-shared-front-end-frozen-contract.md). Optionally
comment issue #108 there linking this repository.

*Done when:* the decision is committed (this repository's ADR 0001). **This is
the moment to move the working folder to this repository** (see
"Repository boundary" below). Everything after this step happens here.

### Step 1 — Safety net: browser and integration tests

The spike's Playwright checks were never ported; every later step
touches the live-run path they cover.

- Port them (draw, click/focus, live run with branch counts, error +
  log pane, CSV preview, param change → outdated, Stop → settled →
  rerun clean) as automated tests against the example workflow.
- One integration test that runs a real tiny workflow with
  `--logger snakeboard` (no board) and asserts the events file.

*Done when:* the checks run headless in CI (or documented why not) and
fail loudly on a broken event shape.

*Status: done — `tests/browser_check.py` (both spike scenarios as
assertions, self-managed servers on temp workflow copies) and
`tests/test_integration_logger.py`; CI runs both. The integration
test earned its keep immediately: on Linux, spawned `run:` jobs fail
without any logger seeing the exception (POSIX spawns subprocesses;
Windows runs threads in-process), so the runner now captures the
console to `.snakeboard/console.log` for the problem pane.*

### Step 2 — In-process DAG API instead of spawning the CLI

`--rulegraph` + `--summary` cost 1.5–3 s each per refresh, and minutes
on large workflows. The poller should call `snakemake.api.DAGApi`.

- One small wrapper module owns every internal-API touch (the ADR 0002
  lesson: Snakemake's internals change between versions; confine and
  test that layer, with recorded fixtures per Snakemake minor version).
- Keep the CLI path behind a flag during the transition; measure both.

*Done when:* a refresh on the example workflow is well under 1 s, and
the wrapper's tests pass against recorded API results.

*Status: done — `snakeboard/dagapi.py` is the confined wrapper (the
CLI remains behind `--via-cli`); measured on the example workflow:
CLI rulegraph 1.44 s + summary 1.42 s per refresh vs in-process
rule graph ~0.01–0.02 s + summary ~0.006 s capture (first call in a
fresh process ~1.0 s total, almost all of it Snakemake's import;
~0.03 s thereafter). Recorded fixtures in `tests/fixtures/` pin the
9.27.2 output formats. One wrinkle the browser check caught:
Snakemake will not run inside Shiny's event loop
(`NestedCoroutineError`), so fetches from async code hop to a
dedicated worker thread inside the wrapper.*

### Step 3 — Specific reasons and per-output metadata

`--summary` says "params changed"; the dry run says "before: 2 now: 3"
and "input files updated by another job: …". The board's descriptions
should say that.

- Parse the dry run's reasons into node descriptions.
- Read `.snakemake/metadata/` per output (params, code hash, shell
  command, durations, log paths) into the rule data the panes show.

*Done when:* editing a param shows *which* param changed, from what to
what, on the affected rule — the spike's check #5, in words.

*Status: done — reasons are extracted in-process from the built
DAG's per-job Reason objects (`dagapi._extract_reasons`, sorted and
deduped per rule; any failure degrades to the coarse summary
statuses), shown capped in node descriptions and in full under
"Why outdated" in the preview. One JSON provenance record per
output is read from `.snakemake/metadata/` (`graph.metadata_for`)
and shown per output (duration, params as built, inputs, shell
command/code). The browser check asserts "before: 2 now: 3" and the
metadata params end to end. The `--via-cli` fallback has summary
statuses only.*

### Step 4 — Control parity: focus, node actions, reproduce

The widget already emits focus/selection and can declare node actions;
the host declares none today (`node_actions: []`), and `Runner.start`
accepts `forcerun` that no UI passes.

- A details pane for the focused rule: inputs, outputs, params,
  wildcards, log, status/reason (from steps 2–3 data).
- Node actions: **Run this rule** (`--forcerun <rules>` — no `--until`:
  in Snakemake 9.27 provenance triggers are ignored for `--until`
  targets, so the combination silently runs zero jobs, verified),
  **Invalidate** (delete the rule's outputs and their metadata
  records; the API's `delete_output` is all-or-nothing), **Unlock**;
  toolbar: download image on.
- For a failed job: copyable one-job rerun command and the job's shell
  command (the snakeboard analog of "copy the code that reproduces it").

*Done when:* every action works from the board on the example workflow,
covered by the step-1 browser checks.

*Status: done — the pane has two modes (click/focus = details:
status, reason, inputs/outputs/params/wildcards/log from the DAG
and metadata, plus the rerun command; double-click = value/problem
as before). Widget options declare run/invalidate/unlock on nodes,
the focused node's toolbar, and groups, plus `select_lineage` in
the menu (widget-internal) and image download. The handler runs
`--forcerun <rules>`, invalidates per rule, and unlocks; the problem
pane shows the rerun command and any shell command. Browser checks
click the real toolbar buttons (invalidate deletes `table.csv`;
Run rebuilds `count` with the new params; Unlock is harmless).
Caveat found in passing: switching back to details by clicking the
already-focused rule does nothing (the widget reports focus only on
change) — click another rule first, as a user would.*

### Step 5 — Previews by file type

Today: split on commas, 2000 chars of text. Replace with renderers by
suffix/media type, in the spirit of the R board's preview methods:

- tables: CSV/TSV via the `csv` module (quoted fields survive), capped
  rows/columns with a "first N of M" note; Parquet only behind an
  optional dependency, decided when needed
- text/logs/JSON/YAML: paged or capped, no silent truncation
- images (PNG/SVG/JPG): served and shown
- HTML outputs: shown sandboxed (no script execution), or listed as
  "open the file" if that proves fiddly — decide in the step

*Done when:* each example output type previews correctly, including a
CSV with quoted commas and a CSV larger than the cap.

*Status: done — `snakeboard/previews.py` classifies outputs (table,
html, json, image, text, binary by sniffing) and reads them capped
but honestly (every truncation carries its true total). Tables parse
with the `csv` module and render escaped, capped at 100 rows × 20
columns with a "Showing N of M rows" note; JSON is pretty-printed;
images embed as data URIs under 2 MB; HTML renders in a
`sandbox=""` iframe (Chromium's blocked-script console message is
the proof, and the browser check filters exactly that line).
Parquet stays deferred behind an optional dependency, as planned.
Browser scenario C (purpose-built workflow) asserts each type,
including quoted-comma cells and the truncation note's true size.*

### Step 6 — Recorder v1: errors survive a restart

Between runs the board currently forgets failures (Snakemake keeps no
failure record; `--summary` says only "missing"). Persist each run
the board watches under the workflow's `.snakeboard/` (JSON lines or
stdlib `sqlite3` — no new dependency for v1):

- run record: when, how started (board), outcome — distinguishing
  *errored* (a job failed) from *crashed/stopped* (the run was killed),
  per-rule outcomes, branch counts, the error detail and log path
- on startup, the last run's errors recolor the graph

*Done when:* fail `forecast`, restart the board, the rule is still
errored with its log one double-click away.

*Status: done — `snakeboard/recorder.py` (stdlib JSON lines, no new
dependency): outcome classification (stopped wins over errored,
crashed = nonzero exit with no job errors), records appended at run
end before the redraw, latest record's errors seeding `idle_statuses`
on startup (still gated on the rule being pending, so a since-fixed
rule does not stay red), and a minimal sidebar runs list. Browsing
past runs remains later-tier work. Browser scenario D asserts the
record, the restart recolor with no run clicked, and the log.*

### Step 7 — Job-level view (unfold a rule)

A rule with 500 wildcard values is one pattern node today. Unfolding it
to its jobs is the board's branches view, and the first step that may
need a **widget** change — which means work in the R board's repository
(`srcjs/`) plus re-vendoring here, under the amendment rule of this
repository's ADR 0001.

- Data: per-job inputs/outputs/wildcards from metadata + `job_info`
  events; click a job → its files, shell command, log.
- First check whether the existing widget (pattern counts + host panes)
  suffices; change the widget only if it does not.

*Done when:* a many-wildcard rule can be unfolded, inspected per job,
and folded back, in a browser check.

*Status: done, host-side only — the widget already spoke unfold
(the `unfold` command, Branches toolbar button, `branch_click`
input), so no `srcjs/` change and no re-vendoring were needed; the
usage is recorded in `docs/FRONTEND_CONTRACT.md` of this repo (a
wording refresh of this repository's ADR 0001 remains optional
follow-up).
Per-job entries (wildcards, inputs, outputs, params, log, shell
command) are extracted in the wrapper; branch statuses layer live
logger statuses (by wildcards) over recorded errors over the
summary, ordered errored/running/outdated/uptodate and capped at
50. Clicking a branch opens that job's pane; Escape or the button
folds. Browser scenario A asserts unfold → inspect → fold.*

### Step 8 — Scale and robustness

- **Background poller:** today the graph is read on launch, on Refresh,
  and at run end. Watch `Snakefile`/metadata mtimes so external edits
  (the author editing beside the board, the normal use) refresh it —
  the R board follows runs started anywhere; here, at minimum, edits.
- **Checkpoints:** when a checkpoint job finishes, rebuild the graph
  mid-run (the one place the DAG legitimately changes under a run).
- **Large graphs:** `only_render_visible` on, summary folding kept
  O(outputs); note DAG-build cost in the UI timings already shown.
- **Executor passthrough:** Run accepts extra Snakemake args
  (`--use-conda`, `--executor`, resource overrides) so cluster
  workflows are runnable from the board, not just local ones.
- Optional, if cheap: **shareable snapshot** — export the current
  state as one standalone HTML file (the R board has this article).

*Done when:* editing the example Snakefile beside an open board updates
statuses with no clicks; a checkpoint example rebuilds mid-run.

*Status: done — the poller watches Snakefile mtimes and the metadata
directory signature every 2 s and redraws on change (skipped while
the board's own run is going; mid-edit errors keep the last good
graph); checkpoint completions detected from the logger events
trigger a mid-run redraw + live recolor; `only_render_visible`
enables past 100 rules; `--snakemake-arg` passes extra arguments to
board-started runs. The optional standalone-HTML snapshot was
deferred with reasons (multi-file vendored deps make it non-cheap;
revisit on demand). Browser scenario A now relies on the poller for
the param edit (Refresh still tested after), and scenario E proves
the checkpoint redraw: the `work` rule does not exist in the initial
graph and appears mid-run with its checkpoint-discovered jobs.*

### Step 9 — Release and docs parity

- Publish to PyPI (`snakeboard` was free when checked), version policy
  tied to the supported Snakemake series (9.x today), wheel + sdist in CI.
- Examples: keep the spike workflow; add one checkpoint and one
  larger wildcard workflow if step 8 lands them.
- README articles at the R board's level: running, why a rule reruns,
  looking at outputs, when a job fails, large workflows.

*Done when:* `pip install snakeboard` + `snakeboard` works from a clean
venv with no checkout, and the README alone teaches the board.

*Status: done and published — `snakeboard` was free on PyPI when
checked, sdist + wheel build clean (metadata verified: name,
license file, URLs, `Requires-Dist` including the
`snakemake>=9.27.2,<10` pin), and a clean venv with no checkout
`pip install`ed the built wheel (dependencies from PyPI), found the
`snakeboard` logger plugin, and served the board. The maintainer
configured the one-time PyPI pending publisher (see
`docs/RELEASING.md`); 0.1.0 uploaded via the tag-triggered
trusted-publishing workflow, and 0.1.1 refreshed the README long
description on the PyPI page. Two example workflows added
(checkpoint, large wildcard grid), both covered by
`tests/test_examples.py`; README gained the article sections
(running, why a rule reruns, looking at outputs, when a job fails,
examples, large workflows).*

## Later, with a decision (stage-two analogs — not this port)

Each of these mirrors something the R board has designed but not built,
so both boards would take them together or not at all:

- run history across projects, runs × rules grid, comparing runs
- a board server: registered workflows, queue (one run per workflow),
  schedules/events, alerts on outcomes *and* on runs that didn't happen
- remote execution and authentication (the R board's stage three)

## Repository boundary — read this before touching anything

Two repositories, deliberately separate (this repository's ADR 0001):

| | This repo (snakeboard) | R board repo (targetsboard) |
|---|---|---|
| Path here | `C:\Users\ap_da\snakeboard` | `…\orca\workspaces\targetsboard\queenfish` |
| Owns | all Python: board, poller, plugin, tests, docs, the contract's record (ADR 0001), PyPI releases | `srcjs/` widget, its own ADRs, CRAN releases |
| Crossing point | the vendored bundle in `src/snakeboard/www/`, refreshed with `tools/vendor_frontend.py` | the built bundle in `inst/htmlwidgets/` |

Rules that keep them unmixed:

1. Commit snakeboard work **only** in this repository, R-board work
   **only** in that one. Check `git remote -v` when a command's target
   is ambiguous — the two remotes are `…/Athospd/snakeboard.git` and
   `…/Athospd/targetsboard.git`.
2. The only artifact that crosses is the JS bundle (byte-exact, hashed).
   Never hand-edit the bundle in either repo; change `srcjs/` there,
   rebuild, re-vendor here.
3. **When to switch folders:** finish step 0 on the targetsboard side
   (the ADR), then move the session/working directory to this
   repository and do steps 1–9 here. Switch back only for a widget
   change (step 7 is the likely candidate) or an ADR amendment.
