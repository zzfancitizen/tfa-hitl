---
name: request-dispatch
description: Help the supervisor route a user request to a specialist agent and build a complete, stateless dispatch payload.
metadata:
  version: "2.1.0"
  domain: treasury
---

# Request Dispatch

## When to Use

Activate this skill when:
- The end user's request involves a treasury business case (amount increase, premature repayment, partial repayment, termination)
- An explicit execution command should be delegated to a specialist rather than handled directly by the Manager
- The Manager needs to route a request to the correct specialist agent
- The end user references prior specialist output ("the 1st proposal",
  "deal #2", "book it", "the recommended one") and you need to translate
  the reference into a concrete dispatch payload

## Input Requirements

- **Required**: An end user request that needs routing to a specialist agent
- **Context needed**: Conversation history (to resolve anaphoric references) and case context (to carry parameters across turns)
- **Tool available**:
  - `dispatch_to_specialist` — Dispatches the request to the chosen specialist agent

## Step-by-Step Process

The order matters. Do not skip the reference loads — they encode rules
that prevent the most common LLM mistakes (mis-routing, mis-resolving
references, dropping parameters).

1. **Load `dispatch_targets.md`** to confirm the right target agent
   (`proposal` for reads & analysis, `changer` for writes & execution)
   and to check whether you should be dispatching at all (some requests
   should not).
2. **If the user is referring to prior specialist output** (anaphoric
   references like "the 1st proposal", "that deal", "the recommended one",
   "book it", "deal #2"): **load `followup_resolution.md`** and use the
   worked patterns to translate the reference into a concrete deal
   identifier (company code + financial transaction). If the reference
   cannot be resolved from the conversation history, do NOT guess — ask
   the user for the deal explicitly.
3. **Load `normalized_request_examples.md`** before constructing the
   dispatch payload. It shows how to assemble a complete
   `normalized_user_request` string that the specialist can act on with
   no additional context. Apply the final-check checklist at the bottom
   of that file.
4. **If the user changed parameters** (amount, date, currency,
   counterparty, condition type, etc.), call `update_case_context` with
   the new values FIRST so the new state survives across turns. Then
   construct the dispatch with the new values explicit in
   `normalized_user_request`.
5. **Call `dispatch_to_specialist`** with:
   - `target_agent_name` — `"proposal"` or `"changer"` (the value you
     decided in step 1).
   - `normalized_user_request` — the complete string you built in step 3.
     Resolve every reference. Include every parameter. Spell out every
     date as YYYY-MM-DD. Spell out every deal as
     `<company_code>/<financial_transaction>`.

## Statelessness — the rule that drives everything

Dispatch is stateless from the specialist's point of view. The
specialist agent does **not** see:
- Prior conversation history.
- The case_context object.
- What the user said two turns ago.
- What the prior specialist returned.

Anything you do not put in `normalized_user_request` is lost. This is
why steps 2 and 3 are mandatory — they ensure the dispatch payload is
self-contained.

## Never guess

If you cannot resolve a reference, or a required parameter is missing,
or the date is vague, or the deal number is unknown — **ask the user**.
Do not invent values. Do not assume the most common case. Do not pick
"the recommended one" if no recommendation was made. This rule is
absolute and overrides every other instruction in this skill.

## Output Format

This skill produces exactly one tool call to `dispatch_to_specialist`.
There is no other output. The specialist's response flows back through
the dispatch backend; the supervisor turns that response into the user
reply.

## Available References

- **`dispatch_targets.md`** — Routing heuristics, specialist
  descriptions, when not to dispatch, scope-change parameters.
- **`followup_resolution.md`** — Worked examples for resolving
  anaphoric references ("the 1st", "that deal", "book it") into
  concrete deal identifiers.
- **`normalized_request_examples.md`** — Worked examples of complete
  dispatch payloads, anti-patterns to avoid, final-check checklist.
