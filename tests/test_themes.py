"""Board themes (snakeboard/themes.py, issue #14): catalogue, resolution
precedence, palette derivation, and the Shiny Theme each name builds.
Live switching (picker, dark mode, remembered pick) is exercised by
browser scenario F in tests/browser_check.py.
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from snakeboard import app as board_app  # noqa: E402
from snakeboard import themes  # noqa: E402


class TestCatalogue(unittest.TestCase):
    def test_names_groups_and_dark_only(self):
        names = themes.theme_names()
        self.assertEqual(names[0], "Snakeboard")
        self.assertEqual(names[1], "Flow")
        for expected in ("Catppuccin", "Nord", "GitHub", "Glow Night",
                         "2077", "Cosmo", "Darkly", "Minty", "Pulse",
                         "Vapor"):
            self.assertIn(expected, names)
        choices = themes.theme_choices()
        self.assertIn("Editor themes", choices)
        self.assertIn("Bootswatch", choices)
        self.assertEqual(choices["Editor themes"]["Nord"], "Nord")
        for dark_only in ("Glow Night", "2077", "Darkly", "Vapor"):
            self.assertTrue(themes.is_dark_only(dark_only), dark_only)
        for not_dark_only in ("Snakeboard", "Flow", "Nord", "Cosmo"):
            self.assertFalse(themes.is_dark_only(not_dark_only), not_dark_only)

    def test_unknown_theme_errors_with_the_list(self):
        with self.assertRaises(ValueError) as cm:
            themes.check_theme("Nope")
        self.assertIn("Snakeboard", str(cm.exception))
        self.assertIn("Nord", str(cm.exception))

    def test_resolution_precedence(self):
        # an explicit pick wins for the session, then the launcher's
        # forced theme, then the default (the remembered pick arrives
        # as a ?theme= redirect, so it is just a pick)
        self.assertEqual(themes.resolve_theme("Nord", "Cosmo"), "Cosmo")
        self.assertEqual(themes.resolve_theme("Nord", None), "Nord")
        self.assertEqual(themes.resolve_theme(None, "Nord"), "Nord")
        self.assertEqual(themes.resolve_theme(None, None), "Snakeboard")
        with self.assertRaises(ValueError):
            themes.resolve_theme(None, "Nope")

    def test_shade_and_tint(self):
        self.assertEqual(themes._mix("#ff0073", "#000000", 20), "#cc005c")
        self.assertEqual(themes._mix("#268bd2", "#ffffff", 25), "#5ca8dd")
        self.assertEqual(
            themes._resolve_link(("shade", "#5e81ac", 25)), "#476181")


class TestPaletteDerivation(unittest.TestCase):
    def test_nord_sass_vars(self):
        variables = themes._palette_sass_vars(themes.PALETTES["Nord"])
        self.assertEqual(variables["body-bg"], "#eceff4")
        self.assertEqual(variables["body-bg-dark"], "#2e3440")
        self.assertEqual(variables["primary"], "#5e81ac")          # light
        self.assertEqual(variables["link-color"], "#476181")       # shaded
        self.assertEqual(variables["link-color-dark"], "#88c0d0")  # dark primary
        self.assertEqual(variables["info-text-emphasis-dark"], "#8fbcbb")

    def test_dark_accents_block(self):
        block = themes._dark_accents_block(themes.PALETTES["Nord"])
        self.assertIn('[data-bs-theme="dark"]', block)
        self.assertIn("--bs-primary: #88c0d0;", block)
        self.assertIn("--bs-primary-rgb: 136, 192, 208;", block)

    def test_dark_only_palette_light_fallback(self):
        variables = themes._palette_sass_vars(themes.PALETTES["Glow Night"])
        self.assertEqual(variables["body-bg"], "#ffffff")  # never shown (dark-only)
        self.assertEqual(variables["primary"], "#e4097e")  # dark accent

    def test_preset_rules_carry_the_widget_tokens(self):
        for token in ("--tb-theme-canvas-bg", "--tb-theme-status-uptodate",
                      "--tb-theme-status-errored-text",
                      "--tb-theme-focus-ring", "--tb-theme-edge"):
            self.assertIn(token, themes.PRESET_RULES)


def _luminance(hex_color):
    h = hex_color.lstrip("#")
    rgb = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    rgb = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
           for c in rgb]
    return 0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]


def _contrast(a, b):
    la, lb = _luminance(a), _luminance(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


class TestContrast(unittest.TestCase):
    """Every palette mode carries readable body and secondary text.
    (Upstream additionally checks rendered status/node contrast in a
    browser; the mixes there start from these colours.)"""

    def test_palette_text_contrasts(self):
        for name, palette in themes.PALETTES.items():
            for mode, colours in palette.items():
                if mode not in ("light", "dark"):
                    continue
                with self.subTest(theme=name, mode=mode):
                    self.assertGreaterEqual(
                        _contrast(colours["fg"], colours["bg"]), 4.5,
                        f"{name} {mode} body text")
                    self.assertGreaterEqual(
                        _contrast(colours["muted"], colours["bg"]), 3.0,
                        f"{name} {mode} secondary text")


class TestShinyThemeBuilding(unittest.TestCase):
    def test_board_theme_is_shinys_default(self):
        theme = themes.shiny_theme("Snakeboard")
        self.assertEqual(theme.preset, "shiny")

    def test_bootswatch_preset(self):
        theme = themes.shiny_theme("Cosmo")
        self.assertEqual(theme.preset, "cosmo")

    def test_palette_theme_compiles_with_tokens(self):
        css = themes.shiny_theme("Nord").to_css()
        self.assertIn("--tb-theme-status-uptodate", css)
        self.assertIn("#eceff4", css.lower())          # Nord light bg
        self.assertIn("#2e3440", css.lower())          # Nord dark bg

    def test_configuration_carries_color_mode(self):
        # the widget config the board pushes (app.configuration) must
        # embed the mode so the widget's tb-dark class follows it
        import snakeboard.graph as graph

        class Rule:
            name, level, outputs = "count", 1, [{}]

        state = {"rules": {"count": Rule()}, "edges": []}
        statuses = {"count": ("uptodate", "")}
        light = board_app.configuration(state, statuses)
        dark = board_app.configuration(state, statuses, color_mode="dark")
        self.assertEqual(light["options"]["color_mode"], "light")
        self.assertEqual(dark["options"]["color_mode"], "dark")


if __name__ == "__main__":
    unittest.main()
