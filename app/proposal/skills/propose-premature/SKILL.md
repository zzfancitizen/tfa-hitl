---
name: propose-premature
description: Handle premature repayment proposals including new requests and follow-up questions.
metadata:
  version: "3.0.0"
  domain: treasury
---

# Premature Repayment Proposal

## When to Use

Activate this skill when:
- User mentions "premature", "early repayment", "prepay", "terminate early", "close early"
- User asks to see which transactions can be repaid early
- User asks for a list of transactions eligible for premature repayment
- The CFO wants analysis or a proposal for premature repayment (not execution)

**This skill is for ANALYSIS only.** It does not execute the repayment.
To execute, the Dealer (change_agent) handles that via the premature repayment workflow.

## How to Fetch Deals

You will call the first-class MCP tool **directly**. Its name is:

```
mcp_TreaFinMCP_V2_list_Financial_Transaction
```

Step-by-step:

1. Validate all mandatory parameters from user input. If any missing, return `status: "awaiting_input"` and ask the user. **Never guess.**
2. Load reference `mcp_request_template.md` to see the exact argument structure (`p_keydate`, `filter`, `orderby`, `inlinecount`).
3. Load reference `odata_filter_template.md` and substitute placeholders with user-provided values. Note the premature filter has a payment-date **window** (`TermStartDate le ... and TermEndDate gt ...`) — different from amount_increase. `gt` (not `ge`) excludes instruments maturing exactly on the payment date.
4. Load reference `field_mapping.md` to know how to rename SAP field names → business field names in your response.
5. Call the MCP tool with the constructed arguments.
6. Parse `d.results`, rename fields per the mapping, and return the structured proposal per the schema below.

⚠️ Two gotchas (also in `mcp_request_template.md`):
- The top-level `p_keydate` argument is **plain ISO** (`YYYY-MM-DDT00:00:00`), **without** a `datetime'...'` wrapper.
- Date literals **inside** the `$filter` expression **do** use `datetime'...'`.
- Do **not** pass `top` — the v2 schema rejects it.
- The orderby is **descending** by estimated rate (highest cost first — opposite of amount_increase).

## Single-Deal Detail Queries (Follow-Ups)

When the user follows up about a single specific deal already proposed
(e.g. "show me the main flow of deal 1010/1000000000018",
"what's the current outstanding amount on this one"), call
`mcp_TreaFinMCP_V4_get_InterestRateInstrument_Details` directly with
`companycode` and `financialtransaction`. Reserve
`mcp_TreaFinMCP_V2_list_Financial_Transaction` for multi-deal list
scenarios — it is the wrong tool for a single-key lookup.

If the user is asking for related data that requires expanding a
navigation property (cash flows, conditions, attributes, etc.):

1. Call `mcp_TreaFinMCP_V4_get_metadata_sap_self` with
   `entityName=InterestRateInstrument` to list the entity's navigation
   properties.
2. Pick the navigation property whose semantics best match what the
   user is asking about (e.g. for cash-flow questions, the property
   whose name typically contains 'MainFlow' or 'CashFlow' or similar).
3. Pass that exact navigation property name as the `expand` argument.

Do NOT hardcode any nav property name — schema is the source of truth,
metadata returns the real names. Use the textual hint above only to
disambiguate between candidates returned by metadata.

## Available References

- `mcp_request_template.md` — exact tool-call argument structure (`p_keydate`, `filter`, `orderby`, `inlinecount`)
- `odata_filter_template.md` — `$filter` template with placeholders, ready to substitute (includes the premature term window)
- `field_mapping.md` — 15 SAP field names → business field names, plus date-format conversion notes
- `scenarios.md` — common parameter-extraction scenarios with sample user phrasing

## Input Requirements

### Key Fields

| Field | Description |
|-------|-------------|
| companyCode | SAP company code (e.g., "0001") |
| productType | SAP product type code — 3-character alphanumeric (e.g., "55A", "60B") |
| currencyCode | Currency of the instrument (e.g., "EUR", "USD") |
| paymentDate | Reference date for filtering eligible instruments (e.g., "2026-06-15") |
| counterparty | Business partner / bank |
| transactionType | SAP transaction type filter |

### Mandatory Parameters

Every parameter must come from the user's explicit input or case context — never guess or fabricate values.

