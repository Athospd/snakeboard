---
name: snakeboard
description: Work on a Snakemake workflow next to snakeboard, the board that shows it live. Read what the board shows (rule statuses, why rules are outdated, problems, the last run, the open board) with `snakeboard state`, explain and reproduce a failed rule/job with the board's rerun command, run and rerun safely (never -q, never --forcerun with --until, one run per workdir), open or find the board, and drive it in Chrome with the Chrome DevTools MCP tools when they are available. Use this whenever the user types /snakeboard, mentions snakeboard or "the board", or, in a folder with a Snakefile, asks why a rule failed or is outdated, what will rerun, to debug, reproduce or look at an output, or to run or stop the pipeline, even if they don't name the package.
---

# Working next to snakeboard

The board (`snakeboard`, serving the workflow in the current folder)
is where the user *sees* their pipeline: the rule graph, each rule's
status, its outputs, its problems. You work in the workflow folder
next to it. You don't need the page: `snakeboard state` gives you what
it shows, from any process, and the board follows whatever you do to
the workflow on its own (it polls the Snakefile and the outputs).

Run commands from the workflow's folder: the Snakefile, the outputs
and the paths inside the pipeline are relative to it.

## Check the helpers are there

```sh
snakeboard state --workflow . --json
```

(in a fresh venv / checkout: `python -m snakeboard state ...`.)

Failure to find the `snakeboard` command or the state module means an
older snakeboard or none: fall back to Snakemake's own
`--summary`/`--dry-run`, and suggest installing the current one from
PyPI (`pip install snakeboard`). Two install facts that bite (see
`references/snakemake-gotchas.md`): the install must be **non-editable**
(Snakemake 9 finds the logger plugin by scanning installed top-level
packages; an editable install is invisible, so board-started runs get
no plugin), and the board needs Python ≥ 3.11 with Snakemake 9.x.

## 1. Read the state: start here

```sh
snakeboard state                      # short summary
snakeboard state --json               # the whole object
snakeboard state --rule count         # one rule's lines
```

The object holds:

- `board`: the board recorded on this workflow (`.snakeboard/board.json`:
  `url`, `pid`, `alive` — probed over HTTP, so a stale file from a dead
  board reads `alive: false`);
- `rules`: per rule, `status` (`up to date` / `outdated` / `errored` /
  `unknown`), the coarse `summary_statuses`, and `reasons`: the
  board's specific sentences ("Params have changed since last
  execution: ... before: 2 now: 3");
- `problems`: per errored rule, `error`, job `log` paths, `wildcards`,
  and `reproduce` — the copyable one-rule rerun command;
- `console_tail`: the last lines of `.snakeboard/console.log`, where
  POSIX job exceptions land (no logger plugin ever sees them);
- `last_run`: the recorder's latest run record (outcome, rules,
  errors);
- `errors`: anything it couldn't read, such as a Snakefile that fails
  to load (quote it; it is what the board would show).

Quote its sentences to the user rather than guessing: they are what
the board's details pane says, so you and the board agree. It reads
the workflow in-process through `snakeboard.dagapi` and runs nothing
in the pipeline.

## 2. Find or open the board

- **One is open** (`state.board.alive`): give the user its URL. Don't
  start a second board on the same workflow: two boards poll the same
  files and the user won't know which one is current.
- **None is open:** the best place for it is the user's own terminal,
  where it lives as long as they leave it running. Suggest:

  ```sh
  snakeboard            # in the workflow folder; or
  snakeboard --workflow path/to/workflow --port 8766
  ```

  If you must start it yourself, run it as a long-lived background
  process (it records itself in `.snakeboard/board.json`), then
  confirm with `snakeboard state` (`board.alive: true`) and tell the
  user the URL, the pid, and how to stop it: end that process (the
  board file is cleaned up on exit).

## 3. Drive the board in Chrome (Chrome DevTools MCP)

When the Chrome DevTools MCP tools are available in your session
(`ChromeDevTools/chrome-devtools-mcp`: `navigate_page`,
`take_snapshot`, `click`, `wait_for`, `evaluate_script`,
`list_console_messages`, `take_screenshot`, `screencast_start`), they
are the way to *show* and operate the board: open `state.board.url`,
take a snapshot to see the graph and controls, click Run / a rule /
Branches as the user directs, screenshot the result, and read console
messages when the page misbehaves. Its CLI (`chrome-devtools
navigate_page <id> --url ...`, `chrome-devtools take_screenshot ...`)
is the fallback when only the CLI skill is installed. Needs Node +
Chrome; add `--no-usage-statistics` if the user prefers no telemetry.

Use this layer for seeing and clicking; use `snakeboard state` for
reading statuses and reasons. A screenshot confirms the board agrees
with the state — it never replaces reading the state.

## 4. Explain a failure

