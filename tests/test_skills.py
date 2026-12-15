"""Skills ship twice so every harness finds them, so the copies must not drift.

The Agent Skills standard is read from .agents/skills/ by most harnesses
(Codex, OpenCode, Cursor, Gemini CLI, ...), but Claude Code only reads
.claude/skills/. The commands are mirrored as skills too, with the same body
as their .opencode command. This test fails when only one copy is edited. It
is network-free.
"""
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# Files that must be identical, byte for byte.
IDENTICAL = {
    "cv-builder": [ROOT / ".agents/skills/cv-builder/SKILL.md",
                   ROOT / ".claude/skills/cv-builder/SKILL.md"],
}

# A command and its skill mirrors: everything after the frontmatter matches.
COMMAND_BODIES = {
    name: [ROOT / ".opencode/commands" / f"{name}.md",
           ROOT / ".agents/skills" / name / "SKILL.md",
           ROOT / ".claude/skills" / name / "SKILL.md"]
    for name in ("jobhunt", "apply")
}


def _body(path):
    text = path.read_text(encoding="utf-8")
    if text.startswith("---"):
        return text.split("---", 2)[2]
    return text


class SkillCopiesTest(unittest.TestCase):
    def test_identical_files(self):
        for name, paths in IDENTICAL.items():
            for path in paths:
                self.assertTrue(path.is_file(), f"{name}: missing {path}")
            texts = {p.read_text(encoding="utf-8") for p in paths}
            self.assertEqual(len(texts), 1, f"{name} copies differ")

    def test_command_bodies_match_their_skill_mirrors(self):
        for name, paths in COMMAND_BODIES.items():
            for path in paths:
                self.assertTrue(path.is_file(), f"{name}: missing {path}")
            bodies = {_body(p) for p in paths}
            self.assertEqual(len(bodies), 1,
                             f"{name}: command and skill mirrors differ")
