"""Launch the board: `targetsboard-snakemake [--workflow DIR] [--port N]`.

Like targetsboard's `tar_board()`, it takes no required arguments: it
reads the workflow in the current folder (or --workflow), serves the
board on port 8765, and runs until stopped. Importing anything heavy is
deferred until after argument parsing, so `--help` is instant.
"""
import argparse


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="targetsboard-snakemake",
        description="A board for a Snakemake pipeline, in your browser.")
    parser.add_argument("--workflow", default=None,
                        help="folder holding the Snakefile "
                             "(default: $TARGETSBOARD_WORKFLOW, else the "
                             "current folder, else the example workflow)")
    parser.add_argument("--events", default=None,
                        help="file the logger plugin writes run events to "
                             "(default: <workflow>/.targetsboard/events.jsonl)")
    parser.add_argument("--cores", type=int, default=2,
                        help="cores to run the workflow with (default: 2)")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765,
                        help="port to serve on (default: 8765)")
    args = parser.parse_args(argv)

    from .app import create_app

    app = create_app(workflow_dir=args.workflow, events_path=args.events,
                     cores=args.cores)
    app.run(host=args.host, port=args.port)


if __name__ == "__main__":
    main()
