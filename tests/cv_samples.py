"""Shared fixtures for the CV pipeline tests: one realistic base CV and one
job description.

Not a test module (no ``test_`` prefix), so unittest discovery ignores it.
Tests import it as ``tests.cv_samples`` from the repository root.
"""
import copy

BASE_CV = {
    "contact": {
        "name": "Ada Example",
        "email": "ada@example.com",
        "phone": "+1 555 0100",
        "location": "San Francisco, USA",
        "links": ["github.com/adaexample"],
    },
    "headline": "Backend Engineer",
    "summary": "Backend engineer with five years building Python services.",
    "experience": [
        {
            "title": "Senior Backend Engineer",
            "company": "Acme Analytics",
            "location": "Remote",
            "start": "2023-01",
            "end": "present",
            "bullets": [
                "Rebuilt the ingestion pipeline in Python, cutting a 40 minute job to 6 minutes.",
                "Designed the PostgreSQL schema behind a reporting API serving 200 customers.",
                "Mentored two junior engineers and ran the hiring loop.",
            ],
        },
        {
            "title": "Backend Engineer",
            "company": "Nimbus Systems",
            "location": "Berlin, Germany",
            "start": "2020-06",
            "end": "2022-12",
            "bullets": [
                "Built REST APIs in Django used by 15 internal teams.",
                "Added Redis caching that reduced p95 latency from 800ms to 120ms.",
            ],
        },
    ],
    "skills": [
        {"group": "Languages", "items": ["Python", "SQL"]},
        {"group": "Frameworks", "items": ["FastAPI", "Django"]},
        {"group": "Data", "items": ["PostgreSQL", "Redis", "Docker"]},
    ],
    "education": [
        {"school": "Example University", "degree": "BSc Computer Science",
         "start": "2016", "end": "2020"},
    ],
    "projects": [
        {"name": "Open Ledger",
         "bullets": ["Built a double-entry accounting library in Python."]},
    ],
    "certifications": ["AWS Certified Solutions Architect"],
}

JD = """Backend Engineer at Acme Corp

We are hiring a backend engineer to own our ingestion platform.

Requirements:
- 3+ years of experience building production Python services
- Strong PostgreSQL and FastAPI skills
- Experience with Docker and Redis

Responsibilities:
- Design and ship REST APIs used by internal teams
- Improve the reliability of our data pipeline
- Review code and mentor engineers
"""

# The same posting, applied to by email: the route detector and the
# requirements extractor both have to find the address.
EMAIL_JD = JD + "\nSend your CV to jobs@acmecorp.com to apply.\n"


def base_cv() -> dict:
    """A fresh copy, so a test can mutate it without leaking into others."""
    return copy.deepcopy(BASE_CV)
