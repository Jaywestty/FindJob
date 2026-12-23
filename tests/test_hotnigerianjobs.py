"""HotNigerianJobs discovery and parsing rules. Network-free.

The source reads a generalist sitemap, so the slug prefilter, the URL
pattern and the fail-closed default are load-bearing: a mistake fetches
hundreds of unrelated pages. The mocked crawler also checks the short
JSON-LD descriptions on government postings are replaced by the page body.
"""
import unittest
from datetime import datetime, timezone
from unittest.mock import patch

from job_ingest.sources.hotnigerianjobs import (DEFAULT_SITEMAP, JOB_URL_RE,
                                                MAX_FRESH_SITEMAPS,
                                                _fresh_sitemaps, _slug_kept,
                                                fetch_hotnigerianjobs_jobs)

JOB_URL = ("https://www.hotnigerianjobs.com/hotjobs/1011217/"
           "graduate-civil-engineer-at-zamfara-state-rural-acc.html")

SHORT_DESCRIPTION = "HND / B.Sc Degree."

PAGE = f"""<!doctype html><html><body>
<div class="jobdetails_left_col">
  <div class="mycase">
    <h1>Graduate Civil Engineer</h1>
    <p>Zamfara State Government invites applications for the position
    below: Graduate Civil Engineer.</p>
    <p>Qualification: HND / B.Sc Degree. Candidates should be able to
    design and supervise road and drainage works, prepare BOQs, use
    AutoCAD and Civil 3D, and report progress to the project manager.
    Method of Application: interested candidates should apply online.</p>
  </div>
</div>
<script type="application/ld+json">
{{"@context": "https://schema.org", "@type": "JobPosting",
 "title": "Graduate Civil Engineer",
 "datePosted": "2026-12-23T13:51:00+01:00",
 "hiringOrganization": {{"@type": "Organization",
                        "name": "Zamfara State Government"}},
 "jobLocation": {{"@type": "Place",
                  "address": {{"addressLocality": "Zamfara",
                               "addressCountry": "NG"}}}},
 "description": "{SHORT_DESCRIPTION}"}}
</script>
</body></html>"""


class FakeCrawler:
    def __init__(self, *args, **kwargs):
        self.fetched = []
        self.detail_fetches = 0

    def fetch(self, url):
        self.fetched.append(url)
        return f"""<?xml version="1.0" encoding="UTF-8"?>
<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
  <sitemap>
    <loc>https://www.hotnigerianjobs.com/sitemap-52-2026.xml</loc>
    <lastmod>{datetime.now(timezone.utc).date().isoformat()}</lastmod>
  </sitemap>
  <sitemap>
    <loc>https://www.hotnigerianjobs.com/sitemap-01-2020.xml</loc>
    <lastmod>2020-01-04</lastmod>
  </sitemap>
</sitemapindex>"""

    def read_sitemap(self, url, url_pattern=None, days=None):
        return [
            (JOB_URL, "2026-12-23"),
            ("https://www.hotnigerianjobs.com/hotjobs/1011268/"
             "civil-water-engineer-at-zamfara-state-government.html",
             "2026-12-22"),
            ("https://www.hotnigerianjobs.com/hotjobs/999999/"
             "accountant-at-acme.html", "2026-12-22"),
            ("https://www.hotnigerianjobs.com/hotjobs/1011270/"
             "civil-engineer.html?ref=home", "2026-12-22"),
            ("https://www.hotnigerianjobs.com/", "2026-12-22"),
        ]

    def fetch_detail(self, url):
        self.detail_fetches += 1
        return PAGE


class TestDiscoveryRules(unittest.TestCase):
    def test_job_url_pattern(self):
        self.assertIsNotNone(JOB_URL_RE.match(JOB_URL))
        self.assertIsNone(JOB_URL_RE.match(
            "https://www.hotnigerianjobs.com/hotjobs/1011217/"))
        self.assertIsNone(JOB_URL_RE.match(
            "https://www.hotnigerianjobs.com/hotjobs/abc/slug.html"))
        self.assertIsNone(JOB_URL_RE.match(
            "https://www.hotnigerianjobs.com/hotjobs/1011217/slug.html?x=1"))

    def test_slug_keywords_match_whole_tokens(self):
        self.assertTrue(_slug_kept(JOB_URL, ["civil"]))
        self.assertTrue(_slug_kept(JOB_URL, ["engineer"]))
        self.assertTrue(_slug_kept(JOB_URL, ["STRUCTURAL", "civil"]))
        self.assertFalse(_slug_kept(JOB_URL, ["accountant", "nurse"]))
        # "site" must not match "opposite", "road" not "broad".
        self.assertFalse(_slug_kept(
            "https://www.hotnigerianjobs.com/hotjobs/1/opposite-broad.html",
            ["site", "road"]))

    def test_no_keywords_fetches_nothing(self):
        with patch("job_ingest.sources.hotnigerianjobs.Crawler",
                   side_effect=AssertionError("must not fetch")):
            self.assertEqual(fetch_hotnigerianjobs_jobs(slug_keywords=[]), [])

    def test_fresh_sitemaps_newest_first_and_capped(self):
        crawler = FakeCrawler()
        self.assertEqual(_fresh_sitemaps(crawler, DEFAULT_SITEMAP, 30),
                         ["https://www.hotnigerianjobs.com/sitemap-52-2026.xml"])
        # No freshness window: both entries, oldest last.
        self.assertEqual(_fresh_sitemaps(crawler, DEFAULT_SITEMAP, None),
                         ["https://www.hotnigerianjobs.com/sitemap-52-2026.xml",
                          "https://www.hotnigerianjobs.com/sitemap-01-2020.xml"])
        self.assertGreater(MAX_FRESH_SITEMAPS, 0)


class TestFetch(unittest.TestCase):
    def _fetch(self):
        with patch("job_ingest.sources.hotnigerianjobs.Crawler", FakeCrawler), \
             patch("job_ingest.sources.hotnigerianjobs.existing_urls",
                   return_value=set()):
            return fetch_hotnigerianjobs_jobs(
                db_path="unused.db",
                slug_keywords=["civil", "water"],
                days=30, max_jobs=5, max_detail_fetches=5)

    def test_only_matching_job_urls_are_fetched(self):
        jobs = self._fetch()
        self.assertEqual([j.url for j in jobs],
                         [JOB_URL,
                          "https://www.hotnigerianjobs.com/hotjobs/1011268/"
                          "civil-water-engineer-at-zamfara-state-"
                          "government.html"])
        for job in jobs:
            self.assertEqual(job.source, "hotnigerianjobs")
            self.assertEqual(job.region, "nigeria")
            self.assertEqual(job.title, "Graduate Civil Engineer")
            self.assertEqual(job.company, "Zamfara State Government")
            self.assertIn("Zamfara", job.location)

    def test_short_json_ld_description_uses_page_body(self):
        job = self._fetch()[0]
        self.assertGreater(len(job.description), len(SHORT_DESCRIPTION) * 2)
        self.assertIn("drainage", job.description)
        self.assertNotIn("<", job.description)

    def test_existing_urls_are_skipped_before_detail_fetch(self):
        with patch("job_ingest.sources.hotnigerianjobs.Crawler", FakeCrawler), \
             patch("job_ingest.sources.hotnigerianjobs.existing_urls",
                   return_value={JOB_URL}):
            jobs = fetch_hotnigerianjobs_jobs(
                db_path="unused.db", slug_keywords=["civil"],
                days=30, max_jobs=5, max_detail_fetches=5)
        self.assertNotIn(JOB_URL, [j.url for j in jobs])


if __name__ == "__main__":
    unittest.main()
