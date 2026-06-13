# V4 MCP Read — Metadata-First Workflow

This reference documents the metadata-first read pattern used by
`change-premature` to obtain the deal's existing main flow record
before presenting confirm options and (on confirm) calling the V4
write path.

## Tools

| Tool | Purpose |
|---|---|
| `mcp_TreaFinMCP_V4_get_metadata_sap_self` | Discover entity / navigation property / field names |
| `mcp_TreaFinMCP_V4_get_InterestRateInstrument_Details` | Read a single deal by `(companycode, financialtransaction)`, optionally expanded |

## Why metadata-first

The V4 OData schema is the source of truth for entity structure. The
SKILL must NOT hardcode any navigation property name (e.g. for the
deal's main flow record) as a literal `expand` value to use blindly,
because:

- Server-side schema can rename or restructure nav properties without
  breaking callers that go through metadata.
- Multiple semantically-related nav properties may exist on the same
  entity; only metadata can tell us which one is currently authoritative.
- Hardcoded `expand` values are silent failure modes — when the name
  changes, the request silently returns no data instead of erroring.

The textual hints below are aids to disambiguate between candidates
returned by metadata. They are NOT replacements for the metadata call.

## Procedure

### Step 1 — Discover nav properties

```
mcp_TreaFinMCP_V4_get_metadata_sap_self(
  entityName="InterestRateInstrument"
)
```

Inspect the response for the navigation properties exposed on
`InterestRateInstrument`.

### Step 2 — Pick the nav property by semantic match

For the `change-premature` flow, you need the deal's primary
main-flow record so you can read `FinTransFlowPaytAmt`
(`payment_amount`) and `FinTransFlowPaytAmtCrcy` (`payment_currency`)
to compare against the user-supplied `repayment_amount`. Textual hints:

- The property whose name typically contains 'MainFlow' or similar
  is the primary candidate.
- If multiple candidates exist (e.g. one named with 'Flow' and one
  with 'CashFlow'), prefer the one whose semantic match to "main flow"
  is stronger (the one that includes 'Main' in its name).

Do NOT guess if metadata does not contain a candidate matching the
hint — return `status: "error"` so the user can be informed that the
schema does not support the assumed shape.

### Step 3 — Read the instrument with the discovered nav property

```
mcp_TreaFinMCP_V4_get_InterestRateInstrument_Details(
  companycode=...,
  financialtransaction=...,
  expand=<exact name returned by metadata in step 2>
)
```

Use `select` to limit response size if you only need specific fields.
The `select` field names should also come from metadata (or from
verbatim values seen in a prior tool response) — never guess SAP
field names.

## Required fields read from the result

The first element of the navigation array returned by step 3 must
contain `FinTransFlowPaytAmt` and `FinTransFlowPaytAmtCrcy` — those
are `payment_amount` and `payment_currency` for the SKILL's
downstream comparison logic.

If the navigation array is empty, return `status: "error"` — the
caller cannot proceed without an existing main flow.

## Never fabricate

- Never invent SAP field names — always go through `get_metadata_sap_self`.
- Never invent nav property names — same.
- Never invent field values — display only what the tool returned.
- Never hardcode `expand` values bypassing the metadata step.
