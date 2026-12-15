"""Tailoring: deterministic selection, the draft schema and the truthfulness
guard (numbers, skills, similarity, ids)."""
import tempfile
import unittest
from pathlib import Path

from job_agent.cv.base import parse_base_cv
from job_agent.cv.requirements import extract_requirements
from job_agent.cv.tailor import (DraftRejected, TailoredBullet, TailoredCV,
                                deterministic_tailoring, load_draft, tailor,
                                validate_draft, write_brief)
from tests.cv_samples import JD, base_cv


class TestDeterministic(unittest.TestCase):
    def setUp(self):
        self.base = parse_base_cv(base_cv())
        self.reqs = extract_requirements(JD, title="Backend Engineer")

    def test_most_relevant_bullet_leads(self):
        raw = base_cv()
        raw["experience"] = [{
            "title": "Backend Engineer", "company": "Acme", "start": "2020-01",
            "bullets": ["Organized the annual offsite.",
                        "Mentored two interns.",
                        "Built the Redis caching layer that cut latency by 70%."],
        }]
        base = parse_base_cv(raw)
        reqs = extract_requirements("We need Redis and Python engineers",
                                    title="Backend Engineer")
        cv = deterministic_tailoring(base, reqs)
        self.assertEqual(cv.experience[0].bullets[0].source_id, "exp0-b2")

    def test_bullets_are_capped(self):
        raw = base_cv()
        raw["experience"][0]["bullets"] = [f"Python bullet {i}" for i in range(8)]
        reqs = extract_requirements("Python", title="Backend Engineer")
        cv = deterministic_tailoring(parse_base_cv(raw), reqs)
        self.assertEqual(len(cv.experience[0].bullets), 4)

    def test_every_bullet_comes_from_the_base(self):
        cv = deterministic_tailoring(self.base, self.reqs)
        base_ids = {b.id for b in self.base.bullets()}
        for role in cv.experience:
            for bullet in role.bullets:
                self.assertIn(bullet.source_id, base_ids)

    def test_skills_that_match_lead(self):
        cv = deterministic_tailoring(self.base, self.reqs)
        groups = {g.group: g.items for g in cv.skills}
        self.assertEqual(groups["Frameworks"][0], "FastAPI")
        self.assertEqual(groups["Data"][0], "PostgreSQL")

    def test_headline_names_matching_skills(self):
        cv = deterministic_tailoring(self.base, self.reqs)
        self.assertIn("Backend Engineer", cv.headline)
        self.assertIn("Python", cv.headline)

    def test_facts_are_kept_verbatim(self):
        cv = deterministic_tailoring(self.base, self.reqs)
        self.assertEqual([r.company for r in cv.experience],
                         ["Acme Analytics", "Nimbus Systems"])
        self.assertEqual(cv.experience[0].start, "2023-01")
        self.assertEqual(cv.experience[0].end, "present")

    def test_education_and_projects_are_untouched(self):
        cv = deterministic_tailoring(self.base, self.reqs)
        self.assertEqual(cv.education, self.base.education)
        self.assertEqual(cv.projects, self.base.projects)

    def test_round_trip(self):
        cv = deterministic_tailoring(self.base, self.reqs)
        again = TailoredCV.from_dict(cv.to_dict())
        self.assertEqual(again.contact, cv.contact)
        self.assertEqual(again.experience[0].bullets,
                         cv.experience[0].bullets)
        self.assertEqual(again.skills, cv.skills)


