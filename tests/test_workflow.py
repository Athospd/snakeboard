"""The Issue+PR workflow files (.github/) stay present and shaped
like the template/checklist they promise to be (issue #15)."""
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GH = ROOT / ".github"


class TestWorkflowFiles(unittest.TestCase):
    def test_pr_template_sections(self):
        text = (GH / "pull_request_template.md").read_text(encoding="utf-8")
        for needle in ("## Summary", "Closes #", "## Evidence",
                       "## Merge danger", "**Door:**", "**Blast radius:**"):
            self.assertIn(needle, text, needle)

    def test_review_checklist_sections(self):
        text = (GH / "REVIEW.md").read_text(encoding="utf-8")
        for needle in ("## Shiny reactivity", "## Cost on render paths",
                       "## Intended behaviour", "## Project rules",
                       "## Tests", "dagapi", "Unreleased", "media"):
            self.assertIn(needle, text, needle)

    def test_contributing_points_at_workflow(self):
        text = (GH / "CONTRIBUTING.md").read_text(encoding="utf-8")
        for needle in ("pull_request_template.md", "REVIEW.md",
                       "Unreleased", "media", "non-editable",
                       "FRONTEND_CONTRACT"):
            self.assertIn(needle, text, needle)

    def test_changelog_has_unreleased(self):
        text = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
        self.assertIn("## Unreleased", text)
        self.assertLess(text.index("## Unreleased"),
                        text.index("## [0.1.1]"))


if __name__ == "__main__":
    unittest.main()
