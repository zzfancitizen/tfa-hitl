# AGENTS.md

## Core Philosophy

TEST-DRIVEN DEVELOPMENT IS NON-NEGOTIABLE. Every single line of production code must be written in response to a failing test. No exceptions.

NEVER GUESS OR ASSUME VALUES. All agents (supervisor, proposal, changer, and any future agents) must only use values explicitly provided by the user or present in CaseContext. If a required parameter is missing or unclear, the agent MUST return `status: "awaiting_input"` and ask the user. Never fabricate, infer, default, or assume any value — no matter how obvious it may seem.

I follow TDD with behavior-driven testing and functional programming principles. All work in small, incremental changes that maintain a working state.

---

## Quick Reference

**Key Principles:**
- Write tests first (TDD)
- Test behavior, not implementation
- NEVER guess or assume values — ask the user if anything is missing or unclear
- No `Any` types or unsafe casts
- Immutable data only
- Small, pure functions
- Pydantic strict mode always
- Use real models/schemas in tests, never redefine them

**Preferred Tools:**
- Language: Python (type hints everywhere, `from __future__ import annotations`)
- Testing: pytest + unittest.mock
- Data validation: Pydantic `BaseModel` (define models first, derive types from them)
- Behavior contracts: `typing.Protocol`
- State management: Immutable patterns (frozen Pydantic models, no in-place mutation)

**Detailed rules in `.Codex/rules/`:**
- `llm-discipline.md` — Think before coding, simplicity, surgical changes, goal-driven execution
- `code-style.md` — Functional style, immutability, naming
- `python.md` — Strict typing, Pydantic, Protocol
- `testing.md` — TDD, mocking boundaries, parametrize
- `workflow.md` — RED/GREEN/REFACTOR cycle
- `project-structure.md` — tools/ vs src/ convention
- `code-review.md` — Use code-review-graph MCP tools before Grep/Glob/Read

---

## Output Guardrails

- **Write to files, not chat** — When asked to produce a plan, document, or artifact, always persist it to a file.
- **Plan-only mode** — When asked for a plan or design only, produce ONLY that artifact. Do not write production code.
- **Incremental output** — Produce a first draft within 3-4 tool calls. Refine iteratively.

---

## Working with Codex

- ALWAYS follow TDD — no production code without a failing test
- Assess refactoring after every GREEN, but only if it adds value
- Update rules when introducing meaningful architectural or methodology changes
- When in doubt, favor simplicity and readability over cleverness

## Git & Shell Commands
- Never chain commands with `&&` or `;` (e.g., `cd dir && git commit`). Compound Git commands trigger mandatory permission prompts.
- Run commands as separate, individual Bash tool calls.
- If you are already in the correct Git repository, do not explicitly use `cd` first.