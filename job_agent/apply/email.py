"""Email applications: draft the message and the .eml, hand the send to you.

The agent never sends mail. It builds a ready-to-send RFC 822 draft with the
tailored CV and cover letter attached, then opens it in your own mail client
so you check it and press send yourself. Credentials stay out of the tool and
the send decision stays with its owner.

Subject and body are deterministic by default; email_draft.yaml can replace
them (and override the recipient, cc or attachments), but they are checked
against the base CV and the posting first - no placeholders, no invented
numbers, no skills you do not have, no address the posting never mentioned.

The posting's own instructions ("send your CV in PDF to ...", "subject:
...") are extracted into EmailInstructions and written to email_brief.md, so
the draft follows what the recruiter asked for.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from dataclasses import asdict, dataclass, field
from email.message import EmailMessage
from email.utils import formatdate, make_msgid
from pathlib import Path
from typing import Any, Callable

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

_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_CC_RE = re.compile(
    r"\bcc[:\s]+([A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,})",
    re.IGNORECASE)
_SUBJECT_RES = (
    re.compile(
        r"subject(?:\s+line)?\s*[\"“'‘]([^\"”'’\n]{3,120})[\"”'’]",
        re.IGNORECASE),
    re.compile(
        r"subject(?:\s+line)?\s*(?:[:=-]|should\s+(?:read|be)|must\s+be|is)\s*"
        r"[\"“'‘]?([^\"”'’\n]{3,120})", re.IGNORECASE),
    re.compile(
        r"[\"“'‘]([^\"”'’\n]{3,120})[\"”'’]\s*(?:in|as|for)\s+the\s+subject",
        re.IGNORECASE),
)
_COVER_RE = re.compile(r"cover\s*letter", re.IGNORECASE)
_CV_RE = re.compile(r"\b(cv|resume|r[eé]sum[eé])\b", re.IGNORECASE)
_PDF_RE = re.compile(r"\bpdf\b", re.IGNORECASE)
_DOCUMENT_RE = re.compile(
    r"\b(cv|resume|r[eé]sum[eé]|cover\s*letter|application|document|file)s?\b",
    re.IGNORECASE)
_INSTRUCTION_RE = re.compile(
    r"\b(send|e-?mail|attach|subject|cc|apply|application)\b", re.IGNORECASE)

# Attachment kinds email_draft.yaml may ask for.
ATTACHMENT_KINDS = ("cv", "cover_letter")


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


# --------------------------------------------------------------------------
# What the posting asks the mail to look like
# --------------------------------------------------------------------------

@dataclass
class EmailInstructions:
    """The recruiter's requests for the application email, if any."""
    to: str = ""
    cc: str = ""
    subject: str = ""
    attach_cv: bool = True
    attach_cover_letter: bool = True
    wants_pdf: bool = False
    notes: list[str] = field(default_factory=list)

    def attachments(self) -> list[str]:
        """Attachment kinds to carry, in .eml order."""
        kinds = []
        if self.attach_cv:
            kinds.append("cv")
        if self.attach_cover_letter:
            kinds.append("cover_letter")
        return kinds

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _clean_subject(value: str) -> str:
    value = (value or "").strip().strip("\"'“”‘’").strip()
    low = value.lower()
    for separator in (". ", " - please", " and attach", " and send"):
        if separator in low:
            value = value[:low.index(separator)]
            low = value.lower()
    return value.strip(" .,;:-")[:MAX_SUBJECT]


def extract_email_instructions(
        description: str,
        emails: list[str] | None = None) -> EmailInstructions:
    """Pull the email-application requests out of a posting.

    ``emails`` is the address list already extracted for the posting; when
    omitted it is read from the description. This is deterministic text
    parsing on purpose: the same posting always yields the same draft
    settings, and the brief shows a person what was inferred.
    """
    text = description or ""
    found = list(dict.fromkeys(
        m.strip(".,;:()<>") for m in _EMAIL_RE.findall(text)))
    if emails:
        found = list(dict.fromkeys([*emails, *found]))
    to = found[0] if found else ""

    cc_match = _CC_RE.search(text)
    cc = cc_match.group(1) if cc_match else ""
    if cc.lower() == to.lower():
        cc = ""

    subject = ""
    for pattern in _SUBJECT_RES:
        match = pattern.search(text)
        if match:
            subject = _clean_subject(match.group(1))
            if subject:
                break

    mentions_cover = bool(_COVER_RE.search(text))
    mentions_cv = bool(_CV_RE.search(text))
    if mentions_cover or mentions_cv:
        attach_cv, attach_cover = mentions_cv, mentions_cover
    else:
        attach_cv = attach_cover = True

    wants_pdf = any(
        _PDF_RE.search(line) and _DOCUMENT_RE.search(line)
        for line in text.splitlines())

    notes: list[str] = []
    for line in text.splitlines():
        cleaned = re.sub(r"\s+", " ", line).strip(" -•*")
        if not cleaned or cleaned in notes:
            continue
        if _INSTRUCTION_RE.search(cleaned) and (
                _EMAIL_RE.search(cleaned) or _DOCUMENT_RE.search(cleaned)
                or _SUBJECT_RES[0].search(cleaned)):
            notes.append(cleaned[:240])
    return EmailInstructions(
        to=to, cc=cc, subject=subject, attach_cv=attach_cv,
        attach_cover_letter=attach_cover, wants_pdf=wants_pdf,
        notes=notes[:8])


