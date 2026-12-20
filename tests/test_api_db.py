"""API + DB contract: stable ids, legacy-schema migration, date filters,
multi-value filters and the dashboard funnel.

Network-free: each test gets its own temp SQLite file and the API is driven
in-process through FastAPI's TestClient.
"""
import gc
import os
import sqlite3
import tempfile
import time
import unittest
from unittest import mock

from fastapi.testclient import TestClient

import api
from job_ingest.db import init_db, save_jobs
from job_ingest.models import Job
from job_ingest.tracking import purge_stale_jobs

LEGACY_SCHEMA = """
CREATE TABLE jobs (
    url TEXT PRIMARY KEY, title TEXT, company TEXT, description TEXT,
    location TEXT, posted_date TEXT, source TEXT, is_remote INTEGER,
    salary_min REAL, salary_max REAL, dedup_hash TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    applied INTEGER DEFAULT 0, applied_date TIMESTAMP,
    interview_status TEXT, notes TEXT, match_percentage REAL
);
"""


def _job(n: int, **kw) -> Job:
    base = dict(title=f"Backend Engineer {n}", company="Acme",
                description="Python", location="Remote",
                url=f"https://example.com/{n}", source="greenhouse:acme",
                posted_date="2026-11-0%dT10:00:00+00:00" % n)
    base.update(kw)
    return Job(**base)


class _DBCase(unittest.TestCase):
    def setUp(self):
        # ignore_cleanup_errors: on Windows a not-yet-collected sqlite3
        # connection can keep the file locked at teardown.
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.db = os.path.join(self._tmp.name, "jobs.db")
        self._orig_db_path = api.db_path
        api.db_path = lambda: self.db
        api._API_COLS_ENSURED = False
        self.client = TestClient(api.app)

    def tearDown(self):
        api.db_path = self._orig_db_path
        api._API_COLS_ENSURED = False
        gc.collect()
        self._tmp.cleanup()


class TestStableIds(_DBCase):
    def test_legacy_table_migrates_keeping_ids(self):
        with sqlite3.connect(self.db) as c:
            c.executescript(LEGACY_SCHEMA)
            for n in (1, 2, 3):
                c.execute("INSERT INTO jobs (url, title, posted_date) "
                          "VALUES (?, ?, ?)",
                          (f"u{n}", f"t{n}", "Mon, 02 Nov 2026 10:00:00 GMT"))
            c.execute("DELETE FROM jobs WHERE url = 'u2'")
        init_db(self.db)
        with sqlite3.connect(self.db) as c:
            rows = c.execute("SELECT id, url, posted_date FROM jobs "
                             "ORDER BY id").fetchall()
        self.assertEqual([(r[0], r[1]) for r in rows], [(1, "u1"), (3, "u3")])
        # RFC-822 legacy date normalized to ISO so date() can read it.
        self.assertTrue(rows[0][2].startswith("2026-11-02T10:00:00"))

    def test_deleted_top_id_is_never_reused(self):
        save_jobs([_job(1), _job(2)], self.db)
        with sqlite3.connect(self.db) as c:
            c.execute("DELETE FROM jobs WHERE id = 2")
        save_jobs([_job(3)], self.db)
        with sqlite3.connect(self.db) as c:
            ids = [r[0] for r in c.execute("SELECT id FROM jobs ORDER BY id")]
        self.assertEqual(ids, [1, 3])

    def test_purge_keeps_applied(self):
        save_jobs([_job(1), _job(2)], self.db)
        with sqlite3.connect(self.db) as c:
            c.execute("UPDATE jobs SET created_at = '2000-01-01', "
                      "last_seen_at = '2000-01-01', applied = (id = 1)")
        self.assertEqual(purge_stale_jobs(self.db, 3), 1)


