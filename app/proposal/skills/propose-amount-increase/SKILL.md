---
name: propose-amount-increase
description: Handle instrument amount increase proposals including new requests and follow-up questions.
metadata:
  version: "4.0.0"
  domain: treasury
---

# Instrument Amount Increase Proposal

## When to Use

Activate this skill when:
- User mentions "increase", "raise", "add amount", "top up", "additional funding"
- User says "increase loan", "increase deposit", "more funding"
- Keywords are combined with currency amounts or instrument references
- The business case is an amount increase on an existing financial instrument (increasing nominal amount for additional funding on a loan, deposit, or money market position)

## How to Fetch Deals

You will call the first-class MCP tool **directly**. Its name is:

```
mcp_TreaFinMCP_V2_list_Financial_Transaction
```

Step-by-step:

1. Validate all mandatory parameters from user input. If any missing, return `status: "awaiting_input"` and ask the user. **Never guess.**
2. Load reference `mcp_request_template.md` to see the exact argument structure (`p_keydate`, `filter`, `orderby`, `inlinecount`).
3. Load reference `odata_filter_template.md` and substitute placeholders with user-provided values.
4. Load reference `field_mapping.md` to know how to rename SAP field names → business field names in your response.
5. Call the MCP tool with the constructed arguments.
6. Parse `d.results`, rename fields per the mapping, and return the structured proposal per the schema below.

⚠️ Two gotchas (also in `mcp_request_template.md`):
- The top-level `p_keydate` argument is **plain ISO** (`YYYY-MM-DDT00:00:00`), **without** a `datetime'...'` wrapper.
- Date literals **inside** the `$filter` expression **do** use `datetime'...'`.
- Do **not** pass `top` — the v2 schema rejects it.

## Single-Deal Detail Queries (Follow-Ups)

When the user follows up about a single specific deal already proposed
(e.g. "show me the cash flows on deal 1010/1000000000018",
"what's the current main flow on this one"), use the V4 single-deal
tools below. Reserve `mcp_TreaFinMCP_V2_list_Financial_Transaction`
for multi-deal listing — it is the wrong tool for a single-key lookup.

### Tool selection

| User intent | Tool |
|---|---|
| Header / metadata of one deal | `mcp_TreaFinMCP_V4_get_InterestRateInstrument_Details` |
| Header + a related collection (cash flow, main flow, conditions, ...) | `mcp_TreaFinMCP_V4_get_InterestRateInstrument_Details` with `expand` |
| Only one specific related collection without the header | the matching list tool, e.g. `mcp_TreaFinMCP_V4_list_MainFlow` |

⚠️ **Cash flow ≠ main flow.** They are DIFFERENT navigation properties
on the parent entity. Main flow is a SUBSET of cash flow (drawdown /
nominal payments only). If the user asks for "cash flow", do NOT
substitute `list_MainFlow` or expand the main-flow nav property —
you will return an incomplete answer.

### Discovering the right `expand` value

`expand` takes a navigation property name from the
InterestRateInstrument parent entity. SAP convention: nav property
names start with `_` (e.g. `_CashFlow`, `_MainFlow`, `_Condition`).
Available values change as the SAP backend evolves — do NOT hardcode
a fixed user-intent → expand-value mapping table.

To discover the correct nav property:

1. Call `mcp_TreaFinMCP_V4_get_metadata_sap_self` with
   `entityName="SAP__self.FinTransIntrstRateInstr_Type"` (the parent
   entity's fully-qualified type name; NOT the entity-set name
   "InterestRateInstrument"). This returns FILTERED metadata
   (~5k chars) — only that entity's structure including its
   `<NavigationProperty>` elements.
2. In the returned XML, find `<NavigationProperty Name="..."`.
   Match the user's intent to the property name semantically.
3. Pass the exact name found as `expand`.

**Never call `get_metadata_sap_self` without the `entityName`
filter.** The unfiltered call returns 300k+ chars of EDMX, far too
large to parse reliably; it leads to guessed field names and HTTP
400 errors.

### OData rules — must follow

These rules prevent the most common HTTP 400 errors on V4 tools:

1. **`select` cannot path into a navigation property.**
   ❌ `select="_CashFlow/PaymentDate"` → HTTP 400
      "No additional segments after navigation property allowed"
   ✅ Use `expand="_CashFlow"` instead — it returns the full
      nested record. `select` is for top-level fields only.
