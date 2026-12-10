# The demo recordings

Real recordings of the board, in headless Chromium, on the example
workflow (`examples/workflow` — `forecast` fails on purpose, and several
takes use that). Like targetsboard's takes, every recording is in
**Nord dark** (the driver forces `SNAKEBOARD_THEME=Nord` and opens
`?mode=dark`). Each take is a folder with a `record.py`; the shared
driver (`driver.py`) reuses the browser checks' helpers
(`tests/browser_check.py`), so a take drives the board exactly as the
tests do. GIFs are published to the [`media`
branch](https://github.com/Athospd/snakeboard/tree/media/demo); the
frames, GIFs and videos are **not** committed on `main` (each take's
`build/` is gitignored).

| Take | Output | What it shows |
|---|---|---|
| `readme/` | `readme.gif` | The README/PyPI hero: Run all, then `count`'s param change (`factor=2` → `3`) marks it and its downstream outdated with the reason, and only `count` is rebuilt. ~20 s at 960 px |
| `when-a-job-fails/` | `when-a-job-fails.gif` | `forecast` errored; its problem pane (exception, log, captured console); fix the rule, rerun only it |
| `looking-at-outputs/` | `looking-at-outputs.gif` | On `preview-gallery`: `table.csv` as an interactive table, `plot.png` embedded, `nested.json` as a tree, a scripted HTML report page in its sandbox, and `frame.pkl` summarized |
| `why-it-reruns/` | `why-it-reruns.gif` | The details pane's specific sentences after a param change: "before: 2 now: 3", downstream outdated |
| `running/` | `running.gif` | Run all live job by job, Stop mid-run (lock freed), Run all again completes |
| `walkthrough/` | `walkthrough.mp4` | The full tour as one video: run, failure, previews, unfold, param change, single-rule rebuild |

## Rebuilding a take

From a checkout, with the board installed non-editable (the logger
plugin must be discoverable):

```sh
pip install .
pip install ".[test]" imageio-ffmpeg   # Playwright + Pillow + ffmpeg
python -m playwright install chromium  # once, locally
python demo/gif.py readme              # record, then build build/readme.gif
python demo/gif.py readme --no-record  # rebuild the GIF from existing frames
python demo/gif.py walkthrough --video # record the video take, convert to mp4
```

It needs Chromium (Playwright's build), Pillow, and — for the video
take only — imageio-ffmpeg (which brings its own ffmpeg).

## Checking a take without watching it

```sh
python demo/sheet.py readme sheet.png        # every 12th frame, in a grid
python demo/sheet.py readme sheet.png 6      # denser, with a smaller step
```

## Files

| File | Role |
|---|---|
| `driver.py` | The shared `Take` driver: board server on a throwaway workflow copy, screenshots + captions (`build/captions.json`) |
| `gif.py` | Frames (+ captions) → 960 px GIF, or recorded video → mp4 |
| `sheet.py` | Contact sheets, to review a take |
| `<take>/record.py` | The take's scenes, in order |

An interactive alternative for one-off takes: drive the board with
[chrome-devtools-mcp](https://github.com/ChromeDevTools/chrome-devtools-mcp)
(the official DevTools-for-agents MCP server; needs Node + Chrome) and
capture with its `screencast_start`/`screencast_stop` (mp4) and
`take_screenshot`. The scripted Playwright takes above stay canonical —
they rebuild identically anywhere, which an agent-driven session does not.

Publishing a rebuilt GIF: put it on the `media` branch at
`demo/<name>.gif` (the README links the hero from there), e.g. with a
worktree of that branch. Keep file sizes in the low single-digit MB:
960 px and 128 colours are the tuned settings in `gif.py`.
