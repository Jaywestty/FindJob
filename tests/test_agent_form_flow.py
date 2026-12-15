"""End-to-end Phase 4: form routes prepare a pack, gate on login when the
platform needs an account, wait for the submission, then record it."""
import tempfile
import unittest
from pathlib import Path

import yaml

from job_agent.orchestrator import Orchestrator
from job_agent.steps import default_registry
from job_ingest.db import save_jobs
from job_ingest.models import Job
from job_ingest.tracking import get_job
from tests.cv_samples import JD, base_cv

FORM_PIPELINE = ["fetch_jd", "extract_requirements", "tailor_cv", "ats_check",
                 "write_cover_letter", "await_cv_review", "prepare_form_pack",
                 "await_login", "await_form_submission", "record_application"]

_SETTLED = {"waiting_for_user", "completed", "failed", "cancelled"}


class _Case(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        root = Path(self._tmp.name)
        self.db = str(root / "jobs.db")
        self.base_cv = root / "base_cv.yaml"
        self.base_cv.write_text(yaml.safe_dump(base_cv()), encoding="utf-8")

    def tearDown(self):
        self._tmp.cleanup()

    def _job(self, url: str) -> int:
        save_jobs([Job(title="Backend Engineer", company="Acme Corp",
                       description=JD, location="Remote", url=url,
                       source="example")], self.db)
        return 1

    def _settle(self, agent: Orchestrator, run_id: int,
                decision: str | None = None) -> dict:
        run = (agent.advance(run_id, decision) if decision is not None
               else agent.get(run_id))
        for _ in range(15):
            if run["status"] in _SETTLED:
                return run
            run = agent.advance(run_id)
        self.fail(f"run did not settle: {run['status']}")

    def _step(self, run: dict, name: str) -> dict:
        return next(s for s in run["steps"] if s["name"] == name)


class TestFormRoute(_Case):
    def test_public_ats_form_runs_to_the_submission_gate(self):
        self._job("https://boards.greenhouse.io/acme/jobs/7")
        agent = Orchestrator(self.db, default_registry())
        run = agent.create(1)
        self.assertEqual(run["route"], "ats")
        self.assertEqual([s["name"] for s in run["steps"]], FORM_PIPELINE)

        run = self._settle(agent, run["id"])
        self.assertEqual(run["status"], "waiting_for_user",
                         [(s["name"], s["status"], s["detail"])
                          for s in run["steps"]])
        self.assertEqual(run["current_step"], "await_cv_review")

        run = self._settle(agent, run["id"], decision="approved")
        self.assertEqual(run["current_step"], "await_form_submission")
        pack = (Path(agent.artifacts_dir(run["id"]))
                / "application_pack.md")
        self.assertTrue(pack.is_file())
        self.assertIn("Greenhouse", pack.read_text(encoding="utf-8"))
        self.assertEqual(get_job(self.db, 1)["applied"], 0)  # not submitted

        run = self._settle(agent, run["id"], decision="approved")
        self.assertEqual(run["status"], "completed")
        row = get_job(self.db, 1)
        self.assertEqual(row["applied"], 1)
        self.assertIn(f"agent run #{run['id']}", row["notes"])
        self.assertIn("(form)", row["notes"])
        self.assertIsNone(row["interview_status"])  # the person sets that

    def test_login_platform_pauses_before_the_form(self):
        url = "https://www.linkedin.com/jobs/view/123"
        self._job(url)
        agent = Orchestrator(self.db, default_registry())
        run = agent.create(1)
        self.assertEqual(run["route"], "portal")

        run = self._settle(agent, run["id"])
        self.assertEqual(run["current_step"], "await_cv_review")

        run = self._settle(agent, run["id"], decision="approved")
        self.assertEqual(run["current_step"], "await_login")
        handoff = self._step(run, "await_login")["handoff"]
        self.assertEqual(handoff["kind"], "login")
        self.assertEqual(handoff["url"], url)

        run = self._settle(agent, run["id"], decision="approved")
        self.assertEqual(run["current_step"], "await_form_submission")

        run = self._settle(agent, run["id"], decision="approved")
        self.assertEqual(run["status"], "completed")
        self.assertEqual(get_job(self.db, 1)["applied"], 1)


if __name__ == "__main__":
    unittest.main()
