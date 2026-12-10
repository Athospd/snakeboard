"""Running your pipeline (#24): staged *mid-run* — recording starts with
`slow` live on the board. Zoom it while its branches count up, Stop kills
the run and frees the lock, and a second Run all (sped up, wait cut)
completes. Opens on a running pipeline, unlike every other take.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from driver import Take, bc  # noqa: E402


def main():
    with Take("running") as t:
        # Off-camera: start the run, wait until `slow` is live on the board.
        t.stage_run_all()
        bc.wait_for(t.page, t.node_has_class("slow", "running"),
                    "slow running (staging)", timeout=120)

        t.start_take()
        t.hold(0.8)

        # Live: zoom the running rule and its upstream while it works.
        t.frame_on([bc.node("slow"), bc.node("count")], max_zoom=1.7)
        t.hold(2.0)
        t.home()

        # Stop: the whole job tree dies, the lock frees.
        t.click("#stop", dur=0.5)
        t.wait_cut(t.run_over_js(), timeout=90)
        t.hold(0.8)

        # Run all again: watch it restart (sped up), then cut to the end.
        t.click("#run_all", dur=0.5)
        t.speed(3)
        t.until(t.node_has_class("slow", "running"), timeout=120)
        t.speed(1)
        t.cam_on(bc.node("slow"), 1.6)
        t.hold(1.2)
        t.home()
        t.wait_cut(f"{t.node_has_class('forecast', 'errored')} && "
                   f"{t.run_over_js()}", timeout=180)
        t.home()
        t.hold(1.6)

        t.finish_take()
    print("running take recorded")


if __name__ == "__main__":
    main()
