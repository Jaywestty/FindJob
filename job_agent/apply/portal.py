"""Know the application portal before driving it.

A URL tells us a lot: Greenhouse, Lever and Ashby forms are public and
short, while Workday, LinkedIn and Indeed sit behind an account. That
decides whether a run needs a login handoff, what the person is asked to
do, and which fields to expect. Pure lookups, so this is trivially
testable and a new board is one entry.
"""
from __future__ import annotations

DEFAULT_PLATFORM = "generic"

# platform -> how it behaves. "login" means the site normally asks for an
# account before an application can be completed.
PLATFORMS: dict[str, dict] = {
    "greenhouse": {
        "label": "Greenhouse", "login": False,
        "notes": "Short public form: upload the CV, answer a few custom "
                 "questions, submit."},
    "lever": {
        "label": "Lever", "login": False,
        "notes": "Public form with résumé upload and free-text questions."},
    "ashby": {
        "label": "Ashby", "login": False,
        "notes": "Public form; some postings add a few screening questions."},
    "workable": {
        "label": "Workable", "login": False,
        "notes": "Public form with CV upload."},
    "smartrecruiters": {
        "label": "SmartRecruiters", "login": False,
        "notes": "Public form; may ask you to create an account at the end."},
    "workday": {
        "label": "Workday", "login": True,
        "notes": "Account-based: you will be asked to register or sign in "
                 "before the application."},
    "linkedin": {
        "label": "LinkedIn", "login": True,
        "notes": "Easy Apply needs your LinkedIn session; some postings "
                 "redirect to the company's own form."},
    "indeed": {
        "label": "Indeed", "login": True,
        "notes": "Indeed Apply needs your Indeed session or an account."},
    "jobberman": {
        "label": "Jobberman", "login": True,
        "notes": "Account-based application."},
    "myjobmag": {
        "label": "MyJobMag", "login": False,
        "notes": "Mostly public application forms or an email address."},
    "generic": {
        "label": "Company site", "login": False,
        "notes": "Unknown form: look for an Apply button, a CV upload and "
                 "an account prompt."},
}

# Substring -> platform, checked against the lowercased URL.
_HOSTS: dict[str, tuple[str, ...]] = {
    "greenhouse": ("greenhouse.io",),
    "lever": ("lever.co",),
    "ashby": ("ashbyhq.com",),
    "workable": ("workable.com",),
    "smartrecruiters": ("smartrecruiters.com",),
    "workday": ("myworkdayjobs.com", "workday.com"),
    "linkedin": ("linkedin.com",),
    "indeed": ("indeed.com",),
    "jobberman": ("jobberman.com",),
    "myjobmag": ("myjobmag.com",),
}


def detect_platform(url: str | None) -> str:
    """Which portal this posting lives on, or 'generic'."""
    haystack = (url or "").lower()
    for platform, hosts in _HOSTS.items():
        if any(host in haystack for host in hosts):
            return platform
    return DEFAULT_PLATFORM


def platform_info(platform: str) -> dict:
    """Label, login expectation and a one-line note for a platform."""
    return PLATFORMS.get(platform, PLATFORMS[DEFAULT_PLATFORM])


def login_required(platform: str) -> bool:
    return bool(platform_info(platform).get("login"))