class TestPurge(_DBCase):
    def _age_all(self):
        with sqlite3.connect(self.db) as c:
            c.execute("UPDATE jobs SET created_at = '2000-01-01', "
                      "last_seen_at = '2000-01-01'")

    def test_still_listed_job_survives_however_old(self):
        save_jobs([_job(1), _job(2)], self.db)
        self._age_all()
        save_jobs([_job(1)], self.db)  # the next fetch sees job 1 again
        self.assertEqual(purge_stale_jobs(self.db, 3), 1)
        with sqlite3.connect(self.db) as c:
            ids = [r[0] for r in c.execute("SELECT id FROM jobs")]
        self.assertEqual(ids, [1])

    def test_jobs_you_track_are_never_purged(self):
        save_jobs([_job(1), _job(2), _job(3)], self.db)
        self._age_all()
        with sqlite3.connect(self.db) as c:
            c.execute("UPDATE jobs SET interview_status = 'pending' WHERE id = 1")
            c.execute("UPDATE jobs SET notes = 'call back Monday' WHERE id = 2")
        self.assertEqual(purge_stale_jobs(self.db, 3), 1)

    def test_rows_from_before_last_seen_fall_back_to_created_at(self):
        save_jobs([_job(1)], self.db)
        with sqlite3.connect(self.db) as c:
            c.execute("UPDATE jobs SET last_seen_at = NULL")
        self.assertEqual(purge_stale_jobs(self.db, 3), 0)
        with sqlite3.connect(self.db) as c:
            c.execute("UPDATE jobs SET created_at = '2000-01-01'")
        self.assertEqual(purge_stale_jobs(self.db, 3), 1)

    def test_hidden_jobs_are_never_purged(self):
        save_jobs([_job(1), _job(2)], self.db)
        self._age_all()
        with sqlite3.connect(self.db) as c:
            c.execute("UPDATE jobs SET not_interested = 1 WHERE id = 1")
        self.assertEqual(purge_stale_jobs(self.db, 3), 1)
        with sqlite3.connect(self.db) as c:
            ids = [r[0] for r in c.execute("SELECT id FROM jobs")]
        self.assertEqual(ids, [1])

    def test_old_postings_can_be_purged_too(self):
        save_jobs([_job(1), _job(2, posted_date=None)], self.db)
        save_jobs([_job(1)], self.db)  # still listed: last_seen refreshed
        self.assertEqual(purge_stale_jobs(self.db, 3), 0)
        self.assertEqual(
            purge_stale_jobs(self.db, 3, max_posted_age_days=3), 1)
        with sqlite3.connect(self.db) as c:
            ids = [r[0] for r in c.execute("SELECT id FROM jobs")]
        # The undated posting cannot be judged, so it stays.
        self.assertEqual(ids, [2])

    def test_jobs_with_an_active_application_run_survive(self):
        from job_agent.store import create_run, ensure_agent_tables

        save_jobs([_job(1), _job(2)], self.db)
        ensure_agent_tables(self.db)
        create_run(self.db, 1, "ats", ["fetch_jd"])
        self._age_all()
        self.assertEqual(purge_stale_jobs(self.db, 3), 1)
        with sqlite3.connect(self.db) as c:
            ids = [r[0] for r in c.execute("SELECT id FROM jobs")]
        self.assertEqual(ids, [1])


class TestDedupHash(_DBCase):
    def test_same_role_with_a_different_url_is_not_inserted_twice(self):
        save_jobs([_job(1, url="https://a.example/1", title="Backend Engineer",
                        company="Acme", location="Remote")], self.db)
        save_jobs([_job(2, url="https://b.example/2", title="Backend Engineer",
                        company="Acme", location="Remote")], self.db)
        with sqlite3.connect(self.db) as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM jobs").fetchone()[0], 1)


class TestOriginGuard(_DBCase):
    def test_cross_origin_write_is_refused(self):
        r = self.client.post("/api/ingest",
                             headers={"Origin": "https://evil.example"})
        self.assertEqual(r.status_code, 403, r.text)

    def test_cross_origin_read_is_allowed(self):
        r = self.client.get("/api/jobs",
                            headers={"Origin": "https://evil.example"})
        self.assertEqual(r.status_code, 200, r.text)


