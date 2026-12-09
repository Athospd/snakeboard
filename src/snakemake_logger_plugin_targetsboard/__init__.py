"""A Snakemake logger plugin for the board: each job event becomes one JSON
line in the file named by the TARGETSBOARD_EVENTS environment variable
(BOARD_EVENTS is accepted too), which the board watches -- the same idea
as targets' progress file.

Snakemake 9 finds logger plugins by scanning installed top-level packages
named `snakemake_logger_plugin_<name>`; this distribution ships one, so
`--logger targetsboard` turns it on once the package is *installed*
(an editable install is not discovered -- a Snakemake quirk, documented
in the README).
"""
import json
import os
import time
from logging import LogRecord

from snakemake_interface_logger_plugins.base import LogHandlerBase
from snakemake_interface_logger_plugins.common import LogEvent

KEPT = {
    LogEvent.WORKFLOW_STARTED,
    LogEvent.RUN_INFO,
    LogEvent.JOB_INFO,
    LogEvent.JOB_STARTED,
    LogEvent.JOB_FINISHED,
    LogEvent.JOB_ERROR,
    LogEvent.ERROR,
    LogEvent.PROGRESS,
}
FIELDS = ["jobid", "job_id", "jobs", "rule_name", "rule_msg", "wildcards", "input", "output",
          "log", "shellcmd", "done", "total", "exception", "traceback", "location", "stats"]


class LogHandler(LogHandlerBase):
    def __post_init__(self) -> None:
        self.path = (os.environ.get("TARGETSBOARD_EVENTS")
                     or os.environ.get("BOARD_EVENTS")
                     or "targetsboard-events.jsonl")
        self.baseFilename = self.path  # Snakemake asks file handlers where they write

    def emit(self, record: LogRecord) -> None:
        event = getattr(record, "event", None)
        if event not in KEPT:
            return
        line = {"t": time.time(), "event": str(event.value if hasattr(event, "value") else event)}
        for field in FIELDS:
            value = getattr(record, field, None)
            if value is not None:
                line[field] = value if isinstance(value, (str, int, float, bool, list, dict)) else str(value)
        if event in (LogEvent.JOB_ERROR, LogEvent.ERROR):
            line["msg"] = record.getMessage()
        with open(self.path, "a", encoding="utf-8") as f:
            f.write(json.dumps(line, default=str) + "\n")

    @property
    def writes_to_stream(self) -> bool:
        return False

    @property
    def writes_to_file(self) -> bool:
        return True

    @property
    def has_filter(self) -> bool:
        return True  # it filters events itself

    @property
    def has_formatter(self) -> bool:
        return True

    @property
    def needs_rulegraph(self) -> bool:
        return False
