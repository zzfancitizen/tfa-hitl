# Premature Payment Change Guidance

## Parameter Validation

| Parameter | Type | Validation |
|-----------|------|------------|
| `case` | string | Always `"premature"` for this skill |
| `company_code` | string | 4-digit SAP company code (e.g., "1000") |
| `financial_transaction_number` | string | SAP financial transaction ID |
| `repayment_amount` | decimal | Positive, non-zero, max 2 decimal places (e.g., "500000.00") |
| `repayment_date` | string | ISO 8601 date (e.g., "2026-06-15") |
| `decrease_flow_type` | string | SAP flow type code — required for repayment action; user-supplied |
| `termination_date` | string | ISO 8601 date — required for termination action; user-supplied (never default) |
| `payment_amount` | decimal | Read from V4 `_MainFlow` nav property (`FinTransFlowPaytAmt`) — never ask the user |
| `currency_code` | string | Read from V4 `_MainFlow` nav property (`FinTransFlowPaytAmtCrcy`) — never ask the user |

## CRITICAL: Never Guess

If a parameter is not explicitly provided or present in CaseContext, it is MISSING. Do not infer, assume, or fabricate values. Return `status: "awaiting_input"` listing all missing parameters in a single response.

## V4 Read Pattern (used in scenarios below)

`payment_amount` and `currency_code` are **derived** from the existing main-flow record. Always follow the metadata-first procedure in `mcp_v4_read.md`:

1. `mcp_TreaFinMCP_V4_get_metadata_sap_self(entityName="InterestRateInstrument")` → discover the nav property whose name matches "main flow"
2. `mcp_TreaFinMCP_V4_get_InterestRateInstrument_Details(companycode=..., financialtransaction=..., expand=<exact nav property name>)` → read the deal
3. From the first element of the navigation array:
   - `FinTransFlowPaytAmt` → `payment_amount`
   - `FinTransFlowPaytAmtCrcy` → `currency_code`

For brevity, scenarios below abbreviate this as **"V4 read → payment_amount, currency_code"**.

## Sub-Case Determination

After the V4 read, compare `repayment_amount` with `payment_amount`:

| Comparison | Confirm Options | Action |
|-----------|----------------|--------|
| `repayment_amount == payment_amount` | Confirm (repayment) + Confirm & Terminate | User chooses action |
| `repayment_amount < payment_amount` | Confirm (repayment) only | Repayment cash flow |
| `repayment_amount > payment_amount` | Confirm (repayment) + Confirm & Terminate | After execution, ask customer about remaining amount |

## Scenarios

### 1: Equal Amounts — User Confirms Repayment
CaseContext: `company_code="1000"`, `financial_transaction_number="1000000011"`, `repayment_amount="1000000.00"`, `repayment_date="2026-06-15"`
- V4 read → `payment_amount="1000000.00"`, `currency_code="EUR"`
- repayment == payment → present two options
- `decrease_flow_type` missing → `status: "awaiting_input"`
- User provides `decrease_flow_type="1050"`
- User selects **Confirm** → `premature_payment(case="premature", company_code="1000", financial_transaction_number="1000000011", repayment_amount="1000000.00", payment_amount="1000000.00", currency_code="EUR", repayment_date="2026-06-15", decrease_flow_type="1050", terminate=False)` creates a pending repayment action
- Return `status: "await_confirm"` and tell the user to approve by explicitly mentioning financial transaction number `1000000011`

### 2: Equal Amounts — User Confirms & Terminates
CaseContext: as Scenario 1
- Same as Scenario 1 up to options
- User selects **Confirm & Terminate** → `termination_date` missing → `status: "awaiting_input"`, ask user for the exact termination date
- User provides `termination_date="2026-06-15"`
- Call `premature_payment(case="premature", company_code="1000", financial_transaction_number="1000000011", repayment_amount="1000000.00", payment_amount="1000000.00", currency_code="EUR", repayment_date="2026-06-15", terminate=True, termination_date="2026-06-15")` to create a pending termination action
- Return `status: "await_confirm"` and tell the user to approve by explicitly mentioning financial transaction number `1000000011`

