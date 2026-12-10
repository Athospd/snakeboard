"""Why a rule reruns (#24): staged built; opens on `count`'s up-to-date
details (no reason), a code card changes its `factor` param on camera,
then the details pane zoomed on the specific sentence — "before: 2 now:
3" — and `table`'s downstream reason. Ends reading reasons; no rerun.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from driver import Take, bc  # noqa: E402


def main():
    with Take("why-it-reruns") as t:
        t.stage_built()
        t.start_take()
        t.hold(0.8)

        # count, up to date: its details say so, and nothing more.
        t.click_node("count")
        t.preview_cut("count — uptodate")
        t.frame_on("#preview_card > *", max_h=380, max_zoom=1.8)
        t.hold(2.0)
        t.home()

        # The param change, as a code card over the dimmed board.
        t.code_card("Snakefile", before="    params:",
                    old="        factor=2,", new="        factor=3,")
        t.hold(1.4)
        t.edit_snakefile("factor=2", "factor=3")
        t.code_saved()
        t.hold(0.8)
        t.code_off()

        # The poller notices on its own; the wait is cut out.
        t.wait_cut(t.node_has_class("count", "outdated"), timeout=90)
        t.cam_on(bc.node("count"), 1.8)
        t.hold(1.0)
        t.home()

        # count's reason, in its details: before 2, now 3.
        t.click_node("count")
        t.preview_cut("before: 2 now: 3")
        t.frame_on("#preview_note > *", max_h=420, max_zoom=1.8)
        t.hold(2.2)
        t.home()

        # Downstream: table is outdated because count's outputs moved.
        t.click_node("table")
        t.preview_cut("Input files updated by another job")
        t.frame_on("#preview_note > *", max_h=420, max_zoom=1.8)
        t.hold(2.2)
        t.home()
        t.hold(1.2)

        t.finish_take()
    print("why-it-reruns take recorded")


if __name__ == "__main__":
    main()
