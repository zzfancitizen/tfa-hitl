# Premature Repayment — Common Knowledge

## Business Scenario

The company wants to repay or terminate a treasury instrument before its scheduled maturity
date. Two outcomes are possible: a **repayment** (amount decrease that creates a cash flow
while the instrument remains active) or a **termination** (the instrument is fully closed).
The Analyzer provides a single cost-ranked proposal list covering all eligible instruments
regardless of interest rate type, and the Dealer handles execution after the end user selects
an instrument.

## Cost Optimization Strategy

The Analyzer returns a **single unified proposal list** (`prematureDeals`) covering all
interest condition categories (Fixed Rate, Variable Rate, and category 04). All instruments
are ranked together by estimated interest rate — the most expensive instrument to hold ranks
first and is the primary candidate for early termination. The proposal list is capped at the
top 10 results (`$top=10`).

### Ranking

When multiple instruments are eligible, rank by `estimatedInterestRate`:

1. **Estimated interest rate** (descending) — OData field `FinTransEstimatedInterestRate desc`; highest rate = highest cost = highest priority for premature repayment
2. **Term end date** (descending) — OData tiebreaker `TermEndDate desc`; later end date = longer remaining term = preferred when rates are equal
3. **Existing nominal amount** (ascending) — smaller positions preferred for diversification (post-retrieval heuristic; not enforced in OData query)

Each instrument carries its interest condition category (`interestCategory`: "02" = Fixed Rate,
"03" = Variable Rate, "04" = Other) and all relevant rate fields (`percentageRate`,
`interestMarkupMarkdownValue`, `interestReference`, `estimatedInterestRate`).

### Eligibility Filters

Instruments must meet all conditions to appear in the proposal list:
- Active date window: `TermStartDate le payment_date` and `TermEndDate gt payment_date`
- Non-zero amount: `AmountInTransactionCurrency ne 0`
- Active status: `FinancialInstrumentStatus` in (`0`, `1`, `2`, `3`, `4`, `5`, `6`)
- Transaction currency: `TransactionCurrency eq currency_code`
- Interest category: Fixed Rate (`02`), Variable Rate (`03`), or Other (`04`)
- Transaction type: `FinInstrTransactionCategory eq '200'` by default; overridden by `transaction_type` parameter if supplied
- Counterparty (optional): `Counterparty eq counterparty` when `counterparty` parameter is supplied

## Sub-Case Awareness

After the end user selects an instrument, the Dealer compares the requested repayment amount
against the instrument's outstanding payment amount to determine which confirmation options
to present:

| Condition | Confirm Options | Outcome |
|-----------|----------------|---------|
| Repayment amount < payment amount | Confirm (repayment only) | Amount decrease; instrument stays active |
| Repayment amount = payment amount | Confirm OR Confirm & Terminate | End user chooses: decrease or close the instrument |
| Repayment amount > payment amount | Confirm OR Confirm & Terminate | After execution, remaining amount may need further processing |

- **Repayment** means a partial or full amount decrease — a cash flow is created and the
  instrument remains active.
- **Termination** means the instrument is fully closed — only available when the repayment
  amount covers the full payment amount.
- When a remaining amount exists after execution, the end user is asked whether to process
  another transaction for the remainder.
- Break costs are not explicitly calculated in the current system; the cost impact is reflected
  through the rate ranking in the proposal phase.

## State Control for Premature Repayment

| Phase | Status | Who Decides |
|-------|--------|-------------|
| Missing parameters | awaiting_input | Analyzer asks end user |
| Proposal ready (unified deal list) | completed | Manager presents to end user |
| End user selects instrument | working | Manager dispatches to Dealer |
| Dealer fetches instrument details | working | Dealer compares amounts |
| Confirm options presented | await_confirm | End user chooses action |
| Execution complete | completed | Manager confirms to end user |
| Remaining amount exists | followup | End user decides next step |
| End user rejects / cancels | completed | Manager acknowledges |

## Manager's Review Checklist

When receiving the Analyzer's proposal for premature repayment:
- Verify the `prematureDeals` list is present (may be empty if no instruments matched)
- Note the estimated rate differential between the top-ranked options
- Flag instruments with upcoming maturity dates (poor candidates for premature action)
- Present a clear recommendation with rationale (highest `estimatedInterestRate` = highest cost = top priority)

When overseeing the Dealer's execution:
- Understand the sub-case: confirm whether the repayment amount triggers single-option
  (repayment only) or dual-option (repayment + terminate) flow
- After execution, watch for a remaining amount in the response — if present, the end user
  must be asked whether to process another transaction
- If the end user requests another transaction for the remainder, route it back as a
  follow-up dispatch
