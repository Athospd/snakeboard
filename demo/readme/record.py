"""The README hero take: run all, change `count`'s param, watch the board
mark it (and its downstream) outdated with the reason, then rebuild only
that rule. Recorded on examples/workflow (forecast fails on purpose; the
hero is about `count`)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from driver import Take, bc  # noqa: E402


def main():
    with Take("readme") as t:
        t.snap("snakeboard, on examples/workflow")
        t.hold(1.5)
        t.run_all("Run all: watch it arrive job by job")
        t.wait_errored_forecast()
        t.snap("built (forecast fails on purpose)")
        t.hold(1.5)

        t.edit_snakefile("factor=2", "factor=3")
        t.snap("count's param: factor 2 -> 3")
        t.wait_frames(
            f"document.querySelector(\"{bc.node('count')}\")"
            ".classList.contains('react-flow__node-outdated')",
            "count outdated after the param change", timeout=90)
        t.snap("the poller noticed on its own")
        t.hold(1.0)

        t.click_node("count")
        t.page.wait_for_timeout(1200)
        t.snap("why: params changed, before 2 now 3")
        t.hold(2.5)

        t.page.wait_for_selector(
            ".tb-node-toolbar button[data-action='run']",
            state="visible", timeout=15000)
        t.snap("Run this rule: only count rebuilds")
        t.page.click(".tb-node-toolbar button[data-action='run']")
        t.wait_frames(
            f"document.querySelector(\"{bc.node('count')}\")"
            ".classList.contains('react-flow__node-uptodate')",
            "count rebuilt with the new params", timeout=180)
        t.click_node("slow")
        t.click_node("count")
        t.page.wait_for_timeout(1200)
        t.snap("count rebuilt; slow/table/summary stay outdated until run")
        t.hold(2.0)
    print("readme take recorded")


if __name__ == "__main__":
    main()