class TestStartupScoring(_DBCase):
    def setUp(self):
        super().setUp()
        self._saved_tasks = {k: dict(v) for k, v in api.tasks.items()}

    def tearDown(self):
        api.tasks.clear()
        api.tasks.update(self._saved_tasks)
        super().tearDown()

    def test_startup_runs_the_leftover_check(self):
        with mock.patch.object(api, "_score_leftovers") as check:
            with TestClient(api.app):
                deadline = time.time() + 2
                while not check.called and time.time() < deadline:
                    time.sleep(0.01)
        check.assert_called_once()

    def test_unscored_jobs_are_scored_on_startup(self):
        save_jobs([_job(1)], self.db)
        with mock.patch("job_profile.is_onboarded", return_value=True), \
                mock.patch.object(api, "_run_rescore") as rescore:
            api._score_leftovers()
        rescore.assert_called_once_with(True)

    def test_nothing_to_do_when_all_scored(self):
        save_jobs([_job(1)], self.db)
        with sqlite3.connect(self.db) as c:
            c.execute("UPDATE jobs SET match_percentage = 50")
        with mock.patch("job_profile.is_onboarded", return_value=True), \
                mock.patch.object(api, "_run_rescore") as rescore:
            api._score_leftovers()
        rescore.assert_not_called()


class TestJobsEndpoint(_DBCase):
    def setUp(self):
        super().setUp()
        save_jobs([_job(1), _job(2, source="lever:b"),
                   _job(3, source="ashby:c", posted_date="not a date")],
                  self.db)

    def test_unparseable_date_stored_as_null(self):
        r = self.client.get("/api/jobs/3").json()
        self.assertIsNone(r["posted_date"])

    def test_date_range(self):
        r = self.client.get("/api/jobs", params={"date_from": "2026-11-02",
                                             "date_to": "2026-11-02"}).json()
        self.assertEqual([j["id"] for j in r["jobs"]], [2])

    def test_bad_date_is_422(self):
        self.assertEqual(self.client.get(
            "/api/jobs", params={"date_from": "yesterday"}).status_code, 422)

    def test_multi_source(self):
        r = self.client.get("/api/jobs?source=lever:b&source=ashby:c").json()
        self.assertEqual(sorted(j["id"] for j in r["jobs"]), [2, 3])
        self.assertEqual(r["total"], 2)

    def test_patch_and_404(self):
        r = self.client.patch("/api/jobs/1", json={"applied": True,
                                               "interview_status": "offer"})
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.json()["applied"])
        self.assertIsNotNone(r.json()["applied_date"])
        self.assertEqual(self.client.patch(
            "/api/jobs/1", json={"interview_status": "bogus"}).status_code, 422)
        self.assertEqual(self.client.get("/api/jobs/999").status_code, 404)

    def test_not_interested_hides_the_job_until_asked_for(self):
        r = self.client.patch("/api/jobs/2", json={"not_interested": True})
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.json()["not_interested"])
        visible = self.client.get("/api/jobs").json()
        self.assertNotIn(2, [j["id"] for j in visible["jobs"]])
        hidden = self.client.get(
            "/api/jobs", params={"include_hidden": True}).json()
        self.assertIn(2, [j["id"] for j in hidden["jobs"]])
        self.client.patch("/api/jobs/2", json={"not_interested": False})
        shown = self.client.get("/api/jobs").json()
        self.assertIn(2, [j["id"] for j in shown["jobs"]])

    def test_cors_localhost_only(self):
        ok = self.client.get("/api/health",
                             headers={"Origin": "http://localhost:5173"})
        self.assertEqual(ok.headers.get("access-control-allow-origin"),
                         "http://localhost:5173")
        bad = self.client.get("/api/health",
                              headers={"Origin": "https://evil.example"})
        self.assertIsNone(bad.headers.get("access-control-allow-origin"))


class TestStatsFunnel(_DBCase):
    def test_rejected_is_response_not_interview(self):
        save_jobs([_job(n) for n in range(1, 6)], self.db)
        statuses = {1: "rejected", 2: "interview_scheduled", 3: "offer",
                    4: "no_response"}
        for i, st in statuses.items():
            self.client.patch(f"/api/jobs/{i}", json={"applied": True,
                                                  "interview_status": st})
        s = self.client.get("/api/stats/summary").json()
        self.assertEqual(s["funnel"]["applied_count"], 4)
        self.assertEqual(s["funnel"]["interview_count"], 2)  # scheduled+offer
        self.assertEqual(s["funnel"]["offer_count"], 1)
        self.assertEqual(s["response_rate"], 75.0)   # 3 of 4 heard back
        self.assertEqual(s["interview_rate"], 50.0)  # 2 of 4 interviewed


if __name__ == "__main__":
    unittest.main()


