"""Turn a job description into the checklist a CV is tailored against.

Deterministic and local: it reuses the shared skill vocabulary from
onboarding, so "the posting asks for Python" means the same thing here as
in the match score. The result is a JSON-friendly dataclass saved as
requirements.json in the run folder, where tailoring and the ATS check
both read it.
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from typing import Any

from job_profile.analyze import count_skills

_YEARS_RE = re.compile(
    r"(\d{1,2})\s*(?:\+|plus)?\s*(?:-|–|to)?\s*\d{0,2}\s*\+?\s*years?",
    re.IGNORECASE)
_MUST_RE = re.compile(
    r"\b(must|required|requirements?|proficien|experience (?:with|in)|"
    r"you have|strong (?:knowledge|experience)|familiar|years?)\b",
    re.IGNORECASE)
_BULLET_RE = re.compile(r"^\s*(?:[-*•–]|\d+[.)])\s+(.*\S)\s*$")
_WS_RE = re.compile(r"\s+")
_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")

# Title words that say nothing about the role itself.
_STOPWORDS = {
    "a", "an", "and", "at", "for", "full", "in", "job", "of", "on", "or",
    "opportunity", "remote", "the", "to", "with",
}
_REQUIREMENT_HEADINGS = ("requirement", "qualification", "must have", "you have",
                         "what we")
_RESPONSIBILITY_HEADINGS = ("responsib", "dut", "what you", "the role",
                            "day to day")


@dataclass
class Requirements:
    """What one posting asks for, in the terms the CV is checked against."""
    title: str = ""
    company: str = ""
    skills: list[str] = field(default_factory=list)
    keywords: list[str] = field(default_factory=list)
    years_required: int | None = None
    must_have: list[str] = field(default_factory=list)
    responsibilities: list[str] = field(default_factory=list)
    # Application addresses found in the posting, first one is the recipient.
    emails: list[str] = field(default_factory=list)

    def terms(self) -> list[str]:
        """Everything worth covering in the CV, deduplicated, skills first."""
        return list(dict.fromkeys([*self.skills, *self.keywords]))

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "Requirements":
        if not isinstance(raw, dict):
            raise ValueError("requirements must be a mapping")
        years = raw.get("years_required")
        return cls(
            title=str(raw.get("title") or ""),
            company=str(raw.get("company") or ""),
            skills=[str(x) for x in raw.get("skills") or []],
            keywords=[str(x) for x in raw.get("keywords") or []],
            years_required=int(years) if years is not None else None,
            must_have=[str(x) for x in raw.get("must_have") or []],
            responsibilities=[str(x) for x in raw.get("responsibilities") or []],
            emails=[str(x) for x in raw.get("emails") or []],
        )


def _clean_line(line: str) -> str:
    match = _BULLET_RE.match(line)
    text = match.group(1) if match else line
    return _WS_RE.sub(" ", text).strip()[:300]


def _years_required(text: str) -> int | None:
    found = {int(m.group(1)) for m in _YEARS_RE.finditer(text)
             if 0 < int(m.group(1)) <= 20}
    return max(found) if found else None


def _section_heading(line: str) -> str | None:
    """'Requirements:' -> 'requirements' (a heading, not content)."""
    stripped = line.strip()
    if not stripped.endswith(":") or len(stripped.split()) > 6:
        return None
    return stripped.rstrip(":").strip().lower()


def extract_requirements(description: str, title: str = "",
                         company: str = "") -> Requirements:
    """Parse a posting into skills, keywords, years, must-haves and duties."""
    description = (description or "").strip()
    skills = [name for name, _count in count_skills(description)]
    title_tokens = [
        token for token in re.findall(r"[a-z][a-z0-9+#.]*", title.lower())
        if token not in _STOPWORDS and len(token) > 1
    ]
    keywords = list(dict.fromkeys([s.lower() for s in skills] + title_tokens))

    must_have: list[str] = []
    responsibilities: list[str] = []
    section = ""
    for line in description.splitlines():
        if not line.strip():
            continue
        heading = _section_heading(line)
        if heading is not None:
            section = heading
            continue
        in_requirements = any(k in section for k in _REQUIREMENT_HEADINGS)
        in_responsibilities = any(k in section
                                  for k in _RESPONSIBILITY_HEADINGS)
        if _MUST_RE.search(line) or in_requirements:
            cleaned = _clean_line(line)
            if cleaned and cleaned not in must_have:
                must_have.append(cleaned)
        if _BULLET_RE.match(line) and not in_requirements:
            if in_responsibilities or (not section and not _MUST_RE.search(line)):
                cleaned = _clean_line(line)
                if cleaned and cleaned not in responsibilities:
                    responsibilities.append(cleaned)

    return Requirements(
        title=(title or "").strip(),
        company=(company or "").strip(),
        skills=skills,
        keywords=keywords,
        years_required=_years_required(description),
        must_have=must_have[:12],
        responsibilities=responsibilities[:15],
        emails=list(dict.fromkeys(
            m.strip(".,;:()<>") for m in _EMAIL_RE.findall(description))),
    )
