"""Watching a run you didn't start (#6, the article's GIF): the board
runs in read-only watch mode against the newest log; a plain
`snakemake` run (no logger plugin) starts in the same folder from
another "terminal", and the board joins it mid-flight and mirrors
it live to the failure."""
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from driver import Take, bc  # noqa: E402


def main():
    with Take("watching", watch=True) as t:
        proc = subprocess.Popen(
            [sys.executable, "-m", "snakemake", "--cores", "2"],
            cwd=t.wf, stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
        try:
            # join mid-run: wait until the watched board shows count live
            t.until(t.node_has_class("count", "running"), timeout=180)

            t.start_take()
            t.hold(0.8)

            # already under way when we arrive: zoom the live rules and
            # ride the rest of the run in real time (no cuts: watching
            # is the point)
            t.frame_on([bc.node("slow"), bc.node("count")], max_zoom=1.7)
            t.hold(2.0)
            t.home()
            t.hold(1.5)
            t.until(t.node_has_class("forecast", "errored"),
                    what="forecast errored in the watched run",
                    timeout=300)
            t.cam_on(bc.node("forecast"), 1.8)
            t.hold(1.2)
            t.home()

            # its problem, from the watched log
            t.click_node("forecast")
            t.preview_cut("RuleException")
            t.frame_on("#preview_note > *", max_h=430, max_zoom=1.8)
            t.hold(2.0)
            t.home()
            t.hold(1.2)

            t.finish_take()
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=30)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=30)
    print("watching take recorded")


if __name__ == "__main__":
    main()
