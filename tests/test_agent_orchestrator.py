"""PEV loop contract: planning, one-step-at-a-time execution, validation,
handoffs, resume and cancellation.

Network-free: each test gets a temp SQLite file and a temp artifacts folder,
and the steps are local fakes so the loop is tested without any LLM.
"""
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path

from job_agent.models import Handoff, StepContext, StepResult, Validation
from job_agent.orchestrator import (HandoffPending, NotFound, Orchestrator,
                                   PlanError, RunFinished, classify_route)
from job_agent.registry import StepRegistry
from job_ingest.db import save_jobs
from job_ingest.models import Job


class DoneStep:
    name = "done"

    def execute(self, ctx: StepContext) -> StepResult:
        ctx.data["count"] = ctx.data.get("count", 0) + 1
        return StepResult(status="done", detail="did the thing")

    def validate(self, ctx: StepContext, result: StepResult) -> Validation:
        return Validation(ctx.data.get("count") == 1, "ran exactly once")


class AfterWaitStep:
    name = "after_wait"

    def execute(self, ctx: StepContext) -> StepResult:
        return StepResult(status="done", detail="second step ran")

    def validate(self, ctx: StepContext, result: StepResult) -> Validation:
        return Validation(True, "ok")


class WaitStep:
    name = "wait"

    def execute(self, ctx: StepContext) -> StepResult:
        ctx.data["prepared"] = True
        return StepResult(
            status="waiting", detail="needs you",
            handoff=Handoff("login", "Log in", "https://example.com/login"))

    def validate(self, ctx: StepContext, result: StepResult) -> Validation:
        if not ctx.data.get("prepared"):
            return Validation(False, "scratch data lost across resume")
        return Validation(ctx.data.get("decision") == "approved",
                          "not approved")


class FailStep:
    name = "fail"

    def execute(self, ctx: StepContext) -> StepResult:
        return StepResult(status="failed", detail="no way forward")

    def validate(self, ctx: StepContext, result: StepResult) -> Validation:
        return Validation(True)


class InvalidStep:
    name = "invalid"

    def execute(self, ctx: StepContext) -> StepResult:
        return StepResult(status="done", detail="looks fine")

    def validate(self, ctx: StepContext, result: StepResult) -> Validation:
        return Validation(False, "actually wrong")


class BoomStep:
    name = "boom"

    def execute(self, ctx: StepContext) -> StepResult:
        raise RuntimeError("kaboom")

    def validate(self, ctx: StepContext, result: StepResult) -> Validation:
        return Validation(True)


