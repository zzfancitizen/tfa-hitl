"""Contract tests for the K8s deployment manifest (app.yaml).

Review H7: the proposal agent has zero deal-fetching tools when
DATA_ACCESS_PLUGIN=odata (EnvVarDataAccessPlugin has no
mcp_langchain_tools method, and PR #14 deleted fetch_deals_tool).
The deployed manifest must therefore set DATA_ACCESS_PLUGIN=mcp until
the OData path is either reconnected or removed entirely.
"""

from __future__ import annotations

import unittest
from pathlib import Path


_APP_YAML = Path(__file__).resolve().parent.parent / "app.yaml"


def _read_env_var(name: str) -> str | None:
    """Parse the deployed env var value out of app.yaml without YAML deps.

    The manifest format is:
        - name: DATA_ACCESS_PLUGIN
          value: "mcp"
    """
    text = _APP_YAML.read_text(encoding="utf-8")
    lines = text.splitlines()
    for i, line in enumerate(lines):
        stripped = line.strip()
        if stripped == f"- name: {name}":
            for j in range(i + 1, min(i + 4, len(lines))):
                next_stripped = lines[j].strip()
                if next_stripped.startswith("value:"):
                    return next_stripped.split("value:", 1)[1].strip().strip('"')
    return None


class TestDeploymentManifestContract(unittest.TestCase):
    def test_data_access_plugin_is_mcp(self) -> None:
        """H7: DATA_ACCESS_PLUGIN must be 'mcp'. 'odata' silently ships a
        non-functional proposal agent because the OData rollback path was
        retired by feat/mcp-first-class-tools."""
        value = _read_env_var("DATA_ACCESS_PLUGIN")
        self.assertEqual(
            value,
            "mcp",
            "app.yaml:DATA_ACCESS_PLUGIN must be 'mcp'. The OData plugin "
            "code is retained but not wired (no mcp_langchain_tools method), "
            "so DATA_ACCESS_PLUGIN=odata produces an agent with zero "
            "deal-fetching tools. See review H7.",
        )


if __name__ == "__main__":
    unittest.main()
