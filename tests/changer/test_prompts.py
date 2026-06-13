from __future__ import annotations

from unittest.mock import MagicMock


class TestChangerPromptAssembler:
    def test_prompt_contains_role(self) -> None:
        from app.changer.prompts import ChangerPromptAssembler

        loader = MagicMock()
        loader.format_skill_summaries_for_prompt.return_value = ""
        assembler = ChangerPromptAssembler(loader)

        prompt = assembler.build_system_prompt()
        assert "Change Dealer" in prompt
        assert "Treasury" in prompt

    def test_prompt_includes_skill_summaries(self) -> None:
        from app.changer.prompts import ChangerPromptAssembler

        loader = MagicMock()
        loader.format_skill_summaries_for_prompt.return_value = "- skill_a: does A"
        assembler = ChangerPromptAssembler(loader)

        prompt = assembler.build_system_prompt()
        assert "- skill_a: does A" in prompt

    def test_prompt_includes_tool_summaries(self) -> None:
        from app.changer.prompts import ChangerPromptAssembler

        loader = MagicMock()
        loader.format_skill_summaries_for_prompt.return_value = ""
        assembler = ChangerPromptAssembler(loader)

        fake_tool = MagicMock()
        fake_tool.name = "my_tool"
        fake_tool.description = "does something"

        prompt = assembler.build_system_prompt(tools=[fake_tool])
        assert "my_tool" in prompt
        assert "does something" in prompt

    def test_prompt_empty_when_no_tools_or_skills(self) -> None:
        from app.changer.prompts import ChangerPromptAssembler

        loader = MagicMock()
        loader.format_skill_summaries_for_prompt.return_value = ""
        assembler = ChangerPromptAssembler(loader)

        prompt = assembler.build_system_prompt()
        assert "Available tools:" not in prompt

    def test_prompt_includes_status_guidance(self) -> None:
        from app.changer.prompts import ChangerPromptAssembler

        loader = MagicMock()
        loader.format_skill_summaries_for_prompt.return_value = ""
        assembler = ChangerPromptAssembler(loader)

        prompt = assembler.build_system_prompt()
        assert "awaiting_input" in prompt
        assert "await_confirm" in prompt
        assert "success" in prompt
        assert "error" in prompt

    def test_prompt_includes_post_confirm_guidance(self) -> None:
        from app.changer.prompts import ChangerPromptAssembler

        loader = MagicMock()
        loader.format_skill_summaries_for_prompt.return_value = ""
        assembler = ChangerPromptAssembler(loader)

        prompt = assembler.build_system_prompt()
        assert "Modify" in prompt
        assert "Abort" in prompt
        assert "financial transaction number" in prompt
        assert "pending action" in prompt

    def test_prompt_does_not_mention_query_instrument_data(self) -> None:
        """Stage 4 / Commit 4: facade reference removed; V4 read tool name
        replaces it."""
        from app.changer.prompts import ChangerPromptAssembler

        loader = MagicMock()
        loader.format_skill_summaries_for_prompt.return_value = ""
        assembler = ChangerPromptAssembler(loader)

        prompt = assembler.build_system_prompt()
        assert "query_instrument_data" not in prompt

    def test_prompt_mentions_v4_get_details_tool(self) -> None:
        from app.changer.prompts import ChangerPromptAssembler

        loader = MagicMock()
        loader.format_skill_summaries_for_prompt.return_value = ""
        assembler = ChangerPromptAssembler(loader)

        prompt = assembler.build_system_prompt()
        assert "mcp_TreaFinMCP_V4_get_InterestRateInstrument_Details" in prompt


class TestChangerSkillFiles:
    """Stage 4 / Commit 4: changer SKILLs must drive V4 first-class read
    tools, not the query_instrument_data facade. Both SKILLs add a
    metadata-discovery section. change-premature retains a Stage 6
    TODO marker for the not-yet-migrated terminate write path.
    """

    def _read_skill(self, slug: str) -> str:
        from pathlib import Path

        repo_root = Path(__file__).resolve().parents[2]
        path = repo_root / "app" / "changer" / "skills" / slug / "SKILL.md"
        return path.read_text(encoding="utf-8")

    def test_change_amount_increase_skill_uses_v4_tool(self) -> None:
        body = self._read_skill("change-amount-increase")
        assert "mcp_TreaFinMCP_V4_get_InterestRateInstrument_Details" in body

    def test_change_amount_increase_skill_drops_facade_name(self) -> None:
        body = self._read_skill("change-amount-increase")
        assert "query_instrument_data" not in body

    def test_change_amount_increase_skill_drops_v2_odata_todo(self) -> None:
        body = self._read_skill("change-amount-increase")
        assert "TODO(v2-odata-mcp)" not in body

    def test_change_amount_increase_skill_has_metadata_guidance(self) -> None:
        body = self._read_skill("change-amount-increase")
        assert "mcp_TreaFinMCP_V4_get_metadata_sap_self" in body

    def test_change_premature_skill_uses_v4_tool(self) -> None:
        body = self._read_skill("change-premature")
        assert "mcp_TreaFinMCP_V4_get_InterestRateInstrument_Details" in body

    def test_change_premature_skill_drops_facade_name(self) -> None:
        body = self._read_skill("change-premature")
        assert "query_instrument_data" not in body

    def test_change_premature_skill_has_metadata_guidance(self) -> None:
        body = self._read_skill("change-premature")
        assert "mcp_TreaFinMCP_V4_get_metadata_sap_self" in body

    def test_change_premature_skill_drops_stage_6_terminate_todo(self) -> None:
        """Stage 6: V4 action_Terminate migration is complete; the
        transitional TODO marker is gone."""
        body = self._read_skill("change-premature")
        assert "TODO(v4-write-terminate-stage-6)" not in body

    def test_change_premature_skill_teaches_termination_date(self) -> None:
        """Stage 6 C5 + C6: termination_date is a mandatory user-supplied
        parameter when terminate=True. The SKILL must teach the LLM to
        ask for it (and never default it)."""
        body = self._read_skill("change-premature")
        assert "termination_date" in body
        # The SKILL must explicitly forbid defaulting / inferring the date.
        assert "never default" in body.lower() or "never default" in body

    def test_change_premature_skill_drops_v2_odata_todo(self) -> None:
        body = self._read_skill("change-premature")
        assert "TODO(v2-odata-mcp)" not in body


