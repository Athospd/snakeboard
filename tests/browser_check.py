"""Browser checks: the spike's Playwright evidence, as assertions.

Each scenario starts a real board server on a free port, pointed at a
throwaway copy of the example workflow, and drives Chromium through:

  A. draw (6 rules) -> focus by click -> Run all (live running state,
     branch counts) -> failed rule errored with exception + log in the
     problem pane -> CSV preview -> param edit -> Refresh shows
     "params changed" on the rule and outdated downstream
  B. Run all -> Stop mid-run (nodes settle, nothing left running) ->
     Run all again (the lock was freed, the run completes)
  F. themes: pick Nord (page reloads ?theme=Nord), dark-mode toggle
     (page + widget go dark), remembered pick restored on a bare load,
     and a launcher-forced theme ($SNAKEBOARD_THEME) winning
  G. value pane (issue #5): interactive/static table kinds, JSON tree,
     scripted HTML under allow-scripts, pickle summary (builtins
     from examples/preview-gallery)
  H. timeline + replay (issue #9): bars for the last run, bar click
     focuses its rule, scrubbing rewinds statuses, Play advances,
     scrubbing to the end restores the live state
  I. layout parity (issue #19): theme picker in the top bar, preview
     pane fixed beside a fill-height graph, Problems tab with count,
     Script tab, timeline inside the Log tab
  J. value pane parity (issue #23): card header (facts, copy chip,
     full-screen), per-output tabs + Command/Settings, tab memory,
     branch picker, and a reasons-only edit not rebuilding the value
  K. watch mode (issue #6): a read-only board mirrors a run started
     externally (plain `snakemake`, no logger plugin) from its log

Run it from a checkout (Playwright + a Chromium build are the only
extras; CI installs them):

    pip install ".[test]"
    python -m playwright install chromium        # once, locally
    python tests/browser_check.py [--shots DIR]

A failure exits nonzero with the widget's statuses at that moment.
"""
import argparse
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples" / "workflow"
T0 = time.time()


def say(*a):
    print(f"{time.time() - T0:6.1f}", *a, flush=True)


def node(i):
    return f".react-flow__node[data-id='{i}']"


def statuses(page):
    return page.evaluate(
        "Object.fromEntries(Array.from(document.querySelectorAll('.react-flow__node'))"
        ".map(n => [n.dataset.id, (n.className.match(/react-flow__node-(\\w+)/)||[])[1]]))")


def wait_for(page, expr, what, timeout=60):
    try:
        page.wait_for_function(expr, timeout=timeout * 1000)
    except Exception:
        raise AssertionError(
            f"{what}\n  timed out after {timeout}s\n  statuses: {statuses(page)}\n"
            f"  expr: {expr}")


def check(cond, what, page=None):
    if not cond:
        extra = f"\n  statuses: {statuses(page)}" if page is not None else ""
        raise AssertionError(f"{what}{extra}")


def fresh_workflow(dest: Path) -> Path:
    shutil.copytree(
        EXAMPLE, dest,
        ignore=shutil.ignore_patterns(
            ".snakemake", ".snakeboard", "raw", "count", "slow", "logs",
            "summary.txt", "table.csv", "forecast.txt"))
    return dest


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class BoardServer:
    """`python -m snakeboard` on a temp workflow, from this checkout.

    `argv` overrides the CLI tail (with {port}/{workflow} placeholders),
    for subcommands like `watch` (scenario K)."""

    def __init__(self, workflow: Path, log_path: Path, argv=None):
        self.port = free_port()
        self.url = f"http://127.0.0.1:{self.port}"
        env = dict(os.environ)
        src = str(ROOT / "src")
        env["PYTHONPATH"] = src + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
        self._log = open(log_path, "ab")
        if argv is None:
            argv = ["--workflow", "{workflow}", "--port", "{port}"]
        argv = [a.replace("{workflow}", str(workflow))
                .replace("{port}", str(self.port)) for a in argv]
        self.process = subprocess.Popen(
            [sys.executable, "-m", "snakeboard", *argv],
            cwd=str(ROOT), env=env, stdout=self._log, stderr=subprocess.STDOUT)

    def wait_ready(self, timeout=90):
        deadline = time.time() + timeout
        while time.time() < deadline:
            if self.process.poll() is not None:
                raise AssertionError(f"board exited early (rc={self.process.returncode})")
            try:
                # generous per-attempt timeout: a cold theme compile on
                # the first request can take longer than a quick probe
                # (and aborting it mid-compile restarts it every time)
                with urllib.request.urlopen(self.url + "/", timeout=20) as r:
                    if r.status == 200:
                        return
            except (urllib.error.URLError, OSError):
                time.sleep(0.5)
        raise AssertionError("board did not come up within "
                             f"{timeout}s at {self.url}")

    def stop(self):
        if self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=15)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait(timeout=15)
        self._log.close()


def new_page(browser, shots: Path | None):
    page = browser.new_context(viewport={"width": 1440, "height": 800}).new_page()
    page.console_errors = []
    page.page_errors = []
    # "Blocked script execution in 'about:srcdoc'..." is Chromium
    # reporting the sandbox doing its job on the HTML preview; expected.
    page.on("console", lambda m: page.console_errors.append(m.text)
            if m.type == "error" and "favicon" not in m.text
            and "Blocked script execution in 'about:srcdoc'" not in m.text else None)
    page.on("pageerror", lambda e: page.page_errors.append(str(e)))
    page.goto_shots = shots
    return page


def shot(page, name):
    if getattr(page, "goto_shots", None):
        page.goto_shots.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(page.goto_shots / name))


def open_board(browser, server: BoardServer, shots, n_rules=6):
    page = new_page(browser, shots)
    page.goto(server.url)
    page.wait_for_load_state("networkidle")
    wait_for(page, f"document.querySelectorAll('.react-flow__node').length === {n_rules}",
             f"the widget draws the {n_rules} rules", timeout=30)
    return page


