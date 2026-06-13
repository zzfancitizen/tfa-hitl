---
name: change-amount-increase
description: Validate and prepare an amount increase change on an existing treasury instrument.
metadata:
  version: "2.0.0"
  domain: treasury
---

# Amount Increase Change

## When to Use

Activate this skill when:
- User mentions "change", "execute", "book", "apply", "confirm amount increase", "proceed with increase"
- The proposal phase for an amount increase has been approved and the user wants to prepare the irreversible SAP operation for approval
- The changer needs to fetch instrument details, validate, and create a pending action for supervisor-managed approval

**CRITICAL: Never guess or assume.** All parameters must be explicitly stated by the user or present in CaseContext. If a required parameter is missing or unclear, return `status: "awaiting_input"` and ask the user.

## Input Requirements

The parameter names below match the `change_amount_increase` tool signature exactly. Use these names verbatim when calling the tool.

- **Required** (blocks instrument fetch):
  1. `company_code` — SAP company code (CaseContext key: `company_code`)
  2. `financial_transaction_number` — SAP TRM transaction ID (CaseContext key: `financial_transaction_number`)

- **Required** (blocks change execution):
  3. `increase_amount` — the additional amount (CaseContext key: `increase_amount`)
  4. `currency_code` — currency code (CaseContext key: `currency_code`)
  5. `payment_date` — date the increase takes effect (CaseContext key: `payment_date`)

- **Required** (always):
  6. `case` — always the literal string `"amount_increase"`

- **Derived** (not user-provided):
  7. `flow_type` — read from the existing main-flow record returned by
     `mcp_TreaFinMCP_V4_get_InterestRateInstrument_Details` (see Step 3 below).
     Take `FinTransFlowType` from the first element of the navigation array.

### CaseContext Field Mapping

| CaseContext Key | Tool Parameter |
|-----------------|----------------|
| `company_code` | `company_code` |
| `financial_transaction_number` | `financial_transaction_number` |
| `increase_amount` | `increase_amount` |
| `currency_code` | `currency_code` |
| `payment_date` | `payment_date` |

## Step-by-Step Process

1. Extract parameters from request + CaseContext
2. If `company_code` or `financial_transaction_number` missing → return `status: "awaiting_input"`
3. **Read the existing main flow record** to obtain `flow_type`.
   Follow the metadata-first procedure in
   `references/mcp_v4_read.md`:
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
   Read `FinTransFlowType` from the first element of the returned
   navigation array — that is your `flow_type`.
4. If fetch fails or the navigation array is empty → return `status: "error"`
5. If `increase_amount`, `currency_code`, or `payment_date` missing → return `status: "awaiting_input"`
6. Call `change_amount_increase(case="amount_increase", company_code=..., financial_transaction_number=..., flow_type=..., increase_amount=..., currency_code=..., payment_date=...)` → tool returns `confirm_required` and creates a pending action
7. Set `status: "await_confirm"` and present a human-readable summary of the confirmation details in the message field
8. Tell the user that approval must explicitly mention the financial transaction number
9. Do not call the tool again to execute; the supervisor gate executes the pending action after valid approval

## Metadata Discovery

Use `mcp_TreaFinMCP_V4_get_metadata_sap_self` whenever you are unsure about
the V4 entity structure or field names — not just when the user's wording is
ambiguous. Examples:

- The user says "對手方" / "counterparty" / "trade partner" — call metadata
  with `entityName=InterestRateInstrument` to confirm the real OData field
  name (`Counterparty`) before constructing a `select` argument.
- You are about to call `change_amount_increase` but cannot recall the exact
  argument shape — call metadata first; do not guess.

The read tool (`get_InterestRateInstrument_Details`) returns values; the
metadata tool returns the schema (entity / field names / nav properties).
Both have a place: read for data, metadata for structure.

### Follow-up Handling

| Response Type | Action |
|---------------|--------|
| Missing parameter provided | Re-validate and continue |
| User confirms change | Do not re-call the tool; remind the user to approve by explicitly mentioning the financial transaction number if needed |
| User modifies `payment_date` or `increase_amount` | Re-call `change_amount_increase(...)` with updated values to create a replacement pending action, present an updated confirmation summary |
| User aborts/cancels | `status: "followup"`, acknowledge cancellation, no tool call |
| User rejects confirmation | `status: "followup"`, acknowledge cancellation |

Only `payment_date` and `increase_amount` are modifiable after presenting the confirmation summary. All other parameters (company code, financial transaction, counterparty, currency, etc.) are immutable once set.

## Output Format

### Status Semantics

| Status | When | ui_intent |
|--------|------|-----------|
| `awaiting_input` | Required parameter missing or unclear | `"message_only"` |
| `await_confirm` | Confirmation form presented, waiting for user approval | `"message_only"` |
| `success` | Non-write validation completed; execution success is reported by the supervisor gate | `"message_only"` |
| `error` | Instrument not found, fetch failed, or backend POST failed | `"show_change_result"` |
| `followup` | User cancelled, aborted, or rejected the change | `"message_only"` |

### ui_intent Rules

Set `ui_intent` to control whether the UI renders a change result screen:
- `"show_change_result"` — do not set from the changer prepare path; irreversible execution is reported by the supervisor gate
- `"message_only"` — all other cases: confirmation summaries (await_confirm), parameter collection, cancellations, follow-up answers

## Available References
- `mcp_v4_read.md`: Metadata-first read workflow for the V4 instrument-details tool, including the textual hint scheme to pick the right `expand` nav property.
- `amount_increase_change_guidance.md`: Parameter validation rules and common scenarios
