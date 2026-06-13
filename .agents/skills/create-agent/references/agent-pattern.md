# Agent Class Pattern Reference

This document describes the canonical pattern for a specialist agent in this project.
Use the actual source files as the live reference — this document explains the WHY.

## File: `app/<name>/agent.py`

### Class Structure

```python
from __future__ import annotations

import json
import logging
from contextvars import ContextVar
from pathlib import Path
from typing import TYPE_CHECKING

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import ToolMessage

if TYPE_CHECKING:
    from langchain_core.tools import BaseTool
    from langgraph.graph.state import CompiledStateGraph

from app.common.types import CaseContext
from app.<name>.backend import <Name>Backend
from app.<name>.prompts import <Name>PromptAssembler
from app.core.prompt_utils import format_case_context_preamble
from app.core.skill_loader import RuntimeSkillLoader

logger = logging.getLogger(__name__)


class <Name>Agent:
    """Specialist agent for <description>."""

    def __init__(
        self,
        *,
        llm: BaseChatModel | None = None,
        skill_loader: RuntimeSkillLoader | None = None,
        backend: <Name>Backend | None = None,
        enforcer: object | None = None,
        checkpointer: object | None = None,
        memory_plugin: object | None = None,
        instrument_read_backend: object | None = None,
    ) -> None:
        # 1. Context var for tracking request IDs
        self._context_id: ContextVar[str] = ContextVar("<name>_context_id", default="")

        # 2. Enforcer (guardrails)
        self._enforcer = enforcer
        if self._enforcer is None:
            try:
                from app.guardrails.enforcer import Enforcer
                self._enforcer = Enforcer.from_yaml()
            except (FileNotFoundError, ValueError):
                logger.error("enforcer.init_failed", exc_info=True)

        # 3. Skill loader
        self.skill_loader = skill_loader or self._build_skill_loader()

        # 4. Backend (data access)
        if backend is not None:
            self.backend = backend
        else:
            from app.plugins.resolver import resolve_data_access_plugin
            self.backend = resolve_data_access_plugin().create_<name>_backend()

        # 5. Instrument read backend (shared read-only access)
        if instrument_read_backend is not None:
            self._instrument_read_backend = instrument_read_backend
        else:
            from app.plugins.resolver import resolve_data_access_plugin
            self._instrument_read_backend = resolve_data_access_plugin().create_instrument_read_backend()

        # 6. MCP client (if available)
        from app.plugins.resolver import resolve_data_access_plugin as _resolve_dap
        self._mcp_client = getattr(_resolve_dap(), "mcp_client", None)
        self._mcp_tool_schemas = getattr(_resolve_dap(), "mcp_tool_schemas", ())

        # 7. Prompt assembler
        self.prompt_assembler = <Name>PromptAssembler(
            self.skill_loader, enforcer=self._enforcer
        )

        # 8. Tools and system prompt
        self.tools = self._build_tools()
        self.system_prompt = self.prompt_assembler.build_system_prompt(tools=self.tools)

        # 9. LLM
        from app.providers.llm.router import create_agent_llm
        self.llm = llm or create_agent_llm("<name>")

        # 10. Graph (LangGraph compiled state graph)
        self._injected_checkpointer = checkpointer
        self.graph = self._build_graph()

        # 11. Checkpoint eviction
        if memory_plugin is None:
            from app.plugins.resolver import resolve_memory_plugin
            memory_plugin = resolve_memory_plugin()
        self._checkpoint_eviction = memory_plugin.create_evictor(self._checkpointer)

        logger.info("agent.ready", extra={
            "agent_name": "<name>",
            "tool_count": len(self.tools),
            "tools": [t.name for t in self.tools],
        })
```

### Key Methods

#### `_build_skill_loader()`
- Loads agent-local skills from `app/<name>/skills/`
- Loads shared skills from `app/common/skills/`
- Respects `disabled_skills` from enforcer config
- Layer name convention: `<name>_local` for agent skills, `shared` for common

