# Dispatch Targets — Routing Heuristics

The supervisor has exactly two specialist agents to dispatch to. This file
documents what each does, when to dispatch to it, and when NOT to.

---

## Specialist agents

### `proposal` (the Analyzer)

The Analyzer is the read specialist. Dispatch here for anything that needs
to fetch, list, inspect, scenario-compare, or build proposals from SAP TRM
data.

**Dispatch to `proposal` for:**
- "Give me a proposal for an amount increase ..."
- "Show me the cash flows for deal 1010/1000000001698"
- "What's the current main flow on transaction X?"
- "List all matching loans / deposits / instruments ..."
- "Compare the rate on deal A vs deal B"
- "What were you recommending in the previous proposal?" (read-only follow-up)
- "Did the latest amount increase show up?" (state check / read)
- Any single-deal lookup, multi-deal list, schema/metadata discovery, or
  cash flow / detail query

**Business cases handled:** amount_increase analysis, premature
repayment analysis (for premature business case the Analyzer fetches the
deal universe and surfaces candidates).

### `changer` (the Dealer)

The Dealer is the write specialist. Dispatch here for anything that
modifies SAP TRM state (create / change / book / execute / terminate).

**Dispatch to `changer` for:**
- "Book the amount increase on deal 1010/1000000001698"
- "Execute the proposal you recommended"
- "Apply a EUR 100,000 increase on deal X with payment date 2026-06-01"
- "Terminate deal 1010/1000000001737 prematurely on 2026-06-15"
- "Make a partial repayment of 50k on deal Y"
- Any explicit execution command (book / execute / change / terminate / repay)

**Business cases handled:** amount_increase execution (`change_amount_increase`),
premature termination & partial repayment (`premature_payment`).

---

## When NOT to dispatch

The supervisor handles these directly — no dispatch:

- Greetings, small talk, capability questions ("what can you do?")
- Pure financial commentary that requires no SAP data
  (e.g. "what does ESTER mean?")
- The user is responding to a clarification you asked
  (continue the conversation, do not dispatch unless they have provided
  the missing parameter and the original request can now proceed)
- Ambiguous request → ask the user for clarification (e.g. "do you want
  to see options first, or execute directly?") instead of guessing a target

---

## Boundary cases

### Read vs. write ambiguity
| User says | Target | Why |
|---|---|---|
| "Increase deal X by 100k next Monday" | `changer` | Imperative — they want it executed |
| "Show me increase options for deal X" | `proposal` | They want analysis first |
| "Can I increase deal X?" | `proposal` | Information / feasibility — Analyzer reads conditions |
| "Increase loan in 1010 by 200k" (no deal #) | `proposal` | They need a list of candidate deals first |

### Pre-read on a write path
**Never** pre-read instrument details yourself before dispatching to
`changer`. The Dealer does its own reads as part of the write workflow.
Pre-reading on a write path duplicates work and risks leaking deal
details into the wrong agent context.

### Multiple business cases in one message
Pick the dominant one (the one the user is asking the system to *do*).
Mention the others in your reply asking the user which to proceed with.

---

## Scope-change parameters

When a follow-up modifies any of these parameters, the data the Analyzer
fetched no longer applies — call `update_case_context` with the new value
**before** dispatching, then dispatch to `proposal` to refresh the data:

- condition_type / interest_category
- amount / increase_amount / repayment_amount
- currency / currency_code
- payment_date / value_date / termination_date
- counterparty
- interest_reference (e.g. switching ESTER → EURIBOR)
- date or term boundaries

After updating the context, the new `normalized_user_request` should
state the changed parameter explicitly (e.g. "Re-run the proposal with
amount changed to EUR 200,000").
