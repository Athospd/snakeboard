# Notebooks (.ipynb)

A notebook's Python code cells, in order, are its Source Script.
`scripts/read.py` tangles it: `read.json` gives the tangled file path
with every cell headed by its cell number, and lists cells skipped.

- **Kernel.** Only a Python kernel is supported. `read.json` reports a
  non-Python kernel as an `already_snakemake`-style stop finding
  (`unsupported_kernel`): say so and stop (SKILL.md preflight 3).
- **Markdown cells** carry no code: skip. **Raw cells**: skip, note in
  the report if they look load-bearing.
- **Cell magics and shell escapes** (`%matplotlib inline`, `!pip
  install`, `%%bash`): not Python. `%matplotlib inline` is dropped
  (display plumbing); a `%%bash` cell is a Step whose code is the cell
  body — it becomes a `shell:` rule or a step script invoking the same
  commands; flag it in the report. `!cmd` lines inside a code cell are
  dropped and listed, unless later code reads their output files, in
  which case treat the line as a Step (shell) as above.
- **Display cells**: a final bare expression in a cell (`df`, a plot)
  is display-only: dropped, listed in the Step Map. A notebook that
  ends by displaying its result converts to a Pipeline whose last rule
  writes that result to a file only if the user wants the artifact;
  otherwise the display is dropped and the report says the Pipeline
  produces the Step's files, not the display.
- **Hidden state**: notebooks define names in cells executed out of
  order. The tangled file is the in-order truth; a name used before
  its defining cell in order is an Unresolved Name or a reassignment
  finding — handle per flow.md. Never trust the notebook's recorded
  outputs as evidence of what ran.
- The Equivalence Check runs the tangled file, so a notebook converted
  from tangled cells is checked against exactly what you read.
