"""Fetch progress: ingest reports each step to a callback, the API keeps it
on the task and GET /api/health returns it for the web app's progress bar.

Network-free: every source is patched or switched off.
"""
import gc
import os
import tempfile
import textwrap
import unittest
from unittest import mock

from fastapi.testclient import TestClient

import api
import ingest

EXTRA_SOURCES = ["remoteok", "remotive", "himalayas", "jobicy", "weworkremotely",
                 "nordictechjobs", "englishjobs", "arbeitnow", "workingnomads",
                 "pythonorg", "hackernews", "jobberman", "myjobmag",
                 "hotnigerianjobs"]


class TestIngestProgress(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.cfg = os.path.join(self._tmp.name, "config.yaml")
        self.db = os.path.join(self._tmp.name, "jobs.db")
        enabled = {"remoteok", "himalayas"}
        sources = "\n".join(f"  {n}: {'true' if n in enabled else 'false'}"
                            for n in EXTRA_SOURCES)
        with open(self.cfg, "w", encoding="utf-8") as f:
            f.write(textwrap.dedent("""\
                search_terms: []
                locations: []
                role_categories:
                  - id: backend
                    keywords: [backend]
                greenhouse_companies: [acme, deadco]
                extra_sources:
                """) + sources + "\n")

    def tearDown(self):
        gc.collect()
        self._tmp.cleanup()

    def test_reports_every_step_in_order(self):
        steps = []
        with mock.patch("job_ingest.slugcheck.check_ats_slugs",
                        return_value=(["acme"], [], [], ["greenhouse:deadco"])), \
                mock.patch.object(ingest, "fetch_greenhouse_jobs", return_value=[]), \
                mock.patch.object(ingest, "fetch_remoteok_jobs", return_value=[]), \
                mock.patch.object(ingest, "fetch_himalayas_jobs",
                                  side_effect=RuntimeError("down")):
            rc = ingest.main(["--config", self.cfg, "--db", self.db],
                             progress=lambda d, t, s: steps.append((d, t, s)))
        self.assertEqual(rc, 0)
        # 1 slug check + 2 company boards + 2 extra sources + save = 6.
        # The dead slug's step is counted done right after the check, and
        # a failing source still finishes its step.
        self.assertEqual(steps, [
            (0, 6, "ats-check"),
            (2, 6, "greenhouse:acme"),
            (3, 6, "remoteok"),
            (4, 6, "himalayas"),
            (5, 6, "save"),
        ])

    def test_a_broken_callback_never_stops_the_run(self):
        def boom(*_):
            raise ValueError("ui went away")
        with mock.patch("job_ingest.slugcheck.check_ats_slugs",
                        return_value=([], [], [], [])), \
                mock.patch.object(ingest, "fetch_remoteok_jobs", return_value=[]), \
                mock.patch.object(ingest, "fetch_himalayas_jobs", return_value=[]):
            rc = ingest.main(["--config", self.cfg, "--db", self.db], progress=boom)
        self.assertEqual(rc, 0)


class TestHealthProgress(unittest.TestCase):
    def setUp(self):
        self._saved = {k: dict(v) for k, v in api.tasks.items()}
        self.client = TestClient(api.app)

    def tearDown(self):
        api.tasks.clear()
        api.tasks.update(self._saved)

    def test_running_task_progress_is_in_health(self):
        api.tasks["ingest"] = {"state": "running", "started": 1.0}
        api._set_progress("ingest", 3, 10, "greenhouse:stripe")
        r = self.client.get("/api/health")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["tasks"]["ingest"]["progress"],
                         {"done": 3, "total": 10, "step": "greenhouse:stripe"})

    def test_progress_ignored_once_the_task_has_finished(self):
        api.tasks["ingest"] = {"state": "done", "finished": 2.0}
        api._set_progress("ingest", 9, 10, "save")
        self.assertNotIn("progress", api.tasks["ingest"])

    def test_rescore_reports_progress(self):
        api.tasks["rescore"] = {"state": "running", "started": 1.0}

        def fake_rescore(*_args, progress=None, **_kwargs):
            progress(2, 4, "score")
            return {"scored": 4}

        with mock.patch("job_match.scoring.rescore_all",
                        side_effect=fake_rescore) as rescore, \
                mock.patch.object(api, "_set_progress") as progress:
            api._run_rescore(False)
        rescore.assert_called_once()
        progress.assert_called_with("rescore", 2, 4, "score")


if __name__ == "__main__":
    unittest.main()