1. Read `state.problems` for the error, the job log and the wildcards;
   `state.console_tail` for what the spawned job actually printed.
2. The rerun command is `problems[].reproduce` (e.g.
   `snakemake --cores 2 --keep-going --forcerun forecast`). It rebuilds
   that rule **and everything downstream**. There is deliberately no
   `--until` in it: in Snakemake 9.27 provenance triggers are ignored
   for `--until` targets, so `--forcerun X --until <outputs>` silently
   runs zero jobs. Never invent that combination. To rebuild one
   wildcard job of a pattern rule, target its output file with
   `--forcerun <rule>` semantics as the board does, or run Snakemake
   on the single output file and say which you did.
3. Read the rule's code in the Snakefile (and any `script:`/`run:`
   wrapper it calls): the error and the code are usually enough.
   Propose the fix as a diff, and say what will rerun (section 5)
   before anything runs.

## 5. Say what will rerun

After an edit, read the state again: rules with `status: outdated`
name what will rerun and why, the way the board marks them. Do this
*before* running, so the user knows what a run costs. "Rewrite the
cleaning step" should leave the rules before it cached; if it
doesn't, say why (usually a params/code reason on the step itself,
quoted from `reasons`).

## 6. Run safely

Check `snakeboard state` first (board alive? a `last_run`? problems?).

- **A run is going** (the board's info line, or a `.snakemake` lock
  error): don't start a second Snakemake in the same workdir, and
  don't edit outputs. Wait, or ask. The board watches runs started
  from anywhere and mirrors them.
- **Locked:** "another Snakemake process is using this says ..." lock
  errors mean a live run or a crashed one. `snakemake --unlock` is
  ask-first, always (section "Ask first"): it might be a real run.
- **To run:** only when the user asked to run, or to fix and run, and
  after saying what will rerun (section 5). Either ask the user to
  press Run on the board, or run the equivalent yourself:
  `snakemake --cores 2 --keep-going --logger snakeboard` (single rule:
  add `--forcerun <rule>`). **Never `-q`/`--quiet`**: quietness is
  applied before logger plugins see events, so it silences the live
  view with it. Extra arguments (conda, an executor plugin) pass
  through; keep `--cores/--keep-going/--logger` as the board sets them.
- **Done means built:** a run that ends isn't proof. Read the state
  again: `problems` should be empty for what you touched, and the
  rules you meant to rebuild should read `up to date`.

## 7. Look at an output

Read the file itself, in the workflow folder: `head`/parse CSV-TSV
(parsing, not eyeballing — quoted commas), print JSON pretty, tail
logs. Say totals honestly (the board caps previews and states the
true total; do the same in text). Don't rebuild a rule just to look
at something: the board's preview and the file on disk are for that.
Ask before reading a value that is large, or behind credentials/a
remote storage profile.

## 8. Share

There is no one-file board export yet (the standalone HTML snapshot
is stage-two work, deferred on both boards). What exists: the live
URL (same machine), `.snakeboard/runs.jsonl` (run outcomes and
errors), and `.snakeboard/console.log`. Say plainly that a portable
snapshot isn't available rather than inventing one.

## Turning scripts into a pipeline

"Make this script a pipeline / snakemakefy it" is the sibling skill
(`snakemakefy`), not this one: it converts a `.py`/`.ipynb` sequence
into an equivalent Snakefile with an equivalence check. Hand off to
that skill; this one covers running and understanding the result.

## Running the user's code

A Snakemake run executes the pipeline's own code — `run:` blocks,
shell rules, scripts — which may do more than write declared outputs:
call external tools, write anywhere on disk, use the network, spend
cluster time. So, by default, read: the state, the error, the code.
Run only when the user asked to run, or to fix and run, and first say
what will run, naming rules whose commands reach outside the workflow
folder. When unsure whether a rule has side effects, read it and say
what you saw.

## Ask first, always

`snakemake --unlock`, deleting outputs or `.snakemake/` metadata,
invalidating a rule's outputs by hand, killing the board process,
starting a long/costly/cluster run or one with executor/cloud
arguments, reading large or credentialed outputs, and any of these
while a run is going.

## Never

Install or update packages, write outside the project's folder, edit
the Snakefile's outputs by hand to fake a state, use `-q` on a run
the board should watch, combine `--forcerun` with `--until`, or
change Claude Code's settings or permissions. Say what's needed and
let the user do it.

## More

`references/snakemake-gotchas.md` has the Snakemake behaviours that
trip up work like this: the `--until` provenance trap, `-q` silencing
logger plugins, POSIX exceptions landing only in `console.log`,
checkpoints growing the graph mid-run, editable-install plugin
discovery, per-output metadata as the before/after record, and the
recorder's latest-errors-only seeding. Read it when something behaves
unexpectedly, or before writing pipeline code.
