# OData $filter Template — Amount Increase

Substitute `{...}` placeholders with user-provided values. Date literals
inside `$filter` **must** be wrapped as `datetime'YYYY-MM-DDT00:00:00'`.

## Required clauses (always include all)

```
CompanyCode eq '{company_code}'
  and FinancialInstrumentProductType eq '{product_type}'
  and TransactionCurrency eq '{currency_code}'
  and TermEndDate gt datetime'{payment_date}T00:00:00'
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

The status block keeps active instruments (codes 0–6). The interest-category
block returns Fixed (02), Variable (03), and Other (04) in one unified list.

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
