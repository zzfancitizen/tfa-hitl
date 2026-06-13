# Field Mapping — SAP → Business

> The MCP tool call **must** include a `select` argument listing all 15
> SAP-side names below. The verbatim `select` string lives in
> `mcp_request_template.md` under "Required `select` value" — that file is
> the single source of truth; copy from there. This file documents the
> SAP → business renaming applied to the response.

After the MCP tool returns, iterate `d.results` and rename each record's
keys per this table. The values are unchanged; only the keys change.

| SAP field name | Business field name |
|---|---|
| `CompanyCode` | `companyCode` |
| `CompanyCodeName` | `companyCodeName` |
| `FinancialTransaction` | `financialTransactionNumber` |
| `Counterparty` | `counterparty` |
| `BusinessPartnerName` | `counterpartyName` |
| `TermStartDate` | `startTerm` |
| `TermEndDate` | `endTerm` |
| `AmountInTransactionCurrency` | `amountInTransactionCurrency` |
| `FinTransFlowNomAmtCrcy` | `nominalAmountCurrency` |
| `ConditionPercentageRate` | `percentageRate` |
| `InterestMarkupMarkdownValue` | `interestMarkupMarkdownValue` |
| `InterestReference` | `interestReference` |
| `FinTransEstimatedInterestRate` | `estimatedInterestRate` |
| `FinConditionInterestCategory` | `interestCategory` |
| `FinCndnInterestCategoryName` | `interestCategoryName` |

Total: 15 fields.

## Date conversion

`TermStartDate` and `TermEndDate` come back as OData literals like
`/Date(1735776000000)/` (epoch milliseconds inside the wrapper).

Convert each to ISO date `YYYY-MM-DD` before placing into `startTerm` /
`endTerm`. The agent's response builder handles this automatically when it
receives the raw envelope. If you must convert inside the sandbox,
`datetime.fromtimestamp(ms / 1000, tz=timezone.utc).strftime("%Y-%m-%d")`
works directly.

## Item ranking and synthesis

- Add an `item` field to each renamed deal: `1` for the **highest**
  `estimatedInterestRate` (highest cost = top priority for early repayment),
  `2` for next, etc. The OData query already orders by this rate descending.
- Empty values stay empty strings (`""`), never `null`.

## Premature-specific note

Unlike amount_increase, premature deals do **not** carry an `increaseAmount`
or `paymentDate` field on each record. The structured proposal detail is
just `{ "prematureDeals": [ ... ] }`.
