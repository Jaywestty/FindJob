"""HotNigerianJobs (Nigeria) ingestion via the polite crawler layer.

Observed robots.txt (2026-12-23, www.hotnigerianjobs.com/robots.txt):
  User-agent: *
  Content-Signal: search=yes,ai-train=no,use=reference
  Allow: /
  Sitemap: https://www.hotnigerianjobs.com/sitemap.xml
  (AI-training crawlers are disallowed; JobToolBot is a personal
  job-search crawler, not a training crawler.)

Consequences honored here:
- Discovery comes from the sitemap index -> weekly sitemaps
  (sitemap-<week>-<year>.xml) of /hotjobs/<id>/<slug>.html postings with
  lastmod timestamps. The index holds a year of sitemaps and weekly files
  can be large, so only sub-sitemaps fresh within ``days`` are read
  (newest first, capped at MAX_FRESH_SITEMAPS).
- Slugs carry the job title, so candidates are prefiltered by hyphen-token
  against the configured slug_keywords before the existing-URL skip and
  the max_jobs cap.
- Detail pages carry schema.org JobPosting JSON-LD (title,
  hiringOrganization.name, datePosted, jobLocation, description).
  extract_jobposting() reads them; extract_fallback() covers pages
  without JSON-LD or with an empty JSON-LD description.
- All fetches go through Crawler (robots.txt, per-host rate limit, shared
  detail-fetch cap). Requests never use query strings.

Config (config.yaml ``hotnigerianjobs`` block): sitemap_url (default the
sitemap index), slug_keywords (default [] = fail-closed: no jobs, with a
warning), days (lastmod freshness, default 30), max_jobs, region_tag
(default nigeria).
"""
from __future__ import annotations

import logging
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone

from bs4 import BeautifulSoup

from ..crawler import (Crawler, clean_html, existing_urls, extract_fallback,
                       extract_jobposting)
from ..models import Job
from ..timeutil import normalize_timestamp

log = logging.getLogger(__name__)

DEFAULT_SITEMAP = "https://www.hotnigerianjobs.com/sitemap.xml"
JOB_URL_RE = re.compile(
    r"^https://www\.hotnigerianjobs\.com/hotjobs/\d+/[^/?#]+\.html$")
MAX_FRESH_SITEMAPS = 8
# Some government postings keep only the qualification line in their
# JSON-LD; below this length the page body is preferred when it is longer.
MIN_DESCRIPTION_CHARS = 300


def _body_description(html: str) -> str:
    """Main posting text (the first job card), cleaned; "" when not found."""
    soup = BeautifulSoup(html, "html.parser")
    for junk in soup(["script", "style", "nav", "header", "footer"]):
        junk.decompose()
    el = (soup.select_one(".jobdetails_left_col .mycase")
          or soup.select_one(".jobdetails_left_col"))
    return clean_html(str(el)) if el else ""


def _slug_tokens(url: str) -> list[str]:
    slug = url.rstrip("/").rsplit("/", 1)[-1].lower()
    return [t for t in re.split(r"[^a-z0-9]+", slug) if t]


def _slug_kept(url: str, keywords: list[str]) -> bool:
    """Hyphen-token match: token equals or starts with a keyword."""
    toks = _slug_tokens(url)
    for kw in keywords:
        kw = str(kw).strip().lower()
        if not kw:
            continue
        for tok in toks:
            if tok == kw or tok.startswith(kw):
                return True
    return False


def _local(tag: str) -> str:
    return str(tag).split("}")[-1].lower()


def _child_text(item: ET.Element, name: str) -> str:
    for child in item:
        if _local(child.tag) == name:
            return (child.text or "").strip()
    return ""


