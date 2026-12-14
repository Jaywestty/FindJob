"""Align the base CV to one job without inventing anything.

The deterministic path is the default and needs no LLM: score every base
bullet against the posting's requirements, keep the strongest ones per
role, and reorder skills so matching ones lead.

An optional draft (tailored_cv.yaml, written by the OpenCode agent or a
person from tailoring_brief.md) may override selection, order, summary and
headline. That draft is never trusted: validate_draft() checks every claim
against the base CV - numbers may not appear from nowhere, skills must
already exist there, rewrites must stay close to their source - and a
rejected draft stops the run with the violations listed.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field, replace
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

import yaml

from job_profile.analyze import count_skills

from .base import (BaseCV, Bullet, Contact, Education, Project, SkillGroup,
                   mentions, numbers_in)
from .requirements import Requirements

MAX_BULLETS_PER_ROLE = 4
MAX_SUMMARY_CHARS = 700
MIN_SIMILARITY = 0.5


class DraftRejected(ValueError):
    """The optional tailoring draft breaks a truthfulness rule."""

    def __init__(self, violations: list[str]) -> None:
        self.violations = violations
        super().__init__("; ".join(violations[:3]) or "draft rejected")


@dataclass
class TailoredBullet:
    source_id: str
    text: str


@dataclass
class TailoredRole:
    role_id: str
    title: str
    company: str
    location: str
    start: str
    end: str
    bullets: list[TailoredBullet] = field(default_factory=list)


@dataclass
class TailoredCV:
    """The resolved CV: facts from the base, presentation from the tailoring."""
    contact: Contact
    headline: str
    summary: str
    target_title: str
    target_company: str
    experience: list[TailoredRole]
    skills: list[SkillGroup]
    education: list[Education] = field(default_factory=list)
    projects: list[Project] = field(default_factory=list)
    certifications: list[str] = field(default_factory=list)

    def plain_text(self) -> str:
        parts = [self.contact.name, self.contact.email, self.contact.phone,
                 self.contact.location, *self.contact.links, self.headline,
                 self.summary]
        for role in self.experience:
            parts += [role.title, role.company, role.location, role.start,
                      role.end, *(b.text for b in role.bullets)]
        for group in self.skills:
            parts += [group.group, *group.items]
        for edu in self.education:
            parts += [edu.school, edu.degree, edu.start, edu.end, edu.detail]
        for project in self.projects:
            parts += [project.name, *(b.text for b in project.bullets)]
        parts += self.certifications
        return "\n".join(p for p in parts if p)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "TailoredCV":
        contact = raw.get("contact") or {}
        return cls(
            contact=Contact(
                name=str(contact.get("name") or ""),
                email=str(contact.get("email") or ""),
                phone=str(contact.get("phone") or ""),
                location=str(contact.get("location") or ""),
                links=tuple(str(x) for x in contact.get("links") or ()),
            ),
            headline=str(raw.get("headline") or ""),
            summary=str(raw.get("summary") or ""),
            target_title=str(raw.get("target_title") or ""),
            target_company=str(raw.get("target_company") or ""),
            experience=[
                TailoredRole(
                    role_id=str(r.get("role_id") or ""),
                    title=str(r.get("title") or ""),
                    company=str(r.get("company") or ""),
                    location=str(r.get("location") or ""),
                    start=str(r.get("start") or ""),
                    end=str(r.get("end") or ""),
                    bullets=[TailoredBullet(source_id=str(b.get("source_id") or ""),
                                            text=str(b.get("text") or ""))
                             for b in r.get("bullets") or ()],
                )
                for r in raw.get("experience") or ()
            ],
            skills=[SkillGroup(group=str(g.get("group") or ""),
                               items=tuple(str(x) for x in g.get("items") or ()))
                    for g in raw.get("skills") or ()],
            education=[Education(school=str(e.get("school") or ""),
                                 degree=str(e.get("degree") or ""),
                                 start=str(e.get("start") or ""),
                                 end=str(e.get("end") or ""),
                                 detail=str(e.get("detail") or ""))
                       for e in raw.get("education") or ()],
            projects=[Project(id=str(p.get("id") or ""),
                              name=str(p.get("name") or ""),
                              bullets=[Bullet(id=str(b.get("id") or ""),
                                              text=str(b.get("text") or ""))
                                       for b in p.get("bullets") or ()])
                      for p in raw.get("projects") or ()],
            certifications=[str(x) for x in raw.get("certifications") or ()],
        )


# --------------------------------------------------------------------------
# Deterministic tailoring
# --------------------------------------------------------------------------

def score_text(text: str, terms: list[str]) -> int:
    """How many of the posting's terms this text covers (distinct)."""
    return sum(1 for term in terms if mentions(text, term))


