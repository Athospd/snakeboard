"""Assembles a take from what record.py left in <out> (frames/, frames.csv,
events.json), targetsboard `demo/v3/assemble.py` in Python:

for each output frame: the source frame (through the speed ramps, with
`skip` waits cut out and a short dissolve over a cut), the cursor and
click ripples drawn before the camera crop, the camera (eased cuts/zooms),
then the code card overlay and, if asked, the caption.

    python demo/assemble.py <out> <video.mp4|-> [--no-captions] [--stills 5 20]

Without --video it only reports the cut's length (the GIF settings are
tuned from the render; see gif.py). --stills renders single frames of the
finished cut at the given seconds, to check a take without watching it.
"""
import bisect
import csv
import json
import pathlib
import subprocess
import sys

import imageio_ffmpeg
from PIL import Image, ImageDraw, ImageFont

FPS = 30
W, H = 1920, 1080
INK = (20, 28, 43)          # Nord night
CREAM = (238, 243, 249)
TEAL = (60, 200, 180)       # Nord frost accent (ripples are gold, below)
GOLD = (212, 149, 54)
DISSOLVE = 0.3              # seconds of crossfade over a cut
_FONT_DIRS = [pathlib.Path("C:/Windows/Fonts"),
              pathlib.Path("/usr/share/fonts/truetype/dejavu")]
_FONT_FILES = {
    "sans": ["segoeuib.ttf", "DejaVuSans-Bold.ttf"],
    "mono": ["consola.ttf", "DejaVuSansMono.ttf"],
    "sansreg": ["segoeui.ttf", "DejaVuSans.ttf"],
}


def font(kind, size):
    for d in _FONT_DIRS:
        for name in _FONT_FILES.get(kind, [kind]):
            p = d / name
            if p.exists():
                return ImageFont.truetype(str(p), size)
    return ImageFont.load_default(size=size)


def ease(f):
    f = min(max(f, 0.0), 1.0)
    return 4 * f ** 3 if f < 0.5 else 1 - (-2 * f + 2) ** 3 / 2


def back_out(f):
    f = min(max(f, 0.0), 1.0)
    c = 1.6
    return 1 + (c + 1) * (f - 1) ** 3 + c * (f - 1) ** 2


class Timeline:
    def __init__(self, out):
        rows = [(int(r["n"]), float(r["t"]))
                for r in csv.DictReader(open(f"{out}/frames.csv",
                                             encoding="utf-8"))]
        self.frame_n = [n for n, _ in rows]
        self.frame_t = [t for _, t in rows]
        data = json.load(open(f"{out}/events.json", encoding="utf-8"))
        self.scale = data["scale"]
        self.events = sorted(data["events"], key=lambda e: e["t"])
        self.cursor = sorted((c[0], c[1], c[2]) for c in data["cursor"])
        self.cursor_t = [c[0] for c in self.cursor]
        ends = [e["t"] for e in self.events if e["type"] == "end"]
        self.t0 = self.frame_t[0]
        self.t1 = max([self.frame_t[-1] + 0.3] + ends)
        self.of = lambda kind: [e for e in self.events if e["type"] == kind]
        self._samples = None

    def samples(self):
        """Source times of the output frames: speed ramps applied, skipped
        stretches cut out. Sets self.cuts: output index -> source time just
        before the cut (to dissolve from)."""
        if self._samples is not None:
            return self._samples
        ramps = [(e["t"], e["factor"]) for e in self.of("speed")]
        skips, start = [], None
        for e in self.of("skip"):
            if e["on"]:
                start = e["t"]
            elif start is not None:
                skips.append((start, e["t"]))
                start = None
        s, out, self.cuts = self.t0, [], {}
        while s <= self.t1:
            for a, b in skips:
                if a <= s < b:
                    self.cuts[len(out)] = out[-1] if out else a
                    s = b
            out.append(s)
            factor = 1.0
            for t, f in ramps:
                if t <= s:
                    factor = f
            s += factor / FPS
        self._samples = out
        return out

    def frame_at(self, s):
        i = max(0, bisect.bisect_right(self.frame_t, s) - 1)
        return self.frame_n[i]

    def cursor_at(self, s):
        i = bisect.bisect_right(self.cursor_t, s)
        if i == 0:
            return self.cursor[0][1:]
        if i >= len(self.cursor):
            return self.cursor[-1][1:]
        (ta, xa, ya), (tb, xb, yb) = self.cursor[i - 1], self.cursor[i]
        if tb - ta > 0.12:
            return (xa, ya)            # a pause: stay put
        f = (s - ta) / (tb - ta) if tb > ta else 1
        return (xa + (xb - xa) * f, ya + (yb - ya) * f)

    def camera_at(self, s):
        x, y, z = 640.0, 360.0, 1.0
        for e in self.of("camera"):
            if e["t"] > s:
                break
            f = ease((s - e["t"]) / max(e["dur"], 1e-3))
            x, y, z = (x + (e["x"] - x) * f, y + (e["y"] - y) * f,
                       z + (e["zoom"] - z) * f)
        return x, y, z

    def latest(self, kind, s):
        found = None
        for e in self.of(kind):
            if e["t"] <= s:
                found = e
        return found


