"""Machine-checkable ATS and recruiter-readability rules.

The check runs on the resolved CV and on the DOCX actually written, so it
judges what would be sent, not what we meant to send. Hard structure
problems are errors and stop the run; advice and keyword coverage are
warnings, because honesty beats keyword stuffing - a missing skill has to be
learned, not invented.
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from .requirements import Requirements
from .tailor import TailoredCV

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

# Clichés that waste a recruiter's six seconds.
_BANNED = ("references available", "team player", "hard worker",
           "responsible for", "think outside the box", "detail-oriented")

MAX_WORDS = 1200
RECOMMENDED_WORDS = 900


@dataclass
class Check:
    name: str
    ok: bool
    severity: str  # "error" | "warning"
    detail: str = ""


@dataclass
class ATSReport:
    score: int
    checks: list[Check]
    covered: list[str] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)
    coverage: float = 100.0
    word_count: int = 0

    @property
    def errors(self) -> list[str]:
        return [c.detail for c in self.checks
                if not c.ok and c.severity == "error"]

    @property
    def warnings(self) -> list[str]:
        return [c.detail for c in self.checks
                if not c.ok and c.severity == "warning"]

    @property
    def passed(self) -> bool:
        return not self.errors

    def to_dict(self) -> dict[str, Any]:
        return {
            "score": self.score,
            "passed": self.passed,
            "word_count": self.word_count,
            "coverage": {"percent": self.coverage, "covered": self.covered,
                         "missing": self.missing},
            "errors": self.errors,
            "warnings": self.warnings,
            "checks": [asdict(c) for c in self.checks],
        }


def _check_docx(path: Path) -> list[Check]:
    """Structural checks on the file itself: parsers choke on layout objects."""
    from docx import Document

    if not path.is_file():
        return [Check("docx.file", False, "error",
                      f"{path.name} was not written")]
    doc = Document(str(path))
    text = "\n".join(p.text for p in doc.paragraphs)
    checks = [
        Check("docx.tables", not doc.tables, "error",
              f"{len(doc.tables)} table(s): ATS parsers often lose them"),
        Check("docx.images", not doc.inline_shapes, "error",
              f"{len(doc.inline_shapes)} image(s): drop the photo and logos"),
        Check("docx.text", len(text.split()) > 80, "error",
              "Almost no text in the DOCX; is it a scanned image?"),
    ]
    lower = text.lower()
    for section in ("experience", "education", "skills"):
        checks.append(Check(
            f"docx.section.{section}", section in lower, "warning",
            f"No {section!r} heading found"))
    return checks


def check_ats(cv: TailoredCV, reqs: Requirements,
              docx_path: str | Path | None = None,
              aliases: dict[str, list[str]] | None = None) -> ATSReport:
    """Run every rule and return the scored report.

    aliases maps a requirement term to its alternative spellings (for
    example PostgreSQL -> postgres) so coverage does not punish a CV for
    using the short form.
    """
    checks: list[Check] = []

    def add(name: str, ok: Any, detail: str,
            severity: str = "error") -> None:
        checks.append(Check(name, bool(ok), severity, "" if ok else detail))

    contact = cv.contact
    add("contact.name", contact.name.strip(), "Add your name")
    add("contact.email", _EMAIL_RE.match(contact.email.strip()),
        f"Email {contact.email!r} is missing or invalid")
    add("contact.phone", contact.phone.strip(), "No phone number",
        "warning")
    add("contact.location", contact.location.strip(), "No location",
        "warning")
    add("contact.links", contact.links, "No LinkedIn or GitHub links",
        "warning")

    add("headline", cv.headline.strip(), "Add a headline", "warning")
    add("summary", cv.summary.strip(), "Add a short summary", "warning")
    if len(cv.summary) > 600:
        add("summary.length", False,
            f"Summary is {len(cv.summary)} characters; keep it under 600",
            "warning")

    add("experience", cv.experience, "No experience entries")
    total_bullets = sum(len(role.bullets) for role in cv.experience)
    add("experience.bullets", total_bullets, "No achievement bullets")
    if total_bullets > 24:
        add("experience.bullets.count", False,
            f"{total_bullets} bullets is too many; keep the strongest ~16",
            "warning")
    for role in cv.experience:
        label = role.title or role.role_id
        add(f"role.{role.role_id}.bullets", role.bullets,
            f"{label}: no bullets")
        add(f"role.{role.role_id}.start", role.start.strip(),
            f"{label}: no start date")
        add(f"role.{role.role_id}.end", role.end.strip(),
            f"{label}: no end date")
        for bullet in role.bullets:
            length = len(bullet.text)
            add(f"bullet.{bullet.source_id}.length", 25 <= length <= 300,
                f"{bullet.source_id}: {length} characters; aim for 25-300",
                "warning")

    add("skills", any(group.items for group in cv.skills),
        "No skills section")
    add("education", cv.education, "No education section", "warning")

    text = cv.plain_text()
    lower = text.lower()
    for phrase in _BANNED:
        add(f"phrase.{phrase.replace(' ', '-')}", phrase not in lower,
            f"Drop {phrase!r}: it says nothing", "warning")

    words = len(text.split())
    add("length.pages", words <= MAX_WORDS,
        f"{words} words is over two pages; cut it down")
    if words > RECOMMENDED_WORDS:
        add("length.recommended", False,
            f"{words} words; one to two pages reads better", "warning")

    if docx_path is not None:
        checks.extend(_check_docx(Path(docx_path)))

    covered: list[str] = []
    missing: list[str] = []
    for term in reqs.terms():
        spellings = (aliases or {}).get(term) or [term]
        if mentions_any(text, spellings):
            covered.append(term)
        else:
            missing.append(term)
    terms = reqs.terms()
    coverage = round(100 * len(covered) / len(terms), 1) if terms else 100.0

    errors = sum(1 for c in checks if not c.ok and c.severity == "error")
    warnings = sum(1 for c in checks if not c.ok and c.severity == "warning")
    return ATSReport(score=max(0, 100 - 10 * errors - 2 * warnings),
                     checks=checks, covered=covered, missing=missing,
                     coverage=coverage, word_count=words)


def mentions_any(text: str, spellings: list[str]) -> bool:
    """True when any spelling appears as a whole token (see base.mentions)."""
    from .base import mentions

    return any(mentions(text, spelling) for spelling in spellings)
