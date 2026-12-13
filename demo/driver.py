"""Shared driver for the demo takes, targetsboard-shaped
(`targetsboard/demo/driver.R` + `gif-take.R`, in Python/Playwright):

- the board at 1280x720 CSS, device scale 2, recorded as a continuous CDP
  screencast (`Page.startScreencast`, JPEG frames + receipt timestamps in
  `build/frames/`, `build/frames.csv`);
- while driving, an event log (`build/events.json`): the cursor track,
  clicks, camera moves/cuts, `skip` stretches (waits the assembler cuts
  out), `speed` ramps, captions, and code cards for Snakefile edits.
  `demo/assemble.py` renders that into the finished cut (cursor, ripples,
  camera zooms, code cards, then `demo/gif.py`'s palette GIF);
- staging helpers run *before* `start_take()`: the interesting state
  (built, errored, mid-run) is arranged off-camera, like targetsboard's
  takes pre-build with `tar_make()`; the take then opens on its subject.

A take is `demo/<name>/record.py`: stage, `start_take()`, play beats
(`click`, `cam_on`, `frame_on`, `wait_cut`, `preview_cut`, `home`),
`finish_take()`. Helpers (server, fresh workflow, node selectors) are the
browser checks' own (`tests/browser_check.py`), imported here so a take
and a test drive the board identically.
"""
import base64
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

VIEWPORT = {"width": 1280, "height": 720}
SCALE = 2                      # screencast frames are 2560x1440
CUT = 0.05                     # a camera cut, not a glide (gif-take.R)
POLL_S = 0.08


def _smooth(f):
    return f * f * (3 - 2 * f)


