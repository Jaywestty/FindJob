"""CV onboarding: analysis, proposal -> files, config merge, API flow.

Network-free; the CV is a made-up sample, written to a temp dir as .txt and
.docx to exercise the readers.
"""
import gc
import os
import re
import tempfile
import unittest
from datetime import date

import yaml
from fastapi.testclient import TestClient

import api
from job_ingest.config import (Config, RoleCategory, SeniorityFilter,
                               load_config)
from job_ingest.filters import job_passes_filters
from job_ingest.language import blocked_patterns
from job_ingest.models import Job
from job_ingest.remote_scope import classify_remote_scope
from job_match.profile import load_profile
from job_profile import (analyze_cv, build_files, load_proposal, propose,
                         read_cv, save_proposal, validate_proposal)
from job_profile.analyze import estimate_years
from job_profile.generate import seniority_for_years

SAMPLE_CV = """Ada Example
Lagos, Nigeria | ada@example.com | +234 801 234 5678 | github.com/ada

Summary
Backend engineer building Python APIs and LLM-powered retrieval systems.

Work Experience
Backend Engineer, Paystackish — Lagos
Mar 2022 – Present
Built REST APIs with FastAPI and PostgreSQL; deployed with Docker on AWS.
Added a RAG pipeline (LangChain, embeddings) for support search.

Junior Python Developer, Fintechish
Jan 2020 – Dec 2021
Django backend services, Celery jobs, Redis caching, microservices.

Education
BSc Computer Science, University of Lagos, 2015 - 2019

Skills
Python, FastAPI, Django, PostgreSQL, Redis, Docker, AWS, LLM, RAG, Git

Languages
English (native), French (C1), German (basic)

References
Available on request.
"""
TODAY = date(2026, 12, 1)

DATA_ENTRY_CV = """Bola Example
Lagos, Nigeria | bola@example.com | +234 802 000 0000

Summary
Data entry specialist with four years keeping records accurate.

Work Experience
Data Entry Clerk, Zenith Records - Lagos
Jan 2022 - Present
Entered 500+ invoices a week with 99% accuracy.
Maintained customer spreadsheets in Microsoft Excel.
Verified and corrected records; kept the filing system organised.

Administrative Assistant, XYZ Services
Mar 2020 - Dec 2021
Typed reports in Word and managed data in Excel.

Education
BSc Accounting, University of Lagos, 2015 - 2019

Skills
Data entry, Microsoft Excel, Word, typing 60 wpm, attention to detail,
records management
"""


def _tmpdir():
    return tempfile.TemporaryDirectory(ignore_cleanup_errors=True)


class TestAnalyze(unittest.TestCase):
    def setUp(self):
        self.a = analyze_cv(SAMPLE_CV, today=TODAY)

    def test_families(self):
        fams = [f for f, _ in self.a.families]
        self.assertEqual(fams[0], "backend")
        self.assertIn("ai_ml", fams)

    def test_skills(self):
        skills = [s for s, _ in self.a.skills]
        for s in ("Python", "FastAPI", "PostgreSQL", "Docker", "RAG"):
            self.assertIn(s, skills)

    def test_years_from_experience_section_only(self):
        # 2020-01..2021-12 (2.0) + 2022-03..2026-12 (4.75); degree excluded.
        self.assertAlmostEqual(self.a.years_experience, 6.8, delta=0.2)

    def test_year_ranges_merge_overlaps(self):
        self.assertAlmostEqual(estimate_years(
            "2019 - 2021\n2020 - 2022", today=TODAY), 4.0)
        self.assertIsNone(estimate_years("no dates here", today=TODAY))

    def test_languages_need_working_level(self):
        self.assertEqual(self.a.spoken_languages, ["french"])

    def test_location_and_contacts(self):
        self.assertEqual(self.a.location_guess, "Lagos, Nigeria")
        self.assertNotIn("ada@example.com", self.a.profile_text)
        self.assertNotIn("Available on request", self.a.profile_text)
        self.assertTrue(self.a.profile_text.startswith("Target roles:"))


class TestReaders(unittest.TestCase):
    def test_txt_and_docx(self):
        import docx
        with _tmpdir() as d:
            txt = os.path.join(d, "cv.txt")
            with open(txt, "w", encoding="utf-8") as f:
                f.write(SAMPLE_CV)
            self.assertIn("FastAPI", read_cv(txt))
            doc = docx.Document()
            for line in SAMPLE_CV.splitlines():
                doc.add_paragraph(line)
            path = os.path.join(d, "cv.docx")
            doc.save(path)
            self.assertIn("PostgreSQL", read_cv(path))

    def test_too_short_is_an_error(self):
        from job_profile import CVReadError, read_cv_bytes
        with self.assertRaises(CVReadError):
            read_cv_bytes(b"hello", "cv.txt")
        with self.assertRaises(CVReadError):
            read_cv_bytes(SAMPLE_CV.encode(), "cv.exe")


