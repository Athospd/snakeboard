"""Builds a GIF take (or, with --video, the walkthrough mp4) the
targetsboard way (`targetsboard/demo/gif.py`):

  1. <take>/record.py  drives the board through driver.py (CDP screencast
     + events) -> <take>/build/
  2. assemble.py       renders the cut (camera, cursor, cuts, code cards;
                       captions only for --video)
  3. ffmpeg            intermediate mp4, then fps=10, 960 px, mpdecimate,
                       a shared 128-colour palette, no dither
                       -> <take>/build/<take>.gif   (960x540)

    python demo/gif.py readme                        # record, then build
    python demo/gif.py readme --no-record            # reuse the recording
    python demo/gif.py readme --no-record --gif-only # reuse the render too
    python demo/gif.py readme --stills 2 6 10        # finished-cut frames
    python demo/gif.py walkthrough --video           # captioned mp4

Needs Playwright (+ Chromium) and imageio-ffmpeg; the board installed
non-editable (`pip install .`) so Snakemake finds the logger plugin.
GIFs go to the media branch; neither they nor build/ are committed here.
"""
import importlib.util
import subprocess
import sys
from pathlib import Path

DEMO = Path(__file__).resolve().parent
ROOT = DEMO.parent


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


assemble = _load("assemble", DEMO / "assemble.py")


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    flags = {a for a in argv if a.startswith("--")}
    head = argv[:argv.index("--stills")] if "--stills" in argv else argv
    args = [a for a in head if not a.startswith("--")]
    if len(args) != 1:
        raise SystemExit("usage: python demo/gif.py <take> [--no-record] "
                         "[--gif-only] [--video] [--stills SECONDS...]")
    take = DEMO / args[0]
    build = take / "build"

    if "--no-record" not in flags:
        subprocess.run([sys.executable, str(take / "record.py")],
                       cwd=ROOT, check=True)

    if not (build / "frames.csv").exists():
        raise SystemExit(f"no recording in {build} "
                         "(record the take first)")

    if "--stills" in argv:
        secs = argv[argv.index("--stills") + 1:]
        for p in assemble.stills(str(build), secs,
                                 captions="--video" in flags):
            print(p)
        return 0

    tl = assemble.Timeline(str(build))
    print(f"{take.name}: cut {len(tl.samples()) / assemble.FPS:.1f} s, "
          f"{len(tl.cuts)} cuts")

    if "--video" in flags:
        out = build / f"{take.name}.mp4"
        assemble.encode(assemble.frames(tl, str(build), captions=True),
                        str(out), crf=18, pix_fmt="yuv420p")
        print(f"{out}: {out.stat().st_size / 1e6:.2f} MB")
        return out

    import imageio_ffmpeg

    ff = imageio_ffmpeg.get_ffmpeg_exe()
    take_mp4 = build / "take.mp4"
    if "--gif-only" not in flags:  # render once; GIF settings tune from it
        assemble.encode(
            assemble.frames(tl, str(build), captions=False),
            str(take_mp4), crf=10, pix_fmt="yuv444p")

    # mpdecimate drops frames that barely change; palettegen's diff stats
    # spend the 128 colours on what moves; no dither (flat UI compresses).
    gif = build / f"{take.name}.gif"
    vf = ("fps=10,scale=960:-1:flags=lanczos,"
          "mpdecimate=hi=512:lo=256:frac=0.5,split[a][b];"
          "[a]palettegen=stats_mode=diff:max_colors=128[p];"
          "[b][p]paletteuse=dither=none:diff_mode=rectangle")
    subprocess.run([ff, "-y", "-loglevel", "error", "-i", str(take_mp4),
                    "-vf", vf, "-loop", "0", "-final_delay", "200",
                    str(gif)], check=True)
    print(f"{gif}: {gif.stat().st_size / 1e6:.2f} MB")
    return gif


if __name__ == "__main__":
    main()
