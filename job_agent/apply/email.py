"""Email applications: draft the message and the .eml, let the person send.

The agent never sends mail. It builds a ready-to-send RFC 822 draft with the
tailored CV and cover letter attached, so you open it in your own mail
client, check it, and press send. Credentials stay out of the tool and the
send decision stays with its owner.

Subject and body are deterministic by default; email_draft.yaml can replace
them, but it is checked against the base CV first - no placeholders, no
invented numbers, no skills you do not have.
"""
from __future__ import annotations

from email.message import EmailMessage
from email.utils import formatdate, make_msgid
from pathlib import Path
from typing import Any

import yaml

from job_profile.analyze import count_skills

from ..cv.base import BaseCV, numbers_in
from ..cv.cover import find_placeholders
from ..cv.requirements import Requirements
from ..cv.tailor import TailoredCV

MAX_SUBJECT = 120
MIN_BODY_WORDS = 30
MAX_BODY_WORDS = 200

_DOCX = ("application",
         "vnd.openxmlformats-officedocument.wordprocessingml.document")


class EmailDraftError(ValueError):
    """email_draft.yaml is unreadable or the wrong shape."""


def attachment_type(path: str | Path) -> tuple[str, str]:
    """(maintype, subtype) for a CV artifact, by extension."""
    suffix = Path(path).suffix.lower()
    if suffix == ".docx":
        return _DOCX
    if suffix == ".pdf":
        return ("application", "pdf")
    return ("text", "plain")


def build_subject(base: BaseCV, reqs: Requirements) -> str:
    name = base.contact.name
    return (f"Application: {reqs.title} - {name}" if reqs.title
            else f"Application - {name}")[:MAX_SUBJECT]


def build_body(base: BaseCV, reqs: Requirements,
               tailored: TailoredCV) -> str:
    """Short email: who you are, what is attached, how to reach you."""
    role = reqs.title or "the role"
    company = reqs.company or tailored.target_company
    opening = (f"I am applying for the {role} role"
               + (f" at {company}" if company else "") + ".")
    if base.summary:
        opening += f" {base.summary}"
    matched = base.skill_matches(" ".join(reqs.terms()))
    attached = ("Attached are my CV and cover letter, tailored to the "
                "posting.")
    if matched:
        attached += f" My recent work centres on {', '.join(matched[:4])}."

    lines = ["Dear Hiring Team,", "", opening, "", attached, "",
             "Thank you for your time,", base.contact.name]
    contact = " | ".join(x for x in [base.contact.email, base.contact.phone]
                         if x)
    if contact:
        lines.append(contact)
    return "\n".join(lines) + "\n"


def validate_email_draft(subject: str, body: str, base: BaseCV,
                         reqs: Requirements) -> list[str]:
    """Every way the draft could be unusable or untrue (empty when fine)."""
    problems: list[str] = []
    subject = (subject or "").strip()
    body = (body or "").strip()
    if not subject:
        problems.append("subject is empty")
    elif len(subject) > MAX_SUBJECT:
        problems.append(f"subject is {len(subject)} characters; keep it "
                        f"under {MAX_SUBJECT}")
    placeholders = find_placeholders(subject) + find_placeholders(body)
    if placeholders:
        problems.append("unresolved placeholder(s): "
                        + ", ".join(dict.fromkeys(placeholders)))
    words = len(body.split())
    if not MIN_BODY_WORDS <= words <= MAX_BODY_WORDS:
        problems.append(f"body is {words} words; aim for "
                        f"{MIN_BODY_WORDS}-{MAX_BODY_WORDS}")
    invented = numbers_in(subject + "\n" + body) - base.numbers()
    if invented:
        problems.append("invents number(s): " + ", ".join(sorted(invented)))
    target_skills = {skill.lower() for skill in reqs.skills}
    unknown = [name for name, _count in count_skills(body)
               if not base.knows_skill(name)
               and name.lower() not in target_skills]
    if unknown:
        problems.append("mentions skill(s) not in your base CV: "
                        + ", ".join(unknown))
    return problems


def load_draft(path: str | Path) -> dict[str, Any] | None:
    """Read email_draft.yaml; None when it does not exist (the normal case)."""
    p = Path(path)
    if not p.is_file():
        return None
    try:
        raw = yaml.safe_load(p.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise EmailDraftError(f"{p.name} is not valid YAML: {exc}") from exc
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise EmailDraftError(f"{p.name} must be a mapping with subject/body")
    return raw


def write_eml(to: str, subject: str, body: str,
              attachments: list[str | Path], out_path: str | Path,
              sender: str = "") -> Path:
    """Write a mail-client-ready .eml with the documents attached."""
    msg = EmailMessage()
    if to:
        msg["To"] = to
    if sender:
        msg["From"] = sender
    msg["Subject"] = subject
    msg["Date"] = formatdate(localtime=True)
    msg["Message-ID"] = make_msgid()
    msg.set_content(body)
    for path in attachments:
        p = Path(path)
        if not p.is_file():
            continue
        maintype, subtype = attachment_type(p)
        msg.add_attachment(p.read_bytes(), maintype=maintype, subtype=subtype,
                           filename=p.name)
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(msg.as_bytes())
    return out


def read_eml(path: str | Path) -> EmailMessage:
    """Parse a written .eml back, for validation."""
    from email import policy
    from email.parser import BytesParser

    return BytesParser(policy=policy.default).parsebytes(
        Path(path).read_bytes())


def summary_markdown(to: str, subject: str, body: str,
                     attachments: list[str | Path],
                     eml_path: str = "") -> str:
    """A quick human review file next to the .eml."""
    lines = ["# Email draft", "", f"**To:** {to}",
             f"**Subject:** {subject}", ""]
    if attachments:
        lines.append("**Attachments:** "
                     + ", ".join(Path(a).name for a in attachments))
    if eml_path:
        lines.append(f"**Ready to send:** `{eml_path}`")
    lines += ["", "## Body", "", body.rstrip(), ""]
    return "\n".join(lines)
