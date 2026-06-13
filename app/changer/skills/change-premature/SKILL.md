---
name: change-premature
description: Validate, confirm, and execute a premature repayment on an existing treasury instrument — either termination or repayment cash flow (amount decrease).
metadata:
  version: "2.0.0"
  domain: treasury
---

<!-- Stage 6 done state: terminate write path runs on V4 action_Terminate
via the changer backend. The read side (Step 5) and the repayment write
side already ran on V4. -->

# Premature Payment Change

## When to Use

Activate this skill when:
- User mentions "premature", "early repayment", "terminate early", "prepay", "close early", "repay before maturity"
- User says "repay loan", "close deposit", "terminate instrument"
- The user wants to execute an early repayment or termination of a treasury instrument
- Keywords are combined with amounts or instrument references

## Input Requirements

### Key Fields

The parameter names below match the `premature_payment` tool signature exactly. Use these names verbatim when calling the tool.

| Field | Description |
|-------|-------------|
| `case` | Always the literal string `"premature"` |
| `company_code` | SAP company code (e.g., "1000") |
| `financial_transaction_number` | SAP TRM transaction ID (e.g., "1000000011") |
| `repayment_amount` | The amount to be repaid (e.g., "500000.00") |
| `repayment_date` | Date of the premature repayment (e.g., "2026-06-15") |
| `currency_code` | ISO 4217 currency code (e.g., "EUR") — derived from V4 read (`FinTransFlowPaytAmtCrcy`) |
| `payment_amount` | Outstanding amount of the instrument — derived from V4 read (`FinTransFlowPaytAmt`) |
| `decrease_flow_type` | SAP flow type code — required for repayment action; user-supplied |
| `termination_date` | Date SAP records as the official termination — required for termination action; user MUST supply, never default |

### Mandatory Parameters for `premature_payment`

Every parameter must come from the user's explicit input or case context — never guess or fabricate values.

- **Required** (blocks instrument fetch):
  1. `company_code` — SAP company code
  2. `financial_transaction_number` — SAP TRM transaction ID

- **Required** (blocks execution):
  3. `repayment_amount` — the amount to be repaid
  4. `repayment_date` — exact date in YYYY-MM-DD format (see date handling rules below)

- **Required** (always):
  5. `case` — always the literal string `"premature"`

- **Derived** (not user-provided):
  6. `payment_amount` — read from the existing main-flow record's
     `FinTransFlowPaytAmt` returned by
     `mcp_TreaFinMCP_V4_get_InterestRateInstrument_Details` (do NOT ask the user)
  7. `currency_code` — read from the existing main-flow record's
     `FinTransFlowPaytAmtCrcy` (do NOT ask the user)

- **Conditionally required** (for repayment action only):
  8. `decrease_flow_type` — flow type for the repayment cash flow; **must be provided by the user**

- **Conditionally required** (for termination action only):
  9. `termination_date` — date SAP records as the official termination
     of the instrument; **MUST be provided by the user**, never default
     or infer from `repayment_date` (the two are semantically distinct
     and the business rule forbids guessing).

If ANY mandatory parameter is missing, return `status: "awaiting_input"` listing ALL missing parameters in a single response.

**CRITICAL: Do not guess parameter values.** If the user says nothing about a parameter, it is MISSING — do not assume any value.

### Handling Relative Dates

**Computable relative dates** — resolve these yourself to YYYY-MM-DD and proceed:
- "tomorrow", "day after tomorrow"
- "next Monday", "this Friday", "next Wednesday"
- "1st of next month", "last day of this month", "end of March"
- "in 3 days", "in two weeks from now"

Use today's date and compute the exact YYYY-MM-DD. Simple relative dates can
be computed inline; for anything involving tz-aware timestamps or epoch
milliseconds, the `run_python_sandbox` tool supports `datetime` and a shielded
`time` module (`time.sleep` and `time.tzset` are blocked).

**Truly vague dates** — ask the user for an exact date:
- "next month", "next week", "next quarter" (ambiguous day)
- "soon", "in the future", "later", "ASAP"

