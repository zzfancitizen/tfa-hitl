# Normalized User Request — Worked Examples

`normalized_user_request` is the ONLY string the specialist agent sees.
Dispatch is stateless. The specialist does not see chat history, does
not see the case_context object, does not know what the user said in
prior turns. Anything you do not put in this string is lost.

This file shows how to construct a complete `normalized_user_request`
for common situations.

---

## Core principle

The specialist must be able to do its job from `normalized_user_request`
alone. Before dispatching, ask yourself:

> If I gave only this string to a fresh specialist with no other context,
> could it produce the right answer?

If no, you are missing information. Add it.

---

## What to include

Always include every parameter the user has provided so far, plus any
relevant identifier you resolved from prior turns:

- **Company code** (e.g. "1010")
- **Financial transaction number** if known (e.g. "1000000001698")
- **Amount** with currency (e.g. "EUR 123,000.00")
- **Dates** in absolute YYYY-MM-DD form (resolve "next Monday" yourself)
- **Counterparty** if specified
- **Product type** (e.g. "55I") for proposal queries
- **Currency code** explicitly
- **Resolved selection** when the user is referencing prior output
  ("deal X — the 1st proposal in the previous list")
- **Action verb** that matches the target agent
  (proposal: "fetch / list / show / compare", changer: "execute / book /
  apply / terminate / repay")

---

## Example 1 — Fresh proposal request

**User says:** "I have a cash shortage, need 123k euro next Monday for
company 1010, product type 55I"

**Today is 2026-05-25**, so next Monday = 2026-06-01.

✅ Dispatch:
```
target_agent_name="proposal"
normalized_user_request="Build an amount increase proposal for company code 1010, product type 55I, additional amount EUR 123,000.00, payment date 2026-06-01."
```

❌ Bad: "I have a cash shortage" — no parameters, the Analyzer cannot act.

❌ Bad: "Build a proposal for next Monday" — relative date, the Analyzer
will have no way to interpret it without knowing today's date.

---

## Example 2 — Follow-up read about a specific deal

**History:** prior proposal list ranked deal `1010/1000000001698` as #1.

**User says:** "Cash flow for the 1st proposal"

✅ Dispatch:
```
target_agent_name="proposal"
normalized_user_request="Fetch cash flow / main flow details for deal 1010/1000000001698 (the 1st proposal returned earlier). Include all flow lines (principal, interest, fees) with their dates and amounts."
```

❌ Bad: "Cash flow for the 1st proposal" — Analyzer has no list to refer to.

❌ Bad: "Cash flow for deal 1010/1000000001698" with no context — works, but
clarifying "the 1st proposal returned earlier" helps the Analyzer pick the
right tool path (`get_InterestRateInstrument_Details` with cash flow
expansion, not a fresh `list_Financial_Transaction`).

---

## Example 3 — Execution after recommendation

**History:** Analyzer recommended deal `1010/1000000001698` for an EUR
123,000 increase on 2026-06-01.

**User says:** "Go ahead"

✅ Dispatch:
```
target_agent_name="changer"
normalized_user_request="Execute amount increase on deal 1010/1000000001698 (company code 1010, financial transaction 1000000001698). Amount: EUR 123,000.00. Payment date: 2026-06-01. The user has confirmed the recommendation from the prior proposal."
```

❌ Bad: "Go ahead" — Dealer has no clue what to execute.

❌ Bad: "Execute the recommended one" — Dealer cannot resolve "recommended".

---

## Example 4 — Premature termination

**User says:** "Terminate deal 1000000001737 in 1010 next Friday"

**Today is 2026-05-25**, so next Friday = 2026-05-29.

✅ Dispatch:
```
target_agent_name="changer"
normalized_user_request="Terminate deal 1010/1000000001737 prematurely. Termination date: 2026-05-29."
```

---

## Example 5 — Partial repayment

**User says:** "Make a partial repayment of 50k on deal X tomorrow"

**Context:** The user said "deal X" earlier means `1010/1000000000557`.
Today is 2026-05-25, so tomorrow = 2026-05-26.

✅ Dispatch:
```
target_agent_name="changer"
normalized_user_request="Apply a partial premature repayment of EUR 50,000.00 on deal 1010/1000000000557. Repayment date: 2026-05-26."
```

---

## Example 6 — Scope change re-dispatch

**History:** Analyzer returned a list at amount EUR 100,000.

**User says:** "What about the same proposal but with 200k?"

Steps:
1. Call `update_case_context` first to update `amount` to "200000".
2. Then dispatch:

✅ Dispatch:
```
target_agent_name="proposal"
normalized_user_request="Re-run the amount increase proposal with the new amount EUR 200,000.00 (was 100,000.00). All other parameters unchanged: company code 1010, product type 55I, currency EUR, payment date 2026-06-01."
```

State the change explicitly (was → now). It helps the Analyzer build a
sensible response message that acknowledges the parameter change.

---

## Example 7 — Multi-parameter cash flow query

**History:** Earlier proposal listed 12 deals.

**User says:** "Cash flows for the top 3 fixed-rate options"

✅ Dispatch:
```
target_agent_name="proposal"
normalized_user_request="Fetch cash flow / main flow details for the top 3 fixed-rate deals from the previous proposal: 1010/1000000001698, 1010/1000000000018, 1010/1000000001249. Show all flow lines for each."
```

The supervisor resolves "top 3 fixed-rate" by reading the history; the
Analyzer receives the concrete list of deal numbers.

---

## Example 8 — Read after a write

**History:** Dealer just executed an amount increase on `1010/1000000001698`.

**User says:** "Did it go through?"

✅ Dispatch:
```
target_agent_name="proposal"
normalized_user_request="Fetch the latest state / main flow of deal 1010/1000000001698 to verify the amount increase booked just now succeeded."
```

The Analyzer can read post-write state. Do not dispatch this to `changer`
— it is a read.

---

## Anti-patterns to avoid

| Pattern | Why it breaks | Fix |
|---|---|---|
| "Increase amount" | Dealer has no deal, amount, or date | Include deal number, amount, currency, date |
| "Cash flow for the 1st" | Analyzer has no list to refer to | Resolve to deal number from history |
| "Same as before but cheaper" | Subjective and unspecific | Resolve which previous request, what "cheaper" means; if unclear, ask user |
| "Continue what we were doing" | Specialist has no memory | Restate the action with all parameters |
| "Use EURIBOR" with no other context | No deal, no amount, no purpose | Restate the full request with the changed parameter |
| Relative dates like "tomorrow" | Specialist may evaluate at different time | Always resolve to YYYY-MM-DD before dispatching |

---

## Final check before dispatching

Run this mental checklist on every dispatch:

1. **Target agent**: did I pick the right one (proposal=read, changer=write)?
2. **Concrete identifiers**: every deal reference is a (company code,
   financial transaction) pair, not "the first one"?
3. **Resolved dates**: every date is YYYY-MM-DD, not relative?
4. **Carried parameters**: every parameter the user mentioned in any prior
   turn that affects the request is in the string?
5. **No assumed values**: every value comes from the user or chat history?
   I have not invented company codes, amounts, or dates?
6. **Action is clear**: the verb and target match (execute/book → changer,
   fetch/show/list → proposal)?

If any answer is "no" or "unsure" → either fix the request or ask the
user for the missing piece.
