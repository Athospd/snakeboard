"""Launch the board: `snakeboard [--workflow DIR] [--port N]`.

It takes no required arguments: it reads the workflow in the current
folder (or --workflow), serves the board on port 8765, and runs until
stopped. Importing anything heavy is deferred until after argument
parsing, so `--help` is instant.
"""
import argparse


def main(argv=None):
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
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765,
                        help="port to serve on (default: 8765)")
    args = parser.parse_args(argv)

    from .app import create_app

    app = create_app(workflow_dir=args.workflow, events_path=args.events,
                     cores=args.cores, via_api=not args.via_cli,
                     extra_args=args.snakemake_arg)
    app.run(host=args.host, port=args.port)


if __name__ == "__main__":
    main()
