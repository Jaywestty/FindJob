"""Proposal (reviewable dict) <-> the two personal files.

Flow: CV -> analyze_cv() -> propose() -> [person reviews/edits] ->
save_proposal() writes:

  profile.yaml       how jobs are scored for this person (job_match)
  config.local.yaml  what is fetched and kept for this person; deep-merged
                     over the shared config.yaml by job_ingest.config

Both are gitignored. The proposal itself is stored inside profile.yaml
under ``onboarding`` so the UI can load it back for editing.
"""
from __future__ import annotations

import re
import shutil
from datetime import datetime
from pathlib import Path

import yaml

from .analyze import CVAnalysis, pick_families
from .vocab import (AREA_WORLDWIDE_TERMS, COUNTRY_GROUPS, GATE_LANGUAGES,
                    REGIONAL_SOURCES, ROLE_FAMILIES)

PROFILE_FILE = "profile.yaml"
LOCAL_CONFIG_FILE = "config.local.yaml"

# Scoring weights written into every new profile (same values the project
# has been tuned with; editable in profile.yaml afterwards).
DEFAULT_WEIGHTS = {
    "title_boost": 0.15,
    "keyword_boost": 0.03,
    "keyword_boost_cap": 0.15,
    "experience_penalty_per_year": 0.05,
    "experience_penalty_cap": 0.25,
    "location_penalty": 0.20,
    "remote_worldwide_boost": 0.05,
    "remote_restricted_penalty": 0.15,
    "embedding_model": "BAAI/bge-small-en-v1.5",
}

# Country-specific "you can't apply from elsewhere" signals; included only
# for countries the person does not live in.
_RESTRICTED_BY_COUNTRY = {
    "usa": [r"\b(usa|united states|u\.s\.)\s+only\b",
            r"(?-i:\bUS\s+only\b)",
            r"\b(usa|united states|u\.s\.)\b[^.\n]{0,60}\bonly\b",
            r"\bonly\s+(u\.?s\.?\s*citizens?|u\.?s\.?\s*residents?)",
            r"\bu\.?s\.?\s+citi[sz]ens?\b",
            r"\bbased in (the\s+)?u\.?s\.?(a\.?)?\b",
            r"(?-i:\b(?:EST|EDT|PST|PDT|CST|CDT|MST|MDT)\b)"],
    "uk": [r"\b(uk|united kingdom)\s+only\b", r"\bu\.?k\.?\s+citi[sz]ens?\b",
           r"\bbased in (the\s+)?(uk|united kingdom)\b"],
    "eu": [r"\beu\s+only\b", r"\beu\s+citi[sz]ens?\b",
           r"\bbased in (the\s+)?eu\b"],
    "canada": [r"\bcanada\s+only\b", r"\bbased in canada\b"],
    "latam": [r"\bbased in latam\b", r"\blatam\s+only\b"],
}
# "authorized to work in X" is restrictive unless X is the person's country.
_GENERIC_RESTRICTED = [r"\bmust be (based|located|resid\w+|living) in\b",
                       r"\bauthori[sz]ed to work in\b",
                       r"\bright to work in\b"]
_OWN_COUNTRY_KEYS = {"usa": {"usa", "us", "united states"},
                     "uk": {"uk", "united kingdom"},
                     "canada": {"canada"}}


# --------------------------------------------------------------------------
# Location helpers
# --------------------------------------------------------------------------

def split_location(loc: str) -> tuple[str, str]:
    """"Berlin, Germany" -> ("Berlin", "germany"); "Germany" -> ("", ...)."""
    parts = [p.strip() for p in str(loc or "").split(",") if p.strip()]
    if not parts:
        return "", ""
    country = parts[-1].lower()
    city = parts[0] if len(parts) > 1 else ""
    return city, country


def _jobspy_country(country: str):
    try:
        from jobspy.model import Country
        return Country.from_string(country)
    except Exception:  # noqa: BLE001  # unknown country or jobspy missing
        return None


def location_entry(loc: str) -> dict:
    """One config.locations entry with the JobSpy sites valid there."""
    city, country = split_location(loc)
    jc = _jobspy_country(country)
    sites = ["linkedin"]
    country_indeed = None
    if jc is not None:
        country_indeed = jc.value[0].split(",")[0]
        sites.append("indeed")
        if len(jc.value) == 3:  # JobSpy only has Glassdoor where 3 values
            sites.append("glassdoor")
        if jc.name in ("USA", "CANADA"):
            sites.append("zip_recruiter")
    return {"name": loc.strip(), "region": _region_slug(country),
            "country_indeed": country_indeed, "sites": sites}


