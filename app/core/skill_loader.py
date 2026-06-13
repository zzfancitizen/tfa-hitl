from __future__ import annotations

import logging
from pathlib import Path
from typing import Iterable

import yaml

from app.common.types import (
    RuntimeSkillDescriptor,
    RuntimeSkillDetail,
    RuntimeSkillHeader,
)

logger = logging.getLogger(__name__)


class RuntimeSkillLoader:
    """Loads runtime skill headers at startup and details on demand."""

    def __init__(self) -> None:
        self._skills: dict[str, RuntimeSkillDescriptor] = {}
        self._detail_cache: dict[str, RuntimeSkillDetail] = {}

    def load_skill_roots(
        self,
        skill_roots: Iterable[tuple[str, Path]],
        *,
        disabled_skills: set[str] | None = None,
    ) -> None:
        """Load skills in priority order. Earlier roots win name collisions."""

        for layer, root in skill_roots:
            self._load_skill_root(
                layer=layer, root=root, disabled_skills=disabled_skills or set()
            )

    def _load_skill_root(
        self, layer: str, root: Path, disabled_skills: set[str]
    ) -> None:
        if not root.exists():
            return

        for skill_dir in sorted(path for path in root.iterdir() if path.is_dir()):
            skill_md_path = skill_dir / "SKILL.md"
            if not skill_md_path.exists():
                continue

            descriptor = self._build_descriptor(
                layer=layer,
                skill_dir=skill_dir,
                skill_md_path=skill_md_path,
            )
            if descriptor.skill_name in disabled_skills:
                logger.info(
                    "skill.loaded",
                    extra={
                        "skill_name": descriptor.skill_name,
                        "layer": layer,
                        "status": "skipped_disabled",
                    },
                )
                continue
            if descriptor.skill_name not in self._skills:
                self._skills[descriptor.skill_name] = descriptor
                logger.info(
                    "skill.loaded",
                    extra={
                        "skill_name": descriptor.skill_name,
                        "layer": layer,
                        "status": "loaded",
                    },
                )

    def _build_descriptor(
        self,
        *,
        layer: str,
        skill_dir: Path,
        skill_md_path: Path,
    ) -> RuntimeSkillDescriptor:
        header = self._parse_skill_header(skill_md_path)
        references_dir = skill_dir / "references"

        return RuntimeSkillDescriptor(
            header=header,
            skill_name=header.name,
            layer=layer,
            skill_dir=skill_dir,
            skill_md_path=skill_md_path,
            reference_paths=sorted(references_dir.glob("*"))
            if references_dir.exists()
            else [],
        )

    def _parse_skill_header(self, skill_md_path: Path) -> RuntimeSkillHeader:
        content = skill_md_path.read_text(encoding="utf-8")
        _, header_text, _ = self._split_frontmatter(content)
        payload = yaml.safe_load(header_text) or {}
        return RuntimeSkillHeader.model_validate(
            {k: v for k, v in payload.items() if k in ("name", "description")}
        )

    def _split_frontmatter(self, content: str) -> tuple[str, str, str]:
        normalized = content.replace("\r\n", "\n")
        if not normalized.startswith("---\n"):
            raise ValueError("Runtime SKILL.md must start with YAML frontmatter.")

        parts = normalized.split("---\n", 2)
        if len(parts) < 3:
            raise ValueError("Runtime SKILL.md frontmatter is malformed.")

        return parts[0], parts[1], parts[2]

    def list_skill_descriptors(self) -> list[RuntimeSkillDescriptor]:
        return sorted(self._skills.values(), key=lambda item: item.skill_name)

    def get_descriptor(self, skill_name: str) -> RuntimeSkillDescriptor | None:
        return self._skills.get(skill_name)

    def get_skill_detail(self, skill_name: str) -> RuntimeSkillDetail | None:
        if skill_name in self._detail_cache:
            return self._detail_cache[skill_name]

        logger.debug("Lazy-loading detail for skill '%s'", skill_name)
        descriptor = self.get_descriptor(skill_name)
        if descriptor is None:
            return None

        detail = RuntimeSkillDetail(
            descriptor=descriptor,
            body_markdown=self._read_skill_body(descriptor.skill_md_path),
            references={
                path.name: path.read_text(encoding="utf-8")
                for path in descriptor.reference_paths
                if path.is_file()
            },
        )
        self._detail_cache[skill_name] = detail
        return detail

    def _read_skill_body(self, skill_md_path: Path) -> str:
        content = skill_md_path.read_text(encoding="utf-8")
        _, _, body = self._split_frontmatter(content)
        return body.strip()

    def get_reference_names(self, skill_name: str) -> list[str]:
        """Return the available reference file names for a skill without loading content."""
        descriptor = self.get_descriptor(skill_name)
        if descriptor is None:
            return []
        return [p.name for p in descriptor.reference_paths if p.is_file()]

    def get_reference_content(self, skill_name: str, reference_name: str) -> str | None:
        """Load a single reference file by name. Returns None if not found."""
        descriptor = self.get_descriptor(skill_name)
        if descriptor is None:
            return None
        for path in descriptor.reference_paths:
            if path.name == reference_name:
                return path.read_text(encoding="utf-8")
        return None

    def format_skill_summaries_for_prompt(self) -> str:
        if not self._skills:
            return "(No runtime skills registered.)"

        lines: list[str] = []
        for descriptor in self.list_skill_descriptors():
            header = descriptor.header
            lines.append(
                f"- {descriptor.skill_name}: {header.description}"
                f" [layer={descriptor.layer}]"
            )
        return "\n".join(lines)