def deterministic_tailoring(base: BaseCV,
                            reqs: Requirements) -> TailoredCV:
    terms = reqs.terms()
    roles: list[TailoredRole] = []
    for role in base.experience:
        ranked = sorted(
            enumerate(role.bullets),
            key=lambda pair: (-score_text(pair[1].text, terms), pair[0]))
        kept = [bullet for _i, bullet in ranked[:MAX_BULLETS_PER_ROLE]]
        roles.append(TailoredRole(
            role_id=role.id, title=role.title, company=role.company,
            location=role.location, start=role.start, end=role.end,
            bullets=[TailoredBullet(b.id, b.text) for b in kept]))

    matched = base.skill_matches(" \n".join(terms))
    headline = base.headline
    if matched:
        headline = f"{headline} | {' | '.join(matched[:3])}"
    summary = base.summary
    if not summary:
        summary = (f"{base.experience[0].title if base.experience else 'Engineer'}"
                   + (f" experienced with {', '.join(matched[:5])}." if matched
                      else "."))

    priority = {name: i for i, name in enumerate(matched)}
    groups: list[SkillGroup] = []
    for group in base.skills:
        items = sorted(group.items,
                       key=lambda item: (priority.get(item, len(priority)),
                                         group.items.index(item)))
        groups.append(SkillGroup(group.group, tuple(items)))
    groups.sort(
        key=lambda g: sum(1 for item in g.items if item in priority),
        reverse=True)

    return TailoredCV(
        contact=base.contact,
        headline=headline,
        summary=summary,
        target_title=reqs.title,
        target_company=reqs.company,
        experience=roles,
        skills=groups,
        education=list(base.education),
        projects=list(base.projects),
        certifications=list(base.certifications),
    )


# --------------------------------------------------------------------------
# Brief for the optional LLM draft
# --------------------------------------------------------------------------

_BRIEF_SCHEMA = """```yaml
# tailored_cv.yaml - every field is optional
headline: Backend Engineer          # may mention only skills from your base CV
summary: Two sentences, same facts as your base CV, aimed at this posting.
experience:
  - role: exp0                     # role ids from the inventory below
    bullets:
      - source: exp0-b0            # a bullet id from that role
        text: Optional rewrite of exp0-b0; keep its facts.
skills_priority: [Python, FastAPI]  # reorder your existing skills
```"""


def write_brief(base: BaseCV, reqs: Requirements, path: str | Path) -> Path:
    """Write the tailoring brief: what the job asks for, the bullet
    inventory with ids, the draft schema and the rules."""
    lines = ["# Tailoring brief", "",
             f"Target: **{reqs.title or 'the role'}**"
             + (f" at **{reqs.company}**" if reqs.company else ""), ""]
    if reqs.years_required:
        lines.append(f"- Experience asked for: {reqs.years_required}+ years")
    if reqs.skills:
        lines.append("- Skills named in the posting: " + ", ".join(reqs.skills))
    if reqs.keywords:
        lines.append("- Keywords: " + ", ".join(reqs.keywords))
    if reqs.must_have:
        lines += ["", "## Must-have lines", ""]
        lines += [f"- {line}" for line in reqs.must_have]
    if reqs.responsibilities:
        lines += ["", "## Responsibilities", ""]
        lines += [f"- {line}" for line in reqs.responsibilities]

    lines += ["", "## Your inventory (refer to bullets by id)", ""]
    for role in base.experience:
        lines.append(f"### {role.id} - {role.title}, {role.company} "
                     f"({role.start} - {role.end})")
        lines += [f"- `{bullet.id}` {bullet.text}" for bullet in role.bullets]
        lines.append("")
    for project in base.projects:
        lines.append(f"### {project.id} - {project.name}")
        lines += [f"- `{bullet.id}` {bullet.text}" for bullet in project.bullets]
        lines.append("")

    lines += ["## Optional draft: tailored_cv.yaml", "", _BRIEF_SCHEMA, "",
              "## Rules", "",
              "- Only ids listed above. Never add a role, employer or date.",
              "- Never add a number that is not in the source bullet.",
              "- Never mention a skill that is not already in your base CV.",
              "- Keep a rewritten bullet recognizably the same achievement.",
              ""]
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("\n".join(lines), encoding="utf-8")
    return target


# --------------------------------------------------------------------------
# Draft validation and application
# --------------------------------------------------------------------------

