---
name: business-cases
description: Treasury business case catalog with decision criteria and optimization strategies.
metadata:
  version: "1.0.0"
  domain: treasury
---

# Treasury Business Cases

## When to Use

Activate this skill when:
- The end user requests any treasury business case operation
- The Manager needs to identify the correct case type and route to the right specialist
- A request involves an amount increase on an existing instrument
- A request involves early termination or premature repayment of an instrument

### Currently Supported Business Cases

| Case | Description | Analysis Agent | Execution Agent |
|------|-------------|----------------|-----------------|
| Amount Increase | Increase nominal amount on an existing instrument | Analyzer | Dealer |
| Premature Repayment | Early termination with break cost calculation | Analyzer | Dealer |

Only the cases listed above are currently enabled. Do not offer or reference other cases.

## Input Requirements

- **Required**: A end user request containing enough context to identify the business case type
- **Supported formats**: Natural language request referencing treasury operations, instrument details, or financial terms

## Step-by-Step Process

1. Manager identifies the case type from the end user's request
2. Manager dispatches to the Analyzer for data and proposal
3. Analyzer fetches instruments, ranks by cost, and returns a structured proposal
4. Manager reviews the proposal with financial expertise
5. Manager presents the recommendation to the end user
6. Upon end user approval, Manager dispatches to the Dealer for execution

## Output Format

This skill provides shared knowledge — it does not produce direct JSON output. It informs the decision framework used by the supervisor (Manager) to route requests to the correct specialist agent.

## Available References
- amount_increase.md: Amount increase optimization strategy and cost analysis
- premature.md: Premature repayment strategy, sub-case determination, and dual-rate cost ranking