class TestDraft(unittest.TestCase):
    def setUp(self):
        self.base = parse_base_cv(base_cv())
        self.reqs = extract_requirements(JD, title="Backend Engineer")

    def _draft(self, **overrides) -> dict:
        draft = {
            "summary": "Backend engineer focused on Python and PostgreSQL services.",
            "experience": [{
                "role": "exp0",
                "bullets": [{
                    "source": "exp0-b0",
                    "text": ("Rebuilt the Python ingestion pipeline, cutting a "
                             "40 minute job to 6 minutes."),
                }],
            }],
            "skills_priority": ["FastAPI", "Python"],
        }
        draft.update(overrides)
        return draft

    def test_clean_draft_has_no_violations(self):
        self.assertEqual(validate_draft(self.base, self._draft()), [])

    def test_clean_draft_is_applied(self):
        cv = tailor(self.base, self.reqs, self._draft())
        self.assertEqual(cv.summary,
                         "Backend engineer focused on Python and PostgreSQL services.")
        self.assertEqual(cv.experience[0].bullets, [
            TailoredBullet("exp0-b0", "Rebuilt the Python ingestion pipeline, "
                                      "cutting a 40 minute job to 6 minutes.")])
        groups = {g.group: g.items for g in cv.skills}
        self.assertEqual(groups["Frameworks"][0], "FastAPI")
        self.assertEqual(groups["Languages"][0], "Python")

    def test_invented_number_is_rejected(self):
        draft = self._draft()
        draft["experience"][0]["bullets"][0]["text"] = (
            "Rebuilt the Python ingestion pipeline, cutting a 40 minute job "
            "to 2 minutes.")
        violations = validate_draft(self.base, draft)
        self.assertTrue(any("invents number" in v for v in violations), violations)

    def test_invented_skill_is_rejected(self):
        draft = self._draft()
        draft["experience"][0]["bullets"][0]["text"] = (
            "Rebuilt the ingestion pipeline in Spring Boot, cutting a 40 "
            "minute job to 6 minutes.")
        violations = validate_draft(self.base, draft)
        self.assertTrue(any("Spring Boot" in v for v in violations), violations)

    def test_unknown_source_is_rejected(self):
        draft = self._draft()
        draft["experience"][0]["bullets"][0]["source"] = "exp9-b9"
        self.assertTrue(any("unknown source" in v
                            for v in validate_draft(self.base, draft)))

    def test_bullet_must_belong_to_its_role(self):
        draft = self._draft()
        draft["experience"][0]["bullets"][0]["source"] = "exp1-b0"
        self.assertTrue(any("does not belong" in v
                            for v in validate_draft(self.base, draft)))

    def test_duplicate_bullet_is_rejected(self):
        draft = self._draft()
        draft["experience"][0]["bullets"] *= 2
        self.assertTrue(any("listed twice" in v
                            for v in validate_draft(self.base, draft)))

    def test_unrelated_rewrite_is_rejected(self):
        draft = self._draft()
        draft["experience"][0]["bullets"][0]["text"] = (
            "Led a complete redesign of the company platform.")
        self.assertTrue(any("too different" in v
                            for v in validate_draft(self.base, draft)))

    def test_summary_may_not_invent_experience(self):
        draft = self._draft(summary="Backend engineer with 10 years of Python.")
        self.assertTrue(any("invents number" in v
                            for v in validate_draft(self.base, draft)))

    def test_summary_may_not_invent_an_employer_or_degree(self):
        draft = self._draft(
            summary="At Google, I led a team. I also hold an MBA.")
        violations = validate_draft(self.base, draft)
        self.assertTrue(any("organization" in v for v in violations),
                        violations)
        self.assertTrue(any("degree" in v for v in violations), violations)

    def test_too_long_summary_is_rejected(self):
        draft = self._draft(summary="Python. " * 200)
        self.assertTrue(any("700" in v for v in validate_draft(self.base, draft)))

    def test_unknown_skill_priority_is_rejected(self):
        draft = self._draft(skills_priority=["Kubernetes"])
        self.assertTrue(any("not one of your base skills" in v
                            for v in validate_draft(self.base, draft)))

    def test_tailor_raises_on_a_rejected_draft(self):
        draft = self._draft()
        draft["experience"][0]["bullets"][0]["text"] = (
            "Rebuilt the Python pipeline, saving 2 minutes.")
        with self.assertRaises(DraftRejected) as caught:
            tailor(self.base, self.reqs, draft)
        self.assertTrue(caught.exception.violations)


class TestBriefAndLoad(unittest.TestCase):
    def test_brief_lists_ids_schema_and_rules(self):
        base = parse_base_cv(base_cv())
        reqs = extract_requirements(JD, title="Backend Engineer")
        with tempfile.TemporaryDirectory() as tmp:
            path = write_brief(base, reqs, Path(tmp) / "brief.md")
            text = path.read_text(encoding="utf-8")
        self.assertIn("exp0-b0", text)
        self.assertIn("tailored_cv.yaml", text)
        self.assertIn("## Rules", text)
        self.assertIn("PostgreSQL", text)

    def test_missing_draft_is_none(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(load_draft(Path(tmp) / "tailored_cv.yaml"))

    def test_broken_yaml_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "tailored_cv.yaml"
            path.write_text("summary: [", encoding="utf-8")
            with self.assertRaises(DraftRejected):
                load_draft(path)

    def test_non_mapping_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "tailored_cv.yaml"
            path.write_text("- just\n- a list\n", encoding="utf-8")
            with self.assertRaises(DraftRejected):
                load_draft(path)


if __name__ == "__main__":
    unittest.main()
