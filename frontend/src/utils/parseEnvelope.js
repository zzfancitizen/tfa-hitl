/**
 * Parse a supervisor response envelope from the A2A event content.
 *
 * Expected JSON shape:
 *   { Message: string, Proposals: [...] | null, Case: string | null }
 *
 * Falls back to plain-text wrapping when content is not valid envelope JSON.
 */
export function parseEnvelope(text) {
  try {
    const parsed = JSON.parse(text)
    if (typeof parsed === 'object' && parsed !== null && typeof parsed.Message === 'string') {
      return {
        message: parsed.Message,
        proposals: parsed.Proposals ?? null,
        businessCase: parsed.Case ?? null,
      }
    }
  } catch {
    // Not JSON — treat as plain text
  }
  return {
    message: text,
    proposals: null,
    businessCase: null,
  }
}
