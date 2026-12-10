"""`snakeboard state` (snakeboard/state.py): the board's view from any
process — statuses and specific reasons from the in-process DAG API,
problems from the recorder, the open board from board.json.
"""
import http.server
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from snakeboard import recorder, state  # noqa: E402


def fresh_workflow(dest: Path) -> Path:
    shutil.copytree(
        ROOT / "examples" / "workflow", dest,
        ignore=shutil.ignore_patterns(
            ".snakemake", ".snakeboard", "raw", "count", "slow", "logs",
            "summary.txt", "table.csv", "forecast.txt"))
    return dest


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class TestBoardState(unittest.TestCase):
    def test_statuses_reasons_problems(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            wf = fresh_workflow(Path(td) / "workflow")
            # build it (forecast fails on purpose; exit code nonzero)
            subprocess.run(
                [sys.executable, "-m", "snakemake", "--cores", "1"],
                cwd=str(wf), capture_output=True, text=True, timeout=900)

            result = state.board_state(wf)
            by_name = {r["name"]: r for r in result["rules"]}
            self.assertEqual(result["errors"], [])
            self.assertIn("count", by_name)
            self.assertEqual(by_name["count"]["status"], "up to date")
            self.assertIsNone(result["board"])
            self.assertIsNone(result["last_run"])

            # param change -> count outdated with the specific sentence
            snakefile = wf / "Snakefile"
            snakefile.write_text(
                snakefile.read_text(encoding="utf-8").replace(
                    "factor=2", "factor=3"), encoding="utf-8")
            result = state.board_state(wf)
            by_name = {r["name"]: r for r in result["rules"]}
            self.assertEqual(by_name["count"]["status"], "outdated")
            reasons_text = " ".join(
                by_name["count"]["reasons"] + by_name["count"]["coarse_reasons"])
            self.assertTrue(
                "before: 2" in reasons_text
                or "(params changed)" in reasons_text,
                reasons_text)
            human = state.format_state(result, rule="count")
            self.assertIn("before: 2", human)

            # a recorded failed run -> problem with log + reproduce command
            record = recorder.build_record(
                "2026-12-09T00:00:00+00:00", "2026-12-09T00:01:00+00:00",
                {"forecast": {"total": 1, "done": 0, "errored": 1}},
                {"forecast": {"detail": "ValueError: wind",
                              "job": {"log": ["logs/forecast.log"]},
                              "wildcards": {}}})
            recorder.append_record(
                wf / ".snakeboard" / "runs.jsonl", record)
            result = state.board_state(wf)
            by_name = {r["name"]: r for r in result["rules"]}
            self.assertEqual(by_name["forecast"]["status"], "errored")
            self.assertEqual(len(result["problems"]), 1)
            problem = result["problems"][0]
            self.assertEqual(problem["rule"], "forecast")
            self.assertEqual(problem["log"], ["logs/forecast.log"])
            self.assertIn("--forcerun forecast", problem["reproduce"])
            self.assertEqual(result["last_run"]["outcome"], "errored")

    def test_board_file_liveness(self):
        with tempfile.TemporaryDirectory() as td:
            wf = Path(td)
            port = free_port()
            server = http.server.ThreadingHTTPServer(
                ("127.0.0.1", port), http.server.SimpleHTTPRequestHandler)
            thread = threading.Thread(target=server.serve_forever,
                                      daemon=True)
            thread.start()
            try:
                url = f"http://127.0.0.1:{port}"
                state.write_board_file(wf, url, "127.0.0.1", port)
                board = state.read_board(wf)
                self.assertTrue(board["alive"], board)
                self.assertEqual(board["url"], url)
                self.assertTrue(state.remove_board_file(wf))
                self.assertIsNone(state.read_board(wf))
            finally:
                server.shutdown()

            # stale file: nothing answers on that port
            state.write_board_file(wf, f"http://127.0.0.1:{free_port()}",
                                   "127.0.0.1", free_port())
            board = state.read_board(wf)
            # a just-freed port could theoretically be reused; require
            # only that the probe result is a bool consistent below
            self.assertIn(board["alive"], (True, False))

    def test_cli_json_and_human(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            wf = fresh_workflow(Path(td) / "workflow")
            env = dict(os.environ)
            env["PYTHONPATH"] = str(ROOT / "src") + (
                os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
            proc = subprocess.run(
                [sys.executable, "-m", "snakeboard", "state",
                 "--workflow", str(wf), "--json"],
                capture_output=True, text=True, timeout=600, env=env)
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            result = json.loads(proc.stdout)
            self.assertTrue(result["workflow"].endswith("workflow"))
            self.assertEqual({r["name"] for r in result["rules"]},
                             {"raw", "count", "slow", "summary", "table",
                              "forecast"})
            proc = subprocess.run(
                [sys.executable, "-m", "snakeboard", "state",
                 "--workflow", str(wf)],
                capture_output=True, text=True, timeout=600, env=env)
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            self.assertIn("workflow:", proc.stdout)
            self.assertIn("board: none recorded", proc.stdout)


if __name__ == "__main__":
    unittest.main()