## Step-by-Step Process

### Part A: New Request Workflow

1. **Parse Input**: Parse the user's natural-language query to extract parameters
2. **Identify Case**: Confirm this is a `premature` case based on keywords
3. **Extract Parameters**: Pull `company_code`, `financial_transaction_number`, `repayment_amount`, `repayment_date` from query
4. **Check All Mandatory Parameters**: Verify all required parameters are present before proceeding
   - If `company_code` or `financial_transaction_number` missing → return `status: "awaiting_input"`
5. **Fetch Instrument**: Read the existing main flow record to obtain
   `payment_amount`, `payment_currency`, and any other counterparty /
   term fields needed for the confirmation summary. Follow the
   metadata-first procedure in `references/mcp_v4_read.md`:
   - Call `mcp_TreaFinMCP_V4_get_metadata_sap_self` with
     `entityName=InterestRateInstrument` to discover the entity's
     navigation properties.
   - Pick the navigation property whose semantics match "the deal's
     primary cash flow / main flow" — its name typically contains
     'MainFlow' or similar; use that as a textual hint to disambiguate
     between candidates returned by metadata.
   - Pass the **exact** navigation property name (as returned by
     metadata) as the `expand` argument to
     `mcp_TreaFinMCP_V4_get_InterestRateInstrument_Details`.
   Read `FinTransFlowPaytAmt` and `FinTransFlowPaytAmtCrcy` from the
   first element of the returned navigation array — those are
   `payment_amount` and `payment_currency`.
6. **If fetch fails or the navigation array is empty** → return `status: "error"`
7. **Check remaining mandatory parameters**: If `repayment_amount` or `repayment_date` missing → return `status: "awaiting_input"`
8. **Compare amounts and determine confirm options**:
   - `repayment_amount >= payment_amount` → present **two options**:
     1. **Confirm** — proceed with repayment (amount decrease)
     2. **Confirm & Terminate** — terminate the instrument instead
   - `repayment_amount < payment_amount` → present **one option**:
     1. **Confirm** — proceed with repayment (amount decrease)
9. **Collect decrease_flow_type**: For repayment action, `decrease_flow_type` is required. If missing → return `status: "awaiting_input"`, ask user to provide it.
10. **Collect termination_date** (only when user selects **Confirm & Terminate**): `termination_date` is required and MUST come from the user. If missing → return `status: "awaiting_input"`, ask the user for the exact termination date in YYYY-MM-DD. Do NOT default it to `repayment_date`, today, or any inferred value — the two dates are semantically distinct and the business rule forbids guessing.
11. **Prepare a pending action based on user's choice**:
    - User selects **Confirm** → call `premature_payment(case="premature", company_code=..., financial_transaction_number=..., repayment_amount=..., payment_amount=..., currency_code=..., repayment_date=..., decrease_flow_type=<value>, terminate=False)` to create a pending repayment action
    - User selects **Confirm & Terminate** → call `premature_payment(case="premature", company_code=..., financial_transaction_number=..., repayment_amount=..., payment_amount=..., currency_code=..., repayment_date=..., terminate=True, termination_date=<value>)` to create a pending termination action
    - Tell the user that final approval must explicitly mention the financial transaction number
12. **Check for remaining_amount** in the tool response:
    - If `remaining_amount` is present → ask customer: "The transaction has been processed. Would you like to process another transaction for the remaining {remaining_amount} {currency_code}?"
      - Customer says **yes** → return `status: "followup"` with details for the supervisor
      - Customer says **no** → return `status: "success"`
    - If no `remaining_amount` → return `status: "await_confirm"` with the pending action summary

### Part B: Follow-up Question Handling