- **Required for the MCP call**:
  1. `company_code` — SAP company code
  2. `product_type` — 3-character alphanumeric code (e.g., "55A", "60B"). Never accept free-text like "loan" or "money_market" — ask the user for the exact SAP product type code.
  3. `currency_code` — ISO 4217 currency code
  4. `payment_date` — exact date in YYYY-MM-DD format (see date handling rules below)

- **Optional** (appended to filter when provided):
  1. `counterparty` — business partner ID
  2. `transaction_type` — SAP transaction type code

If ANY mandatory parameter is missing, return `status: "awaiting_input"` listing ALL missing parameters in a single response.

**CRITICAL: Do not guess parameter values.** If the user mentions a general term like "loan" or "money market", that is NOT a valid product_type — ask for the exact 3-character SAP product type code. If the user says nothing about product type, it is MISSING — do not assume any value.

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
- "by Q2", "by end of year" (range, not a specific date)

Example for vague date + missing params:
```json
{
  "status": "awaiting_input",
  "proposalCase": "premature",
  "message": "To search for eligible premature repayment transactions, I need the following: (1) Product Type — the SAP product type code (e.g., '55A'). (2) Payment Date — you mentioned 'next month', but I need an exact date in YYYY-MM-DD format (e.g., '2026-06-15')."
}
```

## Interest Rate Conditions

The MCP tool returns a **single unified list** of all matching instruments across all interest condition categories (Fixed Rate 02, Variable Rate 03, and category 04). All instruments are returned in one `prematureDeals` array, ranked by `estimatedInterestRate` descending.

Each deal includes:
- `interestCategory` — the condition category code ("02", "03", or "04")
- `interestCategoryName` — human-readable category name (e.g., "Fixed Rate")
- `estimatedInterestRate` — the estimated cost rate (used for ranking)
- `percentageRate` — fixed interest rate (empty for variable instruments)
- `interestMarkupMarkdownValue` — markup over reference rate (empty for fixed instruments)
- `interestReference` — reference rate name like "EURIBOR-3M" (empty for fixed instruments)

Cost ranking: **highest** `estimatedInterestRate` = item 1 (highest cost = top priority for premature repayment).

## Step-by-Step Process

### Part A: New Request Workflow

1. **Parse Input**: Parse the user's natural-language query to extract parameters
2. **Identify Case**: Confirm this is a `premature` case based on keywords
3. **Extract Parameters**: Pull company code, product type, currency, payment date from query
4. **Check All Mandatory Parameters**: Verify all required parameters are present before proceeding
5. **Validate Payment Date**: Run payment date validation sequence (only after all params confirmed)
   - Parse the payment date (must be exact YYYY-MM-DD)
   - If invalid, return `status: "awaiting_input"` asking for correction
6. **Fetch Deals**: Call `mcp_TreaFinMCP_V2_list_Financial_Transaction` with arguments built from the reference templates. Parse `d.results` and rename fields per `field_mapping.md`.
7. **Build Proposal**: Create proposal with the unified deals list ranked by estimated cost (descending). Include a brief cost comparison in the message field.
8. **Return Output**: Return structured JSON with `status`, `proposalCase`, `proposalDetail` (containing `prematureDeals`), `message`, and `ui_intent`

### ui_intent Rules

Set `ui_intent` to control whether the UI renders a proposal list:
- `"show_proposals"` — you are presenting a proposal list for the user to choose from (new request with deals, or rebuilt proposal after parameter change)
- `"message_only"` — all other cases: empty results, error messages, information queries, follow-up answers that do not produce a new proposal list

### Part B: Follow-up Question Handling

When the conversation has prior messages (follow-up turn):

| Response Type | Action | ui_intent |
|---------------|--------|-----------|
| Date correction | Re-validate and re-fetch with new date | `"show_proposals"` |
| Parameter change | Update parameter and rebuild proposal | `"show_proposals"` |
| Confirmation | Return final proposal with `status: "success"` | `"show_proposals"` |
| Rejection / Cancel | Return `status: "followup"` with acknowledgment | `"message_only"` |
| Clarification | Return `status: "awaiting_input"` with specific question | `"message_only"` |

### Handling Empty Results

When all mandatory parameters are present but the MCP tool returns `"__count": "0"` (empty `d.results`), respond with `status: "success"` and an empty `prematureDeals` array. Do NOT use `"awaiting_input"` — the query executed successfully, it simply found no matches.

