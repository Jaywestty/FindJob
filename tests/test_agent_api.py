"""Application-agent API contract: create, list, detail, advance, resume and
cancel, driven in-process through FastAPI's TestClient.

Network-free: temp SQLite + temp artifacts folder per test, and the agent
registry is patched when a test needs a handoff step.
"""
import gc
import os
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

import api
from job_agent.models import Handoff, StepContext, StepResult, Validation
from job_agent.registry import StepRegistry
from job_ingest.db import save_jobs
from job_ingest.models import Job


class WaitStep:
    name = "wait"

    def execute(self, ctx: StepContext) -> StepResult:
        return StepResult(
            status="waiting", detail="needs you",
            handoff=Handoff("login", "Log in", "https://example.com/login"))

    def validate(self, ctx: StepContext, result: StepResult) -> Validation:
        return Validation(ctx.data.get("decision") == "approved",
                          "not approved")


class _Case(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.db = os.path.join(self._tmp.name, "jobs.db")
        save_jobs([Job(title="Backend Engineer", company="Acme",
                       description="We need Python. " * 10, location="Remote",
                       url="https://boards.greenhouse.io/acme/jobs/1",
                       source="greenhouse:acme")], self.db)
        self._orig_db_path = api.db_path
        api.db_path = lambda: self.db
        api._API_COLS_ENSURED = False
        api._agent_registry = None
        self.client = TestClient(api.app)

    def tearDown(self):
        api.db_path = self._orig_db_path
        api._API_COLS_ENSURED = False
        api._agent_registry = None
        gc.collect()
        self._tmp.cleanup()

    def _create(self, **payload) -> dict:
        r = self.client.post("/api/applications", json={"job_id": 1, **payload})
        self.assertEqual(r.status_code, 201, r.text)
        return r.json()


class TestApplications(_Case):
    def test_create_plans_the_route_and_steps(self):
        run = self._create()
        self.assertEqual(run["route"], "ats")
        self.assertEqual([s["name"] for s in run["steps"]],
                         ["fetch_jd", "extract_requirements", "tailor_cv",
                          "ats_check", "write_cover_letter", "await_cv_review",
                          "prepare_form_pack", "await_login",
                          "await_form_submission", "record_application"])
        self.assertEqual(run["status"], "planned")
        self.assertEqual(run["job_title"], "Backend Engineer")

    def test_create_unknown_job_is_404(self):
        r = self.client.post("/api/applications", json={"job_id": 999})
        self.assertEqual(r.status_code, 404)

    def test_create_unknown_step_is_422(self):
        r = self.client.post("/api/applications",
                             json={"job_id": 1, "steps": ["nope"]})
        self.assertEqual(r.status_code, 422)

    def test_list_and_detail(self):
        run = self._create()
        listing = self.client.get("/api/applications").json()
        self.assertEqual(listing["total"], 1)
        self.assertEqual(listing["runs"][0]["id"], run["id"])
        detail = self.client.get(f"/api/applications/{run['id']}")
        self.assertEqual(detail.status_code, 200)
        self.assertEqual(detail.json()["events"][0]["event"], "run_created")

    def test_detail_unknown_run_is_404(self):
        self.assertEqual(
            self.client.get("/api/applications/999").status_code, 404)

    def test_advance_runs_the_whole_happy_path(self):
        # Explicit steps: this test is about the handoff mechanics, not the
        # CV pipeline (test_agent_cv_flow covers that end to end).
        run = self._create(steps=["fetch_jd", "await_plan_review"])
        run_id = run["id"]
        url = f"/api/applications/{run_id}/advance"

        r = self.client.post(url)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["steps"][0]["status"], "done")
        self.assertEqual(r.json()["status"], "running")

        r = self.client.post(url)  # the review handoff
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["status"], "waiting_for_user")
        self.assertEqual(r.json()["steps"][1]["handoff"]["kind"],
                         "review_plan")

        r = self.client.post(url)  # no decision while waiting
        self.assertEqual(r.status_code, 409)
        self.assertEqual(r.json()["detail"]["handoff"]["kind"], "review_plan")

        r = self.client.post(url, json={"decision": "approved"})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["status"], "completed")

        r = self.client.post(url)  # finished runs refuse more work
        self.assertEqual(r.status_code, 409)

        jd = (Path(self.db).parent / "applications" / f"run-{run_id}" /
              "jd.md")
        self.assertTrue(jd.is_file())
        self.assertIn("Backend Engineer", jd.read_text(encoding="utf-8"))

    def test_rejected_handoff_cancels(self):
        run = self._create(steps=["fetch_jd", "await_plan_review"])
        url = f"/api/applications/{run['id']}/advance"
        self.client.post(url)  # fetch_jd
        self.client.post(url)  # handoff
        r = self.client.post(url, json={"decision": "rejected"})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["status"], "cancelled")

    def test_cancel_then_advance_is_409(self):
        run = self._create()
        r = self.client.post(f"/api/applications/{run['id']}/cancel")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["status"], "cancelled")
        self.assertEqual(
            self.client.post(
                f"/api/applications/{run['id']}/advance").status_code, 409)

    def test_custom_handoff_step_round_trip(self):
        registry = StepRegistry()
        registry.register(WaitStep())
        api._agent_registry = registry
        run = self._create(steps=["wait"])
        url = f"/api/applications/{run['id']}/advance"
        r = self.client.post(url)
        self.assertEqual(r.json()["status"], "waiting_for_user")
        r = self.client.post(url, json={"decision": "approved"})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["status"], "completed")


if __name__ == "__main__":
    unittest.main()
