"""ATS checks: structure errors, soft warnings, keyword coverage, DOCX lint."""
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from docx import Document

from job_agent.cv.ats import check_ats
from job_agent.cv.base import Contact, parse_base_cv
from job_agent.cv.requirements import Requirements, extract_requirements
from job_agent.cv.tailor import deterministic_tailoring
from tests.cv_samples import JD, base_cv


class TestAts(unittest.TestCase):
    def setUp(self):
        self.base = parse_base_cv(base_cv())
        self.reqs = extract_requirements(JD, title="Backend Engineer")
        self.cv = deterministic_tailoring(self.base, self.reqs)

    def test_clean_cv_passes(self):
        report = check_ats(self.cv, self.reqs)
        self.assertTrue(report.passed, report.errors)
        self.assertEqual(report.warnings, [])
        self.assertEqual(report.coverage, 100.0)

    def test_coverage_lists_missing_keywords(self):
        reqs = Requirements(keywords=["python", "kubernetes"])
        report = check_ats(self.cv, reqs)
        self.assertIn("python", report.covered)
        self.assertIn("kubernetes", report.missing)

    def test_aliases_make_short_spellings_count(self):
        reqs = Requirements(keywords=["postgres"])
        without = check_ats(self.cv, reqs)
        self.assertIn("postgres", without.missing)
        with_alias = check_ats(self.cv, reqs,
                               aliases={"postgres": ["postgres", "PostgreSQL"]})
        self.assertIn("postgres", with_alias.covered)

    def test_missing_email_is_an_error(self):
        cv = replace(self.cv, contact=Contact(name="Ada", email="not-an-email"))
        report = check_ats(cv, self.reqs)
        self.assertFalse(report.passed)
        self.assertTrue(any("Email" in e for e in report.errors))

    def test_missing_dates_are_errors(self):
        cv = replace(self.cv, experience=[
            replace(self.cv.experience[0], start=""),
            *self.cv.experience[1:]])
        report = check_ats(cv, self.reqs)
        self.assertTrue(any("start date" in e for e in report.errors))

    def test_short_bullet_is_a_warning(self):
        role = replace(self.cv.experience[0], bullets=[
            replace(self.cv.experience[0].bullets[0], text="Did stuff.")])
        cv = replace(self.cv, experience=[role, *self.cv.experience[1:]])
        report = check_ats(cv, self.reqs)
        self.assertTrue(any("25-300" in w for w in report.warnings))

    def test_cliche_is_a_warning(self):
        cv = replace(self.cv, summary="Team player responsible for everything.")
        report = check_ats(cv, self.reqs)
        self.assertTrue(any("team player" in w.lower() for w in report.warnings))

    def test_over_two_pages_is_an_error(self):
        cv = replace(self.cv, summary="word " * 1300)
        report = check_ats(cv, self.reqs)
        self.assertTrue(any("over two pages" in e for e in report.errors))

    def test_docx_with_a_table_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bad.docx"
            doc = Document()
            doc.add_paragraph("Experience")
            doc.add_table(rows=1, cols=1)
            doc.save(str(path))
            report = check_ats(self.cv, self.reqs, docx_path=path)
        self.assertTrue(any("table" in e for e in report.errors))

    def test_missing_docx_is_an_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            report = check_ats(self.cv, self.reqs,
                               docx_path=Path(tmp) / "nope.docx")
        self.assertFalse(report.passed)

    def test_dict_report_shape(self):
        data = check_ats(self.cv, self.reqs).to_dict()
        self.assertEqual(set(data), {"score", "passed", "word_count",
                                     "coverage", "errors", "warnings",
                                     "checks"})
        self.assertTrue(data["passed"])


if __name__ == "__main__":
    unittest.main()