def dblclick_until(page, node_id, needle, what, timeout=45):
    """Double-click a node until the preview pane shows `needle`.

    A double-click that lands while the widget redraws at the end of a
    run can be lost with the old DOM, so retry until the pane answers
    (a user would simply double-click again).
    """
    deadline = time.time() + timeout
    while time.time() < deadline:
        page.dblclick(node(node_id))
        try:
            page.wait_for_function(
                f"document.getElementById('preview') && "
                f"document.getElementById('preview').innerText.includes({needle!r})",
                timeout=8000)
            return page.inner_text("#preview")
        except Exception:
            continue
    raise AssertionError(
        f"{what}: preview never showed {needle!r}\n  statuses: {statuses(page)}\n"
        f"  preview now: {page.inner_text('#preview')[:300]!r}")


def check_console_clean(page, scenario):
    check(not page.page_errors, f"{scenario}: page errors: {page.page_errors}", page)
    check(not page.console_errors, f"{scenario}: console errors: {page.console_errors}", page)


def scenario_a(browser, shots):
    say("A. draw / focus / run / error / preview / param change")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
        wf = fresh_workflow(Path(td) / "workflow")
        server = BoardServer(wf, Path(td) / "server.log")
        page = None
        try:
            server.wait_ready()
            page = open_board(browser, server, shots)
            say("  6 rules drawn:", statuses(page))
            shot(page, "a1-initial.png")

            page.click(node("count"))
            wait_for(page, "document.getElementById('info').innerText.includes('focused:') "
                           "&& document.getElementById('info').innerText.includes('count')",
                     "clicking count focuses it (server hears the widget input)", timeout=15)
            say("  focused node reaches the server")

            page.click("#run_all")
            wait_for(page, "!!document.querySelector('.react-flow__node-running')",
                     "a running rule shows live", timeout=60)
            seen = set()
            deadline = time.time() + 180
            while time.time() < deadline:
                seen.update(page.evaluate(
                    "Array.from(document.querySelectorAll('.branch-progress')).map(e => e.innerText)"))
                if "3/3" in seen:
                    break
                page.wait_for_timeout(500)
            check("3/3" in seen, f"branch counts reach 3/3 (saw {sorted(seen)})", page)
            say("  branch counts seen:", sorted(seen))
            shot(page, "a2-running.png")

            wait_for(page, f"document.querySelector(\"{node('forecast')}\")"
                           ".classList.contains('react-flow__node-errored')",
                     "forecast is errored after the run", timeout=180)
            page.wait_for_timeout(3000)  # end-of-run redraw settles statuses
            say("  after the run:", statuses(page))

            wait_for(page, "document.getElementById('info').innerText.includes('run going: False')",
                     "the run has ended (board settled)", timeout=60)
            # "Console" only exists in the value/problem pane (the
            # details pane from the first click also contains "wind")
            preview = dblclick_until(page, "forecast", "Console",
                                     "problem pane shows the exception and its log")
            check("wind" in preview,
                  f"problem pane shows the exception and its log, got: {preview[:300]!r}", page)
            say("  problem pane: exception + log + console shown")
            shot(page, "a3-errored.png")

            preview = dblclick_until(page, "table", "sample", "table.csv previewed as a table")
            check("table.csv" in preview and "count" in preview,
                  f"table.csv previewed as a table, got: {preview[:300]!r}", page)
            say("  table.csv previewed")

            preview = dblclick_until(page, "count", "count/a.txt",
                                     "count's preview shows its output tab")
            # recorded metadata lives in the Settings tab now (#23)
            page.locator('#preview_tabs a[data-value="sb_set"]').click()
            wait_for(page, "document.getElementById('preview').innerText"
                           ".includes('params:') && "
                           "document.getElementById('preview').innerText"
                           ".includes('factor')",
                     "count's Settings tab shows its recorded params",
                     timeout=20)
            say("  count's metadata (params, Settings tab) shown")

            # focus: the pane switches to details (via another rule first:
            # count is already focused from its double-click, and the
            # widget only reports focus when it changes)
            page.click(node("slow"))
            page.click(node("count"))
            wait_for(page, "document.getElementById('preview').innerText.includes('inputs:')"
                           " && document.getElementById('preview').innerText.includes('raw/a.txt')"
                           " && document.getElementById('preview').innerText.includes('wildcards:')"
                           " && document.getElementById('preview').innerText.includes('s=a')",
                     "focus shows count's details (inputs, wildcards)", timeout=20)
            say("  focus pane shows inputs/outputs/params/wildcards")

            page.wait_for_selector(".tb-node-toolbar button[data-action='unfold']",
                                   state="visible", timeout=15000)
            page.click(".tb-node-toolbar button[data-action='unfold']")
            wait_for(page, "document.querySelectorAll('.tb-branch').length === 3",
                     "count unfolds into its 3 jobs", timeout=20)
            labels = page.evaluate(
                "Array.from(document.querySelectorAll('.tb-branch')).map(e => e.innerText)")
            say("  branches shown:", labels)
            page.locator(".tb-branch").first.click()
            wait_for(page, "document.getElementById('preview').innerText.includes('wildcards: s=')",
                     "a branch click shows that job's pane", timeout=20)
            say("  branch click shows the job pane")
            page.keyboard.press("Escape")
            wait_for(page, "document.querySelector('.tb-branch') === null",
                     "Escape folds the pattern again", timeout=20)
            say("  Escape folds it back")
            shot(page, "a4-preview.png")

            snakefile = wf / "Snakefile"
            snakefile.write_text(
                snakefile.read_text(encoding="utf-8").replace("factor=2", "factor=3"),
                encoding="utf-8")
            # no Refresh click: the file poller must pick the edit up
            # the node shows the outdated colour; the reason's words are
            # in its preview (asserted just below), not in the node text
            wait_for(page, f"document.querySelector(\"{node('count')}\")"
                           ".classList.contains('react-flow__node-outdated')",
                     "count goes outdated after factor 2 -> 3", timeout=90)
            st = statuses(page)
            for downstream in ("slow", "table", "summary"):
                check(st.get(downstream) == "outdated",
                      f"{downstream} outdated downstream of count, got {st}", page)
            preview = dblclick_until(page, "count", "before: 2 now: 3",
                                     "count's preview names the detailed reason")
            check("before: 2 now: 3" in preview,
                  f"count's preview names the detailed reason, got: {preview[:300]!r}", page)
            say("  param change picked up by the poller: count outdated, downstream outdated")
            page.click("#refresh")  # the button still works too
            page.wait_for_timeout(1000)
            shot(page, "a5-params-changed.png")

            page.click(node("forecast"))  # details for the failed rule
            wait_for(page, "document.getElementById('preview').innerText.includes('--forcerun forecast')",
                     "forecast's details show the one-job rerun command", timeout=20)
            say("  failed rule's details show the rerun command")

            page.click(node("table"))
            page.wait_for_selector(".tb-node-toolbar button[data-action='invalidate']",
                                   state="visible", timeout=15000)
            page.click(".tb-node-toolbar button[data-action='invalidate']")
            deadline = time.time() + 60
            while (wf / "table.csv").exists() and time.time() < deadline:
                page.wait_for_timeout(500)
            check(not (wf / "table.csv").exists(),
                  "invalidate deletes the rule's output file", page)
            say("  toolbar Invalidate deletes table.csv")

            page.click(node("count"))
            page.wait_for_selector(".tb-node-toolbar button[data-action='run']",
                                   state="visible", timeout=15000)
            page.click(".tb-node-toolbar button[data-action='run']")
            wait_for(page, f"document.querySelector(\"{node('count')}\")"
                           ".classList.contains('react-flow__node-uptodate')",
                     "Run this rule rebuilds count (new params)", timeout=180)
            say("  toolbar Run rebuilds count with the new params")

            page.click(node("count"))
            page.wait_for_selector(".tb-node-toolbar button[data-action='unlock']",
                                   state="visible", timeout=15000)
            page.click(".tb-node-toolbar button[data-action='unlock']")
            wait_for(page, "document.querySelectorAll('.react-flow__node').length === 6",
                     "board still alive after Unlock", timeout=20)
            say("  toolbar Unlock runs (no lock held) and the board stays up")

            check_console_clean(page, "A")
            page.close()
        finally:
            if page is not None:
                page.close()
            server.stop()
    say("A. PASS")


