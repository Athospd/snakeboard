---
name: snakemakefy
description: Turn an existing Python script sequence (.py files and/or Python notebooks, listed by the user in run order) into an equivalent Snakemake pipeline — a Snakefile plus per-step scripts — verified by running both sides and comparing, with an invalidation check that perturbs inputs. Use whenever the user wants a script or notebook "snakemakefied", turned into Snakemake, made reproducible/rerunnable as a pipeline, or asks to convert a .py/.ipynb into a Snakefile workflow.
---

# snakemakefy

Turn a **Script Sequence** (one or more `.py` files or Python notebooks,
listed by the user, in run order) into a Snakemake **Pipeline** that is
**Equivalent** to it: it writes the same final files. Terms are defined
in `GLOSSARY.md` in this skill's folder. The bundled Python check
(`scripts/check.py`) decides whether a Conversion is accepted; your own
judgement about Equivalence never replaces it.

**Hard guardrail:** write only Generated Files: the Pipeline script, the
step scripts folder, the Step Map and the Conversion Report, under the
names chosen in preflight, plus the Working Folder for a Loose Script.
Leave every existing file exactly as it is: Source Scripts, helper
modules, data, `requirements.txt`, `pyproject.toml`. Use Edit only on
Generated Files. Install nothing: when a package is missing, name it for
the user and carry on.

**Keep going.** Once preflight has fixed the Script Sequence and the
names, snakemakefy always writes the Generated Files and the report.
Anything that blocks verification (no Snakemake, scripts that fail to
run) lowers how much gets checked, and the report and chat say exactly
what was skipped and why. It never stops the Conversion.

## 1. Preflight

1. **Get the Script Sequence.** Take the files and their order exactly
   as the user lists them. If the user hasn't listed them, ask. Never
   infer membership or order from file names or a `run_all.py`. The
   **project** folder is the user's working directory when the Source
   Scripts are inside it; otherwise it's the folder holding them. The
   user can name another. Paths are relative to it.
2. **Loose Script?** A Source Script is loose when the project folder
   isn't a project: it has none of `.git/`, `pyproject.toml`,
   `requirements.txt`, `environment.yml`, a `Snakefile`, `scripts/`, or a
   package (`__init__.py` beside modules), and it's a catch-all folder
   (Downloads, Desktop, Documents, the home folder, a temp folder) or
   most of its files have nothing to do with the scripts. Then, without
   asking:
   - create a **Working Folder** next to the scripts, named after the
     first Source Script (`07-two-models.py` gives `07-two-models/`; if
     that name is taken, `07-two-models_snakemakefy/`), and copy the
     Source Scripts into it. It becomes the project folder.
   - In section 2 (Read), once you know which files the scripts read,
     copy those too, at the same relative paths. A file that doesn't
     exist stays missing, and the check will report it.
   - Tell the user in one line, calmly: "`07-two-models.py` is a loose
     file in Downloads, so I'm working in a new folder,
     `Downloads/07-two-models/`, with a copy of it. Your original file
     isn't touched, and nothing else in Downloads is read or run."
   - Never mention the size or number of the folder's other files.
3. **Accept `.py` files and notebooks:** `.ipynb` with a Python kernel.
   A notebook's code cells, in order, are its Source Script
   (`references/notebooks.md`). Stop with a clear message for:
   - an `.ipynb` with a non-Python kernel: only Python notebooks are
     supported;
   - a file that is already Snakemake code. `read.json` gives it an
     `already_snakemake` finding: a Snakefile, `rule` definitions, or
     `snakemake` API use (`input`/`output`/`wildcards` objects). Say
     what it is. Convert the other files of the Sequence, if any;
   - files inside an installable package, Jupyter Book / website
     projects whose notebooks render as part of a site, and interactive
     apps (Streamlit, Gradio, Shiny): these aren't linear analyses.
4. **Choose the Python.** The check needs an interpreter that can import
   Snakemake (the Pipeline runs under it) and the scripts' packages.
   Try, in order: the `python` on the PATH, then `py -3.11`/`py -3.12`/
   `py -3.13` (Windows), then `python3`. For a candidate run
   `python -c "import snakemake"`. Use the first that imports Snakemake
   for every later step (the check, the dry-run, anything you run), and
   run `scripts/check.py` *with that interpreter*. If none imports
   Snakemake, name what's missing and continue: the check falls back to
   its Static mode only if Snakemake is importable somewhere, else
   `not_checked` (section 4).