2. **Do NOT guess `orderby` field names.**
   The OData tool description shows `Price` / `Name` as GENERIC
   examples, not real SAP fields. SAP field names are not visible
   in the tool description. If the user does not need a specific
   sort, omit `orderby` entirely — default order is fine.
3. **Minimal-args principle.**
   Pass ONLY the required keys (`companycode`, `financialtransaction`)
   plus `expand` if needed. Skip `select`, `orderby`, `top`, `filter`
   unless you have a specific user-driven reason. The server returns
   the full record by default.

### Worked example — cash flow

User: "Show cash flows for deal 1010/1000000001698"

Step 1 — Discover the cash-flow nav property:
```
mcp_TreaFinMCP_V4_get_metadata_sap_self(
  entityName="SAP__self.FinTransIntrstRateInstr_Type"
)
```
→ XML contains a `<NavigationProperty Name="_CashFlow" ...>` element
   (use whatever name is actually present in the response).

Step 2 — Call the detail tool with `expand` = the discovered name:
```
mcp_TreaFinMCP_V4_get_InterestRateInstrument_Details(
  companycode="1010",
  financialtransaction="1000000001698",
  expand="<discovered_nav_property_name>"
)
```

Same discover-then-expand pattern for "main flow", "conditions",
"ratings", "additional flows", etc.

If the discovered metadata returns multiple plausible nav properties
for the user's request, ask the user to clarify rather than guessing.

## Available References

- `mcp_request_template.md` — exact tool-call argument structure (`p_keydate`, `filter`, `orderby`, `inlinecount`)
- `odata_filter_template.md` — `$filter` template with placeholders, ready to substitute
- `field_mapping.md` — 15 SAP field names → business field names, plus date-format conversion notes
- `scenarios.md` — 8 common parameter-extraction scenarios with sample user phrasing and the parameters they yield

## Input Requirements

### Key Fields

| Field | Description |
|-------|-------------|
| companyCode | SAP company code (e.g., "1000") |
| productType | SAP product type code — 3-character alphanumeric (e.g., "55A", "60B") |
| currencyCode | Currency of the instrument (e.g., "EUR", "USD") |
| increaseAmount | The additional amount to add |
| paymentDate | Date the increase takes effect |
| counterparty | Business partner / bank |
| financialTransactionNumber | SAP TRM transaction ID |

### Mandatory Parameters

Every parameter must come from the user's explicit input or case context — never guess or fabricate values.

- **Required for the MCP call**:
  1. `company_code` — SAP company code
  2. `product_type` — 3-character alphanumeric code (e.g., "55A", "60B"). Never accept free-text like "loan" or "money_market" — ask the user for the exact SAP product type code.
  3. `currency_code` — ISO 4217 currency code
  4. `payment_date` — exact date in YYYY-MM-DD format (see date handling rules below)

- **Optional** (needed for final proposal, not for the MCP fetch):
  1. `increase_amount` — the additional amount requested
  2. `counterparty` — appended to filter when provided
  3. `transaction_type` — appended to filter when provided

If ANY mandatory parameter is missing, return `status: "awaiting_input"` listing ALL missing parameters in a single response. If `increase_amount` is also missing, include it in the same response.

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
- "next three months" (period, not a date)

Example for vague date + missing amount:
```json
{
  "status": "awaiting_input",
  "proposalCase": "amount_increase",
  "message": "To process the amount increase, I need the following: (1) Increase Amount — the additional amount you want to add. (2) Payment Date — you mentioned 'next three months', but I need an exact date in YYYY-MM-DD format (e.g., '2026-06-15')."
}
```

## Interest Rate Conditions

The MCP tool returns a **single unified list** of all matching instruments across all interest condition categories (Fixed Rate 02, Variable Rate 03, and category 04). All instruments are returned in one `amountIncreaseDeals` array, ranked by `estimatedInterestRate`.

Each deal includes:
- `interestCategory` — the condition category code ("02", "03", or "04")
- `interestCategoryName` — human-readable category name (e.g., "Fixed Rate")
- `estimatedInterestRate` — the estimated cost rate (used for ranking)
- `percentageRate` — fixed interest rate (empty for variable instruments)
- `interestMarkupMarkdownValue` — markup over reference rate (empty for fixed instruments)
- `interestReference` — reference rate name like "EURIBOR-3M" (empty for fixed instruments)

Cost ranking: lowest `estimatedInterestRate` = item 1 (lowest cost).

