"""The walkthrough video: one continuous tour — run all, the failed rule's
problem pane, a table preview, unfold a rule into its jobs, change a param
and rebuild only that rule. Recorded as video (demo/gif.py walkthrough
--video); frames are captured too, so a GIF cut can be made from it."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from driver import Take, bc  # noqa: E402


def main():
    with Take("walkthrough", video=True) as t:
        t.snap("snakeboard: a live board for a Snakemake pipeline")
        t.hold(1.5)
        t.run_all("Run all: statuses arrive job by job")
        t.wait_errored_forecast()
        t.click_node("forecast")
        t.page.wait_for_timeout(1000)
        t.snap("forecast failed: open its problem pane")

        preview = t.dblclick_until("forecast", "Console")
        assert "wind" in preview, preview[:300]
        t.snap("exception, job log and captured console, in one place")
        t.hold(2.5)

        preview = t.dblclick_until("table", "sample")
        assert "table.csv" in preview, preview[:300]
        t.snap("every output previews in place: table.csv as a table")
        t.hold(2.5)

        t.click_node("slow")
        t.click_node("count")
        t.page.wait_for_selector(
            ".tb-node-toolbar button[data-action='unfold']",
            state="visible", timeout=15000)
        t.page.click(".tb-node-toolbar button[data-action='unfold']")
        bc.wait_for(t.page,
                    "document.querySelectorAll('.tb-branch').length === 3",
                    "count unfolds into its 3 jobs", timeout=20)
        t.snap("a pattern rule unfolds into its wildcard jobs")
        t.hold(2.0)
        t.page.keyboard.press("Escape")

        t.edit_snakefile("factor=2", "factor=3")
        t.snap("change count's param: factor 2 -> 3")
        t.wait_frames(
            f"document.querySelector(\"{bc.node('count')}\")"
            ".classList.contains('react-flow__node-outdated')",
            "count outdated after the param change", timeout=90)
        t.snap("the board notices on its own, and says why")
        t.click_node("count")
        t.page.wait_for_timeout(1200)
        t.snap("'Params have changed... before: 2 now: 3'")
        t.hold(2.5)
        t.page.wait_for_selector(
            ".tb-node-toolbar button[data-action='run']",
            state="visible", timeout=15000)
        t.page.click(".tb-node-toolbar button[data-action='run']")
        t.wait_frames(
            f"document.querySelector(\"{bc.node('count')}\")"
            ".classList.contains('react-flow__node-uptodate')",
            "count rebuilt with the new params", timeout=180)
        t.click_node("slow")
        t.click_node("count")
        t.page.wait_for_timeout(1200)
        t.snap("only count rebuilt. pip install snakeboard")
        t.hold(2.5)
    print("walkthrough take recorded")


if __name__ == "__main__":
    main()
