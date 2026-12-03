"""CV text -> structured signals: role families, skills, years, languages.

Deliberately heuristic and local (no LLM, no API key): every value it
produces is a *proposal* that the person reviews and can edit before it is
saved (onboard.py prints it; the API returns it for the UI to show).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date

from .vocab import (COUNTRY_GROUPS, GATE_LANGUAGES, LANGUAGE_NATIVE_NAMES,
                    ROLE_FAMILIES, SKILLS)

EXPERIENCE_HEADINGS = {
    "experience", "work experience", "professional experience",
    "employment", "employment history", "work history", "career history",
    "relevant experience", "industry experience",
}
OTHER_HEADINGS = {
    "education", "skills", "technical skills", "core skills", "projects",
    "personal projects", "certifications", "certificates", "awards",
    "publications", "languages", "interests", "hobbies", "references",
    "volunteering", "volunteer experience", "summary", "profile", "about",
    "about me", "professional summary", "contact", "achievements",
    "courses", "training", "leadership",
}
DROP_SECTIONS = {"references", "interests", "hobbies", "contact"}

_MONTHS = {m: i for i, m in enumerate(
    ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct",
     "nov", "dec"), start=1)}
_MONTH = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?"
_START = rf"(?:(?P<m1>{_MONTH})\s+|(?P<n1>\d{{1,2}})[/.-])?(?P<y1>(?:19|20)\d{{2}})"
_END = (rf"(?:(?:(?P<m2>{_MONTH})\s+|(?P<n2>\d{{1,2}})[/.-])?(?P<y2>(?:19|20)\d{{2}})"
        r"|(?P<now>present|current|now|date|today|ongoing))")
_RANGE_RE = re.compile(rf"{_START}\s*(?:-|–|—|to|until)\s*{_END}",
                       re.IGNORECASE)
_STRONG_LEVEL = re.compile(
    r"native|fluent|fluency|bilingual|mother tongue|\bc1\b|\bc2\b|\bb2\b|"
    r"advanced|proficient|full professional|professional working",
    re.IGNORECASE)
_CONTACT_RE = re.compile(
    r"[\w.+-]+@[\w-]+\.[\w.]+|https?://\S+|www\.\S+|linkedin\.com\S*|"
    r"github\.com\S*|\+?\d[\d ()-]{7,}\d", re.IGNORECASE)


@dataclass
class CVAnalysis:
    families: list[tuple[str, int]] = field(default_factory=list)
    skills: list[tuple[str, int]] = field(default_factory=list)
    years_experience: float | None = None
    spoken_languages: list[str] = field(default_factory=list)
    location_guess: str | None = None
    profile_text: str = ""


def _heading(line: str) -> str | None:
    s = line.strip().strip(":").strip().lower()
    if 2 < len(s) <= 40 and (s in EXPERIENCE_HEADINGS or s in OTHER_HEADINGS):
        return s
    return None


def split_sections(text: str) -> dict[str, list[str]]:
    """{heading: lines}; text before any heading goes under "_header"."""
    sections: dict[str, list[str]] = {"_header": []}
    current = "_header"
    for line in text.splitlines():
        h = _heading(line)
        if h:
            current = h
            sections.setdefault(current, [])
            continue
        sections[current].append(line)
    return sections


def _skill_pattern(name: str) -> re.Pattern:
    # Custom boundaries so "C++", "C#", ".NET", "Node.js" match, and short
    # names ("R", "Go") are case-sensitive to avoid prose false positives.
    flags = 0 if len(name) <= 2 else re.IGNORECASE
    return re.compile(r"(?<![A-Za-z0-9_+#])" + re.escape(name)
                      + r"(?![A-Za-z0-9_+#&])", flags)


def count_skills(text: str) -> list[tuple[str, int]]:
    out = []
    for canonical, aliases in SKILLS.items():
        n = sum(len(_skill_pattern(s).findall(text))
                for s in [canonical, *aliases])
        if n:
            out.append((canonical, n))
    return sorted(out, key=lambda kv: (-kv[1], kv[0]))


def _phrase_count(text: str, phrase: str) -> int:
    return len(re.findall(r"(?<![A-Za-z0-9])" + re.escape(phrase)
                          + r"(?![A-Za-z0-9])", text, re.IGNORECASE))


def rank_families(text: str) -> list[tuple[str, int]]:
    """Score each role family: evidence phrases + 3x for job-title hits."""
    scores = []
    for fam_id, fam in ROLE_FAMILIES.items():
        s = sum(_phrase_count(text, p) for p in fam["detect"])
        s += 3 * sum(_phrase_count(text, r) for r in fam["target_roles"])
        if s:
            scores.append((fam_id, s))
    return sorted(scores, key=lambda kv: (-kv[1], kv[0]))


def pick_families(ranked: list[tuple[str, int]], limit: int = 3) -> list[str]:
    """Top family plus any scoring at least 40% of it (max ``limit``)."""
    if not ranked:
        return []
    top = ranked[0][1]
    return [f for f, s in ranked[:limit] if s >= max(2, 0.4 * top)] or [ranked[0][0]]


def _month(m: str | None, n: str | None) -> int:
    if n and n.isdigit() and 1 <= int(n) <= 12:
        return int(n)
    if m:
        return _MONTHS.get(m[:3].lower(), 1)
    return 1


def estimate_years(text: str, today: date | None = None) -> float | None:
    """Union length of the employment date ranges found, in years."""
    today = today or date.today()
    spans = []
    for m in _RANGE_RE.finditer(text):
        start = int(m["y1"]) + (_month(m["m1"], m["n1"]) - 1) / 12
        if m["now"]:
            end = today.year + (today.month - 1) / 12
        else:
            # An end month means "through that month".
            end = int(m["y2"]) + _month(m["m2"], m["n2"]) / 12 \
                if (m["m2"] or m["n2"]) else int(m["y2"]) + 1
        if start < end <= today.year + 1:
            spans.append((start, end))
    if not spans:
        return None
    spans.sort()
    total, (cur_s, cur_e) = 0.0, spans[0]
    for s, e in spans[1:]:
        if s <= cur_e:
            cur_e = max(cur_e, e)
        else:
            total += cur_e - cur_s
            cur_s, cur_e = s, e
    total += cur_e - cur_s
    return round(total, 1)


_ITEM_SEP = re.compile(r"[,;\n|•·/]")


def _list_item(text: str, start: int, end: int) -> str:
    """The list item around a match ("German (basic)" in "French (C1),
    German (basic)"), so a neighbour's level never counts for it."""
    left = max((m.end() for m in _ITEM_SEP.finditer(text, 0, start)),
               default=0)
    nxt = _ITEM_SEP.search(text, end)
    return text[left:nxt.start() if nxt else len(text)]


def detect_languages(sections: dict[str, list[str]], text: str) -> list[str]:
    """Gate languages the CV shows at a working level (B2+ / fluent)."""
    lang_section = "\n".join(sections.get("languages", []))
    spoken = []
    for lang in GATE_LANGUAGES:
        names = [lang, *LANGUAGE_NATIVE_NAMES.get(lang, [])]
        for name in names:
            for m in re.finditer(r"\b" + re.escape(name) + r"\b", text,
                                 re.IGNORECASE):
                window = _list_item(text, m.start(), m.end())
                if _STRONG_LEVEL.search(window) or (
                        lang_section and name.lower() in lang_section.lower()
                        and not re.search(r"basic|beginner|a1|a2|elementary",
                                          window, re.IGNORECASE)):
                    spoken.append(lang)
                    break
            if lang in spoken:
                break
    return spoken


def guess_location(header: str) -> str | None:
    """"City, Country" from the CV header, when a known country appears."""
    countries = sorted(COUNTRY_GROUPS, key=len, reverse=True)
    alt = "|".join(re.escape(c) for c in countries)
    m = re.search(rf"([A-Z][A-Za-z .'-]{{1,30}}),\s*({alt})\b", header,
                  re.IGNORECASE)
    if m:
        city = m.group(1).strip().split("  ")[-1].split("|")[-1].strip()
        return f"{city}, {m.group(2).strip().title()}"
    m = re.search(rf"\b({alt})\b", header, re.IGNORECASE)
    return m.group(1).title() if m else None


def build_profile_text(sections: dict[str, list[str]], roles: list[str],
                       skills: list[str], max_chars: int = 6000) -> str:
    """The text embedded as "you": CV minus contact lines and noise
    sections, led by a one-line summary of target roles and skills."""
    lines = []
    for name, body in sections.items():
        if name in DROP_SECTIONS:
            continue
        for line in body:
            line = _CONTACT_RE.sub(" ", line)
            line = re.sub(r"\s+", " ", line).strip(" |•·-–")
            if len(line) > 2:
                lines.append(line)
    lead = ""
    if roles:
        lead += f"Target roles: {', '.join(roles)}. "
    if skills:
        lead += f"Key skills: {', '.join(skills)}. "
    return (lead + " ".join(lines))[:max_chars].strip()


def analyze_cv(text: str, today: date | None = None) -> CVAnalysis:
    sections = split_sections(text)
    exp_lines = [ln for name, body in sections.items()
                 if name in EXPERIENCE_HEADINGS for ln in body]
    # Prefer the experience section(s) for dates; else everything except
    # education (degree years would inflate experience).
    date_text = "\n".join(exp_lines) if exp_lines else "\n".join(
        ln for name, body in sections.items() if name != "education"
        for ln in body)
    families = rank_families(text)
    skills = count_skills(text)
    chosen = pick_families(families)
    roles = [r for f in chosen for r in ROLE_FAMILIES[f]["target_roles"][:2]]
    return CVAnalysis(
        families=families,
        skills=skills,
        years_experience=estimate_years(date_text, today),
        spoken_languages=detect_languages(sections, text),
        location_guess=guess_location("\n".join(sections["_header"][:15])
                                      or text[:800]),
        profile_text=build_profile_text(sections, roles,
                                        [s for s, _ in skills[:12]]),
    )
