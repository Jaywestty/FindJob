"""The cv-builder skill ships twice, so the copies must not drift.

The Agent Skills standard is read from .agents/skills/ by most harnesses
(Codex, OpenCode, Cursor, Gemini CLI, ...), but Claude Code only reads
.claude/skills/. One canonical file is mirrored to the other path, and this
test fails when only one of them is edited. It is network-free.
"""
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CANONICAL = ROOT / ".agents" / "skills" / "cv-builder" / "SKILL.md"
CLAUDE_COPY = ROOT / ".claude" / "skills" / "cv-builder" / "SKILL.md"


class SkillCopiesTest(unittest.TestCase):
    def test_cv_builder_copies_match(self):
        self.assertTrue(CANONICAL.is_file(), f"missing {CANONICAL}")
        self.assertTrue(CLAUDE_COPY.is_file(), f"missing {CLAUDE_COPY}")
        self.assertEqual(
            CANONICAL.read_text(encoding="utf-8"),
            CLAUDE_COPY.read_text(encoding="utf-8"),
            "the two cv-builder copies differ; edit both (or copy one over "
            "the other)")