#### `_build_tools()`
- Uses `build_tools()` from `app.core.tool_registry`
- Combines `create_common_tool_provider()` + `create_<name>_tool_provider()`
- Respects `disabled_tools` from enforcer config
- Always passes `agent_name="<name>"`

#### `_build_graph()`
- Creates a LangGraph agent with `create_agent()`
- Uses `ToolStrategy(<Name>Response)` for structured output
- Includes `MessageTrimMiddleware` for context window management
- Uses injected or default `MemorySaver` checkpointer

#### `async run(request, context_id, case_context=None) -> str`
- Entry point called by supervisor dispatch
- Handles token usage tracking (snapshot at entry, delta at exit)
- Wraps execution in `track_operation()` for observability
- Returns JSON string matching `<Name>Response` schema
- Includes error handling with structured logging

## File: `app/<name>/backend.py`

### Pattern
```python
from __future__ import annotations
from typing import Protocol, runtime_checkable

@runtime_checkable
class <Name>Backend(Protocol):
    async def <method_name>(self, *, <keyword_args>) -> <return_type>: ...

class Stub<Name>Backend:
    async def <method_name>(self, *, <keyword_args>) -> <return_type>:
        return <fixture_data>
```

- Protocol defines the contract — agent code depends on this, not implementations
- StubBackend provides hardcoded test data for local development
- All methods use keyword-only arguments (`*,` prefix)

## File: `app/<name>/prompts.py`

### Pattern
```python
from __future__ import annotations
from typing import Sequence
from app.core.prompt_utils import format_tool_summaries
from app.core.skill_loader import RuntimeSkillLoader

<NAME>_BASE_PROMPT = """You are <persona>.
...
Today's date is {today_date}.
...
{skill_summaries}
{tool_summaries}
Safety guardrails:
{guardrail_rules}
"""

class <Name>PromptAssembler:
    def __init__(self, skill_loader, enforcer=None):
        self.skill_loader = skill_loader
        self._enforcer = enforcer

    def build_system_prompt(self, *, tools=()) -> str:
        from datetime import date
        guardrail_rules = ""
        if self._enforcer is not None:
            from app.guardrails.enforcer import Enforcer
            if isinstance(self._enforcer, Enforcer):
                guardrail_rules = self._enforcer.get_prompt_rules_for("<name>")
        return <NAME>_BASE_PROMPT.format(
            skill_summaries=self.skill_loader.format_skill_summaries_for_prompt(),
            tool_summaries=format_tool_summaries(tools),
            guardrail_rules=guardrail_rules,
            today_date=date.today().isoformat(),
        )
```

## File: `app/<name>/types.py`

### Pattern
```python
from __future__ import annotations
from typing import Literal
from pydantic import BaseModel, ConfigDict

<Name>Case = Literal["case_a", "case_b", "out_of_scope"]
<Name>Status = Literal["success", "awaiting_input", "followup", "error"]

class <Name>Response(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    status: <Name>Status
    message: str = ""
    <name>Case: <Name>Case
```

## File: `app/<name>/utils/providers.py`

### Pattern
```python
from __future__ import annotations
from langchain_core.tools import BaseTool
from app.guardrails.enforcer import Enforcer
from app.<name>.backend import <Name>Backend
from app.<name>.tools.<tool>_tool import create_<tool>_tool
from app.core.tool_registry import ToolProvider

def create_<name>_tool_provider(backend, *, enforcer=None) -> ToolProvider:
    def provide(*, agent_name: str) -> tuple[BaseTool, ...]:
        return (
            create_<tool>_tool(backend, agent_name=agent_name, enforcer=enforcer),
        )
    return provide
```

## File: `app/<name>/tools/<tool_name>_tool.py`

### Pattern
```python
from __future__ import annotations
import logging
from langchain_core.tools import tool
from app.<name>.backend import <Name>Backend

logger = logging.getLogger(__name__)

def create_<tool_name>_tool(backend, *, agent_name="", enforcer=None):
    @tool
    async def <tool_name>(<params>) -> str:
        """<Tool description for LLM>"""
        result = await backend.<method>(...)
        return json.dumps(result)

    return <tool_name>
```
