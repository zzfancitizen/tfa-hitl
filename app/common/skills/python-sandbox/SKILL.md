---
name: python-sandbox
description: Write and execute a self-contained Python snippet when no existing skill or tool can answer the request.
metadata:
  version: "1.0.0"
  domain: treasury
---

# Python Sandbox

## When to Use

Activate this skill when:
- Ad-hoc computation (e.g. interest accrual, date arithmetic) is needed and no other tool covers it
- No other registered tool or skill can satisfy the request
- The agent needs to run a small, self-contained Python snippet for a calculation

## When NOT to Use

Do NOT use python-sandbox for:
- Formatting, pretty-printing, or tabulating data already returned by another tool (e.g. `mcp_TreaFinMCP_V4_get_InterestRateInstrument_Details`, `mcp_TreaFinMCP_V2_list_Financial_Transaction`, or any other `mcp_TreaFinMCP_*` tool)
- Displaying or presenting MCP/OData query results — present those directly in your response text
- Re-serialising JSON that is already human-readable
- Any task where you can answer by writing the result directly in your response

## Input Requirements

- **Required**: A computation or data transformation request that cannot be handled by existing tools
- **Supported modules**: Standard library modules not on the denylist (e.g., `math`, `json`, `re`, `datetime`)
- **Restrictions**:
  - Code must be self-contained
  - No filesystem access
  - No network access
  - No process spawning
  - Certain modules are denied (see python_sandbox.md reference for full denylist)

## Step-by-Step Process

1. Determine that no existing tool or skill can handle the request
2. Write a self-contained Python snippet for the computation
3. Call `run_python_sandbox` to execute the snippet in a restricted environment
4. Return the result to the user

## Output Format

The sandbox returns the result of the executed Python code. Output format depends on the computation performed.

## Available References
- python_sandbox.md: Sandbox restrictions, usage examples, and output format
