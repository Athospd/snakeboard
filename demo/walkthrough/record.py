"""The walkthrough video (#24): one continuous captioned tour on the same
engine as the GIFs — run all (sped up), the failed rule's problem pane,
a table preview, unfold a rule into its jobs, a param change, and a
single-rule rebuild. Rendered with captions (`demo/gif.py walkthrough
--video`); run without --video for a captionless GIF cut.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from driver import Take, bc  # noqa: E402


def main():
    with Take("walkthrough") as t:
        t.start_take()
        t.caption("snakeboard: a live board for a Snakemake pipeline")
        t.hold(1.2)

        t.caption("Run all: statuses arrive job by job")
        t.click("#run_all", dur=0.5)
        t.speed(3)
        t.until(t.node_has_class("forecast", "errored"), timeout=180)
        t.speed(1)
        t.wait_cut(t.run_over_js(), timeout=90)
        t.cam_on(bc.node("forecast"), 1.6)
        t.hold(1.2)
        t.home()

        t.caption("forecast failed: open its problem pane")
        t.click_node("forecast", double=True)
        t.preview_cut("Console")
        t.frame_on("#preview > *", max_h=430, max_zoom=1.8, caption_band=True)
        t.hold(2.5)
        t.home()

        t.caption("every output previews in place: table.csv as a table")
        t.dblclick_until("table", "sample")
        t.page.wait_for_selector("#preview iframe", timeout=15000)
        t.js("(() => { let el = document.querySelector('#preview iframe');"
             " while (el) { el.scrollTop = el.scrollHeight;"
             "   el.scrollIntoView({block: 'center'});"
             "   el = el.parentElement; } })()")
        t.hold(0.4)
        t.frame_on("#preview iframe", pad=24, max_zoom=1.7,
                   caption_band=True)
        t.hold(2.5)
        t.home()

        t.caption("a pattern rule unfolds into its wildcard jobs")
        t.click_node("count")
        t.until('document.querySelector(".tb-node-toolbar '
                'button[data-action=\'unfold\']") !== null', timeout=15)
        t.frame_on([".tb-node-toolbar", bc.node("count"), bc.node("slow")],
                   max_zoom=1.7, caption_band=True)
        t.hold(0.5)
        t.click(".tb-node-toolbar button[data-action='unfold']", dur=0.4)
        t.until("document.querySelectorAll('.tb-branch').length === 3",
                timeout=20)
        t.frame_on(".tb-branch", max_zoom=1.6, caption_band=True)
        t.hold(2.0)
        t.home()
        t.page.keyboard.press("Escape")
        t.hold(0.4)

        t.caption("change count's param: factor 2 -> 3")
        t.code_card("Snakefile", before="    params:",
                    old="        factor=2,", new="        factor=3,")
        t.hold(1.4)
        t.edit_snakefile("factor=2", "factor=3")
        t.code_saved()
        t.hold(0.8)
        t.code_off()
        t.wait_cut(t.node_has_class("count", "outdated"), timeout=90)

        t.caption("the board notices on its own, and says why")
        t.click_node("count")
        t.preview_cut("before: 2 now: 3")
        t.frame_on("#preview > *", max_h=420, max_zoom=1.8, caption_band=True)
        t.hold(2.5)
        t.home()

        t.caption("only count rebuilt. pip install snakeboard")
        t.until('document.querySelector(".tb-node-toolbar '
                'button[data-action=\'run\']") !== null', timeout=15)
        t.frame_on([".tb-node-toolbar", bc.node("count"), bc.node("slow")],
                   max_zoom=1.9, caption_band=True)
        t.hold(0.5)
        t.click(".tb-node-toolbar button[data-action='run']", dur=0.4)
        t.wait_cut(t.node_has_class("count", "uptodate"), timeout=180)
        t.home()
        t.hold(1.5)

        t.finish_take()
    print("walkthrough take recorded")


if __name__ == "__main__":
    main()
