# The demo recordings

Real recordings of the board, in headless Chromium, targetsboard-style
(`targetsboard/demo/gif.py` + `gif-take.R` + `v3/assemble.py`, ported to
Playwright/Python in #24). Every take is recorded in **Nord dark** (the
driver forces `SNAKEBOARD_THEME=Nord` and opens `?mode=dark`), 1280x720
CSS at device scale 2, as a continuous CDP screencast — and rendered in
post with the cursor, click ripples, a cutting/zooming camera, skipped
waits and code cards for Snakefile edits. GIFs are 960x540 at 10 fps
(mpdecimate + a shared 128-colour palette, no dither), captions off —
the camera framing carries the story, exactly as upstream's GIFs.

The interesting state is **staged off-camera** before recording starts
(built, errored, mid-run — see `stage_built()` in `driver.py`), so each
take opens on its own subject instead of an empty board.

| Take | Output | What it shows |
|---|---|---|
| `readme/` | `readme.gif` | The README/PyPI hero: staged built; a code card changes `count`'s `factor` param, the board marks it outdated with the reason in its details ("before: 2 now: 3"), and only `count` is rebuilt from its toolbar. ~13 s |
| `when-a-job-fails/` | `when-a-job-fails.gif` | Staged with `forecast` errored: zoom the red node, the Problems tab framed, its row clicked to the details (exception, log path), the value pane's captured console, a code card fixes the rule, rerun only it |
| `why-it-reruns/` | `why-it-reruns.gif` | Opens on `count`'s up-to-date details (no reason); the param change on a code card; then the specific sentences — "before: 2 now: 3" for `count`, "input files updated by another job" downstream for `table`. Ends reading reasons |
| `running/` | `running.gif` | Staged mid-run: recording starts with `slow` live; zoom it while branches count up, Stop kills the run (lock freed), Run all again restarts live and completes |
| `looking-at-outputs/` | `looking-at-outputs.gif` | Staged fully built on `preview-gallery`; the camera lives on the preview pane: an interactive table, an embedded plot, an expanded JSON tree, a scripted HTML report page in its sandbox, and a pickle summary |
| `watching/` | `watching.gif` | Watch mode (#6): a read-only board joins a plain `snakemake` run (started from the take's subprocess, no logger) mid-flight via `--log latest` and mirrors it live to the failure — the "Watching a run you didn't start" article's GIF |
| `walkthrough/` | `walkthrough.mp4` (+ captionless `.gif`) | The full tour as one captioned video: run all (sped up), the failed rule's problem pane, a table preview framed on its iframe, unfold a rule into its jobs, a param change on a code card, single-rule rebuild |

GIFs are published to the [`media`
branch](https://github.com/Athospd/snakeboard/tree/media/demo); neither
the frames nor the GIFs/videos are committed on `main` (each take's
`build/` is gitignored).

## Rebuilding a take

From a checkout, with the board installed non-editable (the logger
plugin must be discoverable):

```sh
pip install .
pip install ".[test]" imageio-ffmpeg   # Playwright + Pillow + ffmpeg
python -m playwright install chromium  # once, locally
python demo/gif.py readme              # record, then build build/readme.gif
python demo/gif.py readme --no-record  # reuse the recording in build/
python demo/gif.py readme --no-record --gif-only  # reuse the render too
python demo/gif.py walkthrough --video # the captioned mp4
python demo/gif.py readme --stills 2 6 10  # finished-cut frames, to check
```

Set `SNAKEBOARD_DEMO_STAGE_ROOT` (e.g. `C:\sbgif`) to stage workflow
copies under that folder instead of `%TEMP%`, so paths the board
displays (its address bar) name no user — `readme-clean.gif` on
`media` was recorded that way for sharing outside the project (#39).

## Checking a take without watching it

```sh
python demo/sheet.py readme sheet.png      # a rendered frame every 3 s
python demo/sheet.py readme sheet.png 1.5  # denser
```

## Files

| File | Role |
|---|---|
| `driver.py` | The shared `Take`: board server on a throwaway workflow copy, CDP screencast + event log (cursor track, clicks, camera, skips, speeds, code cards), staging helpers that run before `start_take()` |
| `assemble.py` | The post render: 30 fps samples through speed ramps and skip cuts (dissolve over a cut), cursor + ripples under the camera crop, code-card overlay, captions for `--video` |
| `gif.py` | Record → render → intermediate mp4 → 960 px palette GIF (or `--video` mp4); `--stills` prints finished-cut frames |
| `sheet.py` | Contact sheets of the *rendered* cut, picked by time |
| `<take>/record.py` | The take's staging and scenes, in order |

Publishing a rebuilt artifact: put it on the `media` branch at
`demo/<name>.gif` (the README and docs articles link from there), e.g.
with a worktree of that branch. Keep file sizes in the low single-digit
MB: 960 px, 10 fps and 128 colours are the tuned settings in `gif.py`.

An interactive alternative for one-off takes: drive the board with
[chrome-devtools-mcp](https://github.com/ChromeDevTools/chrome-devtools-mcp)
(the official DevTools-for-agents MCP server; needs Node + Chrome) and
capture with its `screencast_start`/`screencast_stop` (mp4) and
`take_screenshot`. The scripted Playwright takes above stay canonical —
they rebuild identically anywhere, which an agent-driven session does not.
