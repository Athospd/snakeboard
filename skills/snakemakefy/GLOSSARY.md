# Glossary

Terms are used exactly as defined here, in the skill, the references and
the Conversion Report.

- **Source Script**: a `.py` file, or a `.ipynb` notebook with a Python
  kernel, listed by the user as part of the Script Sequence.
- **Script Sequence**: the Source Scripts in the order the user lists
  them. Membership and order are never inferred.
- **Conversion**: turning a Script Sequence into a Pipeline that is
  Equivalent to it.
- **Pipeline**: the generated Snakemake workflow: one Snakefile (the
  Pipeline script) plus one step script per Step under `scripts/`.
- **Step**: a straight-line stretch of a Source Script that reads its
  inputs, computes, and writes its outputs — the future body of one rule.
- **Handoff File**: a file one Step writes and a later Step reads (in the
  scripts it is just a path; in the Pipeline it becomes a rule output
  feeding a rule input, so Snakemake tracks it).
- **Generated Files**: the only files snakemakefy writes — the Pipeline
  script, the step scripts, the Step Map and the Conversion Report,
  under the names chosen in preflight, plus the Working Folder for a
  Loose Script. Everything else is left exactly as it is.
- **Step Map**: `snakemakefy-map.json` (or the `<name>` variant): for
  each Step, the Source Script and line range it came from, its input
  and output files, and the rule it became.
- **Equivalence Check**: the bundled `scripts/check.py --mode run`: runs
  the Script Sequence and the Pipeline in throwaway copies, compares
  their written files, then perturbs inputs one at a time and checks
  both sides change the same outputs (the Invalidation Check inside it).
- **Static Check**: `scripts/check.py --mode static`: validates that the
  Generated Files parse and form a runnable Pipeline (a Snakemake
  dry-run in a throwaway copy) without running the Pipeline's rules.
- **Loose Script**: a Source Script not inside a project folder (see
  preflight step 2): a lone file in Downloads/Desktop/Documents, a temp
  folder or the home folder.
- **Working Folder**: the folder created beside a Loose Script holding
  copies of the Source Scripts and, later, their input files.
- **Unresolved Object**: in Python wording, an Unresolved Name: a name
  the scripts use but never define, import or load from a file.
