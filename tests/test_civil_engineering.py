"""Civil / structural engineering onboarding and filtering.

Network-free: a made-up CV, no board fetches. Complements test_onboarding's
tech and data-entry samples with a construction-field profile.
"""
import unittest
from datetime import date

from job_ingest.config import Config, RoleCategory, SeniorityFilter
from job_ingest.filters import job_passes_filters
from job_ingest.models import Job
from job_profile import analyze_cv, build_files, propose, validate_proposal
from job_profile.generate import seniority_for_years

SAMPLE_CV = """Chinedu Okafor
Civil Engineer | Lagos, Nigeria | chinedu@example.com | +234 801 234 5678

PROFESSIONAL SUMMARY
Civil and structural engineer with 6 years of experience designing and
supervising reinforced concrete buildings, roads and drainage works.
AutoCAD, Civil 3D, STAAD.Pro, ETABS, Revit, project management and site
supervision.

EXPERIENCE
Civil Engineer | BuildRight Nigeria Ltd | Lagos, Nigeria | Jan 2021 - Present
Designed structural framing and foundations for residential and commercial
buildings; reviewed structural drawings, supervised site engineers, prepared
BOQs and ensured compliance with building codes.
Site Engineer | Delta Roads Ltd | Abuja, Nigeria | Jun 2018 - Dec 2020
Supervised road construction and drainage works, coordinated contractors and
prepared progress reports and cost estimates.

EDUCATION
B.Eng Civil Engineering, University of Ibadan, 2018

SKILLS
AutoCAD, Civil 3D, STAAD.Pro, ETABS, Revit, Microsoft Project,
Structural Analysis, Site Supervision, Quantity Surveying, HSE
"""
TODAY = date(2026, 12, 1)


class TestCivilOnboarding(unittest.TestCase):
    def setUp(self):
        self.analysis = analyze_cv(SAMPLE_CV, today=TODAY)
        self.proposal = propose(self.analysis, "Lagos, Nigeria")

    def test_families_and_skills(self):
        self.assertEqual(self.analysis.families[0][0], "civil_structural")
        skills = [s for s, _ in self.analysis.skills]
        for skill in ("AutoCAD", "Civil 3D", "STAAD.Pro", "ETABS", "Revit",
                      "Structural Analysis", "Site Supervision"):
            self.assertIn(skill, skills)

    def test_roles_terms_and_boost_are_proposed(self):
        self.assertIn("civil_structural", self.proposal["role_families"])
        self.assertIn("Civil Engineer", self.proposal["target_roles"])
        self.assertIn("Structural Engineer", self.proposal["target_roles"])
        self.assertIn("civil engineer", self.proposal["search_terms"])
        self.assertIn("AutoCAD", self.proposal["boost_keywords"])
        self.assertEqual(validate_proposal(self.proposal), [])

    def test_profile_and_config_are_usable(self):
        profile, local = build_files(self.proposal)
        self.assertIn("Civil Engineer", profile["target_roles"])
        self.assertTrue(local["extra_sources"]["jobberman"]["enabled"])
        self.assertTrue(local["extra_sources"]["hotnigerianjobs"]["enabled"])
        self.assertIn("civil", local["role_categories"][0]["keywords"])
        self.assertIn("building-architecture",
                      local["jobberman"]["categories"])
        self.assertIn("civil", local["myjobmag"]["slug_keywords"])
        self.assertIn("civil", local["hotnigerianjobs"]["slug_keywords"])


class TestCivilFilters(unittest.TestCase):
    def setUp(self):
        p = propose(analyze_cv(SAMPLE_CV, today=TODAY), "Lagos, Nigeria")
        _, cfg = build_files(p)
        self.cfg = Config(
            role_categories=[RoleCategory(**c)
                             for c in cfg["role_categories"]],
            seniority=SeniorityFilter(**cfg["seniority_filter"]),
        )

    def test_civil_and_structural_postings_pass(self):
        for title in ("Civil Engineer", "Structural Engineer",
                      "Civil / Structural Engineer", "Site Engineer"):
            self.assertTrue(job_passes_filters(
                Job(title=title, description="Buildings and drainage."),
                self.cfg), title)

    def test_unrelated_postings_are_dropped(self):
        self.assertFalse(job_passes_filters(
            Job(title="Backend Engineer", description="Python and APIs."),
            self.cfg))

    def test_architect_titles_are_not_a_seniority_marker(self):
        # A junior civil profile can target Project Architect titles.
        sen = seniority_for_years(2, ["civil_structural"])
        self.assertNotIn("architect", sen["exclude_keywords"])
        self.assertIn("architect", seniority_for_years(2)["exclude_keywords"])


if __name__ == "__main__":
    unittest.main()