def scenario_b(browser, shots):
    say("B. stop mid-run, then run again (lock freed)")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
        wf = fresh_workflow(Path(td) / "workflow")
        server = BoardServer(wf, Path(td) / "server.log")
        page = None
        try:
            server.wait_ready()
            page = open_board(browser, server, shots)

            page.click("#run_all")
            wait_for(page, f"document.querySelector(\"{node('slow')}\")"
                           ".classList.contains('react-flow__node-running')",
                     "slow shows running", timeout=90)
            page.click("#stop")
            wait_for(page, "document.getElementById('info').innerText.includes('run going: False')",
                     "Stop ends the run", timeout=30)
            wait_for(page, "!document.querySelector('.react-flow__node-running')",
                     "no node is left running after Stop", timeout=60)
            st = statuses(page)
            check(st.get("slow") == "outdated",
                  f"slow settles to outdated after Stop, got {st}", page)
            check("running" not in st.values(), f"nothing running after Stop, got {st}", page)
            say("  stopped settles:", st)
            shot(page, "b1-stopped.png")

            page.click("#run_all")
            wait_for(page, f"document.querySelector(\"{node('forecast')}\")"
                           ".classList.contains('react-flow__node-errored')",
                     "a second Run all completes (lock freed)", timeout=180)
            page.wait_for_timeout(3000)
            say("  after the second run:", statuses(page))
            shot(page, "b2-lock-freed.png")

            check_console_clean(page, "B")
            page.close()
        finally:
            if page is not None:
                page.close()
            server.stop()
    say("B. PASS")


C_SNAKEFILE = '''\
rule all:
    input:
        "plot.png",
        "page.html",
        "data.json",
        "big.txt",
        "quoted.csv",


rule plot:
    output:
        "plot.png",
    run:
        import base64
        png = base64.b64decode(
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII=")
        open(output[0], "wb").write(png)


rule page:
    output:
        "page.html",
    run:
        open(output[0], "w").write(
            "<html><body><h1>hi</h1><script>window.x = 1</script></body></html>")


rule data:
    output:
        "data.json",
    run:
        import json
        open(output[0], "w").write(json.dumps({"a": 1, "b": [1, 2]}))


rule big:
    output:
        "big.txt",
    run:
        open(output[0], "w").write("x" * 9000 + "END")


rule quoted:
    output:
        "quoted.csv",
    run:
        open(output[0], "w", newline="").write(
            'name,note\\n"a,b","he said ""hi"""\\n')
'''


