from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
APP_ROOT = REPO_ROOT / "app"

from app.common.types import RuntimeSkillHeader  # noqa: E402
from app.core.skill_loader import RuntimeSkillLoader  # noqa: E402


class SkillHeaderSchemaTests(unittest.TestCase):
    """RuntimeSkillHeader must only require name + description."""

    def test_header_accepts_name_and_description_only(self) -> None:
        header = RuntimeSkillHeader(
            name="my_skill", description="Does something useful."
        )
        self.assertEqual("my_skill", header.name)
        self.assertEqual("Does something useful.", header.description)

    def test_header_rejects_tags_field(self) -> None:
        """tags must not be an accepted field (extra='forbid')."""
        from pydantic import ValidationError

        with self.assertRaises(ValidationError):
            RuntimeSkillHeader(name="x", description="y", tags=["a", "b"])

    def test_header_rejects_when_to_use_field(self) -> None:
        from pydantic import ValidationError

        with self.assertRaises(ValidationError):
            RuntimeSkillHeader(name="x", description="y", when_to_use="use me")

    def test_header_rejects_script_entrypoints_field(self) -> None:
        from pydantic import ValidationError

        with self.assertRaises(ValidationError):
            RuntimeSkillHeader(
                name="x", description="y", script_entrypoints=["script.py"]
            )

    def test_header_rejects_version_field(self) -> None:
        from pydantic import ValidationError

        with self.assertRaises(ValidationError):
            RuntimeSkillHeader(name="x", description="y", version="1.0")


class SkillSummaryFormatTests(unittest.TestCase):
    """format_skill_summaries_for_prompt must not include tags or when_to_use."""

    def _loader_with_skill(
        self, frontmatter: str, body: str = "# Body\n"
    ) -> RuntimeSkillLoader:
        with tempfile.TemporaryDirectory() as tmp:
            skill_dir = Path(tmp) / "test_skill"
            skill_dir.mkdir()
            (skill_dir / "SKILL.md").write_text(
                f"---\n{frontmatter}---\n{body}", encoding="utf-8"
            )
            loader = RuntimeSkillLoader()
            loader.load_skill_roots([("shared", Path(tmp))])
        return loader

    def test_summary_contains_name_and_description(self) -> None:
        loader = self._loader_with_skill(
            "name: test_skill\ndescription: A useful skill.\n"
        )
        summary = loader.format_skill_summaries_for_prompt()
        self.assertIn("test_skill", summary)
        self.assertIn("A useful skill.", summary)

    def test_summary_does_not_contain_tags(self) -> None:
        loader = self._loader_with_skill(
            "name: test_skill\ndescription: A useful skill.\n"
        )
        summary = loader.format_skill_summaries_for_prompt()
        self.assertNotIn("tags=", summary)

    def test_summary_does_not_contain_when_to_use(self) -> None:
        loader = self._loader_with_skill(
            "name: test_skill\ndescription: A useful skill.\n"
        )
        summary = loader.format_skill_summaries_for_prompt()
        self.assertNotIn("when=", summary)


class ExistingSkillsHeaderTests(unittest.TestCase):
    """All shipped SKILL.md files must parse with the new minimal header."""

    def _loader(self) -> RuntimeSkillLoader:
        loader = RuntimeSkillLoader()
        loader.load_skill_roots(
            [
                ("supervisor_local", APP_ROOT / "supervisor" / "skills"),
                ("shared", APP_ROOT / "common" / "skills"),
            ]
        )
        return loader

    def _loader_with_python_sandbox(self) -> RuntimeSkillLoader:
        loader = self._loader()
        return loader

    def _proposal_loader(self) -> RuntimeSkillLoader:
        loader = RuntimeSkillLoader()
        loader.load_skill_roots([("proposal_local", APP_ROOT / "proposal" / "skills")])
        return loader

    def test_system_api_header_parses(self) -> None:
        loader = self._loader_with_python_sandbox()
        descriptor = loader.get_descriptor("python-sandbox")
        self.assertIsNotNone(descriptor)
        self.assertEqual("python-sandbox", descriptor.header.name)

    def test_request_dispatch_header_parses(self) -> None:
        loader = self._loader()
        descriptor = loader.get_descriptor("request-dispatch")
        self.assertIsNotNone(descriptor)
        self.assertEqual("request-dispatch", descriptor.header.name)
        self.assertGreater(len(descriptor.header.description), 0)

    def test_python_sandbox_header_disabled(self) -> None:
        loader = self._loader_with_python_sandbox()
        descriptor = loader.get_descriptor("python-sandbox")
        self.assertIsNotNone(descriptor)
        self.assertEqual("python-sandbox", descriptor.header.name)

    def test_proposal_skills_have_only_name_and_description_in_frontmatter(
        self,
    ) -> None:
        """Every proposal SKILL.md frontmatter must contain only name and description."""
        import yaml

        for skill_dir in sorted((APP_ROOT / "proposal" / "skills").iterdir()):
            skill_md = skill_dir / "SKILL.md"
            if not skill_md.exists():
                continue
            content = skill_md.read_text(encoding="utf-8")
            _, header_text, _ = content.replace("\r\n", "\n").split("---\n", 2)
            payload = yaml.safe_load(header_text) or {}
            extra_keys = set(payload.keys()) - {"name", "description", "metadata"}
            self.assertEqual(
                extra_keys,
                set(),
                f"{skill_md} has extra frontmatter keys: {extra_keys}",
            )

    def test_proposal_skills_parse_with_loader(self) -> None:
        loader = self._proposal_loader()
        for name in (
            "propose-amount-increase",
            "propose-premature",
        ):
            descriptor = loader.get_descriptor(name)
            self.assertIsNotNone(descriptor, f"Skill {name} not found")
            self.assertEqual(name, descriptor.header.name)
            self.assertGreater(len(descriptor.header.description), 0)


if __name__ == "__main__":
    unittest.main()
