"""Cover letter from base facts, with an optional LLM draft.

Same rule as the CV: the letter may only claim what base_cv.yaml proves.
The deterministic template works on its own; cover_letter.md in the run
folder can replace it, but it is rejected if it leaves placeholders or
invents numbers or skills.
"""
from __future__ import annotations

import re
from pathlib import Path

from docx import Document
from docx.shared import Inches, Pt

from .base import BaseCV, Bullet, claim_problems, mentions
from .requirements import Requirements
from .tailor import TailoredCV

MIN_WORDS = 80
MAX_WORDS = 350

_PLACEHOLDER_RE = re.compile(
    r"\{[^}\n]*\}|\[[^\]\n]{1,40}\]|\bTODO\b|\bLorem ipsum\b|\bXX+\b",
    re.IGNORECASE)


def find_placeholders(text: str) -> list[str]:
    """Template leftovers that must never reach a recruiter."""
    return [m.group(0) for m in _PLACEHOLDER_RE.finditer(text or "")]


def _first_person(text: str) -> str:
    """Turn a CV bullet into a sentence that starts from 'I'.

    Acronyms and non-letter starts are not forced into a verb: "SQL queries..."
    becomes "One example: SQL queries..." instead of "I SQL queries...".
    """
    text = (text or "").strip().rstrip(".")
    if not text:
        return ""
    first = text.split()[0]
    if not text[0].isalpha() or (first.isupper() and len(first) > 1):
        return f"One example: {text}."
    return f"I {text[0].lower() + text[1:]}."


def _best_bullet(role, terms: list[str]) -> Bullet:
    return max(role.bullets,
               key=lambda b: sum(1 for t in terms if mentions(b.text, t)))


def build_cover_letter(base: BaseCV, reqs: Requirements,
                       tailored: TailoredCV) -> str:
    """A short, honest letter built only from base-CV material."""
    contact = base.contact
    role = base.experience[0] if base.experience else None
    matched = base.skill_matches(" ".join(reqs.terms()))
    target_role = reqs.title or tailored.target_title or "the role"
    company = reqs.company or tailored.target_company

    paragraphs = ["Dear Hiring Manager,", ""]
    opening = (f"I am applying for the {target_role} role"
               + (f" at {company}" if company else "") + ".")
    paragraphs += [f"{opening} {base.summary}" if base.summary else opening, ""]

    if role and role.bullets:
        best = _best_bullet(role, reqs.terms())
        second = next((b for b in role.bullets if b is not best), None)
        story = (f"In my most recent role as {role.title} at {role.company}, "
                 f"{_first_person(best.text)}")
        if second:
            story += f" {_first_person(second.text)}"
        paragraphs += [story, ""]

    if matched:
        paragraphs += [
            f"What I would bring to {company or 'your team'}: "
            f"{', '.join(matched[:5])}.", ""]
    else:
        paragraphs += [
            f"I would welcome the chance to bring that experience to "
            f"{company or 'your team'}.", ""]

    paragraphs += ["Thank you for your time and consideration.", "",
                   "Sincerely,", contact.name]
    line = " | ".join(x for x in [contact.email, contact.phone] if x)
    if line:
        paragraphs.append(line)
    return "\n".join(paragraphs).strip() + "\n"


def validate_cover_letter(text: str, base: BaseCV,
                          reqs: Requirements | None = None) -> list[str]:
    """Every way the letter could be wrong or untrue (empty when fine)."""
    problems: list[str] = []
    words = len(text.split())
    if words < MIN_WORDS:
        problems.append(f"letter is {words} words; aim for "
                        f"{MIN_WORDS}-{MAX_WORDS}")
    if words > MAX_WORDS:
        problems.append(f"letter is {words} words; keep it under {MAX_WORDS}")
    placeholders = find_placeholders(text)
    if placeholders:
        problems.append("unresolved placeholder(s): "
                        + ", ".join(placeholders))
    # Remove the target job title before scanning skills: naming the role
    # ("Kubernetes Engineer") is not the same claim as having the skill.
    scan = text
    if reqs and reqs.title:
        scan = re.sub(re.escape(reqs.title), " ", scan, flags=re.IGNORECASE)
    problems += claim_problems(
        "letter", scan, base,
        extra_organizations=(reqs.company if reqs else "",))
    return problems


def render_cover_docx(text: str, path: str | Path) -> Path:
    doc = Document()
    section = doc.sections[0]
    section.top_margin = Inches(1)
    section.bottom_margin = Inches(1)
    section.left_margin = Inches(1)
    section.right_margin = Inches(1)
    normal = doc.styles["Normal"]
    normal.font.name = "Calibri"
    normal.font.size = Pt(11)
    normal.paragraph_format.space_after = Pt(8)
    for block in (text or "").split("\n\n"):
        block = block.strip("\n")
        if block:
            doc.add_paragraph(block)
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(out))
    return out


def _cover_stem(name: str | None) -> str:
    """The cover letter file stem, e.g. "Fadairo Oluwajuwon Cover Letter"."""
    clean = re.sub(r"[^\w\- ]+", "", name or "")
    clean = re.sub(r"\s+", " ", clean).strip()
    return f"{clean} Cover Letter" if clean else "cover_letter"


def write_cover_letter(text: str, out_dir: str | Path,
                       name: str | None = None) -> dict[str, str]:
    """Write the cover letter as text and DOCX, named after the person."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    stem = _cover_stem(name)
    txt = out / f"{stem}.txt"
    txt.write_text(text, encoding="utf-8")
    docx = render_cover_docx(text, out / f"{stem}.docx")
    return {"txt": str(txt), "docx": str(docx)}
