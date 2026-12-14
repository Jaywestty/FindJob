"""Application executors: how a prepared application reaches the employer.

Phase 3 ships email (a draft plus a ready-to-send .eml; the person sends).
Phase 4 adds browser form filling with login handoffs.
"""
from __future__ import annotations

from .email import (EmailDraftError, build_body, build_subject, load_draft,
                    read_eml, validate_email_draft, write_eml)

__all__ = ["EmailDraftError", "build_body", "build_subject", "load_draft",
           "read_eml", "validate_email_draft", "write_eml"]
