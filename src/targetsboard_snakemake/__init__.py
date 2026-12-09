"""targetsboard-snakemake: a board for a Snakemake pipeline.

The front end is targetsboard's own React Flow widget (vendored in
``www/``, see ``docs/FRONTEND_CONTRACT.md`` for its provenance and the
contract it implies); this package is the Python back end. It reads a
workflow's rules, edges, statuses and reasons from Snakemake, follows a
run through the logger plugin's events, and speaks the widget's messages
exactly as the R board does.
"""

__version__ = "0.1.0"

__all__ = ["__version__"]
