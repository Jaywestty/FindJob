"""Hunt logic: the 3-day queue, exclusions, run driving and parking.

Network-free: a fake client stands in for the API and a temp folder for the
run artifacts, so the CLI's decisions are tested without a server or browser.
"""
import json
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

import yaml

from job_agent import hunt
from job_agent.cv.requirements import Requirements
from tests.cv_samples import BASE_CV


def _job(n: int, days_ago: int | None = 1, match: float = 50.0,
         applied: bool = False, notes: str | None = None,
         remote_scope: str = "", location: str = "Remote") -> dict:
    posted = (None if days_ago is None else
              (date.today() - timedelta(days=days_ago)).isoformat()
              + "T10:00:00+00:00")
    return {"id": n, "title": f"Job {n}", "company": "Acme",
            "location": location, "posted_date": posted,
            "match_percentage": match, "applied": applied, "notes": notes,
            "remote_scope": remote_scope}


class FakeClient:
    def __init__(self, jobs: list[dict] | None = None,
                 runs: list[dict] | None = None) -> None:
        self.job_rows = {j["id"]: dict(j) for j in jobs or []}
        self.run_rows = {r["id"]: dict(r) for r in runs or []}
        self.advance_script: list[str] = []
        self.calls: list[tuple] = []

    def jobs(self, params):
        return {"total": len(self.job_rows), "limit": 2000, "offset": 0,
                "jobs": list(self.job_rows.values())}

    def job(self, job_id):
        return self.job_rows[job_id]

    def runs(self, params):
        return {"total": len(self.run_rows), "limit": 500, "offset": 0,
                "runs": list(self.run_rows.values())}

    def create_run(self, job_id):
        run_id = max(self.run_rows, default=0) + 1
        run = {"id": run_id, "job_id": job_id, "status": "planned", "steps": []}
        self.run_rows[run_id] = run
        return run

    def run(self, run_id):
        return self.run_rows[run_id]

    def advance(self, run_id, decision=None):
        status = self.advance_script.pop(0) if self.advance_script else "completed"
        if decision == "approved":
            status = "running"
        run = {**self.run_rows[run_id], "status": status}
        self.run_rows[run_id] = run
        self.calls.append(("advance", run_id, decision, status))
        return run

    def patch_job(self, job_id, patch):
        self.job_rows[job_id].update(patch)
        return self.job_rows[job_id]


class TestQueue(unittest.TestCase):
    def test_three_day_window_is_inclusive_and_undated_is_skipped(self):
        client = FakeClient([_job(1, 0), _job(2, 2), _job(3, 3), _job(4, 4),
                             _job(5, None)])
        self.assertEqual([j["id"] for j in hunt.eligible_jobs(client)],
                         [1, 2, 3])

    def test_applied_jobs_are_skipped(self):
        client = FakeClient([_job(1), _job(2, applied=True)])
        self.assertEqual([j["id"] for j in hunt.eligible_jobs(client)], [1])

    def test_jobs_with_an_active_run_are_skipped(self):
        client = FakeClient([_job(1), _job(2)],
                            runs=[{"id": 10, "job_id": 2,
                                   "status": "waiting_for_user"}])
        self.assertEqual([j["id"] for j in hunt.eligible_jobs(client)], [1])

    def test_completed_runs_do_not_block(self):
        client = FakeClient([_job(1)],
                            runs=[{"id": 10, "job_id": 1,
                                   "status": "completed"}])
        self.assertEqual([j["id"] for j in hunt.eligible_jobs(client)], [1])

    def test_needs_you_jobs_are_skipped(self):
        client = FakeClient([_job(1), _job(2, notes=hunt.NEEDS_YOU_MARK + " email")])
        self.assertEqual([j["id"] for j in hunt.eligible_jobs(client)], [1])

    def test_best_match_first_and_limit(self):
        client = FakeClient([_job(1, match=10), _job(2, match=90),
                             _job(3, match=50)])
        found = hunt.eligible_jobs(client, limit=2)
        self.assertEqual([j["id"] for j in found], [2, 3])

    def test_min_match_keeps_weak_jobs_out(self):
        client = FakeClient([_job(1, match=4), _job(2, match=55)])
        self.assertEqual(
            [j["id"] for j in hunt.eligible_jobs(client, min_match=40)], [2])

    def test_restricted_remote_jobs_are_not_queued(self):
        client = FakeClient([_job(1, remote_scope="worldwide"),
                             _job(2, remote_scope="restricted"),
                             _job(3, remote_scope="unknown")])
        self.assertEqual([j["id"] for j in hunt.eligible_jobs(client)], [1, 3])

    def test_foreign_country_jobs_are_not_queued(self):
        client = FakeClient([
            _job(1, location="Lagos, Nigeria"),
            _job(2, location="San Francisco, United States"),
            _job(3, location="Berlin, Germany"),
            _job(4, location="Karachi, Pakistan"),
            _job(5, location="Remote"),
            _job(6, location="San Francisco, United States",
                 remote_scope="worldwide"),
        ])
        self.assertEqual(
            [j["id"] for j in hunt.eligible_jobs(client, home_country="nigeria")],
            [1, 5, 6])

    def test_no_home_country_keeps_the_old_behaviour(self):
        client = FakeClient([_job(1, location="San Francisco, United States")])
        self.assertEqual([j["id"] for j in hunt.eligible_jobs(client)], [1])


