# Amount Increase Change Guidance

## Parameter Validation

| Parameter | Type | Validation |
|-----------|------|------------|
| `case` | string | Always `"amount_increase"` for this skill |
| `company_code` | string | 4-digit SAP company code (e.g., "1000") |
| `financial_transaction_number` | string | SAP financial transaction ID (numeric string) |
| `increase_amount` | decimal | Positive, non-zero, max 2 decimal places (e.g., "500000.00") |
| `currency_code` | string | ISO 4217 3-letter code (e.g., "EUR", "USD") |
| `payment_date` | string | ISO 8601 date (e.g., "2026-06-15") |
| `flow_type` | string | Read from V4 `_MainFlow` nav property — never ask the user (see `mcp_v4_read.md`) |

## CRITICAL: Never Guess

If a parameter is not explicitly provided or present in CaseContext, it is MISSING. Do not infer, assume, or fabricate values. Return `status: "awaiting_input"` listing all missing parameters in a single response.

## V4 Read Pattern (used in scenarios below)

The `flow_type` parameter is **derived** — read from the existing main-flow record. Always follow the metadata-first procedure in `mcp_v4_read.md`:

1. `mcp_TreaFinMCP_V4_get_metadata_sap_self(entityName="InterestRateInstrument")` → discover the nav property whose name matches "main flow"
2. `mcp_TreaFinMCP_V4_get_InterestRateInstrument_Details(companycode=..., financialtransaction=..., expand=<exact nav property name>)` → read the deal
3. Take `FinTransFlowType` from the first element of the navigation array — that becomes `flow_type`

For brevity, scenarios below abbreviate this as **"V4 read → flow_type"**.

## Scenarios

### 1: All Parameters in CaseContext
CaseContext: `company_code="1000"`, `financial_transaction_number="1000000011"`, `increase_amount="500000.00"`, `currency_code="EUR"`, `payment_date="2026-06-15"`
- V4 read → `flow_type="2100"`
- Call `change_amount_increase(case="amount_increase", company_code="1000", financial_transaction_number="1000000011", flow_type="2100", increase_amount="500000.00", currency_code="EUR", payment_date="2026-06-15")` → tool returns `confirm_required` and creates a pending action
- Set `status: "await_confirm"`, present confirmation details to user
- User must approve later by explicitly mentioning financial transaction number `1000000011`; do not call the tool again to execute

### 2: Missing Company Code
CaseContext: `financial_transaction_number="1000000011"`
- Cannot read instrument → return `status: "awaiting_input"`, ask for `company_code`

### 3: Missing Financial Transaction
CaseContext: `company_code="1000"`
- Cannot read instrument → return `status: "awaiting_input"`, ask for `financial_transaction_number`

### 4: Instrument Not Found
CaseContext: `company_code="1000"`, `financial_transaction_number="9999999999"`
- V4 read returns error or empty navigation array → return `status: "error"`

### 5: Follow-up with Missing Parameter
Previous: awaiting `company_code`. User: "Company code is 1000"
- Now complete → V4 read → flow_type → continue per Scenario 1

### 6: User Cancels
User: "Cancel"
- Return `status: "followup"` — no tool call

### 7: No Amount or Currency Yet
CaseContext: `company_code="1000"`, `financial_transaction_number="1000000011"`
- V4 read succeeds → return `status: "awaiting_input"`, ask for `increase_amount`, `currency_code`, `payment_date`

### 8: Full Confirm-Pending Flow
CaseContext: `company_code="1000"`, `financial_transaction_number="1000000011"`, `increase_amount="500000.00"`, `currency_code="EUR"`, `payment_date="2026-06-15"`
- V4 read → `flow_type="2100"`
- Call `change_amount_increase(case="amount_increase", company_code="1000", financial_transaction_number="1000000011", flow_type="2100", increase_amount="500000.00", currency_code="EUR", payment_date="2026-06-15")` → tool returns `confirm_required`
- Set `status: "await_confirm"`, present confirmation details to user
- User must approve later by explicitly mentioning financial transaction number `1000000011`; supervisor gate executes after valid approval

### 9: Pending Action Store Failure
Same as Scenario 8, but the pending action store fails closed
- Tool returns `"Error: <message>"`
- Return `status: "error"` with the error message

### 10: User Rejects Confirmation
Same as Scenario 8, but after `confirm_required` the user says "No" or "Cancel"
- Do NOT call the tool with `confirmed=True`
- Return `status: "followup"`, acknowledge the cancellation