def scenario_c(browser, shots):
    say("C. previews by file type (image / html / json / big text / quoted csv)")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
        wf = Path(td) / "workflow"
        wf.mkdir()
        (wf / "Snakefile").write_text(C_SNAKEFILE, encoding="utf-8")
        server = BoardServer(wf, Path(td) / "server.log")
        page = None
        try:
            server.wait_ready()
            page = open_board(browser, server, shots, n_rules=5)
            page.click("#run_all")
            wait_for(page, "document.querySelectorAll('.react-flow__node-uptodate').length === 5",
                     "all five rules built", timeout=120)
            say("  built:", statuses(page))

            page.dblclick(node("plot"))
            wait_for(page, "!!document.querySelector('#preview img[src^=\"data:image/png\"]')",
                     "plot.png previews as an image", timeout=20)
            say("  plot.png shown as an image")

            page.dblclick(node("page"))
            wait_for(page, "!!document.querySelector('#preview iframe')",
                     "page.html previews in an iframe", timeout=20)
            sandbox = page.evaluate("document.querySelector('#preview iframe').getAttribute('sandbox')")
            check(sandbox == "allow-scripts" and "allow-same-origin" not in sandbox,
                  f"the iframe allows scripts but not same-origin access, got {sandbox!r}", page)
            srcdoc = page.evaluate("document.querySelector('#preview iframe').getAttribute('srcdoc')")
            check("<h1>hi</h1>" in (srcdoc or ""), "the html content is in the iframe", page)
            say("  page.html sandboxed in an iframe")

            preview = dblclick_until(page, "data", "dict · 2 keys",
                                     "data.json renders as a JSON tree")
            say("  data.json shown as a tree")

            preview = dblclick_until(page, "big", "(truncated)", "big.txt capped, with a note")
            check("9003" in preview and "END" not in preview,
                  f"big.txt note reports the true size and hides the tail, got: {preview[:200]!r}",
                  page)
            say("  big.txt truncated with an honest note")

            page.dblclick(node("quoted"))
            wait_for(page, "!!document.querySelector('#preview iframe')"
                           " || Array.from(document.querySelectorAll('#preview td'))"
                           ".some(e => e.innerText === 'a,b')",
                     "quoted.csv preview renders", timeout=30)
            if page.query_selector("#preview iframe"):
                # the preview extra: the table lives in the sandbox frame
                page.frame_locator("#preview iframe").get_by_text(
                    "a,b", exact=True).first.wait_for(timeout=20000)
                page.frame_locator("#preview iframe").get_by_text(
                    'he said "hi"', exact=True).first.wait_for(timeout=20000)
            else:
                wait_for(page, "Array.from(document.querySelectorAll('#preview td'))"
                               ".some(e => e.innerText === 'a,b')"
                               " && Array.from(document.querySelectorAll('#preview td'))"
                               ".some(e => e.innerText === 'he said \"hi\"')",
                         "quoted.csv cells keep commas and quotes together", timeout=20)
            say("  quoted.csv cells intact")

            check_console_clean(page, "C")
            page.close()
        finally:
            if page is not None:
                page.close()
            server.stop()
    say("C. PASS")


def scenario_d(browser, shots):
    say("D. restart: the last run's errors survive (recorder)")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
        wf = fresh_workflow(Path(td) / "workflow")
        runs_file = wf / ".snakeboard" / "runs.jsonl"

        server = BoardServer(wf, Path(td) / "server1.log")
        page = None
        try:
            server.wait_ready()
            page = open_board(browser, server, shots)
            page.click("#run_all")
            wait_for(page, f"document.querySelector(\"{node('forecast')}\")"
                           ".classList.contains('react-flow__node-errored')",
                     "forecast errored in the first board", timeout=180)
            records = []
            deadline = time.time() + 60
            while time.time() < deadline:
                if runs_file.exists():
                    records = [json.loads(l) for l in
                               runs_file.read_text(encoding="utf-8").splitlines() if l.strip()]
                    if records and records[-1].get("outcome") == "errored":
                        break
                page.wait_for_timeout(500)
            check(records and records[-1]["outcome"] == "errored",
                  f"a run record was appended with outcome errored, got {records[-1:]})", page)
            last = records[-1]
            check(last["errors"]["forecast"]["log"] == ["logs/forecast.log"],
                  f"the record keeps the failed rule's log path, got {last['errors']}", page)
            say("  record appended:", last["outcome"], "| errors:", list(last["errors"]))
        finally:
            if page is not None:
                page.close()
            server.stop()

        server = BoardServer(wf, Path(td) / "server2.log")
        page = None
        try:
            server.wait_ready()
            page = open_board(browser, server, shots)
            wait_for(page, f"document.querySelector(\"{node('forecast')}\")"
                           ".classList.contains('react-flow__node-errored')",
                     "forecast is errored on the restarted board, with no run clicked",
                     timeout=30)
            say("  after restart (no run):", statuses(page))
            wait_for(page, "document.body.innerText.includes('errored (')",
                     "the sidebar runs list shows the recorded run", timeout=15)
            preview = dblclick_until(page, "forecast", "Console",
                                     "problem pane after restart")
            check("looking for column" in preview,
                  f"the failed rule's log is one double-click away, got: {preview[:300]!r}",
                  page)
            say("  log reachable after restart")
            check_console_clean(page, "D")
            page.close()
        finally:
            if page is not None:
                page.close()
            server.stop()
    say("D. PASS")


E_SNAKEFILE = '''\
def samples_of(wc):
    return open(checkpoints.gen.get().output[0]).read().split()


rule all:
    input:
        "agg.txt",


checkpoint gen:
    output:
        "samples.txt",
    run:
        open(output[0], "w").write("a\\nb\\n")


rule work:
    output:
        "out/{s}.txt",
    run:
        import time
        time.sleep(4)
        open(output[0], "w").write(wildcards.s + "\\n")


rule aggregate:
    input:
        lambda wc: expand("out/{s}.txt", s=samples_of(wc)),
    output:
        "agg.txt",
    run:
        open(output[0], "w").write("".join(open(f).read() for f in input))
'''


