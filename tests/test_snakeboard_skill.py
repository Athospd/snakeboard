"""The /snakeboard skill's packaging (skills/snakeboard/, the marketplace
file, dev/skill-evals/): parseable, self-consistent, and mentioning the
load-bearing safety rules. The eval scenarios themselves run by hand
(dev/skill-evals/README.md), not in CI.
"""
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills" / "snakeboard" / "SKILL.md"


class TestSnakeboardSkill(unittest.TestCase):
    def test_frontmatter(self):
        text = SKILL.read_text(encoding="utf-8")
        self.assertTrue(text.startswith("---\n"))
        head = text.split("---", 2)[1]
        self.assertIn("name: snakeboard", head)
        self.assertIn("/snakeboard", head)
        self.assertIn("description:", head)

    def test_load_bearing_rules_present(self):
        text = SKILL.read_text(encoding="utf-8")
        for needle in [
            "snakeboard state",          # the tar_board_state analogue
            "Chrome DevTools MCP",       # the browser-control layer
            "chrome-devtools-mcp",
            "--forcerun", "--until",     # the provenance trap, named
            "Never `-q`",                # quietness silences the plugin
            "Ask first",                 # unlock/kill/delete gates
            "snakemakefy",               # sibling-skill hand-off
            "board.json",
        ]:
            self.assertIn(needle, text, needle)

    def test_gotchas_cover_the_traps(self):
        text = (ROOT / "skills" / "snakeboard" / "references"
                / "snakemake-gotchas.md").read_text(encoding="utf-8")
        for needle in ["--until", "zero", "-q", "console.log",
                       "non-editable", "checkpoint", "metadata",
                       "runs.jsonl"]:
            self.assertIn(needle, text, needle)

    def test_marketplace_points_at_real_skills(self):
        market = json.loads(
            (ROOT / ".claude-plugin" / "marketplace.json")
            .read_text(encoding="utf-8"))
        self.assertEqual(market["name"], "snakeboard")
        for plugin in market["plugins"]:
            source = ROOT / plugin["source"].removeprefix("./")
            self.assertTrue((source / "SKILL.md").exists(), plugin["name"])
            head = (source / "SKILL.md").read_text(
                encoding="utf-8").split("---", 2)[1]
            self.assertIn(f"name: {plugin['name']}", head)

    def test_evals_parse_and_cover_the_traps(self):
        evals = json.loads(
            (ROOT / "dev" / "skill-evals" / "evals.json")
            .read_text(encoding="utf-8"))
        self.assertEqual(evals["skill_name"], "snakeboard")
        names = {e["name"] for e in evals["evals"]}
        self.assertIn("the-until-trap", names)
        self.assertIn("board-already-open", names)
        self.assertIn("a-run-is-going", names)
        for e in evals["evals"]:
            self.assertTrue(e["assertions"], e["name"])
            self.assertTrue(e["fixture"], e["name"])
        # the skill file name referenced in the evals README exists
        readme = (ROOT / "dev" / "skill-evals" / "README.md").read_text(
            encoding="utf-8")
        self.assertIn("skills/snakeboard/SKILL.md", readme)


if __name__ == "__main__":
    unittest.main()
