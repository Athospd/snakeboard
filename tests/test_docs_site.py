"""The Great Docs site's sources stay complete (issue #13): every
article the config lists exists, the glossary exists, and the deploy
workflow is present. (Building the site itself is the docs CI job,
not a unit test.)
"""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"

EXPECTED_ARTICLES = [
    "get-started", "coming-from-the-cli", "running", "looking-at-outputs",
    "when-a-job-fails", "large-graph", "scripts-and-projects", "sharing",
    "why-it-reruns", "patterns-and-branches", "reproduce-and-debug",
    "timing-a-slow-rule", "faq", "claude-code", "options",
]


class TestDocsSite(unittest.TestCase):
    def test_config_lists_existing_articles(self):
        config = (DOCS / "great-docs.yml").read_text(encoding="utf-8")
        self.assertIn("site_url: https://athospd.github.io/snakeboard/",
                      config)
        listed = re.findall(r"-\s+([\w-]+)\.qmd", config)
        for stem in EXPECTED_ARTICLES:
            self.assertIn(stem, listed, stem)
            self.assertTrue((DOCS / "user_guide" / f"{stem}.qmd").exists(),
                            stem)

    def test_glossary_and_workflow_exist(self):
        self.assertTrue((DOCS / "glossary.qmd").exists())
        workflow = (ROOT / ".github" / "workflows" / "docs.yml").read_text(
            encoding="utf-8")
        self.assertIn("great-docs build", workflow)
        self.assertIn("deploy-pages", workflow)

    def test_sharing_article_is_scoped_honestly(self):
        sharing = (DOCS / "user_guide" / "sharing.qmd").read_text(
            encoding="utf-8")
        # snapshot export is issue #12, not shipped: the article must
        # not promise it
        self.assertIn("does not exist yet", sharing)


if __name__ == "__main__":
    unittest.main()
