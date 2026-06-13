from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
APP_ROOT = REPO_ROOT / "app"

from app.core.skill_loader import RuntimeSkillLoader  # noqa: E402


def _make_skill_root(tmp: Path, skills: dict[str, str]) -> Path:
    """Create an isolated skill root with given {skill_name: description} and no config.json."""
    root = tmp / "skills"
    for name, desc in skills.items():
        skill_dir = root / name
        skill_dir.mkdir(parents=True)
        (skill_dir / "SKILL.md").write_text(
            f"---\nname: {name}\ndescription: {desc}\n---\n# Body\n",
            encoding="utf-8",
        )
    return root


def _make_loader_with_python_sandbox() -> RuntimeSkillLoader:
    """Load python-sandbox from its actual source dir into a fresh isolated loader."""
    skill_dir = APP_ROOT / "common" / "skills" / "python-sandbox"
    loader = RuntimeSkillLoader()
    descriptor = loader._build_descriptor(
        layer="shared",
        skill_dir=skill_dir,
        skill_md_path=skill_dir / "SKILL.md",
    )
    loader._skills[descriptor.skill_name] = descriptor
    return loader


class RuntimeSkillLoaderTests(unittest.TestCase):
    def test_loads_seed_skills(self) -> None:
        loader = RuntimeSkillLoader()
        loader.load_skill_roots(
            [
                ("supervisor_local", APP_ROOT / "supervisor" / "skills"),
                ("shared", APP_ROOT / "common" / "skills"),
            ]
        )
        descriptors = loader.list_skill_descriptors()
        skill_names = [d.skill_name for d in descriptors]
        self.assertIn("request-dispatch", skill_names)
        self.assertIn("python-sandbox", skill_names)

    def test_lazy_loads_body_and_references(self) -> None:
        loader = _make_loader_with_python_sandbox()

        self.assertEqual({}, loader._detail_cache)
        detail = loader.get_skill_detail("python-sandbox")

        self.assertIsNotNone(detail)
        self.assertIn("Python snippet", detail.body_markdown)
        self.assertIn("python_sandbox.md", detail.references)
        self.assertIn("python-sandbox", loader._detail_cache)

    def test_descriptor_has_no_script_paths(self) -> None:
        loader = _make_loader_with_python_sandbox()
        descriptor = loader.get_descriptor("python-sandbox")
        self.assertIsNotNone(descriptor)
        self.assertFalse(hasattr(descriptor, "script_paths"))

    def test_supervisor_skills_override_shared_names(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            shared = root / "shared" / "duplicate_skill"
            local = root / "supervisor" / "duplicate_skill"
            shared.mkdir(parents=True)
            local.mkdir(parents=True)

            (shared / "SKILL.md").write_text(
                "---\nname: duplicate_skill\ndescription: shared\n---\n# Shared\n",
                encoding="utf-8",
            )
            (local / "SKILL.md").write_text(
                "---\nname: duplicate_skill\ndescription: local\n---\n# Local\n",
                encoding="utf-8",
            )

            loader = RuntimeSkillLoader()
            loader.load_skill_roots(
                [
                    ("supervisor_local", root / "supervisor"),
                    ("shared", root / "shared"),
                ]
            )

            descriptor = loader.get_descriptor("duplicate_skill")
            self.assertIsNotNone(descriptor)
            self.assertEqual("supervisor_local", descriptor.layer)
            self.assertEqual("local", descriptor.header.description)

    def test_parses_crlf_frontmatter(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            skill_dir = Path(temp_dir) / "crlf_skill"
            skill_dir.mkdir(parents=True)
            (skill_dir / "SKILL.md").write_text(
                "---\r\nname: crlf_skill\r\ndescription: crlf test\r\n---\r\n# Body\r\n",
                encoding="utf-8",
            )

            loader = RuntimeSkillLoader()
            loader.load_skill_roots([("shared", Path(temp_dir))])

            descriptor = loader.get_descriptor("crlf_skill")
            self.assertIsNotNone(descriptor)
            self.assertEqual("crlf test", descriptor.header.description)

    def test_get_reference_names_returns_file_names(self) -> None:
        loader = _make_loader_with_python_sandbox()

        names = loader.get_reference_names("python-sandbox")
        self.assertIn("python_sandbox.md", names)

    def test_get_reference_names_unknown_skill_returns_empty(self) -> None:
        loader = _make_loader_with_python_sandbox()

        names = loader.get_reference_names("ghost_skill")
        self.assertEqual([], names)

    def test_get_reference_content_returns_content(self) -> None:
        loader = _make_loader_with_python_sandbox()

        content = loader.get_reference_content("python-sandbox", "python_sandbox.md")
        self.assertIsNotNone(content)
        self.assertGreater(len(content), 0)

    def test_get_reference_content_missing_file_returns_none(self) -> None:
        loader = _make_loader_with_python_sandbox()

        content = loader.get_reference_content("python-sandbox", "does_not_exist.md")
        self.assertIsNone(content)

    def test_get_reference_content_unknown_skill_returns_none(self) -> None:
        loader = _make_loader_with_python_sandbox()

        content = loader.get_reference_content("ghost_skill", "python_sandbox.md")
        self.assertIsNone(content)


if __name__ == "__main__":
    unittest.main()
