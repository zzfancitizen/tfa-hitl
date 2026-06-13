---
name: create-agent
description: Scaffold a new specialist agent from existing project patterns — creates all required files and updates registration points
metadata:
  version: "1.0.0"
  domain: project-scaffold
---

# Create Agent

Scaffold a completely new specialist agent for the multi-agent treasury system.
Uses existing agents (`app/proposal/`, `app/changer/`) as reference patterns and
generates all required files plus registration updates.

## When to Use

When the user asks to add a new agent (specialist) to the multi-agent system.

## CRITICAL RULES

1. **NEVER GUESS OR ASSUME.** If any required input is missing or ambiguous, STOP and ask the user.
2. Read the reference files from this skill to understand the exact patterns to follow.
3. The existing agents (`app/proposal/`, `app/changer/`) are the living source of truth —
   always read them at execution time to pick up the latest patterns.
4. Follow TDD: write tests for the new agent files before (or alongside) the production code.

## Required User Inputs

Before generating anything, gather ALL of the following from the user. Do NOT proceed until every item is answered:

| # | Input | Description | Example |
|---|-------|-------------|---------|
| 1 | **Agent name** | Snake-case name for the agent directory and class | `reporter`, `validator` |
| 2 | **Agent role** | One-line description of what this agent does | "Generates treasury compliance reports" |
| 3 | **Agent persona** | How the agent introduces itself in the system prompt (role title) | "the Compliance Reporter in the Treasury & Risk Management department" |
| 4 | **Supported cases** | Literal union of business cases this agent handles | `"compliance_report"`, `"audit_trail"` |
| 5 | **Response statuses** | Literal union of response statuses | `"success"`, `"awaiting_input"`, `"error"` (minimum) |
| 6 | **Backend methods** | List of async methods the agent's backend Protocol needs. For each: method name, keyword parameters with types, return type | `fetch_reports(*, company_code: str, date_from: str) -> list[dict[str, str]]` |
| 7 | **Tools** | List of LangChain tools to create. For each: tool name, what it does, which backend method it calls | `fetch_compliance_reports` → calls `backend.fetch_reports()` |
| 8 | **Skills** | List of runtime skills (SKILL.md) to create. For each: skill name, description, when-to-use summary | `generate-compliance-report: "Step-by-step guide for generating compliance reports"` |
| 9 | **Is write agent?** | Does this agent modify data (write/update/delete)? If yes, it gets no LLM tier fallback. | `yes` / `no` |
| 10 | **Response model fields** | Extra fields on the Pydantic response model beyond `status`, `message`, and case field | `reportUrl: str`, `generatedAt: DateStr` |
| 11 | **Guardrail rules** | Agent-specific prompt rules for `config.yaml` | `"Always include report generation date"` |
| 12 | **Dispatch integration** | Should this agent be added to supervisor dispatch? (Almost always yes) | `yes` / `no` |

## Execution Steps

### Phase 1: Gather Inputs

1. Ask the user for each input above in a clear, numbered format.
2. For any input that is unclear, ask a follow-up question. Do NOT proceed with assumptions.
3. Confirm the full specification with the user before generating files.

### Phase 2: Read Reference Patterns

Read the current state of these files to extract the latest patterns:

```
app/proposal/agent.py         — agent class structure, __init__ signature, run() method
app/proposal/backend.py       — Protocol + StubBackend pattern
app/proposal/prompts.py       — BASE_PROMPT template + PromptAssembler class
app/proposal/types.py         — Response model + Literal types
app/proposal/tools/__init__.py — tool re-exports
app/proposal/utils/providers.py — ToolProvider factory
app/changer/agent.py          — second reference for agent class
app/changer/backend.py        — second reference for Protocol pattern
app/changer/types.py          — second reference for response types
app/common/types.py           — shared type aliases (AmountStr, DateStr, etc.)
app/core/tool_registry.py     — ToolProvider Protocol
app/providers/llm/router.py   — _KNOWN_AGENTS, _WRITE_AGENTS
app/supervisor/utils/dispatch_builder.py — route registration
app/guardrails/config.yaml    — guardrail sections
app/plugins/contracts.py      — DataAccessPlugin Protocol
```

### Phase 3: Generate Files

Create the following files under `app/<agent_name>/`:

#### 3.1 `app/<name>/__init__.py`
Empty file.

#### 3.2 `app/<name>/types.py`
- Define `<Name>Case = Literal[...cases...]`
- Define `<Name>Status = Literal[...statuses...]`
- Define `<Name>Response(BaseModel)` with `model_config = ConfigDict(frozen=True, extra="forbid")`
  - Fields: `status: <Name>Status`, `message: str = ""`, `<name>Case: <Name>Case`, plus any user-specified fields
- Import shared types from `app.common.types` as needed
- Include `from __future__ import annotations` at top