class TestBuildFiles(unittest.TestCase):
    def _files(self, home, targets=(), years=3.0, spoken=()):
        p = propose(analyze_cv(SAMPLE_CV, today=TODAY), home, list(targets))
        p["years_experience"] = years
        p["spoken_languages"] = list(spoken)
        return build_files(p)

    def test_sites_follow_country(self):
        _, cfg = self._files("Lagos, Nigeria", ["Berlin, Germany",
                                               "Austin, USA"])
        sites = {loc["name"]: loc["sites"] for loc in cfg["locations"]}
        self.assertEqual(sites["Lagos, Nigeria"], ["linkedin", "indeed"])
        self.assertIn("glassdoor", sites["Berlin, Germany"])
        self.assertIn("zip_recruiter", sites["Austin, USA"])
        self.assertEqual(cfg["locations"][-1]["name"], "Remote")

    def test_regional_sources(self):
        _, ng = self._files("Lagos, Nigeria")
        _, de = self._files("Berlin, Germany")
        self.assertTrue(ng["extra_sources"]["jobberman"]["enabled"])
        self.assertTrue(ng["extra_sources"]["hotnigerianjobs"]["enabled"])
        self.assertFalse(de["extra_sources"]["jobberman"]["enabled"])
        self.assertFalse(ng["extra_sources"]["nordictechjobs"]["enabled"])

    def test_regional_sources_are_chosen_during_onboarding(self):
        p = propose(analyze_cv(SAMPLE_CV, today=TODAY), "Lagos, Nigeria", [])
        self.assertEqual([r["id"] for r in p["regional_sources"]],
                         ["jobberman", "myjobmag", "hotnigerianjobs"])
        p["regional_sources"][0]["enabled"] = False
        _, cfg = build_files(p)
        self.assertFalse(cfg["extra_sources"]["jobberman"]["enabled"])
        self.assertTrue(cfg["extra_sources"]["myjobmag"]["enabled"])

    def test_seniority_scales_with_years(self):
        self.assertIn("senior", seniority_for_years(2)["exclude_keywords"])
        self.assertNotIn("senior", seniority_for_years(6)["exclude_keywords"])
        self.assertFalse(seniority_for_years(0.5)["exclude_interns"])
        self.assertEqual(seniority_for_years(6)["max_years_experience"], 9)

    def test_language_gate_unblocks_spoken(self):
        _, cfg = self._files("Paris, France", spoken=["french"])
        self.assertNotIn("french", cfg["language_gate"]["block_languages"])
        self.assertIn("german", cfg["language_gate"]["block_languages"])

    def test_remote_scope_is_relative_to_home(self):
        _, ng = self._files("Lagos, Nigeria")
        _, us = self._files("Austin, USA")
        us_only = "Remote. Must be authorized to work in the US. USA only."
        auth_us = "Remote role. Must be authorized to work in the United States."
        self.assertEqual(classify_remote_scope(
            "Backend", "Remote", us_only, True, ng["remote_scope"]),
            "restricted")
        self.assertEqual(classify_remote_scope(
            "Backend", "Remote", auth_us, True, us["remote_scope"]),
            "unknown")
        self.assertEqual(classify_remote_scope(
            "Backend", "Remote", "Hiring across EMEA", True,
            ng["remote_scope"]), "worldwide")
        for pat in us["remote_scope"]["restricted_patterns"]:
            re.compile(pat)  # every generated pattern is a valid regex

    def test_validation(self):
        p = propose(analyze_cv(SAMPLE_CV, today=TODAY), "", [])
        p["home_location"] = ""
        self.assertTrue(any("home_location" in x for x in validate_proposal(p)))


