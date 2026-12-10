# The Conversion Report

Write `snakemakefy-report.md` (or the `<name>` variant) in the project
folder. It is the record of the Conversion: what was built, what was
checked, what was dropped or assumed, and what remains unverified.
Plain words, in targetfy's spirit: a reader who never opens the
Snakefile should be able to say what the Pipeline does and how much to
trust it.

Sections, in this order:

1. **Summary.** One or two lines: the Script Sequence (files, in
   order), the Pipeline script created, the number of rules, the check
   status (`equivalent` / `static_pass` / `not_equivalent` /
   `static_fail` / `not_checked` / `error`), and — if the Pipeline
   gains little — one sentence saying so.
2. **Rules.** A table: rule name, source script and line range (from
   the Step Map), inputs, outputs. Every rule, whatever the status.
3. **Check.** What `result.json` said, in plain words: which files
   matched or mismatched; for the Invalidation Check, which inputs
   were perturbed and what reran, which inputs were not tested and
   why; `script_failure` if the scripts themselves failed (script and
   line); `display_errors` if any. If unchecked or static, say
   Equivalence is unverified and why.
4. **Dropped and changed lines.** Every line dropped (display-only,
   interactive) and every line changed (literal path → `snakemake`
   object), grouped by Step. Nothing is dropped silently.
5. **Decisions.** Each flow finding and how it was handled
   (`in_place_file` choice, reassigned variable materialized as which
   Handoff File, stateful loop kept whole, seed handling), and each
   Unresolved Name: resolved how, or assumed with the flag.
6. **Not verified.** Everything the check did not reach: inputs past
   `--max-inputs`, unperturbable files (`.xlsx`, binary), rules after
   a `script_failure`, Enhancement-time changes. A short list; empty
   only when the Equivalence Check ran in full.
7. **Running it.** The command (`snakemake --cores 1`, or with the
   `-s Snakefile_<name>` form and the shared-`.snakemake/` caution),
   and where the board was opened (or that snakeboard was unavailable).

Keep it factual and short. The Step Map (`snakemakefy-map.json`) beside
it carries the machine-readable detail; the report carries the
judgements.