5. **Choose the Generated File names.**

   | | `Snakefile` absent | `Snakefile` exists |
   |---|---|---|
   | Pipeline script | `Snakefile` | `Snakefile_<name>` |
   | Step scripts | `scripts/` | `scripts_<name>/` |
   | Step Map | `snakemakefy-map.json` | `snakemakefy-map_<name>.json` |
   | Conversion Report | `snakemakefy-report.md` | `snakemakefy-report_<name>.md` |

   - `<name>` is the file name, without its extension, of the first
     Source Script in the Script Sequence: `analysis.py` gives
     `Snakefile_analysis`; `01_load.py` gives `Snakefile_01_load`.
   - When `Snakefile` exists, tell the user: "Since `Snakefile` already
     exists, I'm creating `Snakefile_<name>` instead." Note that two
     Pipelines in one folder share the `.snakemake/` directory:
     suggest running the new one from the Working Folder copy, or give
     the run command with `-s Snakefile_<name>` and say they should not
     run both Pipelines in the folder at once.
   - If the chosen Step Map or Conversion Report already exists, it's an
     earlier snakemakefy run. Ask before replacing those files.

Done when the Python is chosen (or you know none can run the check),
the Script Sequence is fixed, and every Generated File name is chosen.

Convert every Script Sequence that passes preflight, however small or
simple. The only stops are an unsupported file type (step 3) and the
user declining a question. A three-line script still gets its Pipeline.
If the Pipeline gains little, say so in the report's summary and
convert anyway.

## 2. Read

First run the flow scan. It runs none of the user's code:

```
<chosen python> <skill folder>/scripts/read.py --project <project> --scripts a.py,report.ipynb \
        --tangled-dir <temp folder>/tangled --out <temp folder>/read.json
```

- For each notebook, `read.json` gives the path of its extracted code
  (`tangled`, with every cell headed by the cell it came from). Read
  that file in place of the notebook, then read
  `references/notebooks.md`.
- `findings` lists what a naive one-rule-per-step Conversion would get
  wrong: variables reassigned after another Step used them
  (`reassigned`), files read and then overwritten (`in_place_file`),
  Handoff Files, loops (stateful ones, and per-item loops that could
  become wildcards), global side effects, and names used before they're
  defined. Read `references/flow.md` when there are any findings: it
  says how to handle each kind. Ask the user only about `in_place_file`
  and any Unresolved Name you cannot resolve by reading.
