"""Env loader for agent-e2e-replay.

Reads the SKILL's own .env first; falls back to plain-text read of
app/.env.local if the SKILL .env is absent. NEVER imports from app/.

Per D11: NEVER GUESS — fail fast with explicit missing-key list.
"""
from __future__ import annotations

import os
from pathlib import Path

_SKILL_DIR = Path(__file__).resolve().parent.parent
_SKILL_ENV = _SKILL_DIR / ".env"
_PROJECT_ROOT = _SKILL_DIR.parent.parent.parent
_APP_ENV_LOCAL = _PROJECT_ROOT / "app" / ".env.local"


def _parse_env_text(text: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        out[key.strip()] = value.strip()
    return out


def _read_env_file() -> tuple[dict[str, str], Path | None]:
    if _SKILL_ENV.exists():
        return _parse_env_text(_SKILL_ENV.read_text(encoding="utf-8")), _SKILL_ENV
    if _APP_ENV_LOCAL.exists():
        return _parse_env_text(_APP_ENV_LOCAL.read_text(encoding="utf-8")), _APP_ENV_LOCAL
    return {}, None


def load_env(required_keys: tuple[str, ...]) -> dict[str, str]:
    """Load env from SKILL/.env or app/.env.local; merge with os.environ.

    Returns dict of all loaded keys. Raises RuntimeError listing missing
    required keys if any are absent in BOTH the file and os.environ.
    """
    file_env, source = _read_env_file()
    merged = {k: v for k, v in file_env.items()}
    for key in required_keys:
        if key in os.environ and os.environ[key].strip():
            merged[key] = os.environ[key]
    missing = [k for k in required_keys if not merged.get(k, "").strip()]
    if missing:
        src = str(source) if source else "<no env file found>"
        raise RuntimeError(
            f"agent-e2e-replay: missing required env keys {missing} "
            f"(checked: {src} and os.environ). "
            f"Copy .env.example to .env in the SKILL folder and fill them in."
        )
    return merged


def apply_to_environ(env: dict[str, str]) -> None:
    """Push loaded env values into os.environ via setdefault (does not override)."""
    for key, value in env.items():
        os.environ.setdefault(key, value)
