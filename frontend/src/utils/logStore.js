export const MAX_ENTRIES = 200

let entries = []
let listeners = new Set()

export function getEntries() {
  return entries
}

export function subscribe(fn) {
  listeners.add(fn)
  return () => listeners.delete(fn)
}

export function pushEntry(entry) {
  entries = [...entries, entry].slice(-MAX_ENTRIES)
  listeners.forEach((fn) => fn(entries))
}

export function clearEntries() {
  entries = []
  listeners.forEach((fn) => fn(entries))
}