## Step-by-Step Process

### Part A: New Request Workflow

1. **Parse Input**: Parse the user's natural-language query to extract parameters
2. **Identify Case**: Confirm this is an `amount_increase` case based on keywords
3. **Extract Parameters**: Pull company code, product type, currency, amount, payment date from query
4. **Check All Mandatory Parameters**: Verify all required parameters are present before proceeding
5. **Validate Payment Date**: Run payment date validation sequence (only after all params confirmed)
   - Parse the payment date (must be exact YYYY-MM-DD)
   - Verify the date is not in the past
   - Verify the date falls on a business day
   - If invalid, return `status: "awaiting_input"` asking for correction
6. **Fetch Deals**: Call `mcp_TreaFinMCP_V2_list_Financial_Transaction` with arguments built from the reference templates. Parse `d.results` and rename fields per `field_mapping.md`.
7. **Build Proposal**: Create proposal with the unified deals list ranked by estimated cost. Include a brief cost comparison in the message field.
8. **Return Output**: Return structured JSON with `status`, `proposalCase`, `proposalDetail` (containing `amountIncreaseDeals`, `increaseAmount`, `paymentDate`), `message`, and `ui_intent`

### ui_intent Rules

Set `ui_intent` to control whether the UI renders a proposal list:
- `"show_proposals"` — you are presenting a proposal list for the user to choose from (new request with deals, or rebuilt proposal after parameter change)
- `"message_only"` — all other cases: empty results, error messages, information queries, follow-up answers that do not produce a new proposal list

### Part B: Follow-up Question Handling

When the conversation has prior messages (follow-up turn):

| Response Type | Action | ui_intent |
|---------------|--------|-----------|
| Date correction | Re-validate and re-fetch with new date | `"show_proposals"` |
| Amount change | Update increaseAmount and rebuild proposal | `"show_proposals"` |
| Confirmation | Return final proposal with `status: "success"` | `"show_proposals"` |
| Rejection / Cancel | Return `status: "followup"` with acknowledgment | `"message_only"` |
| Clarification | Return `status: "awaiting_input"` with specific question | `"message_only"` |

### Handling Empty Results

When all mandatory parameters are present but the MCP tool returns `"__count": "0"` (empty `d.results`), respond with `status: "success"` and an empty `amountIncreaseDeals` array. Do NOT use `"awaiting_input"` — the query executed successfully, it simply found no matches.

### Message Format

The `message` field must display ALL fields from the response in a **single unified table**. Additionally, compute and display a "Days to End" column by calculating `(endTerm - today)` in days.

```markdown
### Amount Increase Proposals

| # | Deal | Company | Counterparty | Category | Rate | Est. Rate | Markup | Reference | Term | Days to End | Principal | Currency |
|---|------|---------|--------------|----------|------|-----------|--------|-----------|------|-------------|-----------|----------|
| 1 | 1000/FT-001 | Company A | Bank AG | Fixed (02) | 3.50% | 3.50% | — | — | 2026-01-01 — 2026-12-31 | 248 | 1,000,000.00 | EUR |
| 2 | 1000/FT-002 | Company A | Bank AG | Variable (03) | — | 1.25% | +0.50% | EURIBOR-3M | 2026-01-01 — 2027-06-30 | 430 | 500,000.00 | EUR |

Recommended: Deal FT-001 at estimated rate 3.50% — lowest cost option.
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
  "proposalCase": "amount_increase",
  "proposalDetail": {
    "amountIncreaseDeals": [
      {
        "item": 1,
        "companyCode": "1000",
        "companyCodeName": "Company Name",
        "financialTransactionNumber": "1000000000011",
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
        "nominalAmountCurrency": "EUR",
        "increaseAmount": "500000.00",
        "paymentDate": "2026-06-01"
      }
    ],
    "increaseAmount": "500000.00",
    "paymentDate": "2026-06-01"
  },
  "message": "Description with unified table showing all deals ranked by estimated rate"
}
```

### Empty Results Example

```json
{
  "status": "success",
  "proposalCase": "amount_increase",
  "proposalDetail": {
    "amountIncreaseDeals": [],
    "increaseAmount": "500000.00",
    "paymentDate": "2026-06-01"
  },
  "message": "No instruments matched your criteria (company_code=1000, product_type=55A, currency=EUR). Please verify the parameters or try different criteria."
}
```
