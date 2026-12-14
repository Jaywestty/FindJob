"""Form pack: base CV -> field values, link classification, checklist."""
import unittest

from job_agent.apply.form import (COMMON_QUESTIONS, build_fields,
                                  classify_links, render_pack_markdown,
                                  split_name)
from job_agent.cv.base import parse_base_cv
from tests.cv_samples import base_cv


class TestFields(unittest.TestCase):
    def setUp(self):
        self.base = parse_base_cv(base_cv())

    def test_split_name(self):
        self.assertEqual(split_name("Ada Example"), ("Ada", "Example"))
        self.assertEqual(split_name("Ada"), ("Ada", ""))
        self.assertEqual(split_name("Ada B Example"),
                         ("Ada", "B Example"))
        self.assertEqual(split_name("  "), ("", ""))

    def test_links_are_classified(self):
        links = classify_links(["github.com/ada", "linkedin.com/in/ada",
                                "ada.dev"])
        self.assertEqual(links["github"], "github.com/ada")
        self.assertEqual(links["linkedin"], "linkedin.com/in/ada")
        self.assertEqual(links["website"], "ada.dev")

    def test_first_unclassified_link_is_the_website(self):
        links = classify_links(["ada.dev", "other.dev"])
        self.assertEqual(links["website"], "ada.dev")

    def test_fields_come_from_the_base_cv(self):
        fields = build_fields(self.base, {"title": "Backend Engineer"})
        self.assertEqual(fields["first_name"], "Ada")
        self.assertEqual(fields["last_name"], "Example")
        self.assertEqual(fields["email"], "ada@example.com")
        self.assertEqual(fields["current_company"], "Acme Analytics")
        self.assertEqual(fields["current_title"], "Senior Backend Engineer")
        self.assertEqual(fields["target_role"], "Backend Engineer")

    def test_pack_markdown_lists_everything(self):
        pack = {
            "url": "https://boards.greenhouse.io/acme/jobs/7",
            "platform_label": "Greenhouse",
            "login_required": False,
            "fields": build_fields(self.base, {"title": "Backend Engineer"}),
            "uploads": {"cv": "run-1/cv.docx"},
            "ask_the_person": COMMON_QUESTIONS,
        }
        text = render_pack_markdown(pack)
        for expected in ("Apply at", "Greenhouse", "ada@example.com",
                         "run-1/cv.docx", "Work authorization",
                         "submit"):
            self.assertIn(expected, text)

    def test_pack_markdown_says_when_login_is_expected(self):
        pack = {"url": "https://linkedin.com/jobs/1",
                "platform_label": "LinkedIn", "login_required": True,
                "fields": {}, "uploads": {}, "ask_the_person": []}
        self.assertIn("login likely required",
                      render_pack_markdown(pack))


if __name__ == "__main__":
    unittest.main()
