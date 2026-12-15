"""Regressions for source cleaning, seen-URL refresh and secret redaction.

Network-free: HTML is inline, the database is a temp file and the Telegram
helper only formats a string.
"""
import os
import sqlite3
import tempfile
import unittest

from job_ingest import crawler
from job_ingest.crawler import (clean_html, existing_urls, extract_fallback,
                                reset_run_counters)
from job_ingest.db import init_db, save_jobs
from job_ingest.models import Job
from job_ingest.sources import ashby, jobicy, lever, remoteok, remotive
from job_ingest.sources.greenhouse import _job_from_payload
from job_ingest.telegram_alert import _redact


class TestCleanHtml(unittest.TestCase):
    def test_paragraphs_and_lists_keep_their_structure(self):
        out = clean_html(
            "<p>Requirements:</p><ul><li>Python</li><li>C++</li></ul>"
            "<p>Nice to have: Docker</p>")
        self.assertIn("Requirements:", out)
        self.assertIn("\n- Python", out)
        self.assertIn("\n- C++", out)
        self.assertIn("Nice to have: Docker", out)

    def test_entities_are_unescaped(self):
        self.assertEqual(clean_html("C# &amp; .NET"), "C# & .NET")

    def test_fallback_preserves_paragraph_breaks(self):
        out = extract_fallback(
            "<html><body><h1>Backend Engineer</h1>"
            "<article><p>First requirement.</p><p>Second one.</p></article>"
            "</body></html>")
        self.assertEqual(out["title"], "Backend Engineer")
        self.assertIn("First requirement.", out["description"])
        self.assertIn("\n", out["description"])


class TestGreenhouse(unittest.TestCase):
    def test_content_is_unescaped_and_keeps_blocks(self):
        job = _job_from_payload("acme", {
            "absolute_url": "https://boards.greenhouse.io/acme/jobs/1",
            "title": "Backend Engineer",
            "content": "<p>Use C# &amp; .NET</p><ul><li>Python</li></ul>",
            "location": {"name": "Remote"},
        })
        self.assertIsNotNone(job)
        self.assertIn("C# & .NET", job.description)
        self.assertNotIn("&amp;", job.description)
        self.assertIn("\n- Python", job.description)


class TestSourceParsers(unittest.TestCase):
    def test_remotive_payload(self):
        job = remotive._job_from_payload({
            "url": "https://remotive.com/jobs/1",
            "title": "Backend Engineer",
            "company_name": "Acme",
            "description": "<p>Python &amp; SQL</p><ul><li>Docker</li></ul>",
            "candidate_required_location": "Worldwide",
            "publication_date": "2026-12-01T10:00:00Z",
        })
        self.assertEqual(job.title, "Backend Engineer")
        self.assertEqual(job.company, "Acme")
        self.assertTrue(job.is_remote)
        self.assertIn("Python & SQL", job.description)
        self.assertEqual(remotive._job_from_payload({}), None)

    def test_remoteok_payload_skips_metadata(self):
        self.assertIsNone(remoteok._job_from_payload({"legal": "..."}))
        job = remoteok._job_from_payload({
            "position": "Data Engineer", "company": "Acme",
            "url": "https://remoteok.com/1", "description": "<p>Python</p>",
            "location": "Remote", "salary_min": 90000,
        })
        self.assertEqual(job.title, "Data Engineer")
        self.assertEqual(job.salary_min, 90000)
        self.assertNotIn("<p>", job.description)

    def test_jobicy_payload(self):
        job = jobicy._job_from_payload({
            "url": "https://jobicy.com/1", "jobTitle": "Platform Engineer",
            "companyName": "Acme", "jobDescription": "<p>C# &amp; .NET</p>",
            "jobGeo": "Europe", "pubDate": "2026-12-01 10:00:00",
        })
        self.assertEqual(job.title, "Platform Engineer")
        self.assertEqual(job.location, "Europe")
        self.assertIn("C# & .NET", job.description)

    def test_lever_payload_infers_remote(self):
        job = lever._job_from_payload("acme", {
            "text": "Backend Engineer", "hostedUrl": "https://jobs.lever.co/acme/1",
            "categories": {"location": "Remote"},
            "description": "<p>Python</p>",
        })
        self.assertEqual(job.source, "lever:acme")
        self.assertTrue(job.is_remote)
        self.assertEqual(job.company, "acme")
        self.assertIsNone(lever._job_from_payload("acme", {}))

    def test_ashby_payload(self):
        job = ashby._job_from_payload("acme", {
            "title": "Backend Engineer", "jobUrl": "https://jobs.ashbyhq.com/acme/1",
            "descriptionHtml": "<p>Python &amp; Docker</p>",
            "location": "Remote", "isRemote": True,
        })
        self.assertEqual(job.source, "ashby:acme")
        self.assertTrue(job.is_remote)
        self.assertIn("Python & Docker", job.description)
        self.assertIsNone(ashby._job_from_payload("acme", {"jobUrl": ""}))


class TestSeenUrls(unittest.TestCase):
    def test_existing_url_is_marked_seen_again(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            db = os.path.join(tmp, "jobs.db")
            init_db(db)
            url = "https://example.com/job/1"
            save_jobs([Job(title="Backend Engineer", company="Acme",
                           description="Python", location="Remote", url=url,
                           source="jobberman")], db)
            with sqlite3.connect(db) as conn:
                conn.execute("UPDATE jobs SET last_seen_at = '2000-01-01'")
            self.assertEqual(existing_urls(db, [url]), {url})
            with sqlite3.connect(db) as conn:
                seen = conn.execute(
                    "SELECT last_seen_at FROM jobs").fetchone()[0]
            self.assertNotEqual(seen, "2000-01-01")


class TestRunCounter(unittest.TestCase):
    def test_reset_starts_a_fresh_detail_budget(self):
        crawler._RUN_DETAIL_FETCHES = 999
        reset_run_counters()
        self.assertEqual(crawler._RUN_DETAIL_FETCHES, 0)


class TestTelegramRedaction(unittest.TestCase):
    def test_bot_token_is_removed_from_error_text(self):
        token = "123456:secret-token"
        text = (f"HTTPError for url: https://api.telegram.org/bot{token}"
                "/sendMessage")
        self.assertNotIn(token, _redact(text, token))
        self.assertIn("<redacted>", _redact(text, token))


if __name__ == "__main__":
    unittest.main()
