---
name: grill-me
description: Systematically interview the user about an ambiguous, incomplete, or unclear agent request until reaching shared understanding, resolving each branch of the decision tree before execution.
metadata:
  version: "1.0.0"
  domain: treasury
---

# Grill Me

## When to Use

Activate this skill when:
- A required parameter is missing or unclear (e.g. company code, currency, payment date)
- The user's intent could map to multiple business cases (e.g. premature repayment vs. amount increase)
- A decision has downstream dependencies that change the execution path
- The agent is unsure whether to proceed with assumptions or ask for clarification

## Input Requirements

- **Required**: An ambiguous or incomplete user request within an active agent conversation
- **Context needed**: CaseContext, prior conversation history, available business defaults

## Step-by-Step Process

1. **Walk the decision tree** — Identify every open question in the current request. For each branch, ask the user one question at a time.
2. **Provide a recommended answer** — For each question, suggest the most likely answer based on CaseContext, prior conversation, or business defaults. Let the user confirm or override.
3. **Resolve dependencies first** — If answering question B depends on the answer to question A, ask A first. Never skip ahead.
4. **Explore before asking** — If the answer can be found by querying existing data (e.g. using `mcp_TreaFinMCP_V4_get_InterestRateInstrument_Details` to fetch instrument details, or `mcp_TreaFinMCP_V2_list_Financial_Transaction` to scan candidate deals), fetch it first. Present the fetched value as a recommendation for the user to confirm — never silently adopt it as fact.
5. **Confirm understanding** — Once all branches are resolved, summarize the full intent back to the user in a single statement before executing.

## Output Format

Each question returns a structured response until fully aligned:

```json
{"status": "awaiting_input", "message": "<concise question with recommended answer>"}
```

Once all branches are resolved, return the confirmation summary:

```json
{"status": "awaiting_input", "message": "<full intent summary>\nShall I proceed?"}
```

### Example Flow

```
Agent: I see you want to increase an instrument. I need a few details:

1. Company code — Based on your previous request, I'd suggest "1000". Correct?
User: Yes

2. Currency — Your last proposal used EUR. Same currency?
User: No, USD this time

3. Payment date — You mentioned "next Monday". That resolves to 2026-03-30. Confirm?
User: Confirmed

Summary: Increase instrument in company 1000, currency USD, payment date 2026-03-30.
Shall I proceed with fetching proposals?
```

## Edge Cases

- **User says "I don't know"** — Offer the available options (e.g. list valid company codes or currencies from MCP data). If no options can be determined, explain what information is needed and why, then return `status: "awaiting_input"`.
- **MCP query fails or returns no results** — Fall back to asking the user directly. Do not block the flow on a tool failure.
- **User contradicts a prior answer** — Accept the correction, update the resolved value, and re-confirm any dependent questions whose answers may have changed.
- **Too many open questions** — If more than 5 questions remain unresolved, summarize what is known vs. what is still needed in a single message before continuing one-by-one.

## Rules

- NEVER guess or assume a value — always confirm with the user
- NEVER skip a question because the answer "seems obvious"
- Keep questions concise — one decision per message
- Stop grilling once all required parameters are confirmed
- Return `status: "awaiting_input"` for each question until fully aligned
