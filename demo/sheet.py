"""Contact sheet of a take's frames, to review it without watching it:
every <step>-th frame of `demo/<take>/build/frames/`, in a grid.

    python demo/sheet.py <take> <sheet.png> [step]

Frames are the zero-padded PNGs a take's record.py leaves behind.
"""
import sys
from pathlib import Path

from PIL import Image, ImageDraw

DEMO = Path(__file__).resolve().parent


def sheet(frames_dir: Path, out: Path, step=12, cols=4, cell=(480, 270)):
    paths = sorted(Path(frames_dir).glob("[0-9]*.png"))[::step]
    if not paths:
        raise SystemExit(f"no frames in {frames_dir}")
    w, h = cell
    rows = (len(paths) + cols - 1) // cols
    canvas = Image.new("RGB", (w * cols, h * rows), "white")
    draw = ImageDraw.Draw(canvas)
    for i, p in enumerate(paths):
        im = Image.open(p).convert("RGB").resize(cell)
        x, y = (i % cols) * w, (i // cols) * h
        canvas.paste(im, (x, y))
        label = p.stem
        draw.rectangle([x, y, x + 52, y + 22], fill="black")
        draw.text((x + 5, y + 5), label, fill="white")
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out)
    return out


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if len(argv) < 2:
        raise SystemExit("usage: python demo/sheet.py <take> <sheet.png> [step]")
    step = int(argv[2]) if len(argv) > 2 else 12
    out = sheet(DEMO / argv[0] / "build" / "frames", Path(argv[1]), step=step)
    print(out)


if __name__ == "__main__":
    main()
