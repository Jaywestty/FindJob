"""End-to-end Phase 2: a tracked job through the real registered steps.

Uses the actual default registry, a temp database, a temp base CV and a temp
artifact folder, so it proves the wiring (routes, context, artifacts,
validation) rather than re-testing each module.
"""
import tempfile
import unittest
from pathlib import Path

import yaml

from job_agent.orchestrator import Orchestrator
from job_agent.steps import default_registry
from job_ingest.db import save_jobs
from job_ingest.models import Job
from tests.cv_samples import (DATA_ENTRY_JD, JD, base_cv,
                              data_entry_base_cv)

PIPELINE = ["fetch_jd", "extract_requirements", "tailor_cv", "ats_check",
            "write_cover_letter", "await_cv_review", "prepare_form_pack",
            "await_login", "await_form_submission", "record_application"]

ARTIFACTS = ("jd.md", "requirements.json", "tailoring_brief.md",
             "tailored_cv.json", "Ada Example CV.md", "Ada Example CV.txt",
             "Ada Example CV.docx",
             "ats_report.json", "Ada Example Cover Letter.txt",
             "Ada Example Cover Letter.docx",
             "form_fields.json", "application_pack.md")

_SETTLED = {"waiting_for_user", "completed", "failed", "cancelled"}


class _Case(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        root = Path(self._tmp.name)
        self.db = str(root / "jobs.db")
        self.base_cv = root / "base_cv.yaml"
        self.base_cv.write_text(yaml.safe_dump(base_cv()), encoding="utf-8")
        save_jobs([Job(title="Backend Engineer", company="Acme Corp",
                       description=JD, location="Remote",
                       url="https://boards.greenhouse.io/acme/jobs/7",
                       source="greenhouse:acme")], self.db)
        self.agent = Orchestrator(self.db, default_registry())

    def tearDown(self):
        self._tmp.cleanup()

    def _settle(self, run_id: int, decision: str | None = None) -> dict:
        """Advance until the run waits, finishes or fails."""
        if decision is not None:
            run = self.agent.advance(run_id, decision)
        else:
            run = self.agent.get(run_id)
        for _ in range(12):
            if run["status"] in _SETTLED:
                return run
            run = self.agent.advance(run_id)
        self.fail(f"run did not settle: {run['status']}")

    def _step(self, run: dict, name: str) -> dict:
        return next(s for s in run["steps"] if s["name"] == name)


class TestFullFlow(_Case):
    def test_ats_route_runs_the_whole_pipeline(self):
        run = self.agent.create(1)
        self.assertEqual(run["route"], "ats")
        self.assertEqual([s["name"] for s in run["steps"]], PIPELINE)

        run = self._settle(run["id"])
        self.assertEqual(run["status"], "waiting_for_user",
                         [(s["name"], s["status"], s["detail"])
                          for s in run["steps"]])
        self.assertEqual(run["current_step"], "await_cv_review")
        artifacts = Path(self.agent.artifacts_dir(run["id"]))
        for name in ARTIFACTS[:10]:
            self.assertTrue((artifacts / name).is_file(), name)
        self.assertGreater(run["data"].get("ats_score", 0), 0)

        run = self._settle(run["id"], decision="approved")
        self.assertEqual(run["current_step"], "await_form_submission")
        for name in ARTIFACTS[10:]:
            self.assertTrue((artifacts / name).is_file(), name)

        run = self._settle(run["id"], decision="approved")
        self.assertEqual(run["status"], "completed")

    def test_missing_base_cv_fails_with_a_hint(self):
        self.base_cv.unlink()
        run = self._settle(self.agent.create(1)["id"])
        self.assertEqual(run["status"], "failed")
        self.assertIn("base_cv.yaml", self._step(run, "tailor_cv")["detail"])

    def test_rejected_draft_stops_the_run(self):
        run = self.agent.create(1)
        draft = Path(self.agent.artifacts_dir(run["id"])) / "tailored_cv.yaml"
        draft.write_text(yaml.safe_dump({
            "experience": [{"role": "exp0", "bullets": [
                {"source": "exp0-b0",
                 "text": "Rebuilt the pipeline, saving 999 minutes."}]}],
        }), encoding="utf-8")
        run = self._settle(run["id"])
        self.assertEqual(run["status"], "failed")
        detail = self._step(run, "tailor_cv")["detail"]
        self.assertIn("rejected", detail)
        self.assertIn("999", detail)


class TestDataEntryFlow(_Case):
    """The same full pipeline on a non-engineering job and CV."""

    def setUp(self):
        super().setUp()
        self.base_cv.write_text(yaml.safe_dump(data_entry_base_cv()),
                                encoding="utf-8")
        save_jobs([Job(title="Data Entry Clerk", company="Acme Logistics",
                       description=DATA_ENTRY_JD, location="Lagos, Nigeria",
                       url="https://boards.greenhouse.io/acmelogistics/jobs/9",
                       source="greenhouse:acmelogistics")], self.db)
        self.agent = Orchestrator(self.db, default_registry())

    def test_data_entry_job_builds_a_cv_and_completes(self):
        run = self.agent.create(2)
        self.assertEqual(run["route"], "ats")
        run = self._settle(run["id"])
        self.assertEqual(run["status"], "waiting_for_user",
                         [(s["name"], s["status"], s["detail"])
                          for s in run["steps"]])
        self.assertEqual(run["current_step"], "await_cv_review")
        artifacts = Path(self.agent.artifacts_dir(run["id"]))
        for name in ("jd.md", "tailoring_brief.md", "Bola Example CV.docx",
                     "ats_report.json"):
            self.assertTrue((artifacts / name).is_file(), name)

        run = self._settle(run["id"], decision="approved")
        self.assertEqual(run["current_step"], "await_form_submission")
        self.assertTrue((artifacts / "application_pack.md").is_file())

        run = self._settle(run["id"], decision="approved")
        self.assertEqual(run["status"], "completed")


if __name__ == "__main__":
    unittest.main()
