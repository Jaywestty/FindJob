"""Rendering: file contents, the ATS-safe DOCX shape, cover letter output."""
import tempfile
import unittest
from pathlib import Path

from docx import Document

from job_agent.cv.base import parse_base_cv
from job_agent.cv.cover import (build_cover_letter, find_placeholders,
                                validate_cover_letter, write_cover_letter)
from job_agent.cv.render import (render_docx, render_markdown, render_text,
                                 write_cv)
from job_agent.cv.requirements import Requirements, extract_requirements
from job_agent.cv.tailor import deterministic_tailoring
from tests.cv_samples import JD, base_cv


class _Case(unittest.TestCase):
    def setUp(self):
        self.base = parse_base_cv(base_cv())
        self.reqs = extract_requirements(JD, title="Backend Engineer",
                                        company="Acme Corp")
        self.cv = deterministic_tailoring(self.base, self.reqs)


class TestCvFiles(_Case):
    def test_markdown_has_the_sections(self):
        md = render_markdown(self.cv)
        for text in ("# Ada Example", "## Summary", "## Experience",
                     "## Skills", "## Education", "## Projects",
                     "## Certifications", "Acme Analytics"):
            self.assertIn(text, md)

    def test_text_is_plain(self):
        text = render_text(self.cv)
        self.assertIn("EXPERIENCE", text)
        self.assertIn("SKILLS", text)
        self.assertNotIn("#", text)
        self.assertNotIn("**", text)

    def test_docx_is_ats_safe_and_readable(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = render_docx(self.cv, Path(tmp) / "cv.docx")
            doc = Document(str(path))
        self.assertEqual(doc.tables, [])
        self.assertEqual(len(doc.inline_shapes), 0)
        text = "\n".join(p.text for p in doc.paragraphs)
        self.assertIn("EXPERIENCE", text)
        self.assertIn("Acme Analytics", text)
        self.assertIn(self.cv.experience[0].bullets[0].text, text)

    def test_education_dates_keep_their_separator(self):
        for text in (render_markdown(self.cv), render_text(self.cv)):
            self.assertIn("(2016 - 2020)", text)
        with tempfile.TemporaryDirectory() as tmp:
            doc = Document(str(render_docx(self.cv, Path(tmp) / "cv.docx")))
        docx_text = "\n".join(p.text for p in doc.paragraphs)
        self.assertIn("(2016 - 2020)", docx_text)

    def test_write_cv_returns_three_existing_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            files = write_cv(self.cv, tmp)
            self.assertEqual(set(files), {"md", "txt", "docx"})
            for path in files.values():
                self.assertTrue(Path(path).is_file(), path)


class TestCoverLetter(_Case):
    def test_letter_names_the_target(self):
        letter = build_cover_letter(self.base, self.reqs, self.cv)
        self.assertIn("Backend Engineer", letter)
        self.assertIn("Acme Corp", letter)
        self.assertIn("Ada Example", letter)

    def test_generated_letter_is_valid(self):
        letter = build_cover_letter(self.base, self.reqs, self.cv)
        self.assertEqual(
            validate_cover_letter(letter, self.base, self.reqs), [])

    def test_placeholders_are_found_and_rejected(self):
        self.assertEqual(find_placeholders("Dear [Company], {role}"),
                         ["[Company]", "{role}"])
        letter = "Dear [Company],\n\n" + "word " * 120
        problems = validate_cover_letter(letter, self.base, self.reqs)
        self.assertTrue(any("placeholder" in p for p in problems), problems)

    def test_invented_number_is_rejected(self):
        letter = ("Dear Hiring Manager,\n\nI saved 999 hours.\n\n"
                  + "word " * 90)
        problems = validate_cover_letter(letter, self.base, self.reqs)
        self.assertTrue(any("999" in p for p in problems), problems)

    def test_target_skill_is_not_a_licence_to_claim_it(self):
        reqs = Requirements(skills=["Kubernetes"], title="Backend Engineer",
                            company="Acme Corp")
        letter = ("Dear Hiring Manager,\n\n"
                  + "I am excited about this role. " * 14
                  + "I have deep Kubernetes experience.\n\n"
                    "Sincerely,\nAda Example\n")
        problems = validate_cover_letter(letter, self.base, reqs)
        self.assertTrue(any("Kubernetes" in p for p in problems), problems)

    def test_write_cover_letter_files(self):
        letter = build_cover_letter(self.base, self.reqs, self.cv)
        with tempfile.TemporaryDirectory() as tmp:
            files = write_cover_letter(letter, tmp)
            self.assertTrue(Path(files["txt"]).is_file())
            doc = Document(files["docx"])
        self.assertGreater(len(doc.paragraphs), 3)


if __name__ == "__main__":
    unittest.main()
