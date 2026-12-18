"""Render a resolved TailoredCV to ATS-safe files.

Markdown and plain text are always written; the DOCX uses a single column,
standard headings, no tables, no text boxes, no images and no header or
footer - the things that make a parser lose your experience. PDF is
deliberately left to the browser (the web app can print an HTML preview),
so this phase adds no converter dependency.
"""
from __future__ import annotations

import re
from pathlib import Path

from docx import Document
from docx.shared import Inches, Pt

from .tailor import TailoredCV


def _contact_line(cv: TailoredCV) -> str:
    c = cv.contact
    return " | ".join(x for x in [c.email, c.phone, c.location, *c.links] if x)


def _dates(role) -> str:
    return " - ".join(x for x in (role.start, role.end) if x)


def render_markdown(cv: TailoredCV) -> str:
    lines = [f"# {cv.contact.name}"]
    contact = _contact_line(cv)
    if contact:
        lines.append(contact)
    if cv.headline:
        lines += ["", f"**{cv.headline}**"]
    if cv.summary:
        lines += ["", "## Summary", "", cv.summary]
    if cv.experience:
        lines += ["", "## Experience"]
        for role in cv.experience:
            lines += ["", f"### {role.title} - {role.company}"]
            meta = " | ".join(x for x in [role.location, _dates(role)] if x)
            if meta:
                lines.append(f"*{meta}*")
            lines += [f"- {b.text}" for b in role.bullets]
    if cv.skills:
        lines += ["", "## Skills", ""]
        lines += [f"- **{g.group}:** {', '.join(g.items)}"
                  for g in cv.skills if g.items]
    if cv.education:
        lines += ["", "## Education"]
        for edu in cv.education:
            name = " - ".join(x for x in [edu.degree, edu.school] if x)
            dates = " - ".join(x for x in [edu.start, edu.end] if x)
            lines.append(f"- {name}" + (f" ({dates})" if dates else ""))
            if edu.detail:
                lines.append(f"  {edu.detail}")
    if cv.projects:
        lines += ["", "## Projects"]
        for project in cv.projects:
            lines += ["", f"### {project.name}"]
            lines += [f"- {b.text}" for b in project.bullets]
    if cv.certifications:
        lines += ["", "## Certifications", ""]
        lines += [f"- {cert}" for cert in cv.certifications]
    return "\n".join(lines).strip() + "\n"


def render_text(cv: TailoredCV) -> str:
    """Plain text: what an ATS reads. No markdown, no decoration."""
    lines = [cv.contact.name.upper()]
    contact = _contact_line(cv)
    if contact:
        lines.append(contact)
    if cv.headline:
        lines += ["", cv.headline]
    if cv.summary:
        lines += ["", "SUMMARY", cv.summary]
    if cv.experience:
        lines += ["", "EXPERIENCE"]
        for role in cv.experience:
            lines += ["", f"{role.title} - {role.company}"]
            meta = " | ".join(x for x in [role.location, _dates(role)] if x)
            if meta:
                lines.append(meta)
            lines += [f"- {b.text}" for b in role.bullets]
    if cv.skills:
        lines += ["", "SKILLS"]
        lines += [f"{g.group}: {', '.join(g.items)}"
                  for g in cv.skills if g.items]
    if cv.education:
        lines += ["", "EDUCATION"]
        for edu in cv.education:
            name = " - ".join(x for x in [edu.degree, edu.school] if x)
            dates = " - ".join(x for x in [edu.start, edu.end] if x)
            lines.append(name + (f" ({dates})" if dates else ""))
            if edu.detail:
                lines.append(edu.detail)
    if cv.projects:
        lines += ["", "PROJECTS"]
        for project in cv.projects:
            lines.append(project.name)
            lines += [f"- {b.text}" for b in project.bullets]
    if cv.certifications:
        lines += ["", "CERTIFICATIONS"]
        lines += [f"- {cert}" for cert in cv.certifications]
    return "\n".join(lines).strip() + "\n"


def render_docx(cv: TailoredCV, path: str | Path) -> Path:
    """Single-column DOCX with no layout objects, then save it."""
    doc = Document()
    section = doc.sections[0]
    section.top_margin = Inches(0.6)
    section.bottom_margin = Inches(0.6)
    section.left_margin = Inches(0.7)
    section.right_margin = Inches(0.7)

    normal = doc.styles["Normal"]
    normal.font.name = "Calibri"
    normal.font.size = Pt(10.5)
    normal.paragraph_format.space_after = Pt(2)

    def para(text: str, size: float | None = None, bold: bool = False,
             italic: bool = False, before: float | None = None):
        p = doc.add_paragraph()
        run = p.add_run(text)
        run.bold = bold
        run.italic = italic
        if size is not None:
            run.font.size = Pt(size)
        if before is not None:
            p.paragraph_format.space_before = Pt(before)
        return p

    def heading(text: str) -> None:
        p = para(text.upper(), size=11, bold=True, before=8)
        p.paragraph_format.space_after = Pt(2)

    para(cv.contact.name, size=20, bold=True)
    contact = _contact_line(cv)
    if contact:
        para(contact, size=9)
    if cv.headline:
        para(cv.headline, size=11, bold=True, before=2)
    if cv.summary:
        heading("Summary")
        para(cv.summary)
    if cv.experience:
        heading("Experience")
        for role in cv.experience:
            p = doc.add_paragraph()
            p.add_run(f"{role.title} - {role.company}").bold = True
            meta = " | ".join(x for x in [role.location, _dates(role)] if x)
            if meta:
                para(meta, size=9, italic=True)
            for bullet in role.bullets:
                doc.add_paragraph(bullet.text, style="List Bullet")
    if cv.skills:
        heading("Skills")
        for group in cv.skills:
            if not group.items:
                continue
            p = doc.add_paragraph()
            p.add_run(f"{group.group}: ").bold = True
            p.add_run(", ".join(group.items))
    if cv.education:
        heading("Education")
        for edu in cv.education:
            name = " - ".join(x for x in [edu.degree, edu.school] if x)
            dates = " - ".join(x for x in [edu.start, edu.end] if x)
            para(name + (f" ({dates})" if dates else ""))
            if edu.detail:
                para(edu.detail, size=9)
    if cv.projects:
        heading("Projects")
        for project in cv.projects:
            para(project.name, bold=True)
            for bullet in project.bullets:
                doc.add_paragraph(bullet.text, style="List Bullet")
    if cv.certifications:
        heading("Certifications")
        for cert in cv.certifications:
            doc.add_paragraph(cert, style="List Bullet")

    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(out))
    return out


def cv_stem(cv: TailoredCV) -> str:
    """The CV file stem for this person, e.g. "Fadairo Oluwajuwon CV"."""
    name = re.sub(r"[^\w\- ]+", "", cv.contact.name or "")
    name = re.sub(r"\s+", " ", name).strip()
    return f"{name} CV" if name else "cv"


def write_cv(cv: TailoredCV, out_dir: str | Path) -> dict[str, str]:
    """Write the CV as markdown, text and DOCX, named after the person.
    Returns the paths by format."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    stem = cv_stem(cv)
    md = out / f"{stem}.md"
    txt = out / f"{stem}.txt"
    md.write_text(render_markdown(cv), encoding="utf-8")
    txt.write_text(render_text(cv), encoding="utf-8")
    docx = render_docx(cv, out / f"{stem}.docx")
    return {"md": str(md), "txt": str(txt), "docx": str(docx)}