### 3: Partial Repayment (repayment < payment)
CaseContext: `company_code="1000"`, `financial_transaction_number="1000000011"`, `repayment_amount="500000.00"`, `repayment_date="2026-06-15"`
- V4 read → `payment_amount="1000000.00"`, `currency_code="EUR"`
- repayment < payment → present **Confirm** only (no terminate option)
- `decrease_flow_type` missing → `status: "awaiting_input"`
- User provides `decrease_flow_type="1050"`
- User confirms → `premature_payment(case="premature", company_code="1000", financial_transaction_number="1000000011", repayment_amount="500000.00", payment_amount="1000000.00", currency_code="EUR", repayment_date="2026-06-15", decrease_flow_type="1050", terminate=False)` creates a pending repayment action
- Return `status: "await_confirm"`

### 4: Exceeds Balance — User Confirms Repayment
CaseContext: `company_code="1000"`, `financial_transaction_number="1000000011"`, `repayment_amount="2000000.00"`, `repayment_date="2026-06-15"`
- V4 read → `payment_amount="1000000.00"`, `currency_code="EUR"`
- repayment > payment → present two options: **Confirm** (repayment) or **Confirm & Terminate**
- `decrease_flow_type` missing → `status: "awaiting_input"`, ask user
- User provides `decrease_flow_type="1050"`
- User selects **Confirm** → `premature_payment(case="premature", ..., decrease_flow_type="1050", terminate=False)` creates a pending repayment action (capped at `payment_amount`)
- Tool returns `remaining_amount="1000000.00"`
- Ask customer: "Would you like to process another transaction for the remaining 1000000.00 EUR?"
- Customer says yes → `status: "followup"` with remaining details
- Customer says no → `status: "await_confirm"`

### 4b: Exceeds Balance — User Confirms & Terminates
CaseContext: as Scenario 4
- V4 read → `payment_amount="1000000.00"`, `currency_code="EUR"`
- repayment > payment → present two options
- User selects **Confirm & Terminate** → `termination_date` missing → `status: "awaiting_input"`, ask for exact termination date
- User provides `termination_date="2026-06-15"`
- Call `premature_payment(case="premature", company_code="1000", financial_transaction_number="1000000011", repayment_amount="2000000.00", payment_amount="1000000.00", currency_code="EUR", repayment_date="2026-06-15", terminate=True, termination_date="2026-06-15")` to create a pending termination action
- Tool returns `remaining_amount="1000000.00"`
- Ask customer: "Would you like to process another transaction for the remaining 1000000.00 EUR?"
- Customer says yes → `status: "followup"` with remaining details
- Customer says no → `status: "success"`

### 5: Missing Mandatory Parameters
CaseContext: `company_code="1000"`
- `financial_transaction_number`, `repayment_amount`, `repayment_date` missing
- Return `status: "awaiting_input"`, ask for all missing parameters at once

### 6: Transaction Not Found
CaseContext: `company_code="1000"`, `financial_transaction_number="9999999999"`
- V4 read returns error or empty navigation array → return `status: "error"`

### 7: User Cancels
- User says "Cancel" or "No"
- Return `status: "followup"`, acknowledge cancellation. Do NOT call `premature_payment`.

### 8: V4 Backend Error on Execution
- `premature_payment(...)` → V4 backend returns error (e.g. ETag conflict on `action_Terminate`, schema rejection on `create_MainFlow`)
- Return `status: "error"` with the error message

### 9: User Modifies Repayment Amount
- User changes `repayment_amount`
- Re-fetch instrument via V4 read if needed, re-determine confirm options, present updated details

### 10: User Provides termination_date Late (Follow-up)
- Earlier turn returned `status: "awaiting_input"` requesting `termination_date`
- User: "Terminate it on 2026-06-15"
- Call `premature_payment(case="premature", company_code=..., financial_transaction_number=..., repayment_amount=..., payment_amount=..., currency_code=..., repayment_date=..., terminate=True, termination_date="2026-06-15")` → `terminate_instrument`
- Return `status: "success"`
