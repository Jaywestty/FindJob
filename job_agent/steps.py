"""Built-in steps: the agent's capabilities, registered by name.

No step calls an LLM. Reasoning-shaped work (rewriting the CV, the letter)
is an optional artifact the OpenCode agent writes into the run folder from
a brief; these steps generate the brief, validate the artifact against the
base CV and render the result. That keeps the pipeline deterministic,
local-first and testable, and the agent stays the reasoning layer.

Later phases register email drafting and browser form filling here.
"""
from __future__ import annotations

import json
from pathlib import Path

from .models import Handoff, StepContext, StepResult, Validation
from .registry import StepRegistry

# Below this a description is a stub, not something worth tailoring a CV to.
MIN_JD_CHARS = 80


def _read_json(path: str | Path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _write_json(path: str | Path, data) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n",
                      encoding="utf-8")
    return target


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


class ExtractRequirements:
    """Posting text -> requirements.json (skills, keywords, years, duties)."""

    name = "extract_requirements"

    def execute(self, ctx: StepContext) -> StepResult:
        from .cv.requirements import extract_requirements

        description = str(ctx.job.get("description") or "").strip()
        if not description:
            return StepResult(
                status="failed",
                detail="The posting has no description to extract requirements from")
        reqs = extract_requirements(description,
                                    title=str(ctx.job.get("title") or ""),
                                    company=str(ctx.job.get("company") or ""))
        path = _write_json(Path(ctx.artifacts_dir) / "requirements.json",
                           reqs.to_dict())
        ctx.data["requirements_path"] = str(path)
        return StepResult(
            status="done",
            detail=(f"{len(reqs.skills)} skill(s), {len(reqs.keywords)} "
                    f"keyword(s), {len(reqs.must_have)} must-have line(s)"))

    def validate(self, ctx: StepContext, result: StepResult) -> Validation:
        path = Path(str(ctx.data.get("requirements_path") or ""))
        if not path.is_file():
            return Validation(False, "requirements.json was not written")
        try:
            data = _read_json(path)
        except ValueError:
            return Validation(False, "requirements.json is not valid JSON")
        if not data.get("keywords"):
            return Validation(False, "no keywords were extracted from the posting")
        return Validation(True, "requirements.json written")


class TailorCV:
    """Base CV + requirements -> tailored CV, rendered as md/txt/docx.

    The optional tailored_cv.yaml draft (written from tailoring_brief.md) is
    validated against the base CV before it is merged.
    """

    name = "tailor_cv"

    def execute(self, ctx: StepContext) -> StepResult:
        from .cv.base import CVFormatError, load_base_cv
        from .cv.render import write_cv
        from .cv.requirements import Requirements
        from .cv.tailor import DraftRejected, load_draft, tailor, write_brief

        try:
            base = load_base_cv(ctx.base_cv_path)
        except CVFormatError as exc:
            return StepResult(status="failed", detail=str(exc))
        reqs_path = Path(str(ctx.data.get("requirements_path") or ""))
        if not reqs_path.is_file():
            return StepResult(
                status="failed",
                detail="requirements.json is missing; run extract_requirements first")
        reqs = Requirements.from_dict(_read_json(reqs_path))
        artifacts = Path(ctx.artifacts_dir)
        write_brief(base, reqs, artifacts / "tailoring_brief.md")
        try:
            draft = load_draft(artifacts / "tailored_cv.yaml")
            tailored = tailor(base, reqs, draft)
        except DraftRejected as exc:
            return StepResult(
                status="failed",
                detail="tailored_cv.yaml rejected: "
                       + "; ".join(exc.violations[:6]))
        path = _write_json(artifacts / "tailored_cv.json", tailored.to_dict())
        files = write_cv(tailored, artifacts)
        ctx.data.update({"tailored_path": str(path), "cv_md": files["md"],
                         "cv_txt": files["txt"], "cv_docx": files["docx"]})
        bullets = sum(len(role.bullets) for role in tailored.experience)
        return StepResult(
            status="done",
            detail=f"tailored {bullets} bullet(s) and wrote cv.md, cv.txt and cv.docx")

    def validate(self, ctx: StepContext, result: StepResult) -> Validation:
        for key in ("tailored_path", "cv_docx", "cv_txt"):
            if not Path(str(ctx.data.get(key) or "")).is_file():
                return Validation(False, f"{key} was not written")
        from docx import Document

        try:
            doc = Document(str(ctx.data["cv_docx"]))
        except Exception as exc:  # noqa: BLE001
            return Validation(False, f"cv.docx cannot be reopened: {exc}")
        if doc.tables or doc.inline_shapes:
            return Validation(
                False, "cv.docx contains a table or image, which ATS parsers drop")
        return Validation(True, "tailored CV rendered and re-readable")


