"""The run folding: logger events -> per-rule progress, errors, statuses."""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from snakeboard.events import console_tail, idle_statuses, node_type, run_progress


class RunProgress(unittest.TestCase):
    def test_counts_and_error_detail(self):
        events = [
            {"event": "run_info", "stats": {"count": 3, "total": 3}},
            {"event": "job_info", "jobid": 1, "rule_name": "count"},
            {"event": "job_info", "jobid": 2, "rule_name": "count"},
            {"event": "job_finished", "job_id": 1},
            {"event": "error", "msg": "RuleException: boom\n  at count"},
            {"event": "job_error", "jobid": 2, "rule_name": "count", "log": ["logs/x.log"]},
        ]
        running, per_rule, errors = run_progress(events)
        self.assertEqual(per_rule["count"], {"total": 3, "done": 2, "errored": 1})
        self.assertEqual(running, set())
        # the exception from the error event just before the job_error wins
        self.assertEqual(errors["count"]["detail"], "RuleException: boom\n  at count")
        self.assertEqual(errors["count"]["job"]["log"], ["logs/x.log"])

    def test_running_rules(self):
        events = [
            {"event": "run_info", "stats": {"slow": 3}},
            {"event": "job_info", "jobid": 7, "rule_name": "slow"},
        ]
        running, per_rule, errors = run_progress(events)
        self.assertEqual(running, {"slow"})
        self.assertEqual(per_rule["slow"]["total"], 3)
        self.assertEqual(errors, {})

    def test_node_type_falls_back_to_outdated(self):
        self.assertEqual(node_type("running"), "running")
        self.assertEqual(node_type("canceled"), "outdated")


def rule(name, pending_statuses, details=None):
    return SimpleNamespace(
        name=name,
        pending=[{"status": s} for s in pending_statuses],
        reasons=sorted(set(pending_statuses)),
        details=details or [],
    )


class IdleStatuses(unittest.TestCase):
    def test_pending_errored_and_clean(self):
        state = {"rules": {
            "count": rule("count", ["params changed"]),
            "forecast": rule("forecast", ["missing"]),
            "summary": rule("summary", []),
        }}
        errors = {"forecast": {"job": {}, "detail": "x"}}
        out = idle_statuses(state, errors)
        self.assertEqual(out["count"], ("outdated", "params changed"))
        self.assertEqual(out["forecast"][0], "errored")
        self.assertEqual(out["summary"], ("uptodate", ""))

    def test_detailed_reasons_become_the_description(self):
        state = {"rules": {"count": rule(
            "count", ["params changed"],
            details=["Params have changed since last execution: before: 2 now: 3"])}}
        out = idle_statuses(state, {})
        self.assertEqual(out["count"], (
            "outdated",
            "Params have changed since last execution: before: 2 now: 3"))

    def test_description_caps_detailed_reasons(self):
        details = [f"reason {i}" for i in range(5)]
        state = {"rules": {"slow": rule("slow", ["missing"], details=details)}}
        out = idle_statuses(state, {})
        self.assertEqual(out["slow"][1], "reason 0; reason 1; reason 2; … +2 more")

    def test_missing_details_attribute_falls_back(self):
        bare = SimpleNamespace(name="x", pending=[{"status": "missing"}],
                               reasons=["missing"])
        out = idle_statuses({"rules": {"x": bare}}, {})
        self.assertEqual(out["x"], ("outdated", "missing"))

    def test_error_without_pending_outputs_is_not_errored(self):
        # an errored rule whose outputs are all built again is not red:
        # --summary is the authority between runs
        state = {"rules": {"forecast": rule("forecast", [])}}
        out = idle_statuses(state, {"forecast": {"job": {}, "detail": "x"}})
        self.assertEqual(out["forecast"], ("uptodate", ""))


class ConsoleTail(unittest.TestCase):
    def test_missing_file_is_empty(self):
        self.assertEqual(console_tail("/nonexistent/console.log"), "")

    def test_returns_only_the_tail(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "console.log"
            p.write_text("x" * 10000 + "boom", encoding="utf-8")
            tail = console_tail(p, limit=100)
            self.assertEqual(len(tail), 100)
            self.assertTrue(tail.endswith("boom"))


if __name__ == "__main__":
    unittest.main()
