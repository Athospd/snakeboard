"""Builds a GIF (or, with --video, an mp4) from a take, the targetsboard way.

    python demo/gif.py readme              # record, then build build/readme.gif
    python demo/gif.py readme --no-record  # reuse the frames in build/frames
    python demo/gif.py walkthrough --video # convert the recorded video to mp4

A take is a folder `demo/<name>/` with a `record.py` (which drives the
board via `demo/driver.py` and screenshots into `build/frames/`, captions
in `build/captions.json`). The GIF is 960 px wide, captions drawn as a bar
at the bottom, flat UI colours quantised to 128 colours so it stays small.

Needs: playwright (+ Chromium), Pillow; for --video, imageio-ffmpeg.
Install with:  pip install ".[test]" imageio-ffmpeg
GIFs are published to the `media` branch; neither they nor `build/` are
committed on main (see demo/README.md).
"""
import json
import subprocess
import sys
from pathlib import Path

DEMO = Path(__file__).resolve().parent
ROOT = DEMO.parent
WIDTH, FRAME_MS = 960, 350


def caption_at(captions, frame_index, text_out):
    text = text_out
    for c in captions:
        if frame_index >= c["frame"]:
            text = c["text"]
    return text


def draw_caption(img, text):
    from PIL import ImageDraw, ImageFont

    if not text:
        return img
    draw = ImageDraw.Draw(img, "RGBA")
    try:
        font = ImageFont.load_default(size=max(15, img.width // 48))
    except TypeError:  # Pillow < 10 has no size kwarg
        font = ImageFont.load_default()
    bar_h = max(30, img.width // 24)
    draw.rectangle([0, img.height - bar_h, img.width, img.height],
                   fill=(10, 14, 20, 205))
    draw.text((14, img.height - bar_h + bar_h // 4), text, font=font,
              fill=(235, 240, 245))
    return img


def build_gif(frames_dir: Path, captions: list, out: Path,
              width=WIDTH, frame_ms=FRAME_MS):
    from PIL import Image

    paths = sorted(Path(frames_dir).glob("[0-9]*.png"))
    if not paths:
        raise SystemExit(f"no frames in {frames_dir} (record the take first)")
    frames, durations = [], []
    for i, p in enumerate(paths):
        img = Image.open(p).convert("RGB")
        if img.width != width:
            img = img.resize((width, width * img.height // img.width))
        img = draw_caption(img, caption_at(captions, i, ""))
        frames.append(img.convert("P", palette=Image.ADAPTIVE, colors=128))
        durations.append(frame_ms)
    out.parent.mkdir(parents=True, exist_ok=True)
    frames[0].save(out, save_all=True, append_images=frames[1:],
                   duration=durations, loop=0, optimize=True)
    return out


def build_video(take_dir: Path, out: Path):
    import imageio_ffmpeg

    videos = sorted((take_dir / "build" / "video").glob("*.webm"))
    if not videos:
        raise SystemExit(f"no recorded video in {take_dir / 'build' / 'video'}")
    out.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error",
         "-i", str(videos[-1]), "-c:v", "libx264", "-pix_fmt", "yuv420p",
         str(out)], check=True)
    return out


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    flags = {a for a in argv if a.startswith("--")}
    args = [a for a in argv if not a.startswith("--")]
    if len(args) != 1:
        raise SystemExit(
            "usage: python demo/gif.py <take> [--no-record] [--video]")
    take = DEMO / args[0]
    build = take / "build"
    if "--no-record" not in flags:
        subprocess.run([sys.executable, str(take / "record.py")],
                       cwd=ROOT, check=True)
    if "--video" in flags:
        out = build_video(take, build / f"{take.name}.mp4")
    else:
        captions_path = build / "captions.json"
        captions = json.loads(captions_path.read_text(encoding="utf-8")) \
            if captions_path.exists() else []
        out = build_gif(build / "frames", captions, build / f"{take.name}.gif")
    print(f"{out}: {out.stat().st_size / 1e6:.2f} MB")
    return out


if __name__ == "__main__":
    main()
