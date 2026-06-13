# Amount Increase — Common Knowledge

## Business Scenario

The company needs additional funding. The department should find the most cost-effective
way to increase borrowing on existing instruments.

## Cost Optimization Strategy

When multiple instruments are eligible for an amount increase, the department MUST
recommend the instrument with the **lowest percentage rate** (lowest cost of borrowing).

Ranking criteria (in priority order):
1. **Percentage rate** (ascending) — lowest rate = lowest cost = highest priority
2. **Remaining term** (descending) — longer remaining term preferred for stability
3. **Existing nominal amount** (ascending) — smaller existing positions preferred to diversify

The Analyzer's proposal array MUST be sorted by priority (1 = best recommendation).
The priority field in each ProposalDeal reflects this ranking.

## State Control for Amount Increase

| Phase | Status | Who Decides |
|-------|--------|-------------|
| Missing parameters | awaiting_input | Analyzer asks end user |
| Proposal ready | completed | Manager presents to end user |
| end user approves | working | Manager dispatches to Dealer |
| Execution complete | completed | Manager confirms to end user |
| end user rejects | completed | Manager acknowledges |

## Manager's Review Checklist

When receiving the Analyzer's proposal for amount increase:
- Verify the lowest-rate instrument is ranked first
- Note the rate differential between options (cost savings)
- Flag any instruments with upcoming maturity
- Present a clear recommendation with rationale
