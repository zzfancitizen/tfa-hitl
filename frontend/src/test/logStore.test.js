import { describe, it, expect, beforeEach } from 'vitest'
import {
  getEntries,
  subscribe,
  pushEntry,
  clearEntries,
  MAX_ENTRIES,
} from '../utils/logStore.js'

function makeEntry(overrides = {}) {
  return {
    id: crypto.randomUUID(),
    timestamp: Date.now(),
    level: 'info',
    message: 'test.event',
    fields: {},
    raw: '00:00:00 INFO  — test.event',
    ...overrides,
  }
}

describe('logStore', () => {
  beforeEach(() => {
    clearEntries()
  })

  it('getEntries returns empty array initially', () => {
    expect(getEntries()).toEqual([])
  })

  it('pushEntry adds entry to store', () => {
    const entry = makeEntry()
    pushEntry(entry)
    expect(getEntries()).toHaveLength(1)
    expect(getEntries()[0]).toEqual(entry)
  })

  it('getEntries returns new array reference after push (immutability)', () => {
    const before = getEntries()
    pushEntry(makeEntry())
    const after = getEntries()
    expect(before).not.toBe(after)
  })

  it('subscribe callback fires on pushEntry', () => {
    const calls = []
    subscribe((entries) => calls.push(entries))
    pushEntry(makeEntry())
    expect(calls).toHaveLength(1)
    expect(calls[0]).toHaveLength(1)
  })

  it('unsubscribe prevents further callbacks', () => {
    const calls = []
    const unsub = subscribe((entries) => calls.push(entries))
    pushEntry(makeEntry())
    unsub()
    pushEntry(makeEntry())
    expect(calls).toHaveLength(1)
  })

  it('rotates when exceeding MAX_ENTRIES', () => {
    for (let i = 0; i < MAX_ENTRIES + 5; i++) {
      pushEntry(makeEntry({ message: `event-${i}` }))
    }
    const entries = getEntries()
    expect(entries).toHaveLength(MAX_ENTRIES)
    expect(entries[0].message).toBe('event-5')
    expect(entries[entries.length - 1].message).toBe(`event-${MAX_ENTRIES + 4}`)
  })

  it('clearEntries resets to empty array', () => {
    pushEntry(makeEntry())
    pushEntry(makeEntry())
    clearEntries()
    expect(getEntries()).toEqual([])
  })

  it('clearEntries notifies subscribers', () => {
    pushEntry(makeEntry())
    const calls = []
    subscribe((entries) => calls.push(entries))
    clearEntries()
    expect(calls).toHaveLength(1)
    expect(calls[0]).toEqual([])
  })

  it('multiple subscribers all receive updates', () => {
    const calls1 = []
    const calls2 = []
    subscribe((e) => calls1.push(e))
    subscribe((e) => calls2.push(e))
    pushEntry(makeEntry())
    expect(calls1).toHaveLength(1)
    expect(calls2).toHaveLength(1)
  })

  it('pushEntry does not mutate previously returned array', () => {
    pushEntry(makeEntry())
    const snapshot = getEntries()
    pushEntry(makeEntry())
    expect(snapshot).toHaveLength(1)
    expect(getEntries()).toHaveLength(2)
  })

  it('entries are returned in insertion order', () => {
    pushEntry(makeEntry({ message: 'first' }))
    pushEntry(makeEntry({ message: 'second' }))
    pushEntry(makeEntry({ message: 'third' }))
    const messages = getEntries().map((e) => e.message)
    expect(messages).toEqual(['first', 'second', 'third'])
  })

  it('subscriber receives full entries array', () => {
    pushEntry(makeEntry({ message: 'existing' }))
    const received = []
    subscribe((entries) => received.push(entries))
    pushEntry(makeEntry({ message: 'new' }))
    expect(received[0]).toHaveLength(2)
    expect(received[0].map((e) => e.message)).toEqual(['existing', 'new'])
  })
})