def load_draft(path: str | Path) -> dict[str, Any] | None:
    """Read tailored_cv.yaml; None when it does not exist (the normal case).

    A malformed draft raises DraftRejected so the run stops with a clear
    message instead of silently ignoring the agent's work.
    """
    p = Path(path)
    if not p.is_file():
        return None
    try:
        raw = yaml.safe_load(p.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise DraftRejected([f"{p.name} is not valid YAML: {exc}"]) from exc
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise DraftRejected([f"{p.name} must be a mapping"])
    return raw


def _unknown_skills(base: BaseCV, text: str) -> list[str]:
    return [name for name, _count in count_skills(text)
            if not base.knows_skill(name)]


def _check_claim(where: str, text: Any, base: BaseCV,
                 allowed_numbers: set[str] | None = None) -> list[str]:
    """Facts in a free-text claim must already exist in the base CV."""
    if not isinstance(text, str) or not text.strip():
        return [f"{where}: must be non-empty text"]
    problems: list[str] = []
    allowed = base.numbers() if allowed_numbers is None else allowed_numbers
    invented = numbers_in(text) - allowed
    if invented:
        problems.append(
            f"{where}: invents number(s) {', '.join(sorted(invented))}")
    unknown = _unknown_skills(base, text)
    if unknown:
        problems.append(
            f"{where}: mentions skill(s) not in your base CV: "
            + ", ".join(unknown))
    return problems


def validate_draft(base: BaseCV, draft: dict[str, Any]) -> list[str]:
    """Every way the draft could be untrue, as empty when it is safe."""
    problems: list[str] = []
    if not isinstance(draft, dict):
        return ["draft: must be a mapping"]

    if "headline" in draft:
        problems += _check_claim("headline", draft.get("headline"), base)
    if "summary" in draft:
        summary = draft.get("summary")
        problems += _check_claim("summary", summary, base)
        if isinstance(summary, str) and len(summary) > MAX_SUMMARY_CHARS:
            problems.append(
                f"summary: is {len(summary)} characters; keep it under "
                f"{MAX_SUMMARY_CHARS}")

    seen_roles: set[str] = set()
    for i, item in enumerate(draft.get("experience") or []):
        where = f"experience[{i}]"
        if not isinstance(item, dict):
            problems.append(f"{where}: must be a mapping")
            continue
        role_id = str(item.get("role") or "")
        role = base.role_by_id(role_id)
        if role is None:
            problems.append(f"{where}: unknown role id {role_id!r}")
            continue
        if role_id in seen_roles:
            problems.append(f"{where}: role {role_id!r} is listed twice")
        seen_roles.add(role_id)
        seen_bullets: set[str] = set()
        for j, bullet in enumerate(item.get("bullets") or []):
            bwhere = f"{where}.bullets[{j}]"
            if not isinstance(bullet, dict):
                problems.append(f"{bwhere}: must be a mapping")
                continue
            source_id = str(bullet.get("source") or "")
            source = base.bullet_by_id(source_id)
            if source is None:
                problems.append(f"{bwhere}: unknown source bullet "
                                f"{source_id!r}")
                continue
            if base.bullet_owner(source_id) != role_id:
                problems.append(f"{bwhere}: {source_id} does not belong to "
                                f"{role_id}")
            if source_id in seen_bullets:
                problems.append(f"{bwhere}: {source_id} is listed twice")
            seen_bullets.add(source_id)
            text = bullet.get("text") or source.text
            problems += _check_claim(bwhere, text, base,
                                     allowed_numbers=numbers_in(source.text))
            if isinstance(text, str):
                ratio = SequenceMatcher(None, source.text.lower(),
                                        text.lower()).ratio()
                if ratio < MIN_SIMILARITY:
                    problems.append(
                        f"{bwhere}: too different from {source_id} "
                        f"(similarity {ratio:.2f} < {MIN_SIMILARITY})")

    for i, name in enumerate(draft.get("skills_priority") or []):
        if not isinstance(name, str) or name.lower() not in base.alias_map():
            problems.append(
                f"skills_priority[{i}]: {name!r} is not one of your base skills")
    return problems


def _reorder(items: tuple[str, ...], priority: dict[str, int]) -> tuple[str, ...]:
    return tuple(sorted(items, key=lambda item: (
        priority.get(item.lower(), len(priority)), items.index(item))))


def apply_draft(base: BaseCV, tailored: TailoredCV,
                draft: dict[str, Any]) -> TailoredCV:
    """Merge a validated draft over the deterministic result.

    Callers should run validate_draft first; tailor() does.
    """
    headline = str(draft.get("headline") or tailored.headline)
    summary = str(draft.get("summary") or tailored.summary)

    overrides: dict[str, list[TailoredBullet]] = {}
    for item in draft.get("experience") or []:
        role_id = str(item.get("role") or "")
        bullets = []
        for bullet in item.get("bullets") or []:
            source_id = str(bullet.get("source") or "")
            source = base.bullet_by_id(source_id)
            text = str(bullet.get("text") or (source.text if source else ""))
            bullets.append(TailoredBullet(source_id, text))
        overrides[role_id] = bullets

    experience = [
        replace(role, bullets=overrides[role.role_id])
        if role.role_id in overrides else role
        for role in tailored.experience
    ]

    priority = {
        str(name).lower(): i
        for i, name in enumerate(draft.get("skills_priority") or [])
    }
    groups = [SkillGroup(group.group, _reorder(group.items, priority))
              for group in tailored.skills]
    groups.sort(
        key=lambda g: sum(1 for item in g.items
                          if item.lower() in priority),
        reverse=True)

    return replace(tailored, headline=headline, summary=summary,
                   experience=experience, skills=groups)


def tailor(base: BaseCV, reqs: Requirements,
           draft: dict[str, Any] | None = None) -> TailoredCV:
    """Deterministic tailoring, with an optional validated draft on top."""
    tailored = deterministic_tailoring(base, reqs)
    if draft:
        violations = validate_draft(base, draft)
        if violations:
            raise DraftRejected(violations)
        tailored = apply_draft(base, tailored, draft)
    return tailored
