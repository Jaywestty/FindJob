"""Application agent: a Plan -> Execute -> Validate workflow over a job
application.

Phase 1 is the engine and ledger: a step registry, a resumable run loop,
SQLite persistence owned by the API, and HTTP endpoints to drive it. It is
deliberately LLM-free; CV tailoring, email drafting and browser form filling
plug in as registered steps in later phases. See docs/AGENT_WORKFLOW.md.
"""
from __future__ import annotations

from .models import Handoff, StepContext, StepResult, Validation
from .registry import StepRegistry

__all__ = ["Handoff", "StepContext", "StepResult", "Validation",
           "StepRegistry"]