def _region_slug(country: str) -> str:
    return re.sub(r"[^a-z]+", "_", country.lower()).strip("_") or "other"


def _area(country: str) -> str | None:
    return COUNTRY_GROUPS.get(country.lower())


# --------------------------------------------------------------------------
# Proposal
# --------------------------------------------------------------------------

# "architect" is a software seniority title only in tech families; in these
# fields it is a real role title (Project Architect, Site Architect...).
_ARCHITECT_ROLE_FAMILIES = {"civil_structural", "construction_pm",
                            "quantity_surveying"}


def seniority_for_years(years: float | None,
                        families: list[str] | None = None) -> dict:
    """Which titles to drop and the experience cap, by years of experience.

    ``families`` lets construction/engineering profiles keep "architect"
    as a valid title instead of dropping it as a seniority marker.
    """
    y = 2.0 if years is None else float(years)
    if y < 1:
        exclude = ["senior", "staff", "principal", "lead", "director",
                   "head of", "vp", "architect", "manager", "chief"]
        include = ["junior", "graduate", "entry level", "associate", "trainee"]
        interns = False
    elif y < 4:
        exclude = ["senior", "staff", "principal", "lead", "director",
                   "head of", "vp", "architect", "chief"]
        include = ["junior", "entry level", "associate", "mid level",
                   "mid-level"]
        interns = True
    elif y < 8:
        exclude = ["staff", "principal", "director", "head of", "vp", "chief"]
        include = []
        interns = True
    else:
        exclude = ["director", "vp", "chief"]
        include = []
        interns = True
    if families and any(f in _ARCHITECT_ROLE_FAMILIES for f in families):
        exclude = [k for k in exclude if k != "architect"]
    cap = max(2, int(round(y)) + 3)
    return {"exclude_keywords": exclude, "include_keywords": include,
            "exclude_interns": interns, "max_years_experience": cap}


def regional_source_choices(home_location: str,
                            target_locations: list[str]) -> list[dict]:
    """Country-specific job boards for the places searched in, ticked by
    default; the person can untick them during onboarding."""
    countries = [split_location(home_location)[1]]
    countries += [split_location(t)[1] for t in target_locations]
    return [{"id": s, "country": c, "enabled": True}
            for c, sources in REGIONAL_SOURCES.items() if c in countries
            for s in sources]


def regional_board_options(families: list[str]) -> dict[str, dict]:
    """Board crawler options for the chosen role families.

    Merges each family's ``boards`` block (Jobberman categories,
    MyJobMag/HotNigerianJobs slug keywords...), deduplicating values so
    several families combine into one config.local.yaml override per
    source. Empty when no chosen family defines board options, leaving the
    shared defaults in config.yaml in charge.
    """
    merged: dict[str, dict[str, list[str]]] = {}
    for fam in families:
        boards = ROLE_FAMILIES.get(fam, {}).get("boards") or {}
        for source, options in boards.items():
            target = merged.setdefault(source, {})
            for key, values in options.items():
                bucket = target.setdefault(key, [])
                for value in values or []:
                    if value not in bucket:
                        bucket.append(value)
    return merged


def propose(analysis: CVAnalysis, home_location: str | None = None,
            target_locations: list[str] | None = None) -> dict:
    """First-draft proposal from a CV analysis (everything editable)."""
    families = pick_families(analysis.families)
    roles: list[str] = []
    terms: list[str] = []
    for f in families:
        roles += [r for r in ROLE_FAMILIES[f]["target_roles"] if r not in roles]
        terms += [t for t in ROLE_FAMILIES[f]["search_terms"][:2]
                  if t not in terms]
    home = (home_location or analysis.location_guess or "").strip()
    targets = [t.strip() for t in (target_locations or []) if t.strip()]
    return {
        "home_location": home,
        "target_locations": targets,
        "open_to_remote": True,
        "years_experience": analysis.years_experience,
        "role_families": families,
        "target_roles": roles,
        "search_terms": terms[:4],
        "boost_keywords": [s for s, _ in analysis.skills[:10]],
        "spoken_languages": list(analysis.spoken_languages),
        "profile_text": analysis.profile_text,
        "regional_sources": regional_source_choices(home, targets),
    }


