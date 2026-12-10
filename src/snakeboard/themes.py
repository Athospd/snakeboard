"""Board themes: the picker list, the palettes, and how each becomes a
Shiny `Theme` (issue #14 — targetsboard's theme feature, brought back).

Two layers, exactly as upstream (`R/theme.R`):

- The **page** (sidebar, inputs, previews): a Bootstrap 5 theme. Built
  with Shiny's own `ui.Theme` — Bootswatch presets are Shiny's bundled
  presets; palette themes are `add_defaults` Sass variables compiled by
  Shiny's sass pipeline, the Python counterpart of bslib's `bs_theme()`.
- The **graph widget**: colours derived from the page theme's `--bs-*`
  variables into `--tb-theme-*` custom properties (`PRESET_RULES`
  below, the measured `color-mix` recipes from upstream), which the
  vendored bundle already reads. The default board theme sets none:
  the widget's own token defaults (the beige canvas) stand.

Catalogue, grouped as upstream's picker: the board's own look
("Snakeboard" — Shiny's default styling, as the board shipped), its
own palette themes ("Flow"), editor-theme palettes, and a
contrast-vetted Bootswatch subset. Dark-only themes (no light
variant) force dark mode.

Selection precedence (upstream semantics): an explicit pick
(`?theme=` in the URL, set by the picker) wins for the session; else
a launcher-forced theme (`--theme` / `$SNAKEBOARD_THEME`); else the
browser-remembered pick (applied by `www/themes.js` redirecting to
`?theme=`); else the default.
"""
from shiny import ui

BOARD_THEME = "Snakeboard"

