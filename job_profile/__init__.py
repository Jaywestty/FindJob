"""CV onboarding: turn a CV into a personal JobTool profile + config.

  read_cv()        CV file -> text (PDF / DOCX / TXT, local only)
  analyze_cv()     text -> role families, skills, years, languages
  propose()        analysis -> reviewable proposal dict
  save_proposal()  proposal -> profile.yaml + config.local.yaml
"""
from .analyze import CVAnalysis, analyze_cv
from .cv_reader import CVReadError, read_cv, read_cv_bytes
from .generate import (build_files, is_onboarded, load_proposal, propose,
                       save_proposal, validate_proposal)

__all__ = ["CVAnalysis", "CVReadError", "analyze_cv", "build_files",
           "is_onboarded", "load_proposal", "propose", "read_cv",
           "read_cv_bytes", "save_proposal", "validate_proposal"]
