# Follow-up Resolution — Worked Examples

Dispatch is stateless: the specialist agent does NOT see the prior
conversation. When the user references something from a previous turn
("the 1st proposal", "deal #2", "that one", "the recommended"), you MUST
resolve the reference yourself by scanning the conversation history,
then put the concrete value into `normalized_user_request`.

If the conversation history does not contain the answer, do NOT guess —
ask the user.

---

## Pattern 1 — "the 1st / Nth proposal"

The user is selecting by rank from a previously returned proposal list.

**History:**
> [AI] Here is the amount increase proposal:
> | # | Deal | Counterparty | Rate |
> | 1 | 1010/1000000001698 | SAP SE | 1.00% |
> | 2 | 1010/1000000000018 | Subsidiary A | 1.00% |
> | 3 | 1010/1000000001249 | Subsidiary A | 1.20% |

**User says:** "I need cash flow for your 1st proposal"

✅ Resolve: 1st proposal = deal `1010/1000000001698`.

✅ Dispatch:
```
target_agent_name="proposal"
normalized_user_request="Fetch cash flows for deal 1010/1000000001698 (the 1st proposal returned earlier)."
```

❌ Wrong: dispatching with `normalized_user_request="cash flow for the 1st proposal"` — the Analyzer has no history, so "1st proposal" is meaningless to it and it will re-run the full list query and may pick the wrong deal.

---

## Pattern 2 — "the recommended one" / "the cheaper one" / "your top pick"

The user is selecting by attribute or by your prior recommendation.

**History:**
> [AI] **⭐ Top Pick — Deal 1010/1000000001698** (SAP SE / Fixed 1.00%): cheapest cost of funds.

**User says:** "Book the recommended one"

✅ Resolve: recommended = `1010/1000000001698`.

✅ Dispatch:
```
target_agent_name="changer"
normalized_user_request="Execute amount increase on deal 1010/1000000001698 (the recommended proposal). Amount: EUR 123,000.00. Payment date: 2026-06-01."
```

Notice that case_context parameters (amount, payment date) are also
included explicitly — the Dealer will not re-read them from anywhere.

---

## Pattern 3 — "deal #2" / "the second one" / "option B"

Numerical selection by row.

**User says:** "Tell me more about deal #2"

✅ Resolve from the history table: row 2 = deal `1010/1000000000018`.

✅ Dispatch:
```
target_agent_name="proposal"
normalized_user_request="Show full instrument details for deal 1010/1000000000018 (proposal #2 from the previous list)."
```

---

## Pattern 4 — "that one" / "this deal"

Ambiguous demonstrative — only resolvable if the prior turn singled out
exactly one deal (you recommended a specific one, or the user just
named one).

**History:**
> [User] What about deal 1010/1000000001249?
> [AI] Deal 1010/1000000001249 is a Fixed 1.20% loan, term ends 2027-08-06, principal 3,113,766 EUR.

**User says:** "Book that one for an increase of 50k on next Friday"

✅ Resolve: that one = `1010/1000000001249`.

✅ Dispatch:
```
target_agent_name="changer"
normalized_user_request="Execute amount increase on deal 1010/1000000001249. Amount: EUR 50,000.00. Payment date: 2026-05-29 (next Friday)."
```

---

## Pattern 5 — "book it" / "do it" / "go ahead"

User confirms a previously surfaced action. Resolve by finding the most
recent specific deal + parameters in history.

**History:**
> [User] Increase deal 1010/1000000001698 by 100k EUR on 2026-06-01.
> [AI] (Analyzer reply showing deal terms and confirming feasibility)

**User says:** "Go ahead"

✅ Dispatch:
```
target_agent_name="changer"
normalized_user_request="Execute amount increase on deal 1010/1000000001698. Amount: EUR 100,000.00. Payment date: 2026-06-01."
```

---

## Pattern 6 — Reference cannot be resolved

The user uses an anaphoric reference but the history does not contain a
specific deal or selection.

**History:** (no prior proposal — first turn was a greeting)

**User says:** "Cash flow for the 1st proposal"

❌ Do not dispatch. The reference cannot be resolved from history.

✅ Ask the user: "I don't see a previous proposal in our conversation.
Could you provide the deal number (company code / financial transaction)
you'd like the cash flow for?"

---

## Pattern 7 — Multiple plausible referents

History has two prior proposal lists from different turns, and the user
says "the 1st proposal" without disambiguating.

✅ Use the most recent proposal list.

If the most recent list and the older one disagree on what's #1, and the
user might be referring to either, ask: "Do you mean the 1st proposal
from your most recent request, or from the earlier one?"

---

## Pattern 8 — Scope change disguised as follow-up

The user references prior output but changes a key parameter.

**History:** (proposal returned 12 deals at amount 100k EUR)

**User says:** "What about the 1st one but with 200k instead?"

✅ This is a scope change AND a selection. Steps:
1. Call `update_case_context` with `amount=200000`.
2. Dispatch to `proposal` to re-run with the new amount, putting the
   selection hint in the request:
   ```
   normalized_user_request="Re-run the amount increase proposal with the new amount EUR 200,000 (was 100,000). User has shown interest in deal 1010/1000000001698 (the 1st proposal previously) — keep it in the candidate set."
   ```

---

## Key rules

1. **Resolve references in the supervisor, never in the specialist.**
   The specialist is stateless about prior turns.
2. **Always pass the concrete identifier in `normalized_user_request`.**
   Concrete = company code + financial transaction number, OR a fully
   specified parameter value (amount, date, etc.).
3. **If the reference cannot be resolved, ask the user.**
   Never guess. Never default. Never assume.
4. **Carry over case_context parameters too.** The Dealer needs amount,
   currency, dates, and counterparty in the dispatch request — they
   will not be magically re-read.
