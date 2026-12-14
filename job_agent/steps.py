"""Built-in steps: the ones that exist without an LLM.

Phase 1 ships two. fetch_jd captures the stored job description into the
run's artifact folder so later steps (and you) can read exactly what the
agent worked from. await_plan_review pauses the run for a person to approve
that plan, which is the handoff mechanism every later phase reuses.

Later phases register CV tailoring, ATS checking, email drafting and form
filling in their own modules and add them to default_registry().
"""
from __future__ import annotations

from pathlib import Path

from .models import Handoff, StepContext, StepResult, Validation
from .registry import StepRegistry

# Below this a description is a stub, not something worth tailoring a CV to.
MIN_JD_CHARS = 80


class FetchJobDescription:
    """Write the posting's description to <artifacts>/jd.md."""

    name = "fetch_jd"

    def execute(self, ctx: StepContext) -> StepResult:
        description = str(ctx.job.get("description") or "").strip()
        if not description:
            return StepResult(status="failed",
                              detail="The stored posting has no description")
        title = str(ctx.job.get("title") or "Job")
        company = str(ctx.job.get("company") or "")
        url = str(ctx.job.get("url") or "")
        header = f"# {title}" + (f" at {company}" if company else "") + "\n\n"
        if url:
            header += f"Source: {url}\n\n"
        path = Path(ctx.artifacts_dir) / "jd.md"
        path.write_text(header + description + "\n", encoding="utf-8")
        ctx.data["jd_path"] = str(path)
        ctx.data["jd_chars"] = len(description)
        return StepResult(
            status="done",
            detail=f"captured {len(description)} characters of the job description")

    def validate(self, ctx: StepContext, result: StepResult) -> Validation:
        path = Path(str(ctx.data.get("jd_path") or ""))
        if not path.is_file():
            return Validation(False, "jd.md was not written")
        text = path.read_text(encoding="utf-8")
        if len(text) < MIN_JD_CHARS:
            return Validation(False, "jd.md is too short to tailor a CV from")
        return Validation(True, "jd.md written and readable")


class AwaitPlanReview:
    """Human gate: nothing proceeds until the person approves the plan.

    execute() parks the run with a handoff; advance(decision="approved")
    resumes it, injects data["decision"] and runs validate() before the step
    is allowed to count as done.
    """

    name = "await_plan_review"

    def execute(self, ctx: StepContext) -> StepResult:
        return StepResult(
            status="waiting",
            detail="Waiting for you to review the captured job description",
            handoff=Handoff(
                kind="review_plan",
                message=("Review the job description and the planned steps. "
                         "Approve to continue; nothing is submitted without you."),
                url=str(ctx.job.get("url") or "") or None,
            ),
        )

    def validate(self, ctx: StepContext, result: StepResult) -> Validation:
        if ctx.data.get("decision") != "approved":
            return Validation(False, "plan review was not approved")
        return Validation(True, "plan approved by the person")


def default_registry() -> StepRegistry:
    """The registry the API uses; later phases extend this function."""
    registry = StepRegistry()
    registry.register(FetchJobDescription())
    registry.register(AwaitPlanReview())
    return registry
