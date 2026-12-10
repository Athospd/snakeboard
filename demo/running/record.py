"""Running your pipeline: Run all goes live job by job, Stop kills the
run mid-slow and frees the lock, and a second Run all completes."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from driver import Take, bc  # noqa: E402


def main():
    with Take("running") as t:
        t.snap("snakeboard, on examples/workflow")
        t.hold(1.0)
        t.run_all("Run all: live, job by job")
        t.wait_frames(
            f"document.querySelector(\"{bc.node('slow')}\")"
            ".classList.contains('react-flow__node-running')",
            "slow shows running", timeout=90)
        t.snap("slow is running; branches count up live")
        t.hold(1.5)

        t.snap("Stop: the whole job tree dies, the lock frees")
        t.page.click("#stop")
        t.wait_frames(
            "document.getElementById('info').innerText.includes('run going: False')",
            "Stop ends the run", timeout=60)
        t.snap("stopped: nothing left running")
        t.hold(1.5)

        t.run_all("Run all again: starts cleanly")
        t.wait_errored_forecast()
        t.snap("completed (forecast fails on purpose)")
        t.hold(1.5)
    print("running take recorded")


if __name__ == "__main__":
    main()