class _Case(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.db = os.path.join(self._tmp.name, "jobs.db")
        save_jobs([Job(title="Backend Engineer", company="Acme",
                       description="We need Python. " * 10, location="Remote",
                       url="https://boards.greenhouse.io/acme/jobs/1",
                       source="greenhouse:acme")], self.db)
        self.registry = StepRegistry()
        for step in (DoneStep(), AfterWaitStep(), WaitStep(), FailStep(),
                     InvalidStep(), BoomStep()):
            self.registry.register(step)
        self.agent = Orchestrator(
            self.db, self.registry,
            artifacts_root=os.path.join(self._tmp.name, "applications"))

    def tearDown(self):
        self._tmp.cleanup()


class TestPlan(_Case):
    def test_create_stores_ordered_steps_and_route(self):
        run = self.agent.create(1, ["done", "after_wait"])
        self.assertEqual(run["route"], "ats")
        self.assertEqual([s["name"] for s in run["steps"]],
                         ["done", "after_wait"])
        self.assertEqual([s["position"] for s in run["steps"]], [0, 1])
        self.assertEqual(run["status"], "planned")

    def test_create_makes_the_artifacts_folder(self):
        run = self.agent.create(1, ["done"])
        self.assertTrue(Path(self.agent.artifacts_dir(run["id"])).is_dir())

    def test_create_unknown_step_writes_nothing(self):
        with self.assertRaises(PlanError):
            self.agent.create(1, ["done", "nope"])
        self.assertEqual(self.agent.list()["total"], 0)

    def test_create_empty_plan_is_rejected(self):
        with self.assertRaises(PlanError):
            self.agent.create(1, [])

    def test_create_unknown_job(self):
        with self.assertRaises(NotFound):
            self.agent.create(999, ["done"])

    def test_get_unknown_run(self):
        with self.assertRaises(NotFound):
            self.agent.get(999)


class TestClassifyRoute(unittest.TestCase):
    def test_ats_host_wins(self):
        self.assertEqual(classify_route(
            {"url": "https://jobs.lever.co/acme", "source": ""}), "ats")
        self.assertEqual(classify_route(
            {"url": "https://boards.greenhouse.io/acme", "source": ""}), "ats")

    def test_ats_source_without_url(self):
        self.assertEqual(classify_route(
            {"url": "", "source": "ashby:acme"}), "ats")

    def test_email_address_plus_hint(self):
        self.assertEqual(classify_route(
            {"url": "https://acme.com", "description":
             "Send your CV to jobs@acme.com"}), "email")

    def test_email_address_alone_is_not_email_route(self):
        self.assertEqual(classify_route(
            {"url": "https://acme.com",
             "description": "Questions? hr@acme.com"}), "portal")

    def test_ats_beats_email(self):
        self.assertEqual(classify_route(
            {"url": "https://jobs.lever.co/acme",
             "description": "or email jobs@acme.com"}), "ats")

    def test_plain_posting_is_portal(self):
        self.assertEqual(classify_route(
            {"url": "https://acme.com/careers/1", "description": "Apply"}),
            "portal")


class TestExecuteValidate(_Case):
    def test_advance_runs_exactly_one_step(self):
        run = self.agent.create(1, ["done", "after_wait"])
        run = self.agent.advance(run["id"])
        self.assertEqual(run["steps"][0]["status"], "done")
        self.assertEqual(run["steps"][1]["status"], "pending")
        self.assertEqual(run["status"], "running")

    def test_last_step_completes_the_run(self):
        run = self.agent.create(1, ["done", "after_wait"])
        run = self.agent.advance(run["id"])
        run = self.agent.advance(run["id"])
        self.assertEqual(run["status"], "completed")
        self.assertTrue(all(s["status"] == "done" for s in run["steps"]))

    def test_step_left_running_by_a_crash_is_picked_up_again(self):
        from job_agent import store

        run = self.agent.create(1, ["done", "after_wait"])
        store.start_step(self.db, run["steps"][0]["id"])  # process died here
        run = self.agent.advance(run["id"])
        self.assertEqual(run["steps"][0]["status"], "done")
        self.assertEqual(run["steps"][1]["status"], "pending")
        events = store.get_events(self.db, run["id"])
        self.assertTrue(any(e["event"] == "step_resumed" for e in events),
                        [e["event"] for e in events])

    def test_advance_after_terminal_run_is_rejected(self):
        run = self.agent.create(1, ["done"])
        run = self.agent.advance(run["id"])
        with self.assertRaises(RunFinished):
            self.agent.advance(run["id"])

    def test_failed_result_stops_the_run(self):
        run = self.agent.create(1, ["fail", "done"])
        run = self.agent.advance(run["id"])
        self.assertEqual(run["status"], "failed")
        self.assertEqual(run["steps"][0]["status"], "failed")
        self.assertEqual(run["steps"][1]["status"], "pending")

    def test_validation_failure_stops_the_run(self):
        run = self.agent.create(1, ["invalid", "done"])
        run = self.agent.advance(run["id"])
        self.assertEqual(run["status"], "failed")
        self.assertIn("actually wrong", run["steps"][0]["detail"])
        self.assertEqual(run["steps"][1]["status"], "pending")

    def test_step_crash_becomes_run_state(self):
        run = self.agent.create(1, ["boom"])
        run = self.agent.advance(run["id"])
        self.assertEqual(run["status"], "failed")
        self.assertIn("kaboom", run["steps"][0]["detail"])


class TestHandoff(_Case):
    def test_waiting_pauses_and_persists_the_handoff(self):
        run = self.agent.create(1, ["wait", "after_wait"])
        run = self.agent.advance(run["id"])
        self.assertEqual(run["status"], "waiting_for_user")
        self.assertEqual(run["current_step"], "wait")
        self.assertEqual(run["steps"][0]["status"], "waiting_for_user")
        self.assertEqual(run["steps"][0]["handoff"]["kind"], "login")
        self.assertIsNone(run["steps"][0]["finished_at"])

    def test_advance_without_decision_reports_the_handoff(self):
        run = self.agent.create(1, ["wait"])
        self.agent.advance(run["id"])
        with self.assertRaises(HandoffPending) as caught:
            self.agent.advance(run["id"])
        self.assertEqual(caught.exception.handoff["kind"], "login")

    def test_approved_resume_validates_and_keeps_scratch_data(self):
        run = self.agent.create(1, ["wait", "after_wait"])
        self.agent.advance(run["id"])
        run = self.agent.advance(run["id"], "approved")
        self.assertEqual(run["status"], "running")
        self.assertEqual(run["steps"][0]["status"], "done")
        self.assertEqual(run["steps"][1]["status"], "pending")
        self.assertTrue(run["data"]["prepared"])
        self.assertEqual(run["data"]["decision"], "approved")
        run = self.agent.advance(run["id"])
        self.assertEqual(run["status"], "completed")

    def test_rejected_handoff_cancels_the_run(self):
        run = self.agent.create(1, ["wait", "after_wait"])
        self.agent.advance(run["id"])
        run = self.agent.advance(run["id"], "rejected")
        self.assertEqual(run["status"], "cancelled")
        self.assertEqual(run["steps"][0]["status"], "skipped")
        self.assertEqual(run["steps"][1]["status"], "skipped")

    def test_decision_without_a_waiting_step_is_rejected(self):
        run = self.agent.create(1, ["done"])
        with self.assertRaises(PlanError):
            self.agent.advance(run["id"], "approved")


class TestLedger(_Case):
    def test_events_tell_the_pev_story_in_order(self):
        run = self.agent.create(1, ["done"])
        run = self.agent.advance(run["id"])
        events = [e["event"] for e in run["events"]]
        self.assertEqual(events, ["run_created", "step_started", "step_done",
                                  "run_completed"])

    def test_handoff_events_are_recorded(self):
        run = self.agent.create(1, ["wait"])
        self.agent.advance(run["id"])
        run = self.agent.advance(run["id"], "approved")
        events = [e["event"] for e in run["events"]]
        self.assertIn("handoff", events)
        self.assertIn("handoff_resolved", events)

    def test_list_filters_by_status(self):
        run = self.agent.create(1, ["wait"])
        self.agent.advance(run["id"])
        self.assertEqual(self.agent.list(status="waiting_for_user")["total"], 1)
        self.assertEqual(self.agent.list(status="completed")["total"], 0)

    def test_cancel_skips_open_steps(self):
        run = self.agent.create(1, ["done", "after_wait"])
        run = self.agent.cancel(run["id"])
        self.assertEqual(run["status"], "cancelled")
        self.assertTrue(all(s["status"] == "skipped" for s in run["steps"]))
        with self.assertRaises(RunFinished):
            self.agent.advance(run["id"])

    def test_run_survives_the_posting_being_purged(self):
        run = self.agent.create(1, ["done"])
        with sqlite3.connect(self.db) as conn:
            conn.execute("DELETE FROM jobs")
        run = self.agent.advance(run["id"])
        self.assertEqual(run["status"], "completed")
        self.assertEqual(run["data"]["job"]["title"], "Backend Engineer")
        self.assertIsNone(run["job_title"])  # LEFT JOIN: run still readable


if __name__ == "__main__":
    unittest.main()