def _fresh_sitemaps(crawler: Crawler, index_url: str,
                    days: int | None) -> list[str]:
    """Sub-sitemap URLs whose lastmod is within ``days``, newest first.

    A plain urlset URL is returned as-is. An index with no parseable
    dated entries falls back to its first MAX_FRESH_SITEMAPS entries.
    """
    xml = crawler.fetch(index_url)
    if not xml:
        return []
    try:
        root = ET.fromstring(xml.encode("utf-8"))
    except ET.ParseError as exc:
        log.warning("HotNigerianJobs: bad sitemap index %s: %s",
                    index_url, exc)
        return []
    tag = _local(root.tag)
    if tag == "urlset":
        return [index_url]
    if tag != "sitemapindex":
        log.warning("HotNigerianJobs: %s is not a sitemap index/urlset",
                    index_url)
        return []
    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)
              if days is not None and days >= 0 else None)
    fresh: list[tuple[datetime, str]] = []
    undated: list[str] = []
    for item in root:
        if _local(item.tag) != "sitemap":
            continue
        loc = _child_text(item, "loc")
        if not loc:
            continue
        lm = _child_text(item, "lastmod")
        if not lm:
            undated.append(loc)
            continue
        try:
            dt = datetime.fromisoformat(lm.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
        except ValueError:
            continue
        if cutoff is None or dt >= cutoff:
            fresh.append((dt, loc))
    fresh.sort(key=lambda pair: pair[0], reverse=True)
    urls = [loc for _, loc in fresh]
    if not urls and not fresh and undated:
        urls = undated[:MAX_FRESH_SITEMAPS]
    elif len(urls) > MAX_FRESH_SITEMAPS:
        urls = urls[:MAX_FRESH_SITEMAPS]
    log.info("HotNigerianJobs: %d fresh sitemap(s) of %s",
             len(urls), index_url)
    return urls


def fetch_hotnigerianjobs_jobs(db_path: str = "jobs.db",
                               sitemap_url: str = DEFAULT_SITEMAP,
                               slug_keywords: list[str] | None = None,
                               days: int | None = 30,
                               max_jobs: int = 60,
                               max_detail_fetches: int = 150,
                               default_delay_seconds: float = 1.5,
                               region_tag: str = "nigeria",
                               user_agent: str = "") -> list[Job]:
    """Discover /hotjobs/ URLs from recent sitemaps; fetch new ones.

    All bounds come from arguments (ingest passes config.yaml values).
    URLs already in jobs.db are skipped before any detail fetch.
    """
    keywords = [k for k in (slug_keywords or []) if str(k).strip()]
    if not keywords:
        log.warning("HotNigerianJobs: no slug_keywords configured; fetching "
                    "nothing (fail-closed on a generalist sitemap)")
        return []
    crawler = Crawler(source_name="hotnigerianjobs",
                      max_detail_fetches=max_detail_fetches,
                      default_delay_seconds=default_delay_seconds,
                      user_agent=user_agent)
    try:
        sitemaps = _fresh_sitemaps(crawler, sitemap_url, days)
        entries: list[tuple[str, str | None]] = []
        for sm in sitemaps:
            entries.extend(crawler.read_sitemap(sm, days=days))
    except Exception as exc:  # noqa: BLE001
        log.error("HotNigerianJobs sitemap fetch failed: %s", exc)
        raise
    candidates: dict[str, str | None] = {}
    for url, lastmod in entries:
        if not JOB_URL_RE.match(url) or "?" in url:
            continue
        if not _slug_kept(url, keywords):
            continue
        prev = candidates.get(url)
        if url not in candidates or (
                lastmod and (not prev or lastmod > prev)):
            candidates[url] = lastmod
    log.info("HotNigerianJobs: %d /hotjobs/ url(s) match slug keywords "
             "from %d sitemap(s)", len(candidates), len(sitemaps))
    if not candidates:
        return []
    urls = sorted(candidates, key=lambda u: candidates[u] or "",
                  reverse=True)
    seen = existing_urls(db_path, urls)
    todo = [u for u in urls if u not in seen][:max(0, max_jobs)]
    log.info("HotNigerianJobs: %d new url(s) to fetch (%d already in DB)",
             len(todo), len(seen))
    jobs: list[Job] = []
    for url in todo:
        try:
            html = crawler.fetch_detail(url)
        except Exception as exc:  # noqa: BLE001
            log.warning("HotNigerianJobs detail fetch failed for %s: %s",
                        url, exc)
            continue
        if not html:
            continue
        try:
            ld = extract_jobposting(html)
            if ld and (ld.get("title") or ld.get("description")):
                desc = (ld.get("description") or "").strip()
                if len(desc) < MIN_DESCRIPTION_CHARS:
                    body = _body_description(html)
                    if len(body) > len(desc):
                        desc = body
                job = Job(
                    title=ld.get("title") or "",
                    company=ld.get("company") or "HotNigerianJobs",
                    description=desc[:8000],
                    location=ld.get("location") or "",
                    url=url,
                    posted_date=normalize_timestamp(
                        ld.get("date_posted") or candidates.get(url)),
                    source="hotnigerianjobs",
                    region=region_tag,
                    is_remote=bool(ld.get("is_remote")),
                    salary_min=ld.get("salary_min"),
                    salary_max=ld.get("salary_max"),
                )
            else:
                fb = extract_fallback(html)
                if not fb["title"]:
                    continue
                job = Job(
                    title=fb["title"],
                    company="HotNigerianJobs",
                    description=clean_html(fb["description"])[:8000],
                    location="",
                    url=url,
                    posted_date=normalize_timestamp(candidates.get(url)),
                    source="hotnigerianjobs",
                    region=region_tag,
                    is_remote=False,
                )
            if job.title and job.description:
                if "job not found" in job.title.lower():
                    continue  # expired posting still present in the sitemap
                jobs.append(job.clean())
        except Exception as exc:  # noqa: BLE001
            log.warning("Skipping malformed hotnigerianjobs page %s: %s",
                        url, exc)
    return jobs