#### 3.3 `app/<name>/backend.py`
- Define `<Name>Backend(Protocol)` with `@runtime_checkable`
  - Add each backend method from user input as an abstract async method with keyword-only args
- Define `Stub<Name>Backend` class implementing all methods with hardcoded fixture data
- Include `from __future__ import annotations` at top

#### 3.4 `app/<name>/prompts.py`
- Define `<NAME>_BASE_PROMPT` string with placeholders: `{today_date}`, `{skill_summaries}`, `{tool_summaries}`, `{guardrail_rules}`
- Write the prompt based on user's role description and persona
- Define `<Name>PromptAssembler` class with:
  - `__init__(self, skill_loader, enforcer=None)`
  - `build_system_prompt(self, *, tools=()) -> str`
- Include `from __future__ import annotations` at top

#### 3.5 `app/<name>/agent.py`
- Define `<Name>Agent` class following the ProposalAgent pattern:
  - `__init__` with kwargs: `llm`, `skill_loader`, `backend`, `enforcer`, `checkpointer`, `memory_plugin`, `instrument_read_backend`
  - `_build_skill_loader()` — loads `<name>_local` skills + shared skills
  - `_build_tools()` — uses `create_common_tool_provider` + agent-specific provider
  - `_build_graph()` — creates LangGraph agent with `ToolStrategy(<Name>Response)`
  - `async run(request, context_id, case_context=None) -> str`
- Include `from __future__ import annotations` at top

#### 3.6 `app/<name>/tools/__init__.py`
- Re-export all tool factory functions

#### 3.7 `app/<name>/tools/<tool_name>_tool.py` (one per tool)
- Define `create_<tool_name>_tool(backend, *, agent_name, enforcer=None) -> BaseTool`
- Use `@tool` decorator from `langchain_core.tools`
- Tool calls the appropriate backend method

#### 3.8 `app/<name>/utils/__init__.py`
Empty file.

#### 3.9 `app/<name>/utils/providers.py`
- Define `create_<name>_tool_provider(backend, *, enforcer=None) -> ToolProvider`
- Returns tuple of all agent-specific tools

#### 3.10 `app/<name>/skills/<skill-name>/SKILL.md` (one per skill)
- Frontmatter with name, description, metadata
- Body with When to Use, instructions, and Available References sections

### Phase 4: Update Registration Points

#### 4.1 `app/providers/llm/router.py`
- Add agent name to `_KNOWN_AGENTS`
- If write agent, add to `_WRITE_AGENTS`

#### 4.2 `app/supervisor/utils/dispatch_builder.py` (if dispatch integration = yes)
- Import the new agent class
- Instantiate it in `build_default_dispatch_backend()`
- Add to `routes` dict

#### 4.3 `app/guardrails/config.yaml`
- Add agent-specific `prompt_rules` section
- Add empty `disabled_tools` and `disabled_skills` entries

#### 4.4 `app/plugins/contracts.py`
- Add `create_<name>_backend() -> <Name>Backend` to `DataAccessPlugin` Protocol

#### 4.5 `app/supervisor/skills/request-dispatch/references/dispatch_targets.md`
- Add the new agent as a dispatch target with description

### Phase 5: Generate Tests

Create test files under `tests/<agent_name>/`:

#### 5.1 `tests/<name>/__init__.py`
Empty file.

#### 5.2 `tests/<name>/test_types.py`
- Test response model validation (valid and invalid inputs)
- Test frozen model cannot be mutated

#### 5.3 `tests/<name>/test_backend.py`
- Test StubBackend returns expected fixture data
- Test StubBackend satisfies Protocol

#### 5.4 `tests/<name>/test_prompts.py`
- Test PromptAssembler produces valid prompt string
- Test all placeholders are filled

#### 5.5 `tests/<name>/test_agent.py`
- Test agent initializes with stub backend
- Test agent run() returns valid JSON matching response model

#### 5.6 `tests/<name>/tools/test_<tool>_tool.py` (one per tool)
- Test tool creation
- Test tool invocation with mock backend

### Phase 6: Verify

1. Run all new tests: `python -m pytest tests/<name>/ -v`
2. Run existing tests to confirm no regressions: `python -m pytest tests/ -v --timeout=30`
3. Type-check the new code: `python -m mypy app/<name>/`
4. Verify imports work: `python -c "from app.<name>.agent import <Name>Agent"`

### Phase 7: Present Summary

Show the user:
- List of all files created
- List of all files modified (registration points)
- Any manual steps remaining (e.g., updating Joule manifests, adding OData backend implementation)
- Suggest running the full test suite

## Available References

- agent-pattern.md: Complete annotated reference for the agent class pattern
- registration-checklist.md: All registration points that must be updated when adding an agent