def scenario_e(browser, shots):
    say("E. checkpoint: graph rebuilds mid-run when the checkpoint finishes")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
        wf = Path(td) / "workflow"
        wf.mkdir()
        (wf / "Snakefile").write_text(E_SNAKEFILE, encoding="utf-8")
        server = BoardServer(wf, Path(td) / "server.log")
        page = None
        try:
            server.wait_ready()
            page = open_board(browser, server, shots, n_rules=2)
            check(page.query_selector(node("work")) is None,
                  "the work rule is not in the initial graph (its jobs "
                  "depend on the checkpoint)", page)
            say("  initial graph has no work node yet")
            page.click("#run_all")
            wait_for(page, "document.getElementById('info').innerText.includes('run going: True')",
                     "the run is going", timeout=30)
            # while the run is going, the work node appears only after
            # the checkpoint-triggered redraw (before it, the summary
            # knows no out/*.txt outputs)
            found_mid_run = False
            deadline = time.time() + 90
            while time.time() < deadline:
                if "run going: True" not in page.inner_text("#info"):
                    break
                if page.query_selector(node("work")) is not None:
                    page.click(node("work"))
                    page.wait_for_timeout(400)
                    if "out/a.txt" in page.inner_text("#preview"):
                        found_mid_run = True
                        break
                else:
                    page.wait_for_timeout(400)
            check(found_mid_run,
                  "work's jobs appear mid-run, after the checkpoint finished", page)
            say("  work jobs appeared mid-run (checkpoint redraw)")
            wait_for(page, f"document.querySelector(\"{node('aggregate')}\")"
                           ".classList.contains('react-flow__node-uptodate')",
                     "aggregate finishes after the checkpoint", timeout=120)
            preview = dblclick_until(page, "work", "(ok)",
                                     "work's built outputs preview after the run")
            check("out/b.txt" in preview,
                  f"both checkpoint-discovered outputs are known, got: {preview[:300]!r}", page)
            say("  both out/*.txt outputs known after the run")
            check_console_clean(page, "E")
            page.close()
        finally:
            if page is not None:
                page.close()
            server.stop()
    say("E. PASS")


def scenario_f(browser, shots):
    say("F. themes: pick, dark mode, remembered pick, forced theme")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
        wf = fresh_workflow(Path(td) / "workflow")
        server = BoardServer(wf, Path(td) / "server.log")
        page = None
        try:
            server.wait_ready()
            page = open_board(browser, server, shots)
            picked = page.evaluate(
                "document.getElementById('theme_pick').value")
            check(picked == "Snakeboard",
                  f"the board starts on the default theme, got {picked!r}", page)
            say("  default theme:", picked)

            page.select_option("#theme_pick", "Nord")
            page.wait_for_url(lambda u: "theme=Nord" in u, timeout=30000)
            page.wait_for_load_state("networkidle")
            wait_for(page, "document.querySelectorAll('.react-flow__node').length === 6",
                     "the board redraws on the Nord theme", timeout=30)
            body_bg = page.evaluate(
                "getComputedStyle(document.documentElement).getPropertyValue('--bs-body-bg').trim()")
            check(body_bg == "#eceff4",
                  f"Nord light body-bg #eceff4, got {body_bg!r}", page)
            say("  Nord light:", body_bg)

            # the top bar's sun/moon action button (targetsboard's
            # theme_ui shape: a plain button flipping the hidden
            # bslib dark-mode input server-side)
            page.click("#mode")
            wait_for(page, "document.documentElement.getAttribute('data-bs-theme') === 'dark'",
                     "dark mode flips the page", timeout=15)
            wait_for(page, "Array.from(document.querySelectorAll('*'))"
                           ".some(e => e.classList && e.classList.contains('tb-dark'))",
                     "the widget goes dark (tb-dark) via the pushed config", timeout=20)
            body_bg = page.evaluate(
                "getComputedStyle(document.documentElement).getPropertyValue('--bs-body-bg').trim()")
            check(body_bg == "#2e3440",
                  f"Nord dark body-bg #2e3440, got {body_bg!r}", page)
            say("  Nord dark:", body_bg)
            shot(page, "f1-nord-dark.png")

            # remembered: a bare load (no ?theme=) redirects to the pick
            page.goto(server.url)
            page.wait_for_url(lambda u: "theme=Nord" in u, timeout=30000)
            page.wait_for_load_state("networkidle")
            wait_for(page, "document.querySelectorAll('.react-flow__node').length === 6",
                     "the remembered theme reloads the board", timeout=30)
            say("  remembered pick restored on a bare load")
            check_console_clean(page, "F")
            page.close()
        finally:
            if page is not None:
                page.close()
            server.stop()

        # forced at launch: wins over the (empty) browser memory, and
        # a dark-only theme hides the mode switch
        os.environ["SNAKEBOARD_THEME"] = "Darkly"
        server = BoardServer(wf, Path(td) / "server2.log")
        page = None
        try:
            server.wait_ready()
            page = open_board(browser, server, shots)
            picked = page.evaluate(
                "document.getElementById('theme_pick').value")
            check(picked == "Darkly",
                  f"forced theme picked, got {picked!r}", page)
            wait_for(page, "document.documentElement.getAttribute('data-bs-theme') === 'dark'",
                     "a dark-only theme starts dark", timeout=15)
            check(not page.locator("#mode").is_visible(),
                  "the mode switch is hidden for a dark-only theme", page)
            say("  forced Darkly: starts dark, switch hidden")
            check_console_clean(page, "F-forced")
            page.close()
        finally:
            os.environ.pop("SNAKEBOARD_THEME", None)
            if page is not None:
                page.close()
            server.stop()
    say("F. PASS")


