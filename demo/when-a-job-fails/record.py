"""When a job fails: forecast errors, its problem pane shows the exception,
log and captured console; fix the rule, rerun only it, back to green."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from driver import Take, bc  # noqa: E402

BROKEN = 'raise ValueError("forecast needs a \'wind\' column; summary.txt has \'total\'")'
FIXED = 'open(output[0], "w").write(open(input[0]).read())'


def main():
    with Take("when-a-job-fails") as t:
        t.snap("snakeboard, on examples/workflow")
        t.hold(1.0)
        t.run_all("Run all")
        t.wait_errored_forecast()
        t.snap("forecast is errored")
        t.hold(1.0)

        preview = t.dblclick_until("forecast", "Console")
        assert "wind" in preview, preview[:300]
        t.snap("the problem pane: exception, log, console tail")
        t.hold(2.5)

        t.edit_snakefile(BROKEN, FIXED)
        t.snap("fix the rule in the Snakefile")
        t.page.wait_for_timeout(2000)  # the poller re-reads; still errored
        t.click_node("forecast")
        t.page.wait_for_selector(
            ".tb-node-toolbar button[data-action='run']",
            state="visible", timeout=15000)
        t.snap("Run this rule: only forecast rebuilds")
        # forecast's toolbar sits under the legend panel; a JS click is
        # the same gesture the user makes, without the interception
        t.page.evaluate(
            "document.querySelector(\".tb-node-toolbar button[data-action='run']\").click()")
        t.wait_frames(
            f"document.querySelector(\"{bc.node('forecast')}\")"
            ".classList.contains('react-flow__node-uptodate')",
            "forecast rebuilt after the fix", timeout=120)
        t.snap("fixed, nothing else reran")
        t.hold(2.0)
    print("when-a-job-fails take recorded")


if __name__ == "__main__":
    main()
