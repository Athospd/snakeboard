# Enhancements

Offer these only after `equivalent` or `static_pass`, one at a time,
plain words, and stop when the user declines. They are upgrades the
Conversion deliberately did not assume: each changes the Generated
Files, so after keeping any of them, re-run the check once (SKILL.md
step 6).

1. **Wildcard split.** A Step kept whole because its loop shape was
   unclear, where reading now shows per-item files: offer turning it
   into a wildcard rule with `expand` downstream. Name the rule and
   the files gained.
2. **Conda environments.** A Step that imports a heavy or
   version-pinned package: offer a `conda:` environment per such rule
   (`environment.yml` beside the Snakefile, created as a Generated
   File). Say what it costs (first run builds the env).
3. **Resources.** A Step that is CPU/memory hungry or that the scripts
   ran with a thread count (`n_jobs=`, `os.cpu_count()` used as a
   knob): offer `threads:`/`resources:` on the rule with the value the
   scripts used, so `--cores` means something.
4. **Shell rules.** A step script that is really one or two shell
   commands from the scripts (a `%%bash` cell, `os.system(...)`):
   offer converting it to a `shell:` rule, naming the commands.
5. **Params and config.** Magic numbers from the Source Scripts that
   the user tweaks (a factor, a threshold, a seed): offer moving them
   to `params:` (per rule) or a `config.yaml` read with
   `configfile:`, whichever the scripts' shape suits. Changing a
   param then shows as a rerun reason on the board.

Never offer an Enhancement that changes what the Pipeline computes.
If an Enhancement would, it is a new Conversion decision, not an
Enhancement: stop and ask as a fresh question.