| Response Type | Action |
|---------------|--------|
| Missing parameter provided | Re-validate and continue |
| Missing `decrease_flow_type` provided | Re-call `premature_payment(case="premature", ..., decrease_flow_type=<value>, terminate=False)` with all mandatory params |
| Missing `termination_date` provided | Re-call `premature_payment(case="premature", ..., terminate=True, termination_date=<value>)` with all mandatory params |
| User confirms (repayment) | Do not execute directly; remind the user to approve by explicitly mentioning the financial transaction number if needed |
| User confirms and terminates | Do not execute directly; remind the user to approve by explicitly mentioning the financial transaction number if needed |
| User wants another transaction (remaining) | Return `status: "followup"` |
| User modifies `repayment_amount`, `repayment_date`, or `termination_date` | Re-fetch instrument, present updated options |
| User aborts/cancels | `status: "followup"`, acknowledge cancellation, no tool call |

Only `repayment_amount`, `repayment_date`, `decrease_flow_type`, and `termination_date` are modifiable. All other parameters are immutable once set.

**Important — `decrease_flow_type` error:** If the tool returns `"Error: missing required parameter: decrease_flow_type"`, ask the user to provide `decrease_flow_type`, then re-call with all required parameters including the new value.

**Important — `termination_date` error:** If the tool returns `"Error: missing required parameter: termination_date"`, ask the user to provide the exact termination date in YYYY-MM-DD, then re-call `premature_payment(terminate=True, termination_date=<value>, ...)`. Do NOT default the date.

## Metadata Discovery

Use `mcp_TreaFinMCP_V4_get_metadata_sap_self` whenever you are unsure about
the V4 entity structure or field names — not just when the user's wording is
ambiguous. Examples:

- The user uses non-standard wording for a field (e.g. "对手方" / "trade
  partner" / "the bank we owe") — call metadata with
  `entityName=InterestRateInstrument` to confirm the real field name before
  building a `select` argument.
- You are about to call `premature_payment` and want to verify the exact
  argument shape — call metadata first; do not guess.

The read tool returns values; the metadata tool returns the schema. Both
have a place: read for data, metadata for structure.

## Sub-Case Logic

| Condition | Confirm Options | Pending Action |
|-----------|----------------|-------------|
| `repayment >= payment`, user selects Confirm | Confirm + Confirm & Terminate | `premature_payment(terminate=False)` creates pending repayment |
| `repayment >= payment`, user selects Confirm & Terminate | Confirm + Confirm & Terminate | `premature_payment(terminate=True, termination_date=<value>)` creates pending termination |
| `repayment < payment`, user confirms | Confirm only | `premature_payment(terminate=False)` creates pending repayment |

When `remaining_amount` is present in the response, ask customer before proceeding.

## Tool Response Format

The `premature_payment` tool never executes the backend write directly. It validates
inputs, creates a pending action, and returns a JSON string.

### Success:
```json
{
  "action": "confirm_required",
  "pending_action_id": "...",
  "case": "premature",
  "premature_case": "termination | repayment",
  "financial_transaction_number": "..."
}
```
Note: `remaining_amount` is included when `repayment_amount > payment_amount`.

### Error:
```
"Error: <message>"
```

## Output Format

### Status Semantics

| Status | When to Use | ui_intent |
|--------|-------------|-----------|
| `success` | Non-write validation completed; execution success is reported by the supervisor gate. | `"message_only"` |
| `awaiting_input` | Mandatory parameter missing. Cannot proceed without user input. | `"message_only"` |
| `await_confirm` | Confirmation presented, waiting for user approval. | `"message_only"` |
| `followup` | User cancelled, or remaining amount needs further processing. | `"message_only"` |
| `error` | Fetch failed, invalid amounts, or backend POST failed. | `"show_change_result"` |

### ui_intent Rules

Set `ui_intent` to control whether the UI renders a change result screen:
- `"show_change_result"` — do not set from the changer prepare path; irreversible execution is reported by the supervisor gate
- `"message_only"` — all other cases: confirmation summaries (await_confirm), parameter collection, cancellations, remaining amount questions

## Available References
- `mcp_v4_read.md`: Metadata-first read workflow for the V4 instrument-details tool, including the textual hint scheme to pick the right `expand` nav property.
- `premature_change_guidance.md`: Parameter validation rules and common scenarios
