"""Application executors: how a prepared application reaches the employer.

Phase 3 ships email: a draft plus a ready-to-send .eml, opened in the
person's mail app; the person sends. Phase 4 adds browser form filling with
login handoffs.
"""
from __future__ import annotations

from .email import (ATTACHMENT_KINDS, EmailDraftError, EmailInstructions,
                    build_body, build_subject, extract_email_instructions,
                    load_draft, open_in_mail_app, read_eml,
                    validate_email_draft, write_email_brief, write_eml)
from .form import (COMMON_QUESTIONS, build_fields, classify_links,
                   render_pack_markdown, split_name)
from .portal import detect_platform, login_required, platform_info

__all__ = ["ATTACHMENT_KINDS", "EmailDraftError", "EmailInstructions",
           "build_body", "build_subject", "extract_email_instructions",
           "load_draft", "open_in_mail_app", "read_eml",
           "validate_email_draft", "write_email_brief", "write_eml",
           "COMMON_QUESTIONS", "build_fields", "classify_links",
           "render_pack_markdown", "split_name", "detect_platform",
           "login_required", "platform_info"]