def validate_proposal(p: dict) -> list[str]:
    """Human-readable problems; empty list means it can be saved."""
    problems = []
    if not str(p.get("home_location", "")).strip():
        problems.append("home_location is required, e.g. \"Lagos, Nigeria\"")
    if not str(p.get("profile_text", "")).strip():
        problems.append("profile_text is empty (the CV gave no usable text)")
    if not p.get("target_roles"):
        problems.append("add at least one target role")
    if not p.get("search_terms"):
        problems.append("add at least one search term")
    for fam in p.get("role_families", []) or []:
        if fam not in ROLE_FAMILIES:
            problems.append(f"unknown role family {fam!r}; valid: "
                            + ", ".join(ROLE_FAMILIES))
    return problems


# --------------------------------------------------------------------------
# Proposal -> files
# --------------------------------------------------------------------------

def _remote_scope(countries: list[str]) -> dict:
    home = countries[0] if countries else ""
    worldwide = ["worldwide", "anywhere", "global", "work from anywhere"]
    for c in countries:
        if c and c not in worldwide:
            worldwide.append(c)
        for t in AREA_WORLDWIDE_TERMS.get(_area(c) or "", []):
            if t not in worldwide:
                worldwide.append(t)
    own = set()
    for c in countries:
        jc = _jobspy_country(c)
        own.add(jc.name.lower() if jc else c)
    areas = {_area(c) for c in countries}
    patterns = []
    for key, pats in _RESTRICTED_BY_COUNTRY.items():
        if key in own or (key == "eu" and "europe" in areas) or (
                key == "latam" and "latin_america" in areas):
            continue
        patterns += pats
    # Generic phrasing, unless it names one of the person's countries.
    own_words = set()
    for c in countries:
        own_words |= _OWN_COUNTRY_KEYS.get(
            (_jobspy_country(c).name.lower() if _jobspy_country(c) else c),
            {c})
    own_alt = "|".join(sorted(re.escape(w) for w in own_words if w))
    for pat in _GENERIC_RESTRICTED:
        patterns.append(pat + (rf"(?!\s+(the\s+)?({own_alt})\b)" if own_alt
                               else ""))
    return {"home_country": home, "worldwide_terms": worldwide,
            "restricted_patterns": patterns}


def build_files(p: dict) -> tuple[dict, dict]:
    """(profile.yaml mapping, config.local.yaml mapping) from a proposal."""
    home = p["home_location"].strip()
    targets = [t for t in p.get("target_locations", []) if t.strip()]
    home_city, home_country = split_location(home)
    countries = [home_country] + [split_location(t)[1] for t in targets]
    countries = [c for i, c in enumerate(countries) if c and c not in countries[:i]]
    years = p.get("years_experience")
    families = list(p.get("role_families") or [])
    sen = seniority_for_years(years, families)

    locations = [location_entry(home)] + [location_entry(t) for t in targets]
    if p.get("open_to_remote", True):
        locations.append({"name": "Remote", "region": "global",
                          "country_indeed": None, "sites": ["linkedin"]})

    role_categories = []
    for f in families:
        kws = list(ROLE_FAMILIES[f]["filter_keywords"])
        role_categories.append({"id": f, "keywords": kws})
    extra_roles = [r.lower() for r in p.get("target_roles", [])
                   if not any(r.lower() in c["keywords"] for c in role_categories)]
    if extra_roles:
        role_categories.append({"id": "my_roles", "keywords": extra_roles})

    regional = {}
    selected = p.get("regional_sources")
    # An old saved proposal (or none) falls back to enabling by country.
    picked = ({r.get("id") for r in selected if r.get("enabled")}
              if selected else None)
    for src_country, sources in REGIONAL_SOURCES.items():
        for s in sources:
            regional[s] = {"enabled": (src_country in countries
                                       if picked is None else s in picked)}

    spoken = {s.lower() for s in p.get("spoken_languages", []) or []}
    local_cfg = {
        "search_terms": list(p["search_terms"]),
        "locations": locations,
        "open_to_remote": bool(p.get("open_to_remote", True)),
        "role_categories": role_categories,
        "seniority_filter": sen,
        "remote_scope": _remote_scope(countries),
        "language_gate": {"block_languages": [l for l in GATE_LANGUAGES
                                              if l not in spoken]},
        "extra_sources": regional,
    }
    local_cfg.update(regional_board_options(families))

    profile = {
        "profile_text": p["profile_text"].strip() + "\n",
        "target_roles": list(p["target_roles"]),
        "boost_keywords": list(p.get("boost_keywords") or []),
        **{k: DEFAULT_WEIGHTS[k] for k in
           ("title_boost", "keyword_boost", "keyword_boost_cap")},
        "experience_threshold_years": max(1, sen["max_years_experience"] - 1),
        **{k: DEFAULT_WEIGHTS[k] for k in
           ("experience_penalty_per_year", "experience_penalty_cap",
            "location_penalty")},
        "home_location": home_city or home_country.title(),
        "remote_worldwide_boost": DEFAULT_WEIGHTS["remote_worldwide_boost"],
        "remote_restricted_penalty": DEFAULT_WEIGHTS["remote_restricted_penalty"],
        "relocation": {"enabled": bool(targets),
                       "preferred_countries": [split_location(t)[1]
                                               for t in targets],
                       "visa_sponsorship_boost": 0.05},
        "embedding_model": DEFAULT_WEIGHTS["embedding_model"],
        "onboarding": {k: p.get(k) for k in (
            "home_location", "target_locations", "open_to_remote",
            "years_experience", "role_families", "search_terms",
            "spoken_languages", "regional_sources")},
    }
    return profile, local_cfg


