"""Structured base CV: the single source of truth for a person's facts.

The agent may reorder, select and rephrase this material, but every
employer, date, metric and skill in a tailored CV has to trace back here -
that is what the truthfulness guard in tailor.py enforces. Loading is
strict on purpose: a typo in base_cv.yaml should fail with a located
message instead of silently producing a thinner CV.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml


class CVFormatError(ValueError):
    """base_cv.yaml is missing or does not have the expected shape."""


# --------------------------------------------------------------------------
# Shared text matching: tailoring, the ATS check and the truthfulness guard
# must agree on what "mentions Python" means, so the rule lives here once.
# --------------------------------------------------------------------------

_NUMBER_RE = re.compile(r"\d+(?:[.,]\d+)*%?")


def numbers_in(text: str) -> set[str]:
    """Numeric facts in text, normalized ("1,200" -> "1200", "98%" kept).

    Used by the guard: a rewritten bullet may not contain a number its
    source bullet did not have, which is the main way resumes get invented.
    """
    return {m.replace(",", "") for m in _NUMBER_RE.findall(text or "")}


def mentions(text: str, term: str) -> bool:
    """Whole-token, punctuation-aware match ("C++", "Node.js", "Go").

    Short terms stay case-sensitive so "Go" does not match "Google" and
    "R" does not match every word containing r.
    """
    term = (term or "").strip()
    if not term or not text:
        return False
    pattern = (r"(?<![A-Za-z0-9_+#])" + re.escape(term)
               + r"(?![A-Za-z0-9_+#&])")
    flags = re.IGNORECASE if len(term) > 2 else 0
    return re.search(pattern, text, flags) is not None


# --------------------------------------------------------------------------
# Model
# --------------------------------------------------------------------------

@dataclass(frozen=True)
class Bullet:
    """One achievement. The id is stable ("exp0-b2") so a draft can refer to
    it without copying the text."""
    id: str
    text: str


@dataclass(frozen=True)
class Contact:
    name: str
    email: str = ""
    phone: str = ""
    location: str = ""
    links: tuple[str, ...] = ()


@dataclass(frozen=True)
class SkillGroup:
    group: str
    items: tuple[str, ...]


@dataclass(frozen=True)
class Education:
    school: str
    degree: str = ""
    start: str = ""
    end: str = ""
    detail: str = ""


@dataclass
class Role:
    id: str
    title: str
    company: str
    location: str = ""
    start: str = ""
    end: str = "present"
    bullets: list[Bullet] = field(default_factory=list)


@dataclass
class Project:
    id: str
    name: str
    bullets: list[Bullet] = field(default_factory=list)


@dataclass
class BaseCV:
    contact: Contact
    experience: list[Role]
    headline: str = ""
    summary: str = ""
    skills: list[SkillGroup] = field(default_factory=list)
    education: list[Education] = field(default_factory=list)
    projects: list[Project] = field(default_factory=list)
    certifications: list[str] = field(default_factory=list)

    # -- lookups ---------------------------------------------------------

    def skill_names(self) -> list[str]:
        return [item for group in self.skills for item in group.items]

    def bullets(self) -> list[Bullet]:
        out = [b for role in self.experience for b in role.bullets]
        out += [b for project in self.projects for b in project.bullets]
        return out

    def bullet_by_id(self, bullet_id: str) -> Bullet | None:
        return next((b for b in self.bullets() if b.id == bullet_id), None)

    def bullet_owner(self, bullet_id: str) -> str | None:
        """The role/project id a bullet belongs to, or None."""
        for role in self.experience:
            if any(b.id == bullet_id for b in role.bullets):
                return role.id
        for project in self.projects:
            if any(b.id == bullet_id for b in project.bullets):
                return project.id
        return None

    def role_by_id(self, role_id: str) -> Role | None:
        return next((r for r in self.experience if r.id == role_id), None)

    def companies(self) -> list[str]:
        return [r.company for r in self.experience if r.company]

    def numbers(self) -> set[str]:
        return numbers_in(self.plain_text())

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

    # -- skills ----------------------------------------------------------

    def alias_map(self) -> dict[str, str]:
        """lowercased alias -> the base skill it stands for.

        The shared vocabulary's aliases are folded in, so a draft saying
        "Postgres" is understood as the base's "PostgreSQL" instead of
        looking like a new skill.
        """
        from job_profile.vocab import SKILLS

        mapping: dict[str, str] = {}
        for item in self.skill_names():
            mapping.setdefault(item.lower(), item)
            for canonical, aliases in SKILLS.items():
                names = [canonical, *aliases]
                if any(item.lower() == n.lower() for n in names):
                    for name in names:
                        mapping.setdefault(name.lower(), item)
        return mapping

    def skill_matches(self, text: str) -> list[str]:
        """Base skills mentioned in text, in first-mention order."""
        hits: list[str] = []
        for alias, canonical in self.alias_map().items():
            if mentions(text, alias) and canonical not in hits:
                hits.append(canonical)
        return hits

    def aliases_for(self, item: str) -> list[str]:
        """Every spelling that counts as this skill (for keyword coverage)."""
        found = {alias for alias, canonical in self.alias_map().items()
                 if canonical == item}
        found.add(item)
        return sorted(found)

    def knows_skill(self, name: str) -> bool:
        """Is this skill (under any of its spellings) anywhere in the CV?

        Used by the truthfulness guards: a draft may only mention skills the
        base CV already proves, whether they are in the skills section or
        only in a bullet.
        """
        from job_profile.vocab import SKILLS

        spellings = {name}
        for canonical, aliases in SKILLS.items():
            if canonical.lower() == name.lower() or name.lower() in {
                    a.lower() for a in aliases}:
                spellings |= {canonical, *aliases}
                break
        text = self.plain_text()
        return any(mentions(text, spelling) for spelling in spellings)

    def organizations(self) -> list[str]:
        """Every employer/school/project/certification the CV proves."""
        out = [r.company for r in self.experience if r.company]
        out += [e.school for e in self.education if e.school]
        out += [p.name for p in self.projects if p.name]
        out += list(self.certifications)
        return out

    def degree_levels(self) -> set[str]:
        """Education levels the CV proves (bachelor/master/doctorate)."""
        levels: set[str] = set()
        for edu in self.education:
            levels |= _degree_levels_in(edu.degree)
        return levels


# --------------------------------------------------------------------------
# Truthfulness checks for free text (summary, headline, cover letter)
# --------------------------------------------------------------------------

_DEGREE_WORDS = {
    "bsc": "bachelor", "b.sc": "bachelor", "bs": "bachelor",
    "b.s": "bachelor", "ba": "bachelor", "b.a": "bachelor",
    "bachelor": "bachelor", "bachelors": "bachelor", "bachelor's": "bachelor",
    "msc": "master", "m.sc": "master", "ms": "master", "m.s": "master",
    "ma": "master", "m.a": "master", "master": "master",
    "masters": "master", "master's": "master", "mba": "master",
    "phd": "doctorate", "ph.d": "doctorate", "doctorate": "doctorate",
    "doctoral": "doctorate",
}
_DEGREE_RE = re.compile(
    r"\b(?:BSc|B\.Sc|BS|B\.S|BA|B\.A|Bachelor(?:'s)?|MSc|M\.Sc|MS|M\.S|"
    r"MA|M\.A|Master(?:'s)?|MBA|PhD|Ph\.D|Doctorate|Doctoral)\b",
    re.IGNORECASE)
# "worked at Google", "role at Acme", "experience with Stripe"...
_ORG_AFTER_ROLE_RE = re.compile(
    r"\b(?:work(?:ed|ing)?|employed|employment|role|position|job|"
    r"experience)\b[^.\n]{0,60}?\b(?:at|with|for)\s+"
    r"([A-Z][\w&'’#+-]*(?:\s+[A-Z][\w&'’#+-]*){0,4})")
# "At Google, I..." (a sentence opening with the employer).
_ORG_SENTENCE_START_RE = re.compile(
    r"\bAt\s+([A-Z][\w&'’#+-]*(?:\s+[A-Z][\w&'’#+-]*){0,4})\s*,?\s*"
    r"(?:I|we|my|our)\b")
_SCHOOL_RE = re.compile(
    r"\b([A-Z][\w&'’#+-]*(?:\s+(?:[A-Z][\w&'’#+-]*|of|the|and)){0,6}\s+"
    r"(?:University|College|Institute|School|Polytechnic|Academy))\b")


def _norm_claim(text: object) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip(" .,;:()[]").lower()


def _degree_levels_in(text: object) -> set[str]:
    levels: set[str] = set()
    for match in _DEGREE_RE.finditer(str(text or "")):
        level = _DEGREE_WORDS.get(_norm_claim(match.group(0)))
        if level:
            levels.add(level)
    return levels


def claim_problems(where: str, text: object, base: BaseCV,
                   allowed_numbers: set[str] | None = None,
                   extra_organizations: tuple[str, ...] = ()) -> list[str]:
    """Free text may only claim facts the base CV already proves.

    Checks numbers, skills, employers/schools and degree levels. A cover
    letter or draft summary that says "at Google" or "MBA" fails unless the
    base CV contains that employer or degree.
    """
    from job_profile.analyze import count_skills

    if not isinstance(text, str) or not text.strip():
        return [f"{where}: must be non-empty text"]
    problems: list[str] = []
    allowed = base.numbers() if allowed_numbers is None else allowed_numbers
    invented = numbers_in(text) - allowed
    if invented:
        problems.append(
            f"{where}: invents number(s) {', '.join(sorted(invented))}")

    unknown = [name for name, _count in count_skills(text)
               if not base.knows_skill(name)]
    if unknown:
        problems.append(
            f"{where}: mentions skill(s) not in your base CV: "
            + ", ".join(unknown))

    known = {_norm_claim(x) for x in base.organizations()}
    known |= {_norm_claim(x) for x in extra_organizations if x}
    known |= {_norm_claim(x) for x in base.contact.links}
    base_text = _norm_claim(base.plain_text())
    claimed: list[str] = []
    for pattern in (_ORG_AFTER_ROLE_RE, _ORG_SENTENCE_START_RE, _SCHOOL_RE):
        for match in pattern.finditer(text):
            candidate = _norm_claim(match.group(1))
            if not candidate or candidate in known or candidate in base_text:
                continue
            # Sentence-opening months and generic nouns are not employers.
            if candidate in {"the", "this", "that", "my", "our", "i"}:
                continue
            if candidate not in claimed:
                claimed.append(candidate)
    if claimed:
        problems.append(
            f"{where}: mentions organization(s) not in your base CV: "
            + ", ".join(claimed))

    proven = base.degree_levels()
    missing = _degree_levels_in(text) - proven
    if missing:
        problems.append(
            f"{where}: claims a {'/'.join(sorted(missing))} degree that is "
            "not in your base CV")
    return problems


# --------------------------------------------------------------------------
# Parsing
# --------------------------------------------------------------------------

def _as_text(value: Any, where: str, *, required: bool = False,
             default: str = "") -> str:
    if value is None:
        text = default
    elif isinstance(value, (str, int, float)):
        text = str(value).strip()
    else:
        raise CVFormatError(f"{where}: expected text, got "
                            f"{type(value).__name__}")
    if required and not text:
        raise CVFormatError(f"{where}: is required")
    return text


def _as_list(value: Any, where: str) -> list:
    if value is None:
        return []
    if not isinstance(value, list):
        raise CVFormatError(f"{where}: expected a list, got "
                            f"{type(value).__name__}")
    return value


def _parse_contact(raw: Any) -> Contact:
    if not isinstance(raw, dict):
        raise CVFormatError("contact: required mapping with at least name")
    links = tuple(
        _as_text(v, f"contact.links[{i}]")
        for i, v in enumerate(_as_list(raw.get("links"), "contact.links"))
    )
    return Contact(
        name=_as_text(raw.get("name"), "contact.name", required=True),
        email=_as_text(raw.get("email"), "contact.email"),
        phone=_as_text(raw.get("phone"), "contact.phone"),
        location=_as_text(raw.get("location"), "contact.location"),
        links=tuple(link for link in links if link),
    )


def _parse_roles(raw: Any) -> list[Role]:
    roles: list[Role] = []
    for i, item in enumerate(_as_list(raw, "experience")):
        where = f"experience[{i}]"
        if not isinstance(item, dict):
            raise CVFormatError(f"{where}: expected a mapping")
        bullets = [
            Bullet(f"exp{i}-b{j}",
                   _as_text(v, f"{where}.bullets[{j}]", required=True))
            for j, v in enumerate(_as_list(item.get("bullets"),
                                           f"{where}.bullets"))
        ]
        roles.append(Role(
            id=f"exp{i}",
            title=_as_text(item.get("title"), f"{where}.title", required=True),
            company=_as_text(item.get("company"), f"{where}.company",
                             required=True),
            location=_as_text(item.get("location"), f"{where}.location"),
            start=_as_text(item.get("start"), f"{where}.start"),
            end=_as_text(item.get("end"), f"{where}.end", default="present"),
            bullets=bullets,
        ))
    return roles


def _parse_projects(raw: Any) -> list[Project]:
    projects: list[Project] = []
    for i, item in enumerate(_as_list(raw, "projects")):
        where = f"projects[{i}]"
        if not isinstance(item, dict):
            raise CVFormatError(f"{where}: expected a mapping")
        projects.append(Project(
            id=f"proj{i}",
            name=_as_text(item.get("name"), f"{where}.name", required=True),
            bullets=[
                Bullet(f"proj{i}-b{j}",
                       _as_text(v, f"{where}.bullets[{j}]", required=True))
                for j, v in enumerate(_as_list(item.get("bullets"),
                                               f"{where}.bullets"))
            ],
        ))
    return projects


def _parse_education(raw: Any) -> list[Education]:
    out: list[Education] = []
    for i, item in enumerate(_as_list(raw, "education")):
        where = f"education[{i}]"
        if not isinstance(item, dict):
            raise CVFormatError(f"{where}: expected a mapping")
        out.append(Education(
            school=_as_text(item.get("school"), f"{where}.school",
                            required=True),
            degree=_as_text(item.get("degree"), f"{where}.degree"),
            start=_as_text(item.get("start"), f"{where}.start"),
            end=_as_text(item.get("end"), f"{where}.end"),
            detail=_as_text(item.get("detail"), f"{where}.detail"),
        ))
    return out


def _parse_skill_groups(raw: Any) -> list[SkillGroup]:
    groups: list[SkillGroup] = []
    for i, item in enumerate(_as_list(raw, "skills")):
        where = f"skills[{i}]"
        if not isinstance(item, dict):
            raise CVFormatError(f"{where}: expected a mapping with group/items")
        items = tuple(
            _as_text(v, f"{where}.items[{j}]", required=True)
            for j, v in enumerate(_as_list(item.get("items"),
                                           f"{where}.items")))
        groups.append(SkillGroup(
            group=_as_text(item.get("group"), f"{where}.group",
                           default="Skills"),
            items=tuple(x for x in items if x),
        ))
    return groups


def parse_base_cv(raw: dict[str, Any]) -> BaseCV:
    """Validate an already-loaded mapping into a BaseCV."""
    if not isinstance(raw, dict):
        raise CVFormatError("base CV: top level must be a mapping")
    contact = _parse_contact(raw.get("contact"))
    experience = _parse_roles(raw.get("experience"))
    if not experience:
        raise CVFormatError("experience: at least one role is required")
    headline = _as_text(raw.get("headline"), "headline")
    if not headline:
        headline = experience[0].title
    return BaseCV(
        contact=contact,
        experience=experience,
        headline=headline,
        summary=_as_text(raw.get("summary"), "summary"),
        skills=_parse_skill_groups(raw.get("skills")),
        education=_parse_education(raw.get("education")),
        projects=_parse_projects(raw.get("projects")),
        certifications=[c for c in (
            _as_text(v, f"certifications[{i}]")
            for i, v in enumerate(_as_list(raw.get("certifications"),
                                           "certifications"))) if c],
    )


def load_base_cv(path: str | Path) -> BaseCV:
    """Read and validate base_cv.yaml. Raises CVFormatError with a hint when
    the file does not exist yet."""
    p = Path(path)
    if not p.is_file():
        raise CVFormatError(
            f"No base CV at {p}. Copy base_cv.example.yaml to {p.name} and "
            "fill in your own details.")
    try:
        raw = yaml.safe_load(p.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise CVFormatError(f"{p.name} is not valid YAML: {exc}") from exc
    return parse_base_cv(raw if raw is not None else {})