class TestSearchSortAndRouting(_DBCase):
    def setUp(self):
        super().setUp()
        save_jobs([_job(1, title="Backend Engineer", description="Django"),
                   _job(2, title="ML Engineer", description="PyTorch and RAG"),
                   _job(3, title="Data Scientist", company="RAG Labs",
                        posted_date="2026-11-09T10:00:00+00:00")], self.db)

    def test_q_matches_every_word_anywhere(self):
        r = self.client.get("/api/jobs", params={"q": "rag"}).json()
        self.assertEqual(sorted(j["id"] for j in r["jobs"]), [2, 3])
        r = self.client.get("/api/jobs", params={"q": "rag pytorch"}).json()
        self.assertEqual([j["id"] for j in r["jobs"]], [2])

    def test_posted_sort_uses_time_of_day_and_puts_undated_last(self):
        save_jobs([_job(4, posted_date="2026-11-09T18:00:00+00:00"),
                   _job(5, posted_date=None)], self.db)
        posted = self.client.get("/api/jobs", params={"sort": "posted"}).json()
        # 4 and 3 share a day: the later time wins. 5 has no posting date.
        self.assertEqual([j["id"] for j in posted["jobs"]], [4, 3, 2, 1, 5])

    def test_sort_posted_and_added(self):
        posted = self.client.get("/api/jobs", params={"sort": "posted"}).json()
        self.assertEqual([j["id"] for j in posted["jobs"]], [3, 2, 1])
        added = self.client.get("/api/jobs", params={"sort": "added"}).json()
        self.assertEqual([j["id"] for j in added["jobs"]], [3, 2, 1])
        self.assertEqual(self.client.get(
            "/api/jobs", params={"sort": "bogus"}).status_code, 422)

    def test_api_lives_under_api_prefix(self):
        self.assertEqual(self.client.get("/api/health").status_code, 200)
        schema = self.client.get("/openapi.json").json()
        self.assertIn("/api/jobs", schema["paths"])
        self.assertNotIn("/jobs", schema["paths"])


class TestSettingsEndpoint(unittest.TestCase):
    def test_token_is_masked_and_updates_reach_the_files(self):
        from pathlib import Path
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory() as tmp:
            env_file = Path(tmp) / ".env"
            local = Path(tmp) / "config.local.yaml"
            env_file.write_text("TELEGRAM_BOT_TOKEN=123:secretABCD\n",
                                encoding="utf-8")
            cfg = SimpleNamespace(retention_days=3)
            with mock.patch.object(api, "env_path",
                                   return_value=env_file), \
                    mock.patch.object(api, "local_config_path",
                                      return_value=local), \
                    mock.patch("job_ingest.config.load_config",
                               return_value=cfg):
                client = TestClient(api.app)
                r = client.get("/api/settings")
                self.assertEqual(r.status_code, 200)
                self.assertTrue(r.json()["telegram"]["bot_token_set"])
                self.assertEqual(r.json()["telegram"]["bot_token_hint"],
                                 "…ABCD")
                self.assertNotIn("secretABCD", r.text)
                put = client.put("/api/settings", json={
                    "telegram_chat_id": "42", "retention_days": 5})
                self.assertEqual(put.status_code, 200)
                self.assertEqual(client.put(
                    "/api/settings",
                    json={"retention_days": -1}).status_code, 422)
            self.assertIn("TELEGRAM_CHAT_ID=42",
                          env_file.read_text(encoding="utf-8"))
            self.assertIn("retention_days: 5",
                          local.read_text(encoding="utf-8"))


class TestAddJobFromLink(_DBCase):
    def test_link_is_stored_once_and_returned(self):
        body = {"url": "https://example.com/jobs/42", "title": "Data Analyst",
                "company": "Acme", "description": "Excel and SQL"}
        first = self.client.post("/api/jobs", json=body)
        second = self.client.post("/api/jobs", json=body)
        self.assertEqual(first.status_code, 200)
        self.assertEqual(first.json()["id"], second.json()["id"])
        self.assertEqual(first.json()["source"], "manual")
        self.assertEqual(self.client.get("/api/jobs").json()["total"], 1)
        self.assertEqual(
            self.client.post("/api/jobs", json={"url": " "}).status_code, 422)
