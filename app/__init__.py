"""Treasury Transaction Agent application package."""

from __future__ import annotations

from pathlib import Path

APP_DIR = Path(__file__).resolve().parent
COMMON_SKILLS_DIR = APP_DIR / "common" / "skills"
SUPERVISOR_SKILLS_DIR = APP_DIR / "supervisor" / "skills"
