"""The logger plugin: events become JSON lines in $TARGETSBOARD_EVENTS."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from snakemake_interface_logger_plugins.common import LogEvent


class Plugin(unittest.TestCase):
    def test_emit_writes_json_line_and_names_its_file(self):
        import snakemake_logger_plugin_targetsboard as plugin

        with tempfile.TemporaryDirectory() as d:
            path = str(Path(d) / "events.jsonl")
            old = os.environ.get("TARGETSBOARD_EVENTS")
            os.environ["TARGETSBOARD_EVENTS"] = path
            try:
                # common_settings/settings are Snakemake's to supply; this
                # handler reads neither.
                handler = plugin.LogHandler(None, None)
            finally:
                if old is None:
                    os.environ.pop("TARGETSBOARD_EVENTS", None)
                else:
                    os.environ["TARGETSBOARD_EVENTS"] = old
            # Snakemake fails at start unless a file handler sets this
            self.assertEqual(handler.baseFilename, path)

            record = SimpleNamespace(
                event=LogEvent.JOB_FINISHED, job_id=4, jobid=None,
                getMessage=lambda: "done")
            handler.emit(record)

            (line,) = Path(path).read_text(encoding="utf-8").splitlines()
            parsed = json.loads(line)
            self.assertEqual(parsed["event"], "job_finished")
            self.assertEqual(parsed["job_id"], 4)

    def test_unkept_events_are_dropped(self):
        import snakemake_logger_plugin_targetsboard as plugin

        with tempfile.TemporaryDirectory() as d:
            path = str(Path(d) / "events.jsonl")
            old = os.environ.get("TARGETSBOARD_EVENTS")
            os.environ["TARGETSBOARD_EVENTS"] = path
            try:
                handler = plugin.LogHandler(None, None)
                handler.emit(SimpleNamespace(event=LogEvent.PROGRESS, done=1, total=3,
                                             getMessage=lambda: ""))
                handler.emit(SimpleNamespace(event=LogEvent.GROUP_INFO,
                                             getMessage=lambda: ""))
            finally:
                if old is None:
                    os.environ.pop("TARGETSBOARD_EVENTS", None)
                else:
                    os.environ["TARGETSBOARD_EVENTS"] = old
            lines = Path(path).read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(lines), 1)  # only the kept PROGRESS event


if __name__ == "__main__":
    unittest.main()
