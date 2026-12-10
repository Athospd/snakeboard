"""Looking at outputs: the rich-preview showcase on preview-gallery —
an interactive table, an embedded plot, a scripted HTML report page
in its sandbox, a JSON tree, and a pickle summary, all in Nord dark."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from driver import ROOT, Take, bc  # noqa: E402


def main():
    gallery = ROOT / "examples" / "preview-gallery"
    with Take("looking-at-outputs", workflow=gallery, n_rules=13) as t:
        t.snap("snakeboard, on preview-gallery")
        t.hold(1.0)
        t.run_all("Run all: one output of every kind")
        t.wait_frames(
            "document.querySelectorAll('.react-flow__node-uptodate').length === 13",
            "the whole gallery built", timeout=180)
        t.snap("built: table, plot, report, JSON, pickle…")
        t.hold(1.0)

        preview = t.dblclick_until("table_csv", "a,b")
        assert "a,b" in preview, preview[:300]
        t.snap("table.csv as an interactive table")
        t.hold(2.5)

        t.dblclick_until("plot", "plot.png", )
        t.page.wait_for_selector("#preview img[src^='data:image']",
                                 timeout=15000)
        # the recorded code metadata is long; scroll the pane to the image
        t.page.evaluate(
            "(() => { let el = document.querySelector('#preview img');"
            " while (el) { el.scrollTop = el.scrollHeight;"
            "   el.scrollIntoView({block: 'center'}); el = el.parentElement; }"
            " })()")
        t.page.wait_for_timeout(600)
        t.snap("plot.png, embedded as an image")
        t.hold(2.5)

        t.dblclick_until("nested_json", "coef")
        t.snap("nested.json as a collapsible tree")
        t.hold(2.5)

        t.page.dblclick(bc.node("interactive_page"))
        t.page.wait_for_selector("#preview iframe", timeout=15000)
        t.page.frame_locator("#preview iframe").get_by_text(
            "the script ran").wait_for(timeout=15000)
        t.snap("an HTML report page — its script runs, sandboxed")
        t.hold(2.5)

        t.dblclick_until("frame_pickle", "3 items")
        t.snap("frame.pkl, summarized")
        t.hold(2.0)
    print("looking-at-outputs take recorded")


if __name__ == "__main__":
    main()