class _Dumper(yaml.SafeDumper):
    pass


def _str_repr(dumper, data: str):
    style = "|" if "\n" in data else None
    return dumper.represent_scalar("tag:yaml.org,2002:str", data, style=style)


_Dumper.add_representer(str, _str_repr)

_PROFILE_HEADER = """\
# Your match profile, generated from your CV by onboard.py on {when}.
# Edit freely. Re-score after changes:  uv run score.py --rescore
# profile_text is embedded and compared against every job description;
# the other keys add boosts/penalties on top (see README "Configuration").
"""
_LOCAL_HEADER = """\
# Your personal ingestion settings, generated from your CV by onboard.py on
# {when}. Deep-merged over config.yaml (mappings merge, lists replace).
# Edit freely; changes apply on the next ingest.
"""


def _dump(header: str, data: dict) -> str:
    when = datetime.now().strftime("%Y-%m-%d %H:%M")
    return header.format(when=when) + yaml.dump(
        data, Dumper=_Dumper, sort_keys=False, allow_unicode=True, width=88)


def _preserve_unknown(existing: object, generated: dict) -> dict:
    """Keep hand-added keys (retention_days, custom sections) on re-onboard.

    Onboarding regenerates the settings it owns; anything it does not know
    about is the person's own configuration and must survive the rewrite.
    """
    if not isinstance(existing, dict):
        return dict(generated)
    out = dict(generated)
    for key, value in existing.items():
        if key not in out:
            out[key] = value
        elif isinstance(out[key], dict) and isinstance(value, dict):
            out[key] = _preserve_unknown(value, out[key])
    return out


def save_proposal(p: dict, base_dir: str | Path) -> dict[str, str]:
    """Write both files (backing up existing ones to *.bak). Returns paths.

    Unknown keys already in an existing file are preserved, so a re-run of
    onboarding cannot wipe hand-written settings such as retention_days.
    """
    problems = validate_proposal(p)
    if problems:
        raise ValueError("; ".join(problems))
    base = Path(base_dir)
    profile, local_cfg = build_files(p)
    out = {}
    for name, header, data in ((PROFILE_FILE, _PROFILE_HEADER, profile),
                               (LOCAL_CONFIG_FILE, _LOCAL_HEADER, local_cfg)):
        path = base / name
        if path.exists():
            try:
                existing = yaml.safe_load(
                    path.read_text(encoding="utf-8")) or {}
            except (OSError, yaml.YAMLError):
                existing = {}
            data = _preserve_unknown(existing, data)
            shutil.copy2(path, path.with_name(path.name + ".bak"))
        path.write_text(_dump(header, data), encoding="utf-8")
        out[name] = str(path)
    return out


def load_proposal(base_dir: str | Path) -> dict | None:
    """The saved proposal (for editing), or None when not onboarded.

    Hand-written profiles without an ``onboarding`` block still load: the
    proposal is rebuilt from their fields as far as possible.
    """
    path = Path(base_dir) / PROFILE_FILE
    if not path.exists():
        return None
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    meta = data.get("onboarding") or {}
    return {
        "home_location": meta.get("home_location") or data.get("home_location", ""),
        "target_locations": meta.get("target_locations") or [],
        "open_to_remote": meta.get("open_to_remote", True),
        "years_experience": meta.get("years_experience"),
        "role_families": meta.get("role_families") or [],
        "target_roles": data.get("target_roles") or [],
        "search_terms": meta.get("search_terms") or [],
        "boost_keywords": data.get("boost_keywords") or [],
        "spoken_languages": meta.get("spoken_languages") or [],
        "regional_sources": meta.get("regional_sources") or [],
        "profile_text": str(data.get("profile_text") or "").strip(),
    }


def is_onboarded(base_dir: str | Path) -> bool:
    return (Path(base_dir) / PROFILE_FILE).exists()