# ---- Overlays -----------------------------------------------------------------

CURSOR = [(3, 2), (3, 19), (7.5, 14.8), (10.6, 21.5), (13.4, 20.3),
          (10.3, 13.7), (16.5, 13.7)]


def draw_cursor(img, x, y, scale):
    d = ImageDraw.Draw(img)
    k = 1.15 * scale
    pts = [(x + (px - 3) * k, y + (py - 2) * k) for px, py in CURSOR]
    shadow = [(px + 2 * scale, py + 3 * scale) for px, py in pts]
    d.polygon(shadow, fill=(0, 0, 0, 70))
    d.polygon(pts, fill=(255, 255, 255), outline=(29, 29, 29),
              width=max(2, int(1.6 * scale)))


def draw_ripples(img, tl, s):
    d = ImageDraw.Draw(img)
    for e in tl.of("click"):
        age = s - e["t"]
        if 0 <= age < 0.55:
            f = age / 0.55
            r = (8 + 26 * f) * tl.scale
            a = int(255 * (1 - f))
            x, y = e["x"] * tl.scale, e["y"] * tl.scale
            d.ellipse([x - r, y - r, x + r, y + r],
                      outline=GOLD + (a,), width=int(4 * tl.scale))


_caption_cache = {}


def caption_image(text):
    if text in _caption_cache:
        return _caption_cache[text]
    f = font("sans", 46)
    pad_x, pad_y, bar = 40, 22, 10
    box = f.getbbox(text)
    w, h = box[2] - box[0] + 2 * pad_x + bar, 46 + 2 * pad_y + 8
    img = Image.new("RGBA", (w + 40, h + 40), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([24, 26, 24 + w, 26 + h], 22, fill=(0, 0, 0, 60))
    d.rounded_rectangle([20, 20, 20 + w, 20 + h], 22, fill=INK + (242,))
    d.rounded_rectangle([20, 20, 20 + bar + 14, 20 + h], 22,
                        fill=TEAL + (255,))
    d.rectangle([20 + bar, 20, 20 + bar + 16, 20 + h], fill=INK + (242,))
    d.text((20 + bar + pad_x - box[0], 20 + pad_y - box[1] + 4), text,
           font=f, fill=CREAM)
    _caption_cache[text] = img
    return img


def draw_caption(frame, tl, s):
    e = tl.latest("caption", s)
    if not e or not e["text"]:
        prev = [c for c in tl.of("caption") if c["t"] <= s and c["text"]]
        if not prev or not e:
            return
        age = s - e["t"]
        if age > 0.2:
            return
        e, alpha, k = prev[-1], 1 - age / 0.2, 1.0
    else:
        age = s - e["t"]
        alpha, k = min(1, age / 0.18), 0.86 + 0.14 * back_out(age / 0.35)
    img = caption_image(e["text"])
    if k != 1:
        img = img.resize((max(1, int(img.width * k)),
                          max(1, int(img.height * k))), Image.BICUBIC)
    if alpha < 1:
        img = img.copy()
        img.putalpha(img.getchannel("A").point(lambda a: int(a * alpha)))
    frame.alpha_composite(
        img, (W // 2 - img.width // 2, H - 64 - img.height
              + int(20 * (1 - min(1, age / 0.3)))))


def changed_span(old, new):
    i = 0
    while i < min(len(old), len(new)) and old[i] == new[i]:
        i += 1
    j = 0
    while j < min(len(old), len(new)) - i and old[-1 - j] == new[-1 - j]:
        j += 1
    return i, len(old) - j, len(new) - j


_code_cache = {}


def code_card(show, saved):
    key = (show["old"], show["new"], saved)
    if key in _code_cache:
        return _code_cache[key]
    f, small = font("mono", 32), font("sans", 26)
    cw = f.getlength("x")
    i, oe, ne = changed_span(show["old"], show["new"])
    lines = [(" ", "  " + show.get("before", ""), None),
             ("-", "- " + show["old"], (i + 2, oe + 2)),
             ("+", "+ " + show["new"], (i + 2, ne + 2)),
             (" ", "  " + show.get("after", ""), None)]
    row = 62
    w = int(max(f.getlength(t) for _, t, _ in lines)) + 96
    h = 84 + row * len(lines) + 26
    card = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(card)
    d.rounded_rectangle([0, 0, w - 1, h - 1], 22,
                        fill=(31, 26, 41, 255), outline=(70, 60, 88, 255),
                        width=2)
    d.text((40, 26), show.get("file", "Snakefile"), font=small,
           fill=(190, 180, 205))
    if saved:
        chip = "saved"
        cwid = small.getlength(chip) + 32
        d.rounded_rectangle([w - 40 - cwid, 20, w - 40, 62], 21,
                            fill=(53, 110, 60, 255))
        d.text((w - 40 - cwid + 16, 26), chip, font=small,
               fill=(225, 250, 215))
    for k, (kind, t, span) in enumerate(lines):
        y = 84 + k * row
        if kind == "-":
            d.rectangle([24, y - 8, w - 24, y + 50], fill=(92, 36, 34, 255))
            fg, hi = (255, 196, 184), (196, 64, 44, 255)
        elif kind == "+":
            d.rectangle([24, y - 8, w - 24, y + 50], fill=(38, 74, 42, 255))
            fg, hi = (214, 246, 190), (70, 150, 66, 255)
        else:
            fg, hi = (200, 192, 214), None
        if span and hi:
            x0 = 40 + span[0] * cw
            d.rounded_rectangle(
                [x0 - 2, y - 4, x0 + (span[1] - span[0]) * cw + 2, y + 46],
                6, fill=hi)
        d.text((40, y), t, font=f, fill=fg)
    _code_cache[key] = card
    return card


def code_overlay(frame, tl, s):
    on = None
    for e in tl.of("code"):
        if e["t"] <= s:
            on = e
    if not on:
        return frame
    if on["on"]:
        age, show = s - on["t"], on
    else:
        age = s - on["t"]
        if age > 0.3:
            return frame
        prev = [c for c in tl.of("code") if c["on"] and c["t"] <= on["t"]]
        show = prev[-1]
        age = 0.3 - age
    a = min(1, age / 0.3)
    saved = any(e["t"] <= s and e["t"] >= show["t"]
                for e in tl.of("code_saved"))
    frame = Image.blend(frame, Image.new("RGBA", (W, H), (18, 14, 24, 255)),
                        0.55 * a)
    img = code_card(show, saved)
    k = 0.92 + 0.08 * back_out(a)
    img = img.resize((int(img.width * k), int(img.height * k)),
                     Image.BICUBIC)
    if a < 1:
        img = img.copy()
        img.putalpha(img.getchannel("A").point(lambda v: int(v * a)))
    frame.alpha_composite(
        img, (W // 2 - img.width // 2, int(H * 0.42) - img.height // 2))
    return frame


# ---- Rendering ------------------------------------------------------------------


def render(tl, out, s, cache, captions=True):
    n = tl.frame_at(s)
    if cache.get("n") != n:
        cache["n"], cache["img"] = n, Image.open(
            f"{out}/frames/{n:06d}.jpg").convert("RGBA")
    img = cache["img"].copy()
    draw_ripples(img, tl, s)
    cx, cy = tl.cursor_at(s)
    draw_cursor(img, cx * tl.scale, cy * tl.scale, tl.scale)
    x, y, z = tl.camera_at(s)
    sw, sh = img.width / z, img.height / z
    left = min(max(x * tl.scale - sw / 2, 0), img.width - sw)
    top = min(max(y * tl.scale - sh / 2, 0), img.height - sh)
    frame = img.resize((W, H), Image.BICUBIC,
                       box=(left, top, left + sw, top + sh))
    frame = code_overlay(frame, tl, s)
    if captions:
        draw_caption(frame, tl, s)
    if s - tl.t0 < 0.25:                      # a quick fade in
        frame = Image.blend(Image.new("RGBA", (W, H), (0, 0, 0, 255)),
                            frame, (s - tl.t0) / 0.25)
    return frame


def frames(tl, out, captions=True):
    """The finished cut, frame by frame, with a dissolve over each cut."""
    cache, cut_from = {}, None
    for i, s in enumerate(tl.samples()):
        last = render(tl, out, s, cache, captions=captions)
        if i in tl.cuts:
            cut_from = (i, render(tl, out, tl.cuts[i], {}, captions=captions))
        if cut_from and i - cut_from[0] < DISSOLVE * FPS:
            last = Image.blend(
                cut_from[1], last,
                ease((i - cut_from[0] + 1) / (DISSOLVE * FPS)))
        yield last


def encode(frame_iter, video, crf=10, pix_fmt="yuv444p"):
    ff = imageio_ffmpeg.get_ffmpeg_exe()
    proc = subprocess.Popen(
        [ff, "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt",
         "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-c:v",
         "libx264", "-crf", str(crf), "-pix_fmt", pix_fmt, str(video)],
        stdin=subprocess.PIPE)
    n = 0
    for f in frame_iter:
        proc.stdin.write(f.convert("RGB").tobytes())
        n += 1
        if n % 300 == 0:
            print(f"  {n / FPS:5.1f} s", flush=True)
    proc.stdin.close()
    proc.wait()
    return n / FPS


def stills(out, seconds, captions=False):
    tl = Timeline(out)
    samples = tl.samples()
    paths = []
    for at in seconds:
        s = samples[min(len(samples) - 1, int(float(at) * FPS))]
        p = pathlib.Path(out) / f"still_{float(at):05.1f}.png"
        render(tl, out, s, {}, captions=captions).convert("RGB").save(p)
        paths.append(p)
    return paths


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    out, video = argv[0], argv[1]
    captions = "--no-captions" not in argv
    tl = Timeline(out)
    samples = tl.samples()
    print(f"cut {len(samples) / FPS:.1f} s, {len(tl.cuts)} cuts")
    if "--stills" in argv:
        for p in stills(out, argv[argv.index("--stills") + 1:],
                        captions=captions):
            print(p)
        return
    if video != "-":
        encode(frames(tl, out, captions=captions), video)


if __name__ == "__main__":
    main()
