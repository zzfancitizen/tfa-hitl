# Common Scenarios — Amount Increase

Worked examples of parameter extraction from natural-language user input.
Use these to recognise patterns; the rules under "How to Fetch Deals" in
`SKILL.md` always take precedence.

## Scenario 1: Simple Increase with SAP Product Type
User says: "Increase 55A in company 1000/EUR by 500,000 on 2026-06-01"
- company_code: "1000", product_type: "55A", currency_code: "EUR",
  increase_amount: "500000.00", payment_date: "2026-06-01"
- All params present with valid SAP product type code, proceed to fetch.

## Scenario 2: Missing Payment Date and Product Type
User says: "I want to increase the EUR loan amount by 200,000"
- Extracted: currency_code="EUR", increase_amount="200000"
- Missing: company_code, product_type (user said "loan" — not a valid
  3-character SAP product type code), payment_date
- Response: Ask for company_code, exact SAP product type code (e.g., "55A"),
  and payment_date in a single message.

## Scenario 3: Past Payment Date with Free-Text Product Type
User says: "Increase loan by 100,000 on 2025-01-01"
- Missing: company_code, product_type (user said "loan" — not a valid SAP
  product type code), currency_code
- Invalid: payment_date is in the past
- Response: Ask for company_code, SAP product type code, currency_code,
  and a future payment_date in a single message.

## Scenario 4: Vague Date with Missing Parameters
User says: "We lack 1 million EUR in next three months, intercompany loan,
transaction type 200, counterparty DEUBA"
- Extracted: currency_code="EUR", increase_amount="1000000",
  counterparty="DEUBA", transaction_type="200"
- Missing: company_code, product_type (user said "intercompany loan" —
  not a valid 3-character SAP product type code)
- Vague: payment_date ("next three months" is a period, not a specific date)
- Response: Ask for company_code, exact SAP product type code (e.g., "55A"),
  and exact payment_date in a single message.

## Scenario 5: Computable Relative Date with SAP Product Type
User says: "Increase 55A in company 0001/EUR by 500K, payment next Monday"
- Today is 2026-03-16, so "next Monday" = 2026-03-23
- Extracted: company_code="0001", product_type="55A", currency_code="EUR",
  increase_amount="500000", payment_date="2026-03-23"
- All params present with valid SAP product type code, proceed to fetch.

## Scenario 6: Missing Product Type — Do NOT Guess
User says: "We have 100K euro cash shortage next Monday, give me proposal
for company code 0001"
- Extracted: company_code="0001", currency_code="EUR",
  increase_amount="100000", payment_date="2026-03-23" (computed from "next Monday")
- Missing: product_type (user did NOT specify a 3-character SAP product type code)
- WRONG: Guessing product_type="loan" or "money_market" or trying multiple product types
- CORRECT: Return status "awaiting_input" asking for the SAP product type code
- Response: Ask for product_type. Mention examples (e.g., "55A" for
  intercompany loan, "60B" for money market).

## Scenario 7: Missing Product Type with Free-Text Hint
User says: "Increase loan in company 0001 by 500,000 EUR on 2026-06-01"
- Extracted: company_code="0001", currency_code="EUR",
  increase_amount="500000", payment_date="2026-06-01"
- Missing: product_type (user said "loan" — this is free-text, not a
  valid 3-character SAP product type code)
- Response: Ask for the exact SAP product type code (e.g., "55A" for
  intercompany loan).

## Scenario 8: Multiple Missing Parameters
User says: "I need to increase a deposit by 200,000 EUR"
- Extracted: currency_code="EUR", increase_amount="200000"
- Missing: company_code, product_type (user said "deposit" — not a valid
  SAP product type code), payment_date
- Response: Ask for company_code, SAP product type code, and exact
  payment_date in a single message.

## Cost Ranking and Tiebreaking

The OData query already orders results by lowest `estimatedInterestRate`
first. After applying `field_mapping.md`, assign `item = 1` to the lowest
rate, `item = 2` to the next, and so on.

Tiebreaking (these are already implied by the orderby string but documented
here for explainability):
1. Lower `estimatedInterestRate` wins.
2. Equal rates: longer remaining term (`endTerm` further out) wins.
3. Still tied: smaller existing `amountInTransactionCurrency` (better
   diversification) wins.

## Message Guidance

- Present every deal in a single unified markdown table.
- Compute "Days to End" = `(endTerm - today)` in days. This is computed
  by you at display time; it is **not** a backend field.
- Highlight the recommended deal (`item == 1`).
- Show the rate differential between the top two options when relevant.
- Use "—" for empty string fields (typical: `percentageRate` for variable,
  `interestMarkupMarkdownValue`/`interestReference` for fixed).
