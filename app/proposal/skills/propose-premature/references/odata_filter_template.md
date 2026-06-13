# OData $filter Template — Premature Repayment

Substitute `{...}` placeholders with user-provided values. Date literals
inside `$filter` **must** be wrapped as `datetime'YYYY-MM-DDT00:00:00'`.

The premature filter differs from amount_increase in three ways:
1. Term **window** (`TermStartDate le ... and TermEndDate gt ...`) so the
   instrument is active on the payment date. `gt` (not `ge`) excludes
   instruments maturing exactly on the payment date — premature only
   applies to currently-active instruments, not those ending today.
2. Excludes zero-amount transactions (`AmountInTransactionCurrency ne 0`).
3. `currency_code` is appended unconditionally — it is a mandatory user
   input gated by the SKILL prompt. See `mcp_request_template.md` §6
   "Mandatory user inputs".

## Required clauses (always include all)

```
CompanyCode eq '{company_code}'
  and FinancialInstrumentProductType eq '{product_type}'
  and TermStartDate le datetime'{payment_date}T00:00:00'
  and TermEndDate gt datetime'{payment_date}T00:00:00'
  and AmountInTransactionCurrency ne 0
  and (FinancialInstrumentStatus eq '0'
       or FinancialInstrumentStatus eq '1'
       or FinancialInstrumentStatus eq '2'
       or FinancialInstrumentStatus eq '3'
       or FinancialInstrumentStatus eq '4'
       or FinancialInstrumentStatus eq '5'
       or FinancialInstrumentStatus eq '6')
  and (FinConditionInterestCategory eq '02'
       or FinConditionInterestCategory eq '03'
       or FinConditionInterestCategory eq '04')
```

## Currency clause (always required)

`currency_code` is mandatory — the SKILL gates on it before calling the
MCP tool. Always append:

```
  and TransactionCurrency eq '{currency_code}'
```

## Transaction-type clause (one of the two — never both)

If the user provides a transaction_type:
```
  and FinancialInstrTransactionType eq '{transaction_type}'
```

Otherwise default to category 200:
```
  and FinInstrTransactionCategory eq '200'
```

## Counterparty clause (only when provided)

```
  and Counterparty eq '{counterparty}'
```

## Combine

Join all clauses with ` and `. The final string goes into the `filter`
argument of the MCP tool. See `mcp_request_template.md` for placement.