# --------------------------------------------------------------------------
# The brief the agent (or a person) fills in
# --------------------------------------------------------------------------

_BRIEF_SCHEMA = """```yaml
# email_draft.yaml - every field is optional
to: jobs@acmecorp.com        # must be an address mentioned in the posting
cc: ""                      # optional, same rule
subject: "Application: Backend Engineer - Ada Example"
body: |
  Dear Hiring Team,
  ...
attach: [cv, cover_letter]  # subset of: cv, cover_letter
```"""


def write_email_brief(base: BaseCV, reqs: Requirements,
                      instructions: EmailInstructions,
                      files: dict[str, str | Path],
                      path: str | Path) -> Path:
    """Write email_brief.md: what the recruiter asked for, what exists.

    ``files`` maps a readable label ("CV (docx)") to the artifact path, so the
    brief lists exactly what can be attached.
    """
    lines = ["# Email application brief", "",
             f"Target: **{reqs.title or 'the role'}**"
             + (f" at **{reqs.company}**" if reqs.company else ""), ""]
    lines += ["## What the posting asks for", ""]
    lines.append(f"- Recipient: {instructions.to or 'not stated'}")
    if instructions.cc:
        lines.append(f"- CC: {instructions.cc}")
    lines.append(f"- Subject: {instructions.subject or 'not stated'}")
    documents = ", ".join(instructions.attachments()) or "none detected"
    lines.append(f"- Documents: {documents}")
    if instructions.wants_pdf:
        lines.append("- Format: PDF requested - this run renders DOCX/TXT "
                     "only, convert before sending.")
    if instructions.notes:
        lines += ["", "Lines from the posting about the application:", ""]
        lines += [f"> {note}" for note in instructions.notes]

    lines += ["", "## Files ready in this run", ""]
    lines += [f"- {label}: `{p}`" for label, p in files.items()
              if p and Path(str(p)).is_file()]

    lines += ["", "## Optional draft: email_draft.yaml", "", _BRIEF_SCHEMA,
              "", "## Rules", "",
              "- Only addresses that appear in the posting.",
              "- No placeholders, no invented numbers or skills; the body is "
              "checked against your base CV.",
              "- Keep the body between "
              f"{MIN_BODY_WORDS} and {MAX_BODY_WORDS} words.",
              "- Attach only files that exist in this run.", ""]
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("\n".join(lines), encoding="utf-8")
    return target


# --------------------------------------------------------------------------
# Compose
# --------------------------------------------------------------------------

def build_subject(base: BaseCV, reqs: Requirements) -> str:
    name = base.contact.name
    return (f"Application: {reqs.title} - {name}" if reqs.title
            else f"Application - {name}")[:MAX_SUBJECT]


