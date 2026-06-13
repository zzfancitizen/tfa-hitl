# MCP Tool Call — Amount Increase

**Tool name** (paste verbatim into your tool call):

```
mcp_TreaFinMCP_V2_list_Financial_Transaction
```

## Arguments

| key | format | example |
|---|---|---|
| `p_keydate` | ISO8601 date-time, **NO `datetime'...'` wrapper** | `2026-05-18T00:00:00` |
| `filter` | OData `$filter` expression. Date literals **inside** the filter **DO** use `datetime'...'`. See `odata_filter_template.md`. | (see template) |
| `select` | **REQUIRED.** Comma-separated SAP field names, no spaces. Use the exact string in [Required `select` value](#required-select-value) below. | (see below) |
| `orderby` | (literal string, do not modify) | `FinTransEstimatedInterestRate asc,TermEndDate desc` |
| `inlinecount` | (literal string) | `allpages` |

## Required `select` value

Paste this string verbatim as the `select` argument:

```
CompanyCode,CompanyCodeName,FinancialTransaction,Counterparty,BusinessPartnerName,TermStartDate,TermEndDate,AmountInTransactionCurrency,FinTransFlowNomAmtCrcy,ConditionPercentageRate,InterestMarkupMarkdownValue,InterestReference,FinTransEstimatedInterestRate,FinConditionInterestCategory,FinCndnInterestCategoryName
```

These are the 15 SAP-side field names from `field_mapping.md` (renaming to
business names happens after the response returns).

## ⚠️ Critical gotchas

1. **`p_keydate` (top-level argument) is plain ISO**, e.g. `2026-05-18T00:00:00`.
   - WRONG: `"p_keydate": "datetime'2026-05-18T00:00:00'"` ← v2 returns 400
   - RIGHT: `"p_keydate": "2026-05-18T00:00:00"`

2. **Date literals INSIDE `filter` DO use `datetime'...'`**, e.g.
   `TermEndDate gt datetime'2026-05-18T00:00:00'`. The wrapper is required there.

3. **Do NOT pass `top`** — the v2 schema rejects unknown arguments.

4. **`select` is REQUIRED.** Without it the response carries every column
   on the parameterized entity (≈1.9MB / ~480k tokens) and the upstream LLM
   provider rejects the next turn with `'messages' must not be empty`. Always
   pass the verbatim string from [Required `select` value](#required-select-value).

## Response shape

```json
{
  "d": {
    "results": [ { "CompanyCode": "1010", "FinancialTransaction": "...", ... } ],
    "__count": "125"
  }
}
```

- Iterate `d.results`. Use `field_mapping.md` to rename SAP fields to business fields.
- `__count == "0"` ⇒ no matches. Return `status: "success"` with empty `amountIncreaseDeals`. **Never fabricate values.**

## Worked example call

```json
{
  "p_keydate": "2026-05-18T00:00:00",
  "filter": "CompanyCode eq '1010' and FinancialInstrumentProductType eq '55A' and TransactionCurrency eq 'EUR' and TermEndDate gt datetime'2026-05-18T00:00:00' and (FinancialInstrumentStatus eq '0' or FinancialInstrumentStatus eq '1' or FinancialInstrumentStatus eq '2' or FinancialInstrumentStatus eq '3' or FinancialInstrumentStatus eq '4' or FinancialInstrumentStatus eq '5' or FinancialInstrumentStatus eq '6') and (FinConditionInterestCategory eq '02' or FinConditionInterestCategory eq '03' or FinConditionInterestCategory eq '04') and FinInstrTransactionCategory eq '200'",
  "select": "CompanyCode,CompanyCodeName,FinancialTransaction,Counterparty,BusinessPartnerName,TermStartDate,TermEndDate,AmountInTransactionCurrency,FinTransFlowNomAmtCrcy,ConditionPercentageRate,InterestMarkupMarkdownValue,InterestReference,FinTransEstimatedInterestRate,FinConditionInterestCategory,FinCndnInterestCategoryName",
  "orderby": "FinTransEstimatedInterestRate asc,TermEndDate desc",
  "inlinecount": "allpages"
}
```
