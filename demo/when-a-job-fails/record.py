"""When a job fails (#24): staged with `forecast` errored. Zoom the red
node, the Problems tab framed, its row clicked through to the problem
pane (exception, log, captured console), a code card fixes the rule, and
only `forecast` reruns from its toolbar — back to green.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from driver import Take, bc  # noqa: E402

BROKEN = 'raise ValueError("forecast needs a \'wind\' column; summary.txt has \'total\'")'
FIXED = 'open(output[0], "w").write(open(input[0]).read())'


def _problem_row_center(t):
    return t.js(
        "(() => { const host = document.getElementById('problems');"
        " const els = [...host.querySelectorAll('*')].filter(e => {"
        "   const b = e.getBoundingClientRect();"
        "   return b.width > 0 && b.height > 0 && e.innerText"
        "     && e.innerText.includes('forecast'); });"
        " if (!els.length) return null;"
        " els.sort((a, b) => a.getBoundingClientRect().height"
        "   - b.getBoundingClientRect().height);"
        " const b = els[0].getBoundingClientRect();"
        " return [b.x + b.width / 2, b.y + b.height / 2]; })()")


def main():
    with Take("when-a-job-fails") as t:
        t.stage_built()
        t.start_take()
        t.hold(0.8)

        # forecast is red.
        t.cam_on(bc.node("forecast"), 1.8)
        t.hold(1.2)
        t.home()

        # The Problems tab lists it.
        t.select_tab("problems")
        t.until("document.getElementById('problems').innerText"
                ".includes('forecast')", timeout=20)
        t.frame_on("#problems", max_zoom=1.7)
        t.hold(1.8)

        # Its row: the board switches to Board and opens its problem pane.
        at = _problem_row_center(t)
        if at:
            t.click(at=tuple(at), dur=0.4)
        else:
            t.home()
            t.click_node("forecast", double=True)
        t.preview_cut("RuleException")
        t.frame_on("#preview_note > *", max_h=430, max_zoom=1.8)
        t.hold(1.8)
        t.home()

        # Double-click: the value pane's problem view, with the console
        # the board captured while the job ran (details mode has none).
        t.click_node("forecast", double=True)
        t.preview_cut("Console")
        t.frame_on("#preview_note > *", max_h=430, max_zoom=1.8)
        t.hold(1.6)

        # The captured console: tag its <pre>, scroll to it, frame it.
        t.js("(() => { const el = [...document.querySelectorAll("
             "'#preview pre')].find(p => p.innerText.includes('jobid:'));"
             " if (el) { el.id = 'demo-console';"
             " el.scrollIntoView({block: 'center'}); } })()")
        t.hold(0.4)
        if t.js("!!document.getElementById('demo-console')"):
            t.frame_on("#demo-console", pad=24, max_zoom=1.6)
        t.hold(1.6)
        t.home()

        # The fix, as a code card.
        t.code_card("Snakefile", before="", old=BROKEN, new=FIXED)
        t.hold(1.4)
        t.edit_snakefile(BROKEN, FIXED)
        t.code_saved()
        t.hold(0.8)
        t.code_off()

        # Rerun only forecast, from its toolbar.
        t.click_node("forecast")
        t.until('document.querySelector(".tb-node-toolbar '
                'button[data-action=\'run\']") !== null', timeout=15)
        t.frame_on([".tb-node-toolbar", bc.node("forecast"),
                    bc.node("summary")], max_zoom=1.9)
        t.hold(0.5)
        t.click(".tb-node-toolbar button[data-action='run']", dur=0.4)
        t.wait_cut(t.node_has_class("forecast", "uptodate"), timeout=180)
        t.home()
        t.hold(1.6)

        t.finish_take()
    print("when-a-job-fails take recorded")


if __name__ == "__main__":
    main()
