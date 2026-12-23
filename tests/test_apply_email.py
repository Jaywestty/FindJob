"""Email applications: subject/body, draft validation, .eml round trip."""
import tempfile
import unittest
from pathlib import Path

from job_agent.apply.email import (EmailDraftError, attachment_type,
                                  build_body, build_subject,
                                  extract_email_instructions, load_draft,
                                  open_in_mail_app, read_eml,
                                  summary_markdown, validate_email_draft,
                                  write_email_brief, write_eml)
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

    def test_body_names_only_the_attached_documents(self):
        body = build_body(self.base, self.reqs, self.cv, ["cv"])
        self.assertIn("my CV", body)
        self.assertNotIn("cover letter", body)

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


class TestInstructions(unittest.TestCase):
    def test_recipient_documents_and_subject(self):
        instructions = extract_email_instructions(
            'Send your CV and cover letter to jobs@acme.com with the '
            'subject "Backend Engineer - Ada Example".')
        self.assertEqual(instructions.to, "jobs@acme.com")
        self.assertEqual(instructions.subject,
                         "Backend Engineer - Ada Example")
        self.assertEqual(instructions.attachments(), ["cv", "cover_letter"])

    def test_cv_only_is_respected(self):
        instructions = extract_email_instructions(
            "Email your resume to hr@acme.com.")
        self.assertEqual(instructions.attachments(), ["cv"])

    def test_default_carries_both_documents(self):
        instructions = extract_email_instructions("Apply: jobs@acme.com")
        self.assertEqual(instructions.attachments(), ["cv", "cover_letter"])

    def test_cc_and_pdf_are_found(self):
        instructions = extract_email_instructions(
            "Send your CV as a PDF to jobs@acme.com, cc hr@acme.com.")
        self.assertEqual(instructions.cc, "hr@acme.com")
        self.assertTrue(instructions.wants_pdf)

    def test_subject_from_a_quoted_phrase(self):
        instructions = extract_email_instructions(
            'Use "Application - Backend Engineer" as the subject.')
        self.assertEqual(instructions.subject,
                         "Application - Backend Engineer")

    def test_explicit_addresses_win(self):
        instructions = extract_email_instructions("Send your CV.",
                                                  ["a@b.co"])
        self.assertEqual(instructions.to, "a@b.co")

    def test_instruction_lines_are_kept(self):
        instructions = extract_email_instructions(
            "Email your CV to jobs@acme.com. We are a friendly team.")
        self.assertTrue(any("jobs@acme.com" in note
                            for note in instructions.notes))


class TestBrief(_Case):
    def test_brief_lists_requests_and_files(self):
        instructions = extract_email_instructions(
            'Email your CV to jobs@acme.com with the subject '
            '"Backend Engineer".')
        with tempfile.TemporaryDirectory() as tmp:
            cv = Path(tmp) / "cv.docx"
            cv.write_bytes(b"x")
            path = write_email_brief(self.base, self.reqs, instructions,
                                     {"CV (docx)": cv},
                                     Path(tmp) / "email_brief.md")
            text = path.read_text(encoding="utf-8")
        self.assertIn("jobs@acme.com", text)
        self.assertIn("Backend Engineer", text)
        self.assertIn("cv.docx", text)
        self.assertIn("email_draft.yaml", text)


class TestValidateExtras(_Case):
    def test_to_must_come_from_the_posting(self):
        problems = validate_email_draft(
            "Application", "word " * 40, self.base, self.reqs,
            to="evil@example.com")
        self.assertTrue(any("not an address mentioned" in p
                            for p in problems), problems)

    def test_a_posting_address_passes(self):
        problems = validate_email_draft(
            "Application", "word " * 40, self.base, self.reqs,
            to="jobs@acmecorp.com")
        self.assertEqual(problems, [])

    def test_attach_kinds_are_checked(self):
        with tempfile.TemporaryDirectory() as tmp:
            cv = Path(tmp) / "cv.docx"
            cv.write_bytes(b"x")
            problems = validate_email_draft(
                "Application", "word " * 40, self.base, self.reqs,
                attach=["cv", "letter"], available={"cv": str(cv)})
        self.assertTrue(any("unknown kind" in p for p in problems), problems)


class TestOpen(unittest.TestCase):
    def test_injected_opener_is_used(self):
        with tempfile.TemporaryDirectory() as tmp:
            eml = Path(tmp) / "email.eml"
            eml.write_text("x", encoding="utf-8")
            seen = []
            how = open_in_mail_app(eml, opener=lambda p: seen.append(p)
                                   or "opened it")
        self.assertEqual(seen, [eml])
        self.assertEqual(how, "opened it")

    def test_missing_file_raises(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(FileNotFoundError):
                open_in_mail_app(Path(tmp) / "gone.eml",
                                 opener=lambda p: "x")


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

    def test_cc_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = write_eml("a@b.co", "S", "B", [], Path(tmp) / "e.eml",
                             cc="c@d.co")
            msg = read_eml(path)
        self.assertEqual(msg["Cc"], "c@d.co")

    def test_marked_unsent_so_the_mail_app_composes_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = write_eml("a@b.co", "S", "B", [], Path(tmp) / "e.eml")
            msg = read_eml(path)
        self.assertEqual(msg["X-Unsent"], "1")

    def test_summary_shows_cc(self):
        text = summary_markdown("a@b.co", "Hi", "Body", [], cc="c@d.co")
        self.assertIn("**Cc:** c@d.co", text)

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
