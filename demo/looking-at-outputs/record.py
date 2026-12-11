"""Looking at outputs (#24): staged fully built on preview-gallery; the
camera lives on the preview pane — an interactive table, an embedded
plot, a JSON tree, a scripted HTML report page in its sandbox, and a
pickle summary — each beat framed on the pane, wide shots only to move.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from driver import ROOT, Take, bc  # noqa: E402


def _frame_pane(t, hold=2.0, max_h=460):
    t.frame_on(".tb-preview-card", max_h=max_h, max_zoom=1.7)
    t.hold(hold)
    t.home()


def main():
    gallery = ROOT / "examples" / "preview-gallery"
    with Take("looking-at-outputs", workflow=gallery, n_rules=13) as t:
        # Off-camera: build the whole gallery.
        t.stage_run_all()
        bc.wait_for(
            t.page,
            "document.querySelectorAll('.react-flow__node-uptodate')"
            ".length === 13", "the whole gallery built", timeout=180)
        bc.wait_for(t.page, t.run_over_js(), "the run has ended",
                    timeout=90)
        t.dismiss()

        t.start_take()
        t.hold(0.8)

        t.dblclick_until("table_csv", "table.csv")
        t.page.wait_for_selector("#preview iframe", timeout=15000)
        _frame_pane(t, hold=2.0, max_h=600)

        t.dblclick_until("plot", "plot.png")
        t.page.wait_for_selector("#preview img[src^='data:image']",
                                 timeout=15000)
        # the recorded code metadata is long; scroll the pane to the image
        t.page.evaluate(
            "(() => { let el = document.querySelector('#preview img');"
            " while (el) { el.scrollTop = el.scrollHeight;"
            "   el.scrollIntoView({block: 'center'});"
            "   el = el.parentElement; } })()")
        t.hold(0.4)
        t.frame_on("#preview img", pad=24, max_zoom=1.8)
        t.hold(2.2)
        t.home()

        # the Command tab: the code that built this output, recorded
        t.click('#preview_tabs a[data-value="sb_cmd"]', dur=0.4)
        t.hold(0.4)
        _frame_pane(t, hold=2.0, max_h=560)
        t.click('#preview_tabs a[data-value="sb_out_0"]', dur=0.4)

        t.dblclick_until("nested_json", "dict · 2 keys")
        # expand the JSON tree (it renders collapsed), tag its tail and
        # scroll it into the framing
        t.js("(() => { const p = document.getElementById('preview');"
             " p.querySelectorAll('details').forEach(d => { d.open = true; });"
             " const ds = p.querySelectorAll('details');"
             " let el = ds[ds.length - 1];"
             " if (el) { el.id = 'demo-tree'; }"
             " while (el) { el.scrollTop = el.scrollHeight;"
             "   el.scrollIntoView({block: 'center'});"
             "   el = el.parentElement; } })()")
        t.hold(0.4)
        t.frame_on("#demo-tree", pad=24, max_zoom=1.6)
        t.hold(2.0)
        t.home()

        t.click_node("interactive_page", double=True)
        t.skip(True)
        t.page.frame_locator("#preview iframe").get_by_text(
            "the script ran").wait_for(timeout=15000)
        t.hold(0.25)
        t.skip(False)
        t.frame_on("#preview iframe", pad=24, max_zoom=1.5)
        t.hold(2.2)
        t.home()

        t.dblclick_until("frame_pickle", "3 items")
        _frame_pane(t, hold=2.0)

        t.hold(1.0)
        t.finish_take()
    print("looking-at-outputs take recorded")


if __name__ == "__main__":
    main()
