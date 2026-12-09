# The front-end contract, and the vendored bundle

snakeboard's front end is the React Flow widget shared with the R board.
The contract between the widget and any host is frozen by **ADR 0006 in
the R board's repository** (linked from the README); this page is the
working copy for this package: what the host must do, and exactly which
bundle it is doing it with.

One naming note: the `targetsboard:` message prefix, the
`class="targetsboard"` container and the R sender function names below
are the frozen wire protocol of the shared widget — identifiers, not
branding. Renaming them would change the widget itself, which is exactly
what the contract forbids without an ADR amendment. Everything this
package owns — distribution, package, commands, environment variables,
files — is named `snakeboard`.

## On the page: markup and scripts

- **Scripts, in order:** core-js 2.5.3 `shim.min.js` → React 18.2.0
  `react.min.js` and `react-dom.min.js` → reactR `react-tools.js` →
  the widget bundle (`snakeboard.js` here).
- **Markup:**

  ```html
  <div id="<id>" class="targetsboard" style="height: 100%"></div>
  <script id="<id>_value" type="application/json">0</script>
  <script id="<id>_configuration" type="application/json">{configuration}</script>
  ```

## The configuration

The same object for the first draw and every redraw:

```
{ id, height, width, background_color, background_marks_color,
  nodes: [{ id, position: {x, y}, type, deletable: false,
            data: { label, level, description, target_type, target_status, warning } }],
  edges: [{ id, source, target, deletable: false }],
  options: { color_mode, minimap, controls, background, edge_type, only_render_visible,
             node_actions, toolbar_actions, node_group_actions, toolbar_group_actions,
             download_image },
  layout?: { direction, viewport, positions } }
```

- `type` is one of `uptodate | outdated | running | errored`; it sets the colour.
- `target_status` is the host's own word, kept as is (this host sends the
  same four words).
- `target_type: "pattern"` marks a node that shows branch counts. Here a
  rule with more than one output file is a pattern; its planned jobs are
  the branches.

## Host → widget

| Message | Payload | R sender |
|---|---|---|
| input message to `<id>` | `{value: 0, configuration}`: redraw | `update_targetsboard()` |
| `targetsboard:status` | `{id, nodes: [{id, type, target_status}], warnings?: [ids], branches?: {node: {total, done, errored}}}`. Only the listed nodes change. `branches: {}` clears all counts. | `update_targetsboard_status()` |
| `targetsboard:options` | `{id, options: {only the changed ones}}` | `update_targetsboard_options()` |
| `targetsboard:command` | `{id, command: "focus", node?}`; `"select", nodes`; `"fit_view", nodes?, padding, duration, max_zoom`; `"export_image", format: "png" or "svg"`; `"unfold", pattern?, branches?, more?` (no pattern folds) | `update_targetsboard_focus()`, `update_targetsboard_selection()`, `targetsboard_fit_view()`, `targetsboard_export_image()`, the R board's unfold observer |

Unfold (snakeboard, step 7): the widget's own *Branches* toolbar button
on a pattern node reports `{action: "unfold", node, nodes}` through the
usual node-action input (Escape/canvas-click reports `"fold"`); the
host answers with the `unfold` command carrying
`branches: [{name, position, status, label?}]` (status a node type,
position the branch's 1-based index in the pattern's job order) and
`more`, the count past the cap. No widget change was needed — the
bundle already spoke this; only this host-side usage is new.

Two host-side facts the contract does not state but the widget implies,
both found by the spike: layout is client-side (send `{x: 0, y: 0}` and a
`level`); and redraws keep live colours, so when a run ends the host sends
every node's settled status, or rules a Stop interrupted stay "running".

## Widget → host (inputs)

| Input | Value |
|---|---|
| `<id>_focused_node` | id or null |
| `<id>_selected_nodes` | [ids] or null |
| `<id>_double_clicked_node` | id (event) |
| `<id>_context_node` | id (event) |
| `<id>_node_action` | `{action, node, nodes}` (event) |
| `<id>_running_nodes` | [ids] the widget currently draws as running |
| `<id>_layout` | `{direction, viewport, positions: {id: {x, y}}}` |
| `<id>_viewport` | `{x, y, zoom}` after each pan or zoom |
| `<id>_image` | `{format, data_url}` or `{format, error}`, in answer to `export_image` |
| `<id>_branch_click` | `{pattern, position}` (event): a branch of the unfolded pattern |

## The vendored bundle

Vendoring is the interim step ADR 0006 allows until both boards need a
widget change (then: an npm package). Refresh it with
`python tools/vendor_frontend.py --bundle <bundle.js> --react <dir>`
and update this table and `BUNDLE_VERSION` in `src/snakeboard/app.py`
in the same commit.

Pinned for snakeboard 0.1.0:

- `snakeboard.js`: the R board's built bundle
  (`inst/htmlwidgets/targetsboard.js` in its repository) at commit
  `06c4714266eafe028ef22d791e2e941ec640a9e4` (just after its 0.5.1
  release; bundle version `0.5.1.9000`), vendored here under this
  package's name.
- The other four: the copies the 2026-11-22 spike ran with — React 18.2.0,
  core-js 2.5.3 `shim.min.js`, reactR 2.0.0 `react-tools.js`.

| file | sha256 | bytes |
|---|---|---|
| `react-dom.min.js` | `d8c7d6c3aeaf849d2e9b44579ca424de4b004d3d9c3eaa05c76c19decdf5987b` | 132149 |
| `react-tools.js` | `88d9f48f120aaa9f21add6ab534e6538c80937279ed523c8f3710ddc63b92504` | 2973 |
| `react.min.js` | `da97c5bf7fd0da10770d5beaf06646f46c9a700f1d93771abc03e8bc384b0657` | 10768 |
| `shim.min.js` | `a0f0745004722131994044a5bc4394045e2485c00f5f2e8a142c07de30a1e44b` | 87946 |
| `snakeboard.js` | `1a28ec63e5f392f5968d0559e54abdc201e988e96313f19750cffd883f6931aa` | 401391 |

`snakeboard.js.LICENSE.txt` (the bundle's own license notices) is
vendored alongside it.
