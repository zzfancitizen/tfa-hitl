from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest

from app.providers.llm.config import load_model_config
from app.providers.llm.types import ModelConfig, RouterConfig

_FIXTURES = Path(__file__).resolve().parent / "fixtures"


def _valid_yaml_content() -> str:
    return """\
capable:
  - model: sap/anthropic--claude-4.6-sonnet
    priority: 1
  - model: sap/anthropic--claude-4.6-opus
    priority: 2
  - model: sap/openai--gpt-4o
    priority: 3

fast:
  - model: sap/anthropic--claude-4.6-haiku
    priority: 1
  - model: sap/openai--gpt-4o-mini
    priority: 2

router:
  num_retries: 3
  timeout: 60.0
  allowed_fails: 5
  cooldown_time: 30.0
"""


class TestLoadModelConfigFromYaml:
    def test_loads_valid_yaml(self, tmp_path: Path) -> None:
        yaml_file = tmp_path / "models.yaml"
        yaml_file.write_text(_valid_yaml_content())
        cfg = load_model_config(yaml_file)
        assert len(cfg.capable) == 3
        assert len(cfg.fast) == 2
        assert cfg.capable[0].model == "sap/anthropic--claude-4.6-sonnet"
        assert cfg.capable[0].priority == 1

    def test_router_config_loaded(self, tmp_path: Path) -> None:
        yaml_file = tmp_path / "models.yaml"
        yaml_file.write_text(_valid_yaml_content())
        cfg = load_model_config(yaml_file)
        assert cfg.router.num_retries == 3
        assert cfg.router.timeout == 60.0
        assert cfg.router.allowed_fails == 5
        assert cfg.router.cooldown_time == 30.0

    def test_returns_immutable_config(self, tmp_path: Path) -> None:
        yaml_file = tmp_path / "models.yaml"
        yaml_file.write_text(_valid_yaml_content())
        cfg = load_model_config(yaml_file)
        assert isinstance(cfg, ModelConfig)


class TestLoadModelConfigMissingFile:
    def test_missing_file_returns_default(self, tmp_path: Path) -> None:
        cfg = load_model_config(tmp_path / "nonexistent.yaml")
        assert isinstance(cfg, ModelConfig)
        assert cfg.capable == ()
        assert cfg.fast == ()

    @patch.dict("os.environ", {"LLM_MODEL": "sap/test--model"}, clear=False)
    def test_missing_file_uses_env_var(self, tmp_path: Path) -> None:
        cfg = load_model_config(tmp_path / "nonexistent.yaml")
        assert len(cfg.capable) == 1
        assert cfg.capable[0].model == "sap/test--model"
        assert cfg.capable[0].priority == 1

    @patch.dict("os.environ", {}, clear=False)
    def test_missing_file_no_env_var_returns_empty(self, tmp_path: Path) -> None:
        with patch("app.providers.llm.config.os.environ", new={}):
            cfg = load_model_config(tmp_path / "nonexistent.yaml")
        assert cfg.capable == ()


class TestLoadModelConfigInvalidYaml:
    def test_invalid_structure_raises(self, tmp_path: Path) -> None:
        yaml_file = tmp_path / "models.yaml"
        yaml_file.write_text("capable: not_a_list\n")
        with pytest.raises(ValueError, match="Invalid model config"):
            load_model_config(yaml_file)

    def test_extra_top_level_key_raises(self, tmp_path: Path) -> None:
        yaml_file = tmp_path / "models.yaml"
        yaml_file.write_text("capable: []\nfast: []\nunknown_key: bad\n")
        with pytest.raises(ValueError, match="Invalid model config"):
            load_model_config(yaml_file)


class TestLoadModelConfigDefaults:
    def test_router_defaults_when_omitted(self, tmp_path: Path) -> None:
        yaml_file = tmp_path / "models.yaml"
        yaml_file.write_text("capable:\n  - model: x\n    priority: 1\n")
        cfg = load_model_config(yaml_file)
        assert cfg.router == RouterConfig()

    def test_empty_tiers_are_valid(self, tmp_path: Path) -> None:
        yaml_file = tmp_path / "models.yaml"
        yaml_file.write_text("capable: []\nfast: []\n")
        cfg = load_model_config(yaml_file)
        assert cfg.capable == ()
        assert cfg.fast == ()
