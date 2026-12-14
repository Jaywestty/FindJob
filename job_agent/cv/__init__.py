"""CV tailoring pipeline: base CV -> requirements -> tailored CV -> ATS
report -> rendered files, plus an optional cover letter.

Everything here is deterministic and local. The only LLM-shaped input is an
optional draft file in the run folder (tailored_cv.yaml, cover_letter.md)
that the OpenCode agent writes from the brief; guards check it against the
base CV before anything is rendered.
"""
from __future__ import annotations

from .base import BaseCV, CVFormatError, load_base_cv, parse_base_cv
from .requirements import Requirements, extract_requirements
from .tailor import (DraftRejected, TailoredCV, deterministic_tailoring,
                     tailor)

__all__ = ["BaseCV", "CVFormatError", "load_base_cv", "parse_base_cv",
           "Requirements", "extract_requirements", "DraftRejected",
           "TailoredCV", "deterministic_tailoring", "tailor"]