class TestSaveAndLoad(unittest.TestCase):
    def test_roundtrip_and_config_merge(self):
        with _tmpdir() as d:
            with open(os.path.join(d, "config.yaml"), "w") as f:
                yaml.safe_dump({"db_path": "jobs.db", "search_terms": [],
                                "language_gate": {"languages": {
                                    "german": ["fluent german"],
                                    "french": ["fluent french"]}},
                                "extra_sources": {"arbeitnow": {
                                    "enabled": True, "max_pages": 5}}}, f)
            p = propose(analyze_cv(SAMPLE_CV, today=TODAY), "Lagos, Nigeria")
            p["spoken_languages"] = ["french"]
            save_proposal(p, d)
            cfg = load_config(os.path.join(d, "config.yaml"))
            self.assertTrue(cfg.search_terms)
            self.assertTrue(cfg.role_categories)
            self.assertEqual(cfg.source_opts("arbeitnow"), {"max_pages": 5})
            self.assertEqual(blocked_patterns(cfg.section("language_gate")),
                             ["fluent german"])
            prof = load_profile(os.path.join(d, "profile.yaml"))
            self.assertEqual(prof.home_location, "Lagos")
            self.assertEqual(load_proposal(d)["role_families"],
                             p["role_families"])
            # Saving again keeps a backup of the previous profile.
            save_proposal(p, d)
            self.assertTrue(os.path.exists(os.path.join(d, "profile.yaml.bak")))

    def test_reonboarding_preserves_hand_written_local_keys(self):
        with _tmpdir() as d:
            local = os.path.join(d, "config.local.yaml")
            with open(local, "w") as f:
                yaml.safe_dump({"retention_days": 7,
                                "custom_section": {"keep": True}}, f)
            p = propose(analyze_cv(SAMPLE_CV, today=TODAY), "Lagos, Nigeria")
            p["open_to_remote"] = False
            save_proposal(p, d)
            with open(local) as f:
                saved = yaml.safe_load(f)
            self.assertEqual(saved["retention_days"], 7)
            self.assertEqual(saved["custom_section"], {"keep": True})
            self.assertFalse(saved["open_to_remote"])

    def test_missing_profile_message(self):
        with self.assertRaises(FileNotFoundError) as ctx:
            load_profile("does-not-exist.yaml")
        self.assertIn("onboard.py", str(ctx.exception))


class TestProfileAPI(unittest.TestCase):
    def setUp(self):
        self._tmp = _tmpdir()
        self._base, self._db = api.BASE_DIR, api.db_path
        from pathlib import Path
        api.BASE_DIR = Path(self._tmp.name)
        api.db_path = lambda: os.path.join(self._tmp.name, "jobs.db")
        api._API_COLS_ENSURED = False
        self.client = TestClient(api.app)

    def tearDown(self):
        api.BASE_DIR, api.db_path = self._base, self._db
        api._region_keywords = None
        api._API_COLS_ENSURED = False
        gc.collect()
        self._tmp.cleanup()

    def test_upload_review_save(self):
        self.assertFalse(self.client.get("/api/profile").json()["configured"])
        r = self.client.post(
            "/api/profile/cv", files={"file": ("cv.txt", SAMPLE_CV.encode())},
            data={"location": "Lagos, Nigeria"})
        self.assertEqual(r.status_code, 200, r.text)
        body = r.json()
        self.assertEqual(body["problems"], [])
        proposal = body["proposal"]
        proposal["target_roles"].append("Platform Engineer")
        r = self.client.put("/api/profile?rescore=false", json=proposal)
        self.assertEqual(r.status_code, 200, r.text)
        got = self.client.get("/api/profile").json()
        self.assertTrue(got["configured"])
        self.assertIn("Platform Engineer", got["proposal"]["target_roles"])

    def test_bad_upload_and_invalid_save(self):
        r = self.client.post("/api/profile/cv",
                             files={"file": ("cv.png", b"\x89PNG....")})
        self.assertEqual(r.status_code, 422)
        bad = {"home_location": "", "target_roles": [], "search_terms": [],
               "profile_text": ""}
        self.assertEqual(self.client.put("/api/profile", json=bad).status_code, 422)


class TestDataEntry(unittest.TestCase):
    """A non-engineering CV must get its own roles, not a tech guess."""

    def _proposal(self):
        return propose(analyze_cv(DATA_ENTRY_CV, today=TODAY), "Lagos, Nigeria")

    def test_data_entry_cv_is_detected_as_data_entry(self):
        analysis = analyze_cv(DATA_ENTRY_CV, today=TODAY)
        self.assertEqual(analysis.families[0][0], "data_entry")
        self.assertIn("Excel", [s for s, _ in analysis.skills])
        self.assertIn("Data Entry", [s for s, _ in analysis.skills])

    def test_data_entry_roles_and_searches_are_proposed(self):
        p = self._proposal()
        self.assertIn("data_entry", p["role_families"])
        self.assertIn("Data Entry Clerk", p["target_roles"])
        self.assertIn("data entry", p["search_terms"])

    def test_data_entry_postings_pass_the_generated_filter(self):
        _, cfg = build_files(self._proposal())
        conf = Config(
            role_categories=[RoleCategory(**c)
                             for c in cfg["role_categories"]],
            seniority=SeniorityFilter(**cfg["seniority_filter"]),
        )
        clerk = Job(title="Data Entry Clerk",
                    description="Enter invoices. Excel. Typing 50 wpm.")
        self.assertTrue(job_passes_filters(clerk, conf))
        intern = Job(title="Data Entry Intern", description="Excel.")
        self.assertFalse(job_passes_filters(intern, conf))


if __name__ == "__main__":
    unittest.main()
