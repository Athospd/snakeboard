"""The widget configuration the board sends: actions declared, image
download on. (Behavior of the actions themselves is covered by the
browser checks, which click the real buttons.)"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from snakeboard.app import Runner, board_file_key, configuration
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


class LargeGraphRendering(unittest.TestCase):
    def test_only_render_visible_only_when_large(self):
        small = configuration(state(), {"count": ("outdated", "missing")})
        self.assertFalse(small["options"]["only_render_visible"])
        big_state = {"rules": {f"r{i}": Rule(f"r{i}") for i in range(101)}, "edges": []}
        statuses = {f"r{i}": ("outdated", "") for i in range(101)}
        big = configuration(big_state, statuses)
        self.assertTrue(big["options"]["only_render_visible"])


class RunnerCommand(unittest.TestCase):
    def test_extra_args_pass_through_before_forcerun(self):
        runner = Runner(Path("."), Path("events.jsonl"), cores=2,
                        extra_args=("--use-conda",))
        cmd = runner.command(forcerun=["count"])
        self.assertLess(cmd.index("--logger"), cmd.index("--use-conda"))
        self.assertLess(cmd.index("--use-conda"), cmd.index("--forcerun"))
        self.assertEqual(cmd[-2:], ["--forcerun", "count"])


class BoardFileKey(unittest.TestCase):
    def test_snakefile_and_metadata_changes_move_the_key(self):
        import os
        import tempfile

        with tempfile.TemporaryDirectory() as td:
            wf = Path(td)
            snake = wf / "Snakefile"
            snake.write_text("rule all:\n    pass\n", encoding="utf-8")
            key1 = board_file_key(wf)
            self.assertEqual(key1, board_file_key(wf))
            st = snake.stat()
            os.utime(snake, ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000))
            key2 = board_file_key(wf)
            self.assertNotEqual(key1, key2)
            meta = wf / ".snakemake" / "metadata"
            meta.mkdir(parents=True)
            (meta / "x").write_text("{}", encoding="utf-8")
            self.assertNotEqual(key2, board_file_key(wf))


if __name__ == "__main__":
    unittest.main()