- Setup lines (`sys.path` fixes, imports of local helper modules,
  working-directory assumptions, seeds) say what goes in the Snakefile
  header or each step script: follow `references/flow.md`
  ("Global side effects") and `references/conversion.md` ("Rules and
  the Snakefile").

Read every Source Script in full, plus every helper module they import
from the project folder. Then list:

- the **Steps**;
- the input files read and the output files written;
- the **Handoff Files**;
- the lines to drop;
- the **Unresolved Names**: names that are used but never defined,
  imported or loaded from a file;
- anything that uses random numbers.

Read `references/conversion.md` now. It defines Steps and the code rules.

If there are Unresolved Names, resolve each one by reading (a helper
module, a `from x import *`, a name loaded from a `.py` the user didn't
list) before writing anything; ask the user only when reading can't
settle it, and flag whatever you assume.

For a Loose Script, copy the input files into the Working Folder now
(step 1.2).

Done when every name the scripts use is accounted for: defined in the
scripts, resolved with the user, or assumed to exist and flagged.

## 3. Write the Generated Files

Following `references/conversion.md`, write:

- one step script per Step (`scripts/<step>.py`), each taking its files
  from the `snakemake` object (`snakemake.input`, `snakemake.output`,
  `snakemake.params`, `snakemake.wildcards`, `snakemake.log`) instead of
  the literals the scripts used;
- the Pipeline script (`Snakefile`), wiring Steps as rules with honest
  `input:`/`output:` — every file a step reads is a declared input, no
  exceptions (a hidden read is exactly what the Invalidation Check
  catches);
- the **Step Map**.

## 4. Check

Ask the user which check to run, unless they've already said. The
matching test runs their code, so it's their call. Explain what each
one does in plain words:

- **Run and compare** (the Equivalence Check): runs the scripts and the
  Pipeline in a throwaway copy of the project folder, compares their
  written files, then deletes the copy. Nothing in the user's own
  folder is run or changed. If they match, it then changes each input
  data file in turn (up to 10, in fresh copies) and checks that the
  Pipeline reruns the rules whose script-side outputs change. That
  catches inputs the Pipeline doesn't track. This runs the scripts once
  more per input: for slow scripts, offer `--skip-invalidation` or a
  lower `--max-inputs`. Mark it recommended, unless the scripts reach
  external systems (databases, APIs, credentials, sending email) or the
  user has said they're slow: then recommend the other option and say
  why.
- **Only validate the files** (the Static Check): checks that the
  Generated Files parse and form a valid Pipeline (a Snakemake dry-run
  in a throwaway copy), and runs none of the Pipeline's rules. The
  report says Equivalence is unverified.

Mention what you already know will limit the run, such as a package the
scripts import that isn't installed. Never mention the size of files
the scripts don't use.

```
<chosen python> <skill folder>/scripts/check.py --project <project> --scripts a.py,b.ipynb \
        [--snakefile Snakefile_<name>] [--scripts-dir scripts_<name>] \
        [--mode static] [--skip-invalidation] [--max-inputs N] [--allow-large] \
        --out <temp folder>/result.json
```

Read `result.json` and act on its `status`:

- **`equivalent`** or **`static_pass`**: go to step 5. If `result.json`
  has a `script_failure`, the Source Scripts failed to run on their
  own, at the script and line it names, so the check fell back to the
  Static Check. Equivalence is unverified, and the rules with
  `after_failure: true` come from code that never ran. Before step 5,
  resolve the failing name if the message is a name/module not found.
- **`not_equivalent`** or **`static_fail`**: read each failing rule's
  `detail`, each mismatching file and `errors`, fix the Generated
  Files, and run the check again. Stop after **3 runs** in total and go
  to step 5 with what you have.
  - A mismatch saying the same output file differs usually means a
    step script still reads/writes the literal path from the Source
    Script instead of `snakemake.input`/`output`, or a Handoff File was
    collapsed into a variable (see `references/flow.md`).
  - An invalidation mismatch ("Hidden dependency") names the input
    file: changing it changes the scripts' outputs but the Pipeline
    does not rerun the rule that reads it. A step script reads the file
    itself, by literal path. Declare it as that rule's `input:` and
    read it via `snakemake.input[...]`.
  - `outdated_after_build` (when reported) means the Pipeline is out of
    date right after being built: it changes its own inputs, usually by
    overwriting a file it reads.
- Inputs the Invalidation Check couldn't change (`not_tested`: `.xlsx`,
  binary files) or didn't reach (`invalidation.not_tested`, past
  `--max-inputs`) stay unverified for tracking. Say so in the report.
- `display_errors` lists display-only lines (a bare name, a table, a
  plot shown to screen, a leftover `print`) that failed while the
  scripts ran. The check skipped them, because they change nothing
  later code sees. Report each one: rendering the notebook would stop
  at that line.
- **`not_checked`**: Snakemake isn't importable in the chosen Python, so
  no check could run. This is not a fault in the Conversion: don't
  change the Generated Files for it. Name what's missing and go to
  step 5.
- **`error`**: the Pipeline failed to build, or a Source Script wasn't
  found. Treat a build failure like `not_equivalent`: `failed_rules`
  names each rule that errored, with its message.
- **`needs_confirmation`**: tell the user the copy size. Re-run with
  `--allow-large` or `--mode static`, as they choose.

## 5. Report

Write the Conversion Report following `references/report.md`, and give
the user a short summary in chat: the status, the number of rules and
their results, the lines dropped, and anything left unverified.

Then open the Pipeline's graph on the board, whatever the check's
status (only if snakeboard is importable in the chosen Python; if it
isn't, mention it in one line and carry on):

```
<chosen python> -m snakeboard --workflow <project> --port 8765
```

Run it as a long-lived background process, then give the user
`http://127.0.0.1:8765` and say the board follows the Pipeline. If the
board can't start (port busy, snakeboard missing), mention it in one
line and carry on.

Done when every dropped or changed line, every Unresolved Name
decision and every rule's check result appears in the report, and the
board has been opened (or its absence noted).

## 6. Enhancement wizard

Only after `equivalent` or `static_pass`, and never when unchecked or
`not_checked`: offer Enhancements, one at a time, following
`references/enhancements.md`. The user can decline them all, in which
case the work is complete. If any Enhancement was kept, the Pipeline
script changed: re-run the check once (step 4) so the final graph the
user sees is the checked one.
