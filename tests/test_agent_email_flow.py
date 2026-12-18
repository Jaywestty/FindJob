"""End-to-end Phase 3: the email route drafts the mail, waits for the person
to send it, then records the application in tracking."""
import tempfile
import unittest
from pathlib import Path

import yaml

from job_agent.orchestrator import Orchestrator
from job_agent.steps import default_registry
from job_ingest.db import save_jobs
from job_ingest.models import Job
from job_ingest.tracking import get_job
from tests.cv_samples import EMAIL_JD, JD, base_cv

EMAIL_PIPELINE = ["fetch_jd", "extract_requirements", "tailor_cv", "ats_check",
                  "write_cover_letter", "await_cv_review", "draft_email",
                  "await_email_sent", "record_application"]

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

    def _job(self, description: str = EMAIL_JD,
             url: str = "https://acmecorp.com/careers/1") -> int:
        save_jobs([Job(title="Backend Engineer", company="Acme Corp",
                       description=description, location="Remote", url=url,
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


class TestEmailRoute(_Case):
    def test_full_email_application(self):
        self._job()
        agent = Orchestrator(self.db, default_registry())
        run = agent.create(1)
        self.assertEqual(run["route"], "email")
        self.assertEqual([s["name"] for s in run["steps"]], EMAIL_PIPELINE)

        run = self._settle(agent, run["id"])
        self.assertEqual(run["status"], "waiting_for_user",
                         [(s["name"], s["status"], s["detail"])
                          for s in run["steps"]])
        self.assertEqual(run["current_step"], "await_cv_review")

        run = self._settle(agent, run["id"], decision="approved")
        self.assertEqual(run["current_step"], "await_email_sent")
        artifacts = Path(agent.artifacts_dir(run["id"]))
        for name in ("email.eml", "email.md", "Ada Example CV.docx", "Ada Example Cover Letter.docx"):
            self.assertTrue((artifacts / name).is_file(), name)
        self.assertEqual(get_job(self.db, 1)["applied"], 0)  # not sent yet

        run = self._settle(agent, run["id"], decision="approved")
        self.assertEqual(run["status"], "completed")
        row = get_job(self.db, 1)
        self.assertEqual(row["applied"], 1)
        self.assertIn(f"agent run #{run['id']}", row["notes"])
        self.assertIsNone(row["interview_status"])  # the person sets that

    def test_no_recipient_fails_the_draft(self):
        self._job(description=JD,
                  url="https://boards.greenhouse.io/acme/jobs/1")
        agent = Orchestrator(self.db, default_registry())
        # Jump straight to draft_email, without the review/send/record steps.
        run = agent.create(1, steps=EMAIL_PIPELINE[:5] + ["draft_email"])
        run = self._settle(agent, run["id"])
        self.assertEqual(run["status"], "failed")
        detail = next(s for s in run["steps"]
                      if s["name"] == "draft_email")["detail"]
        self.assertIn("no application email", detail)

    def test_rejected_email_draft_stops_the_run(self):
        self._job()
        agent = Orchestrator(self.db, default_registry())
        run = agent.create(1)
        draft = Path(agent.artifacts_dir(run["id"])) / "email_draft.yaml"
        draft.write_text(yaml.safe_dump({
            "subject": "Application",
            "body": "Dear team, " + "word " * 40 + " I saved 999 hours."}),
            encoding="utf-8")
        run = self._settle(agent, run["id"])
        self.assertEqual(run["current_step"], "await_cv_review")
        run = self._settle(agent, run["id"], decision="approved")
        self.assertEqual(run["status"], "failed")
        detail = next(s for s in run["steps"]
                      if s["name"] == "draft_email")["detail"]
        self.assertIn("rejected", detail)
        self.assertIn("999", detail)


if __name__ == "__main__":
    unittest.main()
