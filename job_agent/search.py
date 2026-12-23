"""Discovery-side logic for /jobsearch: the boolean search plan, the
24-hour window guard and storing found postings through the API.

The browser work stays with the agent - this module only builds what the
agent should open and validates what it brings back. The applying is
job_agent/hunt.py; this is the intake in front of it.

Everything here is deterministic: profile roles plus the ``jobsearch``
config section in, per-platform queries and URLs out; a found posting in,
a stored (or rejected) board row out. tests/test_search.py uses a fake
client; jobsearch.py wires the real HTTP client.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Any, Protocol
from urllib.parse import urlencode

DEFAULT_WINDOW_HOURS = 24
PLATFORMS = ("linkedin", "x", "google")


class SearchClient(Protocol):
    """The API calls storing a found posting needs.

    jobsearch.ApiClient implements them; tests pass a fake.
    """

    def create_job(self, payload: dict[str, Any]) -> dict[str, Any]: ...
    def rescore(self) -> dict[str, Any]: ...


# --------------------------------------------------------------------------
# Boolean queries and platform URLs
# --------------------------------------------------------------------------

def phrase(term: str) -> str:
    """A term as one boolean atom: quoted when it has spaces."""
    cleaned = " ".join(str(term).split())
    return f'"{cleaned}"' if " " in cleaned else cleaned


def _group(terms: list[str]) -> str:
    """OR-ed terms; a single term needs no parentheses."""
    rendered = [phrase(t) for t in terms]
    return rendered[0] if len(rendered) == 1 else "(" + " OR ".join(rendered) + ")"


def boolean_query(roles: list[str], must_have: list[str] | None = None,
                  exclude: list[str] | None = None,
                  platform: str = "linkedin") -> str:
    """The boolean search string for one platform.

    Roles are OR-ed (any target role), ``must_have`` is AND-ed as another
    OR group and ``exclude`` is negated. LinkedIn understands
    ``NOT (...)``; X and Google only reliably exclude with ``-term``, so
    every excluded term gets its own minus there.
    """
    roles = [r for r in roles if str(r).strip()]
    must_have = [m for m in (must_have or []) if str(m).strip()]
    exclude = [e for e in (exclude or []) if str(e).strip()]
    parts: list[str] = []
    if roles:
        parts.append(_group(roles))
    if must_have:
        parts.append(_group(must_have))
    if exclude:
        if platform == "linkedin":
            parts.append("NOT " + _group(exclude))
        else:
            parts.extend("-" + phrase(e) for e in exclude)
    return " ".join(parts)


def linkedin_url(query: str, location: str = "",
                 remote: bool = False) -> str:
    """LinkedIn jobs search, already filtered to the past 24 hours."""
    params = {"keywords": query, "f_TPR": "r86400", "sortBy": "DD"}
    if location:
        params["location"] = location
    if remote:
        params["f_WT"] = "2"
    return "https://www.linkedin.com/jobs/search/?" + urlencode(params)


def x_url(query: str, since: date | None = None) -> str:
    """X search on the Latest tab; ``since:`` is day-granular, so the
    agent still drops posts older than the window by their timestamp."""
    q = query.strip()
    if since is not None:
        q = f"{q} since:{since.isoformat()}".strip()
    return "https://x.com/search?" + urlencode({"q": q, "f": "live"})


def google_url(query: str) -> str:
    """A Google web search limited to the past day (qdr:d)."""
    q = f"{query} (job OR hiring)".strip()
    return "https://www.google.com/search?" + urlencode({"q": q, "tbs": "qdr:d"})


@dataclass
class SearchQuery:
    """One page to open in the browser, with what it searches for."""
    platform: str
    query: str
    url: str
    window_hours: int = DEFAULT_WINDOW_HOURS
    location: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {"platform": self.platform, "query": self.query,
                "url": self.url, "window_hours": self.window_hours,
                "location": self.location}


def search_locations(home: str, extra: object = None) -> list[str]:
    """Home location first, then the configured extras, deduped.

    An empty result is [""] - one search without a location filter - so
    LinkedIn always gets at least one entry.
    """
    if isinstance(extra, str):
        extra = [extra]
    ordered: list[str] = []
    for raw in [home] + list(extra or []):
        loc = " ".join(str(raw or "").split())
        if loc and loc.lower() not in {o.lower() for o in ordered}:
            ordered.append(loc)
    return ordered or [""]


def search_plan(roles: list[str], location: str = "",
                section: dict[str, Any] | None = None,
                platforms: list[str] | None = None,
                today: date | None = None) -> list[SearchQuery]:
    """One entry per search to open, from roles + the jobsearch section.

    ``platforms`` overrides ``jobsearch.platforms`` for one call. LinkedIn
    is searched once per location - your home location first, then
    ``jobsearch.locations`` (e.g. European Union, APAC) - so one run
    covers several regions; the agent works through them one at a time.
    With ``x_home: true`` an extra entry sweeps the signed-in home
    timeline.
    """
    section = dict(section or {})
    boolean = dict(section.get("boolean") or {})
    window = int(section.get("window_hours", DEFAULT_WINDOW_HOURS))
    today = today or date.today()
    since = today - timedelta(days=1)
    wanted = [str(p).strip().lower() for p in
              (platforms or section.get("platforms") or ["linkedin", "x"])]
    locations = search_locations(location, section.get("locations"))
    out: list[SearchQuery] = []
    for platform in wanted:
        if platform not in PLATFORMS:
            raise ValueError(
                f"unknown platform {platform!r} (choose from {', '.join(PLATFORMS)})")
        query = boolean_query(roles, boolean.get("must_have") or [],
                              boolean.get("exclude") or [], platform=platform)
        if platform == "linkedin":
            for loc in locations:
                out.append(SearchQuery(
                    platform="linkedin", query=query,
                    url=linkedin_url(query, location=loc,
                                     remote=bool(section.get("remote"))),
                    window_hours=window, location=loc))
        elif platform == "x":
            out.append(SearchQuery(platform="x", query=query,
                                   url=x_url(query, since=since),
                                   window_hours=window))
        else:
            out.append(SearchQuery(platform="google", query=query,
                                   url=google_url(query),
                                   window_hours=window))
    if bool(section.get("x_home")) and "x" in wanted:
        out.append(SearchQuery(platform="x_home", query="home timeline",
                               url="https://x.com/home", window_hours=window))
    return out


# --------------------------------------------------------------------------
# The 24-hour window
# --------------------------------------------------------------------------

_RELATIVE = re.compile(r"(\d+)\s*(minute|hour|day|week)s?\s*ago")


def parse_posted(value: object,
                 now: datetime | None = None) -> datetime | None:
    """Best-effort posted timestamp (UTC).

    Accepts ISO dates/datetimes and the relative labels the boards render
    ("3 hours ago", "2 days ago", "yesterday"). Returns None when the
    value is missing or unreadable.
    """
    if value is None:
        return None
    text = str(value).strip().lower()
    if not text:
        return None
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    match = _RELATIVE.fullmatch(text)
    if match:
        n, unit = int(match.group(1)), match.group(2)
        delta = {"minute": timedelta(minutes=n), "hour": timedelta(hours=n),
                 "day": timedelta(days=n), "week": timedelta(weeks=n)}[unit]
        return now - delta
    if text in ("just now", "now", "today"):
        return now
    if text == "yesterday":
        return now - timedelta(days=1)
    try:
        parsed = datetime.fromisoformat(text.replace("z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def within_window(posted: object, now: datetime | None = None,
                  window_hours: int = DEFAULT_WINDOW_HOURS) -> bool:
    """The posting is inside the freshness window.

    Missing or unreadable dates are not fresh: the hunt queue skips
    undated jobs anyway, so storing one would only create noise. A
    timestamp slightly in the future (clock skew on the board) counts as
    fresh.
    """
    ts = parse_posted(posted, now=now)
    if ts is None:
        return False
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    return now - ts <= timedelta(hours=int(window_hours))


# --------------------------------------------------------------------------
# Storing what the browser found
# --------------------------------------------------------------------------

@dataclass
class FoundJob:
    """One posting the browser found, as the agent writes it to found.json."""
    url: str
    title: str = ""
    company: str = ""
    location: str = ""
    description: str = ""
    posted_date: str | None = None
    platform: str = ""

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "FoundJob":
        url = str(raw.get("url") or "").strip()
        if not url:
            raise ValueError(f"found posting without a url: {raw!r}")
        posted = raw.get("posted_date")
        return cls(url=url, title=str(raw.get("title") or ""),
                   company=str(raw.get("company") or ""),
                   location=str(raw.get("location") or ""),
                   description=str(raw.get("description") or ""),
                   posted_date=None if posted in (None, "") else str(posted),
                   platform=str(raw.get("platform") or ""))


def store_found(client: SearchClient, found: list[FoundJob],
                now: datetime | None = None,
                window_hours: int = DEFAULT_WINDOW_HOURS,
                force: bool = False,
                rescore: bool = True) -> dict[str, Any]:
    """Store every fresh posting on the boards and report per posting.

    Stale or undated postings are rejected unless ``force``. The API is
    idempotent on the URL, so a link already stored returns its existing
    job id; a second sighting inside the same batch is reported as
    ``duplicate`` (a link seen in an earlier session comes back as
    ``stored`` with the same id). When anything was stored, a rescore is
    triggered so the hunt queue can rank the new rows.
    """
    results: list[dict[str, Any]] = []
    seen: set[int] = set()
    stored = duplicates = rejected = 0
    for item in found:
        ts = parse_posted(item.posted_date, now=now)
        if not force and not within_window(item.posted_date, now=now,
                                           window_hours=window_hours):
            rejected += 1
            reason = (f"posted {item.posted_date} is outside the "
                      f"{int(window_hours)}h window"
                      if ts is not None else "no readable posting date")
            results.append({"url": item.url, "status": "rejected",
                            "reason": reason})
            continue
        job = client.create_job({
            "url": item.url, "title": item.title, "company": item.company,
            "location": item.location, "description": item.description,
            "posted_date": ts.isoformat() if ts else item.posted_date,
        })
        job_id = int(job["id"])
        if job_id in seen:
            duplicates += 1
            results.append({"url": item.url, "job_id": job_id,
                            "status": "duplicate"})
            continue
        seen.add(job_id)
        stored += 1
        results.append({"url": item.url, "job_id": job_id, "status": "stored"})
    rescored = False
    if stored and rescore:
        client.rescore()
        rescored = True
    return {"stored": stored, "duplicate": duplicates,
            "rejected": rejected, "rescored": rescored, "results": results}
