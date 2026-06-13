import { describe, it, expect, vi, beforeEach } from 'vitest'
import { formatLogLine, truncate, createLogger } from '../utils/logger.js'
import * as logStore from '../utils/logStore.js'

describe('truncate', () => {
  it('returns original string when under limit', () => {
    expect(truncate('hello', 10)).toBe('hello')
  })

  it('truncates and appends ellipsis when over limit', () => {
    expect(truncate('abcdefghij', 5)).toBe('abcde...')
  })

  it('handles empty string', () => {
    expect(truncate('', 10)).toBe('')
  })

  it('uses default max of 200', () => {
    const long = 'x'.repeat(250)
    const result = truncate(long)
    expect(result).toBe('x'.repeat(200) + '...')
  })
})

describe('formatLogLine', () => {
  it('produces correct format for info level', () => {
    const line = formatLogLine('info', 'test.event', { key: 'val' })
    expect(line).toMatch(/^\d{2}:\d{2}:\d{2} INFO\s+— test\.event key=val$/)
  })

  it('produces correct format for error level', () => {
    const line = formatLogLine('error', 'request.failed', { code: '500' })
    expect(line).toMatch(/^\d{2}:\d{2}:\d{2} ERROR — request\.failed code=500$/)
  })

  it('handles empty fields object', () => {
    const line = formatLogLine('info', 'ping', {})
    expect(line).toMatch(/^\d{2}:\d{2}:\d{2} INFO\s+— ping$/)
  })

  it('handles multiple fields', () => {
    const line = formatLogLine('warn', 'sse.error', { a: '1', b: '2' })
    expect(line).toContain('a=1')
    expect(line).toContain('b=2')
  })

  it('handles fields with special characters in values', () => {
    const line = formatLogLine('debug', 'test', { url: 'http://localhost:5000/api' })
    expect(line).toContain('url=http://localhost:5000/api')
  })
})

describe('createLogger', () => {
  beforeEach(() => {
    vi.restoreAllMocks()
    logStore.clearEntries()
  })

  it('returns object with debug/info/warn/error methods', () => {
    const log = createLogger('test')
    expect(typeof log.debug).toBe('function')
    expect(typeof log.info).toBe('function')
    expect(typeof log.warn).toBe('function')
    expect(typeof log.error).toBe('function')
  })

  it('info calls console.log with formatted string', () => {
    const spy = vi.spyOn(console, 'log').mockImplementation(() => {})
    const log = createLogger('test')
    log.info('ping', { key: 'val' })
    expect(spy).toHaveBeenCalledTimes(1)
    expect(spy.mock.calls[0][0]).toMatch(/INFO/)
    expect(spy.mock.calls[0][0]).toContain('ping')
  })

  it('error calls console.error with formatted string', () => {
    const spy = vi.spyOn(console, 'error').mockImplementation(() => {})
    const log = createLogger('test')
    log.error('fail', {})
    expect(spy).toHaveBeenCalledTimes(1)
    expect(spy.mock.calls[0][0]).toMatch(/ERROR/)
  })

  it('warn calls console.warn with formatted string', () => {
    const spy = vi.spyOn(console, 'warn').mockImplementation(() => {})
    const log = createLogger('test')
    log.warn('caution', {})
    expect(spy).toHaveBeenCalledTimes(1)
    expect(spy.mock.calls[0][0]).toMatch(/WARN/)
  })

  it('debug calls console.debug with formatted string', () => {
    const spy = vi.spyOn(console, 'debug').mockImplementation(() => {})
    const log = createLogger('test')
    log.debug('trace', {})
    expect(spy).toHaveBeenCalledTimes(1)
    expect(spy.mock.calls[0][0]).toMatch(/DEBUG/)
  })

  it('pushes entry to logStore on each call', () => {
    vi.spyOn(console, 'log').mockImplementation(() => {})
    const log = createLogger('test')
    log.info('event1', {})
    log.info('event2', {})
    expect(logStore.getEntries()).toHaveLength(2)
  })

  it('entry contains correct level, message, and fields', () => {
    vi.spyOn(console, 'log').mockImplementation(() => {})
    const log = createLogger('test')
    log.info('my.event', { foo: 'bar' })
    const entry = logStore.getEntries()[0]
    expect(entry.level).toBe('info')
    expect(entry.message).toBe('my.event')
    expect(entry.fields).toEqual({ foo: 'bar' })
  })

  it('entry raw matches formatLogLine output', () => {
    vi.spyOn(console, 'log').mockImplementation(() => {})
    const log = createLogger('test')
    log.info('check.raw', { x: '1' })
    const entry = logStore.getEntries()[0]
    expect(entry.raw).toMatch(/INFO/)
    expect(entry.raw).toContain('check.raw')
    expect(entry.raw).toContain('x=1')
  })

  it('entry has id and timestamp', () => {
    vi.spyOn(console, 'log').mockImplementation(() => {})
    const log = createLogger('test')
    log.info('ts.check', {})
    const entry = logStore.getEntries()[0]
    expect(entry.id).toBeDefined()
    expect(typeof entry.timestamp).toBe('number')
    expect(entry.timestamp).toBeGreaterThan(0)
  })
})
