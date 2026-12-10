# Conversion rules

A **Step** is a straight-line stretch of a Source Script: it reads its
inputs, computes, and writes its outputs. Steps become rules; the
Step's code becomes `scripts/<step>.py`.

## The step script

- A step script reads its files from the `snakemake` object, never from
  the literals the Source Script used:

  ```python
  # scripts/01_clean.py  (rule: input "data.csv", output "clean.csv")
  import csv
  with open(snakemake.input[0], newline="") as f:
      rows = list(csv.DictReader(f))
  with open(snakemake.output[0], "w", newline="") as f:
      w = csv.writer(f)
      w.writerow(["x"])
      for r in rows:
          w.writerow([int(r["x"]) * 10])
  ```

- Named inputs/outputs use the dict form (`snakemake.input.data`) when
  the step reads several files of different kinds; positional otherwise.
- Everything between the reads and the writes is the Step's code,
  unchanged, except: drop display-only lines (section "Lines to drop"),
  replace literal paths with `snakemake.input[...]`/`output[...]`, and
  replace hard-coded parameters with `snakemake.params.<name>` when the
  Snakefile declares them as `params:`.
- Helper functions the Step uses stay importable: if the Source Scripts
  defined functions at top level, they go in the step script that first
  uses them, or in a shared module under the scripts folder imported by
  the steps that need it — never by reading the Source Script at
  runtime.
- A Step that writes several files declares all of them as outputs.
  A Step that writes a file nobody reads declares it anyway (it is the
  rule's reason to exist; Snakemake tracks it).

## Rules and the Snakefile

- One rule per Step, in Script Sequence order. Rule names are the Step
  names, snake_case, unique.
- **Every file a step reads is a declared `input:`.** No exceptions: a
  config read inside a helper, a lookup table opened by literal path —
  all declared. This is the rule the Invalidation Check enforces; a
  hidden read converts as `not_equivalent`, correctly.
- Handoff Files are rule outputs feeding rule inputs. Never collapse a
  Handoff File into a variable shared between step scripts (they run
  in separate processes); if the scripts passed a value in memory
  between two stretches with no file between them, they are one Step.
- A final rule `all` (default priority is unnecessary; name it `all`)
  inputs the Script Sequence's final outputs, so a bare `snakemake`
  builds the Pipeline.
- Setup that every step shares (imports of project helpers via
  `sys.path` in the Snakefile header, `configfile:` if the scripts read
  one) goes in the Snakefile header, and each step script imports what
  it needs itself. Step scripts run with the workflow's working
  directory as cwd, so relative helper imports mirror the scripts'.

## Loops

- A loop over items that each produce/read their own file with the same
  shape is a wildcard rule: `for s in samples: process(f"{s}.csv")`
  becomes `rule process: input: "in/{s}.csv" output: "out/{s}.csv"`, and
  the downstream aggregate uses `expand(...)`. The samples list moves
  to the Snakefile header (or `config`). Say in the report that the
  loop became wildcards.
- A loop that carries state (a running total, a growing list later
  steps use as one object) stays inside one Step's script, unchanged.
  Splitting it would change the semantics Snakemake can see.
- Loop bounds read from a file (filenames from a checkpoint-like
  listing) stay inside the step script and are flagged in the report:
  Snakemake cannot know the wildcard set ahead of time, and the honest
  conversion keeps the loop whole.

## Lines to drop

Drop, and list in the report (Step Map `dropped_lines`):

- display-only expressions: a bare name, a `print(...)` whose value
  nothing later reads, `df.head()`, a plot shown to screen
  (`plt.show()`, a bare figure), `display(...)`;
- interactive-only calls: `input(...)`, `%matplotlib inline`-style
  magic (in notebooks), shell escapes (`!cmd` cells);
- `if __name__ == "__main__":`/indentation guards dissolved into the
  step script body.

Keep every `print` that writes to a file the pipeline depends on
(a log a later step reads) — it is not display-only; it becomes a
`log:` or stays as part of the step.

## Randomness

- A Step that uses `random`/`numpy.random`: seed it exactly as the
  scripts did (the seed line is part of the Step), so the Equivalence
  Check compares equal. If the scripts seeded once at the top and
  drew in several Steps, each step script reseeds with the same seed
  and the draws stay in their original order per step; flag in the
  report that splitting the RNG stream across steps can change values
  if the original order interleaved — the check will catch it.

## What "equivalent" tolerates

Byte-identical outputs are the default. The check compares bytes; if
the scripts embed timestamps or absolute paths in outputs, both sides
may differ run-to-run: that is `not_equivalent` with the differing
files named, and the fix is in the scripts (out of scope to edit) —
the report says equivalence could not be established for those files
and why, rather than the Conversion silently passing.
