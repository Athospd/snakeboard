"""Contact sheet of a take's *finished cut*, to review it without watching
it: a rendered frame every <step> seconds (targetsboard's sheet.py picks
by time too).

    python demo/sheet.py <take> <sheet.png> [step-seconds]
"""
import importlib.util
import sys
from pathlib import Path

from PIL import Image, ImageDraw

DEMO = Path(__file__).resolve().parent


def _load_assemble():
    spec = importlib.util.spec_from_file_location(
        "assemble", DEMO / "assemble.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def sheet(build, out, step=3.0, cols=4, cell=(480, 270)):
    """Contact sheet of the rendered cut in `build` (a take's build dir)."""
    asm = _load_assemble()
    build = Path(build)
    tl = asm.Timeline(str(build))
    samples = tl.samples()
    total = len(samples) / asm.FPS
    picks, t = [], 0.4
    while t < total:
        picks.append(t)
        t += step
    w, h = cell
    rows = (len(picks) + cols - 1) // cols
    canvas = Image.new("RGB", (w * cols, h * rows), "white")
    draw = ImageDraw.Draw(canvas)
    cache = {}
    for i, at in enumerate(picks):
        s = samples[min(len(samples) - 1, int(at * asm.FPS))]
        im = asm.render(tl, str(build), s, cache, captions=False)
        x, y = (i % cols) * w, (i // cols) * h
        canvas.paste(im.convert("RGB").resize(cell), (x, y))
        draw.rectangle([x, y, x + 64, y + 22], fill="black")
        draw.text((x + 5, y + 5), f"{at:.0f}s", fill="white")
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out)
    return out


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if len(argv) < 2:
        raise SystemExit("usage: python demo/sheet.py <take> <sheet.png> "
                         "[step-seconds]")
    step = float(argv[2]) if len(argv) > 2 else 3.0
    print(sheet(DEMO / argv[0] / "build", Path(argv[1]), step=step))


if __name__ == "__main__":
    main()
