"""JD -> requirements: shared-vocab skills, years, must-haves, duties."""
import unittest

from job_agent.cv.requirements import Requirements, extract_requirements
from tests.cv_samples import EMAIL_JD, JD


class TestExtract(unittest.TestCase):
    def setUp(self):
        self.reqs = extract_requirements(JD, title="Backend Engineer",
                                        company="Acme Corp")

    def test_skills_reuse_the_shared_vocabulary(self):
        for skill in ("Python", "PostgreSQL", "FastAPI", "Docker", "Redis"):
            self.assertIn(skill, self.reqs.skills)

    def test_keywords_include_title_tokens(self):
        self.assertIn("backend", self.reqs.keywords)
        self.assertIn("engineer", self.reqs.keywords)
        self.assertIn("python", self.reqs.keywords)

    def test_terms_are_deduplicated(self):
        terms = self.reqs.terms()
        self.assertEqual(len(terms), len(set(terms)))

    def test_years(self):
        self.assertEqual(self.reqs.years_required, 3)
        self.assertEqual(
            extract_requirements("You need 5+ years").years_required, 5)
        self.assertIsNone(extract_requirements("No number here").years_required)

    def test_years_range_takes_the_lower_bound(self):
        self.assertEqual(
            extract_requirements("3-5 years of Python").years_required, 3)

    def test_must_have_lines(self):
        self.assertTrue(any("PostgreSQL" in line
                            for line in self.reqs.must_have))
        self.assertTrue(any("3+ years" in line for line in self.reqs.must_have))
        self.assertFalse(any(line.strip() == "Requirements:"
                             for line in self.reqs.must_have))

    def test_responsibilities_are_duties_not_requirements(self):
        self.assertEqual(len(self.reqs.responsibilities), 3)
        self.assertTrue(self.reqs.responsibilities[0].startswith("Design"))
        self.assertFalse(any("PostgreSQL" in line
                             for line in self.reqs.responsibilities))

    def test_application_email_is_extracted(self):
        self.assertEqual(self.reqs.emails, [])
        reqs = extract_requirements(EMAIL_JD)
        self.assertEqual(reqs.emails, ["jobs@acmecorp.com"])

    def test_empty_description_does_not_crash(self):
        reqs = extract_requirements("")
        self.assertEqual(reqs.skills, [])
        self.assertIsNone(reqs.years_required)

    def test_dict_round_trip(self):
        self.assertEqual(Requirements.from_dict(self.reqs.to_dict()),
                         self.reqs)


if __name__ == "__main__":
    unittest.main()
