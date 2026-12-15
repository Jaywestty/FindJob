"""Scoring rules, remote-scope classification and the language gate.

Network-free: no embeddings are computed (score_job takes a base score).
"""
import unittest

from job_ingest.language import passes_language_gate
from job_ingest.remote_scope import classify_remote_scope
from job_match.profile import MatchProfile
from job_match.rules import _word_hit, extract_required_years
from job_match.scoring import score_job

SCOPE = {
    "worldwide_terms": ["worldwide", "anywhere", "emea"],
    "restricted_patterns": [r"\b(usa|united states)\s+only\b",
                            r"\bmust be (based|located) in\b"],
}


class TestRequiredYears(unittest.TestCase):
    def test_shapes(self):
        self.assertEqual(extract_required_years("5+ years of Python"), 5)
        self.assertEqual(extract_required_years("3-5 years experience"), 5)
        self.assertEqual(extract_required_years("minimum of 4 years"), 4)
        self.assertEqual(extract_required_years("7 YOE"), 7)
        self.assertIsNone(extract_required_years("Great team, good pay."))
        self.assertIsNone(extract_required_years(None))

    def test_age_and_company_history_are_not_requirements(self):
        self.assertIsNone(extract_required_years(
            "Applicants must be 18+ years old."))
        self.assertIsNone(extract_required_years(
            "25+ years in banking, family owned."))

    def test_punctuation_heavy_skills_match(self):
        for skill in ("C++", "C#", ".NET"):
            self.assertTrue(_word_hit(f"We use {skill} every day.", skill),
                            skill)
        self.assertFalse(_word_hit("Cheap storage for logs", "RAG"))


class TestRemoteScope(unittest.TestCase):
    def test_onsite_has_no_scope(self):
        self.assertEqual(classify_remote_scope(
            "Backend Engineer", "Berlin", "Office job", False, SCOPE), "")

    def test_worldwide(self):
        self.assertEqual(classify_remote_scope(
            "Backend Engineer", "Remote", "Work from anywhere", True, SCOPE),
            "worldwide")

    def test_restricted_beats_worldwide(self):
        self.assertEqual(classify_remote_scope(
            "Backend Engineer", "Remote - USA only", "Hire anywhere... ",
            True, SCOPE), "restricted")

    def test_unknown(self):
        self.assertEqual(classify_remote_scope(
            "Backend Engineer", "Remote", "Nice team", True, SCOPE), "unknown")


class TestLanguageGate(unittest.TestCase):
    SECTION = {"enabled": True, "min_english_ratio": 0.10,
               "blocked_patterns": ["fluen[st]\\s+\\w{0,12}\\s*german"]}

    def test_english_passes(self):
        ok, _ = passes_language_gate(
            "Backend Engineer",
            "You will work with the team to build and run the services "
            "that our customers use every day.", self.SECTION)
        self.assertTrue(ok)

    def test_requirement_blocked(self):
        ok, reason = passes_language_gate(
            "Backend Engineer",
            "You are fluent in German and you will work with the team.",
            self.SECTION)
        self.assertFalse(ok)
        self.assertTrue(reason.startswith("blocked-pattern"))

    def test_non_english_blocked(self):
        ok, reason = passes_language_gate(
            "Entwickler", "Wir suchen eine erfahrene Entwicklerin für unser "
            "Team. Sie arbeiten mit Python und Datenbanken und unterstützen "
            "unsere Kunden.", self.SECTION)
        self.assertFalse(ok)
        self.assertTrue(reason.startswith("non-english"))


class TestScoreJob(unittest.TestCase):
    PROFILE = MatchProfile(
        target_roles=["Backend Engineer"], boost_keywords=["Python", "RAG"],
        title_boost=0.15, keyword_boost=0.03, keyword_boost_cap=0.15,
        experience_threshold_years=5, experience_penalty_per_year=0.05,
        experience_penalty_cap=0.25, location_penalty=0.20,
        home_location="Lagos", remote_worldwide_boost=0.05,
        remote_restricted_penalty=0.15)

    def test_boosts_add_up(self):
        d = score_job(0.5, "Backend Engineer", "Python and RAG systems",
                      "Remote", True, self.PROFILE, "worldwide")
        # 0.5 + 0.15 title + 0.06 keywords + 0.05 worldwide
        self.assertAlmostEqual(d["match_percentage"], 76.0)

    def test_rag_not_matched_inside_storage(self):
        d = score_job(0.5, "Engineer", "object storage", "Lagos", False,
                      self.PROFILE)
        self.assertEqual(d["matched_keywords"], [])

    def test_penalties_and_clamp(self):
        d = score_job(0.1, "Engineer", "10 years of experience", "Paris",
                      False, self.PROFILE)
        self.assertEqual(d["match_percentage"], 0.0)  # clamped at 0
        self.assertEqual(d["location_kind"], "onsite-other")


if __name__ == "__main__":
    unittest.main()