def scenario_g(browser, shots):
    say("G. value pane: tables, JSON tree, scripted HTML, pickle summary")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
        wf = Path(td) / "preview-gallery"
        shutil.copytree(
            ROOT / "examples" / "preview-gallery", wf,
            ignore=shutil.ignore_patterns(
                ".snakemake", ".snakeboard", "table.csv", "table.tsv",
                "data.json", "notes.txt", "big.txt", "plot.png", "page.html",
                "blob.bin", "logged.txt", "logs", "nested.json",
                "interactive.html", "frame.pkl", "array.npy"))
        server = BoardServer(wf, Path(td) / "server.log")
        page = None
        try:
            server.wait_ready()
            page = open_board(browser, server, shots, n_rules=13)
            page.click("#run_all")
            wait_for(page, "document.querySelectorAll('.react-flow__node-uptodate').length === 13",
                     "the whole gallery built", timeout=180)
            say("  gallery built:", statuses(page))

            dblclick_until(page, "table_csv", "table.csv",
                           "table_csv previews (widget or static table)")
            # the DataTable initializes async inside its sandbox frame
            wait_for(page, "!!document.querySelector('#preview table.sb-table')"
                           " || !!document.querySelector('#preview iframe')",
                     "the table renders (widget or enhanced static)", timeout=30)
            static = page.evaluate(
                "!!document.querySelector('#preview table.sb-table')")
            widget = False
            if page.locator("#preview iframe").count():
                try:
                    page.frame_locator("#preview iframe").locator(
                        "table.dataTable").wait_for(timeout=15000)
                    widget = True
                except Exception:
                    widget = False
            check(widget or static,
                  "table_csv renders as an interactive widget table or "
                  f"the enhanced static table (widget={widget} static={static})", page)
            say(f"  table_csv preview: widget={widget} static={static}")

            dblclick_until(page, "nested_json", "dict · 2 keys",
                           "nested.json previews")
            wait_for(page, "document.querySelectorAll('#preview details').length >= 2",
                     "nested.json renders as a collapsible tree", timeout=20)
            say("  nested.json renders as a <details> tree")

            page.dblclick(node("interactive_page"))
            wait_for(page, "!!document.querySelector('#preview iframe')",
                     "interactive.html previews in an iframe", timeout=30)
            sandbox = page.evaluate(
                "document.querySelector('#preview iframe').getAttribute('sandbox')")
            check("allow-scripts" in (sandbox or ""),
                  f"the iframe allows scripts (got {sandbox!r})", page)
            page.frame_locator("#preview iframe").get_by_text(
                "the script ran").wait_for(timeout=15000)
            say("  interactive.html: scripts run inside the sandbox")

            dblclick_until(page, "frame_pickle", "3 items",
                           "frame.pkl previews as an object summary")
            say("  frame.pkl summarized (list of dicts)")

            check_console_clean(page, "G")
            page.close()
        finally:
            if page is not None:
                page.close()
            server.stop()
    say("G. PASS")


def scenario_h(browser, shots):
    say("H. timeline + replay: bars, bar click, scrub, play, exit")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
        wf = fresh_workflow(Path(td) / "workflow")
        server = BoardServer(wf, Path(td) / "server.log")
        page = None
        try:
            server.wait_ready()
            page = open_board(browser, server, shots)
            page.click("#run_all")
            wait_for(page, f"document.querySelector(\"{node('forecast')}\")"
                           ".classList.contains('react-flow__node-errored')",
                     "forecast errored after the run", timeout=180)
            page.wait_for_timeout(3000)  # end-of-run redraw settles
            page.locator('a[data-value="log"]').click()
            wait_for(page, "document.querySelectorAll('.tb-timeline-bar').length >= 12",
                     "the timeline draws a bar per job of the run", timeout=60)
            say("  timeline bars:",
                page.evaluate("document.querySelectorAll('.tb-timeline-bar').length"))

            page.evaluate("document.querySelector('.tb-timeline-bar').click()")
            wait_for(page, "document.getElementById('preview').innerText.includes(' — ')",
                     "a timeline bar click shows its rule's details", timeout=20)
            say("  bar click -> details pane")

            # scrub near the start: forecast has not failed yet there
            page.evaluate("Shiny.setInputValue('replay_pos', 1, {priority: 'event'})")
            wait_for(page, f"!document.querySelector(\"{node('forecast')}\")"
                           ".classList.contains('react-flow__node-errored')",
                     "scrubbing back un-errors forecast", timeout=20)
            st = statuses(page)
            check(st.get("forecast") != "errored",
                  f"at replay start forecast is not errored yet, got {st}", page)
            say("  scrubbed to the start:", st)

            # play advances the slider on its own (the whole run plays
            # in ~60 s, so this takes a few seconds to show); the
            # controls live in the Log tab
            page.locator('a[data-value="log"]').click()
            page.click("#replay_play")
            wait_for(page, "parseFloat(document.getElementById('replay_pos').value) > 1",
                     "Play advances the replay position", timeout=30)
            pos = page.evaluate(
                "parseFloat(document.getElementById('replay_pos').value)")
            page.click("#replay_play")  # pause
            page.wait_for_timeout(600)
            pos = page.evaluate(
                "parseFloat(document.getElementById('replay_pos').value)")
            say(f"  Play advanced the slider to {pos:.1f}s (paused at {pos:.1f}s)")

            # scrubbing to the end restores the live (errored) state
            # (the max lives in the ionRangeSlider plugin options)
            page.evaluate(
                "const mx = $('#replay_pos').data('ionRangeSlider').options.max;"
                " Shiny.setInputValue('replay_pos', mx, {priority: 'event'})")
            page.wait_for_timeout(1500)
            say("  after end-scrub slider:",
                page.evaluate("document.getElementById('replay_pos').value"),
                "statuses:", statuses(page))
            wait_for(page, f"document.querySelector(\"{node('forecast')}\")"
                           ".classList.contains('react-flow__node-errored')",
                     "the end of the replay equals the live end state", timeout=30)
            say("  replay end == live end (forecast errored)")

            check_console_clean(page, "H")
            page.close()
        finally:
            if page is not None:
                page.close()
            server.stop()
    say("H. PASS")


