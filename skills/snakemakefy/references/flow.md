# Handling flow findings

`scripts/read.py` reports findings: what a naive one-rule-per-Step
Conversion would get wrong. This file says what to do with each kind.
Ask the user only where it says so.

## `reassigned`

A variable is assigned, used, then assigned again. One rule per Step
cannot hold two versions of one variable, because step scripts are
separate processes: the second version would see the first version's
value only if it arrives as a file.

Split at the reassignment, and materialize the first version as a
Handoff File: the Step that computes it writes it (CSV/JSON/text if it
is tabular or scalar-ish; pickle only when the object cannot be
represented otherwise — say so in the report), and the Step that used
the first version reads it as a declared input. The reassignment
itself starts a new Step. If the variable is used after the
reassignment and also before it in a cycle ("used before defined" in
the same stretch), the scripts have a genuine loop-carried value:
keep the whole stretch in one Step (see "loops" in conversion.md) and
flag it.

## `in_place_file`

A file is read and later overwritten in the Script Sequence. In the
Pipeline the read and the write cannot be the same rule's input and
output (Snakemake refuses an input that is also its own output, and
rightly: the tracking would lie).

Ask the user which they mean: (a) the scripts intend an in-place
update (clean the file, write it back) — then the Pipeline needs a
temp name: the reading rule outputs `<name>.tmp`-style handoff, the
writing rule consumes it and outputs the real name, and the final
move is the last writing rule's output; or (b) the overwrite is an
accident of notebook re-running — then name the two files apart in the
Pipeline and say so. Never silently pick.

## Handoff Files (in the Read list)

A file written by one Source Script and read by a later one. In the
Pipeline it is a rule output → rule input pair, verbatim. If the same
path is written by two different Steps at different times, that is
`in_place_file` with extra steps; handle it there.

## Loops

Top-level `for`/`while` findings. Three shapes (conversion.md has the
code rules):

- per-item file loop → wildcard rule + `expand` downstream; the item
  list moves to the Snakefile header;
- stateful loop (accumulator, growing collection) → stays inside one
  Step, unchanged;
- loop bound read from a file → stays inside one Step, flagged in the
  report (Snakemake cannot expand wildcards it cannot list).

When the shape is unclear from reading, keep the loop whole in one
Step: a Pipeline that gains little is still correct, and the report
says what would split it.

## Global side effects

`os.chdir(...)`, assignments to `os.environ`, `sys.path` edits,
`random.seed(...)` at top level, monkeypatching. These are setup, not
Steps:

- `sys.path` fixes and project-helper imports → Snakefile header (so
  step scripts can import the helpers) or the top of each step script;
- `os.chdir` → drop it if every path is relative to the project
  folder (Snakemake runs steps there); if paths assume the subfolder,
  make the subfolder the wildcard-free prefix in the rules and say so;
- `os.environ` assignments a later Step reads → `envmodules:`/explicit
  is overreach; keep the assignment in the step script that needs it,
  or in the Snakefile header with `os.environ` set before rules run
  (step scripts are subprocesses and inherit it). Flag in the report;
- a top-level seed → inside every step script that draws randomness,
  with the same value (conversion.md, "Randomness").

## Unresolved Names

A name loaded but never assigned, imported, or defined by a function
parameter anywhere in the Sequence. Resolve by reading, in order:
helper modules in the project folder; `from helper import *`; names a
notebook cell defines in a hidden/earlier cell (the tangled file shows
the whole sequence); names loaded from a data file (`pickle.load`,
`json.load`) — those are inputs, not Unresolved Names.

If still unresolved, ask the user. If they don't know, assume the name
exists in the environment (installed package, interactive session
state) and flag it in the report as assumed. The check will fail at
that line in both copies equally; `script_failure` in `result.json`
tells you which.

## `already_snakemake`

The file is Snakemake code (a Snakefile, `rule` definitions, or
`snakemake` object use). Stop converting that file (SKILL.md preflight
3), say what it is, and convert the rest of the Sequence if any.
