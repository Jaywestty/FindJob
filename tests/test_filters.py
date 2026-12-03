"""Pre-insert gate: whole-word seniority/intern matching and role hooks.

Network-free. Regression cover for the substring bugs where "intern" hit
"Internal Tools", "vp" hit "VPN" and "staff" hit "Staffing".
"""
import unittest

from job_ingest.config import Config, RoleCategory, SeniorityFilter
from job_ingest.filters import is_intern_title, job_passes_filters
from job_ingest.models import Job


def _cfg(**kw) -> Config:
    return Config(
        role_categories=[
            RoleCategory(id="backend", keywords=["backend", "python",
                                                 "backend engineer"]),
            RoleCategory(id="ai_ml", keywords=["llm", "ml engineer"]),
        ],
        seniority=SeniorityFilter(
            exclude_keywords=["senior", "staff", "lead", "vp", "head of"],
            include_keywords=["mid-level", "junior"],
            exclude_interns=True,
            max_years_experience=5,
        ),
        **kw,
    )


def _passes(title: str, desc: str = "", cfg: Config | None = None) -> bool:
    return job_passes_filters(Job(title=title, description=desc), cfg or _cfg())


class TestInternMatching(unittest.TestCase):
    def test_intern_variants_detected(self):
        for t in ("Backend Intern", "Python Interns 2027",
                  "Backend Internship", "ML Engineer Internships"):
            self.assertTrue(is_intern_title(t), t)

    def test_internal_and_international_not_interns(self):
        for t in ("Backend Engineer, Internal Tools",
                  "Python Developer - International Payments"):
            self.assertFalse(is_intern_title(t), t)
            self.assertTrue(_passes(t), t)

    def test_intern_rejected_unless_disabled(self):
        self.assertFalse(_passes("Backend Intern"))
        cfg = _cfg()
        cfg.seniority.exclude_interns = False
        self.assertTrue(_passes("Backend Intern", cfg=cfg))


class TestSeniorityWholeWord(unittest.TestCase):
    def test_excluded_titles(self):
        for t in ("Senior Backend Engineer", "Staff Python Engineer",
                  "Lead Backend Developer", "VP, Backend", "Head of Backend"):
            self.assertFalse(_passes(t), t)

    def test_substrings_no_longer_reject(self):
        for t in ("Backend Engineer, VPN Platform",
                  "Python Developer (Staffing Marketplace)",
                  "Backend Engineer - Leading Fintech"):
            self.assertTrue(_passes(t), t)

    def test_include_keyword_overrides(self):
        self.assertTrue(_passes("Mid-level Backend Engineer (Senior team)"))


class TestRoleHook(unittest.TestCase):
    def test_python_developer_kept(self):
        self.assertTrue(_passes("Python Developer"))

    def test_unrelated_title_dropped(self):
        self.assertFalse(_passes("Frontend Engineer", "React and CSS work"))

    def test_role_word_must_be_whole(self):
        # "llm" must not hit inside "fulfillment".
        self.assertFalse(_passes("Fulfillment Associate", "warehouse role"))

    def test_role_in_description_head(self):
        self.assertTrue(_passes("Software Engineer",
                                "We build LLM agents for support teams."))

    def test_years_cap(self):
        self.assertFalse(_passes("Backend Engineer",
                                 "Requires 8+ years of experience."))
        self.assertTrue(_passes("Backend Engineer",
                                "Requires 3-5 years of experience."))

    def test_strict_filtering_off_keeps_everything(self):
        self.assertTrue(_passes("Senior Intern", cfg=_cfg(strict_filtering=False)))


if __name__ == "__main__":
    unittest.main()
