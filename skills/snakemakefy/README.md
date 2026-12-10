# snakemakefy

Turn an existing Python script sequence (`.py` files and/or Python
notebooks, listed in run order) into an equivalent Snakemake pipeline —
a `Snakefile` plus per-step scripts — and *prove* equivalence by
running both sides and comparing, with an invalidation check that
perturbs inputs. The Snakemake analogue of
[targetfy](https://github.com/Athospd/targetsboard) (the `{targets}`
conversion skill); this folder is the skill itself.

## Using it

`snakemakefy` is a Claude Code skill. Install this repository's skills
folder as your skills directory (or copy `skills/snakemakefy/` into
`~/.claude/skills/`), then invoke it in a project folder:

> snakemakefy `01_clean.py`, `02_sum.py`

It writes only Generated Files (`Snakefile`, `scripts/`, a Step Map and
a Conversion Report) next to your scripts, leaves every existing file
untouched, and ends with a Conversion Report and — if snakeboard is
installed — the Pipeline open on the board.

## What it guarantees

- **Checked, not asserted.** `scripts/check.py` runs the original
  sequence and the generated Pipeline in throwaway copies and compares
  every written file; then it perturbs each input in turn and verifies
  the Pipeline reruns exactly what the scripts would change (catching
  untracked, hidden inputs). `--mode static` validates without running;
  `not_checked` is a reported status when Snakemake isn't available.
- **Your files are untouched.** Only the Generated Files (names in
  `SKILL.md`'s preflight table) plus a Working-Folder copy for loose
  scripts are ever written.
- **Read, don't run, first.** `scripts/read.py` scans the Sequence
  (AST for `.py`, cells for notebooks) and reports reassigned
  variables, in-place file overwrites, stateful loops and unresolved
  names before anything is written.

Layout: `SKILL.md` (the procedure), `GLOSSARY.md`, `references/`
(conversion, flow, notebooks, report, enhancements), `scripts/`
(`read.py`, `check.py`). Tests and fixture conversions live in the
snakeboard repo's `tests/test_snakemakefy.py` and
`tests/fixtures/snakemakefy/` (`basic/` is a committed example
conversion; `hidden/` is the deliberately broken one the checker
catches).