def build_body(base: BaseCV, reqs: Requirements,
               tailored: TailoredCV,
               documents: list[str] | None = None) -> str:
    """Short email: who you are, what is attached, how to reach you."""
    role = reqs.title or "the role"
    company = reqs.company or tailored.target_company
    opening = (f"I am applying for the {role} role"
               + (f" at {company}" if company else "") + ".")
    if base.summary:
        opening += f" {base.summary}"
    matched = base.skill_matches(" ".join(reqs.terms()))
    kinds = ["cv", "cover_letter"] if documents is None else documents
    labels = [label for kind, label in
              (("cv", "CV"), ("cover_letter", "cover letter"))
              if kind in kinds]
    if labels:
        attached = (f"Attached {'is' if len(labels) == 1 else 'are'} my "
                    f"{' and '.join(labels)}, tailored to the posting.")
    else:
        attached = "My application documents are attached, tailored to the posting."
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
                         reqs: Requirements, *,
                         to: str = "", cc: str = "",
                         attach: list[str] | None = None,
                         available: dict[str, str | None] | None = None,
                         subject_numbers: set[str] | None = None
                         ) -> list[str]:
    """Every way the draft could be unusable or untrue (empty when fine).

    ``subject_numbers`` are numbers a subject may legitimately quote from the
    posting (a reference id); the body is always held to the base CV alone.
    """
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
    invented = ((numbers_in(subject) - base.numbers()
                 - (subject_numbers or set()))
                | (numbers_in(body) - base.numbers()))
    if invented:
        problems.append("invents number(s): " + ", ".join(sorted(invented)))
    target_skills = {skill.lower() for skill in reqs.skills}
    unknown = [name for name, _count in count_skills(body)
               if not base.knows_skill(name)
               and name.lower() not in target_skills]
    if unknown:
        problems.append("mentions skill(s) not in your base CV: "
                        + ", ".join(unknown))

    allowed = {address.lower() for address in reqs.emails}
    for where, value in (("to", to), ("cc", cc)):
        value = (value or "").strip()
        if not value:
            continue
        if not _EMAIL_RE.fullmatch(value):
            problems.append(f"{where}: {value!r} is not an email address")
        elif allowed and value.lower() not in allowed:
            problems.append(f"{where}: {value} is not an address mentioned "
                            "in the posting")

    if attach is not None:
        bad = [kind for kind in attach if kind not in ATTACHMENT_KINDS]
        if bad:
            problems.append("attach: unknown kind(s) " + ", ".join(bad)
                            + f"; use {', '.join(ATTACHMENT_KINDS)}")
        if len(set(attach)) != len(attach):
            problems.append("attach: a kind is listed twice")
        if available is not None:
            missing = [kind for kind in attach
                       if kind in ATTACHMENT_KINDS
                       and not (available.get(kind)
                                and Path(str(available[kind])).is_file())]
            if missing:
                problems.append("attach: no file for "
                                + ", ".join(missing))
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
              sender: str = "", cc: str = "") -> Path:
    """Write a mail-client-ready .eml with the documents attached."""
    msg = EmailMessage()
    if to:
        msg["To"] = to
    if cc:
        msg["Cc"] = cc
    if sender:
        msg["From"] = sender
    msg["Subject"] = subject
    msg["Date"] = formatdate(localtime=True)
    msg["Message-ID"] = make_msgid()
    # Outlook (and Windows Mail) only open a .eml as an editable, sendable
    # draft when it is marked unsent; without this it shows read-only.
    msg["X-Unsent"] = "1"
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
                     eml_path: str = "", cc: str = "") -> str:
    """A quick human review file next to the .eml."""
    lines = ["# Email draft", "", f"**To:** {to}"]
    if cc:
        lines.append(f"**Cc:** {cc}")
    lines += [f"**Subject:** {subject}", ""]
    if attachments:
        lines.append("**Attachments:** "
                     + ", ".join(Path(a).name for a in attachments))
    if eml_path:
        lines.append(f"**Ready to send:** `{eml_path}`")
    lines += ["", "## Body", "", body.rstrip(), ""]
    return "\n".join(lines)


# --------------------------------------------------------------------------
# Open the draft in the person's mail app (never send it)
# --------------------------------------------------------------------------

MailOpener = Callable[[Path], str]


def _system_opener(path: Path) -> str:
    """Open the .eml with the OS default mail app: Outlook on Windows."""
    if sys.platform.startswith("win"):
        os.startfile(str(path))  # type: ignore[attr-defined]
        return f"opened {path.name} in your default mail app"
    if sys.platform == "darwin":
        subprocess.Popen(["open", str(path)])
        return f"opened {path.name} with `open`"
    opener = shutil.which("xdg-open")
    if not opener:
        raise RuntimeError(
            "no mail opener found; open the .eml file yourself")
    subprocess.Popen([opener, str(path)])
    return f"opened {path.name} with `xdg-open`"


def open_in_mail_app(path: str | Path,
                     opener: MailOpener | None = None) -> str:
    """Open a drafted .eml in the mail app, ready for the person to send.

    Returns a one-line description of what happened. ``opener`` is injected
    by tests so no mail client is ever launched from the suite.
    """
    p = Path(path)
    if not p.is_file():
        raise FileNotFoundError(f"{p} does not exist")
    return (opener or _system_opener)(p)
