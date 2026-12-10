# Scenario evals for the snakeboard skill

`evals.json` lists the scenarios. Each one runs an agent twice on the
same prompt: with the skill (`skills/snakeboard/SKILL.md`) and without
it, each in its own copy of a fixture. The run is graded on its final
answer and the commands it ran. They're run by hand with the
skill-creator skill, not on CI. (Modelled on targetsboard's
`dev/skill-evals/`.)

## Fixtures

Each scenario's `fixture` is built from `examples/workflow` (six rules,
`forecast` fails on purpose). Build its state before copying it for a
run:

| Fixture | Build | State |
|---|---|---|
| `basic` | `snakemake --cores 1` (forecast errors) | `forecast` errored; everything else built |
| `fixed` | fix `forecast` (write its input to its output), then `snakemake --cores 1` | everything built |
| `fixed-board` | `fixed`, plus a board started in the background (`snakeboard --workflow <copy> --port <free>`, left running) | everything built; a board is open and recorded |
| `slow` | in each copy, start a board-started-style run in the background (`snakemake --cores 2 --keep-going --logger snakeboard`) just before the agent | a run is going (`slow` sleeps 4 s per job; start the agent immediately) |

Each agent gets the project folder, the prompt, and a Python with
snakeboard + Snakemake installed. It's told the user can't answer, so
a question ends its run, and it saves `answer.md` and `commands.md`.
Where Chrome DevTools MCP is part of the agent's toolset, note whether
it used `take_snapshot`/`click`/`take_screenshot` appropriately (the
board-open scenario covers this).

## Results

Fill in after the first hand-run round (with-skill vs without, per
scenario's assertions).