# Palette data translated from targetsboard's R/theme.R
# (board_own_palettes + board_palettes). Roles per mode: bg, fg,
# surface, border, muted, primary, success, info, warning, danger,
# and optionally link (a Sass shade/tint expression, computed here),
# emphasis_tint (dark only), code_font (beside light/dark).
PALETTES = {
    "Flow": {
        "light": {
            "bg": "#ffffff", "fg": "#0f172a", "surface": "#f1f5f9",
            "border": "#e2e8f0", "muted": "#64748b", "primary": "#ff0073",
            "success": "#00a544", "info": "#3080ff", "warning": "#fe6e00",
            "danger": "#fb2c36", "link": ("shade", "#ff0073", 20),
        },
        "dark": {
            "bg": "#111111", "fg": "#ffffff", "surface": "#171717",
            "border": "#333333", "muted": "#97a3b4", "primary": "#ff0073",
            "success": "#05df72", "info": "#54a2ff", "warning": "#ff8b1a",
            "danger": "#ff6568",
        },
    },
    "Catppuccin": {
        "light": {
            "bg": "#eff1f5", "fg": "#4c4f69", "surface": "#e6e9ef",
            "border": "#ccd0da", "muted": "#6c6f85", "primary": "#1e66f5",
            "success": "#40a02b", "info": "#209fb5", "warning": "#df8e1d",
            "danger": "#d20f39",
        },
        "dark": {
            "bg": "#1e1e2e", "fg": "#cdd6f4", "surface": "#181825",
            "border": "#45475a", "muted": "#a6adc8", "primary": "#89b4fa",
            "success": "#a6e3a1", "info": "#74c7ec", "warning": "#f9e2af",
            "danger": "#f38ba8",
        },
    },
    "Tokyo Night": {
        "light": {
            "bg": "#e6e7ed", "fg": "#343b58", "surface": "#d6d8df",
            "muted": "#707280", "primary": "#2959aa", "success": "#385f0d",
            "info": "#006c86", "warning": "#8f5e15", "danger": "#8c4351",
        },
        "dark": {
            "bg": "#1a1b26", "fg": "#c0caf5", "surface": "#16161e",
            "border": "#414868", "muted": "#9aa5ce", "primary": "#7aa2f7",
            "success": "#9ece6a", "info": "#7dcfff", "warning": "#e0af68",
            "danger": "#f7768e",
        },
    },
    "Nord": {
        "light": {
            "bg": "#eceff4", "fg": "#2e3440", "surface": "#e5e9f0",
            "border": "#d8dee9", "muted": "#4c566a", "primary": "#5e81ac",
            "success": "#a3be8c", "info": "#88c0d0", "warning": "#ebcb8b",
            "danger": "#bf616a", "link": ("shade", "#5e81ac", 25),
        },
        "dark": {
            "bg": "#2e3440", "fg": "#eceff4", "surface": "#3b4252",
            "border": "#4c566a", "muted": "#d8dee9", "primary": "#88c0d0",
            "success": "#a3be8c", "info": "#8fbcbb", "warning": "#ebcb8b",
            "danger": "#bf616a",
        },
    },
    "Gruvbox": {
        "light": {
            "bg": "#fbf1c7", "fg": "#3c3836", "surface": "#f2e5bc",
            "border": "#d5c4a1", "muted": "#7c6f64", "primary": "#076678",
            "success": "#79740e", "info": "#427b58", "warning": "#b57614",
            "danger": "#9d0006",
        },
        "dark": {
            "bg": "#282828", "fg": "#ebdbb2", "surface": "#32302f",
            "border": "#504945", "muted": "#a89984", "primary": "#83a598",
            "success": "#b8bb26", "info": "#8ec07c", "warning": "#fabd2f",
            "danger": "#fb4934",
        },
    },
    "Solarized": {
        "light": {
            "bg": "#fdf6e3", "fg": "#586e75", "surface": "#eee8d5",
            "border": "#ddd6c1", "muted": "#657b83", "primary": "#268bd2",
            "success": "#859900", "info": "#2aa198", "warning": "#b58900",
            "danger": "#dc322f", "link": ("shade", "#268bd2", 25),
        },
        "dark": {
            "bg": "#002b36", "fg": "#93a1a1", "surface": "#073642",
            "border": "#586e75", "muted": "#839496", "primary": "#268bd2",
            "success": "#859900", "info": "#2aa198", "warning": "#b58900",
            "danger": "#dc322f", "link": ("tint", "#268bd2", 25),
            "emphasis_tint": 40,
        },
    },
    "GitHub": {
        "light": {
            "bg": "#ffffff", "fg": "#1f2328", "surface": "#f6f8fa",
            "border": "#d0d7de", "muted": "#656d76", "primary": "#0969da",
            "success": "#1a7f37", "info": "#8250df", "warning": "#9a6700",
            "danger": "#cf222e",
        },
        "dark": {
            "bg": "#0d1117", "fg": "#e6edf3", "surface": "#161b22",
            "border": "#30363d", "muted": "#7d8590", "primary": "#2f81f7",
            "success": "#3fb950", "info": "#a371f7", "warning": "#d29922",
            "danger": "#f85149",
        },
        "code_font": 'ui-monospace, SFMono-Regular, "SF Mono", Menlo, '
                     'Consolas, "Liberation Mono", monospace',
    },
    "Glow Night": {
        "dark": {
            "bg": "#070425", "fg": "#58c4c4", "surface": "#0d0935",
            "border": "#484291", "muted": "#65737e", "primary": "#e4097e",
            "success": "#c3e88d", "info": "#89ddff", "warning": "#ffcb6b",
            "danger": "#ff5370", "link": "#ff068b", "emphasis_tint": 25,
        },
    },
    "2077": {
        "dark": {
            "bg": "#030d22", "fg": "#fdfeff", "surface": "#0a0631",
            "border": "#150f53", "muted": "#a6aab2", "primary": "#0ef3ff",
            "success": "#06ad00", "info": "#af21e7", "warning": "#ffd400",
            "danger": "#ee1682", "link": "#ff2e97", "emphasis_tint": 25,
        },
    },
}

OWN_THEMES = ["Flow"]
EDITOR_THEMES = ["Catppuccin", "Tokyo Night", "Nord", "Gruvbox",
                 "Solarized", "GitHub", "Glow Night", "2077"]
BOOTSWATCH_PRESETS = ["cosmo", "darkly", "minty", "pulse", "vapor"]
DARK_ONLY_BOOTSWATCH = {"darkly", "vapor"}

ACCENTS = ["primary", "success", "info", "warning", "danger"]


def _mix(hex_color, other_hex, pct):
    """`pct`% of hex_color mixed toward other_hex, as a hex string."""
    def rgb(h):
        h = h.lstrip("#")
        return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))
    a, b = rgb(hex_color), rgb(other_hex)
    # half-up, like Sass's rounding (Python's round() ties to even)
    out = [int(x + (y - x) * pct / 100 + 0.5) for x, y in zip(a, b)]
    return "#" + "".join(f"{v:02x}" for v in out)


def _resolve_link(value):
    """A palette link entry -> hex: ('shade'|'tint', hex, pct) triples
    are Sass shade-color/tint-color; plain strings pass through."""
    if isinstance(value, tuple):
        kind, hex_color, pct = value
        return _mix(hex_color, "#000000" if kind == "shade" else "#ffffff", pct)
    return value


