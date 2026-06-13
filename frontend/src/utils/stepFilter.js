const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i
const JSON_HEAVY_RE = /\{[^}]*[":][^}]*\}/
const TECHNICAL_PREFIX_RE = /^[a-z_]+=\S/
const HEARTBEAT_RE = /^still processing your request/i

export function filterThinkingStep(text, previousText) {
  if (!text || !text.trim()) return null

  const trimmed = text.trim()

  if (HEARTBEAT_RE.test(trimmed)) return null

  if (UUID_RE.test(trimmed)) return null

  if (trimmed.startsWith('{') && trimmed.endsWith('}')) return null

  if (TECHNICAL_PREFIX_RE.test(trimmed)) return null

  const jsonMatches = trimmed.match(/\{[^}]*\}/g)
  if (jsonMatches) {
    const jsonLength = jsonMatches.reduce((sum, m) => sum + m.length, 0)
    if (jsonLength > trimmed.length * 0.4) return null
  }

  if (previousText && trimmed === previousText) return null

  return trimmed
}
