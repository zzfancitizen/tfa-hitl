const SCRIPT_RE = /<script[\s>][\s\S]*?<\/script\s*>/gi
const EVENT_HANDLER_RE = /\s+on\w+\s*=\s*"[^"]*"/gi
const JS_HREF_RE = /(href\s*=\s*")javascript:[^"]*"/gi
const JS_XLINK_RE = /(xlink:href\s*=\s*")javascript:[^"]*"/gi

export function sanitizeSvg(raw) {
  if (!raw) return ''
  let clean = raw
  clean = clean.replace(SCRIPT_RE, '')
  clean = clean.replace(EVENT_HANDLER_RE, '')
  clean = clean.replace(JS_HREF_RE, '$1"')
  clean = clean.replace(JS_XLINK_RE, '$1"')
  return clean
}

const SVG_RE = /<svg[\s>][\s\S]*?<\/svg\s*>/gi

export function splitMessageParts(text) {
  if (!text) return [{ type: 'markdown', content: '' }]

  const parts = []
  let lastIndex = 0

  for (const match of text.matchAll(SVG_RE)) {
    const before = text.slice(lastIndex, match.index).trim()
    if (before) {
      parts.push({ type: 'markdown', content: before })
    }
    parts.push({ type: 'svg', content: sanitizeSvg(match[0]) })
    lastIndex = match.index + match[0].length
  }

  const after = text.slice(lastIndex).trim()
  if (after) {
    parts.push({ type: 'markdown', content: after })
  }

  if (parts.length === 0) {
    parts.push({ type: 'markdown', content: text })
  }

  return parts
}
