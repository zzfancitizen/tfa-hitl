# Common Scenarios — Premature Repayment

Worked examples of parameter extraction from natural-language user input.
Use these to recognise patterns; the rules under "How to Fetch Deals" in
`SKILL.md` always take precedence.

## Scenario 1: All Parameters Provided with SAP Product Type
User says: "Find premature repayment options for 55A in company 0001/EUR,
payment date 2026-06-01"
- company_code: "0001", product_type: "55A", currency_code: "EUR",
  payment_date: "2026-06-01"
- All params present with valid SAP product type code, proceed to fetch.
- Returns unified list ranked by estimated rate **descending** (highest cost first).

## Scenario 2: Missing Payment Date and Product Type
User says: "Which EUR transactions can I repay early?"
- Extracted: currency_code="EUR"
- Missing: company_code, product_type (not specified), payment_date
- Response: Ask for company_code, exact SAP product type code (e.g., "55A"),
  and payment_date in a single message.

## Scenario 3: Free-Text Product Type
User says: "Find loans for early repayment in company 0001"
- Extracted: company_code="0001"
- Missing: product_type (user said "loans" — not a valid 3-character SAP
  product type code), currency_code, payment_date
- Response: Ask for SAP product type code, currency_code, and payment_date
  in a single message.

## Scenario 4: Vague Date with Missing Parameters
User says: "I want to repay some intercompany loans next month, EUR,
counterparty DEUBA"
- Extracted: currency_code="EUR", counterparty="DEUBA"
- Missing: company_code, product_type (user said "intercompany loans" —
  not a valid 3-character SAP product type code)
- Vague: payment_date ("next month" is a period, not a specific date)
- Response: Ask for company_code, exact SAP product type code (e.g., "55A"),
  and exact payment_date in a single message.

## Scenario 5: Computable Relative Date with SAP Product Type
User says: "Find premature options for 55A in company 0001/EUR, payment next Monday"
- Today is 2026-04-16, so "next Monday" = 2026-04-20
- Extracted: company_code="0001", product_type="55A", currency_code="EUR",
  payment_date="2026-04-20"
- All params present with valid SAP product type code, proceed to fetch.

## Scenario 6: Missing Product Type — Do NOT Guess
User says: "Show me early repayment options for company code 0001, EUR"
- Extracted: company_code="0001", currency_code="EUR"
- Missing: product_type (user did NOT specify a 3-character SAP product
  type code), payment_date
- WRONG: Guessing product_type="loan" or trying multiple product types
- CORRECT: Return status "awaiting_input" asking for the SAP product type
  code and payment_date
- Response: Ask for product_type and payment_date. Mention examples (e.g.,
  "55A" for intercompany loan, "60B" for money market).

## Scenario 7: Multiple Missing Parameters
User says: "I need to find transactions for early repayment"
- Missing: company_code, product_type, currency_code, payment_date
- Response: Ask for all four mandatory parameters in a single message.

## Cost Ranking and Tiebreaking

The OData query already orders results by **highest** `estimatedInterestRate`
first (descending — opposite of amount_increase). After applying
`field_mapping.md`, assign `item = 1` to the highest rate, `item = 2` to
the next, and so on.

Tiebreaking (these are already implied by the orderby string but documented
here for explainability):
1. Higher `estimatedInterestRate` wins (highest cost = top priority for
   early repayment).
2. Equal rates: longer remaining term (later `endTerm`) wins. The
   canonical orderby is `FinTransEstimatedInterestRate desc,TermEndDate desc`,
   so at equal rates the later end-date sorts first.
3. Still tied: smaller existing `amountInTransactionCurrency` (better
   diversification) wins.

## Message Guidance

- Present every deal in a single unified markdown table.
- Compute "Days to End" = `(endTerm - today)` in days. This is computed
  by you at display time; it is **not** a backend field.
- Highlight the recommended deal (`item == 1`) for early repayment.
- Show the rate differential between the top two options when relevant.
- Use "—" for empty string fields (typical: `percentageRate` for variable,
  `interestMarkupMarkdownValue`/`interestReference` for fixed).
