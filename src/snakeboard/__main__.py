"""Launch the board: `snakeboard [--workflow DIR] [--port N]`.

It takes no required arguments: it reads the workflow in the current
folder (or --workflow), serves the board on port 8765, and runs until
stopped. Importing anything heavy is deferred until after argument
parsing, so `--help` is instant.
"""
import argparse


def _state_main(argv):
    """`snakeboard state [--workflow DIR] [--json] [--rule NAME]`: what
    the board would show, without a browser (see snakeboard/state.py)."""
    import json as _json

    parser = argparse.ArgumentParser(
        prog="snakeboard state",
        description="Print the board's view of a workflow (statuses, "
                    "rerun reasons, problems, the open board).")
    parser.add_argument("--workflow", default=None,
                        help="folder holding the Snakefile "
                             "(default: current folder)")
    parser.add_argument("--json", action="store_true",
                        help="print JSON instead of a summary")
    parser.add_argument("--rule", default=None,
                        help="only this rule's outdated/problem lines")
    args = parser.parse_args(argv)

    from . import state as state_mod

    workflow = args.workflow or "."
    result = state_mod.board_state(workflow)
    if args.json:
        print(_json.dumps(result, indent=1, default=str))
    else:
        print(state_mod.format_state(result, rule=args.rule))
    return 0


def _watch_main(argv):
    """`snakeboard watch [--project DIR] [--log SPEC]`: a read-only
    board mirroring a run started elsewhere, from its Snakemake log
    (see snakeboard/logwatch.py, issue #6)."""
    parser = argparse.ArgumentParser(
        prog="snakeboard watch",
        description="Watch a run you didn't start, read-only, from "
                    "its Snakemake log — locally or over ssh.")
    parser.add_argument("--project", "--workflow", dest="project",
                        default=None,
                        help="local project folder for the graph "
                             "(default: current folder)")
    parser.add_argument("--log", default="latest",
                        help="what to follow: 'latest' (newest "
                             ".snakemake/log/*.snakemake.log in the "
                             "project), a log file or pipeline folder, "
                             "or ssh://[user@]host[:port]/path (file or "
                             "folder) (default: latest)")
    parser.add_argument("--theme", default=None,
                        help="board theme to start with (overrides the "
                             "browser-remembered pick)")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765,
                        help="port to serve on (default: 8765)")
    args = parser.parse_args(argv)

    import atexit
    from pathlib import Path as _Path

    from . import state as _state
    from .app import create_app, default_workflow

    project = args.project or "."
    try:
        app = create_app(workflow_dir=project, watch_log=args.log,
                         theme=args.theme)
    except ValueError as e:
        parser.error(str(e))
    workflow_dir = _Path(project)
    url = f"http://{args.host}:{args.port}"
    print(f"watching {args.log} — read-only board at {url} "
          "(Ctrl+C to stop)", flush=True)
    try:
        _state.write_board_file(workflow_dir, url, args.host, args.port)
        atexit.register(_state.remove_board_file, workflow_dir)
    except OSError:
        pass
    app.run(host=args.host, port=args.port)
    return 0


def main(argv=None):
    import sys

    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] == "state":
        return _state_main(argv[1:])
    if argv and argv[0] == "watch":
        return _watch_main(argv[1:])
    parser = argparse.ArgumentParser(
        prog="snakeboard",
        description="A board for a Snakemake pipeline, in your browser.")
    parser.add_argument("--workflow", default=None,
                        help="folder holding the Snakefile "
                             "(default: $SNAKEBOARD_WORKFLOW, else the "
                             "current folder, else the example workflow)")
    parser.add_argument("--events", default=None,
                        help="file the logger plugin writes run events to "
                             "(default: <workflow>/.snakeboard/events.jsonl)")
    parser.add_argument("--cores", type=int, default=2,
                        help="cores to run the workflow with (default: 2)")
    parser.add_argument("--via-cli", action="store_true",
                        help="read the graph and summary through CLI "
                             "subprocesses instead of the in-process API "
                             "(fallback if the API moves in a new Snakemake)")
    parser.add_argument("--snakemake-arg", action="append", default=[],
                        metavar="ARG",
                        help="extra argument for every run the board "
                             "starts, repeatable (e.g. --snakemake-arg "
                             "--use-conda, --snakemake-arg --executor "
                             "cluster-generic); do not override "
                             "--cores/--logger/--keep-going")
    parser.add_argument("--theme", default=None,
                        help="board theme to start with (overrides the "
                             "browser-remembered pick; see "
                             "snakeboard/themes.py for the list)")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765,
                        help="port to serve on (default: 8765)")
    args = parser.parse_args(argv)

    from pathlib import Path as _Path

    import atexit

    from . import state as _state
    from .app import create_app, default_workflow

    try:
        app = create_app(workflow_dir=args.workflow, events_path=args.events,
                         cores=args.cores, via_api=not args.via_cli,
                         extra_args=args.snakemake_arg, theme=args.theme)
    except ValueError as e:
        parser.error(str(e))
    # record this board where `snakeboard state` (and the /snakeboard
    # skill) can find it; removed on exit if it is still ours
    workflow_dir = _Path(args.workflow) if args.workflow \
        else default_workflow()
    url = f"http://{args.host}:{args.port}"
    try:
        _state.write_board_file(workflow_dir, url, args.host, args.port)
        atexit.register(_state.remove_board_file, workflow_dir)
    except OSError:
        pass  # state stays readable; the board itself is unaffected
    app.run(host=args.host, port=args.port)


if __name__ == "__main__":
    main()