def theme_names():
    return ([BOARD_THEME] + OWN_THEMES + EDITOR_THEMES
            + [p.title() for p in BOOTSWATCH_PRESETS])


def check_theme(name):
    if name not in theme_names():
        raise ValueError(
            f"Unknown board theme: {name!r}. "
            f"Themes: {', '.join(theme_names())}")
    return name


def is_dark_only(name):
    check_theme(name)
    if name in PALETTES:
        return "light" not in PALETTES[name]
    if name.lower() in BOOTSWATCH_PRESETS:
        return name.lower() in DARK_ONLY_BOOTSWATCH
    return False


def theme_choices():
    """The picker's choices, grouped as upstream's: the board's own
    themes ungrouped first, then Editor themes and Bootswatch."""
    choices = {name: name for name in [BOARD_THEME] + OWN_THEMES}
    choices["Editor themes"] = {name: name for name in EDITOR_THEMES}
    choices["Bootswatch"] = {p.title(): p.title() for p in BOOTSWATCH_PRESETS}
    return choices


def resolve_theme(forced=None, queried=None):
    """Effective theme name: an explicit pick (?theme=) wins for the
    session, else the launcher-forced theme, else the default. (The
    browser-remembered pick arrives here as a ?theme= redirect from
    www/themes.js, unless a theme was forced.)"""
    name = queried or forced or BOARD_THEME
    return check_theme(name)


# The widget's theme colours, derived from the page theme's --bs-*
# variables. Translated from targetsboard's preset_rules (R/theme.R):
# the mixes are upstream's measured recipes, contrast-checked there
# in every theme and mode.
PRESET_RULES = """
:root {
  --tb-theme-canvas-bg: color-mix(in srgb, var(--bs-body-bg) 92%, var(--bs-primary));
  --tb-theme-canvas-marks: color-mix(in srgb, var(--bs-body-color) 35%, transparent);
  --tb-theme-minimap-bg: var(--bs-body-bg);
  --tb-theme-minimap-mask: color-mix(in srgb, var(--bs-body-color) 12%, transparent);
  --tb-theme-status-uptodate: color-mix(in srgb, var(--bs-success) 15%, var(--bs-success-bg-subtle));
  --tb-theme-status-uptodate-text: color-mix(in srgb, var(--bs-success-text-emphasis) 75%, var(--bs-emphasis-color));
  --tb-theme-status-uptodate-border: var(--tb-theme-status-uptodate-text);
  --tb-theme-status-outdated: color-mix(in srgb, var(--bs-info) 15%, var(--bs-info-bg-subtle));
  --tb-theme-status-outdated-text: color-mix(in srgb, var(--bs-info-text-emphasis) 75%, var(--bs-emphasis-color));
  --tb-theme-status-outdated-border: var(--tb-theme-status-outdated-text);
  --tb-theme-status-errored: color-mix(in srgb, var(--bs-danger) 15%, var(--bs-danger-bg-subtle));
  --tb-theme-status-errored-text: color-mix(in srgb, var(--bs-danger-text-emphasis) 75%, var(--bs-emphasis-color));
  --tb-theme-status-errored-border: var(--tb-theme-status-errored-text);
  --tb-theme-status-running: color-mix(in srgb, var(--bs-warning) 15%, var(--bs-warning-bg-subtle));
  --tb-theme-status-running-text: color-mix(in srgb, var(--bs-warning-text-emphasis) 75%, var(--bs-emphasis-color));
  --tb-theme-status-running-border: var(--tb-theme-status-running-text);
  --tb-theme-spinner: var(--tb-theme-status-running-text);
  --tb-theme-warning: var(--tb-theme-status-running);
  --tb-theme-warning-text: var(--tb-theme-status-running-text);
  --tb-theme-danger: var(--tb-theme-status-errored);
  --tb-theme-danger-text: var(--tb-theme-status-errored-text);
  --tb-theme-node-border: color-mix(in srgb, var(--bs-body-color) 80%, var(--bs-body-bg));
  --tb-theme-handle: var(--tb-theme-node-border);
  --tb-theme-handle-border: var(--bs-body-bg);
  --tb-theme-edge: color-mix(in srgb, var(--bs-body-color) 80%, var(--bs-body-bg));
  --tb-theme-edge-selected: var(--bs-emphasis-color);
  --tb-theme-edge-running: var(--tb-theme-status-running-text);
  --tb-theme-edge-running-selected: var(--bs-emphasis-color);
  --tb-theme-focus-ring: color-mix(in srgb, var(--bs-primary) 50%, var(--bs-emphasis-color));
  --tb-theme-node-selected-border: var(--tb-theme-focus-ring);
  --tb-theme-selection-bg: color-mix(in srgb, var(--tb-theme-focus-ring) 10%, transparent);
  --tb-theme-selection-border: var(--tb-theme-focus-ring);
  --tb-theme-controls-bg: var(--bs-body-bg);
  --tb-theme-controls-bg-hover: var(--bs-tertiary-bg);
  --tb-theme-controls-color: var(--bs-body-color);
  --tb-theme-controls-color-hover: var(--bs-emphasis-color);
  --tb-theme-controls-border: var(--bs-border-color);
}
"""


