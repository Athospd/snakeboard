"""The demo harness (demo/gif.py, demo/sheet.py) on synthetic frames.

The takes themselves need a browser (tests/browser_check.py covers the
board); here only the frame -> GIF / contact-sheet plumbing is exercised,
so CI's unit tests stay browser-free.
"""
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load_demo(name):
    spec = importlib.util.spec_from_file_location(
        name, ROOT / "demo" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


try:
    import PIL  # noqa: F401
    HAVE_PIL = True
except ImportError:
    HAVE_PIL = False


@unittest.skipUnless(HAVE_PIL, "Pillow not installed (pip install '.[test]')")
class TestDemoHarness(unittest.TestCase):
    def _frames(self, td):
        from PIL import Image

        frames = Path(td) / "frames"
        frames.mkdir()
        for i, color in enumerate([(200, 40, 40), (40, 200, 40), (40, 40, 200)]):
            Image.new("RGB", (320, 180), color).save(frames / f"{i:04d}.png")
        return frames

    def test_gif_builds_with_captions(self):
        gif = load_demo("gif")
        with tempfile.TemporaryDirectory() as td:
            frames = self._frames(td)
            out = Path(td) / "take.gif"
            gif.build_gif(frames, [{"frame": 1, "text": "second scene"}],
                          out, width=160)
            self.assertTrue(out.exists())
            self.assertGreater(out.stat().st_size, 0)
            from PIL import Image
            with Image.open(out) as im:
                self.assertEqual(getattr(im, "n_frames", 1), 3)
                # the caption bar darkened the bottom corner of the
                # captioned frames (frame 2 blue would be sum 240 there
                # too, so compare against frame 0's corner: no caption)
                im.seek(0)
                plain = im.convert("RGB").getpixel((155, im.height - 2))
                im.seek(2)
                captioned = im.convert("RGB").getpixel((155, im.height - 2))
            self.assertLess(sum(captioned), sum(plain))

    def test_gif_without_frames_errors(self):
        gif = load_demo("gif")
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(SystemExit):
                gif.build_gif(Path(td) / "empty", [], Path(td) / "x.gif")

    def test_sheet_builds(self):
        sheet_mod = load_demo("sheet")
        with tempfile.TemporaryDirectory() as td:
            frames = self._frames(td)
            out = Path(td) / "sheet.png"
            sheet_mod.sheet(frames, out, step=1)
            self.assertTrue(out.exists())
            from PIL import Image
            with Image.open(out) as im:
                self.assertEqual(im.size, (480 * 4, 270))  # 4 fixed cols

    def test_takes_exist_and_parse(self):
        for take in ("readme", "when-a-job-fails", "looking-at-outputs",
                     "why-it-reruns", "running", "walkthrough"):
            record = ROOT / "demo" / take / "record.py"
            self.assertTrue(record.exists(), take)
            source = record.read_text(encoding="utf-8")
            compile(source, str(record), "exec")  # syntax only; never run here
        captions_note = ROOT / "demo" / "README.md"
        self.assertIn("media", captions_note.read_text(encoding="utf-8"))
        json.dumps([{"frame": 0, "text": "x"}])  # captions.json shape sanity


if __name__ == "__main__":
    unittest.main()