class Take:
    """One recording: board server + page + screencast + event log."""

    def __init__(self, name, workflow=None, n_rules=6, watch=False,
                 stage_root=None):
        self.name = name
        self.build = DEMO / name / "build"
        self.frames = self.build / "frames"
        self.workflow_src = Path(workflow) if workflow else ROOT / "examples" / "workflow"
        self.n_rules = n_rules
        self.watch = watch          # serve in read-only watch mode (#6)
        # stage_root: copy the workflow under this folder instead of a
        # %TEMP% dir, so paths the board displays name no user (#39)
        self.stage_root = stage_root or os.environ.get(
            "SNAKEBOARD_DEMO_STAGE_ROOT")
        self._stage_base = None
        self.events = []
        self.cursor = []
        self.pos = (1100.0, 640.0)          # gif-take.R's resting place
        self.recording = False
        self._frame_times = []
        self._n = 0
        self._tmp = None
        self.page = None
        self._cdp = None

    def __enter__(self):
        from playwright.sync_api import sync_playwright

        # Recorded in Nord dark, like targetsboard's takes: the forced
        # theme comes from the launcher env, dark mode from ?mode=dark.
        os.environ["SNAKEBOARD_THEME"] = "Nord"
        if self.frames.exists():
            shutil.rmtree(self.frames)
        self.frames.mkdir(parents=True)
        if self.stage_root:
            td = Path(self.stage_root) / self.name
            if td.exists():
                shutil.rmtree(td)
            td.mkdir(parents=True)
            self._stage_base = td
        else:
            self._tmp = tempfile.TemporaryDirectory(
                ignore_cleanup_errors=True)
            td = Path(self._tmp.name)
        self.wf = bc.fresh_workflow(td / "workflow") \
            if self.workflow_src == ROOT / "examples" / "workflow" else \
            self._copy(self.workflow_src, td / "workflow")
        self.server = bc.BoardServer(
            self.wf, td / "server.log",
            argv=["watch", "--project", "{workflow}", "--log", "latest",
                  "--port", "{port}"] if self.watch else None)
        self.server.wait_ready()
        self._pw = sync_playwright().start()
        self.browser = self._pw.chromium.launch(
            headless=True, args=[f"--force-device-scale-factor={SCALE}"])
        self.context = self.browser.new_context(
            viewport=VIEWPORT, device_scale_factor=SCALE)
        self.page = self.context.new_page()
        self.page.goto(self.server.url + "/?mode=dark")
        self.page.wait_for_load_state("networkidle")
        bc.wait_for(
            self.page,
            f"document.querySelectorAll('.react-flow__node').length === {self.n_rules}",
            f"{self.name}: the widget draws the {self.n_rules} rules", timeout=30)
        self.page.evaluate(
            "document.querySelector('.react-flow__controls-fitview')?.click()")
        self.hold(1.2)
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
            self.finish_take()
        finally:
            try:
                if self.page is not None:
                    self.page.close()
                self.context.close()
                self.browser.close()
            finally:
                self._pw.stop()
                self.server.stop()
                if self._tmp is not None:
                    self._tmp.cleanup()
                elif self._stage_base is not None:
                    shutil.rmtree(self._stage_base, ignore_errors=True)
        return False

    # -- recording ---------------------------------------------------------

    def start_take(self):
        self.recording = True
        self.pos = (1100.0, 640.0)
        self._cdp = self.context.new_cdp_session(self.page)

        def handler(e):
            self._n += 1
            (self.frames / f"{self._n:06d}.jpg").write_bytes(
                base64.b64decode(e["data"]))
            self._frame_times.append(time.time())
            self._cdp.send("Page.screencastFrameAck",
                           {"sessionId": e["sessionId"]})

        self._cdp.on("Page.screencastFrame", handler)
        self._cdp.send("Page.startScreencast", {
            "format": "jpeg", "quality": 90,
            "maxWidth": VIEWPORT["width"] * SCALE,
            "maxHeight": VIEWPORT["height"] * SCALE,
            "everyNthFrame": 1})
        self._track((1100.0, 640.0))

    def finish_take(self):
        if not self.recording:
            return
        self.ev("end")
        try:
            self._cdp.send("Page.stopScreencast")
        except Exception:
            pass
        self.page.wait_for_timeout(400)  # let the last frames flush
        self.recording = False
        self.build.mkdir(parents=True, exist_ok=True)
        (self.build / "frames.csv").write_text(
            "n,t\n" + "".join(
                f"{i + 1},{t}\n" for i, t in enumerate(self._frame_times)),
            encoding="utf-8")
        (self.build / "events.json").write_text(json.dumps(
            {"scale": SCALE, "events": self.events, "cursor": self.cursor},
            indent=1), encoding="utf-8")
        print(f"  frames {self._n}, events {len(self.events)}")

    def ev(self, kind, **kw):
        if self.recording:
            self.events.append({"type": kind, "t": time.time(), **kw})

    def _track(self, p):
        if self.recording:
            self.cursor.append([time.time(), p[0], p[1]])

    # -- primitives ---------------------------------------------------------

    def js(self, code):
        return self.page.evaluate(code)

    def hold(self, seconds):
        """Wait, pumping the page so the screencast keeps flowing (a plain
        sleep would starve the frame acks and stall the recording)."""
        end = time.time() + seconds
        while time.time() < end:
            self.page.wait_for_timeout(50)

    def until(self, cond_js, timeout=60, what=None):
        end = time.time() + timeout
        while time.time() < end:
            if self.js(cond_js):
                return
            self.hold(POLL_S)
        raise AssertionError(
            f"{self.name}: timed out waiting for {what or cond_js}\n"
            f"  statuses: {bc.statuses(self.page)}")

    def center(self, sel):
        box = self.page.locator(sel).first.bounding_box()
        if box:
            return (box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
        return tuple(self.js(
            "(() => { const r = document.querySelector(%s)"
            ".getBoundingClientRect(); return [r.x + r.width/2, "
            "r.y + r.height/2]; })()" % json.dumps(sel)))

    def box(self, sels, within=None):
        """The box around one or more elements (all matches of each
        selector, unioned — a Shiny output is `display: contents` with a
        zero rect of its own, so panes frame as `#preview_note > *` or
        `.tb-preview-card`), clipped to the viewport."""
        return tuple(self.js(
            "(() => { const sels = %s; let x0=1e9, y0=1e9, x1=-1e9, y1=-1e9;"
            " for (const s of sels) { for (const e of document.querySelectorAll(s)) {"
            " const r = e.getBoundingClientRect();"
            " if (!r.width && !r.height) continue;"
            " x0=Math.min(x0,r.left); y0=Math.min(y0,r.top);"
            " x1=Math.max(x1,r.right); y1=Math.max(y1,r.bottom); } }"
            " const w = %s; if (w) { const r = document.querySelector(w)"
            ".getBoundingClientRect(); x0=Math.max(x0,r.left);"
            " y0=Math.max(y0,r.top); x1=Math.min(x1,r.right);"
            " y1=Math.max(y1,r.bottom); }"
            " x0=Math.max(x0,0); y0=Math.max(y0,0);"
            " x1=Math.min(x1,1280); y1=Math.min(y1,720);"
            " return [x0,y0,x1-x0,y1-y0]; })()"
            % (json.dumps(list(sels)),
               json.dumps(within) if within else "null")))

    # -- camera (cuts rather than glides: a GIF pays for every repainted
    #    frame of a move, and reads as well with hard cuts) ------------------

    def cam(self, x, y, zoom=1.0, dur=CUT):
        self.ev("camera", x=x, y=y, zoom=zoom, dur=dur)

    def home(self, dur=CUT):
        self.cam(640, 360, 1, dur)

    def cam_on(self, sel, zoom, dur=CUT, dx=0, dy=0):
        x, y = self.center(sel)
        self.cam(x + dx, y + dy, zoom, dur)

    def frame_on(self, sels, within=None, pad=18, max_zoom=2.2, dur=CUT,
                 max_h=None, caption_band=False):
        """Frame a box at the largest zoom that shows it; max_h keeps only
        its top (a tall pane framed by its head, where the reason sits).
        caption_band reserves the bottom fifth for a caption (the
        walkthrough mp4), shifting the subject up in frame."""
        if isinstance(sels, str):
            sels = [sels]
        x, y, w, h = self.box(sels, within)
        if max_h is not None:
            h = min(h, max_h)
        usable = 0.80 if caption_band else 0.96
        z = min(1280 / (w + 2 * pad), 720 * usable / (h + 2 * pad), max_zoom)
        z = max(z, 1.0)
        cy = y + h / 2 + (360 - 720 * usable / 2) / z
        self.cam(x + w / 2, cy, z, dur)

    # -- gestures -------------------------------------------------------------

    def move(self, to, dur=0.45):
        frm = self.pos
        steps = max(1, round(dur / 0.03))
        for i in range(1, steps + 1):
            f = _smooth(i / steps)
            p = (frm[0] + (to[0] - frm[0]) * f, frm[1] + (to[1] - frm[1]) * f)
            self.page.mouse.move(p[0], p[1])
            self._track(p)
            self.page.wait_for_timeout(10)
        self.pos = to

    def click(self, sel=None, at=None, double=False, dur=0.45):
        if at is None:
            at = self.center(sel)
        self.move(at, dur)
        self.hold(0.08)
        self.ev("click", x=self.pos[0], y=self.pos[1])
        if double:
            self.page.mouse.dblclick(self.pos[0], self.pos[1])
        else:
            self.page.mouse.down()
            self.page.mouse.up()
        self._track(self.pos)

    def click_node(self, node_id, double=False, dur=0.45):
        self.click(bc.node(node_id), double=double, dur=dur)

    def dblclick_until(self, node_id, needle, timeout=45):
        """Double-click a node (real mouse, ripples and all) until the
        preview pane shows `needle`; retry like a user would."""
        end = time.time() + timeout
        attempt = 0
        while time.time() < end:
            attempt += 1
            if attempt <= 2:
                self.click_node(node_id, double=True)
            else:
                # a panel covers the node at this viewport: move there and
                # dispatch the dblclick a user's would produce (the ripple
                # and cursor above say the same thing on camera)
                self.move(self.center(bc.node(node_id)))
                self.ev("click", x=self.pos[0], y=self.pos[1])
                self.js("document.querySelector(%s).dispatchEvent("
                        "new MouseEvent('dblclick', {bubbles: true}))"
                        % json.dumps(bc.node(node_id)))
            try:
                self.page.wait_for_function(
                    f"document.getElementById('preview') && "
                    f"document.getElementById('preview').innerText"
                    f".includes({needle!r})", timeout=8000)
                return self.page.inner_text("#preview")
            except Exception:
                continue
        raise AssertionError(
            f"{self.name}: {node_id} preview never showed {needle!r}\n"
            f"  statuses: {bc.statuses(self.page)}")

    def fit(self):
        self.click(".react-flow__controls-fitview", dur=0.35)
        self.hold(0.6)

    def select_tab(self, value, dur=0.4):
        self.click(f'a[data-value="{value}"]', dur=dur)
        self.hold(0.3)

    def dismiss(self):
        self.js("document.querySelectorAll('.shiny-notification-close')"
                ".forEach(b => b.click())")

    # -- waits and cuts ---------------------------------------------------------

    def caption(self, text):
        self.ev("caption", text=text)

    def speed(self, factor):
        self.ev("speed", factor=factor)

    def skip(self, on):
        self.ev("skip", on=on)

    def wait_cut(self, cond_js, timeout=60):
        """Wait with the stretch marked skip: the assembler cuts it out."""
        self.skip(True)
        self.until(cond_js, timeout=timeout)
        self.hold(0.15)
        self.skip(False)

    def preview_cut(self, needle, timeout=30):
        """Skip the wait for the preview to show `needle` (a string, or a
        JS boolean over `p` = the #preview element, targetsboard-style)."""
        if needle.startswith("(") or "=>" in needle:
            cond = needle
        else:
            cond = ("(() => { const p = document.getElementById('preview');"
                    f" return !!p && p.innerText.includes({needle!r}); }})()")
        self.skip(True)
        self.until(cond, timeout=timeout, what=f"preview shows {needle!r}")
        self.hold(0.25)
        self.skip(False)

    def code_card(self, file, before, old, new, after=""):
        self.ev("code", on=True, file=file, before=before,
                old=old, new=new, after=after)

    def code_saved(self):
        self.ev("code_saved")

    def code_off(self):
        self.ev("code", on=False)

    # -- staging (off-camera) ---------------------------------------------------

    def node_has_class(self, node_id, cls):
        return ("document.querySelector(%s)"
                f".classList.contains('react-flow__node-{cls}')"
                % json.dumps(bc.node(node_id)))

    def run_over_js(self):
        return ("document.getElementById('info') && "
                "document.getElementById('info').innerText"
                ".includes('run going: False')")

    def stage_run_all(self):
        self.page.click("#run_all")

    def wait_errored_forecast(self):
        bc.wait_for(self.page, self.node_has_class("forecast", "errored"),
                    "forecast errored", timeout=180)
        bc.wait_for(self.page, self.run_over_js(), "the run has ended",
                    timeout=90)
        self.page.wait_for_timeout(800)

    def stage_built(self):
        """Run everything off-camera; ends built, forecast errored."""
        self.stage_run_all()
        self.wait_errored_forecast()
        self.dismiss()

    def stage_click_node(self, node_id, double=False):
        if double:
            self.page.dblclick(bc.node(node_id))
        else:
            self.page.click(bc.node(node_id), timeout=8000)

    def edit_snakefile(self, old, new):
        snakefile = self.wf / "Snakefile"
        text = snakefile.read_text(encoding="utf-8")
        assert old in text, f"{old!r} not in the Snakefile"
        snakefile.write_text(text.replace(old, new), encoding="utf-8")