def scenario_i(browser, shots):
    say("I. layout parity: top-bar theme picker, Problems/Script tabs, fixed preview")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
        wf = fresh_workflow(Path(td) / "workflow")
        server = BoardServer(wf, Path(td) / "server.log")
        page = None
        try:
            server.wait_ready()
            page = open_board(browser, server, shots)
            in_topbar = page.evaluate(
                "(() => { const el = document.getElementById('theme_pick');"
                " return !!el && el.getBoundingClientRect().top < 90; })()")
            check(in_topbar, "the theme picker sits in the top bar", page)
            say("  theme picker is in the top bar")

            # preview pane beside (right of) a fill-height graph (the
            # #preview output div is display:contents; measure its
            # sidebar-content box)
            wait_for(page, "document.querySelector('#preview')"
                           ".closest('.sidebar-content')"
                           ".getBoundingClientRect().width > 0",
                     "the preview sidebar has laid out", timeout=20)
            geo = page.evaluate(
                "(() => { const g = document.getElementById('flow')"
                ".getBoundingClientRect();"
                " const p = document.querySelector('#preview')"
                ".closest('.sidebar-content').getBoundingClientRect();"
                " return {gx: g.x, gw: g.width, gh: g.height, px: p.x}; })()")
            check(geo["px"] > geo["gx"] and geo["gh"] >= 400,
                  f"preview sits right of a fill-height graph, got {geo}", page)
            say("  graph fills, preview beside it:", geo)

            # narrow window (#29): the canvas column must shrink beside
            # the sidebar, not paint underneath it (bslib's default
            # --bslib-page-main-min-width: 576px forced the overflow)
            page.set_viewport_size({"width": 900, "height": 800})
            page.wait_for_timeout(1200)
            narrow = page.evaluate("""(() => {
              const main = document.querySelector(
                '.bslib-sidebar-layout.sidebar-right > .main');
              const sb = document.querySelector(
                '.bslib-sidebar-layout.sidebar-right > .sidebar');
              const m = main.getBoundingClientRect();
              const s = sb.getBoundingClientRect();
              return {main_right: m.right, sb_left: s.left,
                      sb_right: s.right, vw: window.innerWidth};
            })()""")
            check(narrow["main_right"] <= narrow["sb_left"] + 2
                  and narrow["sb_right"] <= narrow["vw"] + 1,
                  f"at 900px the canvas ends where the sidebar begins, "
                  f"got {narrow}", page)
            say("  900px: canvas and sidebar side by side, no overlap")
            page.set_viewport_size({"width": 1440, "height": 800})
            page.wait_for_timeout(800)

            page.click("#run_all")
            wait_for(page, f"document.querySelector(\"{node('forecast')}\")"
                           ".classList.contains('react-flow__node-errored')",
                     "forecast errored after the run", timeout=180)
            page.wait_for_timeout(3000)

            # the refresh button rides in the address bar, icon-only
            in_bar = page.evaluate(
                "!!document.querySelector('.tb-address #refresh')")
            check(in_bar, "the Refresh button is in the address bar", page)
            say("  Refresh button in the address bar")

            page.locator('a[data-value="problems"]').click()
            wait_for(page, "document.getElementById('problems').innerText"
                           ".includes('forecast')",
                     "the Problems tab lists forecast", timeout=20)
            badge = page.evaluate(
                "document.querySelector('a[data-value=\"problems\"] "
                ".badge')?.textContent")
            badge_class = page.evaluate(
                "document.querySelector('a[data-value=\"problems\"] "
                ".badge')?.className")
            check(badge == "1" and "text-bg-danger" in (badge_class or ""),
                  f"the Problems badge shows the count, got {badge!r} "
                  f"class={badge_class!r}", page)
            say("  Problems badge:", badge, badge_class)
            # with the preview extra installed the tab must be a real
            # reactable table — returning the Props object from render.ui
            # prints its repr as text instead (#25)
            try:
                import reactable  # noqa: F401
                import shinywidgets  # noqa: F401
                import pandas  # noqa: F401
                have_preview = True
            except Exception:
                have_preview = False
            if have_preview:
                problems_text = page.inner_text("#problems")
                check(page.locator("#problems .Reactable").count() >= 1
                      and "Reactable(data=" not in problems_text,
                      "Problems renders as a reactable table", page)
                say("  Problems renders as a reactable table")

            page.locator('a[data-value="script"]').click()
            wait_for(page, "document.getElementById('script_view').innerText"
                           ".includes('rule forecast')",
                     "the Script tab shows the Snakefile as on disk", timeout=20)
            say("  Script tab shows the Snakefile")

            page.locator('a[data-value="log"]').click()
            wait_for(page, "document.querySelectorAll('.tb-timeline-bar').length >= 12",
                     "the Log tab carries the timeline bars", timeout=30)
            say("  Log tab carries the timeline")

            check_console_clean(page, "I")
            page.close()
        finally:
            if page is not None:
                page.close()
            server.stop()
    say("I. PASS")


