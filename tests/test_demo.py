"""The demo harness (demo/driver.py capture shape, demo/assemble.py,
demo/gif.py, demo/sheet.py) on a synthetic recording (#24).

The takes themselves need a browser (tests/browser_check.py covers the
board); here the screencast -> events -> rendered cut -> GIF plumbing
is exercised on synthetic frames/frames.csv/events.json, so CI's unit
tests stay browser-free.
"""
import importlib.util
import json
import shutil
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
T0 = 1_700_000_000.0


def load_demo(name):
    spec = importlib.util.spec_from_file_location(
        name, ROOT / "demo" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


try:
    import PIL  # noqa: F401
    import imageio_ffmpeg  # noqa: F401
    HAVE_DEPS = True
except ImportError:
    HAVE_DEPS = False


def write_recording(build: Path, n_frames=20):
    """A minimal screencast recording: n_frames JPEGs at 1280x720
    (scale 1), frames.csv every 0.1 s, and events with a click, a
    camera cut, a caption and a skipped wait stretch."""
    from PIL import Image, ImageDraw

    frames = build / "frames"
    frames.mkdir(parents=True)
    times = []
    for i in range(n_frames):
        im = Image.new("RGB", (1280, 720), (35, 45, 60))
        d = ImageDraw.Draw(im)
        d.rectangle([100 + i * 20, 200, 300 + i * 20, 320],
                    fill=(220, 180, 60))
        im.save(frames / f"{i + 1:06d}.jpg", quality=85)
        times.append(T0 + i * 0.1)
    (build / "frames.csv").write_text(
        "n,t\n" + "".join(f"{i + 1},{t}\n" for i, t in enumerate(times)),
        encoding="utf-8")
    (build / "events.json").write_text(json.dumps({
        "scale": 1,
        "events": [
            {"type": "click", "t": T0 + 0.5, "x": 200, "y": 260},
            {"type": "camera", "t": T0 + 0.8, "x": 640, "y": 360,
             "zoom": 2.0, "dur": 0.05},
            {"type": "caption", "t": T0 + 0.9, "text": "hello demo"},
            {"type": "skip", "t": T0 + 1.2, "on": True},
            {"type": "skip", "t": T0 + 1.6, "on": False},
            {"type": "end", "t": T0 + 1.9},
        ],
        "cursor": [[T0 + 0.4, 200, 260], [T0 + 0.45, 205, 262],
                   [T0 + 1.9, 205, 262]],
    }), encoding="utf-8")


@unittest.skipUnless(HAVE_DEPS,
                     "Pillow + imageio-ffmpeg not installed "
                     "(pip install '.[test]')")
class TestDemoHarness(unittest.TestCase):
    def test_timeline_cuts_skips_and_camera(self):
        asm = load_demo("assemble")
        with tempfile.TemporaryDirectory() as td:
            build = Path(td) / "build"
            write_recording(build)
            tl = asm.Timeline(str(build))
            samples = tl.samples()
            self.assertTrue(tl.cuts)  # the skipped stretch was cut
            # source runs to the end event + the 0.3 s frame tail,
            # minus the 0.4 s skip, at 30 fps
            self.assertTrue(50 <= len(samples) <= 60, len(samples))
            self.assertEqual(tl.camera_at(T0 + 1.0)[2], 2.0)
            self.assertEqual(tl.cursor_at(T0 + 0.42), (202.0, 260.8))
            # a rendered still is a full 1920x1080 frame, not blank
            frame = asm.render(tl, str(build), samples[10], {},
                               captions=True)
            self.assertEqual(frame.size, (1920, 1080))
            self.assertGreater(len(frame.convert("L").getextrema()), 1)

    def test_gif_end_to_end(self):
        gif = load_demo("gif")
        take = ROOT / "demo" / "_unittest_take"
        try:
            write_recording(take / "build")
            out = gif.main(["_unittest_take", "--no-record"])
            self.assertTrue(out.exists())
            self.assertGreater(out.stat().st_size, 0)
            from PIL import Image
            with Image.open(out) as im:
                self.assertEqual(im.size, (960, 540))
                self.assertGreaterEqual(getattr(im, "n_frames", 1), 2)
        finally:
            shutil.rmtree(take, ignore_errors=True)

    def test_gif_without_recording_errors(self):
        gif = load_demo("gif")
        with self.assertRaises(SystemExit):
            gif.main(["_unittest_take", "--no-record"])

    def test_sheet_builds(self):
        sheet_mod = load_demo("sheet")
        with tempfile.TemporaryDirectory() as td:
            build = Path(td) / "build"
            write_recording(build)
            out = Path(td) / "sheet.png"
            sheet_mod.sheet(build, out, step=0.5)
            self.assertTrue(out.exists())
            from PIL import Image
            with Image.open(out) as im:
                self.assertEqual(im.size[1] % 270, 0)
                self.assertEqual(im.size[0], 480 * 4)

    def test_takes_exist_and_parse(self):
        for take in ("readme", "when-a-job-fails", "looking-at-outputs",
                     "why-it-reruns", "running", "walkthrough", "watching"):
            record = ROOT / "demo" / take / "record.py"
            self.assertTrue(record.exists(), take)
            source = record.read_text(encoding="utf-8")
            compile(source, str(record), "exec")  # syntax only; never run here
        for helper in ("driver.py", "assemble.py", "gif.py", "sheet.py"):
            self.assertTrue((ROOT / "demo" / helper).exists(), helper)
        readme = (ROOT / "demo" / "README.md").read_text(encoding="utf-8")
        self.assertIn("media", readme)
        self.assertIn("start_take()", readme)


if __name__ == "__main__":
    unittest.main()
