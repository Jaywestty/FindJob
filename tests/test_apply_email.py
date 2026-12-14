"""Email applications: subject/body, draft validation, .eml round trip."""
import tempfile
import unittest
from pathlib import Path

from job_agent.apply.email import (EmailDraftError, attachment_type,
                                  build_body, build_subject, load_draft,
                                  read_eml, summary_markdown,
                                  validate_email_draft, write_eml)
from job_agent.cv.base import parse_base_cv
from job_agent.cv.requirements import extract_requirements
from job_agent.cv.tailor import deterministic_tailoring
from tests.cv_samples import EMAIL_JD, base_cv


class _Case(unittest.TestCase):
    def setUp(self):
        self.base = parse_base_cv(base_cv())
        self.reqs = extract_requirements(EMAIL_JD, title="Backend Engineer",
                                         company="Acme Corp")
        self.cv = deterministic_tailoring(self.base, self.reqs)


class TestCompose(_Case):
    def test_subject_names_role_and_person(self):
        subject = build_subject(self.base, self.reqs)
        self.assertIn("Backend Engineer", subject)
        self.assertIn("Ada Example", subject)

    def test_subject_without_a_role(self):
        reqs = extract_requirements(EMAIL_JD)
        self.assertEqual(build_subject(self.base, reqs),
                         "Application - Ada Example")

    def test_body_names_company_and_contact(self):
        body = build_body(self.base, self.reqs, self.cv)
        self.assertIn("Acme Corp", body)
        self.assertIn("Dear Hiring Team", body)
        self.assertIn("Ada Example", body)
        self.assertIn("ada@example.com", body)

    def test_generated_draft_is_valid(self):
        subject = build_subject(self.base, self.reqs)
        body = build_body(self.base, self.reqs, self.cv)
        self.assertEqual(
            validate_email_draft(subject, body, self.base, self.reqs), [])

    def test_placeholders_are_rejected(self):
        problems = validate_email_draft(
            "[Role] application", "Dear [Name], " + "word " * 40,
            self.base, self.reqs)
        self.assertTrue(any("placeholder" in p for p in problems), problems)

    def test_invented_numbers_are_rejected(self):
        body = "Dear Hiring Team, " + "word " * 40 + " I saved 999 hours."
        problems = validate_email_draft("Application", body, self.base,
                                        self.reqs)
        self.assertTrue(any("999" in p for p in problems), problems)

    def test_unknown_skill_is_rejected(self):
        body = "Dear Hiring Team, " + "word " * 40 + " I use Kubernetes daily."
        problems = validate_email_draft("Application", body, self.base,
                                        self.reqs)
        self.assertTrue(any("Kubernetes" in p for p in problems), problems)

    def test_empty_subject_is_rejected(self):
        problems = validate_email_draft("", "word " * 40, self.base,
                                        self.reqs)
        self.assertTrue(any("subject" in p for p in problems))

    def test_too_long_subject_is_rejected(self):
        problems = validate_email_draft("x" * 150, "word " * 40, self.base,
                                        self.reqs)
        self.assertTrue(any("subject" in p for p in problems))


class TestEml(_Case):
    def test_round_trip_with_attachments(self):
        with tempfile.TemporaryDirectory() as tmp:
            cv = Path(tmp) / "cv.docx"
            cv.write_bytes(b"fake docx bytes")
            letter = Path(tmp) / "cover_letter.txt"
            letter.write_text("letter", encoding="utf-8")
            path = write_eml("jobs@acme.com", "Application", "Body text",
                             [cv, letter], Path(tmp) / "email.eml",
                             sender="ada@example.com")
            msg = read_eml(path)
        self.assertEqual(msg["To"], "jobs@acme.com")
        self.assertEqual(msg["From"], "ada@example.com")
        self.assertEqual(msg["Subject"], "Application")
        names = [part.get_filename() for part in msg.iter_attachments()]
        self.assertEqual(names, ["cv.docx", "cover_letter.txt"])
        body = msg.get_body(preferencelist=("plain",)).get_content()
        self.assertIn("Body text", body)

    def test_missing_attachments_are_skipped(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = write_eml("a@b.co", "S", "B",
                             [Path(tmp) / "gone.docx"],
                             Path(tmp) / "e.eml")
            msg = read_eml(path)
        self.assertEqual(list(msg.iter_attachments()), [])

    def test_attachment_types(self):
        self.assertEqual(attachment_type("cv.docx")[0], "application")
        self.assertEqual(attachment_type("cv.pdf"), ("application", "pdf"))
        self.assertEqual(attachment_type("cv.txt"), ("text", "plain"))

    def test_summary_markdown(self):
        text = summary_markdown("a@b.co", "Hi", "Body", ["cv.docx"],
                                "email.eml")
        self.assertIn("**To:** a@b.co", text)
        self.assertIn("cv.docx", text)
        self.assertIn("email.eml", text)


class TestDraftFile(unittest.TestCase):
    def test_missing_is_none(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(load_draft(Path(tmp) / "email_draft.yaml"))

    def test_broken_yaml_raises(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "email_draft.yaml"
            path.write_text("subject: [", encoding="utf-8")
            with self.assertRaises(EmailDraftError):
                load_draft(path)

    def test_non_mapping_raises(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "email_draft.yaml"
            path.write_text("- a\n- b\n", encoding="utf-8")
            with self.assertRaises(EmailDraftError):
                load_draft(path)


if __name__ == "__main__":
    unittest.main()
