# snakeboard (the skill)

Work on a Snakemake workflow next to snakeboard: read what the board
shows with `snakeboard state`, explain and reproduce a failed rule,
run safely, find/open the board, and drive it in Chrome with the
Chrome DevTools MCP tools. Invoke it by typing `/snakeboard`, or
automatically whenever you mention the board or ask why a rule in a
`Snakefile` folder failed or will rerun.

Install as a Claude Code plugin:

```sh
claude plugin install snakeboard --marketplace Athospd/snakeboard
```

or copy `skills/snakeboard/` into your skills directory
(`~/.claude/skills/`).

The skill stands on the `snakeboard state` read API
(`src/snakeboard/state.py`): rules and statuses, the specific rerun
reasons, problems with reproduce commands, the recorded last run, and
the open board's URL/pid/liveness from `.snakeboard/board.json`. Its
browser layer is
[chrome-devtools-mcp](https://github.com/ChromeDevTools/chrome-devtools-mcp)
(navigate/snapshot/click/screenshot/console) when available, with its
CLI as fallback. Gotchas live in `references/snakemake-gotchas.md`
(the `--until` provenance trap, `-q` silencing logger plugins, POSIX
console capture, non-editable plugin discovery, checkpoints).

For turning plain scripts *into* a pipeline, see the sibling
[`snakemakefy`](../snakemakefy/README.md) skill. Skill evaluations
(with-skill vs without) are sketched in `../../dev/skill-evals/`.