class AtsCheck:
    """Score the rendered CV and write ats_report.json."""

    name = "ats_check"

    def execute(self, ctx: StepContext) -> StepResult:
        from .cv.ats import check_ats
        from .cv.base import CVFormatError, load_base_cv
        from .cv.requirements import Requirements
        from .cv.tailor import TailoredCV

        reqs_path = Path(str(ctx.data.get("requirements_path") or ""))
        tailored_path = Path(str(ctx.data.get("tailored_path") or ""))
        if not reqs_path.is_file() or not tailored_path.is_file():
            return StepResult(
                status="failed",
                detail="requirements.json/tailored_cv.json missing; run the earlier steps first")
        reqs = Requirements.from_dict(_read_json(reqs_path))
        cv = TailoredCV.from_dict(_read_json(tailored_path))
        aliases: dict[str, list[str]] = {}
        try:
            base = load_base_cv(ctx.base_cv_path)
            aliases = {term: base.aliases_for(term) for term in reqs.terms()}
        except CVFormatError:
            pass  # coverage falls back to exact spellings
        report = check_ats(cv, reqs, docx_path=ctx.data.get("cv_docx"),
                           aliases=aliases)
        path = _write_json(Path(ctx.artifacts_dir) / "ats_report.json",
                           report.to_dict())
        ctx.data.update({"ats_report_path": str(path),
                         "ats_score": report.score,
                         "ats_errors": report.errors})
        return StepResult(
            status="done",
            detail=(f"ATS score {report.score}/100, keyword coverage "
                    f"{report.coverage:.0f}%, {len(report.errors)} error(s), "
                    f"{len(report.warnings)} warning(s)"))

    def validate(self, ctx: StepContext, result: StepResult) -> Validation:
        errors = ctx.data.get("ats_errors") or []
        if errors:
            return Validation(False, "; ".join(str(e) for e in errors[:5]))
        if ctx.data.get("ats_score") is None:
            return Validation(False, "ats_report.json was not produced")
        return Validation(True, "ATS report has no blocking issues")


class WriteCoverLetter:
    """Compose and render the cover letter (txt + docx).

    Uses cover_letter.md when the agent wrote one, after checking it against
    the base CV; otherwise the deterministic template.
    """

    name = "write_cover_letter"

    def execute(self, ctx: StepContext) -> StepResult:
        from .cv.base import CVFormatError, load_base_cv
        from .cv.cover import (build_cover_letter, validate_cover_letter,
                               write_cover_letter)
        from .cv.requirements import Requirements
        from .cv.tailor import TailoredCV

        try:
            base = load_base_cv(ctx.base_cv_path)
        except CVFormatError as exc:
            return StepResult(status="failed", detail=str(exc))
        reqs_path = Path(str(ctx.data.get("requirements_path") or ""))
        tailored_path = Path(str(ctx.data.get("tailored_path") or ""))
        if not reqs_path.is_file() or not tailored_path.is_file():
            return StepResult(
                status="failed",
                detail="requirements.json/tailored_cv.json missing; run the earlier steps first")
        reqs = Requirements.from_dict(_read_json(reqs_path))
        cv = TailoredCV.from_dict(_read_json(tailored_path))

        artifacts = Path(ctx.artifacts_dir)
        draft = artifacts / "cover_letter.md"
        if draft.is_file():
            text = draft.read_text(encoding="utf-8")
            problems = validate_cover_letter(text, base, reqs)
            if problems:
                return StepResult(
                    status="failed",
                    detail="cover_letter.md rejected: "
                           + "; ".join(problems[:5]))
            source = "your draft"
        else:
            text = build_cover_letter(base, reqs, cv)
            source = "the template"
        files = write_cover_letter(text, artifacts)
        ctx.data.update({"cover_txt": files["txt"],
                         "cover_docx": files["docx"]})
        return StepResult(
            status="done",
            detail=f"wrote a {len(text.split())}-word cover letter from "
                   f"{source} (txt + docx)")

    def validate(self, ctx: StepContext, result: StepResult) -> Validation:
        for key in ("cover_txt", "cover_docx"):
            if not Path(str(ctx.data.get(key) or "")).is_file():
                return Validation(False, f"{key} was not written")
        from .cv.cover import find_placeholders

        text = Path(str(ctx.data["cover_txt"])).read_text(encoding="utf-8")
        leftovers = find_placeholders(text)
        if leftovers:
            return Validation(
                False, "unresolved placeholder(s): " + ", ".join(leftovers))
        return Validation(True, "cover letter rendered")


class AwaitCVReview:
    """Final human gate: the person sees the CV, letter and ATS report."""

    name = "await_cv_review"

    def execute(self, ctx: StepContext) -> StepResult:
        score = ctx.data.get("ats_score")
        cv_path = ctx.data.get("cv_docx") or "the tailored CV"
        message = (f"Review {cv_path}"
                   + (f" (ATS score {score}/100)" if score is not None else "")
                   + " and ats_report.json. Approve to finish the run; "
                     "nothing is sent anywhere.")
        return StepResult(
            status="waiting",
            detail="Waiting for you to review the tailored CV",
            handoff=Handoff(kind="review_cv", message=message,
                            url=str(ctx.job.get("url") or "") or None),
        )

    def validate(self, ctx: StepContext, result: StepResult) -> Validation:
        if ctx.data.get("decision") != "approved":
            return Validation(False, "CV review was not approved")
        return Validation(True, "CV approved by the person")


def default_registry() -> StepRegistry:
    """The registry the API uses; later phases extend this function."""
    registry = StepRegistry()
    registry.register(FetchJobDescription())
    registry.register(AwaitPlanReview())
    registry.register(ExtractRequirements())
    registry.register(TailorCV())
    registry.register(AtsCheck())
    registry.register(WriteCoverLetter())
    registry.register(AwaitCVReview())
    return registry
