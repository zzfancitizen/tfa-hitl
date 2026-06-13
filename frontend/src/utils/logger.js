import { pushEntry } from './logStore.js'
import { generateId } from './ids.js'

const LEVEL_PAD = { debug: 'DEBUG', info: 'INFO ', warn: 'WARN ', error: 'ERROR' }
const CONSOLE_FN = { debug: 'debug', info: 'log', warn: 'warn', error: 'error' }

export function truncate(str, max = 200) {
  if (!str) return str
  return str.length > max ? str.slice(0, max) + '...' : str
}

export function formatLogLine(level, message, fields) {
  const time = new Date().toTimeString().slice(0, 8)
  const lvl = LEVEL_PAD[level] || level.toUpperCase()
  const pairs = Object.entries(fields || {})
    .map(([k, v]) => `${k}=${v}`)
    .join(' ')
  return pairs
    ? `${time} ${lvl} \u2014 ${message} ${pairs}`
    : `${time} ${lvl} \u2014 ${message}`
}

export function createLogger(module) {
  function log(level, message, fields = {}) {
    const raw = formatLogLine(level, message, fields)
    console[CONSOLE_FN[level] || 'log'](raw)
    pushEntry({
      id: generateId(),
      timestamp: Date.now(),
      level,
      message,
      fields,
      raw,
    })
  }

  return {
    debug: (message, fields) => log('debug', message, fields),
    info: (message, fields) => log('info', message, fields),
    warn: (message, fields) => log('warn', message, fields),
    error: (message, fields) => log('error', message, fields),
  }
}