### Message Format

The `message` field must display ALL fields from the response in a **single unified table**. Additionally, compute and display a "Days to End" column by calculating `(endTerm - today)` in days.

```markdown
### Premature Repayment Proposals

| # | Deal | Company | Counterparty | Category | Rate | Est. Rate | Markup | Reference | Term | Days to End | Principal | Currency |
|---|------|---------|--------------|----------|------|-----------|--------|-----------|------|-------------|-----------|----------|
| 1 | 0001/FT-001 | Company A | Bank AG | Fixed (02) | 3.50% | 3.50% | — | — | 2026-01-01 — 2026-12-31 | 248 | 1,000,000.00 | EUR |
| 2 | 0001/FT-002 | Company A | Bank AG | Variable (03) | — | 1.25% | +0.50% | EURIBOR-3M | 2026-01-01 — 2027-06-30 | 430 | 500,000.00 | EUR |

Recommended for early repayment: Deal FT-001 at estimated rate 3.50% — highest cost option.
```

**Column mapping:**
- `#` → `item`
- `Deal` → `companyCode/financialTransactionNumber`
- `Company` → `companyCodeName`
- `Counterparty` → `counterpartyName`
- `Category` → `interestCategoryName` (`interestCategory`)
- `Rate` → `percentageRate` (show "—" if empty)
- `Est. Rate` → `estimatedInterestRate`
- `Markup` → `interestMarkupMarkdownValue` (show "—" if empty)
- `Reference` → `interestReference` (show "—" if empty)
- `Term` → `startTerm` — `endTerm`
- `Days to End` → computed: `(endTerm - today)` in days
- `Principal` → `amountInTransactionCurrency`
- `Currency` → `nominalAmountCurrency`

**CRITICAL:** "Days to End" is computed by you at display time from `endTerm`. It is NOT a backend field.

If no results matched, note: "No instruments matched the criteria."

## Output Format

### Status Semantics

| Status | When to Use |
|--------|-------------|
| `success` | Query completed (deals found OR no deals). The deals array may be empty. |
| `awaiting_input` | Mandatory params missing or invalid. Cannot proceed without user input. |
| `followup` | User rejected or cancelled during follow-up. |
| `error` | System error (backend failure, timeout). |

### Response Structure

```json
{
  "status": "success | awaiting_input | followup | error",
  "proposalCase": "premature",
  "proposalDetail": {
    "prematureDeals": [
      {
        "item": 1,
        "companyCode": "0001",
        "companyCodeName": "Company Name",
        "financialTransactionNumber": "1000000011",
        "counterparty": "DEUBA",
        "counterpartyName": "Bank Name",
        "startTerm": "2026-01-01",
        "endTerm": "2026-12-31",
        "percentageRate": "3.50",
        "interestMarkupMarkdownValue": "",
        "interestReference": "",
        "estimatedInterestRate": "3.50",
        "interestCategory": "02",
        "interestCategoryName": "Fixed Rate",
        "amountInTransactionCurrency": "1000000.00",
        "nominalAmountCurrency": "EUR"
      }
    ]
  },
  "message": "Description with unified table showing all deals ranked by estimated rate"
}
```

### Awaiting Input Example

```json
{
  "status": "awaiting_input",
  "proposalCase": "premature",
  "message": "To search for eligible premature repayment transactions, I need: (1) Product Type — the SAP product type code (e.g., '55A'). (2) Payment Date — an exact date in YYYY-MM-DD format. Please provide these values."
}
```

### Empty Results Example

```json
{
  "status": "success",
  "proposalCase": "premature",
  "proposalDetail": {
    "prematureDeals": []
  },
  "message": "No instruments matched your criteria (company_code=0001, product_type=55A, currency=EUR). Please verify the parameters or try different criteria."
}
```

## Important Rules

- This skill ONLY fetches and presents — it does NOT execute premature repayment.
- After presenting results, if the CFO wants to proceed with execution, inform them that the Dealer will handle the execution.
- Never guess or assume parameter values.
- When parameters are missing, always respond with a valid JSON object using `status: "awaiting_input"` — never output plain text reasoning.
- Never truncate or summarize proposal lists — include ALL deals returned by the MCP tool.
