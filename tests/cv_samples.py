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


# --------------------------------------------------------------------------
# Data entry: a non-engineering field, to prove the pipeline is not wired to
# software roles only.
# --------------------------------------------------------------------------

DATA_ENTRY_BASE_CV = {
    "contact": {
        "name": "Bola Example",
        "email": "bola@example.com",
        "phone": "+234 802 000 0000",
        "location": "Lagos, Nigeria",
        "links": [],
    },
    "headline": "Data Entry Specialist",
    "summary": "Data entry specialist with four years keeping records accurate.",
    "experience": [
        {
            "title": "Data Entry Clerk",
            "company": "Zenith Records",
            "location": "Lagos, Nigeria",
            "start": "2022-01",
            "end": "present",
            "bullets": [
                "Entered 500+ invoices a week into the accounting system at 99% accuracy.",
                "Cleaned and verified customer records in Microsoft Excel.",
                "Trained two new clerks on the filing and verification process.",
            ],
        },
        {
            "title": "Administrative Assistant",
            "company": "XYZ Services",
            "location": "Lagos, Nigeria",
            "start": "2020-03",
            "end": "2021-12",
            "bullets": [
                "Typed reports and maintained a shared spreadsheet of vendors.",
                "Managed incoming email and the paper filing system.",
            ],
        },
    ],
    "skills": [
        {"group": "Tools", "items": ["Excel", "Word", "Google Sheets"]},
        {"group": "Work", "items": ["Data entry", "Typing 60 wpm",
                                   "Records management"]},
    ],
    "education": [
        {"school": "University of Lagos", "degree": "BSc Accounting",
         "start": "2015", "end": "2019"},
    ],
    "projects": [],
    "certifications": [],
}

DATA_ENTRY_JD = """Data Entry Clerk at Acme Logistics

We are hiring a data entry clerk to keep our shipment records accurate.

Requirements:
- 2+ years of data entry experience
- Fast, accurate typing (50+ wpm)
- Strong Microsoft Excel skills
- Attention to detail

Responsibilities:
- Enter shipment and invoice data into our system
- Verify and correct records
- Keep spreadsheets and filing up to date
"""


def data_entry_base_cv() -> dict:
    """A fresh copy of the data entry base CV."""
    return copy.deepcopy(DATA_ENTRY_BASE_CV)
