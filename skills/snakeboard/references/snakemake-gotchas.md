# Snakemake gotchas for work next to the board

The behaviours that trip up board-side work, gathered from building
and testing snakeboard. Read before writing pipeline code or
explaining a surprise.

## `--forcerun` and `--until` do not mix

In Snakemake 9.27, provenance triggers (params changed, code changed,
input updated) are ignored for `--until` targets. So
`snakemake --forcerun <rule> --until <outputs>` silently runs **zero
jobs** and exits successfully — the worst failure mode, because it
looks like a run happened. Verified experimentally while building the
board.

The board's one-rule rerun is therefore `--forcerun <rule>` alone,
which rebuilds the rule and everything downstream (the semantics of
rerunning one target on the R board). Never add `--until` to a
forcerun command, and if a user pastes such a command, say so before
running it.

## `-q` silences logger plugins

Snakemake applies quietness before logger handlers see events, so
`-q`/`--quiet` doesn't just hide console noise — it starves every
logger plugin, including snakeboard's, of `job_started`/`job_finished`
events. Board-started runs never use it; runs you start yourself to
feed the board must not either. (This is also why the board captures
the console to `.snakeboard/console.log` instead of trusting anyone's
quiet flags.)

## POSIX job exceptions never reach logger plugins

On POSIX, `run:` jobs execute in spawned subprocesses; their
exceptions print to the child's stderr, which no logger plugin sees.
(Snakemake's thread executor on Windows does surface them.) The board
captures the whole console for exactly this reason: when a problem
pane has an exception with no traceback, or `snakeboard state` shows
a problem whose `error` is thin, the real text is in
`console_tail` / `.snakeboard/console.log`. Quote from there.

## The plugin must be installed non-editable

Snakemake 9 discovers logger plugins by scanning installed top-level
packages named `snakemake_logger_plugin_<name>` on its import path.
An editable install (`pip install -e .`) is not discovered, so
`--logger snakeboard` fails or runs silently plugin-less. Install
plainly (`pip install snakeboard`, or `pip install .` from a
checkout). This is a Snakemake 9 quirk, not this package's doing;
`snakeboard state` working does not prove the plugin is found — a
board-started run producing no live events is the symptom.

## Checkpoints change the graph mid-run

A `checkpoint` rule's outputs can decide the job set (the classic
"read the sample list the checkpoint wrote" pattern). Before the
checkpoint finishes, the rule graph genuinely does not contain the
downstream jobs; after it, the DAG rebuilds and they appear. The
board redraws at that moment (its poller watches for it). Don't
report "the rule is missing" during a checkpoint run — check again
after the checkpoint job finishes, and expect node counts to change.

## Per-output metadata is the before/after record

After a build, `.snakemake/metadata/<base64(output path)>` holds a
JSON record per output: params and code *as built*, input checksums,
duration, shell command, log paths. When `snakeboard state` says a
rule is outdated because params changed, the "before" lives there
(distilled into the `reasons` sentences). Editing params in the
Snakefile is how you create the mismatch; the metadata is how you
prove what ran before. Deleting metadata by hand forces reason
recomputation and is ask-first territory.

## The recorder remembers the latest run only

`.snakeboard/runs.jsonl` appends one record per board-watched run;
at startup the board recolours rules from the **latest** record's
errors only, and only while the current summary still shows the rule
pending — a rule fixed since the run does not stay red. Two
consequences for reading state: `state.problems` reflects the last
watched run, not necessarily the current summary; and a run started
outside the board updates statuses (via `--summary`) but is not
recorded, so its failures appear as plain missing/outdated until a
watched run records them.

## Summary statuses are coarse; details are sentences

`--summary` says `missing` / outdated-ish statuses per output. The
board's details (and `state.rules[].reasons`) carry the specific
sentences Snakemake computes — which input updated, which params
differ (before/after), code changed. Always quote the sentences in
`reasons` when explaining a rerun; the coarse status alone invites
guessing. If `reasons` is empty but the rule is outdated, you're on
the CLI fallback path (`--via-cli`) or an older Snakemake — say the
coarse reason and that the specific one needs the in-process API.

## One run per workdir, and the lock

Two Snakemake processes in one workdir collide on
`.snakemake/locks` ("Another Snakemake process is already using this
toplevel directory"). The board allows one board-started run at a
time and Stop kills the whole job tree and unlocks. A lock error
after a crash (killed terminal, dead laptop lid) is the one case
`--unlock` exists for — still ask first, because from the lock alone
you cannot tell a crashed run from a merely quiet one. Check whether
a board is alive (`snakeboard state`) and whether job processes are
actually running before proposing it.

## Wildcard jobs are branches, not rules

A pattern rule (`out/{s}.txt`) is one node; its jobs are branches
(the board's Branches button / Escape). Explaining "the rule failed"
should name the job: `state.problems[].wildcards` carries the job's
wildcard values. Rerunning one job means rerunning its rule with
`--forcerun` (see the `--until` trap above) or targeting the single
output file — and downstream rebuilds either way. There is no
job-scoped rerun that skips downstream; say so when a user asks.
