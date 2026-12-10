# Contributing to snakeboard

One issue, one branch, one PR (see the [PR template](https://github.com/Athospd/snakeboard/blob/main/.github/pull_request_template.md));
reviews use the checklist in [`REVIEW.md`](https://github.com/Athospd/snakeboard/blob/main/.github/REVIEW.md). Branch names:
`feat/…`, `fix/…`, `docs/…`, `chore/…`, `release/x.y.z`. Merges are
merge commits. Add a `CHANGELOG.md` entry under `## Unreleased` with
every change.

Layout:

- `src/snakeboard/` — the board.
  - `app.py`: the Shiny app (page, server, runner).
  - `graph.py` + `dagapi.py`: reading the workflow. **All**
    Snakemake-internal-API use is confined to `dagapi.py`;
    everything else reads its results.
  - `events.py`: folding logger-plugin events into statuses.
  - `recorder.py`: run records (`.snakeboard/runs.jsonl`).
  - `previews.py`: output-file readers for the value pane.
  - `state.py`: `snakeboard state`, the board's view from any process.
  - `timeline.py`: last run's bars + replay statuses.
  - `themes.py`: the theme catalogue and Shiny `Theme` building.
  - `snakemake_logger_plugin_snakeboard/`: the logger plugin
    Snakemake discovers (`--logger snakeboard`).
- `www/` (inside the package): the **vendored** React front-end
  bundle, shared byte-exact with the R board. Frozen contract:
  `docs/FRONTEND_CONTRACT.md` (upstream ADR 0006). Don't edit it
  casually; changes go through the revendor process there.
- `examples/`: runnable workflows (each covered by
  `tests/test_examples_port.py`); `demo/`: recorded takes (GIFs/mp4
  live on the `media` branch, never on `main`).
- `skills/`: the `/snakeboard` and `snakemakefy` Claude Code skills,
  distributed through `.claude-plugin/marketplace.json`.
  `dev/skill-evals/`: hand-run skill scenarios.

Tests:

```sh
pip install .                  # non-editable, on purpose (plugin discovery)
python -m unittest discover -s tests
pip install ".[test]"          # + Playwright/Pillow for the browser checks
python -m playwright install chromium   # once, locally
python tests/browser_check.py  # scenarios A-H against the installed board
python demo/gif.py readme      # rebuild a demo take (see demo/README.md)
```

Install non-editable for anything that runs Snakemake with
`--logger snakeboard`: Snakemake 9 finds logger plugins by scanning
installed top-level packages, so an editable install is invisible
to it.