class TestChangerMetadataFirstGuidedHint:
    """Stage 4 cleanup: changer SKILLs follow guided metadata-first
    (option i-beta). They MUST instruct the LLM to call the V4 metadata
    tool to discover nav properties, AND give a textual hint that the
    target nav property's name typically contains 'MainFlow' so the LLM
    can disambiguate between candidates. They must NOT hardcode
    `expand=_MainFlow` as a literal value to use blindly.
    """

    def _read_skill(self, slug: str) -> str:
        from pathlib import Path

        repo_root = Path(__file__).resolve().parents[2]
        path = repo_root / "app" / "changer" / "skills" / slug / "SKILL.md"
        return path.read_text(encoding="utf-8")

    def _read_reference(self, slug: str, ref: str) -> str:
        from pathlib import Path

        repo_root = Path(__file__).resolve().parents[2]
        path = repo_root / "app" / "changer" / "skills" / slug / "references" / ref
        return path.read_text(encoding="utf-8")

    def test_amount_increase_skill_does_not_hardcode_expand_value(self) -> None:
        body = self._read_skill("change-amount-increase")
        # Hardcoded `expand=_MainFlow` (LLM blindly using a literal) is gone.
        # The textual hint that the target nav property's name typically
        # contains 'MainFlow' may still appear inside the metadata-first
        # guidance — that is desired (i-beta).
        assert "expand=_MainFlow" not in body
        assert 'expand="_MainFlow"' not in body

    def test_premature_skill_does_not_hardcode_expand_value(self) -> None:
        body = self._read_skill("change-premature")
        assert "expand=_MainFlow" not in body
        assert 'expand="_MainFlow"' not in body

    def test_amount_increase_skill_calls_metadata_first(self) -> None:
        body = self._read_skill("change-amount-increase")
        assert "mcp_TreaFinMCP_V4_get_metadata_sap_self" in body

    def test_premature_skill_calls_metadata_first(self) -> None:
        body = self._read_skill("change-premature")
        assert "mcp_TreaFinMCP_V4_get_metadata_sap_self" in body

    def test_amount_increase_skill_keeps_main_flow_textual_hint(self) -> None:
        """i-beta hint: the SKILL still mentions 'MainFlow' as a textual
        anchor inside metadata-first guidance (so the LLM can pick the
        right nav property), but only as a hint — not as a literal
        expand value to use blindly.
        """
        body = self._read_skill("change-amount-increase")
        assert "MainFlow" in body

    def test_premature_skill_keeps_main_flow_textual_hint(self) -> None:
        body = self._read_skill("change-premature")
        assert "MainFlow" in body

    def test_amount_increase_has_mcp_v4_read_reference(self) -> None:
        body = self._read_reference("change-amount-increase", "mcp_v4_read.md")
        assert "mcp_TreaFinMCP_V4_get_InterestRateInstrument_Details" in body
        assert "mcp_TreaFinMCP_V4_get_metadata_sap_self" in body

    def test_premature_has_mcp_v4_read_reference(self) -> None:
        body = self._read_reference("change-premature", "mcp_v4_read.md")
        assert "mcp_TreaFinMCP_V4_get_InterestRateInstrument_Details" in body
        assert "mcp_TreaFinMCP_V4_get_metadata_sap_self" in body

    def test_amount_increase_skill_lists_v4_read_reference(self) -> None:
        body = self._read_skill("change-amount-increase")
        assert "mcp_v4_read.md" in body

    def test_premature_skill_lists_v4_read_reference(self) -> None:
        body = self._read_skill("change-premature")
        assert "mcp_v4_read.md" in body
