"""Looking at outputs: table.csv as a table, count's recorded metadata,
then unfold count into its three jobs and open one."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from driver import Take, bc  # noqa: E402


def main():
    with Take("looking-at-outputs") as t:
        t.snap("snakeboard, on examples/workflow")
        t.hold(1.0)
        t.run_all("Run all")
        t.wait_errored_forecast()

        preview = t.dblclick_until("table", "sample")
        assert "table.csv" in preview and "count" in preview, preview[:300]
        t.snap("table.csv, previewed as a table")
        t.hold(2.5)

        preview = t.dblclick_until("count", 'params: ["2"]')
        t.snap("count's output, with its recorded metadata (params)")
        t.hold(2.5)

        t.click_node("slow")
        t.click_node("count")
        t.page.wait_for_selector(
            ".tb-node-toolbar button[data-action='unfold']",
            state="visible", timeout=15000)
        t.snap("unfold count into its jobs")
        t.page.click(".tb-node-toolbar button[data-action='unfold']")
        bc.wait_for(t.page,
                    "document.querySelectorAll('.tb-branch').length === 3",
                    "count unfolds into its 3 jobs", timeout=20)
        t.page.locator(".tb-branch").first.click()
        t.page.wait_for_timeout(1000)
        t.snap("one job: its own inputs, wildcards, status")
        t.hold(2.5)
        t.page.keyboard.press("Escape")
        t.page.wait_for_timeout(800)
        t.snap("Escape folds it back")
        t.hold(1.5)
    print("looking-at-outputs take recorded")


if __name__ == "__main__":
    main()