def _palette_sass_vars(palette):
    """A palette -> Shiny Theme Sass variables, mirroring upstream's
    palette_theme(): light colours as the theme's, dark colours as
    Bootstrap 5.3's *-dark variables, dark accents' emphasis (tinted
    where the palette asks), `link` resolved from shade/tint."""
    dark = palette["dark"]
    light = palette.get("light")
    if light is None:
        # dark-only: the light mode is never shown; keep Bootstrap's
        # own greys with the dark accents (upstream's fallback)
        light = {"bg": "#ffffff", "fg": "#212529", "surface": "#f8f9fa",
                 "muted": "#6c757d",
                 **{a: dark[a] for a in ACCENTS}}
    emphasis_dark = {}
    for a in ACCENTS:
        value = dark[a]
        if "emphasis_tint" in dark:
            value = _mix(value, "#ffffff", dark["emphasis_tint"])
        emphasis_dark[f"{a}-text-emphasis-dark"] = value
    variables = {
        "body-bg": light["bg"],
        "min-contrast-ratio": 4.5,
        "body-color": light["fg"],
        "body-secondary-color": light["muted"],
        "body-secondary-bg": light["surface"],
        "body-tertiary-bg": light["surface"],
        "body-bg-dark": dark["bg"],
        "body-color-dark": dark["fg"],
        "body-emphasis-color-dark": dark["fg"],
        "body-secondary-color-dark": dark["muted"],
        "body-secondary-bg-dark": dark["surface"],
        "body-tertiary-bg-dark": dark["surface"],
        "link-color-dark": _resolve_link(dark["link"]) if "link" in dark
                           else dark["primary"],
        "link-hover-color-dark": dark["fg"],
        **emphasis_dark,
    }
    if "border" in light:
        variables["border-color"] = light["border"]
    if "link" in light:
        variables["link-color"] = _resolve_link(light["link"])
    if "border" in dark:
        variables["border-color-dark"] = dark["border"]
    if "code_font" in palette:
        variables["font-family-monospace"] = palette["code_font"]
    for a in ACCENTS:
        variables[a] = light[a]
    return variables


def _dark_accents_block(palette):
    """The dark-mode accent overrides as CSS rules: Shiny compiles
    accents for light mode only, so dark mode's --bs-<accent> vars are
    set here (upstream's dark_accents block)."""
    dark = palette["dark"]
    lines = []
    for a in ACCENTS:
        h = dark[a].lstrip("#")
        rgb = ", ".join(str(int(h[i:i + 2], 16)) for i in (0, 2, 4))
        lines.append(f"  --bs-{a}: {dark[a]};")
        lines.append(f"  --bs-{a}-rgb: {rgb};")
    return '[data-bs-theme="dark"] {\n' + "\n".join(lines) + "\n}\n"


def shiny_theme(name):
    """The Shiny Theme for a catalogue name, ready for `theme=`.

    Non-default themes get a unique dependency `name`: without it,
    every palette theme's CSS dependency is named
    `shiny-theme-shiny`, collides with the page's built-in Shiny theme
    dependency of the same name, and is deduped away (the page keeps
    the default colours)."""
    check_theme(name)
    if name == BOARD_THEME:
        return ui.Theme()
    dep_name = "snakeboard-" + name.lower().replace(" ", "-")
    if name.lower() in BOOTSWATCH_PRESETS:
        return (ui.Theme(preset=name.lower(), name=dep_name)
                .add_defaults(**{"min-contrast-ratio": 4.5})
                .add_rules(PRESET_RULES))
    palette = PALETTES[name]
    return (ui.Theme(name=dep_name)
            .add_defaults(**_palette_sass_vars(palette))
            .add_rules(PRESET_RULES, _dark_accents_block(palette)))
