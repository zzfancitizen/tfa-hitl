# Treasury Transaction Agent

An A2A-protocol AI agent for SAP Treasury and Risk Management (TRM), built on LangGraph + LiteLLM + Application Foundation SDK.

---

## Table of Contents

- [Overview](#overview)
- [Architecture](#architecture)
- [Agent Descriptions](#agent-descriptions)
- [Key Patterns](#key-patterns)
- [Plugin System](#plugin-system)
- [MCP Integration](#mcp-integration)
- [Agent Memory Integration](#agent-memory-integration)
- [OData Integration](#odata-integration)
- [Skill System](#skill-system)
- [Tool Reference](#tool-reference)
- [Guardrails](#guardrails)
- [LLM Router](#llm-router)
- [Structured Logging](#structured-logging)
- [Joule / A2A Integration](#joule--a2a-integration)
- [Frontend Chat UI](#frontend-chat-ui)
- [Deployment](#deployment)
- [Quick Start](#quick-start)
- [Development](#development)
- [Configuration Reference](#configuration-reference)
- [Test Suite](#test-suite)
- [Project Structure](#project-structure)
- [Dependencies](#dependencies)

---

## Overview

The Treasury Transaction Agent is a **supervisor-first multi-agent system** that processes SAP TRM treasury requests. It exposes a single A2A endpoint (compatible with SAP Joule), runs a LangGraph reasoning loop, and delegates specialized work to in-process specialist agents via a dispatch mechanism.

**Current capabilities:**
- Amount increase proposals on SAP TRM financial transactions
- Amount increase execution via two-phase confirm-then-book flow (changer agent)
- Live OData v2 queries against `C_FINTRANSACTIONMANAGE_CDS`
- MCP (Model Context Protocol) in-process data access plugin with destination-based authentication
- External memory persistence via SAP Agent Memory Service (`AgentMemoryPlugin`)
- Sub-agents use in-memory checkpointers by default; supervisor optionally uses hybrid external checkpointer
- Multi-turn conversations with context preservation across agent boundaries
- Structured JSON envelope output (`SupervisorResponseEnvelope`) with typed fields (`Message`, `Proposals`, `Case`, `Action`)
- Status propagation (`awaiting_input`, `await_confirm`, `completed`, `error`) from specialist to A2A layer
- Plugin system for data access and memory backends (OData, MCP, stub, in-memory, agent_memory)
- Request deduplication for JSON-RPC `message/send` calls (in-flight coalescing + TTL cache)
- Per-conversation state isolation via `CaseContextStore` with TTL eviction and capacity limits
- Context window protection (200K token budget) across all agents
- Configurable guardrails with hard enforcement (Python) and soft enforcement (prompt injection)
- LLM router with tiered model selection and write-agent protection
- SAP Joule integration with rich card-based UI layouts

---

## Architecture

```
SAP Joule / A2A Client
        |  A2A protocol (JSON-RPC over HTTP/SSE)
        v
+-----------------------------------------------------------------------+
|  app/main.py                                                          |
|    1. Load .env.local (dotenv)                                        |
|    2. set_aicore_config() + auto_instrument()  [BEFORE LangChain]     |
|    3. AgentCard + A2AStarletteApplication                             |
|    4. A2ARawBodyLoggerASGI middleware (request dedup + logging)        |
|        |                                                              |
|  app/agent_executor.py                                                |
|    AgentExecutor  (bridges A2A <-> SupervisorAgent.stream)            |
|        |  AgentStatus -> TaskState mapping                            |
|        |  30s heartbeat for long-running tasks                        |
|        v                                                              |
|  app/supervisor/agent.py  (SupervisorAgent)                           |
|    LangGraph: START -> supervisor <-> tools  (recursion limit 50)     |
|        |  context_store: CaseContextStore  (TTL + capacity-bounded)   |
|        |  _active_dispatches: dict[context_id, target_agent_name]     |
|        |                                                              |
|        +-- prepare_dispatch_plan --------------------------------+    |
|        |                                              dispatch   |    |
|        +-- continue_dispatch --------------------------------+   |    |
|        |                                                     |   |    |
|        |                   InProcessDispatchBackend           |   |    |
|        |                           |                         |   |    |
|        |           +---------------+                         |   |    |
|        |           |                                         |   |    |
|        v           v                                         v   v    |
|  app/proposal/agent.py      app/changer/agent.py                      |
|  (ProposalAgent)            (ChangerAgent)                            |
|    create_agent()             create_agent()                          |
|    + response_format          + ToolStrategy output                   |
|    + MessageTrimMiddleware    + MessageTrimMiddleware                  |
|    + ResilientToolNode        + ResilientToolNode                     |
|                                                                       |
|  Backends resolved via Plugin System:                                 |
|    DataAccessPlugin -> ProposalBackend / ChangerBackend               |
|    MemoryPlugin     -> CaseContextStore / MemorySaver / Evictor       |
+-----------------------------------------------------------------------+
```

### Request Flow

1. SAP Joule sends a text message via A2A JSON-RPC
2. `A2ARawBodyLoggerASGI` middleware deduplicates the request (coalesces in-flight, replays cached)
3. `AgentExecutor` creates a task and streams events back via SSE (with 30s heartbeat)
4. `SupervisorAgent` enters its LangGraph loop (`START -> supervisor <-> tools`)
5. When specialist work is required, `prepare_dispatch_plan` calls `InProcessDispatchBackend`
6. The specialist agent runs and returns structured JSON with a `status` field
7. The supervisor wraps the final output in a `SupervisorResponseEnvelope` (typed JSON with `Message`, `Proposals`, `Case`, `Action`)
8. Status is extracted via a 3-tier pipeline and propagated to the A2A client
9. Follow-up messages route to the same specialist via `continue_dispatch` (active dispatch tracking)

### Initialization Order (Critical)

`app/main.py` **must** call `set_aicore_config()` + `auto_instrument()` **before** any LangChain/LangGraph imports. This is required for OpenTelemetry tracing hooks to initialize correctly.

---

## Agent Descriptions

### SupervisorAgent (`app/supervisor/agent.py`)

The entry point for all user requests. Acts as a **Financial Department Manager** that routes work to specialists.

**Persona (from prompt):**
- Manager (supervisor) -- owns user interaction and orchestration
- Analyzer (proposal_agent) -- data analysis and proposal generation
- Dealer (change_agent) -- transaction execution
- End user -- directives and approvals

**Key responsibilities:**
- Maintain conversation history via LangGraph `MemorySaver` (per `thread_id`/`context_id`)
- Extract business parameters from conversations and persist them to `CaseContext` via `CaseContextStore`
- Detect active dispatches and route follow-up messages to the same specialist (`continue_dispatch`)
- Scan specialist JSON responses for `status` field via 3-tier extraction pipeline
- Wrap final output in `SupervisorResponseEnvelope` (typed JSON with `Message`, `Proposals`, `Case`, `Action`)
- Stream real-time progress events (`AgentStreamEvent`) during tool execution

**Construction sequence:**
1. Plugin resolution: `DataAccessPlugin` and `MemoryPlugin` resolved via env-var-based plugin resolver
2. Skill loader: loads `supervisor_local` then `shared` roots (earlier wins on name collision)
3. Dispatch backend: lazily imports `ProposalAgent` and `ChangerAgent`, registers routes
4. Context store: `CaseContextStore` from `MemoryPlugin` (TTL-based, capacity-bounded)
5. Prompt assembly: `PromptAssembler` injects skill summaries into system prompt
6. Tool binding: `_build_tools()` composes providers, then `llm.bind_tools()`
7. Graph compilation: `_build_graph()` creates LangGraph state machine with `MemorySaver`

**LangGraph graph:** `START -> supervisor <-> tools` (recursive tool loop, `tools_condition` routing)

**Default model:** `sap/anthropic--claude-4.6-sonnet` (fast tier; override with `SUPERVISOR_MODEL`)

**Tools (6 total):** `load_skill_body`, `load_skill_reference`, `run_python_sandbox`, `prepare_dispatch_plan`, `continue_dispatch`, `update_case_context`

**Streaming:** `stream()` yields `AgentStreamEvent` objects with deduplication (emitted_tools set with run_id) and humanized tool names via `_FRIENDLY_TOOL_NAMES` + `_humanize_tool_result()`.

**LLM call pipeline:** system message injection -> message trimming -> `asyncio.wait_for(llm.ainvoke(), timeout=120)` -> tool call logging

---

### ProposalAgent (`app/proposal/agent.py`)

Specialist agent responsible for generating treasury instrument **proposals** (amount increases, premature terminations).

**Key responsibilities:**
- Fetch eligible deals from SAP TRM via OData `C_FINTRANSACTIONMANAGE_CDS`
- Return structured `ProposalResponse` JSON (via `ToolStrategy(ProposalResponse)` typed output)
- Accept `CaseContext` preamble injected by the supervisor, formatted as `[Case Context]\nkey: value`

**Construction sequence:**
1. `_context_id` ContextVar created
2. Skill loader resolves (`proposal_local` + `shared`)
3. Backend resolved via `DataAccessPlugin` (plugin system)
4. Prompt assembler constructed with skill loader
5. Tools built: `build_tools((common_provider, proposal_provider), agent_name="proposal")`
6. System prompt assembled (includes dynamic tool + skill summaries)
7. LLM resolved
8. Graph built with `create_agent()` + `MessageTrimMiddleware`

**Default model:** `sap/anthropic--claude-4.6-sonnet` (fast tier; override with `PROPOSAL_MODEL`)

**Tools (4 total):** `load_skill_body`, `load_skill_reference`, `run_python_sandbox`, `fetch_deals`

**Run signature:** `async def run(request: str, context_id: str, case_context: CaseContext | None = None) -> str`
This matches `AgentRunCallable = Callable[[str, str, CaseContext | None], Awaitable[str]]`.

**Backend:** Resolved via `DataAccessPlugin` (see [Plugin System](#plugin-system)).

---

### ChangerAgent (`app/changer/agent.py`)

Specialist agent responsible for **executing** treasury deal changes after supervisor approval.

**Key responsibilities:**
- Validate and execute approved changes (e.g., booking an amount increase)
- Fetch instrument details for selected transactions prior to executing changes
- Return structured `ChangerResponse` JSON with status and message for user confirmation
- Accept `CaseContext` preamble with pre-filled business parameters

**LangGraph graph:** Built via `create_agent()` with `ToolStrategy(ChangerResponse)` and `MessageTrimMiddleware`

**Default model:** `sap/anthropic--claude-4.6-sonnet` (fast tier; override with `CHANGER_MODEL`)

**Tools (5 total):** `load_skill_body`, `load_skill_reference`, `run_python_sandbox`, `fetch_instrument_details`, `change_amount_increase`

**Backend:** Resolved via `DataAccessPlugin` (see [Plugin System](#plugin-system)). `ChangerStatus` includes `await_confirm` for irreversible changes requiring user approval.

---

## Key Patterns

### ToolProvider Pattern

All tool assembly uses a composable `ToolProvider` protocol:

```python
# app/core/tool_registry.py
class ToolProvider(Protocol):
    def __call__(self, *, agent_name: str) -> tuple[BaseTool, ...]: ...

def build_tools(providers: tuple[ToolProvider, ...], *, agent_name: str) -> list[BaseTool]:
    ...
```

Each agent composes providers in `_build_tools()`:
- `create_common_tool_provider(skill_loader)` -- shared tools for all agents (3 tools)
- `create_supervisor_tool_provider(...)` -- supervisor-specific dispatch tools (2 tools)
- `create_proposal_tool_provider(backend)` -- proposal-specific OData tools (1 tool)
- `create_changer_tool_provider(backend)` -- changer-specific tools (2 tools)

All tool factories accept `agent_name: str` and include it in every log entry (`tool.called`, `tool.result`).

**Tool counts:** Supervisor = 6 (3 common + 2 supervisor + 1 context), Proposal = 4 (3 common + 1 proposal), Changer = 5 (3 common + 2 changer)

### CaseContext Blackboard

`CaseContext` is a **frozen, immutable Pydantic model** that carries business parameters across agent boundaries:

```python
class CaseContext(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", arbitrary_types_allowed=True)
    fields: dict[str, str] = Field(default_factory=dict)
```

**Immutability enforcement (double protection):**
1. `ConfigDict(frozen=True)` prevents `ctx.fields = new_dict`
2. `__getattribute__` override wraps `fields` in `MappingProxyType` at access time, preventing `ctx.fields["key"] = "val"`

**Serialization:** `model_dump()` and `model_dump_json()` bypass `__getattribute__` via `super().__getattribute__("fields")` to get the raw dict.

**Storage:** Managed by `CaseContextStore` (`app/core/context_store.py`), a thread-safe, TTL-based store with capacity limits (default 10,000 entries). The supervisor accesses the current conversation's context via `context_id`.

**Update flow (via `update_case_context` tool):**
1. Filter empty-string values from provided updates
2. Get current context or empty `CaseContext()`
3. Merge: `{**current.fields, **provided}`
4. Create **new** `CaseContext(fields=merged)` (immutable swap, never in-place mutation)
5. Store via `_set_case_context(updated)`

**Dispatch flow:** `DispatchPlan` carries `case_context` -> `InProcessDispatchBackend` passes as 3rd arg to specialist `run()` -> specialist formats as preamble block:
```
[Case Context]
company_code: 1000
currency_code: EUR
```

### Multi-Turn Dispatch

The supervisor tracks active dispatches to correctly route follow-up messages:

```python
_active_dispatches: dict[str, str]  # context_id -> target_agent_name
```

1. `prepare_dispatch_plan` dispatches to a specialist and records `context_id -> target`
2. `continue_dispatch` looks up the active dispatch and routes follow-ups to the same agent (same conversation thread via `MemorySaver`)

**Dispatch routing** is handled by the supervisor's prompt + `request-dispatch` skill, which provides dispatch target definitions and routing guidance.

### Status Extraction Pipeline

A 3-tier extraction pipeline propagates specialist statuses to the A2A protocol layer:

```
Specialist JSON -> _try_parse_status (direct json.loads)
                -> _extract_status_from_text (code blocks regex, bare JSON regex)
                -> _extract_agent_status (iterates messages reverse, first match or "completed")
```

**Status enum values:** `working`, `awaiting_input`, `completed`, `error`, `await_confirm`

**Specialist status mapping:**
| Specialist Value | AgentStatus |
|-----------------|-------------|
| `awaiting_input` | `awaiting_input` |
| `await_confirm` | `await_confirm` |
| `error` | `error` |
| `success` | `completed` |
| `followup` | `completed` |

**A2A status mapping (in AgentExecutor):**
| AgentStatus | TaskState |
|-------------|-----------|
| `awaiting_input` | `input_required` |
| `await_confirm` | `input_required` |
| `error` | `failed` |
| `completed` | completed (with artifact) |

Both `stream()` and `invoke()` extract status -- `invoke()` returns `AgentResponse(status=..., message=...)`.

### Dispatch Contract

```python
class DispatchBackend(Protocol):
    async def prepare(self, plan: DispatchPlan) -> str: ...
```

Implementations:
- `NoopDispatchBackend` -- returns a formatted preview without calling any agent (Phase 1 fallback, also used for unknown targets)
- `InProcessDispatchBackend` -- routes to registered `AgentRunCallable` functions:
  ```python
  AgentRunCallable = Callable[[str, str, CaseContext | None], Awaitable[str]]
  # signature: (request, context_id, case_context) -> response
  ```
  Prepare flow: lookup target in `_routes` -> not found: `NoopDispatchBackend` fallback (no dispatch logs) -> found: log `dispatch.send`, call agent, log `dispatch.receive`, return response

**Default routes:** `proposal_agent -> ProposalAgent.run`, `change_agent -> ChangerAgent.run` (both lazy-imported).

### Context Window Protection

All agents apply message trimming to stay within the 200K Claude context window:

- **SupervisorAgent:** calls `trim_for_llm(messages)` directly in `_call_model()` before every LLM invocation
- **ProposalAgent / ChangerAgent:** pass `middleware=[MessageTrimMiddleware()]` to `create_agent()`
- Default limit: 200,000 tokens (override with `LLM_CONTEXT_MAX_TOKENS` env var)
- Uses LangChain `trim_messages(strategy="last", include_system=True, start_on="human", token_counter="approximate")`

**Token limit resolution order:**
1. Explicit `max_tokens` parameter (highest priority)
2. `LLM_CONTEXT_MAX_TOKENS` env var
3. `_DEFAULT_MAX_TOKENS = 200_000` (Claude 4.6 context window)

### Resilient Tool Execution

`ResilientToolNode` (`app/core/resilient_tool_node.py`) wraps LangGraph's `ToolNode` to prevent infinite retry loops:

- Tracks consecutive errors per tool name
- After `max_tool_retries` (default 2) consecutive failures, returns a stop message instead of letting the LLM retry
- Enforces a total tool call budget (`max_odata_calls_per_request`, default 50) across all tools
- Successful tool results reset the error counter for that tool
- Configured from `EnforcementLimits` via `ResilientToolNode.from_limits()`

### InstrumentReadBackend Protocol

`InstrumentReadBackend` (`app/common/backend.py`) is a shared `Protocol` used by both `ProposalAgent` and `ChangerAgent` to fetch instrument details:

```python
class InstrumentReadBackend(Protocol):
    async def fetch_instrument_details(
        self, *, company_code: str, financial_transaction: str, key_date: str = ""
    ) -> list[dict[str, str]]: ...
```

Both the OData and MCP backends satisfy this protocol. `StubInstrumentReadBackend` provides test-time data.

### OData Parameter Validation

`app/providers/odata/params.py` provides input validation for OData query parameters:

```python
ALPHANUMERIC_RE = re.compile(r"^[A-Za-z0-9_\-]{1,40}$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
AMOUNT_RE = re.compile(r"^\d+(\.\d{1,2})?$")

def validate_odata_param(value: str, name: str, pattern: re.Pattern[str]) -> str: ...
def escape_odata_string(value: str) -> str: ...
```

These validators are called at the OData backend layer before constructing query strings, preventing injection attacks.

---

`CheckpointEviction` (`app/core/checkpoint_eviction.py`) provides TTL-based memory cleanup:

- Prunes LangGraph `MemorySaver` checkpoints older than `ttl_seconds` (default 1200s / 20 min)
- Always preserves the latest checkpoint per thread (safety net)
- Cleans associated writes and orphaned blobs
- Thread-safe via `threading.Lock`
- TTL resolved from: explicit parameter > `CHECKPOINT_TTL_SECONDS` env var > 1200s default

---

## Plugin System

The plugin system (`app/plugins/`) decouples data access and memory backends from agent logic via Protocol-based contracts.

### DataAccessPlugin

Factory for backend implementations used by specialist agents:

```python
class DataAccessPlugin(Protocol):
    def create_proposal_backend(self) -> ProposalBackend: ...
    def create_changer_backend(self) -> ChangerBackend: ...
```

| Implementation | Env Trigger | Description |
|---------------|-------------|-------------|
| `EnvVarDataAccessPlugin` | `DATA_ACCESS_PLUGIN=odata` (default) | OData backends with destination resolution |
| `McpDataAccessPlugin` | `DATA_ACCESS_PLUGIN=mcp` | MCP in-process client with destination-based auth |
| `StubDataAccessPlugin` | `DATA_ACCESS_PLUGIN=stub` | Hardcoded test data |

### MemoryPlugin

Factory for conversation state management:

```python
class MemoryPlugin(Protocol):
    def create_context_store(self) -> ContextStore: ...
    def create_checkpointer(self) -> BaseCheckpointSaver: ...
    def create_evictor(self, checkpointer: BaseCheckpointSaver) -> CheckpointEvictor: ...
```

| Implementation | Description |
|---------------|-------------|
| `InMemoryPlugin` | `CaseContextStore` + LangGraph `MemorySaver` + checkpoint eviction (default) |
| `AgentMemoryPlugin` | External SAP Agent Memory Service via `HybridCheckpointer` |

### Plugin Resolution

`resolve_data_access_plugin()` and `resolve_memory_plugin()` read from `DATA_ACCESS_PLUGIN` and `MEMORY_PLUGIN` env vars (defaults: `odata` and `in_memory`). Both are `lru_cache(maxsize=1)` singletons.

**Sub-agent checkpointing:** Proposal and Changer agents always use an in-memory `MemorySaver` regardless of the `MEMORY_PLUGIN` setting. Only the supervisor uses the configured memory plugin for external checkpointing when `agent_memory` is selected.

---

## MCP Integration

The MCP (Model Context Protocol) plugin (`app/plugins/mcp_data_access.py`) provides an alternative in-process data access backend that connects to MCP servers via destination-authenticated connections.

### MCP Provider Architecture

```
McpDataAccessPlugin
    +-- load_mcp_servers(app.yaml)          # reads spec.servers list
    +-- load_destination_instance_name()    # reads spec.destinationInstanceName
    +-- read_destination_binding()          # resolves BTP binding
    +-- DestinationTokenProvider(binding)   # OAuth2 token lifecycle
    +-- McpClient(token_provider)           # in-process MCP session
    +-- _odata_plugin                       # fallback: EnvVarDataAccessPlugin
```

### MCP Tool Discovery

`McpDataAccessPlugin.get_tool_schemas()` returns `tuple[McpToolSchema, ...]` — lazily fetched from the server and cached. Each `McpToolSchema` describes an MCP tool with its input schema for LangChain integration.

### Configuration (`app.yaml` — `spec.servers`)

```yaml
spec:
  servers:
    - server_id: my-mcp-server
      destination: MY_DESTINATION_NAME
  destinationInstanceName: my-destination-instance
```

### MCP Tool Schema (`app/providers/mcp/tool_schema.py`)

```python
class McpToolSchema(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    name: str
    description: str
    input_schema: dict[str, object]
```

### Authentication

`DestinationTokenProvider` (`app/providers/mcp/auth.py`) fetches OAuth2 tokens via BTP Destination Service and injects them as Bearer tokens in MCP SSE requests. Tokens are refreshed as needed via `McpClient`.

---

## Agent Memory Integration

The Agent Memory plugin (`app/plugins/agent_memory/`) provides multi-pod-safe external memory backed by the SAP Agent Memory Service.

### Architecture

```
AgentMemoryPlugin
    +-- AgentMemoryClient           # OAuth2 REST client (base_url + token_url)
    +-- AgentMemoryContextStore     # CaseContext persistence (per agent_id + invoker_id)
    +-- AgentMemoryEvictor          # TTL-based remote session cleanup
    +-- HybridCheckpointer          # LangGraph checkpoint adapter over Agent Memory API
```

### HybridCheckpointer

`HybridCheckpointer` (`app/plugins/agent_memory/hybrid_checkpointer.py`) implements `BaseCheckpointSaver` against the Agent Memory REST API:
- Stores LangGraph checkpoints as serialized chat history (Anthropic message format)
- Converts LangChain `BaseMessage` ↔ OData-format via `message_converter.py`
- Enforces `MAX_HISTORY_MESSAGES` (default 50) and `HISTORY_MAX_TOKENS` (default 100K) limits
- TTL managed by `SESSION_TTL_SECONDS` (default 3600s)

### Required Environment Variables

| Variable | Description |
|----------|-------------|
| `AGENT_MEMORY_BASE_URL` | Agent Memory Service base URL |
| `AGENT_MEMORY_TOKEN_URL` | OAuth2 token endpoint |
| `AGENT_MEMORY_CLIENT_ID` | OAuth2 client ID |
| `AGENT_MEMORY_CLIENT_SECRET` | OAuth2 client secret |
| `AGENT_ID` | Agent identifier (default: `treasury-transaction-agent`) |
| `DEFAULT_INVOKER_ID` | Default invoker identifier (default: `a2a-user`) |

### Cache Layer

`AgentMemoryCache` (`app/plugins/agent_memory/cache.py`) provides a write-through cache layer in front of the remote service to reduce API call overhead.

---

## OData Integration

The proposal agent queries SAP TRM's `C_FINTRANSACTIONMANAGE_CDS` OData service.

### OData Pipeline

```
ProposalAgent
    +-- fetch_deals tool (app/proposal/tools/fetch_deals_tool.py)
    |       +-- ProposalBackend.fetch_deals()
    |               +-- ODataProposalBackend (app/proposal/src/odata_backend.py)
    |                       +-- build_fetch_deals_path() (app/proposal/src/odata.py)
    |                       |       +-- build_amount_increase_filter()
    |                       +-- DestinationResolver.resolve("ER1_001")
    |                       +-- httpx.AsyncClient GET (45s timeout)
    |                       +-- _extract_results() (v2/v4 envelope)
    |                       +-- transform_odata_deals() (field mapping + dates)

ChangerAgent
    +-- fetch_instrument_details tool (app/changer/tools/fetch_instrument_details_tool.py)
    |       +-- ChangerBackend.fetch_instrument_details()
    +-- change_amount_increase tool (app/changer/tools/change_amount_increase_tool.py)
            +-- ChangerBackend.change_amount_increase()
```

Backends are resolved via the **Plugin System** (`DataAccessPlugin`), not directly by env vars.

### ODataRequest

```python
class ODataRequest(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    path: str
    version: ODataVersion  # Literal["v2", "v4"]
```

Immutable value object pairing a URL path with its OData version. The version determines header format (`application/json` for v2, `application/json;odata.metadata=minimal` for v4) and response envelope extraction (`data["d"]["results"]` for v2, `data["value"]` for v4).

### Amount Increase Filter

Queries `C_FinTransactionManage` with:
- `CompanyCode`, `FinancialInstrumentProductType`, `TransactionCurrency`
- `TermEndDate gt datetime'YYYY-MM-DDT00:00:00'` (deals maturing after payment date)
- `FinancialInstrumentStatus` in `(0..6)` (7 active statuses)
- `FinConditionInterestCategory eq '02'` (interest-bearing instruments)
- Optional: `FinancialInstrTransactionType` (defaults to `FinInstrTransactionCategory eq '200'`)
- Optional: `Counterparty`

Returns up to 10 deals ordered by `TermEndDate asc`.

### Field Mapping (OData -> Agent)

| SAP OData Field | Agent Field |
|----------------|-------------|
| `CompanyCode` | `companyCode` |
| `CompanyCodeName` | `companyCodeName` |
| `FinancialTransaction` | `financialTransactionNumber` |
| `Counterparty` | `counterparty` |
| `BusinessPartnerName` | `counterpartyName` |
| `TermStartDate` | `startTerm` |
| `TermEndDate` | `endTerm` |
| `ConditionPercentageRate` | `percentageRate` |
| `AmountInTransactionCurrency` | `amountInTransactionCurrency` |
| `FinTransFlowNomAmtCrcy` | `nominalAmountCurrency` |

### Date Formatting

- **v2:** Parses OData epoch-millisecond format `/Date(1234567890)/` via regex, converts to `YYYY-MM-DD` using `datetime.fromtimestamp()` with UTC timezone
- **v4:** Passes ISO strings through as-is (v4 uses ISO dates natively)

### Response Transformation

`transform_odata_deals()` iterates raw results, applies field mapping + date formatting, and adds a 1-based `item` index. Returns `list[dict[str, str | int]]` (item is `int`, all others are `str`).

### Destination Resolution

```python
class DestinationResolver(Protocol):
    def resolve(self, name: str) -> ResolvedDestination: ...
    # ResolvedDestination: frozen Pydantic model with url: str, headers: dict[str, str]
```

- `StaticDestinationResolver` -- direct URL + basic auth headers (local dev / direct connection)
- `BtpDestinationResolver` -- resolves via BTP Destination Service instance using Application Foundation SDK. Handles both `TransparentProxyDestination` and `Destination` types.

### Error Handling

- `ODataFetchError(message, *, http_status: int | None)` -- carries optional HTTP status code
- Tool factories catch all exceptions and return error strings for LLM reasoning (`handle_tool_error = True`)
- Non-200 responses: extracts OData error from `response.json()["error"]["message"]["value"]`, falls back to raw text (truncated to 500 chars)
- `SAP_ODATA_SKIP_SSL` env var available for development SSL bypass

---

## Skill System

Skills are markdown files that provide domain instructions and reference data to agents at runtime.

### SKILL.md Format

```yaml
---
name: skill_name
description: One-line description shown in agent prompt
---
# Skill Body (markdown)
Instructions for the LLM...
```

Only `name` and `description` are allowed in frontmatter. Extra keys are silently dropped.

### Skill Loading

```python
loader = RuntimeSkillLoader()
loader.load_skill_roots([
    ("supervisor_local", app_dir / "supervisor" / "skills"),
    ("shared", app_dir / "common" / "skills"),
])
```

- **First-registered-wins:** earlier roots win on name collision (supervisor skills override shared skills)
- **Eager startup:** YAML frontmatter parsed at startup (fast -- name + description only)
- **Lazy runtime:** body markdown + references loaded on first LLM tool call, then cached in `_detail_cache`
- **Disabled skills:** `config.json` in a skill root with `{"disabled_skills": ["python-sandbox"]}`

### Available Skills

| Skill | Layer | Status | Purpose |
|-------|-------|--------|---------|
| `request-dispatch` | supervisor_local | Active | Dispatch routing instructions + `dispatch_targets.md` reference |
| `propose-amount-increase` | proposal_local | Fully implemented | Amount increase workflow (179 lines) + validation reference |
| `propose-premature` | proposal_local | Active | Premature termination proposal workflow |
| `change-amount-increase` | changer_local | Active | Amount increase execution workflow + change guidance reference |
| `business-cases` | shared | Reference | Business case definitions |
| `python-sandbox` | shared | Disabled in prod | Sandboxed Python execution |
| `grill-me` | shared | Placeholder | Reserved for future use |

### Prompt Integration

`format_skill_summaries_for_prompt()` generates a bullet list injected into system prompts:
```
- skill_name: description [layer=supervisor_local]
```

---

## Tool Reference

### Common Tools (all agents)

| Tool | Factory | Description |
|------|---------|-------------|
| `load_skill_body` | `create_load_skill_body_tool` | Load SKILL.md body markdown by skill name |
| `load_skill_reference` | `create_load_skill_reference_tool` | Load a named reference file from a skill |
| `run_python_sandbox` | `create_python_sandbox_tool` | Execute sandboxed Python (disabled in production) |

### Supervisor-Specific Tools

| Tool | Factory | Description |
|------|---------|-------------|
| `prepare_dispatch_plan` | `create_prepare_dispatch_plan_tool` | Dispatch to specialist, record active dispatch |
| `continue_dispatch` | `create_continue_dispatch_tool` | Route follow-up to active specialist conversation |
| `update_case_context` | `create_update_case_context_tool` | Merge business parameters into CaseContext blackboard |

Note: `update_case_context` is created directly (not via provider) because it requires `context_getter`/`context_setter` closures.

### Proposal-Specific Tools

| Tool | Factory | Description |
|------|---------|-------------|
| `fetch_deals` | `create_fetch_deals_tool` | Query SAP TRM for eligible financial transactions via OData |

### Changer-Specific Tools

| Tool | Factory | Description |
|------|---------|-------------|
| `fetch_instrument_details` | `create_fetch_instrument_details_tool` | Fetch detailed instrument information for a specific transaction |
| `change_amount_increase` | `create_change_amount_increase_tool` | Book an amount increase on a treasury instrument (stub backend) |

### Dependency Injection

All tool factories use **closure-based DI**: the factory captures dependencies and returns a configured `BaseTool`. No global state.

Key injected dependencies for supervisor tools:
- `context_id_provider: Callable[[], str]` -- current conversation ID
- `case_context_provider: Callable[[], CaseContext | None]` -- blackboard accessor
- `active_dispatches: dict[str, str]` -- mutable dict (the only mutation point)
- `registered_targets: frozenset[str]` -- known dispatch route keys

---

## Guardrails

The guardrail system (`app/guardrails/`) provides two enforcement layers controlled by `config.yaml`:

### Soft Guardrails (Prompt Injection)

Rules injected into LLM system prompts via `Enforcer.get_prompt_rules_for(agent)`:

- **Shared rules** (all agents): forbidden actions, required confirmations, parameter format rules
- **Agent-specific rules**: supervisor routing behavior, proposal sorting/formatting, changer confirmation flow
- **Intent rules**: blocked intents (supervisor refuses dispatch), confirmation-required intents (changer requires explicit approval)

### Hard Guardrails (Python Enforcement)

Enforced in application code — cannot be bypassed by the LLM:

| Check | Method | Description |
|-------|--------|-------------|
| Supported cases | `check_case()` | Blocks unsupported business case types (currently: `amount_increase` only) |
| Company codes | `check_company_code()` | Restricts operations to allowed company codes (empty = allow all) |
| Sandbox denylist | `check_sandbox_code()` | Blocks dangerous patterns in Python sandbox (filesystem, imports, reflection) |
| Disabled tools | `disabled_tools_for(agent)` | Per-agent tool disabling (common + agent-specific) |
| Disabled skills | `disabled_skills_for(agent)` | Per-agent skill disabling (common + agent-specific) |

### Enforcement Limits

All configurable via `config.yaml`:

| Limit | Default | Description |
|-------|---------|-------------|
| `graph_recursion_limit` | 50 | Max LangGraph iterations per request |
| `max_llm_calls_per_request` | 10 | Max LLM invocations per request |
| `max_odata_calls_per_request` | 50 | Max tool calls before budget exhaustion |
| `max_tool_retries` | 2 | Consecutive failures before tool is blocked |
| `context_ttl_seconds` | 1200 | CaseContext / checkpoint TTL |
| `sandbox_max_code_length` | 4000 | Max Python sandbox code length |
| `sandbox_timeout_seconds` | 15 | Python sandbox execution timeout |

---

## LLM Router

The LLM router (`app/providers/llm/`) provides tiered model selection with automatic fallback.

### Model Tiers (`config/models.yaml`)

| Tier | Models | Purpose |
|------|--------|---------|
| `capable` | `claude-4.6-opus` (p1), `claude-4.6-sonnet` (p2) | Complex reasoning (reserved) |
| `fast` | `claude-4.6-sonnet` (p1), `claude-4.5-haiku` (p2) | All agents (default) |

### Agent Tier Assignment

All agents currently use the `fast` tier (configured in `agent_tiers` section of `models.yaml`):

| Agent | Tier | Primary Model |
|-------|------|---------------|
| supervisor | fast | `claude-4.6-sonnet` |
| proposal | fast | `claude-4.6-sonnet` |
| changer | fast | `claude-4.6-sonnet` |

### Fallback Strategy

- **Read agents** (supervisor, proposal): `fast` tier with fallback to next priority model on failure
- **Write agents** (changer): same tier but no tier-level fallback (prevents weaker models from executing irreversible changes)
- Router retries: 2 attempts per model, 120s timeout, 60s cooldown after 3 failures

### Agent LLM Factory

`create_agent_llm(agent_name)` resolves the LLM for each agent:
1. Load `config/models.yaml`
2. Determine if agent is a write agent (changer)
3. Build `Router` with appropriate fallback strategy
4. Return `RouterChatLiteLLM` (subclass that logs fallback activations via OTel)

**Per-agent model overrides** via environment variables: `SUPERVISOR_MODEL`, `PROPOSAL_MODEL`, `CHANGER_MODEL`. Per-agent tier assignments are configured in the `agent_tiers` section of `config/models.yaml`.

---

All log entries are structured JSON emitted by `StructuredFormatter` (`app/logging_config.py`).

**Format:** `HH:MM:SS LEVEL    module.name -- message key1=val1 key2=val2`

Key log events:

| Event | Agent | Description |
|-------|-------|-------------|
| `agent.ready` | all | Agent initialized with tool count and names |
| `agent.invoked` | all | Incoming request with truncated input |
| `agent.llm_call.start` | supervisor | Before LLM call with message count |
| `agent.llm_call.end` | supervisor | After LLM call with triggered tool names |
| `agent.tools_used` | proposal/changer | List of tools invoked during a run |
| `agent.completed` | all | Final response with truncated output |
| `agent.error` | all | Exception details |
| `agent.llm_timeout` | supervisor | LLM call exceeded 120s timeout |
| `dispatch.send` | supervisor | Before dispatching to specialist (known targets only) |
| `dispatch.receive` | supervisor | After receiving specialist response |
| `stream.tool_start` | supervisor | Tool invocation started during streaming |
| `stream.tool_end` | supervisor | Tool completed during streaming |
| `skill.loaded` | all | Skill descriptor loaded at startup |
| `tool.called` | all | Tool invocation with parameters (truncated to 500 chars) |
| `tool.result` | all | Tool result with summary (truncated to 500 chars) |
| `request.received` | executor | A2A request received with context_id and task_id |
| `guardrail.config_loaded` | enforcer | Guardrail configuration loaded from YAML |
| `guardrail.blocked` | enforcer | Hard guardrail blocked an operation |
| `guardrail.disabled_tools` | enforcer | Tools disabled for agent |
| `guardrail.disabled_skills` | enforcer | Skills disabled for agent |
| `llm.call.completed` | observability | LLM call completed (with fallback detection) |
| `llm.call.failed` | observability | LLM call failed |
| `llm.fallback.activated` | observability | Tier fallback triggered (capable -> fast) |
| `operation.completed` | observability | OTel-tracked operation finished |
| `operation.failed` | observability | OTel-tracked operation errored |
| `resilient_tool_node.blocked` | tool_node | Tool blocked after max consecutive errors |
| `resilient_tool_node.budget_exhausted` | tool_node | Total tool call budget exceeded |
| `checkpoint.evicted` | eviction | Stale checkpoints pruned |
| `dedup.coalesced` | dedup | Duplicate request coalesced with in-flight original |
| `dedup.cache_hit` | dedup | Response served from dedup cache |
| `envelope.composed` | supervisor | SupervisorResponseEnvelope assembled from tool output |

All events include `agent_name` for filtering by agent in log aggregation tools. The `truncate()` utility caps strings at 500 characters.

---

## Joule / A2A Integration

The agent integrates with SAP Joule via the `joule/a2a/` directory, which defines the DAS capability, scenarios, functions, and UI layouts.

### Capability Registration

`capability.sapdas.yaml` registers the agent as a SAP DAS capability (`tta_code_base`) pointing to the `TREASURY_AGENT` system alias.

### Scenario Flow

`scenarios/treasury_trans_agent.yaml` handles:
- **First turn:** sends user message via `agent_invoke`, receives `agent_context_id` for session continuity
- **Follow-up turns:** includes `contextId` in subsequent calls to maintain multi-turn state
- **Response routing:** maps A2A task states (`completed` -> artifacts, `input-required` -> status, `failed` -> error)
- **Envelope parsing:** extracts `Message`, `Proposals`, `Case`, `Action` from `SupervisorResponseEnvelope`

### Functions

`functions/agent_invoke.yaml` is the core function that sends requests to the A2A endpoint and parses the response envelope using Handlebars templating.

### UI Layouts

| Layout | Description |
|--------|-------------|
| `display_proposal.yaml` | List card with "Select" postback buttons for amount-increase proposals |
| `display_change_result.yaml` | Booking outcome display |

### Internationalization

`i18n/messages.properties` contains all UI strings for localization.

---

## Frontend Chat UI

A React-based chat interface is included for testing the agent interactively.

**Location:** `frontend/`

**Features:**
- Streams responses from the A2A SSE endpoint
- Parses `SupervisorResponseEnvelope` for structured display (`parseEnvelope.js`)
- Displays `working` status events as progress indicators
- Handles `awaiting_input` and `await_confirm` states
- Debug panel for inspecting raw messages
- Chat export functionality

**Components:** `ChatInput`, `ChatMessage`, `DebugPanel`, `ErrorCard`, `StatusIndicator`, `ThinkingSteps`, `WelcomeBanner`

**Run:** See `frontend/README.md` for setup instructions.

---

## Deployment

### Dockerfile

Python 3.13 base image with SAP Artifactory pip index. Installs from `requirements.txt`, copies `app/` and `config/`, exposes port 5000, runs `python app/main.py --host 0.0.0.0 --port 5000`.

### SAP AppFoundation Manifest (`app.yaml`)

Kubernetes-style `Agent` workload (`workload.appfnd.sap/v1`):
- **Replicas:** 1
- **Resources:** 512Mi-1Gi memory, 100m-500m CPU
- **Probes:** liveness `/health`, readiness `/ready`
- **Model bindings:** `claude-4.6-opus`, `claude-4.6-sonnet`, `claude-4.5-haiku` (via `aws-bedrock`)
- **Environment:** `ODATA_PROXY_URL`, `ODATA_DESTINATION` for live OData connectivity

---

## Quick Start

### Prerequisites

- **Python** >= 3.13
- **[uv](https://github.com/astral-sh/uv)** — Python package manager
- **[Node.js](https://nodejs.org/)** >= 18 + **npm** — for the frontend chat UI
- SAP AI Core credentials (for live model calls)
- SAP Artifactory credentials (for Application Foundation SDK)

#### Install uv

**macOS / Linux:**

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

**Windows (PowerShell):**

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
```

**Or via pip (any platform):**

```bash
pip install uv
```

Verify: `uv --version`

#### Install Node.js + npm

Download the installer from [nodejs.org](https://nodejs.org/) (LTS recommended), or use a version manager:

**macOS (Homebrew):**

```bash
brew install node
```

**Windows (winget):**

```powershell
winget install OpenJS.NodeJS.LTS
```

**Any platform (nvm):**

```bash
# Install nvm: https://github.com/nvm-sh/nvm
nvm install 22
nvm use 22
```

Verify: `node --version && npm --version`

### 1. Install backend dependencies

```bash
uv sync
```

This installs all production + dev dependencies into a `.venv` virtual environment.

### 2. Install frontend dependencies

```bash
cd frontend
npm install
cd ..
```

### 3. Configure environment

Create `app/.env.local`:

```env
# SAP AI Core
AICORE_AUTH_URL=https://your-tenant.authentication.sap.hana.ondemand.com
AICORE_BASE_URL=https://api.ai.internalprod.eu-central-1.aws.ml.hana.ondemand.com
AICORE_CLIENT_ID=your-client-id
AICORE_CLIENT_SECRET=your-client-secret
AICORE_RESOURCE_GROUP=default

# Server
HOST=127.0.0.1
PORT=5000
AGENT_PUBLIC_URL=http://localhost:5000/

# Optional: OData backend (defaults to stub if not set)
# SAP_ODATA_URL=https://your-s4-system.corp
# SAP_ODATA_USER=your-user
# SAP_ODATA_PASSWORD=your-password
# SAP_ODATA_SKIP_SSL=true

# Optional: Model overrides (defaults to fast tier: claude-4.6-sonnet)
# SUPERVISOR_MODEL=sap/anthropic--claude-4.6-sonnet
# PROPOSAL_MODEL=sap/anthropic--claude-4.6-sonnet
# CHANGER_MODEL=sap/anthropic--claude-4.6-sonnet
```

### 4. Run the backend (A2A server)

```bash
uv run python -m app.main
```

The A2A endpoint will be available at `http://localhost:5000/`.

### 5. Run the frontend (chat UI)

In a separate terminal:

```bash
cd frontend
npm run dev
```

The Vite dev server starts at `http://localhost:3000`.

### 6. Test with A2A client (optional)

```bash
uv run python -c "
from a2a.client import A2AClient
import asyncio

async def main():
    client = A2AClient(url='http://localhost:5000/')
    result = await client.send_message('Increase loan amount for company 1000')
    print(result)

asyncio.run(main())
"
```

---

## Development

### Start the service locally

```powershell
uv run python app/main.py --host 0.0.0.0 --port 5000 *>&1 | Tee-Object -FilePath logs/agent.log
```

This starts the A2A server on all interfaces at port 5000 and streams all output (stdout + stderr) to both the console and `logs/agent.log`.

### Run backend tests

```bash
uv run pytest                                    # all tests
uv run pytest --cov=app --cov-report=term-missing # with coverage
uv run pytest tests/supervisor/                   # specific module
```

Coverage threshold: 60% (enforced via `fail_under=60` in `pyproject.toml`).

### Run frontend tests

```bash
cd frontend
npm test                  # single run
npm run test:watch        # watch mode
npm run test:coverage     # with coverage
```

### Lint

```bash
uv run ruff check .
uv run ruff format --check .
```

### Build frontend for production

```bash
cd frontend
npm run build
npm run preview
```

### TDD workflow

Per project convention, all production code must be written in response to a failing test:

1. **RED** -- write a failing test describing desired behavior
2. **GREEN** -- write minimum production code to make it pass
3. **REFACTOR** -- improve only if it adds clear value
4. **Wait for approval** -- never auto-commit

---

## Configuration Reference

| Environment Variable | Default | Description |
|---------------------|---------|-------------|
| `HOST` | `127.0.0.1` | Server bind host |
| `PORT` | `5000` | Server bind port |
| `AGENT_PUBLIC_URL` | `http://{host}:{port}/` | Public URL reported in agent card |
| `LOG_LEVEL` | `INFO` | Logging level (`DEBUG`, `INFO`, `WARNING`, `ERROR`) |
| `SUPERVISOR_MODEL` | `sap/anthropic--claude-4.6-sonnet` | LiteLLM model for supervisor |
| `PROPOSAL_MODEL` | `sap/anthropic--claude-4.6-sonnet` | LiteLLM model for proposal agent |
| `CHANGER_MODEL` | `sap/anthropic--claude-4.6-sonnet` | LiteLLM model for changer agent |
| `LLM_CONTEXT_MAX_TOKENS` | `200000` | Context window limit for message trimming |
| `SAP_ODATA_URL` | _(unset)_ | OData service base URL (enables live backend) |
| `SAP_ODATA_USER` | _(unset)_ | OData basic auth user |
| `SAP_ODATA_PASSWORD` | _(unset)_ | OData basic auth password |
| `SAP_ODATA_SKIP_SSL` | _(unset)_ | Skip SSL verification for OData requests (dev only) |
| `ODATA_DESTINATION_INSTANCE` | _(unset)_ | BTP Destination Service instance name |
| `ODATA_PROXY_URL` | _(unset)_ | OData proxy URL (for deployed environments) |
| `ODATA_DESTINATION` | _(unset)_ | OData destination name (for deployed environments) |
| `DATA_ACCESS_PLUGIN` | `odata` | Data access plugin (`odata`, `mcp`, or `stub`) |
| `MEMORY_PLUGIN` | `in_memory` | Memory plugin (`in_memory` or `agent_memory`) |
| `CHECKPOINT_TTL_SECONDS` | `1200` | TTL for LangGraph checkpoint eviction |
| `CONTEXT_TTL_SECONDS` | `1200` | TTL for CaseContext expiry |
| `AGENT_MEMORY_BASE_URL` | _(unset)_ | Agent Memory Service base URL (required for `agent_memory` plugin) |
| `AGENT_MEMORY_TOKEN_URL` | _(unset)_ | OAuth2 token endpoint (required for `agent_memory` plugin) |
| `AGENT_MEMORY_CLIENT_ID` | _(unset)_ | OAuth2 client ID (required for `agent_memory` plugin) |
| `AGENT_MEMORY_CLIENT_SECRET` | _(unset)_ | OAuth2 client secret (required for `agent_memory` plugin) |
| `AGENT_ID` | `treasury-transaction-agent` | Agent identifier for Agent Memory Service |
| `DEFAULT_INVOKER_ID` | `a2a-user` | Default invoker identifier for Agent Memory Service |
| `SESSION_TTL_SECONDS` | `3600` | Session TTL for Agent Memory Service |
| `MAX_HISTORY_MESSAGES` | `50` | Max chat history messages stored in Agent Memory |

---

## Test Suite

### Overview

- **129 test files** across `tests/` organized by module
- **1,609 test cases** collected
- **asyncio mode:** `auto` (all async tests run automatically)
- **Coverage target:** 60% minimum (`fail_under=60`)

### Test organization

```
tests/
  supervisor/          # SupervisorAgent, dispatch, envelope, prompts, tools, invoke, context
  proposal/            # ProposalAgent, OData backend, tools, prompts, types
  changer/             # ChangerAgent, backend, prompts, types
  common/              # Types, CaseContext, destinations, skill tools
  core/                # skill_loader, tool_registry, message_trim, prompt_utils, dedup, observability
  guardrails/          # Enforcer, guardrail config, prompt rules
  plugins/             # Plugin contracts, resolver, in-memory, OData, stub, MCP, agent_memory wiring
  providers/           # LLM router, fallback strategy, MCP client, OData params
  runtime/             # External memory integration tests
  test_proposal_multiturn_integration.py   # Full dispatch -> follow-up flow
  test_proposal_dispatch_integration.py    # Integration: supervisor <-> proposal
  test_agent_executor.py                   # A2A AgentExecutor bridge
  test_cross_agent_consistency.py          # Agent interface compatibility
  test_agent_compatibility.py              # Cross-agent plugin compatibility
  test_specialist_recursion_limits.py      # Recursion limit enforcement
  test_push_notification.py               # Push notification sender
```

### Testing patterns

**Mocking at boundaries only** -- LLM calls, HTTP requests, and external services are mocked; internal logic runs real code:

```python
# Factory function pattern for test setup
def _make_tool(self):
    backend = StubProposalBackend()
    return create_fetch_deals_tool(backend)

# AsyncMock for LLM responses
mock_llm = MagicMock()
mock_llm.ainvoke = AsyncMock(return_value=AIMessage(content="..."))
mock_llm.bind_tools = MagicMock(return_value=mock_llm)

# patch() for module-level dependencies
with patch("app.supervisor.agent.ChatLiteLLM") as mock_llm_cls:
    from app.supervisor.agent import SupervisorAgent
    agent = SupervisorAgent(llm=mock_llm, dispatch_backend=backend)
```

**Behavior-driven assertions** -- tests assert on observable outcomes, not internal state.

**parametrize** for repeated patterns -- used in OData filter, transform, and type validation tests.

**IsolatedAsyncioTestCase** for async tests (supervisor, proposal, dispatch integration).

### Running specific test modules

```bash
# Supervisor tests only
uv run pytest tests/supervisor/

# Proposal agent tests
uv run pytest tests/proposal/

# Integration tests
uv run pytest tests/test_proposal_multiturn_integration.py -v
```

---

## Project Structure

```
TreasuryTransactionAgent/
+-- app/
|   +-- main.py                          # A2A server entry point (telemetry-first init)
|   +-- agent_executor.py                # A2A <-> SupervisorAgent bridge
|   +-- logging_config.py                # StructuredFormatter (JSON-style logs)
|   +-- supervisor/
|   |   +-- agent.py                     # SupervisorAgent (LangGraph loop + streaming)
|   |   +-- prompts.py                   # PromptAssembler (system prompt builder)
|   |   +-- dispatch_contract.py         # DispatchBackend protocol + implementations
|   |   +-- types.py                     # SupervisorResponseEnvelope + supporting types
|   |   +-- tools/
|   |   |   +-- __init__.py              # Re-exports all supervisor tools
|   |   |   +-- dispatch_tools.py        # prepare_dispatch_plan + continue_dispatch
|   |   |   +-- context_tools.py         # update_case_context
|   |   +-- utils/
|   |   |   +-- envelope.py              # compose_response_envelope()
|   |   +-- src/
|   |   |   +-- providers.py             # create_supervisor_tool_provider
|   |   +-- skills/
|   |       +-- request-dispatch/        # Dispatch routing skill
|   |           +-- SKILL.md
|   |           +-- references/
|   +-- proposal/
|   |   +-- agent.py                     # ProposalAgent (create_agent + structured output)
|   |   +-- prompts.py                   # ProposalPromptAssembler
|   |   +-- types.py                     # ProposalInput, ProposalResponse, ProposalDeal*
|   |   +-- backend.py                   # ProposalBackend protocol + StubProposalBackend
|   |   +-- tools/
|   |   |   +-- __init__.py              # Re-exports fetch tool factories
|   |   |   +-- fetch_deals_tool.py      # create_fetch_deals_tool
|   |   +-- src/
|   |   |   +-- odata.py                 # ODataRequest + filter builders
|   |   |   +-- odata_backend.py         # ODataProposalBackend (httpx)
|   |   |   +-- odata_transform.py       # v2/v4 response transformation
|   |   |   +-- odata_errors.py          # ODataFetchError exception
|   |   |   +-- providers.py             # create_proposal_tool_provider
|   |   +-- skills/
|   |       +-- propose-amount-increase/ # Full workflow + references
|   |       +-- propose-premature/       # Premature termination proposal workflow
|   +-- changer/
|   |   +-- agent.py                     # ChangerAgent (OData-backed)
|   |   +-- prompts.py                   # ChangerPromptAssembler
|   |   +-- types.py                     # ChangerResponse, ChangerStatus
|   |   +-- backend.py                   # ChangerBackend protocol + StubChangerBackend
|   |   +-- tools/
|   |   |   +-- __init__.py              # Re-exports changer tools
|   |   |   +-- fetch_instrument_details_tool.py
|   |   |   +-- change_amount_increase_tool.py
|   |   +-- src/
|   |   |   +-- odata_errors.py          # ODataFetchError exception
|   |   |   +-- odata_backend.py         # ODataChangerBackend
|   |   |   +-- providers.py             # create_changer_tool_provider
|   |   +-- skills/
|   |       +-- change-amount-increase/  # Execution workflow + change guidance reference
|   +-- common/
|   |   +-- types.py                     # AgentStatus, AgentResponse, AgentStreamEvent,
|   |   |                                #   CaseContext, DispatchPlan, RuntimeSkill*
|   |   +-- backend.py                   # InstrumentReadBackend protocol + StubInstrumentReadBackend
|   |   +-- tools/
|   |   |   +-- skill_tools.py           # load_skill_body + load_skill_reference
|   |   |   +-- python_sandbox_tool.py   # run_python_sandbox
|   |   +-- src/
|   |   |   +-- destination.py           # DestinationResolver protocol + implementations
|   |   |   +-- providers.py             # create_common_tool_provider
|   |   +-- skills/
|   |       +-- config.json              # Disables python-sandbox in production
|   |       +-- python-sandbox/
|   |       +-- business-cases/          # Business case definitions
|   +-- core/
|   |   +-- skill_loader.py              # RuntimeSkillLoader (startup + lazy loading)
|   |   +-- tool_registry.py             # ToolProvider protocol + build_tools()
|   |   +-- message_trim.py              # trim_for_llm() + MessageTrimMiddleware
|   |   +-- prompt_utils.py              # format_case_context_preamble() + format_tool_summaries()
|   |   +-- context_store.py             # CaseContextStore (TTL + capacity-bounded)
|   |   +-- dedup.py                     # RequestDeduplicator (in-flight + TTL cache)
|   |   +-- observability.py             # OpenTelemetry instrumentation + fallback callbacks
|   |   +-- resilient_tool_node.py       # Error-resilient tool execution with retry budget
|   |   +-- checkpoint_eviction.py       # TTL-based MemorySaver cleanup
|   |   +-- push_notification.py         # LoggingPushNotificationSender
|   +-- plugins/
|   |   +-- contracts.py                 # DataAccessPlugin + MemoryPlugin protocols
|   |   +-- resolver.py                  # Plugin resolution via env vars
|   |   +-- odata_data_access.py         # EnvVarDataAccessPlugin (OData backends)
|   |   +-- mcp_data_access.py           # McpDataAccessPlugin (MCP in-process client)
|   |   +-- stub_data_access.py          # StubDataAccessPlugin (test data)
|   |   +-- in_memory.py                 # InMemoryPlugin (context store + checkpointer)
|   |   +-- agent_memory/               # AgentMemoryPlugin (SAP Agent Memory Service)
|   |       +-- plugin.py               # AgentMemoryPlugin factory
|   |       +-- client.py               # AgentMemoryClient (OAuth2 REST)
|   |       +-- context_store.py        # AgentMemoryContextStore
|   |       +-- evictor.py              # AgentMemoryEvictor (TTL cleanup)
|   |       +-- hybrid_checkpointer.py  # HybridCheckpointer (LangGraph adapter)
|   |       +-- message_converter.py    # LangChain <-> OData message format
|   |       +-- cache.py                # Write-through cache layer
|   +-- guardrails/
|   |   +-- enforcer.py                  # Enforcer (hard + soft guardrails)
|   |   +-- types.py                     # GuardrailConfig, EnforcementLimits, PromptRules
|   |   +-- config.yaml                  # Guardrail configuration
|   +-- providers/
|       +-- llm/
|           +-- config.py                # YAML config loader
|           +-- router.py                # RouterChatLiteLLM + tier fallback
|           +-- types.py                 # ModelConfig, Deployment
|       +-- mcp/
|           +-- auth.py                  # DestinationTokenProvider (OAuth2 for MCP)
|           +-- client.py                # McpClient (in-process SSE session)
|           +-- config.py                # load_mcp_servers() + load_destination_instance_name()
|           +-- destination.py           # read_destination_binding() (BTP binding)
|           +-- errors.py                # McpError exception types
|           +-- tool_schema.py           # McpToolSchema (frozen Pydantic)
|       +-- odata/
|           +-- errors.py                # ODataFetchError exception
|           +-- http_helpers.py          # Shared HTTP utilities
|           +-- params.py                # validate_odata_param() + regex constants
+-- tests/                               # 106 test files
+-- frontend/                            # React chat UI
+-- joule/
|   +-- a2a/
|       +-- capability.sapdas.yaml       # DAS capability registration
|       +-- capability_context.yaml      # Context configuration
|       +-- scenarios/                   # Joule scenario definitions
|       +-- functions/                   # agent_invoke + UI layouts
|       +-- i18n/                        # Internationalization strings
+-- config/
|   +-- models.yaml                      # LLM router model tiers + fallback config
+-- Dockerfile                           # Container image definition
+-- app.yaml                             # SAP AppFoundation deployment manifest
+-- pyproject.toml                       # Dependencies, pytest config, coverage
+-- requirements.txt                     # Pinned dependencies for Docker build
+-- README.md
```

### Structure Convention: `tools/` vs `src/`

**Critical:** `tools/` folders contain **only** files with `@tool`-annotated functions (LangChain `BaseTool` factories). All supporting code (backends, providers, transformers, helpers) lives in `src/`:

```
app/proposal/
  tools/          <- ONLY @tool factories (fetch_deals_tool.py, etc.)
  src/            <- Everything else (odata.py, odata_backend.py, providers.py)
```

---

## Dependencies

### Runtime

| Package | Version | Purpose |
|---------|---------|---------|
| `langchain` | 1.2.6 | Agent framework, `create_agent`, tool abstractions |
| `langchain-core` | 1.2.7 | `BaseTool`, `BaseMessage`, `ToolNode` |
| `langchain-litellm` | 0.3.5 | `ChatLiteLLM` LLM provider adapter |
| `langgraph` | 1.0.6 | Graph-based agent execution with memory |
| `litellm` | 1.81.0 | Multi-provider LLM gateway (SAP AI Core) |
| `a2a-sdk` | 0.3.22 | A2A protocol server + client |
| `sap-cloud-sdk` | 0.1.1 | SAP AI Core config + telemetry + destination resolution |
| `pydantic` | 2.12.3 | Data models, validation, structured output |
| `mcp` | 1.27.0 | Model Context Protocol in-process client |
| `pyjwt` | 2.11.0 | JWT decoding for MCP/Agent Memory OAuth2 tokens |
| `httpx` | 0.28.1 | Async HTTP for OData requests |
| `uvicorn` | 0.40.0 | ASGI server |
| `PyYAML` | 6.0.2 | SKILL.md frontmatter parsing |
| `python-dotenv` | 1.2.1 | `.env.local` loading |
| `rich` | 14.2.0 | Enhanced terminal output |
| `click` | 8.3.1 | CLI entry point (`--host`, `--port`) |

### Development

| Package | Purpose |
|---------|---------|
| `pytest` | Test runner |
| `pytest-asyncio` | Async test support (`asyncio_mode = auto`) |
| `pytest-cov` | Coverage reporting |
| `ruff` | Linting and formatting |

### Public Registry

Most dependencies are available from public PyPI. The `sap-cloud-sdk` package requires SAP Artifactory credentials (configured in `Dockerfile` and `pyproject.toml`).

---

## ORD & A2A Protocol

This project exposes **Open Resource Discovery (ORD)** endpoints and an **A2A Agent Card** for orchestrator/catalog discovery (UMS, Joule).

**Endpoints:**

| Endpoint | Auth | Purpose |
|----------|------|---------|
| `GET /.well-known/open-resource-discovery` | Open | ORD configuration entry point |
| `GET /open-resource-discovery/v1/documents/system-version` | Open | Static ORD document |
| `GET /open-resource-discovery/v1/documents/system-instance` | Open | Dynamic ORD document (tenant-aware) |
| `GET /agent-card` | Open* | Full A2A Agent Card (enriched at runtime) |

*Auth is currently `no_auth` for development; should be JWT-protected before production.

**Reference:** [ORD Agents and Protocols Specification](https://pages.github.tools.sap/CentralEngineering/open-resource-discovery-specification/spec-v1/concepts/ai-agents-and-protocols)