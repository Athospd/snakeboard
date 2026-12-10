"""Why a rule reruns: after a build, change count's param and read the
details pane's specific sentences — params have changed (before/after) —
with slow, table and summary outdated downstream of it."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from driver import Take, bc  # noqa: E402


def main():
    with Take("why-it-reruns") as t:
        t.snap("snakeboard, on examples/workflow")
        t.hold(1.0)
        t.run_all("Run all")
        t.wait_errored_forecast()

        t.click_node("count")
        t.page.wait_for_timeout(1200)
        t.snap("count, up to date: its details say so")
        t.hold(2.0)

        t.edit_snakefile("factor=2", "factor=3")
        t.snap("change factor 2 -> 3 in the Snakefile")
        t.wait_frames(
            f"document.querySelector(\"{bc.node('count')}\")"
            ".classList.contains('react-flow__node-outdated')",
            "count outdated after the param change", timeout=90)
        t.click_node("slow")
        t.click_node("count")
        t.page.wait_for_timeout(1200)
        t.snap("count: 'Params have changed... before: 2 now: 3'")
        t.hold(3.0)

        t.dblclick_until("count", "(params changed)")
        t.snap("the same reason, next to the output and its provenance")
        t.hold(2.5)
    print("why-it-reruns take recorded")


if __name__ == "__main__":
    main()