def scenario_j(browser, shots):
    say("J. value pane parity (#23): card, tabs, branch picker, "
        "no rebuild on reasons-only edits")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
        wf = fresh_workflow(Path(td) / "workflow")
        # a two-output rule, added to `all` so Run all builds it
        sf = wf / "Snakefile"
        text = sf.read_text(encoding="utf-8")
        text = text.replace('"forecast.txt",',
                            '"forecast.txt",\n        "multi_out.txt",\n'
                            '        "multi_extra.txt",', 1)
        text += '''

rule multi:
    output:
        "multi_out.txt",
        "multi_extra.txt",
    run:
        open(output[0], "w").write("OUT-CONTENT\\n")
        open(output[1], "w").write("EXTRA-CONTENT\\n")
'''
        sf.write_text(text, encoding="utf-8")
        server = BoardServer(wf, Path(td) / "server.log")
        page = None
        try:
            server.wait_ready()
            page = open_board(browser, server, shots, n_rules=7)
            page.click("#run_all")
            wait_for(page, f"document.querySelector(\"{node('forecast')}\")"
                           ".classList.contains('react-flow__node-errored')",
                     "forecast errored after the run", timeout=180)
            wait_for(page, "document.getElementById('info').innerText"
                           ".includes('run going: False')",
                     "the run has ended", timeout=90)

            # the value card: per-output tabs, Command, Settings
            dblclick_until(page, "multi", "OUT-CONTENT",
                           "multi's first output previews")
            tabs = page.evaluate(
                "[...document.querySelectorAll('#preview_tabs .nav-link')]"
                ".map(a => a.dataset.value)")
            check(tabs == ["sb_out_0", "sb_out_1", "sb_cmd", "sb_set"],
                  f"per-output tabs then Command/Settings, got {tabs}", page)
            check(page.locator(".tb-copy-chip").count() >= 1,
                  "the copy chip is in the card header", page)
            has_fullscreen = page.evaluate(
                "!!document.querySelector('.tb-preview-card "
                ".bslib-full-screen-enter')")
            check(has_fullscreen, "the full-screen toggle is present", page)
            say("  card tabs, copy chip, full-screen toggle present")

            page.locator('#preview_tabs a[data-value="sb_cmd"]').click()
            wait_for(page, "document.getElementById('preview').innerText"
                           ".includes('open(output[0]')",
                     "the Command tab shows the recorded code", timeout=20)
            say("  Command tab shows the recorded code")
            shot(page, "j1-command-tab.png")

            # tab memory: Settings picked here stays picked for count
            page.locator('#preview_tabs a[data-value="sb_set"]').click()
            dblclick_until(page, "count", "wildcards:",
                           "count opens on the remembered Settings tab")
            wait_for(page, "(() => { const a = document.querySelector("
                           "'#preview_tabs a[data-value=\"sb_set\"]');"
                           " return !!a && a.classList.contains('active'); })()",
                     "the remembered Settings tab is the active one",
                     timeout=20)
            say("  tab memory across rules")

            # branch picker: All -> job 1 -> job 2 -> job 1 -> All
            page.locator('#preview_tabs a[data-value="sb_out_0"]').click()
            wait_for(page, "document.getElementById('preview').innerText"
                           ".includes('count/a.txt')",
                     "all-branches preview shows count/a.txt", timeout=20)
            check(page.locator("#preview_branch_next").count() >= 1,
                  "the branch picker is in the header", page)
            page.click("#preview_branch_next")
            wait_for(page, "document.getElementById('preview').innerText"
                           ".includes('s=a')",
                     "next branch shows job 1 (s=a)", timeout=20)
            page.click("#preview_branch_next")
            wait_for(page, "document.getElementById('preview').innerText"
                           ".includes('s=b')",
                     "next branch shows job 2 (s=b)", timeout=20)
            say("  branch picker steps jobs")
            page.click("#preview_branch_prev")
            page.click("#preview_branch_prev")
            wait_for(page, "document.getElementById('preview').innerText"
                           ".includes('All branches')",
                     "prev twice returns to all branches", timeout=20)
            shot(page, "j2-branch-picker.png")

            # a reasons-only edit (count's param) updates the note above
            # table's card without rebuilding table's value
            dblclick_until(page, "table", "sample", "table.csv previews")
            marked = page.evaluate(
                "(() => { window.__sbEl = document.querySelector("
                "'#preview iframe') || document.querySelector("
                "'#preview table.sb-table'); return !!window.__sbEl; })()")
            check(marked, "table's value element found to mark", page)
            sf.write_text(sf.read_text(encoding="utf-8")
                          .replace("factor=2", "factor=3"), encoding="utf-8")
            wait_for(page, "document.getElementById('preview_note')"
                           ".innerText.includes('Input files updated')",
                     "table's reason arrives in the note", timeout=90)
            same = page.evaluate(
                "window.__sbEl === (document.querySelector('#preview iframe')"
                " || document.querySelector('#preview table.sb-table'))")
            check(same, "the value DOM node survived a reasons-only edit",
                  page)
            say("  reasons-only edit: note updated, value not rebuilt")
            shot(page, "j3-no-rebuild.png")

            check_console_clean(page, "J")
            page.close()
        finally:
            if page is not None:
                page.close()
            server.stop()
    say("J. PASS")


def scenario_k(browser, shots):
    say("K. watch mode (#6): read-only board mirrors an externally "
        "started run from its log")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
        wf = fresh_workflow(Path(td) / "workflow")
        server = BoardServer(
            wf, Path(td) / "server.log",
            argv=["watch", "--project", "{workflow}", "--log", "latest",
                  "--port", "{port}"])
        page = None
        proc = None
        try:
            server.wait_ready()
            page = open_board(browser, server, shots)
            disabled = page.evaluate(
                "document.getElementById('run_all').disabled"
                " && document.getElementById('stop').disabled")
            check(disabled, "Run all/Stop are disabled in watch mode",
                  page)
            say("  board is read-only")

            # the run starts elsewhere: plain snakemake, no logger
            out_log = open(Path(td) / "external-run.log", "wb")
            proc = subprocess.Popen(
                [sys.executable, "-m", "snakemake", "--cores", "2"],
                cwd=wf, stdout=out_log, stderr=subprocess.STDOUT)

            wait_for(page, f"document.querySelector(\"{node('forecast')}\")"
                           ".classList.contains('react-flow__node-errored')",
                     "the watched run's failure reaches the board",
                     timeout=300)
            say("  forecast errored on the board, watched live")
            wait_for(page, "document.getElementById('info').innerText"
                           ".includes('run going: False')",
                     "the watched run settles", timeout=180)
            proc.wait(timeout=60)
            out_log.close()
            check(statuses(page).get("count") == "uptodate",
                  "count settles uptodate from the log fold", page)
            info = page.inner_text("#info")
            check("watch:" in info, f"the info line names the watch: {info!r}",
                  page)
            wait_for(page, "document.querySelector('a[data-value=\"problems\"] "
                           ".badge')?.textContent === '1'",
                     "the watched failure lands in Problems", timeout=30)
            say("  watched run recorded; Problems badge shows 1")
            shot(page, "k1-watched-run.png")
            check_console_clean(page, "K")
            page.close()
        finally:
            if proc is not None and proc.poll() is None:
                proc.terminate()
            if page is not None:
                page.close()
            server.stop()
    say("K. PASS")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--shots", default=None, help="folder for step screenshots")
    args = ap.parse_args(argv)
    shots = Path(args.shots) if args.shots else None

    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            scenario_a(browser, shots)
            scenario_b(browser, shots)
            scenario_c(browser, shots)
            scenario_d(browser, shots)
            scenario_e(browser, shots)
            scenario_f(browser, shots)
            scenario_g(browser, shots)
            scenario_h(browser, shots)
            scenario_i(browser, shots)
            scenario_j(browser, shots)
            scenario_k(browser, shots)
        finally:
            browser.close()
    say("ALL BROWSER CHECKS PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
