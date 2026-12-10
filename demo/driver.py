"""Shared driver for the demo takes: a real board on a throwaway copy of
an example workflow, driven through Chromium, screenshotting as it goes.

A take is `demo/<name>/record.py`: it opens a `Take`, drives the board,
and every screenshot lands in `demo/<name>/build/frames/` with captions in
`demo/<name>/build/captions.json`. `demo/gif.py <name>` then assembles the
GIF. The helpers (server, fresh workflow, node selectors) are the browser
checks' own (`tests/browser_check.py`), imported here so a take and a test
drive the board identically.
"""
import importlib.util
import json
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

DEMO = Path(__file__).resolve().parent
ROOT = DEMO.parent

_spec = importlib.util.spec_from_file_location(
    "browser_check", ROOT / "tests" / "browser_check.py")
bc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(bc)

# the browser checks' viewport: at 1280x720 the legend panel covers a node
VIEWPORT = {"width": 1440, "height": 800}
POLL_MS = 400


class Take:
    """One recording: board server + page + frame/caption capture."""

    def __init__(self, name, workflow=None, video=False, n_rules=6):
        self.name = name
        self.build = DEMO / name / "build"
        self.frames = self.build / "frames"
        self.workflow_src = Path(workflow) if workflow else ROOT / "examples" / "workflow"
        self.video = video
        self.n_rules = n_rules
        self.caption = None
        self._captions = []
        self._n = 0
        self._tmp = None
        self.page = None

    def __enter__(self):
        from playwright.sync_api import sync_playwright

        # Recorded in Nord dark, like targetsboard's takes: the forced
        # theme comes from the launcher env, dark mode from ?mode=dark.
        os.environ["SNAKEBOARD_THEME"] = "Nord"
        if self.frames.exists():
            shutil.rmtree(self.frames)
        self.frames.mkdir(parents=True)
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        td = Path(self._tmp.name)
        self.wf = bc.fresh_workflow(td / "workflow") \
            if self.workflow_src == ROOT / "examples" / "workflow" else \
            self._copy(self.workflow_src, td / "workflow")
        self.server = bc.BoardServer(self.wf, td / "server.log")
        self.server.wait_ready()
        self._pw = sync_playwright().start()
        self.browser = self._pw.chromium.launch(headless=True)
        kwargs = {"viewport": VIEWPORT}
        if self.video:
            (self.build / "video").mkdir(parents=True, exist_ok=True)
            kwargs["record_video_dir"] = str(self.build / "video")
            kwargs["record_video_size"] = VIEWPORT
        self.context = self.browser.new_context(**kwargs)
        self.page = self.context.new_page()
        self.page.goto(self.server.url + "/?mode=dark")
        self.page.wait_for_load_state("networkidle")
        bc.wait_for(
            self.page,
            f"document.querySelectorAll('.react-flow__node').length === {self.n_rules}",
            f"{self.name}: the widget draws the {self.n_rules} rules", timeout=30)
        return self

    @staticmethod
    def _copy(src: Path, dest: Path) -> Path:
        shutil.copytree(src, dest, ignore=shutil.ignore_patterns(
            ".snakemake", ".snakeboard", "raw", "count", "slow", "logs",
            "summary.txt", "table.csv", "forecast.txt", "out", "results",
            # preview-gallery outputs (the rich-preview showcase take)
            "table.tsv", "data.json", "notes.txt", "big.txt", "plot.png",
            "page.html", "blob.bin", "logged.txt", "nested.json",
            "interactive.html", "frame.pkl", "array.npy"))
        return dest

    def __exit__(self, *exc):
        os.environ.pop("SNAKEBOARD_THEME", None)
        try:
            if self.page is not None:
                self.page.close()
            self.context.close()
            self.browser.close()
        finally:
            self._pw.stop()
            self.server.stop()
            self._tmp.cleanup()
            self._write_captions()
        return False

    # -- capture ---------------------------------------------------------
    def snap(self, caption=None):
        if caption is not None:
            self.caption = caption
            self._captions.append({"frame": self._n, "text": caption})
            self._write_captions()
        self.page.screenshot(path=str(self.frames / f"{self._n:04d}.png"))
        self._n += 1

    def _write_captions(self):
        self.build.mkdir(parents=True, exist_ok=True)
        (self.build / "captions.json").write_text(
            json.dumps(self._captions, indent=1), encoding="utf-8")

    def hold(self, seconds=2.0):
        for _ in range(max(1, int(seconds * 1000 / POLL_MS))):
            self.snap()
            self.page.wait_for_timeout(POLL_MS)

    def wait_frames(self, expr, what, timeout=180):
        """Poll `expr` in the page, screenshotting every poll until true."""
        deadline = time.time() + timeout
        while time.time() < deadline:
            if self.page.evaluate(expr):
                bc.wait_for(self.page, expr, what, timeout=5)
                return
            self.snap()
            self.page.wait_for_timeout(POLL_MS)
        raise AssertionError(
            f"{self.name}: timed out waiting for {what}\n"
            f"  statuses: {bc.statuses(self.page)}")

    # -- board gestures ---------------------------------------------------
    def click_node(self, node_id):
        sel = bc.node(node_id)
        try:
            self.page.click(sel, timeout=8000)
        except Exception:
            # a panel (legend/minimap) intermittently covers a node;
            # a JS click is the same gesture without the interception
            self.page.evaluate(f"document.querySelector({json.dumps(sel)}).click()")

    def dblclick_until(self, node_id, needle):
        return bc.dblclick_until(self.page, node_id, needle,
                                 f"{self.name}: {node_id} preview")

    def run_all(self, caption="Run all"):
        self.snap(caption)
        self.page.click("#run_all")

    def wait_errored_forecast(self):
        self.wait_frames(
            f"document.querySelector(\"{bc.node('forecast')}\")"
            ".classList.contains('react-flow__node-errored')",
            "forecast errored", timeout=180)
        bc.wait_for(
            self.page,
            "document.getElementById('info').innerText.includes('run going: False')",
            "the run has ended", timeout=60)
        self.page.wait_for_timeout(1500)

    def edit_snakefile(self, old, new):
        snakefile = self.wf / "Snakefile"
        text = snakefile.read_text(encoding="utf-8")
        assert old in text, f"{old!r} not in the Snakefile"
        snakefile.write_text(text.replace(old, new), encoding="utf-8")