class _Artifacts(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.root = Path(self._tmp.name)
        self.base = self.root / "base_cv.yaml"
        self.base.write_text(yaml.safe_dump(BASE_CV), encoding="utf-8")
        self.artifacts = self.root / "applications"
        folder = self.artifacts / "run-1"
        folder.mkdir(parents=True)
        reqs = Requirements(skills=["Python"], keywords=["python", "fastapi"],
                            title="Backend Engineer")
        (folder / "requirements.json").write_text(
            json.dumps(reqs.to_dict()), encoding="utf-8")

    def tearDown(self):
        self._tmp.cleanup()


class TestStartAndDraft(_Artifacts):
    def test_start_creates_the_run_and_the_brief(self):
        client = FakeClient([_job(7)], runs=[])
        client.advance_script = ["running", "running"]
        result = hunt.start_application(client, 7, self.artifacts, self.base)
        self.assertEqual(result["run"]["id"], 1)
        self.assertEqual(client.run_rows[1]["job_id"], 7)
        self.assertTrue(Path(result["brief"]).is_file())
        self.assertIn("tailored_cv.yaml",
                      Path(result["brief"]).read_text(encoding="utf-8"))

    def test_start_stops_when_a_step_fails(self):
        client = FakeClient([_job(7)])
        client.advance_script = ["failed"]
        result = hunt.start_application(client, 7, self.artifacts, self.base)
        self.assertIsNone(result["brief"])

    def test_brief_without_requirements_is_an_error(self):
        with self.assertRaises(FileNotFoundError):
            hunt.generate_brief(self.artifacts / "run-99", self.base)

    def test_check_draft_when_missing(self):
        problems = hunt.check_draft(self.artifacts / "run-1", self.base)
        self.assertTrue(any("missing" in p for p in problems))

    def test_check_draft_valid(self):
        (self.artifacts / "run-1" / "tailored_cv.yaml").write_text(
            yaml.safe_dump({"summary": "Python engineer."}), encoding="utf-8")
        self.assertEqual(hunt.check_draft(self.artifacts / "run-1", self.base),
                         [])

    def test_check_draft_catches_an_invented_number(self):
        (self.artifacts / "run-1" / "tailored_cv.yaml").write_text(
            yaml.safe_dump({"summary": "Saved 999 hours with Python."}),
            encoding="utf-8")
        problems = hunt.check_draft(self.artifacts / "run-1", self.base)
        self.assertTrue(any("999" in p for p in problems), problems)


class TestAdvance(unittest.TestCase):
    def test_runs_until_waiting(self):
        client = FakeClient(runs=[{"id": 1, "job_id": 1, "status": "running"}])
        client.advance_script = ["running", "running", "waiting_for_user"]
        run = hunt.advance_until(client, 1)
        self.assertEqual(run["status"], "waiting_for_user")
        self.assertEqual(len([c for c in client.calls if c[0] == "advance"]), 3)

    def test_waiting_run_is_returned_without_a_decision(self):
        client = FakeClient(runs=[{"id": 1, "job_id": 1,
                                  "status": "waiting_for_user"}])
        run = hunt.advance_until(client, 1)
        self.assertEqual(run["status"], "waiting_for_user")
        self.assertEqual(client.calls, [])

    def test_decision_resumes_then_finishes(self):
        client = FakeClient(runs=[{"id": 1, "job_id": 1,
                                  "status": "waiting_for_user"}])
        client.advance_script = ["completed"]
        run = hunt.advance_until(client, 1, decision="approved")
        self.assertEqual(run["status"], "completed")
        self.assertEqual(client.calls[0], ("advance", 1, "approved", "running"))

    def test_max_steps_caps_the_loop(self):
        client = FakeClient(runs=[{"id": 1, "job_id": 1, "status": "running"}])
        client.advance_script = ["running"] * 10
        run = hunt.advance_until(client, 1, max_steps=3)
        self.assertEqual(run["status"], "running")
        self.assertEqual(len(client.calls), 3)


class TestFinishAndPark(unittest.TestCase):
    def test_finish_approves_and_records(self):
        client = FakeClient(runs=[{"id": 1, "job_id": 5,
                                  "status": "waiting_for_user"}])
        client.advance_script = ["completed"]
        run = hunt.finish_application(client, 1)
        self.assertEqual(run["status"], "completed")
        self.assertEqual(client.calls[0], ("advance", 1, "approved", "running"))

    def test_finish_approves_every_waiting_gate(self):
        class TwoGates(FakeClient):
            def advance(self, run_id, decision=None):
                status = self.script.pop(0)
                run = {**self.run_rows[run_id], "status": status}
                self.run_rows[run_id] = run
                self.calls.append(("advance", run_id, decision, status))
                return run

        client = TwoGates(runs=[{"id": 1, "job_id": 5,
                                 "status": "waiting_for_user"}])
        client.script = ["waiting_for_user", "running", "completed"]
        run = hunt.finish_application(client, 1)
        self.assertEqual(run["status"], "completed")
        approvals = [c for c in client.calls if c[2] == "approved"]
        self.assertEqual(len(approvals), 2, client.calls)

    def test_park_job_appends_and_keeps_notes(self):
        client = FakeClient([_job(3, notes="Recruiter: Ada")])
        job = hunt.park_job(client, 3, "email application")
        self.assertIn("Recruiter: Ada", job["notes"])
        self.assertIn(hunt.NEEDS_YOU_MARK, job["notes"])
        self.assertIn("email application", job["notes"])

    def test_park_job_is_idempotent(self):
        client = FakeClient([_job(3, notes=hunt.NEEDS_YOU_MARK + " already")])
        before = client.job_rows[3]["notes"]
        job = hunt.park_job(client, 3, "again")
        self.assertEqual(job["notes"], before)


class TestCompose(unittest.TestCase):
    def test_compose_opens_the_runs_email(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "run-1"
            folder.mkdir(parents=True)
            eml = folder / "email.eml"
            eml.write_text("To: a@b.co\nSubject: s\n\nbody\n",
                           encoding="utf-8")
            client = FakeClient(runs=[{"id": 1, "job_id": 1,
                                       "status": "waiting_for_user"}])
            seen = []
            result = hunt.compose_email(
                client, 1, tmp, opener=lambda p: seen.append(p) or "opened")
        self.assertEqual(seen, [eml])
        self.assertEqual(result["eml"], str(eml))
        self.assertEqual(result["how"], "opened")

    def test_compose_prefers_the_run_data_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            eml = Path(tmp) / "custom.eml"
            eml.write_text("x", encoding="utf-8")
            client = FakeClient(runs=[{"id": 1, "job_id": 1,
                                       "status": "waiting_for_user",
                                       "data": {"email_eml": str(eml)}}])
            seen = []
            hunt.compose_email(client, 1, Path(tmp) / "applications",
                               opener=lambda p: seen.append(p) or "ok")
        self.assertEqual(seen, [eml])

    def test_compose_without_a_draft_is_an_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            client = FakeClient(runs=[{"id": 1, "job_id": 1,
                                       "status": "running"}])
            with self.assertRaises(FileNotFoundError):
                hunt.compose_email(client, 1, tmp, opener=lambda p: "x")


if __name__ == "__main__":
    unittest.main()
