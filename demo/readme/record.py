"""The README hero take (#24): staged built; a code card changes `count`'s
`factor` param on camera, the board marks it outdated with the reason in
its details, and only `count` is rebuilt from its node toolbar. Wide shot
only at the open and the close; every beat framed on its subject.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from driver import Take, bc  # noqa: E402


def main():
    with Take("readme") as t:
        t.stage_built()
        t.start_take()
        t.hold(0.8)

        # The param change, as a code card over the dimmed board.
        t.code_card("Snakefile", before="    params:",
                    old="        factor=2,", new="        factor=3,")
        t.hold(1.4)
        t.edit_snakefile("factor=2", "factor=3")
        t.code_saved()
        t.hold(0.8)
        t.code_off()

        # The poller notices; cut the wait, land on the amber node.
        t.wait_cut(t.node_has_class("count", "outdated"), timeout=90)
        t.cam_on(bc.node("count"), 1.8)
        t.hold(1.0)
        t.home()

        # Why, in its details: params changed, before 2 now 3.
        t.click_node("count")
        t.preview_cut("before: 2 now: 3")
        t.frame_on("#preview_note > *", max_h=420, max_zoom=1.8)
        t.hold(2.2)
        t.home()

        # Rerun only this rule, from its toolbar.
        t.until('document.querySelector(".tb-node-toolbar '
                'button[data-action=\'run\']") !== null', timeout=15)
        t.frame_on([".tb-node-toolbar", bc.node("count"), bc.node("slow")],
                   max_zoom=1.9)
        t.hold(0.5)
        t.click(".tb-node-toolbar button[data-action='run']", dur=0.4)
        t.wait_cut(t.node_has_class("count", "uptodate"), timeout=180)
        t.home()
        t.hold(0.6)

        # Back up to date; slow/table/summary stay outdated until run.
        t.click_node("count")
        t.preview_cut("count — uptodate")
        t.frame_on("#preview_card > *", max_h=380, max_zoom=1.8)
        t.hold(1.8)
        t.home()
        t.hold(1.4)

        t.finish_take()
    print("readme take recorded")


if __name__ == "__main__":
    main()
