# Registration Checklist

When adding a new specialist agent to this project, ALL of the following registration
points must be updated. Missing any one of these will cause runtime errors.

## Mandatory Updates

### 1. LLM Router — `app/providers/llm/router.py`

```python
_KNOWN_AGENTS: frozenset[str] = frozenset(
    {"supervisor", "proposal", "changer", "<new_agent>"}
)  # UPDATE: add new agent names here

# Only if the agent writes/modifies data:
_WRITE_AGENTS: frozenset[str] = frozenset(
    {"changer", "<new_agent>"}
)  # UPDATE: add new write agents here
```

**Why:** `create_agent_llm()` rejects unknown agent names with a `ValueError`.

### 2. Dispatch Builder — `app/supervisor/utils/dispatch_builder.py`

```python
from app.<name>.agent import <Name>Agent

def build_default_dispatch_backend(...) -> DispatchBackend:
    # ... existing agents ...

    # Add backend creation if using DataAccessPlugin:
    <name>_backend = data_access_plugin.create_<name>_backend() if data_access_plugin else None

    <name>_agent = <Name>Agent(
        enforcer=enforcer,
        backend=<name>_backend,
        memory_plugin=memory_plugin,
    )

    return InProcessDispatchBackend(
        routes={
            "proposal": proposal_agent.run,
            "changer": changer_agent.run,
            "<name>": <name>_agent.run,  # NEW
        }
    )
```

**Why:** The supervisor dispatches requests by agent name. Missing route = `KeyError`.

### 3. Guardrails Config — `app/guardrails/config.yaml`

Add under `prompt_rules`:
```yaml
  <name>:
    - "Agent-specific guardrail rule 1"
    - "Agent-specific guardrail rule 2"
```

Add under `enforcement.disabled_tools`:
```yaml
    <name>: []
```

Add under `enforcement.disabled_skills`:
```yaml
    <name>: []
```

**Why:** The enforcer looks up rules by agent name. Missing key = empty rules (safe but unintentional).

### 4. DataAccessPlugin Protocol — `app/plugins/contracts.py`

```python
@runtime_checkable
class DataAccessPlugin(Protocol):
    def create_proposal_backend(self) -> ProposalBackend: ...
    def create_changer_backend(self) -> ChangerBackend: ...
    def create_instrument_read_backend(self) -> InstrumentReadBackend: ...
    def create_<name>_backend(self) -> <Name>Backend: ...  # NEW
```

**Why:** The dispatch builder calls this method. Missing method = `AttributeError`.

### 5. Plugin Implementations

Update ALL DataAccessPlugin implementations:

- `app/plugins/stub_data_access.py` — add `create_<name>_backend()` returning `Stub<Name>Backend()`
- `app/plugins/odata_data_access.py` — add `create_<name>_backend()` (implement or raise NotImplementedError)
- `app/plugins/mcp_data_access.py` — add `create_<name>_backend()` (implement or raise NotImplementedError)

**Why:** All implementations must satisfy the Protocol.

### 6. Dispatch Targets Reference — `app/supervisor/skills/request-dispatch/references/dispatch_targets.md`

Add the new agent as a valid dispatch target so the supervisor knows when to route to it:

```markdown
### <name>
- **Role:** <Description of what this agent does>
- **Cases:** <Comma-separated list of supported cases>
- **When to dispatch:** <Criteria for routing to this agent>
```

**Why:** The supervisor uses this reference to decide routing.

## Optional Updates

### 7. Joule Manifests (if A2A capabilities change)

- `joule/a2a-manifest.json` — add new capabilities if the agent exposes new user-facing features

### 8. Test Infrastructure

- Create `tests/<name>/` directory with test files
- Ensure pytest can discover the new test directory

### 9. Documentation

- Update README.md if architectural overview mentions agent list
- Update any architecture diagrams

## Verification

After all updates, verify:

```bash
# Type check
python -m mypy app/<name>/

# Unit tests
python -m pytest tests/<name>/ -v

# Import check
python -c "from app.<name>.agent import <Name>Agent; print('OK')"

# Full test suite (no regressions)
python -m pytest tests/ -v --timeout=30
```
