# The front end is shared with targetsboard, under a frozen contract

Decided on 9 December 2026, first written as targetsboard's ADR 0006. "The R
board" is [targetsboard](https://github.com/Athospd/targetsboard).

A board for Snakemake is possible, and stays close to the R board. The spike of
22 November 2026
([`docs/design/snakemake-comparison.md`](https://github.com/Athospd/targetsboard/blob/main/docs/design/snakemake-comparison.md)
in the R board's repository) ran the R board's own
`targetsboard.js`, byte for byte, under Shiny for Python: the same markup,
the same messages, live statuses from a Snakemake logger plugin, statuses and
reasons between runs from `snakemake --summary`. So there is one front end and
one back end per tool: targetsboard keeps serving `targets`, and this Python
package, `snakeboard`, serves Snakemake.
Sharing the front end is what makes the second board cheap; the price is that
the widget's contract with its host is now public to two hosts, and this
decision freezes it.

The contract is the list in the spike's appendix (`snakemake-comparison.md`,
"The front end's contract"): the scripts and their order (core-js, React and
ReactDOM, reactR's `react-tools.js`, then `targetsboard.js`), the markup
(a `targetsboard` div plus the `<id>_value` and `<id>_configuration` JSON
tags), the configuration object (nodes with `type` one of `uptodate`,
`outdated`, `running`, `errored`, plus `label`, `level`, `description`,
`target_type`, `target_status`, `warning`; edges; options; optional layout),
the host-to-widget messages (an input message to redraw, and
`targetsboard:status`, `:options` and `:command`), and the widget-to-host
inputs a host may read (`<id>_focused_node`, `_selected_nodes`,
`_double_clicked_node`, `_context_node`, `_node_action`, `_running_nodes`,
`_layout`, `_viewport`, `_image`). What the statuses *mean*, what the panes
show and what an action does are host-side, not contract: the Snakemake host
maps a rule to a node and its jobs to branches, as the R board maps a pattern
to a node and its branches.

Changing the contract needs an amendment to this ADR and a check of both
hosts. The R board's repository stays the owner of `srcjs/`, the widget's
source; this ADR, kept here, is the record of the contract.
Until both boards need a widget change, this package vendors the
built bundle, pinned to a targetsboard release with its provenance recorded;
when a change is needed on both sides, the widget becomes a published npm
package that both packages depend on. This package has its own
releases (PyPI against Snakemake's), issues and CI: the release cadence of a
CRAN package must not gate a Snakemake board, nor its churn enter the R one.

## Considered Options

- **A long-lived branch, or a `python/` directory, in the R board's repository:**
  rejected. The port is a second product with its own releases, not work that
  merges back into the R package. A branch would diverge from `main`
  (CRAN fixes included) and could not be released cleanly; a directory there
  would couple two release cycles and two audiences to one set of issues.
- **Copy the widget into this repository and let the copies diverge:**
  rejected. Two front ends that look alike is two boards to maintain, and the
  contract stops being a contract.
- **Publish the widget as an npm package first:** deferred, not rejected.
  It is the right shape once both boards need widget changes, but publishing
  infrastructure before the Python back end exists would freeze the wrong
  things. Vendoring a pinned bundle is the proven path.
- **Serve Snakemake from the R package, by calling Python:** rejected.
  Every part of a Snakemake board is Python (the API, the logger plugin, the
  runner); one R process would add a language boundary for no gain, the
  mirror of why stage two's server stays in R (`stage-two` design).

## Consequences

- A widget change is now checked against two hosts. The contract's messages
  and inputs are covered by the R board's JavaScript tests, and a breaking
  change is a deliberate, recorded act rather than a refactor.
- The bundle exists twice for a while (shipped there, vendored here, pinned).
  The pin and its provenance are the control; the npm package retires the
  duplication.
- Snakemake's internal DAG API is this side's version of the wrapper problem in
  the R board's ADR 0002: whichever layer touches it stays small and tested here,
  and upgrades of Snakemake break that layer, not the contract.
- The "features borrowed from Snakemake" of
  [targetsboard#108](https://github.com/Athospd/targetsboard/issues/108) now have a concrete home:
  this decision, and this repository.
