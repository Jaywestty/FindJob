"""Base CV parsing: stable ids, required fields, aliases, shared matchers."""
import tempfile
import unittest
from pathlib import Path

import yaml

from job_agent.cv.base import (CVFormatError, load_base_cv, mentions,
                              numbers_in, parse_base_cv)
from tests.cv_samples import base_cv


class TestParse(unittest.TestCase):
    def test_bullet_ids_are_stable_and_unique(self):
        cv = parse_base_cv(base_cv())
        ids = [b.id for b in cv.bullets()]
        self.assertEqual(ids[0], "exp0-b0")
        self.assertIn("proj0-b0", ids)
        self.assertEqual(len(ids), len(set(ids)))

    def test_headline_defaults_to_most_recent_title(self):
        raw = base_cv()
        raw.pop("headline")
        self.assertEqual(parse_base_cv(raw).headline, "Senior Backend Engineer")

    def test_contact_is_required(self):
        raw = base_cv()
        raw.pop("contact")
        with self.assertRaises(CVFormatError):
            parse_base_cv(raw)

    def test_name_is_required(self):
        raw = base_cv()
        raw["contact"] = {"email": "a@b.co"}
        with self.assertRaises(CVFormatError):
            parse_base_cv(raw)

    def test_experience_is_required(self):
        raw = base_cv()
        raw["experience"] = []
        with self.assertRaises(CVFormatError):
            parse_base_cv(raw)

    def test_bad_shape_names_the_field(self):
        raw = base_cv()
        raw["experience"] = "Acme"
        with self.assertRaises(CVFormatError) as caught:
            parse_base_cv(raw)
        self.assertIn("experience", str(caught.exception))

    def test_end_defaults_to_present(self):
        raw = base_cv()
        del raw["experience"][0]["end"]
        self.assertEqual(parse_base_cv(raw).experience[0].end, "present")

    def test_skill_matches_follows_aliases(self):
        cv = parse_base_cv(base_cv())
        self.assertIn("PostgreSQL", cv.skill_matches("we use postgres daily"))
        self.assertIn("Python", cv.skill_matches("PYTHON and sql"))

    def test_knows_skill_from_bullets_not_only_skills_section(self):
        cv = parse_base_cv(base_cv())
        self.assertTrue(cv.knows_skill("REST"))  # only mentioned in a bullet
        self.assertFalse(cv.knows_skill("Kubernetes"))

    def test_aliases_for(self):
        cv = parse_base_cv(base_cv())
        self.assertIn("postgres", cv.aliases_for("PostgreSQL"))


class TestMatchers(unittest.TestCase):
    def test_numbers_normalize_commas(self):
        self.assertEqual(numbers_in("cut 40 minutes, saved 1,200 ms"),
                         {"40", "1200"})

    def test_mentions_respects_token_boundaries(self):
        self.assertTrue(mentions("Experience with Go", "Go"))
        self.assertFalse(mentions("Google", "Go"))
        self.assertTrue(mentions("python", "Python"))
        self.assertTrue(mentions("C++ and C#", "C++"))
        self.assertFalse(mentions("C++ and C#", "C"))


class TestLoad(unittest.TestCase):
    def test_missing_file_says_what_to_do(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(CVFormatError) as caught:
                load_base_cv(Path(tmp) / "base_cv.yaml")
        self.assertIn("base_cv.example.yaml", str(caught.exception))

    def test_invalid_yaml(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "base_cv.yaml"
            path.write_text("contact: [", encoding="utf-8")
            with self.assertRaises(CVFormatError):
                load_base_cv(path)

    def test_round_trip_from_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "base_cv.yaml"
            path.write_text(yaml.safe_dump(base_cv()), encoding="utf-8")
            cv = load_base_cv(path)
        self.assertEqual(cv.contact.name, "Ada Example")
        self.assertEqual(len(cv.experience), 2)


if __name__ == "__main__":
    unittest.main()
