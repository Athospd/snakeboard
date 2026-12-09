"""The widget configuration the board sends: actions declared, image
download on. (Behavior of the actions themselves is covered by the
browser checks, which click the real buttons.)"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from snakeboard.app import configuration
from snakeboard.graph import Rule


def state():
    return {
        "rules": {"count": Rule("count", outputs=[
            {"output_file": "count/a.txt", "status": "missing",
             "plan": "update pending"}])},
        "edges": [],
    }


class Configuration(unittest.TestCase):
    def test_actions_declared(self):
        opts = configuration(state(), {"count": ("outdated", "missing")})["options"]
        ids = {k: [a["id"] for a in opts[k]] for k in
               ("node_actions", "toolbar_actions", "node_group_actions",
                "toolbar_group_actions")}
        self.assertEqual(ids["node_actions"], ["run", "invalidate", "unlock", "select_lineage"])
        self.assertEqual(ids["toolbar_actions"], ["run", "invalidate", "unlock"])
        self.assertEqual(ids["node_group_actions"], ["run", "invalidate", "unlock"])
        self.assertEqual(ids["toolbar_group_actions"], ["run", "invalidate"])
        self.assertTrue(opts["download_image"])
        # group labels carry the {n} placeholder the widget fills in
        group = {a["id"]: a["label"] for a in opts["toolbar_group_actions"]}
        self.assertEqual(group["run"], "Run {n}")


if __name__ == "__main__":
    unittest.main()
