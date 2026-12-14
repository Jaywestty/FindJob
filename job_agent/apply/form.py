"""Turn the base CV into the answers an application form asks for.

Field values are facts from base_cv.yaml, split and labelled the way forms
expect (first/last name, LinkedIn vs GitHub vs website). Questions that are
the person's to answer - work authorization, salary, notice period - are
listed, never guessed: the agent fills the form, it does not invent the
answers that carry legal or financial weight.
"""
from __future__ import annotations

from typing import Any

from ..cv.base import BaseCV

# Custom questions the agent must not answer on its own.
COMMON_QUESTIONS = [
    "Work authorization / visa status in this country",
    "Salary expectations",
    "Notice period / earliest start date",
    "Willingness to relocate or work onsite",
    "How did you hear about this role?",
]


def split_name(full_name: str) -> tuple[str, str]:
    """'Ada Example' -> ('Ada', 'Example'); one word -> (word, '')."""
    parts = (full_name or "").strip().split()
    if not parts:
        return "", ""
    if len(parts) == 1:
        return parts[0], ""
    return parts[0], " ".join(parts[1:])


def classify_links(links) -> dict[str, str]:
    """Sort your links into the fields forms usually have."""
    out = {"linkedin": "", "github": "", "website": ""}
    for link in links:
        low = str(link).lower()
        if "linkedin" in low and not out["linkedin"]:
            out["linkedin"] = link
        elif "github" in low and not out["github"]:
            out["github"] = link
        elif not out["website"]:
            out["website"] = link
    return out


def build_fields(base: BaseCV,
                 job: dict[str, Any] | None = None) -> dict[str, str]:
    """Flat field -> value map for a standard application form."""
    first, last = split_name(base.contact.name)
    role = base.experience[0] if base.experience else None
    return {
        "first_name": first,
        "last_name": last,
        "full_name": base.contact.name,
        "email": base.contact.email,
        "phone": base.contact.phone,
        "location": base.contact.location,
        **classify_links(base.contact.links),
        "current_title": role.title if role else "",
        "current_company": role.company if role else "",
        "target_role": str((job or {}).get("title") or ""),
    }


def render_pack_markdown(pack: dict[str, Any]) -> str:
    """The human/agent checklist written next to the form fields."""
    fields = pack.get("fields") or {}
    lines = [
        f"# Application pack: {fields.get('target_role') or 'this job'}",
        "",
        f"- **Apply at:** {pack.get('url') or '-'}",
        f"- **Platform:** {pack.get('platform_label')}"
        + (" (login likely required)" if pack.get("login_required")
           else " (no login expected)"),
        "",
        "## Fields to fill",
        "",
        "| Field | Value |",
        "| --- | --- |",
    ]
    lines += [f"| {key} | {value or '-'} |" for key, value in fields.items()]
    lines += ["", "## Uploads", ""]
    uploads = pack.get("uploads") or {}
    lines += ([f"- {kind}: `{path}`" for kind, path in uploads.items()]
              or ["- none yet"])
    lines += ["", "## Questions only you should answer", ""]
    lines += [f"- {question}" for question in pack.get("ask_the_person") or []]
    lines += [
        "",
        "## Steps",
        "",
        "1. Open the link above. If the site asks you to log in, do that "
        "first (the run waits at a login handoff when it expects one).",
        "2. Fill the fields and upload the files.",
        "3. Answer any custom questions yourself.",
        "4. Review everything and submit.",
        "5. Approve the submission handoff in JobTool so the application "
        "is recorded in your tracking.",
        "",
    ]
    return "\n".join(lines)
