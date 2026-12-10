# Review checklist

For every review of a snakeboard change, by a person or by an agent.
It holds what a reviewer without the project's history misses — most
of it learned the hard way (the replay slider's mount event, the
anywidget init errors on pane transitions, the `--until` trap).
Check each line that the change touches; say which ones you checked.

Adapted from targetsboard's `REVIEW.md`, whose sections this mirrors.

## Shiny reactivity

- [ ] **No redraw on a timer or poll.** A `render.ui` that a timer or
  the poller invalidates rebuilds its HTML and flickers. Update in
  place instead (a custom message, `send_input_message`, an output of
  its own), as `send_statuses`/`redraw` in `app.py` do.
- [ ] **Reads that re-render.** Every reactive a render reads makes
  it run again: `state()`, `ticks()`, the poller's results. Read
  only what the output shows; isolate the rest, or split the output.
- [ ] **Equal values aren't sent again.** A reactive set to the same
  value, or a message with the same payload, still costs a render or
  a round trip (see the `board_key` guard in `_follow_files`).
- [ ] **No render loop with an input.** A `render.ui` that builds an
  input it also reads (a slider it recreates, a select it re-creates)
  loops or fights the user's drag; use `update_*()` and guard mount
  events (the replay slider's first fire).
- [ ] **Hidden outputs.** Shiny doesn't render an output in a hidden
  tab, panel or `display: none` block. An output that must fill while
  hidden needs its suspension lifted; a browser test must look at
  the pane it depends on first.

## Cost on render paths

- [ ] **No DAG fetch on a click.** No `dagapi.fetch()` /
  `graph.board_state()` when a preview opens, a rule is focused or a
  tab changes. Reuse the poller's `state()` and its `jobs_info`
  cache, or compute on demand once and cache.
- [ ] **The poller stays lean.** In-process (`dagapi`) and only when
  the file key moves; nothing new that blocks the session or spawns
  a subprocess per refresh (the `--via-cli` path is the fallback,
  not the model).
- [ ] **The canvas on large workflows.** Code that runs on every
  render of the widget (every status tick) keeps unchanged nodes and
  edges as the same objects; `only_render_visible` beyond 100 rules.

## Intended behaviour

- [ ] **Focus is the direct neighbours**, as the widget highlights
  them, not the whole lineage. The lineage is a menu action.
- [ ] **Statuses and their colours** come from the `--tb-status-*`
  tokens, so every theme and the legend follow.
- [ ] **The board only looks by default**; a control that runs,
  deletes or unlocks says what it does (Stop kills the job tree and
  unlocks — the button's tooltip/docs say so).
- [ ] **`snakeboard` with no arguments just works** in a folder with
  a `Snakefile`, like `tar_watch()`.

## Project rules

- [ ] Unit and browser tests stay green (CI: 3.11/3.12 + browser).
- [ ] **Lean dependencies**: snakemake (pinned 9.x), shiny and
  htmltools, or our own code, before a new hard dependency;
  anything optional goes in an extra (`preview`, `test`).
- [ ] **UI labels in plain text** ("Run all", "Details / value /
  problem"); snake_case is for ids and values only.
- [ ] **Media off main**: videos and large images go on the `media`
  branch (`demo/`); frames/GIFs/mp4s are never committed on `main`.
- [ ] **The vendored front-end bundle is frozen**
  (`docs/FRONTEND_CONTRACT.md`, ADR 0006 upstream): a bundle change
  goes through the revendor process with hashes, never a quiet
  edit of `www/`.
- [ ] **CHANGELOG** has an entry under `## Unreleased`, not under a
  released version.

## Tests

- [ ] A test that fails before the change and passes after it.
- [ ] **Browser tests run the installed package**: non-editable
  install (CI does `pip install .`), never a checkout on `PYTHONPATH`
  or an editable install (Snakemake wouldn't find the logger plugin).
- [ ] A UI change is looked at in light and dark mode.
